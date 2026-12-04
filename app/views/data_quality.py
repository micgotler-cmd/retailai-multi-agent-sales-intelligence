"""Data Quality: validation results, cleaning actions, field summary and the Gate 1 rules.

Shows only the reports written by the deterministic tools (aggregates and
counts), never data rows (T-04).
"""

from __future__ import annotations

import streamlit as st

from app import common, product_names, tables, ui

FILES = ["quality_report.json", "cleaning_log.json", "dataset_contract.json", "contract_check.json"]

run = ui.page_header("Data Quality")
if run is not None:
    st.caption(
        "Results of Agent 1 (Data Validator) and Agent 2 (Data Cleaner). Every check and count "
        "was computed by deterministic Python; no data rows are shown."
    )
    quality, log, contract, check = (run.json(name) for name in FILES)
    common.missing_files_message(run, FILES)  # after reading, so broken files are listed too

    # --------------------------------------------- summary first (redesign E-10)
    q_status = quality.get("status") if quality else None
    c_status = check.get("status") if check else None
    open_validation = quality is None or q_status != "pass"
    open_gate = check is None or c_status != "pass"
    q_sum = (quality or {}).get("summary") or {}
    rules = (check or {}).get("checks") or []
    cols = st.columns(3)
    with cols[0]:
        ui.kpi_tile(
            "Validation of the raw files",
            tables.status_label(q_status) if quality else "missing",
            "computed",
            source="quality_report.json",
        )
        if quality:
            st.caption(
                f"{q_sum.get('passed', '?')} of {q_sum.get('checks', '?')} checks passed, "
                f"{q_sum.get('warnings', '?')} warning(s), {q_sum.get('failed', '?')} failed"
            )
    with cols[1]:
        rows_in = (log or {}).get("rows_in")
        rows_out = (log or {}).get("rows_out")
        ui.kpi_tile(
            "Cleaning",
            f"{rows_out:,} rows" if isinstance(rows_out, int) else "missing",
            "computed",
            source="cleaning_log.json",
        )
        if isinstance(rows_in, int) and isinstance(rows_out, int):
            st.caption(f"{rows_in:,} rows in, {rows_in - rows_out:,} removed by the T-13 rules")
    with cols[2]:
        ui.kpi_tile(
            "Gate 1: contract check",
            tables.status_label(c_status) if check else "missing",
            "computed",
            source="contract_check.json",
        )
        if check:
            passed = sum(r.get("status") == "pass" for r in rules)
            st.caption(f"{passed} of {len(rules)} rules passed")
    st.caption("Open a section for the details; a section with a problem opens by itself.")

    # ------------------------------------------------------------ validation
    with st.expander("1. Validation of the raw M5 files", expanded=open_validation):
        if quality is None:
            st.caption("No validation report.")
        else:
            summary = quality.get("summary") or {}
            status = quality.get("status")
            (st.success if status == "pass" else st.error)(
                f"Validation status: **{status}**. Store "
                f"{product_names.store_label(quality.get('store_id', '?'))}, "
                f"{quality.get('items_in_scope', '?')} products in scope."
            )
            cols = st.columns(4)
            cols[0].metric("Checks", summary.get("checks", "?"))
            cols[1].metric("Passed", summary.get("passed", "?"))
            cols[2].metric("Warnings", summary.get("warnings", "?"))
            cols[3].metric("Failed", summary.get("failed", "?"))
            st.dataframe(
                common.named_rows(tables.check_rows(quality), "Result"),
                hide_index=True,
                width="stretch",
            )
            if summary.get("blocking_failures"):
                st.error("Blocking failures: " + ", ".join(summary["blocking_failures"]))

    # -------------------------------------------------------------- cleaning
    with st.expander("2. Cleaning (rules T-13)", expanded=log is None):
        if log is None:
            st.caption("No cleaning log.")
        else:
            rows_in, rows_out = log.get("rows_in"), log.get("rows_out")
            cols = st.columns(3)
            cols[0].metric("Rows in", f"{rows_in:,}" if isinstance(rows_in, int) else "?")
            cols[1].metric("Rows out", f"{rows_out:,}" if isinstance(rows_out, int) else "?")
            cols[2].metric("Period", f"{log.get('first_date', '?')} to {log.get('last_date', '?')}")
            st.dataframe(
                common.named_rows(tables.action_rows(log), "Result", "Rule"),
                hide_index=True,
                width="stretch",
            )
            st.markdown("**First sale and rows dropped per product**")  # no box inside a box
            st.dataframe(tables.first_sale_rows(log), hide_index=True, width="stretch")

    # ------------------------------------------------------- field summary
    with st.expander("3. Fields and missing values (dataset contract)", expanded=contract is None):
        if contract is None:
            st.caption("No dataset contract.")
        else:
            granularity = contract.get("granularity") or {}
            if granularity.get("row"):
                st.write(
                    f"One row is **{granularity['row']}**, {granularity.get('per_item_range', '')}."
                )
            columns = ("Description", "Allowed values / range", "Missing values")
            st.dataframe(
                common.named_rows(tables.field_rows(contract), *columns),
                hide_index=True,
                width="stretch",
            )
            col1, col2 = st.columns(2)
            with col1:
                st.subheader("Assumptions")
                for item in contract.get("assumptions") or []:
                    st.write(f"- {product_names.annotate(str(item))}")
            with col2:
                st.subheader("Limitations")
                for item in contract.get("limitations") or []:
                    st.write(f"- {product_names.annotate(str(item))}")

    # ---------------------------------------------------------- Gate 1
    with st.expander("4. Gate 1: clean data against the contract", expanded=open_gate):
        if check is None:
            st.caption("No contract check.")
        else:
            status = check.get("status")
            (st.success if status == "pass" else st.error)(
                f"Contract check: **{status}**. The Data Scientist Crew may use this data only if "
                "every rule passes."
            )
            st.dataframe(
                common.named_rows(tables.check_rows(check), "Result"),
                hide_index=True,
                width="stretch",
            )
            if check.get("failed_rules"):
                st.error("Failed rules: " + ", ".join(check["failed_rules"]))
