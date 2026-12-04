"""Home: what the system does, the data scope, and the status of the selected run."""

from __future__ import annotations

import streamlit as st

from app import common, crew_status, product_names, tables
from src.data.scope import ScopeError, load_scope
from src.repositories import run_artifacts as ra

PIPELINE = """
digraph {
  rankdir=LR; node [shape=box, style="rounded,filled", fillcolor="#eef2f7", fontname="sans-serif"];
  raw [label="M5 files\\n(local, Kaggle)"];
  c1 [label="Crew 1: Data Analyst\\nValidator · Cleaner · Business Analyst"];
  g1 [label="Gate 1\\ncontract check", shape=diamond, fillcolor="#fff4d6"];
  c2 [label="Crew 2: Data Scientist\\nFeature Engineer · Model Trainer · Model Evaluator"];
  g2 [label="Gate 2\\nforecast check", shape=diamond, fillcolor="#fff4d6"];
  ui [label="This app"];
  raw -> c1 -> g1 -> c2 -> g2 -> ui; c1 -> ui [style=dashed];
}
"""
FILE_LABELS = {
    "quality_report.json": "Validation report",
    "clean_data.csv": "Clean data (not shown here: data rows stay local)",
    "cleaning_log.json": "Cleaning log",
    "eda_report.html": "EDA report",
    "eda_summary.json": "EDA facts",
    "insights.md": "Business insights",
    "dataset_contract.json": "Dataset contract",
    "contract_check.json": "Contract check (Gate 1 rules)",
}
CREW2_LABELS = {
    "features.csv": "Features (not shown here: data rows stay local)",
    "contract_recheck.json": "Contract re-check before features",
    "model.joblib": "Fitted models (never loaded by this app)",
    "metrics.json": "Evaluation scores",
    "test_forecast.csv": "Forecast for the test window",
    "forecast.csv": "Forecast for the next 28 days",
    "evaluation_report.md": "Evaluation report",
    "model_card.md": "Model card",
}

st.title("RetailAI: sales intelligence")
st.write(
    "Multi-agent analysis and 28-day sales forecasting on the Kaggle M5 (Walmart) dataset. "
    "A team of AI agents validates and cleans the data, explains demand patterns and writes "
    "a data contract; a second team trains and evaluates the forecasting models and forecasts "
    "the next 28 days, and a Flow runs both teams and checks the results between them. Every "
    "number on these pages comes from deterministic Python, not from the AI."
)
st.graphviz_chart(PIPELINE)

st.header("Data scope")
try:
    scope = load_scope()
except ScopeError as exc:
    st.error(f"The data scope cannot be read: {exc}")
else:
    groups = {g: sum(1 for v in scope.items.values() if v == g) for g in ("high", "medium", "low")}
    cols = st.columns([2, 1, 1])  # the store label is the longest value
    cols[0].metric("Store", product_names.store_label(scope.store_id))
    cols[1].metric("Products", len(scope.items))
    cols[2].metric("Forecast horizon", f"{scope.horizon_days} days")
    st.caption(
        f"Demand groups: {groups['high']} high, {groups['medium']} medium, {groups['low']} low "
        "(decision T-03). Split by day (T-09): "
        + "; ".join(f"{name} d_{r.first_day} to d_{r.last_day}" for name, r in scope.split.items())
        + "."
    )
    fitted, test = scope.split["validation"].last_day, scope.split["test"]
    st.caption(
        "Product selection (T-03) and the exploratory analysis use the training period only. The "
        f"tested model was fitted through day {fitted} and scored once on days {test.first_day} "
        f"to {test.last_day}; the model behind the future forecast was refitted through day "
        f"{test.last_day} and has no score of its own."
    )
    with st.expander("Product names (synthetic)"):
        st.dataframe(
            [
                {
                    "Product": product_names.name(row["item"]),
                    "Product ID": row["item"],
                    "Category": product_names.category_label(row["category"]),
                    "Department": product_names.department_label(row["department"]),
                    "Demand group": row["demand_group"],
                }
                for row in tables.item_catalog(list(scope.items), scope.items)
            ],
            hide_index=True,
            width="stretch",
        )
        st.caption(product_names.NOTE)

