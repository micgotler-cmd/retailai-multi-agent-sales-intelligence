"""Pipeline & architecture (moved from Home, redesign E-1): both crews' execution records and the Flow's total LLM usage.

The reports are hand-written in the shape of the real ones (usage numbers of the first real
Flow run). Nothing here runs a crew or calls a model.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from app import common, crew_status
from src.repositories import run_artifacts as ra
from tests.app.test_streamlit_app import start, text

PIPELINE = "views/pipeline.py"  # the run record moved here from Home (redesign E-1)

RUN = "20261201-134501-aaaaaa"
OLD = "20261120-000000-000000"

CREW1 = {
    "run_id": RUN,
    "status": "completed",
    "insights_source": "template",
    "fallback_reason": "the citation check rejected all 3 attempts",
    "problems": ["Agent insights were not saved"],
    "llm_budget": {
        "calls": 9,
        "max_calls": 40,
        "tokens": 44483,
        "max_tokens": 150000,
        "stop_reason": None,
    },
}
CREW2 = {
    "run_id": RUN,
    "status": "completed",
    "narrative_source": "agent",
    "fallback_reason": None,
    "problems": [],
    "tool_failures": [],
    "llm_budget": {
        "calls": 8,
        "max_calls": 31,
        "tokens": 13341,
        "max_tokens": 105517,
        "stop_reason": None,
    },
}
FLOW = {
    "run_id": RUN,
    "report_state": "final",
    "status": "COMPLETED_WITH_WARNINGS",
    "failed_stage": None,
    "interrupted": None,
    "errors": [],
    "warnings": [],
    "gates": {name: {"status": "pass"} for name in ("ingestion", "gate1", "gate2")},
    "budget": {
        "max_calls": 40,
        "max_tokens": 150000,
        "calls_used": 17,
        "tokens_used": 57824,
        "calls_remaining": 23,
        "tokens_remaining": 92176,
        "used_by_stage": {
            "crew1": {"calls": 9, "tokens": 44483},
            "crew2": {"calls": 8, "tokens": 13341},
        },
        "refusals": [],
    },
    "crews": {"crew1": {"status": "completed"}, "crew2": {"status": "completed"}},
}


def flow(**changes) -> dict:
    return {**copy.deepcopy(FLOW), **changes}


def only_crew1(**changes) -> dict:
    """A Flow report in which Crew 2 never ran."""
    report = flow(**changes)
    report["crews"] = {"crew1": {"status": "completed"}}
    report["budget"].update(
        calls_used=9,
        tokens_used=44483,
        calls_remaining=31,
        tokens_remaining=105517,
        used_by_stage={"crew1": {"calls": 9, "tokens": 44483}},
    )
    return report


def make(runs: Path, run_id: str = RUN, **reports) -> ra.RunArtifacts:
    """A run folder holding the given reports (crew1=, crew2=, flow=; a str is written as is)."""
    path = runs / run_id
    path.mkdir(parents=True, exist_ok=True)
    names = {"crew1": ra.REPORT_FILE, "crew2": ra.CREW2_REPORT_FILE, "flow": ra.FLOW_REPORT_FILE}
    for key, content in reports.items():
        raw = content if isinstance(content, str) else json.dumps({**content, "run_id": run_id})
        (path / names[key]).write_text(raw, encoding="utf-8")
    return ra.load_run(run_id, runs)


def views(run: ra.RunArtifacts):
    reads = crew_status.read_reports(run)
    return (
        crew_status.crew_view("crew1", reads),
        crew_status.crew_view("crew2", reads),
        crew_status.total_view(reads),
    )


# ---------------------------------------------------------------- the normal Flow run


def test_a_completed_flow_shows_both_crews_and_the_total(tmp_path):
    one, two, total = views(make(tmp_path, crew1=CREW1, crew2=CREW2, flow=FLOW))
    assert (one.level, one.calls, one.tokens) == ("success", "9 / 40", "44,483 / 150,000")
    assert one.source == "Template (fallback)" and one.fallback
    assert (two.level, two.calls, two.tokens) == ("success", "8 / 31", "13,341 / 105,517")
    assert two.source == "Model Evaluator agent" and two.fallback is None
    assert "what Crew 1 left" in two.allocation and "31 calls, 105,517 tokens" in two.allocation
    assert (total.calls, total.tokens) == ("17 / 40", "57,824 / 150,000")
    assert "23 calls, 92,176 tokens" in total.remaining
    assert not total.message and not total.notes and not one.notes and not two.notes


def test_pipeline_draws_both_crews_with_the_same_metrics(tmp_path, monkeypatch):
    make(tmp_path, crew1=CREW1, crew2=CREW2, flow=FLOW)
    monkeypatch.setenv(common.RUNS_DIR_ENV, str(tmp_path))
    at = start(PIPELINE)
    headings = [s.value for s in at.subheader]
    order = ["Flow", "Crew 1: Data Analyst", "Crew 2: Data Scientist", "Total Flow usage"]
    assert [h for h in headings if h in order] == order
    labels = [m.label for m in at.metric]
    assert labels.count("LLM calls") == 2 and labels.count("LLM tokens") == 2
    shown = text(at)
    assert "Crew 1 status: **completed**" in shown and "Crew 2 status: **completed**" in shown
    for value in ("9 / 40", "8 / 31", "13,341 / 105,517", "17 / 40", "57,824 / 150,000"):
        assert value in shown


def test_a_template_report_of_crew2_is_labeled_with_its_reason(tmp_path):
    crew2 = {**CREW2, "narrative_source": "template", "fallback_reason": "rejected 3 times"}
    two = views(make(tmp_path, crew2=crew2))[1]
    assert two.source == "Template (fallback)" and two.fallback == "rejected 3 times"


# ---------------------------------------------------------------- failed and unfinished


def test_a_flow_that_failed_after_the_crews_shows_no_green_crew(tmp_path):
    run = make(tmp_path, crew1=CREW1, crew2=CREW2, flow=flow(status="FAILED", failed_stage="gate2"))
    one, two, total = views(run)
    for view in (one, two):
        assert view.level == "warning" and "failed at stage gate2" in view.message
        assert "completed" not in view.message
    assert total.calls == "17 / 40"


def test_a_failed_crew2_shows_its_problems_and_tool_failures(tmp_path):
    crew2 = {
        **CREW2,
        "status": "failed",
        "narrative_source": "none",
        "problems": ["metrics.json is missing"],
        "tool_failures": [{"tool": "train_models", "kind": "failed", "reason": "boom"}],
    }
    two = views(make(tmp_path, crew2=crew2))[1]
    assert two.level == "error" and two.source == "not written"
    assert two.problems == ["metrics.json is missing"]
    assert two.tool_failures == ["train_models failed: boom"]


def test_a_running_crew2_report_is_not_completed_and_records_no_usage(tmp_path):
    running = {"status": "running", "narrative_source": "none", "llm_budget": {}}
    report = only_crew1(status="CONTRACT_OK", report_state="running")
    _, two, total = views(make(tmp_path, crew1=CREW1, crew2=running, flow=report))
    assert two.level == "warning" and "did not finish" in two.message
    assert (two.source, two.calls, two.tokens) == ("not recorded",) * 3
    assert "may be incomplete" in total.message and "Crew 2" in total.message
    assert total.rows[1] == {
        "Crew": "Crew 2: Data Scientist",
        "LLM calls": "not recorded",
        "LLM tokens": "not recorded",
    }
    assert "not recorded" in total.remaining


@pytest.mark.parametrize("interrupted, stage", [("KeyboardInterrupt", "flow"), (None, "crew2")])
def test_a_crew_that_started_without_recorded_usage_makes_the_total_incomplete(
    tmp_path, interrupted, stage
):
    report = only_crew1(status="FAILED", failed_stage=stage, interrupted=interrupted)
    running = {"status": "running", "llm_budget": {}}
    reports = {"crew1": CREW1, "flow": report}
    if interrupted:
        reports["crew2"] = running
    total = views(make(tmp_path, **reports))[2]
    assert total.level == "warning" and "may be incomplete" in total.message
    assert total.calls == "9 / 40"  # what is recorded, labeled as possibly incomplete


def test_an_unfinished_flow_with_no_usage_yet_shows_no_zero(tmp_path):
    report = flow(status="PENDING", report_state="running", crews={})
    report["budget"].update(calls_used=0, tokens_used=0, used_by_stage={})
    total = views(make(tmp_path, flow=report))[2]
    assert (total.calls, total.tokens) == ("not recorded / 40", "not recorded / 150,000")


def test_a_flow_that_stopped_before_any_llm_call_shows_a_real_zero(tmp_path):
    report = flow(status="FAILED", failed_stage="ingestion", crews={})
    report["budget"].update(
        calls_used=0, tokens_used=0, calls_remaining=40, tokens_remaining=150000, used_by_stage={}
    )
    one, two, total = views(make(tmp_path, flow=report))
    assert "not started" in one.message and "stage ingestion" in two.message
    assert not one.details and not two.details
    assert total.calls == "0 / 40" and not total.message


def test_a_budget_refusal_says_why_crew2_was_not_started(tmp_path):
    report = only_crew1(status="FAILED", failed_stage="crew2")
    report["budget"]["refusals"] = [{"stage": "crew2", "reason": "Not enough LLM budget left"}]
    _, two, total = views(make(tmp_path, crew1=CREW1, flow=report))
    assert two.level == "warning" and "not started" in two.message
    assert "Not enough LLM budget left" in two.message
    assert total.calls == "9 / 40" and not total.message  # nothing is missing: it never ran
    assert any("refused Crew 2" in n for n in total.notes)


# ---------------------------------------------------------------- runs without a Flow


def test_a_crew1_only_run_says_crew2_was_not_run(tmp_path):
    one, two, total = views(make(tmp_path, crew1=CREW1))
    assert one.level == "success" and "not a share of a Flow budget" in one.allocation
    assert two.message == "Crew 2 was not run for this run." and not two.details
    assert total.calls is None and "nothing is added up" in total.message


def test_standalone_crews_are_not_added_up(tmp_path):
    crew1 = {"status": "completed", "insights_source": "none"}  # no budget at all
    one, two, total = views(make(tmp_path, crew1=crew1, crew2=CREW2))
    assert (one.calls, one.tokens) == ("not recorded", "not recorded") and one.allocation is None
    assert two.calls == "8 / 31" and "crew's own" in two.allocation
    assert total.calls is None


def test_crew2_files_without_a_report_are_not_called_completed(tmp_path):
    run = make(tmp_path, crew1=CREW1)
    (run.path / "forecast.csv").write_text("x", encoding="utf-8")
    two = views(run)[1]
    assert two.level == "warning" and "no execution report" in two.message and not two.details


@pytest.mark.parametrize(
    "budget",
    [
        None,
        {},
        [],
        {"calls": None, "tokens": None},
        {"calls": "8", "tokens": -1, "max_calls": True},
    ],
)
@pytest.mark.parametrize("stage", ["crew1", "crew2"])
def test_a_missing_or_invalid_number_is_never_shown_as_zero(tmp_path, stage, budget):
    report = {**(CREW1 if stage == "crew1" else CREW2), "llm_budget": budget}
    view = views(make(tmp_path, **{stage: report}))[0 if stage == "crew1" else 1]
    assert (view.calls, view.tokens) == ("not recorded", "not recorded")


def test_pipeline_never_shows_zero_tokens_for_a_report_without_usage(tmp_path, monkeypatch):
    make(tmp_path, crew1={"status": "completed", "insights_source": "template", "llm_budget": {}})
    monkeypatch.setenv(common.RUNS_DIR_ENV, str(tmp_path))
    values = [m.value for m in start(PIPELINE).metric]
    assert "0 / 0" not in values and "? / ?" not in values
    assert values.count("not recorded") == 2


# ---------------------------------------------------------------- bad reports


@pytest.mark.parametrize("raw", ["{not json", "[1]", json.dumps({**CREW2, "run_id": "other"})])
def test_an_unreadable_or_foreign_crew_report_shows_nothing_from_it(tmp_path, raw):
    two = views(make(tmp_path, crew2=raw))[1]
    assert two.level == "error" and not two.details
    assert two.calls == "not recorded" and not two.problems


@pytest.mark.parametrize("raw", ["{not json", json.dumps({**FLOW, "run_id": "other"})])
def test_an_unreadable_or_foreign_flow_report_gives_no_total_and_no_green(tmp_path, raw):
    one, _, total = views(make(tmp_path, crew1=CREW1, flow=raw))
    assert total.level == "error" and total.calls is None
    assert one.level == "warning" and "cannot be checked" in one.message


def test_disagreeing_reports_are_both_shown_with_a_warning(tmp_path):
    crew2 = copy.deepcopy(CREW2)
    crew2["llm_budget"].update(calls=7, max_calls=40)
    report = flow()
    report["budget"]["calls_used"] = 20
    _, two, total = views(make(tmp_path, crew1=CREW1, crew2=crew2, flow=report))
    assert two.calls == "7 / 40"  # not reconciled
    notes = " ".join(two.notes)
    assert "says 7" in notes and "says 8" in notes and "cap (40)" in notes
    assert total.calls == "20 / 40" and any("sum of its crews (17)" in n for n in total.notes)


def test_report_text_cannot_add_links_or_images(tmp_path, monkeypatch):
    bad = "see [here](http://evil.example/x) ![i](http://evil.example/p.png)"
    crew2 = {
        **CREW2,
        "status": "failed",
        "fallback_reason": bad,
        "problems": [bad],
        "tool_failures": [{"tool": "t", "kind": "failed", "reason": bad}],
    }
    make(tmp_path, crew1=CREW1, crew2=crew2)
    monkeypatch.setenv(common.RUNS_DIR_ENV, str(tmp_path))
    at = start(PIPELINE)
    assert "evil.example" not in text(at)


# ---------------------------------------------------------------- the run picker


@pytest.mark.parametrize(
    "report, status",
    [
        (FLOW, "completed"),
        (flow(status="FAILED", failed_stage="gate2"), "failed"),
        (flow(gates={}), "failed"),  # "completed" without a passing Gate 2
        (flow(status="CONTRACT_OK", report_state="running"), "incomplete"),
        ("{not json", "unreadable"),
    ],
)
def test_the_picker_takes_the_status_of_a_flow_run_from_the_flow(tmp_path, report, status):
    make(tmp_path, crew1=CREW1, flow=report)
    assert ra.list_runs(tmp_path)[0].status == status


def test_a_run_that_failed_in_the_flow_is_not_the_default(tmp_path, monkeypatch):
    make(tmp_path, OLD, crew1=CREW1)
    make(tmp_path, RUN, crew1=CREW1, flow=flow(status="FAILED", failed_stage="gate2"))
    monkeypatch.setenv(common.RUNS_DIR_ENV, str(tmp_path))
    at = start(PIPELINE)
    assert at.sidebar.selectbox[0].value == OLD
    assert at.sidebar.selectbox[0].options[0].endswith("· failed")


def test_a_flow_that_failed_before_crew1_is_listed_as_failed(tmp_path):
    make(tmp_path, flow=flow(status="FAILED", failed_stage="ingestion"))
    assert ra.list_runs(tmp_path)[0].status == "failed"
