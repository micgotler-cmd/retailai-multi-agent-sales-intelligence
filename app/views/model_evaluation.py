"""Model Evaluation: how the selected model compares with Seasonal Naive (P-13, M-16, M-17).

Everything comes from this run's `metrics.json` (written by deterministic Python), plus
`test_forecast.csv` and, for one chart only, daily sales sums from `src/repositories/run_series.py`
(D-27); that chart is a static picture, never an interactive chart (`charts.actual_vs_predicted`).
Three different things are kept apart and labeled on the page, and never mixed in one
table or chart:
- the backtest: model comparison and tuning only, three windows before the test;
- the final test: the selected model and Seasonal Naive only, scored once;
- the refitted model behind the future forecast, which is not evaluated at all.

The page never loads `model.joblib`, never opens `clean_data.csv` itself, shows no actual-sales
table and offers no download. The report and the model card contain agent-written text, so they
are shown only through `plain_markdown`. Nothing here starts a run or calls an LLM.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app import charts, common, product_names, tables, ui
from src.repositories import run_artifacts as ra
from src.repositories import run_series

REPORT, CARD = "evaluation_report.md", "model_card.md"
TABS = [
    "Backtest",
    "Final test",
    "By group and product",
    "Actual vs predicted",
    "Report",
    "Model card",
]


def _theme() -> str | None:
    try:
        return st.context.theme.type
    except AttributeError:
        return None


def _frame(rows: list[dict]) -> None:
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


# Review state -> (Streamlit message, headline)
HEADLINES = {
    ra.VALIDATED: ("success", "Validated run."),
    ra.VALIDATED_WITH_WARNINGS: ("success", "Validated run, completed with warnings."),
    ra.FAILED: ("error", "Failed run: these results are not validated."),
    ra.UNVALIDATED: ("warning", "Unvalidated run."),
    ra.INCOMPLETE: ("warning", "Incomplete run: these results are not validated."),
}
DIAGNOSTIC = (
    "**Unvalidated: for diagnosis only.** These are not approved forecasting results; do not "
    "report them or plan with them."
)


def _status(review: ra.Review) -> None:
    """The run's state in words where the header badge is not enough (redesign E-9): nothing more
    for a plainly validated run, the Flow's warnings for one validated with warnings, and the full
    reason for every run that is not validated."""
    if review.state == ra.VALIDATED:
        return  # the header badge says it; no second banner
    level, headline = HEADLINES[review.state]
    text = f"**{headline}** {review.message}"
    if review.state == ra.VALIDATED_WITH_WARNINGS:
        text += " The forecast passed validation; the warnings below are not a validation failure."
        level = "info"
    getattr(st, level)(common.plain_markdown(text))
    for warning in review.warnings:
        st.caption(common.plain_markdown(f"Warning: {warning}"))


def _verdict(metrics: dict, review: ra.Review) -> None:
    """One sentence first (redesign E-9), from metrics.json's final-test scores."""
    with st.container(border=True):
        st.markdown(tables.verdict_text(metrics, review.approved))
        st.caption(
            f"{ui.provenance('computed')} · metrics.json, final test window, one 28-day "
            "measurement. Details in the tabs below."
        )


def _diagnostic_note(review: ra.Review) -> None:
    if not review.approved:
        st.warning(DIAGNOSTIC)


def _metrics(run: ra.RunArtifacts) -> dict | None:
    """This run's metrics, or None after showing why there is nothing to evaluate."""
    if not run.has(ra.METRICS_FILE):
        st.warning(
            "This run has no `metrics.json`, so there is nothing to evaluate: the Data Scientist "
            "Crew (Crew 2) did not finish for this run."
        )
        return None
    metrics, problems = run.metrics()
    if metrics is None:
        st.error(
            "The evaluation of this run cannot be shown:\n\n"
            + "\n".join(f"- {p}" for p in problems)
        )
    return metrics


def _banner(kind: str) -> None:
    if kind == "backtest":
        st.info(
            "**Backtest: model comparison and tuning only.** Three 28-day windows before the test "
            "window. These scores chose the model and its settings; they are **not** the final "
            "performance estimate."
        )
    elif kind == "test":
        st.info(
            "**Final test: scored once.** Only the selected model and Seasonal Naive are scored on "
            "the final 28 days, which were never used for fitting, selection or tuning."
        )


