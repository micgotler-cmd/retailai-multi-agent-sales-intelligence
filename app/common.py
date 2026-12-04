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

# A code block opened by exactly ``` at the start of a line, and its closing line.
_FENCE = re.compile(r"(^```(?!`)[^`\n]*$.*?^[ \t]{0,3}`{3,}[ \t]*$)", re.DOTALL | re.MULTILINE)
# Constructs in which our reading of ``` could differ from Markdown's (~~~ blocks, HTML blocks).
_UNSURE = re.compile(r"^[ \t]{0,3}(?:~~~|<)", re.MULTILINE)
_CITATION = r"F\d{1,4}(?:[ \t]*,[ \t]*F\d{1,4}){0,20}"  # the inside of [F12] or [F1, F2]
# A link target follows its text with nothing in between (Markdown allows no space): (url) with
# one level of nested ( ), or [ref].
_INLINE = r"\((?:[^()]|\([^()]*\))*\)"
_IMAGE = re.compile(
    rf"!\[([^\]\n]{{0,300}})\](?:{_INLINE}|\[[^\]]*\])"  # bounded: no quadratic scans
)
# A citation is never a link text to unwrap, nor a [ref] target to drop.
_LINK = re.compile(
    rf"\[(?!{_CITATION}\])([^\]\n]{{1,300}})\](?:{_INLINE}|\[(?!{_CITATION}\])[^\]]*\])"
)
_REFERENCE = re.compile(rf"^[ \t]{{0,3}}\[(?!{_CITATION}\])[^\]]+\]:[ \t]*\S.*$", re.MULTILINE)
_AUTOLINK = re.compile(r"<(?:[a-z][a-z0-9+.\-]*:[^>\s]*|[^>\s@]+@[^>\s]+)>", re.IGNORECASE)
_BARE_URL = re.compile(r"(?:\b[a-z][a-z0-9+.\-]*://|\bwww\.)[^\s<>)\]]+", re.IGNORECASE)
LINK_REMOVED = "(link removed)"


def plain_markdown(text: str) -> str:
    """Agent Markdown without images, links, link definitions and URLs; headings, lists,
    emphasis, tables, fact citations like `[F12]` and the text around them stay. Code blocks
    are returned unchanged (st.markdown shows them as code)."""
    parts = [text] if _UNSURE.search(text) else _FENCE.split(text)
    for i in range(0, len(parts), 2):  # even parts are outside code blocks
        part = _REFERENCE.sub("", parts[i])
        part = _IMAGE.sub(lambda m: m.group(1) or "(image removed)", part)
        part = _LINK.sub(lambda m: m.group(1), part)
        part = _AUTOLINK.sub(LINK_REMOVED, part)
        part = _BARE_URL.sub(LINK_REMOVED, part)
        # The guarantee behind the rules above: an inline link or image needs "](", and a link
        # definition (which a [text] or [text][ref] link needs) needs "]:". Neither is left.
        parts[i] = part.replace("](", "] (").replace("]:", "]\\:")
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


def split_sections(text: str) -> tuple[str, list[tuple[str, str]]]:
    """A Markdown text cut at its `## ` headings: the part before the first one, then each
    (heading, body) in order. Nothing is dropped: the intro, the headings and the bodies
    together hold every line of the text. Headings inside code fences are ignored. The parts
    are still agent-influenced text: show them only through `plain_markdown`."""
    intro: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    in_fence = False
    for line in text.split("\n"):
        is_fence = line.lstrip().startswith("```")
        if not in_fence and not is_fence and line.startswith("## "):
            sections.append((line[3:].strip(), []))
            continue
        if is_fence:
            in_fence = not in_fence
        (sections[-1][1] if sections else intro).append(line)
    return "\n".join(intro).strip(), [(t, "\n".join(b).strip()) for t, b in sections]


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


def named_markdown(text: str) -> None:
    """A saved text on screen: safe Markdown with names added next to the codes. The file is
    not changed, and numbers and citations stay as written."""
    st.markdown(product_names.annotate(plain_markdown(text)))
    if product_names.annotate(text) != text:
        st.caption(product_names.ADDED_ON_SCREEN)


def named_rows(rows: list[dict], *columns: str) -> list[dict]:
    """Display rows with names added next to the codes in the given text columns."""
    return [
        row | {c: product_names.annotate(str(row[c])) for c in columns if row.get(c)}
        for row in rows
    ]
