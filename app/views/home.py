"""Home: what the system does, the data scope, and the status of the selected run."""

from __future__ import annotations

import streamlit as st

from app import common, tables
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
    cols = st.columns(3)
    cols[0].metric("Store", scope.store_id)
    cols[1].metric("Products", len(scope.items))
    cols[2].metric("Forecast horizon", f"{scope.horizon_days} days")
    st.caption(
        f"Demand groups: {groups['high']} high, {groups['medium']} medium, {groups['low']} low "
        "(decision T-03). Split by day (T-09): "
        + "; ".join(f"{name} d_{r.first_day} to d_{r.last_day}" for name, r in scope.split.items())
        + ". Patterns and models use the training period only; the test period stays hidden."
    )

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


st.header("Selected run")
run = common.selected_run()
if run is not None:
    _flow_status(run)
    report = run.report
    if report is None:
        st.warning(
            "This run has no crew1_report.json: it is still running or stopped before the end."
        )
    else:
        status = report.get("status")
        (st.success if status == "completed" else st.error)(f"Crew 1 status: **{status}**")
        budget = report.get("llm_budget") or {}
        source = report.get("insights_source")
        cols = st.columns(3)
        cols[0].metric(
            "Insights written by",
            {"agent": "Business Analyst agent", "template": "Template (fallback)"}.get(
                source, "none"
            ),
        )
        cols[1].metric("LLM calls", f"{budget.get('calls', '?')} / {budget.get('max_calls', '?')}")
        cols[2].metric(
            "LLM tokens", f"{budget.get('tokens', 0):,} / {budget.get('max_tokens', 0):,}"
        )
        if report.get("fallback_reason"):
            st.info(f"Fallback reason: {report['fallback_reason']}")
        problems = report.get("problems") or []
        if problems:
            with st.expander(f"Problems recorded ({len(problems)})"):
                for p in problems:
                    st.write(f"- {p}")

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
