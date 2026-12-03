"""What the Home page says about each crew's execution and the Flow's total LLM usage.

Pure functions over `crew1_report.json`, `crew2_report.json` and `flow_report.json`. They
copy recorded values and compare them; they never fill a gap. A number that no report holds
is "not recorded", and a zero appears only when a final report really says zero. Texts from
reports must be shown through `app.common.plain_markdown`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from src.repositories import run_artifacts as ra

NOT_RECORDED = "not recorded"
STAGES = ("crew1", "crew2")
# Order of the Flow's stages, to tell "never reached" from "failed here or later".
FLOW_STAGES = ("ingestion", "crew1", "gate1", "crew2", "gate2", "finish")
FLOW_ENDED = (*ra.FLOW_PASSED_STATUSES, "FAILED")


@dataclass(frozen=True)
class _Crew:
    number: int
    title: str
    report: str
    source_key: str
    source_label: str
    agent: str
    files: tuple[str, ...]


CREWS = {
    "crew1": _Crew(
        1,
        "Crew 1: Data Analyst",
        ra.REPORT_FILE,
        "insights_source",
        "Insights written by",
        "Business Analyst agent",
        ra.CREW1_FILES,
    ),
    "crew2": _Crew(
        2,
        "Crew 2: Data Scientist",
        ra.CREW2_REPORT_FILE,
        "narrative_source",
        "Reports written by",  # the evaluation report and the model card are written together
        "Model Evaluator agent",
        ra.CREW2_FILES,
    ),
}


@dataclass(frozen=True)
class Reports:
    """The three execution reports of a run, and which crews left output files."""

    flow: ra.ReportRead
    crews: dict[str, ra.ReportRead]
    has_outputs: dict[str, bool]


@dataclass
class CrewView:
    title: str
    level: str  # "success", "info", "warning" or "error": the Streamlit message to use
    message: str
    details: bool = False  # whether the metrics are shown
    source_label: str = ""
    source: str = NOT_RECORDED
    calls: str = NOT_RECORDED
    tokens: str = NOT_RECORDED
    allocation: str | None = None
    fallback: str | None = None
    stop_reason: str | None = None
    notes: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    tool_failures: list[str] = field(default_factory=list)


@dataclass
class TotalView:
    level: str = "info"
    message: str | None = None
    calls: str | None = None  # None: no total is shown
    tokens: str | None = None
    remaining: str = ""
    rows: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def read_reports(run: ra.RunArtifacts) -> Reports:
    return Reports(
        run.report_file(ra.FLOW_REPORT_FILE),
        {stage: run.report_file(crew.report) for stage, crew in CREWS.items()},
        {stage: any(run.has(name) for name in crew.files) for stage, crew in CREWS.items()},
    )


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value) -> list:
    return value if isinstance(value, list) else []


def _count(value) -> int | None:
    """A recorded, non-negative whole number, else None."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _text(value: int | None) -> str:
    return NOT_RECORDED if value is None else f"{value:,}"


def _of(used: int | None, cap: int | None) -> str:
    if used is None and cap is None:
        return NOT_RECORDED
    return f"{_text(used)} / {_text(cap)}"


def _refusal(flow: dict, stage: str) -> str | None:
    for entry in _list(_dict(flow.get("budget")).get("refusals")):
        if _dict(entry).get("stage") == stage:
            return str(entry.get("reason") or NOT_RECORDED)
    return None


def _flow_ended(flow: dict) -> bool:
    return flow.get("report_state") == "final" and flow.get("status") in FLOW_ENDED


def _missing(stage: str, reports: Reports) -> CrewView:
    """What to say when a crew has no report."""
    crew = CREWS[stage]
    name = f"Crew {crew.number}"
    view = CrewView(crew.title, "info", "")
    flow = reports.flow.data
    if flow is not None:
        refusal = _refusal(flow, stage)
        failed = flow.get("failed_stage")
        if refusal:
            view.level, view.message = "warning", f"{name} was **not started**: {refusal}"
        elif stage in _dict(flow.get("crews")):
            view.level = "error"
            view.message = f"The Flow records that {name} ran, but `{crew.report}` is missing."
        elif failed == stage:
            view.level = "error"
            view.message = f"{name} **failed** in the Flow and wrote no execution report."
        elif failed in FLOW_STAGES and FLOW_STAGES.index(failed) < FLOW_STAGES.index(stage):
            view.message = f"{name} was **not started**: the Flow stopped at stage {failed}."
        elif not _flow_ended(flow):
            view.message = (
                f"{name} has no execution report: the Flow did not finish (or is still running)."
            )
        else:
            view.level = "warning"
            view.message = f"{name} has no execution report (`{crew.report}`)."
    elif reports.has_outputs[stage]:
        view.level = "warning"
        view.message = (
            f"This run has {name} files but no execution report (`{crew.report}`), so its "
            "status and usage are not recorded."
        )
    elif stage == "crew1":
        view.level = "warning"
        view.message = (
            f"This run has no {crew.report}: it is still running or stopped before the end."
        )
    else:
        view.message = f"{name} was not run for this run."
    return view


