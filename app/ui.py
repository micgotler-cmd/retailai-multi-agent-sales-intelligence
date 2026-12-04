"""Shared UI components (UI/UX redesign part 1, E-2 and E-3; docs/ui-ux-redesign-plan.md).

Presentation only. A component receives values that the pages already have (a loaded run,
its `review()`, numbers read from run files) and draws them the same way on every page. No
component reads a file, decides whether a run is validated or computes a statistic: the
validation state comes from `RunArtifacts.review()`, and any text from a run file goes
through `plain_markdown`. A state is never shown by color alone: every badge has an icon and
a word.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import streamlit as st

from app import common, product_names
from src.data.scope import ScopeError, load_scope
from src.repositories import run_artifacts as ra


@dataclass(frozen=True)
class BadgeStyle:
    label: str
    icon: str
    color: str


# One style per review state of RunArtifacts.review(); the word carries the meaning.
REVIEW_BADGES = {
    ra.VALIDATED: BadgeStyle("Validated", ":material/verified:", "green"),
    ra.VALIDATED_WITH_WARNINGS: BadgeStyle(
        "Validated with warnings", ":material/warning:", "orange"
    ),
    ra.UNVALIDATED: BadgeStyle("Not validated by the Flow", ":material/help:", "gray"),
    ra.INCOMPLETE: BadgeStyle("Not finished", ":material/hourglass_empty:", "gray"),
    ra.FAILED: BadgeStyle("Failed validation", ":material/error:", "red"),
}
UNKNOWN_BADGE = BadgeStyle("Status unknown", ":material/help:", "gray")

# Where a number or chart comes from (C-4). Each kind has one fixed wording.
PROVENANCE = {
    "actual": "Actual sales (training data, sums only)",
    "forecast": "Forecast (model prediction)",
    "computed": "Computed from the run's files",
    "synthetic": "Synthetic (fictional label or demo policy)",
    "simulation": "Simulation (hypothetical, not a result)",
}

# One wording per empty or unavailable case (C-8).
EMPTY_STATES = {
    "missing": ("This run has no {what}.", "info"),
    "failed": ("{what} is not shown because this run failed validation.", "error"),
    "not_run": ("{what} has not been produced for this run.", "info"),
    "unavailable": ("{what} is unavailable for this run.", "warning"),
}


def store_name() -> str:
    """The store of the approved scope with its fictional display name (D-28)."""
    try:
        return product_names.store_label(load_scope().store_id)
    except ScopeError:
        return "store unknown"


def run_time(run_id: str) -> str:
    """The start time a run id carries, as shown in the run picker."""
    match = ra.RUN_ID_TIME.match(run_id)
    if not match:
        return run_id
    try:
        started = datetime.strptime(match.group(1), "%Y%m%d-%H%M%S")
    except ValueError:
        return run_id
    return f"{started:%Y-%m-%d %H:%M} UTC"


def status_badge(review: ra.Review | None) -> None:
    """The run's validation state as a badge (icon and word), with the reason on hover."""
    style = REVIEW_BADGES.get(review.state, UNKNOWN_BADGE) if review else UNKNOWN_BADGE
    reason = common.plain_markdown(review.message) if review else None
    st.badge(style.label, icon=style.icon, color=style.color, help=reason)


def page_header(title: str) -> ra.RunArtifacts | None:
    """Title, store, run and validation badge, the same on every page (E-3).

    Returns the selected run, or None after the page's usual "no run" message.
    """
    st.title(title)
    run = common.selected_run()
    if run is None:
        return None
    left, right = st.columns([3, 1], vertical_alignment="center")
    left.caption(f"{store_name()} · Run {run_time(run.run_id)} (`{run.run_id}`)")
    with right:
        status_badge(run.review())
    return run


def provenance(kind: str) -> str:
    """The fixed label for where a value comes from; unknown kinds are refused."""
    if kind not in PROVENANCE:
        raise ValueError(f"Unknown provenance {kind!r}; use one of {sorted(PROVENANCE)}")
    return PROVENANCE[kind]


def kpi_tile(label: str, value: str, kind: str, delta: str | None = None, source: str = "") -> None:
    """A key figure in a bordered tile with its provenance (and source file) on hover (C-1)."""
    note = provenance(kind) + (f" · {source}" if source else "")
    st.metric(label, value, delta=delta, help=note, border=True)


def empty_state(kind: str, what: str) -> None:
    """One wording for a missing, failed, not produced or unavailable result (C-8)."""
    if kind not in EMPTY_STATES:
        raise ValueError(f"Unknown empty state {kind!r}")
    template, level = EMPTY_STATES[kind]
    getattr(st, level)(template.format(what=what))
