"""Overview (Business): what the system does, the data scope and the selected run at a glance.

The technical record of a run (Flow, gates, crews, LLM usage, files, commands) is on the
Pipeline & architecture page (Operations). Nothing here computes a number or starts a run.
"""

from __future__ import annotations

import streamlit as st

from app import common, crew_status, product_names, tables, ui
from src.data.scope import ScopeError, load_scope

# Where to go next, by question (E-1: business pages first, evidence one click away).
LINKS = [
    (
        "views/forecast.py",
        "Forecast",
        ":material/trending_up:",
        "What will sell in the next 28 days?",
    ),
    (
        "views/insights.py",
        "Business Insights",
        ":material/lightbulb:",
        "When and where is demand higher?",
    ),
    (
        "views/model_evaluation.py",
        "Model Evaluation",
        ":material/monitoring:",
        "How accurate is the forecast?",
    ),
    ("views/data_quality.py", "Data Quality", ":material/fact_check:", "Can the data be trusted?"),
    (
        "views/pipeline.py",
        "Pipeline & architecture",
        ":material/account_tree:",
        "How did this run go, step by step?",
    ),
]

run = ui.page_header("RetailAI: sales intelligence")
st.write(
    "Multi-agent analysis and 28-day sales forecasting on the Kaggle M5 (Walmart) dataset. "
    "A team of AI agents validates and cleans the data, explains demand patterns and writes "
    "a data contract; a second team trains and evaluates the forecasting models and forecasts "
    "the next 28 days, and a Flow runs both teams and checks the results between them. Every "
    "number on these pages comes from deterministic Python, not from the AI."
)

if run is not None:
    st.header("This run at a glance")
    reads = crew_status.read_reports(run)
    cols = st.columns(len(crew_status.STAGES))
    for col, stage in zip(cols, crew_status.STAGES, strict=True):
        view = crew_status.crew_view(stage, reads)
        with col, st.container(border=True):
            st.markdown(f"**{view.title}**")
            getattr(st, view.level)(common.plain_markdown(view.message))
    st.caption("The full record (Flow, gates, LLM usage, files) is on Pipeline & architecture.")

st.header("Where to look")
cols = st.columns(len(LINKS))
for col, (page, label, icon, question) in zip(cols, LINKS, strict=True):
    with col, st.container(border=True):
        st.page_link(page, label=label, icon=icon)
        st.caption(question)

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
