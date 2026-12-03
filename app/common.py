"""Shared helpers for the Streamlit pages: the runs folder and the selected run.

Pages get run outputs only through src/repositories/run_artifacts.py (read-only,
never the data rows, T-04). The run picker lives in the sidebar of
streamlit_app.py and stores the chosen run id in the session state.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import streamlit as st

from app import product_names
from src.repositories import run_artifacts as ra

RUNS_DIR_ENV = "RETAILAI_RUNS_DIR"  # optional; tests point it at a fixture folder
RUN_KEY = "run_id"
RUN_COMMAND = "uv run python -m src.crews.data_analyst_crew"


def runs_dir() -> Path:
    """The runs folder: RETAILAI_RUNS_DIR if set, else artifacts/runs."""
    return Path(os.environ.get(RUNS_DIR_ENV) or ra.DEFAULT_RUNS_DIR)


def run_label(run: ra.RunSummary) -> str:
    """How a run appears in the picker."""
    when = f"{run.started_at:%Y-%m-%d %H:%M} UTC" if run.started_at else run.run_id
    return f"{when} · {run.status}"


def selected_run() -> ra.RunArtifacts | None:
    """The run chosen in the sidebar, or None (with a message) if there is none."""
    run_id = st.session_state.get(RUN_KEY)
    if not run_id:
        no_runs_message()
        return None
    try:
        return ra.load_run(run_id, runs_dir())
    except ra.RunNotFound as exc:
        st.error(f"The selected run cannot be opened: {exc}")
        return None


def no_runs_message() -> None:
    st.info(
        "No pipeline run found yet. Run the Data Analyst Crew once (it calls the OpenAI API, "
        "so only with the team's approval), then reload this page:"
    )
    st.code(RUN_COMMAND, language="bash")


def missing_files_message(run: ra.RunArtifacts, names: list[str]) -> bool:
    """Show a warning for missing or unreadable files; True if all are usable."""
    missing = [n for n in names if not run.present.get(n, (run.path / n).is_file())]
    unreadable = {n: e for n, e in run.errors.items() if n in names}
    if missing:
        st.warning(f"This run has no {', '.join(missing)}. The run may have stopped early.")
    for name, error in unreadable.items():
        st.warning(f"{name} {error}.")
    return not missing and not unreadable


# --- LLM-written text on screens ---------------------------------------------------------------
# The citation checks prove that numbers are cited facts; they do not look at Markdown links or
# images. A page that shows agent text (insights.md, evaluation_report.md, model_card.md) must pass
# it through `plain_markdown` first, so agent text can never make the browser load an external
# image or offer a link to follow. Raw HTML is already shown as text by st.markdown (never pass
# unsafe_allow_html=True).

_FENCE = re.compile(r"(^```.*?^```[ \t]*$)", re.DOTALL | re.MULTILINE)
_TARGET = (
    r"(?:\((?:[^()]|\([^()]*\))*\)|\[[^\]]*\])"  # (url) with one level of nested ( ), or [ref]
)
_IMAGE = re.compile(r"!\[([^\]\n]{0,300})\]\s*" + _TARGET)  # bounded: no quadratic scans
_LINK = re.compile(r"\[([^\]\n]{1,300})\]\s*" + _TARGET)
_REFERENCE = re.compile(r"^[ \t]{0,3}\[[^\]]+\]:[ \t]*\S.*$", re.MULTILINE)
_AUTOLINK = re.compile(r"<(?:[a-z][a-z0-9+.\-]*:[^>\s]*|[^>\s@]+@[^>\s]+)>", re.IGNORECASE)
_BARE_URL = re.compile(r"(?:\b[a-z][a-z0-9+.\-]*://|\bwww\.)[^\s<>)\]]+", re.IGNORECASE)
LINK_REMOVED = "(link removed)"


def plain_markdown(text: str) -> str:
    """Agent Markdown without images, links, link definitions and URLs; headings, lists,
    emphasis, tables and fact citations like `[F12]` stay. Code fences are returned unchanged
    (st.markdown shows them as code)."""
    parts = _FENCE.split(text)
    for i in range(0, len(parts), 2):  # even parts are outside code fences
        part = _REFERENCE.sub("", parts[i])
        part = _IMAGE.sub(lambda m: m.group(1) or "(image removed)", part)
        part = _LINK.sub(lambda m: m.group(1), part)
        part = _AUTOLINK.sub(LINK_REMOVED, part)
        parts[i] = _BARE_URL.sub(LINK_REMOVED, part)
    return "".join(parts)


def markdown_section(text: str, title: str) -> str | None:
    """The body of the `## <title>` section of a Markdown text (up to the next `##` heading), or
    None if there is none or it is empty. Headings inside code fences are ignored. The result is
    still agent-influenced text: show it only through `plain_markdown`."""
    wanted = title.strip().lower()
    body: list[str] = []
    found = in_fence = False
    for line in text.split("\n"):
        is_fence = line.lstrip().startswith("```")
        if not in_fence and not is_fence and line.startswith("## "):
            if found:
                break
            found = line[3:].strip().lower() == wanted
            continue
        if is_fence:
            in_fence = not in_fence
        if found:
            body.append(line)
    return "\n".join(body).strip() or None


# --- synthetic names (D-28) ---------------------------------------------------------------------


def product_key(item_ids, title: str, expanded: bool = False) -> None:
    """A table from product ids to their synthetic names, in an expander."""
    if not item_ids:
        return
    with st.expander(title, expanded=expanded):
        st.dataframe(
            [{"Product": product_names.name(i), "Product ID": i} for i in item_ids],
            hide_index=True,
            width="stretch",
        )
        st.caption(product_names.NOTE)


def store_key(text: str) -> None:
    """A line naming the stores whose ids appear in a text (safe inside an expander)."""
    stores = product_names.mentioned_stores(text)
    if stores:
        named = ", ".join(product_names.store_label(s) for s in stores)
        st.caption(f"Store in this text: {named}. {product_names.NOTE}")


def mentioned_names(text: str) -> None:
    """Keys below a report text, which itself keeps the ids and citations unchanged."""
    store_key(text)
    product_key(product_names.mentioned(text), "Products mentioned (synthetic names)")
