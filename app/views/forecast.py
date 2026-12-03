"""Forecast: the next 28 days of the selected run (P-13, M-05, M-16).

Predictions come from this run's `forecast.csv`, shown only if it passes the reader's checks and
the run's forecast is not known to have failed validation. The history before it is actual sales:
daily sums from `src/repositories/run_series.py` (D-27), drawn as a static picture together with
the forecast, never as an interactive chart, a table or a download. Everything interactive on this
page (the daily and 28-day views, the detailed table, the download) holds predictions only.

The page never loads `model.joblib`, reads no file itself, starts no run and calls no LLM.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app import charts, common, product_names, tables
from src.repositories import run_artifacts as ra
from src.repositories import run_series

HISTORY_DAYS = 84  # twelve weeks before the forecast
VIEWS = ["Daily forecast", "28-day total"]


def _theme() -> str | None:
    try:
        return st.context.theme.type
    except AttributeError:
        return None


def _problems(title: str, problems: list[str]) -> None:
    st.error(title + "\n\n" + "\n".join(f"- {p}" for p in problems))


def _load(run: ra.RunArtifacts) -> tuple[dict, pd.DataFrame] | None:
    """This run's metrics and future forecast, or None after saying why there is none to show."""
    state, why = run.validation()
    if state == ra.FAILED:
        st.error(f"**This run's forecast is not shown.** {why}")
        return None
    missing = [n for n in (ra.METRICS_FILE, ra.PREDICTION_FILES["future"]) if not run.has(n)]
    if missing:
        st.warning(
            f"This run has no `{'`, `'.join(missing)}`, so there is no forecast to show: the Data "
            "Scientist Crew (Crew 2) did not finish for this run."
        )
        return None
    metrics, problems = run.metrics()
    if metrics is None:
        _problems("The forecast of this run cannot be shown:", problems)
        return None
    forecast, problems = run.predictions("future", metrics)
    if forecast is None:
        _problems("The forecast of this run cannot be shown:", problems)
        return None
    if state == ra.UNCHECKED:
        st.warning(f"**Not validated by the Flow.** {why}")
    else:
        st.success(why)
    return metrics, forecast


def _header(run: ra.RunArtifacts, metrics: dict, forecast: pd.DataFrame) -> None:
    first, last = forecast["forecast_date"].min(), forecast["forecast_date"].max()
    refit = metrics["refit"]
    st.caption(
        f"Run `{run.run_id}` · model **{tables.model_name(metrics['selected_model'])}** · model "
        f"version `{refit['model_version']}` (refitted through day {refit['fitted_through_day']}) "
        f"· horizon **{metrics['horizon_days']} days, {first:%d %b %Y} to {last:%d %b %Y}** "
        f"(days {refit['fitted_through_day'] + 1} to "
        f"{refit['fitted_through_day'] + metrics['horizon_days']}) · store **{product_names.store_label(metrics['store_id'])}**"
    )
    st.info(
        "**Expected values for human review, not orders.** This future forecast has **no accuracy "
        "score**: the refitted model behind it was not evaluated. The scores on the Model "
        "Evaluation page belong to the earlier test window."
    )


def _filters(catalog: list[dict]) -> list[str]:
    """Four filters, each narrowing the choices of the next; returns the chosen product ids."""
    cols = st.columns(3)
    categories = cols[0].multiselect(
        "Category",
        tables.values_of(catalog, "category"),
        default=tables.values_of(catalog, "category"),
        format_func=product_names.category_label,
    )
    left = tables.filter_catalog(catalog, categories=categories)
    departments = cols[1].multiselect(
        "Department",
        tables.values_of(left, "department"),
        default=tables.values_of(left, "department"),
        format_func=product_names.department_label,
    )
    left = tables.filter_catalog(left, departments=departments)
    groups = cols[2].multiselect(
        "Demand group",
        tables.values_of(left, "demand_group"),
        default=tables.values_of(left, "demand_group"),
    )
    left = tables.filter_catalog(left, groups=groups)
    products = [row["item"] for row in left]
    return st.multiselect("Products", products, default=products, format_func=product_names.label)


def _history(
    run: ra.RunArtifacts, daily: pd.DataFrame, chosen: list[str], theme: str | None
) -> None:
    st.subheader("History and forecast")
    first_forecast = daily["date"].min()
    end = first_forecast - pd.Timedelta(days=1)
    start = end - pd.Timedelta(days=HISTORY_DAYS - 1)
    try:
        history = run_series.daily_sales(run, chosen, start, end)
    except run_series.SeriesError as exc:
        st.warning(f"The sales history cannot be shown for this run: {exc}.")
        return
    figure = charts.history_and_forecast(history, daily, theme)
    st.pyplot(figure, clear_figure=True, width="stretch")
    st.caption(
        f"Sum over {len(chosen)} product(s). Left of the line: actual sales, {start:%d %b %Y} to "
        f"{end:%d %b %Y}. Shaded: predictions, from {first_forecast:%d %b %Y}. **Local project use "
        "only (T-04, D-27):** actual sales are shown as a picture, with no table, no data view and "
        "no download; a picture still shows the numbers, so this is not a data-protection guarantee."
    )


def _forecast_views(forecast, daily, chosen: list[str], catalog: list[dict], theme: str | None):
    st.subheader("Forecast")
    view = st.radio("View", VIEWS, horizontal=True)
    selected = [row for row in catalog if row["item"] in chosen]
    totals = tables.total_rows(forecast, selected)
    if view == VIEWS[0]:
        st.altair_chart(charts.daily_forecast_line(daily, theme), width="stretch")
        st.caption("Predicted units per day, summed over the chosen products.")
    else:
        st.altair_chart(charts.total_bars(totals, theme), width="stretch")
        st.dataframe(
            pd.DataFrame(totals),
            hide_index=True,
            width="stretch",
            column_config={
                "28-day total": st.column_config.NumberColumn(format="%.1f"),
                "Average per day": st.column_config.NumberColumn(format="%.2f"),
            },
        )
    st.subheader("Detailed forecast")
    st.dataframe(
        tables.forecast_table(forecast, chosen),
        hide_index=True,
        width="stretch",
        column_config={
            "Date": st.column_config.DateColumn(format="YYYY-MM-DD"),
            "Predicted units": st.column_config.NumberColumn(format="%.2f"),
        },
    )


def _download(run: ra.RunArtifacts, metrics: dict) -> None:
    data = run.prediction_bytes("future", metrics)
    if data is None:
        st.warning("forecast.csv cannot be offered for download.")
        return
    st.download_button(
        "Download forecast.csv (all products, predictions only)",
        data=data,
        file_name=f"forecast_{run.run_id}.csv",
        mime="text/csv",
    )


st.title("Forecast")
run = common.selected_run()
if run is not None:
    loaded = _load(run)
    if loaded is not None:
        metrics, forecast = loaded
        theme = _theme()
        _header(run, metrics, forecast)
        catalog = tables.item_catalog(sorted(set(forecast["item_id"])), tables.item_groups(metrics))
        chosen = _filters(catalog)
        if not chosen:
            st.info("Choose at least one product.")
        else:
            daily = tables.daily_forecast(forecast, chosen)
            cols = st.columns(3)
            cols[0].metric("Products shown", f"{len(chosen)} of {len(catalog)}")
            cols[1].metric("Predicted units, 28 days", f"{daily['units'].sum():,.1f}")
            cols[2].metric("Predicted units per day (average)", f"{daily['units'].mean():,.1f}")
            _history(run, daily, chosen, theme)
            _forecast_views(forecast, daily, chosen, catalog, theme)
        _download(run, metrics)
