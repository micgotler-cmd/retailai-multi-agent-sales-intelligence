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

from app import charts, product_names, tables, ui
from src.repositories import run_artifacts as ra
from src.repositories import run_series

HISTORY_DAYS = 84  # twelve weeks before the forecast
LEVELS = ["Per day", "Per week", "28-day total"]  # redesign E-6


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
    # A validated run needs no banner of its own: the header's badge says so (redesign E-6).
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


def _forecast_views(forecast, chosen: list[str], catalog: list[dict], theme: str | None):
    """One configurable forecast chart (redesign E-6): per day, per week or the 28-day total,
    summed or one line per product; the same numbers as a table below it."""
    st.subheader("Forecast")
    left, right = st.columns([2, 1], vertical_alignment="bottom")
    level = left.segmented_control("Show", LEVELS, default=LEVELS[0], key="forecast_level")
    level = level or LEVELS[0]  # clicking the active option clears it: keep a view
    too_many = len(chosen) > charts.MAX_SERIES
    per_product = right.toggle(
        "One line per product",
        key="forecast_per_product",
        disabled=too_many or level == LEVELS[2],
        help=f"Up to {charts.MAX_SERIES} products; choose fewer in the filters to compare them."
        if too_many
        else None,
    )
    if level == LEVELS[2]:
        selected = [row for row in catalog if row["item"] in chosen]
        totals = tables.total_rows(forecast, selected)
        st.altair_chart(charts.total_bars(totals, theme), width="stretch")
        st.caption("Predicted units over the 28 days, one bar per product, largest first.")
        rows, config = (
            pd.DataFrame(totals),
            {
                "28-day total": st.column_config.NumberColumn(format="%.1f"),
                "Average per day": st.column_config.NumberColumn(format="%.2f"),
            },
        )
    else:
        key = "day" if level == LEVELS[0] else "week"
        series = tables.forecast_series(forecast, chosen, key, per_product and not too_many)
        st.altair_chart(charts.forecast_chart(series, key, theme), width="stretch")
        what = "per day" if key == "day" else "per week (weeks counted from the first forecast day)"
        how = (
            "one line per product"
            if per_product and not too_many
            else "summed over the chosen products"
        )
        st.caption(f"Predicted units {what}, {how}.")
        rows = series.rename(
            columns={
                "period": "Day" if key == "day" else "Week",
                "series": "Products",
                "units": "Predicted units",
            }
        ).drop(columns="start")
        config = {"Predicted units": st.column_config.NumberColumn(format="%.1f")}
    with st.expander("Show as table"):
        st.dataframe(rows, hide_index=True, width="stretch", column_config=config)
    with st.expander("Detailed forecast (every product and day)"):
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


run = ui.page_header("Forecast")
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
            with cols[0]:
                ui.kpi_tile("Products shown", f"{len(chosen)} of {len(catalog)}", "computed")
            with cols[1]:
                ui.kpi_tile(
                    "Predicted units, 28 days",
                    f"{daily['units'].sum():,.1f}",
                    "forecast",
                    source="forecast.csv, summed over the chosen products",
                )
            with cols[2]:
                ui.kpi_tile(
                    "Predicted units per day (average)",
                    f"{daily['units'].mean():,.1f}",
                    "forecast",
                    source="forecast.csv, summed over the chosen products",
                )
            _history(run, daily, chosen, theme)
            _forecast_views(forecast, chosen, catalog, theme)
        _download(run, metrics)
