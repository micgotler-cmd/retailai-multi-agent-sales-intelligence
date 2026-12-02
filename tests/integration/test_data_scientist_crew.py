"""Crew 2 with a scripted fake LLM: real agents, real tools, synthetic data, no network."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from src.agents.data_scientist_agents import EVALUATOR_MAX_ITER
from src.crews import data_scientist_crew as c2
from src.ml import models, reports
from src.repositories import run_artifacts as ra
from src.tools import data_tools as dt
from src.tools import ml_tools as mt
from src.utils import run_failures as rf
from tests.conftest import ITEMS, write_scope_file
from tests.fake_llm import action, fake_llm, final

RUN_ID = "test-run"
CAPS = {"max_calls": 100, "max_tokens": 1_000_000}  # generous: not the subject here


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Any connection to a non-local address fails the test (no LLM API, no telemetry)."""
    import socket

    real_connect = socket.socket.connect

    def guarded(sock, address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"Network access attempted in a test: {address}")
        return real_connect(sock, address, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded)


@pytest.fixture(autouse=True)
def small_grids(monkeypatch):
    monkeypatch.setattr(
        models,
        "GRIDS",
        {
            models.RIDGE: {"alpha": [1.0, 100.0]},
            models.RANDOM_FOREST: {
                "n_estimators": [10],
                "max_depth": [3, 6],
                "min_samples_leaf": [5],
            },
        },
    )


@pytest.fixture
def setup(m5_raw_dir: Path, tmp_path: Path):
    """A finished Crew 1 run folder (real Crew 1 tools, plus a Crew 1 report)."""
    scope = write_scope_file(tmp_path / "scope.json", ITEMS)
    runs = tmp_path / "runs"
    run_dir = runs / RUN_ID
    run_dir.mkdir(parents=True)
    paths = dt.RunPaths(m5_raw_dir, scope, run_dir)
    for tool in (dt.ValidateRawDataTool, dt.BuildCleanDataTool, dt.WriteContractTool):
        json.loads(tool(paths=paths).run())
    (run_dir / "crew1_report.json").write_text(json.dumps({"status": "completed"}), "utf-8")
    return m5_raw_dir, scope, runs, run_dir


def crew1_digests(run_dir: Path) -> dict[str, str]:
    return {
        name: hashlib.sha256((run_dir / name).read_bytes()).hexdigest()
        for name in c2.CREW1_PROTECTED
        if (run_dir / name).is_file()
    }


def save_template_narrative(run_dir: Path):
    """Agent 6's answer: the Python template narrative of this run (passes the check)."""

    def respond(_messages):
        metrics = json.loads((run_dir / mt.METRICS).read_text(encoding="utf-8"))
        narrative = reports.template_narrative(metrics)
        return action(
            "save_evaluation_narrative",
            summary=narrative.summary,
            interpretation=narrative.interpretation,
        )

    return respond


def happy_script(run_dir: Path) -> list:
    return [
        action("build_features"),
        final("Features built."),
        action("train_models"),
        final("Models trained."),
        action("get_evaluation_facts"),
        save_template_narrative(run_dir),
        final("Narrative saved."),
    ]


def bad(n: int) -> dict:
    """A narrative with an invented number (a new text per attempt: CrewAI refuses repeats)."""
    return {"summary": f"Sales will grow 1{n}% next year.", "interpretation": f"Trust it {n}."}


def run(setup, script, run_id=RUN_ID, **overrides):
    raw, scope, runs, _ = setup
    llm = fake_llm(script)
    caps = CAPS | overrides
    return llm, c2.run_data_scientist_crew(llm, raw, scope, runs, run_id, **caps)