def _status(stage: str, status, flow: ra.ReportRead) -> tuple[str, str]:
    """The banner of a crew with a report. Green only if nothing later contradicts it."""
    name = f"Crew {CREWS[stage].number}"
    if status == "failed":
        return "error", f"{name} status: **failed**"
    if status == "running":
        return "warning", f"{name} **did not finish** (or is still running)."
    if status != "completed":
        return "warning", f"{name} status: **{status or NOT_RECORDED}**"
    if flow.state in (ra.UNREADABLE, ra.FOREIGN):
        return "warning", f"{name} **finished**, but the Flow report cannot be checked."
    if flow.data is not None:
        if flow.data.get("status") == "FAILED":
            stage_name = flow.data.get("failed_stage") or NOT_RECORDED
            return "warning", (
                f"{name} **finished**; the run then failed at stage {stage_name}, so the run is "
                "not validated."
            )
        if not _flow_ended(flow.data):
            return "warning", f"{name} **finished**; the Flow has not finished."
    return "success", f"{name} status: **completed**"


def _allocation(stage: str, budget: dict, flow: ra.ReportRead) -> str | None:
    calls, tokens = _count(budget.get("max_calls")), _count(budget.get("max_tokens"))
    if calls is None and tokens is None:
        return None
    if flow.state == ra.MISSING:
        return (
            "This run was not made by the Flow, so these caps are the crew's own, not a share "
            "of a Flow budget."
        )
    if flow.data is None:
        return None
    if stage == "crew1":
        return "Crew 1 starts with the whole Flow budget."
    return (
        f"Crew 2 gets what Crew 1 left of the Flow budget: {_text(calls)} calls, "
        f"{_text(tokens)} tokens."
    )


def _used(flow: dict, stage: str) -> tuple[int | None, int | None]:
    entry = _dict(_dict(_dict(flow.get("budget")).get("used_by_stage")).get(stage))
    return _count(entry.get("calls")), _count(entry.get("tokens"))


def _disagreements(stage: str, report: dict, flow: dict) -> list[str]:
    """Where the crew report and the Flow report differ. Both are shown; neither is corrected."""
    name, notes = f"Crew {CREWS[stage].number}", []
    budget = _dict(report.get("llm_budget"))
    for label, mine, theirs in zip(
        ("calls", "tokens"),
        (_count(budget.get("calls")), _count(budget.get("tokens"))),
        _used(flow, stage),
        strict=True,
    ):
        if mine is not None and theirs is not None and mine != theirs:
            notes.append(
                f"The reports disagree on {name} {label}: the crew report says {mine:,}, the "
                f"Flow report says {theirs:,}."
            )
    recorded = _dict(_dict(flow.get("crews")).get(stage)).get("status")
    if recorded and recorded != report.get("status"):
        notes.append(
            f"The reports disagree on {name} status: the crew report says "
            f"{report.get('status')}, the Flow report says {recorded}."
        )
    if stage == "crew2":
        left = _dict(flow.get("budget"))
        for label, used in zip(("calls", "tokens"), _used(flow, "crew1"), strict=True):
            total, cap = _count(left.get(f"max_{label}")), _count(budget.get(f"max_{label}"))
            if None not in (total, used, cap) and cap != max(0, total - used):
                notes.append(
                    f"Crew 2's {label} cap ({cap:,}) differs from what Crew 1 left of the Flow "
                    f"budget ({max(0, total - used):,})."
                )
    return notes