def _kpis(metrics: dict, review: ra.Review) -> None:
    gain = tables.improvement(metrics)
    model = tables.model_name(metrics["selected_model"])
    mark = "" if review.approved else " (unvalidated)"
    _diagnostic_note(review)
    cols = st.columns(4)
    cols[0].metric(
        f"{model}: test MAE{mark}",
        f"{gain['model']:.4f}",
        help="Mean absolute error, units per item-day, final test window.",
    )
    cols[1].metric(f"{model}: test RMSE{mark}", f"{metrics['test']['overall']['rmse']:.4f}")
    cols[2].metric(f"Seasonal Naive: test MAE{mark}", f"{gain['baseline']:.4f}")
    cols[3].metric(
        f"Improvement in MAE{mark}",
        f"{gain['percent']:.1f}%",
        delta=f"{gain['absolute']:.4f} units per item-day",
        delta_color="normal" if review.approved else "off",
        help="Lower error than Seasonal Naive on the final test window (one 28-day measurement).",
    )


def _header(run: ra.RunArtifacts, metrics: dict) -> None:
    selected = tables.model_name(metrics["selected_model"])
    params = tables.hyperparameters(metrics["selection"]["selected_hyperparameters"])
    st.caption(
        f"Run `{run.run_id}` · selected model **{selected}** ({params}) · model version "
        f"`{metrics['refit']['model_version']}` · {metrics['n_items']} products in store "
        f"**{product_names.store_label(metrics['store_id'])}** · horizon {metrics['horizon_days']} days. The selection is made "
        "by a fixed rule in code (lowest mean backtest MAE); no agent chooses or changes it."
    )


def _limitations(run: ra.RunArtifacts) -> None:
    card, _source = run.report_text(CARD)
    section = common.markdown_section(card, "Limitations") if card else None
    with st.expander("Model limitations and intended use", expanded=True):
        if section:
            common.named_markdown(section)
        else:
            st.markdown(
                "The model card with the limitations is not available for this run. In general: "
                "one store and 20 products; forecasts are expected values for human review, not "
                "orders; the final test is a single 28-day period."
            )
        st.caption(
            "The citation check proves that every number in an agent-written text is a computed "
            "fact; it does not prove that every conclusion is sound. A person must review the "
            "report and the model card."
        )


def _source_banner(source: str | None, what: str) -> None:
    if source == "agent":
        st.success(
            f"**Narrative written by the Model Evaluator agent.** Every number in it passed the "
            f"automatic citation check; the tables and technical sections of the {what} are "
            "written by Python."
        )
    elif source == "template":
        st.warning(
            f"**Fallback {what}.** The narrative was generated by the deterministic template "
            "(Python), not written by the Model Evaluator agent."
        )
    else:
        st.info(f"The source of this {what} is not recorded.")


def _backtest(metrics: dict, selected: str, theme: str | None) -> None:
    _banner("backtest")
    rows = tables.backtest_rows(metrics)
    _frame(rows)
    left, right = st.columns(2)
    left.altair_chart(charts.metric_bars(rows, "Mean MAE", selected, theme), width="stretch")
    right.altair_chart(
        charts.grouped_bars(
            tables.backtest_window_rows(metrics), "Window", "MAE", selected, theme, extra=("Dates",)
        ),
        width="stretch",
    )
    with st.expander(f"All {metrics['selection']['n_candidates']} tuning candidates"):
        st.caption("Each candidate was fitted on every window's own history; sorted by mean MAE.")
        _frame(tables.candidate_rows(metrics))


def _final_test(metrics: dict, selected: str, theme: str | None) -> None:
    _banner("test")
    test = metrics["test"]
    st.caption(
        f"Window {test['first_date']} to {test['last_date']} (days {test['first_day']} to "
        f"{test['last_day']}); the scored model was fitted through day {test['fitted_through_day']}. "
        f"The model behind the future forecast was refitted through day "
        f"{metrics['refit']['fitted_through_day']} and is **not evaluated**: it has no score of its own."
    )
    rows = tables.test_rows(metrics)
    _frame(rows)
    left, right = st.columns(2)
    left.altair_chart(charts.metric_bars(rows, "MAE", selected, theme), width="stretch")
    right.altair_chart(charts.metric_bars(rows, "RMSE", selected, theme), width="stretch")