def report_of(run_dir: Path) -> dict:
    return json.loads((run_dir / c2.REPORT_FILE).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- definitions


def test_crew_has_three_agents_and_ordered_tasks(setup):
    raw, scope, _runs, run_dir = setup
    crew = c2.build_crew(fake_llm([]), dt.RunPaths(raw, scope, run_dir))
    assert [a.role for a in crew.agents] == ["Feature Engineer", "Model Trainer", "Model Evaluator"]
    assert [t.agent.role for t in crew.tasks] == [a.role for a in crew.agents]
    assert [[t.name for t in a.tools] for a in crew.agents] == [
        ["build_features"],
        ["train_models"],
        ["get_evaluation_facts", "save_evaluation_narrative"],
    ]
    assert [a.max_iter for a in crew.agents] == [4, 4, EVALUATOR_MAX_ITER]
    assert not any(a.allow_delegation for a in crew.agents)
    assert crew.tasks[1].context == crew.tasks[:1] and crew.tasks[2].context == crew.tasks[:2]


def test_no_agent_has_a_tool_to_choose_a_model_or_a_hyperparameter(setup):
    raw, scope, _runs, run_dir = setup
    crew = c2.build_crew(fake_llm([]), dt.RunPaths(raw, scope, run_dir))
    for agent in crew.agents:
        for tool in agent.tools:
            fields = set(tool.args_schema.model_fields)
            assert not fields & {"model", "alpha", "n_estimators", "max_depth", "seed"}


def test_crew2_names_are_disjoint_from_crew1_names():
    assert not set(c2.OWN_FILES) & set(c2.CREW1_PROTECTED)
    assert set(ra.CREW2_FILES) == set(c2.REQUIRED_OUTPUTS)
    assert ra.CREW2_REPORT_FILE == c2.REPORT_FILE


# ------------------------------------------------------------------- happy path


def test_full_run_writes_all_crew2_artifacts(setup):
    run_dir = setup[3]
    before = crew1_digests(run_dir)
    llm, result = run(setup, happy_script(run_dir))
    assert result.status == "completed", result.problems
    assert result.narrative_source == "agent" and result.problems == []
    assert result.precondition == {"gate1": "pass", "problems": []}
    assert all(result.artifacts.values()) and set(result.artifacts) == set(c2.REQUIRED_OUTPUTS)
    assert result.crew1_artifacts_unchanged is True and crew1_digests(run_dir) == before
    assert llm.responses == [] and len(llm.calls) == 7  # exactly the scripted steps
    assert result.narrative_attempts == 1 and result.tool_failures == []
    report = report_of(run_dir)
    assert report["run_id"] == RUN_ID and report["status"] == "completed"
    assert report["selected_model"] in {"ridge", "random_forest"}
    assert report["model_version"].endswith(f"-{RUN_ID}")
    assert len(report["agent_summaries"]) == 3
    assert report["llm_budget"]["calls"] == 7
    text = (run_dir / mt.EVALUATION_REPORT).read_text(encoding="utf-8")
    assert reports.AGENT_MARKER in text and reports.FALLBACK_MARKER not in text
    assert not list(run_dir.glob("*.tmp"))


def test_the_model_is_chosen_by_python_and_matches_every_file(setup):
    run_dir = setup[3]
    _, result = run(setup, happy_script(run_dir))
    metrics = json.loads((run_dir / mt.METRICS).read_text(encoding="utf-8"))
    forecast = pd.read_csv(run_dir / mt.FORECAST)
    assert result.selected_model == metrics["selected_model"] == forecast["model"].iloc[0]
    assert result.model_version == metrics["refit"]["model_version"]
    assert forecast["model_version"].unique().tolist() == [result.model_version]
    assert "actual_units" not in forecast.columns and (forecast["predicted_units"] >= 0).all()


# ----------------------------------------------- Crew 1 artifacts are never touched


def test_a_rerun_replaces_only_crew2_files(setup):
    run_dir = setup[3]
    before = crew1_digests(run_dir)
    run(setup, happy_script(run_dir))
    first = (run_dir / mt.METRICS).read_text(encoding="utf-8")
    _, second = run(setup, happy_script(run_dir))
    assert second.status == "completed" and crew1_digests(run_dir) == before
    assert (run_dir / mt.METRICS).read_text(encoding="utf-8") == first  # deterministic rerun
    assert second.tool_failures == []


def test_a_failed_rerun_leaves_no_stale_results_and_no_crew1_change(setup):
    run_dir = setup[3]
    before = crew1_digests(run_dir)
    run(setup, happy_script(run_dir))
    _, result = run(setup, happy_script(run_dir), max_calls=1)  # stops after build_features
    assert result.status == "failed" and result.crew1_artifacts_unchanged is True
    assert crew1_digests(run_dir) == before
    assert (run_dir / mt.FEATURES).is_file()  # the one step that ran
    for name in (mt.METRICS, mt.FORECAST, mt.TEST_FORECAST, mt.MODEL, mt.EVALUATION_REPORT):
        assert not (run_dir / name).exists(), f"stale {name} from the first run"


def test_a_failing_crew_never_changes_crew1_files(setup, monkeypatch):
    run_dir = setup[3]
    before = crew1_digests(run_dir)

    class Boom:
        def kickoff(self):
            raise RuntimeError("boom")

    monkeypatch.setattr(c2, "build_crew", lambda *_a, **_k: Boom())
    _, result = run(setup, [])
    assert result.status == "failed" and crew1_digests(run_dir) == before


def test_a_modified_crew1_file_is_reported(setup, monkeypatch):
    run_dir = setup[3]

    class Tamper:
        def kickoff(self):
            (run_dir / dt.CONTRACT).write_text("{}", encoding="utf-8")
            raise RuntimeError("stop")

    monkeypatch.setattr(c2, "build_crew", lambda *_a, **_k: Tamper())
    _, result = run(setup, [])
    assert result.crew1_artifacts_unchanged is False
    assert "A Crew 1 artifact changed during the Crew 2 run" in result.problems


# ---------------------------------------------------------------- Gate 1 precondition


def test_without_gate_1_no_llm_call_is_made_and_the_reason_is_recorded(setup):
    run_dir = setup[3]
    failed = json.loads((run_dir / dt.CONTRACT_CHECK).read_text(encoding="utf-8"))
    failed["status"] = "fail"
    (run_dir / dt.CONTRACT_CHECK).write_text(json.dumps(failed), encoding="utf-8")
    llm, result = run(setup, happy_script(run_dir))
    assert llm.calls == [] and result.llm_budget["calls"] == 0
    assert result.status == "failed" and result.narrative_source == "none"
    assert result.precondition["gate1"] == "fail"
    assert any("Gate 1 did not pass" in p for p in result.problems)
    assert [f["tool"] for f in result.tool_failures] == ["runner"]
    assert "Gate 1 did not pass" in report_of(run_dir)["tool_failures"][0]["reason"]
    assert not any((run_dir / n).exists() for n in c2.REQUIRED_OUTPUTS)


def test_missing_crew1_outputs_stop_the_run_before_any_llm_call(setup):
    run_dir = setup[3]
    (run_dir / dt.CLEAN_DATA).unlink()
    llm, result = run(setup, happy_script(run_dir))
    assert llm.calls == [] and result.status == "failed"
    assert f"Missing Crew 1 output: {dt.CLEAN_DATA}" in result.problems


def test_an_unknown_run_folder_is_an_error_and_creates_nothing(setup):
    _raw, _scope, runs, _ = setup
    with pytest.raises(FileNotFoundError):
        run(setup, [], run_id="no-such-run")
    assert not (runs / "no-such-run").exists()
    with pytest.raises(ValueError):
        run(setup, [], run_id="")


def test_stale_crew2_files_are_removed_at_the_start(setup):
    run_dir = setup[3]
    for name in (mt.METRICS, mt.FORECAST, mt.EVALUATION_REPORT, c2.REPORT_FILE):
        (run_dir / name).write_text("stale", encoding="utf-8")
    failed = json.loads((run_dir / dt.CONTRACT_CHECK).read_text(encoding="utf-8"))
    failed["status"] = "fail"
    (run_dir / dt.CONTRACT_CHECK).write_text(json.dumps(failed), encoding="utf-8")
    run(setup, [])
    assert not (run_dir / mt.METRICS).exists() and not (run_dir / mt.FORECAST).exists()
    assert report_of(run_dir)["status"] == "failed"  # not the stale file


# ------------------------------------------------------------ narrative and fallback


def test_rejected_narratives_fall_back_to_the_labeled_template(setup):
    run_dir = setup[3]
    script = happy_script(run_dir)
    script[5:7] = [action("save_evaluation_narrative", **bad(n)) for n in range(3)] + [
        final("I could not save the narrative.")
    ]
    _, result = run(setup, script)
    assert result.status == "completed"
    assert result.narrative_source == "template" and result.narrative_attempts == 3
    assert result.fallback_reason.startswith("the citation check rejected all 3 attempts")
    assert any(p.startswith(c2.NARRATIVE_PREFIX) for p in result.problems)
    for name in (mt.EVALUATION_REPORT, mt.MODEL_CARD):
        text = (run_dir / name).read_text(encoding="utf-8")
        assert reports.FALLBACK_MARKER in text and result.fallback_reason in text
    assert report_of(run_dir)["fallback_reason"] == result.fallback_reason


def test_an_agent_that_never_saves_gets_the_template(setup):
    run_dir = setup[3]
    script = happy_script(run_dir)[:5] + [final("Nothing to add.")]
    _, result = run(setup, script)
    assert result.narrative_source == "template" and result.narrative_attempts == 0
    assert result.fallback_reason == "Agent 6 did not call save_evaluation_narrative"
    assert result.status == "completed"


def test_the_agent_may_correct_its_narrative_once(setup):
    run_dir = setup[3]
    script = happy_script(run_dir)
    script[5:5] = [action("save_evaluation_narrative", **bad(0))]
    _, result = run(setup, script)
    assert result.narrative_source == "agent" and result.narrative_attempts == 2
    assert result.fallback_reason is None and result.problems == []


def test_a_budget_stop_before_training_gives_no_reports_and_a_failed_run(setup):
    run_dir = setup[3]
    llm, result = run(setup, happy_script(run_dir), max_calls=2)
    assert len(llm.calls) == 2 and result.status == "failed"
    assert "call cap reached" in result.llm_budget["stop_reason"]
    assert any("Stopped by the LLM budget" in p for p in result.problems)
    assert result.narrative_source == "none"
    assert any(p.startswith("Missing output: metrics.json") for p in result.problems)
    assert not (run_dir / mt.EVALUATION_REPORT).exists()  # nothing to evaluate: no reports


def test_a_budget_stop_after_training_uses_the_template_with_the_budget_reason(setup):
    run_dir = setup[3]
    _, result = run(setup, happy_script(run_dir), max_calls=5)  # stops before the narrative
    assert result.narrative_source == "template"
    assert result.fallback_reason.startswith("the run was stopped by the LLM budget")
    assert result.status == "failed"  # the budget stop is a blocking problem
    assert (run_dir / mt.EVALUATION_REPORT).is_file()


# ------------------------------------------------------------- failure collection


def test_tool_refusals_are_collected_into_the_report(setup):
    run_dir = setup[3]
    clean = pd.read_csv(run_dir / dt.CLEAN_DATA)
    clean.loc[0, "units_sold"] = -5  # the contract re-check will refuse
    clean.to_csv(run_dir / dt.CLEAN_DATA, index=False)
    script = [
        action("build_features"),
        final("The feature tool refused."),
        final("Training skipped."),
        final("Evaluation skipped."),
    ]
    _, result = run(setup, script)
    assert result.status == "failed"
    refusal = [f for f in result.tool_failures if f["tool"] == "build_features"]
    # CrewAI retries a failing tool call itself, so the same reason can be recorded repeatedly
    assert refusal and {f["kind"] for f in refusal} == {"refused"}
    assert "no longer matches the contract" in refusal[0]["reason"]
    assert report_of(run_dir)["tool_failures"] == result.tool_failures
    assert (run_dir / c2.FAILURES_FILE).is_file()


def test_failures_are_on_disk_even_if_the_run_is_interrupted(setup, monkeypatch):
    run_dir = setup[3]

    class Interrupted:
        def kickoff(self):
            rf.record_failure(RUN_ID, "build_features", "refused", "reason before the stop")
            raise KeyboardInterrupt

    monkeypatch.setattr(c2, "build_crew", lambda *_a, **_k: Interrupted())
    before = crew1_digests(run_dir)
    with pytest.raises(KeyboardInterrupt):
        run(setup, [])
    report = report_of(run_dir)
    assert (
        report["status"] == "failed" and "Run interrupted: KeyboardInterrupt" in report["problems"]
    )
    reasons = [f["reason"] for f in report["tool_failures"]]
    assert "reason before the stop" in reasons and "KeyboardInterrupt" in reasons
    assert crew1_digests(run_dir) == before
    assert not rf.failure_logger.handlers or all(
        not isinstance(h, rf.FailureCollector) for h in rf.failure_logger.handlers
    )


def test_a_report_exists_while_the_crew_is_working(setup, monkeypatch):
    run_dir = setup[3]
    seen = {}

    class Peek:
        def kickoff(self):
            seen["report"] = report_of(run_dir)
            raise RuntimeError("stop")

    monkeypatch.setattr(c2, "build_crew", lambda *_a, **_k: Peek())
    run(setup, [])
    assert seen["report"]["status"] == "running"  # a killed process leaves this, plus the log


def test_another_runs_failures_do_not_enter_this_report(setup, monkeypatch):

    class Noisy:
        def kickoff(self):
            rf.record_failure("another-run", "train_models", "failed", "belongs elsewhere")
            rf.record_failure(RUN_ID, "train_models", "failed", "belongs here")
            raise RuntimeError("stop")

    monkeypatch.setattr(c2, "build_crew", lambda *_a, **_k: Noisy())
    _, result = run(setup, [])
    reasons = [f["reason"] for f in result.tool_failures]
    assert "belongs here" in reasons and "belongs elsewhere" not in reasons
    assert any(
        f["tool"] == "crew" and "RuntimeError: stop" in f["reason"] for f in result.tool_failures
    )


def test_secrets_are_redacted_in_the_report_and_the_failure_log(setup, monkeypatch):
    run_dir = setup[3]

    class Leaky:
        def kickoff(self):
            raise RuntimeError("auth failed for key topsecret-value-123")

    monkeypatch.setattr(c2, "build_crew", lambda *_a, **_k: Leaky())
    run(setup, [], secrets=["topsecret-value-123"])
    for name in (c2.REPORT_FILE, c2.FAILURES_FILE):
        assert "topsecret-value-123" not in (run_dir / name).read_text(encoding="utf-8")


# ------------------------------------------------------- the runner verifies the files


def test_an_invalid_forecast_is_removed_and_fails_the_run(setup):
    run_dir = setup[3]

    def corrupt(_messages):
        table = pd.read_csv(run_dir / mt.FORECAST)
        table.loc[0, "predicted_units"] = -1.0
        table.to_csv(run_dir / mt.FORECAST, index=False)
        return action("get_evaluation_facts")

    script = happy_script(run_dir)
    script[4] = corrupt
    _, result = run(setup, script)
    assert result.status == "failed"
    assert any(p.startswith("forecast.csv: 1 prediction(s) are negative") for p in result.problems)
    assert not (run_dir / mt.FORECAST).exists() and (run_dir / mt.TEST_FORECAST).is_file()


def test_a_forecast_with_actual_sales_is_rejected(setup):
    run_dir = setup[3]

    def leak(_messages):
        table = pd.read_csv(run_dir / mt.TEST_FORECAST)
        table["actual_units"] = 1
        table.to_csv(run_dir / mt.TEST_FORECAST, index=False)
        return action("get_evaluation_facts")

    script = happy_script(run_dir)
    script[4] = leak
    _, result = run(setup, script)
    assert result.status == "failed"
    assert any("actual-sales column" in p for p in result.problems)
    assert not (run_dir / mt.TEST_FORECAST).exists()


def test_a_forecast_that_disagrees_with_metrics_is_rejected(setup):
    run_dir = setup[3]

    def swap(_messages):
        table = pd.read_csv(run_dir / mt.FORECAST)
        other = "random_forest" if table["model"].iloc[0] == "ridge" else "ridge"
        table["model"] = other
        table["model_version"] = f"{other}-d{200}-{RUN_ID}"
        table.to_csv(run_dir / mt.FORECAST, index=False)
        return action("get_evaluation_facts")

    script = happy_script(run_dir)
    script[4] = swap
    _, result = run(setup, script)
    assert result.status == "failed"
    assert any("differs from the selected model" in p for p in result.problems)


def test_metrics_of_another_run_are_not_used(setup):
    run_dir = setup[3]

    def foreign(_messages):
        metrics = json.loads((run_dir / mt.METRICS).read_text(encoding="utf-8"))
        metrics["run_id"] = "someone-else"
        (run_dir / mt.METRICS).write_text(json.dumps(metrics), encoding="utf-8")
        return action("get_evaluation_facts")

    script = happy_script(run_dir)
    script[4] = foreign
    script[5:7] = [final("The facts were refused.")]
    _, result = run(setup, script)
    assert result.status == "failed" and result.selected_model is None
    assert any("not from this run" in p for p in result.problems)
    assert not (run_dir / mt.FORECAST).exists()  # nothing downstream of foreign metrics is kept
    assert not (run_dir / mt.EVALUATION_REPORT).exists()
    assert any("another run" in f["reason"] for f in result.tool_failures)


def test_budget_hook_is_removed_after_the_run(setup):
    from crewai.hooks import get_before_llm_call_hooks

    before = len(get_before_llm_call_hooks())
    run(setup, [], max_calls=5, max_tokens=1000)
    assert len(get_before_llm_call_hooks()) == before


def test_caps_are_required(setup):
    raw, scope, runs, _ = setup
    with pytest.raises(TypeError):
        c2.run_data_scientist_crew(fake_llm([]), raw, scope, runs, RUN_ID)


def test_the_run_artifacts_reader_never_opens_features_or_the_model(setup):
    run_dir = setup[3]
    run(setup, happy_script(run_dir))
    loaded = ra.load_run(RUN_ID, setup[2])
    for name in ("features.csv", "model.joblib", "clean_data.csv"):
        with pytest.raises(ValueError):
            loaded.text(name)
    assert loaded.text("evaluation_report.md") is not None
    assert loaded.json(c2.REPORT_FILE)["status"] == "completed"


def test_agent_6_task_carries_the_wording_rules(setup):
    raw, scope, _runs, run_dir = setup
    crew = c2.build_crew(fake_llm([]), dt.RunPaths(raw, scope, run_dir))
    text = crew.tasks[2].description
    for expected in (
        "Wording rules",
        "never state or imply guaranteed or expected future reliability",
        "do not call a difference significant, meaningful",
        "Do not recommend using or relying on the model",
        "Acceptable:",
        "Unacceptable: 'These results provide a reliable basis",
        "Unacceptable: 'The improvement is meaningful.'",
        "Unacceptable: 'Ridge will keep outperforming the baseline.'",
    ):
        assert expected in text
    assert f"at most {dt.MAX_SAVE_ATTEMPTS} attempts" in text  # the retry limit is unchanged


@pytest.mark.parametrize("bad", ["../escape", "a/b", "..", ".hidden", "x" * 80, "a b", "run\n"])
def test_a_run_id_that_could_leave_the_runs_folder_is_refused_and_nothing_is_touched(setup, bad):
    raw, scope, runs, run_dir = setup
    before = crew1_digests(run_dir)
    outside = runs.parent / "escape"
    outside.mkdir(exist_ok=True)
    (outside / c2.REPORT_FILE).write_text("keep me", encoding="utf-8")
    (outside / mt.METRICS).write_text("keep me", encoding="utf-8")
    with pytest.raises(ValueError):
        c2.run_data_scientist_crew(fake_llm([]), raw, scope, runs, bad, **CAPS)
    assert (outside / c2.REPORT_FILE).read_text(encoding="utf-8") == "keep me"
    assert (outside / mt.METRICS).read_text(encoding="utf-8") == "keep me"
    assert crew1_digests(run_dir) == before