FLOW_COMMAND = "uv run python -m src.flows.retailai_flow"


def _flow_status(run: ra.RunArtifacts) -> None:
    """The Flow's own record of the run: result, validation and warnings."""
    st.subheader("Flow")
    if not run.has(ra.FLOW_REPORT_FILE):
        st.caption("This run was not made by the Flow, so it has no gate results.")
        return
    state, why = run.validation()
    report = run.json(ra.FLOW_REPORT_FILE)
    if state == ra.FAILED:
        st.error(f"**Not validated.** {why}")
    elif report and report.get("status") == "COMPLETED_WITH_WARNINGS":
        st.warning(why)
    else:
        st.success(why)
    if not report:
        return
    gates = report.get("gates")
    if isinstance(gates, dict) and gates:
        st.dataframe(
            [
                {"Gate": name, "Result": tables.status_label(g.get("status"))}
                for name, g in gates.items()
                if isinstance(g, dict)
            ],
            hide_index=True,
            width="stretch",
        )
    notes = [*(report.get("errors") or []), *(report.get("warnings") or [])]
    for note in notes:
        st.write(common.plain_markdown(f"- {note}"))


def _crew2_outputs(run: ra.RunArtifacts) -> None:
    st.subheader("Crew 2 outputs")
    present = {name: run.has(name) for name in ra.CREW2_FILES}
    if not any(present.values()):
        st.caption("This run has no Data Scientist Crew outputs.")
        return
    st.dataframe(
        [
            {"File": name, "What it is": CREW2_LABELS[name], "Present": present[name]}
            for name in ra.CREW2_FILES
        ],
        hide_index=True,
        width="stretch",
    )


def _lines(title: str, lines: list[str]) -> None:
    if lines:
        with st.expander(f"{title} ({len(lines)})"):
            for line in lines:
                st.write(common.plain_markdown(f"- {line}"))


def _crew(view: crew_status.CrewView) -> None:
    """One crew's execution record; both crews are drawn by this function."""
    st.subheader(view.title)
    getattr(st, view.level)(common.plain_markdown(view.message))
    if view.details:
        cols = st.columns(3)
        cols[0].metric(view.source_label, view.source)
        cols[1].metric("LLM calls", view.calls)
        cols[2].metric("LLM tokens", view.tokens)
        if view.allocation:
            st.caption(view.allocation)
        if view.fallback:
            st.info(common.plain_markdown(f"Fallback reason: {view.fallback}"))
        if view.stop_reason:
            st.warning(common.plain_markdown(f"LLM budget stop: {view.stop_reason}"))
    for note in view.notes:
        st.warning(common.plain_markdown(note))
    _lines("Problems recorded", view.problems)
    _lines("Tool failures", view.tool_failures)


def _total(view: crew_status.TotalView) -> None:
    st.subheader("Total Flow usage")
    if view.message:
        getattr(st, view.level)(common.plain_markdown(view.message))
    if view.calls is None:
        return
    cols = st.columns(3)
    cols[0].metric("Total LLM calls", view.calls)
    cols[1].metric("Total LLM tokens", view.tokens)
    st.caption(view.remaining)
    st.dataframe(view.rows, hide_index=True, width="stretch")
    for note in view.notes:
        st.warning(common.plain_markdown(note))


st.header("Selected run")
run = common.selected_run()
if run is not None:
    _flow_status(run)
    reads = crew_status.read_reports(run)
    for stage in crew_status.STAGES:
        _crew(crew_status.crew_view(stage, reads))
    _total(crew_status.total_view(reads))

    st.subheader("Crew 1 outputs")
    st.dataframe(
        [
            {"File": name, "What it is": FILE_LABELS[name], "Present": run.present[name]}
            for name in ra.CREW1_FILES
        ],
        hide_index=True,
        width="stretch",
    )
    _crew2_outputs(run)

st.header("Run the pipeline")
st.write(
    "Runs are started from the command line; the app has no run button. A run calls the OpenAI "
    "API and costs tokens, so start one only with the team's approval. The whole pipeline (both "
    "crews and the gates):"
)
st.code(FLOW_COMMAND, language="bash")
st.write("Only the Data Analyst Crew:")
st.code(common.RUN_COMMAND, language="bash")