def _by_group(metrics: dict, selected: str, theme: str | None) -> None:
    _banner("test")
    st.subheader("By demand group")
    _frame(tables.group_rows(metrics))
    st.altair_chart(
        charts.grouped_bars(
            tables.group_chart_rows(metrics), "Demand group", "MAE", selected, theme
        ),
        width="stretch",
    )
    st.caption(
        "MAE and RMSE can rank the two models differently in a group: RMSE penalizes large misses "
        "more. Read both columns."
    )
    st.subheader("By product")
    _frame(tables.item_rows(metrics))


def _actual_vs_predicted(run: ra.RunArtifacts, metrics: dict, theme: str | None) -> None:
    _banner("test")
    predictions, problems = run.predictions("test", metrics)
    if predictions is None:
        st.warning("The test forecast cannot be shown:\n\n" + "\n".join(f"- {p}" for p in problems))
        return
    groups = tables.item_groups(metrics)
    present = sorted(set(predictions["item_id"]))
    options = [g for g in tables.GROUPS if any(groups.get(i) == g for i in present)]
    chosen_groups = st.multiselect("Demand group", options, default=options)
    products = [i for i in present if groups.get(i) in chosen_groups]
    chosen = st.multiselect("Products", products, default=products, format_func=product_names.label)
    if not chosen:
        st.info("Choose at least one product.")
        return
    window = predictions[predictions["item_id"].isin(chosen)]
    predicted = window.groupby("forecast_date", as_index=False)["predicted_units"].sum()
    first, last = predicted["forecast_date"].min(), predicted["forecast_date"].max()
    try:
        actual = run_series.daily_sales(run, chosen, first, last)
    except run_series.SeriesError as exc:
        st.warning(f"Actual sales cannot be shown for this run: {exc}.")
        return
    long = pd.concat(
        [
            actual.rename(columns={"units": "Units"}).assign(Series="Actual"),
            predicted.rename(columns={"forecast_date": "date", "predicted_units": "Units"}).assign(
                Series="Predicted"
            ),
        ]
    )
    figure = charts.actual_vs_predicted(long, theme)
    st.pyplot(figure, clear_figure=True, width="stretch")
    st.caption(
        f"Sum over {len(chosen)} product(s), {first:%d %b %Y} to {last:%d %b %Y}, predictions of "
        f"{tables.model_name(metrics['selected_model'])} (fitted through day "
        f"{metrics['test']['fitted_through_day']}). Seasonal Naive predictions are not stored, so "
        "the baseline comparison is in the scores above. **Local project use only (T-04, D-27):** "
        "actual sales are shown as a picture, so there is no table, no data view and no download; "
        "the browser receives an image, not the values. A picture still shows the numbers, so this "
        "is not a data-protection guarantee."
    )


def _report(run: ra.RunArtifacts, name: str, what: str) -> None:
    text, source = run.report_text(name)
    if text is None:
        st.warning(f"This run has no `{name}`.")
        return
    _source_banner(source, what)
    common.named_markdown(text)


run = ui.page_header("Model Evaluation")
if run is not None:
    review = run.review()
    _status(review)
    metrics = _metrics(run)
    if metrics is not None:
        theme, selected = _theme(), tables.model_name(metrics["selected_model"])
        _header(run, metrics)
        _verdict(metrics, review)
        _kpis(metrics, review)
        _limitations(run)
        views = (
            lambda: _backtest(metrics, selected, theme),
            lambda: _final_test(metrics, selected, theme),
            lambda: _by_group(metrics, selected, theme),
            lambda: _actual_vs_predicted(run, metrics, theme),
            lambda: _report(run, REPORT, "evaluation report"),
            lambda: _report(run, CARD, "model card"),
        )
        for tab, view in zip(st.tabs(TABS), views, strict=True):
            with tab:
                _diagnostic_note(review)  # a tab may be read without the top of the page
                view()