def crew_view(stage: str, reports: Reports) -> CrewView:
    crew, read = CREWS[stage], reports.crews[stage]
    if read.state == ra.MISSING:
        return _missing(stage, reports)
    if read.state != ra.OK:
        why = "cannot be read" if read.state == ra.UNREADABLE else "belongs to another run"
        return CrewView(crew.title, "error", f"`{crew.report}` {why}, so nothing from it is shown.")
    report = read.data
    status = report.get("status")
    level, message = _status(stage, status, reports.flow)
    view = CrewView(crew.title, level, message, details=True, source_label=crew.source_label)
    budget = _dict(report.get("llm_budget"))
    if status != "running":  # a running report holds placeholders, not results
        source = report.get(crew.source_key)
        view.source = {
            "agent": crew.agent,
            "template": "Template (fallback)",
            "none": "not written",
        }.get(source, NOT_RECORDED)
        view.calls = _of(_count(budget.get("calls")), _count(budget.get("max_calls")))
        view.tokens = _of(_count(budget.get("tokens")), _count(budget.get("max_tokens")))
        view.allocation = _allocation(stage, budget, reports.flow)
    view.fallback = report.get("fallback_reason") or None
    view.stop_reason = budget.get("stop_reason") or None
    view.problems = [str(p) for p in _list(report.get("problems"))]
    view.tool_failures = [
        f"{_dict(f).get('tool', '?')} {_dict(f).get('kind', 'failed')}: "
        f"{_dict(f).get('reason', NOT_RECORDED)}"
        for f in _list(report.get("tool_failures"))
    ]
    if reports.flow.data is not None and status != "running":
        view.notes = _disagreements(stage, report, reports.flow.data)
    return view


def _incomplete(reports: Reports) -> list[str]:
    """Why the Flow's total may miss usage (empty if it is complete)."""
    flow, why = reports.flow.data, []
    if not _flow_ended(flow):
        why.append("the Flow report is not final")
    if flow.get("interrupted"):
        why.append(f"the Flow was interrupted ({flow['interrupted']})")
    for stage in STAGES:
        read = reports.crews[stage]
        started = (
            read.state != ra.MISSING
            or stage in _dict(flow.get("crews"))
            or (flow.get("failed_stage") == stage and not _refusal(flow, stage))
        )
        if started and None in _used(flow, stage):
            why.append(f"the usage of Crew {CREWS[stage].number} is not recorded")
        elif read.data is not None and read.data.get("status") == "running":
            why.append(f"Crew {CREWS[stage].number} did not finish")
    return why


def total_view(reports: Reports) -> TotalView:
    if reports.flow.state == ra.MISSING:
        return TotalView(
            message="This run was not made by the Flow, so there is no shared Flow budget and "
            "nothing is added up."
        )
    if reports.flow.state != ra.OK:
        why = "cannot be read" if reports.flow.state == ra.UNREADABLE else "belongs to another run"
        return TotalView("error", f"`{ra.FLOW_REPORT_FILE}` {why}, so no total is shown.")
    flow = reports.flow.data
    budget, gaps = _dict(flow.get("budget")), _incomplete(reports)
    view = TotalView()
    totals = {}
    for label in ("calls", "tokens"):
        used = _count(budget.get(f"{label}_used"))
        if gaps and used == 0:
            used = None  # a zero from an unfinished record is not a measurement
        totals[label] = _of(used, _count(budget.get(f"max_{label}")))
        stages = [_used(flow, s)[0 if label == "calls" else 1] for s in STAGES]
        recorded = [n for n in stages if n is not None]
        if used is not None and recorded and sum(recorded) != used:
            view.notes.append(
                f"The Flow report's total {label} ({used:,}) differs from the sum of its crews "
                f"({sum(recorded):,})."
            )
    view.calls, view.tokens = totals["calls"], totals["tokens"]
    if gaps:
        view.level = "warning"
        view.message = f"**Recorded so far; may be incomplete:** {'; '.join(gaps)}."
        view.remaining = f"Remaining budget: {NOT_RECORDED}."
    else:
        view.remaining = (
            f"Remaining: {_text(_count(budget.get('calls_remaining')))} calls, "
            f"{_text(_count(budget.get('tokens_remaining')))} tokens. The caps are the original "
            "budget of the whole Flow."
        )
    for stage in STAGES:
        calls, tokens = _used(flow, stage)
        view.rows.append(
            {"Crew": CREWS[stage].title, "LLM calls": _text(calls), "LLM tokens": _text(tokens)}
        )
    for stage in STAGES:
        if refusal := _refusal(flow, stage):
            view.notes.append(f"The budget refused Crew {CREWS[stage].number}: {refusal}")
    return view
