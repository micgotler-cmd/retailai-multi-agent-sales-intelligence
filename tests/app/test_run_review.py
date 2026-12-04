"""How a run's results may be presented (RunArtifacts.review), the Model Evaluation banner and
the Home caption about which days each step uses."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.data.scope import load_scope
from src.repositories import run_artifacts as ra
from tests.app.test_streamlit_app import start

PAGE = "views/model_evaluation.py"
PASS = {"gate2": {"status": "pass"}}
WARNING = "crew1: the template insights replaced the agent's"


def flow(status: str, **more) -> dict:
    return {"status": status, "gates": PASS, "warnings": [], "failed_stage": None, **more}


# name, flow report (None: not a Flow run; str: written as is), crew2 status, expected state
CASES = [
    ("completed", flow("COMPLETED"), "completed", ra.VALIDATED),
    (
        "warnings",
        flow("COMPLETED_WITH_WARNINGS", warnings=[WARNING]),
        "completed",
        ra.VALIDATED_WITH_WARNINGS,
    ),
    ("failed", flow("FAILED", failed_stage="gate2"), "completed", ra.FAILED),
    ("no-gate2", flow("COMPLETED", gates={}), "completed", ra.UNVALIDATED),
    ("running", flow("SCIENTIST_DONE", gates={}), "completed", ra.INCOMPLETE),
    ("gate2-passed-not-finished", flow("FORECAST_OK"), "completed", ra.INCOMPLETE),
    ("broken-flow-report", "{oops", "completed", ra.UNVALIDATED),
    (
        "foreign-flow-report",
        json.dumps(flow("COMPLETED") | {"run_id": "x"}),
        "completed",
        ra.UNVALIDATED,
    ),
    ("no-flow", None, "completed", ra.UNVALIDATED),
    ("no-flow-crew-failed", None, "failed", ra.FAILED),
    ("no-flow-crew-running", None, "running", ra.INCOMPLETE),
]


def prepare(run_dir: Path, report, crew2_status: str) -> ra.RunArtifacts:
    crew2 = {"run_id": run_dir.name, "status": crew2_status, "narrative_source": "agent"}
    (run_dir / ra.CREW2_REPORT_FILE).write_text(json.dumps(crew2), encoding="utf-8")
    path = run_dir / ra.FLOW_REPORT_FILE
    path.unlink(missing_ok=True)
    if isinstance(report, str):
        path.write_text(report, encoding="utf-8")
    elif report is not None:
        path.write_text(json.dumps({"run_id": run_dir.name, **report}), encoding="utf-8")
    return ra.load_run(run_dir.name, run_dir.parent)


@pytest.mark.parametrize("name, report, crew2, state", CASES, ids=[c[0] for c in CASES])
def test_a_run_is_reviewed_by_what_its_reports_say(crew2_run, name, report, crew2, state):
    review = prepare(crew2_run, report, crew2).review()
    assert review.state == state and review.message
    assert review.approved == (state in ra.APPROVED_STATES)
    # never more generous than the check the Forecast page uses
    if review.approved:
        assert prepare(crew2_run, report, crew2).validation()[0] == ra.PASSED


@pytest.mark.parametrize("name, report, crew2, state", CASES, ids=[c[0] for c in CASES])
def test_model_evaluation_labels_the_scores_by_the_review(crew2_run, name, report, crew2, state):
    prepare(crew2_run, report, crew2)
    at = start(PAGE)
    labels = [m.label for m in at.metric]
    diagnostic = [w.value for w in at.warning if "for diagnosis only" in w.value]
    headlines = [e.value for e in at.success] + [w.value for w in at.warning]
    headlines += [e.body for e in at.error]
    if state in ra.APPROVED_STATES:
        assert "Ridge: test MAE" in labels or "Random Forest: test MAE" in labels
        assert not any("unvalidated" in label for label in labels) and not diagnostic
        assert not any(s.value.startswith("**Validated run") for s in at.success)  # badge says it
        assert any(m.value.startswith("On the final test, **") for m in at.markdown)  # verdict
        assert not at.error
    else:
        assert len(labels) == 4 and all(label.endswith("(unvalidated)") for label in labels)
        assert len(diagnostic) == 7  # above the numbers and in each of the six tabs
        assert not any("**Validated run" in h for h in headlines)
    opening = {
        ra.FAILED: [e.body for e in at.error],
        ra.INCOMPLETE: [w.value for w in at.warning],
        ra.UNVALIDATED: [w.value for w in at.warning],
    }
    word = {
        ra.FAILED: "**Failed run",
        ra.INCOMPLETE: "**Incomplete run",
        ra.UNVALIDATED: "**Unvalidated run",
    }
    if state in opening:
        assert any(v.startswith(word[state]) for v in opening[state])


def test_a_warning_of_a_validated_run_is_not_presented_as_a_failure(crew2_run):
    prepare(crew2_run, flow("COMPLETED_WITH_WARNINGS", warnings=[WARNING]), "completed")
    at = start(PAGE)
    banner = next(i.value for i in at.info if i.value.startswith("**Validated run"))
    assert "completed with warnings" in banner and "not a validation failure" in banner
    assert any(c.value == f"Warning: {WARNING}" for c in at.caption)
    assert not at.error


def test_a_flow_warning_cannot_add_a_link(crew2_run):
    bad = "see [here](http://evil.example/x)"
    prepare(crew2_run, flow("COMPLETED_WITH_WARNINGS", warnings=[bad]), "completed")
    assert not any("evil.example" in c.value for c in start(PAGE).caption)


def test_an_incomplete_run_without_metrics_still_says_it_is_incomplete(crew2_run):
    prepare(crew2_run, flow("CONTRACT_OK", gates={}), "running")
    (crew2_run / "metrics.json").unlink()
    at = start(PAGE)
    shown = [w.value for w in at.warning]
    assert any(v.startswith("**Incomplete run") for v in shown)
    assert any("no `metrics.json`" in v for v in shown) and not at.metric


def test_home_says_which_days_each_step_uses(crew2_run):
    scope = load_scope()
    fitted, test = scope.split["validation"].last_day, scope.split["test"]
    captions = " ".join(c.value for c in start("views/home.py").caption)
    assert "Patterns and models use the training period only" not in captions
    assert "Product selection (T-03) and the exploratory analysis use the training" in captions
    assert f"fitted through day {fitted}" in captions
    assert f"on days {test.first_day} to {test.last_day}" in captions
    assert f"refitted through day {test.last_day}" in captions
    assert (fitted, test.first_day, test.last_day) == (1913, 1914, 1941)
