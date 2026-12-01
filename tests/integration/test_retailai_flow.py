"""The whole Flow with a scripted fake LLM: real gates, crews, agents and tools; synthetic data;
no network and no cost. Covers the happy path, every gate and stage failure, budget exhaustion,
fallback warnings, interruption handling, state rules and run isolation."""

from __future__ import annotations

import json
import logging
import os
import shutil
import socket
import stat
from pathlib import Path

import pandas as pd
import pytest

from src.crews import data_analyst_crew as c1
from src.crews import data_scientist_crew as c2
from src.flows import gates, manifest
from src.flows import retailai_flow as rf
from src.flows.state import FlowState, FlowStateError, FlowStatus, StageNotAllowed
from src.ml import models, reports
from src.tools import ml_tools as mt
from tests.conftest import ITEMS, write_scope_file
from tests.fake_llm import action, fake_llm, final
from tests.integration.test_data_analyst_crew import happy_script as crew1_script
from tests.integration.test_data_scientist_crew import happy_script as crew2_script

RUN_ID = "flow-run"
CAPS = {"max_calls": 100, "max_tokens": 1_000_000}
SECRET = "topsecret-value-123"
S = FlowStatus


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Any connection to a non-local address fails the test."""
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
def env(m5_raw_dir: Path, tmp_path: Path):
    scope = write_scope_file(tmp_path / "scope.json", ITEMS)
    return m5_raw_dir, scope, tmp_path / "runs"


def script(run_dir: Path) -> list:
    """Crew 1's scripted steps, then Crew 2's (one shared fake LLM, like the real Flow)."""
    return crew1_script(run_dir) + crew2_script(run_dir)


def flow(env, responses, run_id=RUN_ID, **overrides):
    raw, scope, runs = env
    llm = fake_llm(responses)
    kwargs = CAPS | overrides
    return llm, rf.run_flow(llm, raw, scope, runs, run_id, **kwargs)


def happy(env, **overrides):
    run_dir = env[2] / RUN_ID
    return flow(env, script(run_dir), **overrides)


def report(env, run_id=RUN_ID) -> dict:
    return json.loads((env[2] / run_id / rf.REPORT_FILE).read_text(encoding="utf-8"))


def digests_of(folder: Path) -> dict[str, str]:
    return gates.file_digests(folder, sorted(p.name for p in folder.iterdir() if p.is_file()))


class Spy:
    """Wraps a crew runner and records whether and how it was called."""

    def __init__(self, runner):
        self.runner, self.calls = runner, []

    def __call__(self, *args, **kwargs):
        self.calls.append(kwargs)
        return self.runner(*args, **kwargs)


# --------------------------------------------------------------------- happy path


def test_the_whole_flow_completes_and_writes_everything(env):
    llm, result = happy(env)
    run_dir = env[2] / RUN_ID
    assert result.status == "COMPLETED", result.errors
    assert result.errors == [] and result.warnings == [] and result.failed_stage is None
    assert llm.responses == [] and len(llm.calls) == 15  # every scripted step, none left over
    for name in (*c1.REQUIRED_OUTPUTS, *c2.REQUIRED_OUTPUTS, c1.REPORT_FILE, c2.REPORT_FILE):
        assert (run_dir / name).is_file(), name
    for name in (manifest.MANIFEST_FILE, rf.REPORT_FILE, "flow.log"):
        assert (run_dir / name).is_file(), name
    assert not list(run_dir.glob("*.tmp"))


def test_the_report_records_states_gates_and_budget(env):
    happy(env)
    data = report(env)
    assert data["report_state"] == "final" and data["status"] == "COMPLETED"
    path = [t["to_status"] for t in data["transitions"]]
    assert path == [
        "INGESTED",
        "ANALYST_DONE",
        "CONTRACT_OK",
        "SCIENTIST_DONE",
        "FORECAST_OK",
        "COMPLETED",
    ]
    assert set(data["gates"]) == {"ingestion", "gate1", "gate2"}
    assert all(g["status"] == "pass" for g in data["gates"].values())
    assert len(data["gates"]["gate2"]["checks"]) == 14
    budget = data["budget"]
    assert budget["calls_used"] == 15 and set(budget["used_by_stage"]) == {"crew1", "crew2"}
    assert budget["refusals"] == [] and data["crews"]["crew2"]["status"] == "completed"
    assert data["crews"]["crew2"]["selected_model"] in {"ridge", "random_forest"}
    assert data["recommendation_status"] == "not_run"
    assert data["files"] == {
        "run_manifest": True,
        "crew1_report": True,
        "crew2_report": True,
        "flow_log": True,
    }


def test_crew2_gets_the_budget_crew1_left(env):
    spy1, spy2 = Spy(c1.run_data_analyst_crew), Spy(c2.run_data_scientist_crew)
    raw, scope, runs = env
    llm = fake_llm(script(runs / RUN_ID), tokens_per_call=1000)
    rf.run_flow(
        llm,
        raw,
        scope,
        runs,
        RUN_ID,
        max_calls=40,
        max_tokens=150_000,
        crew1_runner=spy1,
        crew2_runner=spy2,
    )
    assert (spy1.calls[0]["max_calls"], spy1.calls[0]["max_tokens"]) == (40, 150_000)
    used = report(env)["budget"]["used_by_stage"]["crew1"]
    assert used["calls"] == 8 and used["tokens"] == 8000
    assert (spy2.calls[0]["max_calls"], spy2.calls[0]["max_tokens"]) == (32, 142_000)
    assert report(env)["budget"]["tokens_used"] == 15_000


def test_no_console_panel_is_printed(env, capsys):
    happy(env)
    out = capsys.readouterr()
    assert "╭" not in out.out + out.err


def test_the_flow_log_names_the_stage_and_the_origin_of_each_line(env):
    happy(env)
    lines = (env[2] / RUN_ID / "flow.log").read_text(encoding="utf-8").splitlines()
    text = "\n".join(lines)
    for stage in ("ingestion", "crew1", "gate1", "crew2", "gate2", "finish"):
        assert f"[{stage}]" in text
    assert "src.crews.data_analyst_crew:" in text and "src.crews.data_scientist_crew:" in text
    assert "src.flows.state:" in text and "INGESTED -> ANALYST_DONE" in text
    assert all(" [" in line for line in lines if line[:2] == "20")


# ----------------------------------------------------------------- state and start


def test_the_flow_cannot_run_without_an_initialized_state(tmp_path):
    bare = rf.RetailAIFlow(suppress_flow_events=True, tracing=False)
    with pytest.raises(FlowStateError):
        bare.kickoff()
    with pytest.raises(ValueError):
        rf.FlowHolder(fs=FlowState(run_id="../x"))  # the run id is validated before anything runs


@pytest.mark.parametrize("run_id", ["../other", "a/b", "", "x" * 80, ".hidden"])
def test_an_invalid_run_id_is_refused_before_anything_is_created(env, run_id):
    with pytest.raises(ValueError):
        flow(env, [], run_id=run_id or "bad id")
    assert not env[2].exists() or list(env[2].iterdir()) == []


def test_a_stage_cannot_start_out_of_order(env):
    raw, scope, runs = env
    state = FlowState(run_id=RUN_ID)
    test_flow = rf.RetailAIFlow(initial_state=rf.FlowHolder(fs=state), suppress_flow_events=True)
    test_flow._ctx = rf._Context(
        llm=None,
        raw_dir=raw,
        scope_path=scope,
        run_dir=runs,
        scope=None,
        budget=rf.FlowBudget(10, 10),
        secrets=(),
        crew1_runner=None,
        crew2_runner=None,
    )
    with pytest.raises(StageNotAllowed):
        test_flow._stage("crew2", lambda *_: None)
    assert test_flow.state.fs.status == S.PENDING


# ------------------------------------------------------------- ingestion and scope


def test_an_ingestion_failure_stops_before_any_crew_and_keeps_the_manifest(env):
    raw, _scope, _runs = env
    calendar = pd.read_csv(raw / "calendar.csv")
    calendar.drop(index=[30]).to_csv(raw / "calendar.csv", index=False)
    spy1, spy2 = Spy(c1.run_data_analyst_crew), Spy(c2.run_data_scientist_crew)
    llm, result = flow(env, script(env[2] / RUN_ID), crew1_runner=spy1, crew2_runner=spy2)
    run_dir = env[2] / RUN_ID
    assert result.status == "FAILED" and result.failed_stage == "ingestion"
    assert llm.calls == [] and spy1.calls == [] and spy2.calls == []  # nothing started
    data = report(env)
    assert data["gates"]["ingestion"]["status"] == "fail" and data["gates"]["ingestion"]["reason"]
    assert data["budget"]["calls_used"] == 0 and data["errors"][0].startswith("ingestion:")
    assert not (run_dir / "clean_data.csv").exists()
    made = manifest.read_manifest(run_dir)
    assert made is not None and made["scope"]["n_items"] == len(ITEMS)
    assert [f["file"] for f in made["dataset"]["files"]] == [
        "calendar.csv",
        "sales_train_evaluation.csv",
        "sell_prices.csv",
    ]


def test_a_missing_raw_file_is_recorded_in_the_manifest_and_fails_ingestion(env):
    (env[0] / "sell_prices.csv").unlink()
    _llm, result = flow(env, [])
    made = manifest.read_manifest(env[2] / RUN_ID)
    assert result.failed_stage == "ingestion"
    assert any("error" in f for f in made["dataset"]["files"])


def test_an_unusable_scope_fails_the_run_with_a_manifest_and_no_llm_call(env):
    _raw, scope, runs = env
    scope.write_text("not json", encoding="utf-8")
    llm, result = flow(env, [])
    assert result.status == "FAILED" and result.failed_stage == "ingestion"
    assert "scope" in result.errors[0] and llm.calls == []
    made = manifest.read_manifest(runs / RUN_ID)
    assert made["scope"]["error"] and "forecast_windows" not in made


# ---------------------------------------------------------------- crew failures


def test_a_crew1_failure_stops_the_run_before_gate1_and_crew2(env):
    spy2 = Spy(c2.run_data_scientist_crew)
    _llm, result = flow(env, [], crew2_runner=spy2)  # the fake LLM fails on its first call
    assert result.status == "FAILED" and result.failed_stage == "crew1"
    assert spy2.calls == [] and "Crew 1 failed" in result.errors[0]
    data = report(env)
    assert "gate1" not in data["gates"] and data["crews"]["crew1"]["status"] == "failed"


def test_an_exception_in_a_crew_runner_fails_the_run_cleanly(env):
    def boom(*_a, **_k):
        raise RuntimeError(f"auth failed with {SECRET}")

    _llm, result = flow(env, [], crew1_runner=boom, secrets=[SECRET])
    assert result.failed_stage == "crew1" and "RuntimeError" in result.errors[0]
    run_dir = env[2] / RUN_ID
    for name in (rf.REPORT_FILE, "flow.log"):
        assert SECRET not in (run_dir / name).read_text(encoding="utf-8")


def test_a_gate1_failure_stops_before_crew2_and_keeps_crew1_files(env):
    def tamper_after(*args, **kwargs):
        result = c1.run_data_analyst_crew(*args, **kwargs)
        folder = Path(args[3]) / args[4]
        clean = pd.read_csv(folder / "clean_data.csv")
        clean.loc[0, "units_sold"] = -5  # the clean data no longer matches the contract
        clean.to_csv(folder / "clean_data.csv", index=False)
        return result

    spy2 = Spy(c2.run_data_scientist_crew)
    llm, result = flow(env, script(env[2] / RUN_ID), crew1_runner=tamper_after, crew2_runner=spy2)
    assert result.status == "FAILED" and result.failed_stage == "gate1"
    assert spy2.calls == [] and len(llm.calls) == 8  # only Crew 1 used the LLM
    data = report(env)
    assert "contract_matches_clean_data" in data["gates"]["gate1"]["failed_checks"]
    assert data["transitions"][-1]["to_status"] == "FAILED"
    assert (env[2] / RUN_ID / "eda_report.html").is_file()  # Crew 1's work stays


def test_a_crew2_failure_keeps_every_crew1_artifact_unchanged(env):
    def failing_crew2(*args, **kwargs):
        raise RuntimeError("Crew 2 broke")

    before = {}

    def snapshot_then_run(*args, **kwargs):
        result = c1.run_data_analyst_crew(*args, **kwargs)
        before.update(gates.crew1_digests(Path(args[3]) / args[4]))
        return result

    _llm, result = flow(
        env, script(env[2] / RUN_ID), crew1_runner=snapshot_then_run, crew2_runner=failing_crew2
    )
    run_dir = env[2] / RUN_ID
    assert result.status == "FAILED" and result.failed_stage == "crew2"
    assert gates.crew1_digests(run_dir) == before and len(before) >= 8
    assert report(env)["gates"]["gate1"]["status"] == "pass" and "gate2" not in report(env)["gates"]


def test_a_crew2_failure_reported_by_its_runner_fails_the_run(env):
    run_dir = env[2] / RUN_ID
    responses = crew1_script(run_dir)  # Crew 2 then gets no scripted answers and fails
    _llm, result = flow(env, responses)
    assert result.status == "FAILED" and result.failed_stage == "crew2"
    assert "Crew 2 failed" in result.errors[0]
    assert report(env)["crews"]["crew2"]["status"] == "failed"
    assert json.loads((run_dir / c2.REPORT_FILE).read_text())["status"] == "failed"


def test_a_gate2_failure_fails_the_run_after_crew2(env):
    def corrupt_after(*args, **kwargs):
        result = c2.run_data_scientist_crew(*args, **kwargs)
        folder = Path(args[3]) / args[4]
        table = pd.read_csv(folder / "forecast.csv")
        table.loc[0, "predicted_units"] = -1.0
        table.to_csv(folder / "forecast.csv", index=False)
        return result

    _llm, result = flow(env, script(env[2] / RUN_ID), crew2_runner=corrupt_after)
    assert result.status == "FAILED" and result.failed_stage == "gate2"
    data = report(env)
    assert data["gates"]["gate2"]["failed_checks"] == ["future_forecast_valid"]
    assert "negative" in data["errors"][0]
    assert data["crews"]["crew2"]["status"] == "completed"  # the crew said so; the gate disagreed


def test_gate2_catches_a_crew1_file_changed_during_crew2(env):
    def change_crew1_file(*args, **kwargs):
        result = c2.run_data_scientist_crew(*args, **kwargs)
        (Path(args[3]) / args[4] / "insights.md").write_text("# Rewritten\n", encoding="utf-8")
        return result

    _llm, result = flow(env, script(env[2] / RUN_ID), crew2_runner=change_crew1_file)
    assert result.failed_stage == "gate2"
    assert "crew1_artifacts_preserved" in report(env)["gates"]["gate2"]["failed_checks"]


# ------------------------------------------------------------------------ budget


def test_too_little_budget_for_crew1_refuses_it_with_no_llm_call(env):
    llm, result = happy(env, max_calls=5, max_tokens=1_000_000)
    assert result.status == "FAILED" and result.failed_stage == "crew1" and llm.calls == []
    refusal = report(env)["budget"]["refusals"]
    assert refusal[0]["stage"] == "crew1" and "Not enough LLM budget left" in refusal[0]["reason"]
    assert "Not enough LLM budget left for crew1" in result.errors[0]


def test_exhausted_budget_after_crew1_refuses_crew2_and_records_it(env):
    spy2 = Spy(c2.run_data_scientist_crew)
    llm, result = flow(
        env, script(env[2] / RUN_ID), max_calls=12, max_tokens=1_000_000, crew2_runner=spy2
    )
    assert result.status == "FAILED" and result.failed_stage == "crew2"
    assert spy2.calls == [] and len(llm.calls) == 8  # Crew 2 never started
    data = report(env)
    reason = data["budget"]["refusals"][0]["reason"]
    assert "left for crew2" in reason and "4 call(s)" in reason and "at least 7 call(s)" in reason
    assert reason in data["errors"][0]
    assert data["budget"]["calls_remaining"] == 4
    assert (env[2] / RUN_ID / "clean_data.csv").is_file()  # Crew 1's artifacts are kept


def test_a_crew_cut_off_by_its_share_of_the_budget_fails_the_run(env):
    run_dir = env[2] / RUN_ID
    second = crew2_script(run_dir)
    second[5:5] = [  # one rejected narrative attempt: Crew 2 now needs 8 calls, not 7
        action("save_evaluation_narrative", summary="Sales will grow 10%.", interpretation="x")
    ]
    llm, result = flow(env, crew1_script(run_dir) + second, max_calls=15)  # Crew 2 gets 7
    assert result.status == "FAILED" and result.failed_stage == "crew2"
    assert len(llm.calls) == 15 and "Crew 2 failed" in result.errors[0]
    assert any("LLM budget" in e for e in result.errors)


def test_the_token_cap_is_shared_by_both_crews(env):
    raw, scope, runs = env
    llm = fake_llm(script(runs / RUN_ID), tokens_per_call=5000)
    result = rf.run_flow(llm, raw, scope, runs, RUN_ID, max_calls=100, max_tokens=50_000)
    # Crew 1 uses 8 calls x 5,000 = 40,000 tokens; 10,000 are left and Crew 2 needs 20,000
    assert result.failed_stage == "crew2" and len(llm.calls) == 8
    assert "10000 token(s) remain" in result.errors[0]
    assert report(env)["budget"]["tokens_remaining"] == 10_000


# --------------------------------------------------------------- fallback warnings


def bad(n: int) -> str:
    return f"# Insights\n\nSales will grow 1{n}% next year, not causal."


def test_crew1_template_insights_end_with_warnings_not_failure(env):
    run_dir = env[2] / RUN_ID
    responses = crew1_script(run_dir)
    responses[6:8] = [action("save_insights", markdown=bad(i)) for i in range(3)] + [
        final("I could not save the insights.")
    ]
    _llm, result = flow(env, responses + crew2_script(run_dir))
    assert result.status == "COMPLETED_WITH_WARNINGS" and result.errors == []
    assert len(result.warnings) == 1 and result.warnings[0].startswith("crew1: the template")
    assert "citation check rejected all 3 attempts" in result.warnings[0]
    data = report(env)
    assert (
        data["warnings"] == result.warnings
        and data["crews"]["crew1"]["insights_source"] == "template"
    )
    assert all(g["status"] == "pass" for g in data["gates"].values())
    assert data["transitions"][-1]["to_status"] == "COMPLETED_WITH_WARNINGS"


def test_crew2_template_reports_end_with_warnings_not_failure(env):
    run_dir = env[2] / RUN_ID
    responses = crew2_script(run_dir)
    responses[5:7] = [
        action(
            "save_evaluation_narrative", summary=f"Sales will grow 1{n}%.", interpretation=f"x{n}"
        )
        for n in range(3)
    ] + [final("I could not save the narrative.")]
    _llm, result = flow(env, crew1_script(run_dir) + responses)
    assert result.status == "COMPLETED_WITH_WARNINGS" and result.errors == []
    assert result.warnings[0].startswith("crew2: the template evaluation report")
    assert "citation check rejected all 3 attempts" in result.warnings[0]
    assert report(env)["gates"]["gate2"]["status"] == "pass"  # the template reports are valid
    text = (run_dir / mt.EVALUATION_REPORT).read_text(encoding="utf-8")
    assert reports.FALLBACK_MARKER in text


def test_both_fallbacks_give_two_warnings_and_a_passed_gate2(env):
    run_dir = env[2] / RUN_ID
    first = crew1_script(run_dir)
    first[6:8] = [action("save_insights", markdown=bad(i)) for i in range(3)] + [final("no")]
    second = crew2_script(run_dir)[:5] + [final("Nothing to add.")]
    _llm, result = flow(env, first + second)
    assert result.status == "COMPLETED_WITH_WARNINGS" and len(result.warnings) == 2
    assert [w.split(":")[0] for w in result.warnings] == ["crew1", "crew2"]


def test_a_fallback_never_hides_a_failed_gate(env):
    def corrupt_after(*args, **kwargs):
        result = c2.run_data_scientist_crew(*args, **kwargs)
        (Path(args[3]) / args[4] / "model_card.md").unlink()
        return result

    run_dir = env[2] / RUN_ID
    first = crew1_script(run_dir)
    first[6:8] = [action("save_insights", markdown=bad(i)) for i in range(3)] + [final("no")]
    _llm, result = flow(env, first + crew2_script(run_dir), crew2_runner=corrupt_after)
    assert result.status == "FAILED" and result.failed_stage == "gate2"
    assert result.warnings and "required_files" in report(env)["gates"]["gate2"]["failed_checks"]


# -------------------------------------------------------------------- interruption


def root_handlers() -> list:
    return list(logging.getLogger().handlers)


def test_an_interrupt_writes_the_final_report_and_reraises(env):
    def interrupted(*_a, **_k):
        raise KeyboardInterrupt

    handlers = root_handlers()
    with pytest.raises(KeyboardInterrupt):
        flow(env, [], crew1_runner=interrupted)
    data = report(env)
    assert data["report_state"] == "final" and data["status"] == "FAILED"
    assert data["interrupted"] == "KeyboardInterrupt" and data["failed_stage"] == "flow"
    assert "interrupted by KeyboardInterrupt" in data["errors"][0]
    assert root_handlers() == handlers  # the run log handler is gone
    assert manifest.read_manifest(env[2] / RUN_ID) is not None


def test_a_running_report_exists_before_the_first_llm_call(env):
    seen = {}

    def peek(*args, **kwargs):
        seen["report"] = json.loads((Path(args[3]) / args[4] / rf.REPORT_FILE).read_text())
        seen["manifest"] = manifest.read_manifest(Path(args[3]) / args[4])
        raise RuntimeError("stop")

    flow(env, [], crew1_runner=peek)
    assert seen["report"]["report_state"] == "running" and seen["report"]["status"] == "INGESTED"
    assert seen["manifest"]["run_id"] == RUN_ID  # written before Crew 1 could call the LLM


def test_an_interrupt_after_gate2_keeps_the_validated_forecast(env):
    state = FlowState(run_id=RUN_ID)
    for status in (S.INGESTED, S.ANALYST_DONE, S.CONTRACT_OK, S.SCIENTIST_DONE, S.FORECAST_OK):
        state.advance(status, "test")
    rf._close_after_error(state, None, "KeyboardInterrupt")
    assert state.status == S.COMPLETED_WITH_WARNINGS and not state.errors
    assert "before the Flow finished" in state.warnings[0]


def test_an_interrupt_in_the_middle_fails_the_run_at_the_flow(env):
    state = FlowState(run_id=RUN_ID)
    state.advance(S.INGESTED, "test")
    rf._close_after_error(state, None, "KeyboardInterrupt")
    assert state.status == S.FAILED and state.failed_stage == "flow"
    rf._close_after_error(state, None, "again")  # a finished run is left alone
    assert len(state.errors) == 1


# ------------------------------------------------------- run isolation and logging


def test_two_runs_are_isolated_from_each_other(env):
    handlers = root_handlers()
    _llm, first = flow(env, script(env[2] / "run-one"), run_id="run-one")
    folder_one = env[2] / "run-one"
    before = digests_of(folder_one)
    _llm, second = flow(env, script(env[2] / "run-two"), run_id="run-two")
    assert first.status == second.status == "COMPLETED"
    assert digests_of(folder_one) == before  # the second run never touched the first
    log_one = (folder_one / "flow.log").read_text(encoding="utf-8")
    log_two = (env[2] / "run-two" / "flow.log").read_text(encoding="utf-8")
    assert "run-two" not in log_one and "run-one" not in log_two
    assert root_handlers() == handlers
    ids = {
        json.loads((env[2] / r / name).read_text())["run_id"]
        for r in ("run-one", "run-two")
        for name in (rf.REPORT_FILE, c1.REPORT_FILE, c2.REPORT_FILE, "metrics.json")
    }
    assert ids == {"run-one", "run-two"}
    assert json.loads((env[2] / "run-two" / "metrics.json").read_text())["run_id"] == "run-two"


def test_a_used_run_folder_is_refused_and_left_untouched(env):
    happy(env)
    folder = env[2] / RUN_ID
    before = digests_of(folder)
    with pytest.raises(FileExistsError):
        flow(env, script(folder))
    assert digests_of(folder) == before


def test_nothing_is_logged_into_a_finished_runs_log_afterwards(env):
    happy(env)
    log = env[2] / RUN_ID / "flow.log"
    size = log.stat().st_size
    logging.getLogger("something.else").warning("after the run")
    assert log.stat().st_size == size


def test_secrets_never_reach_the_log_the_report_or_the_manifest(env):
    def leak(*args, **kwargs):
        logging.getLogger(__name__).warning("key is %s", SECRET)
        raise RuntimeError(f"auth failed with {SECRET} and sk-abcdefghijklmnop")

    flow(env, [], crew1_runner=leak, secrets=[SECRET], llm_model="gpt-test")
    run_dir = env[2] / RUN_ID
    for name in ("flow.log", rf.REPORT_FILE, manifest.MANIFEST_FILE):
        text = (run_dir / name).read_text(encoding="utf-8")
        assert SECRET not in text and "sk-abcdefghijklmnop" not in text


def test_standalone_crew_logging_is_not_changed_by_the_flow(env):
    from src.utils.logging_setup import setup_logging

    handlers = root_handlers()
    happy(env)
    setup_logging("INFO", env[2] / "crew1.log")  # the standalone crew command's way
    added = [h for h in root_handlers() if h not in handlers]
    assert any(isinstance(h, logging.FileHandler) for h in added)
    for handler in added:
        logging.getLogger().removeHandler(handler)
        handler.close()
    assert not (env[2] / RUN_ID / "crew1.log").exists()  # a Flow run writes flow.log only


# ----------------------------------------------------------------------- manifest


def test_the_manifest_records_what_the_run_was_made_of(env):
    happy(env, llm_model="gpt-test")
    run_dir = env[2] / RUN_ID
    made = manifest.read_manifest(run_dir)
    assert made["run_id"] == RUN_ID and made["seeds"]["models"] == models.SEED
    assert made["python"] and made["libraries"]["scikit-learn"] and made["libraries"]["crewai"]
    assert made["scope"]["store_id"] == "CA_1" and made["scope"]["n_items"] == len(ITEMS)
    first, last = made["split_days"]["test"]
    assert last - first == 27 and made["forecast_windows"]["future"]["first_day"] == last + 1
    assert set(made["forecast_windows"]) == {
        "backtest_1",
        "backtest_2",
        "backtest_3",
        "test",
        "future",
    }
    assert made["models"]["grids"]["ridge"] == {"alpha": [1.0, 100.0]}  # the grid this run used
    assert made["schemas"]["metrics"] == "2.1.0"
    assert made["llm"] == {"model": "gpt-test", "flow_max_calls": 100, "flow_max_tokens": 1_000_000}
    import hashlib

    for entry in made["dataset"]["files"]:
        digest = hashlib.sha256((env[0] / entry["file"]).read_bytes()).hexdigest()
        assert entry["sha256"] == digest
    assert set(made["git"]) == {"commit", "uncommitted_changes"}
    text = json.dumps(made)
    assert "units_sold" not in text and "OPENAI" not in text and "api_key" not in text


def test_the_manifest_is_written_once_and_cannot_be_overwritten(env):
    happy(env)
    run_dir = env[2] / RUN_ID
    original = (run_dir / manifest.MANIFEST_FILE).read_bytes()
    assert not os.stat(run_dir / manifest.MANIFEST_FILE).st_mode & stat.S_IWUSR
    with pytest.raises(FileExistsError):
        manifest.write_manifest(run_dir, {"run_id": "other"})
    assert (run_dir / manifest.MANIFEST_FILE).read_bytes() == original


def test_git_state_is_null_when_git_is_unavailable(tmp_path, monkeypatch):
    assert manifest.git_state(tmp_path) == {"commit": None, "uncommitted_changes": None}
    monkeypatch.setenv("PATH", "")  # no git program at all
    assert manifest.git_state() == {"commit": None, "uncommitted_changes": None}


def test_git_state_reports_commit_and_changes_in_a_repository():
    state = manifest.git_state(Path.cwd())
    if state["commit"] is not None:  # this checkout is a git repository
        assert len(state["commit"]) == 40 and isinstance(state["uncommitted_changes"], bool)


def test_a_missing_git_never_fails_the_run(env, monkeypatch):
    monkeypatch.setattr(
        manifest, "git_state", lambda *_a, **_k: {"commit": None, "uncommitted_changes": None}
    )
    _llm, result = happy(env)
    assert result.status == "COMPLETED"
    assert manifest.read_manifest(env[2] / RUN_ID)["git"]["commit"] is None


def test_caps_are_required(env):
    raw, scope, runs = env
    with pytest.raises(TypeError):
        rf.run_flow(fake_llm([]), raw, scope, runs, RUN_ID)


def test_the_flow_files_are_known_to_the_reader(env):
    from src.repositories import run_artifacts as ra

    assert ra.FLOW_REPORT_FILE == rf.REPORT_FILE and ra.MANIFEST_FILE == manifest.MANIFEST_FILE
    assert ra.FLOW_LOG_FILE == "flow.log"


def test_copying_a_finished_run_gives_the_same_gate_results(env, tmp_path):
    """The gates depend only on the files, never on the process that made them."""
    happy(env)
    copy = tmp_path / "elsewhere" / RUN_ID
    shutil.copytree(env[2] / RUN_ID, copy)
    from src.data.scope import load_scope

    scope = load_scope(env[1])
    digests = gates.crew1_digests(copy)
    assert gates.gate1(copy, scope).passed and gates.gate2(copy, scope, digests).passed


def test_the_flow_turns_crewai_telemetry_and_tracing_off_even_if_the_environment_says_on(
    env, monkeypatch
):
    from src.utils.llm import TELEMETRY_OFF

    for name in TELEMETRY_OFF:
        monkeypatch.setenv(name, "false" if TELEMETRY_OFF[name] == "true" else "true")
    flow(env, [])  # fails fast, but the Flow has set the process up first
    assert {n: os.environ[n] for n in TELEMETRY_OFF} == TELEMETRY_OFF


def test_the_flow_context_never_shows_the_llm_object_in_its_repr(env):
    class KeyHoldingLLM:
        def __repr__(self) -> str:
            return f"LLM(api_key={SECRET})"

    raw, scope, runs = env
    ctx = rf._Context(
        llm=KeyHoldingLLM(),
        raw_dir=raw,
        scope_path=scope,
        run_dir=runs / RUN_ID,
        scope=None,
        budget=rf.FlowBudget(10, 10),
        secrets=(SECRET,),
        crew1_runner=None,
        crew2_runner=None,
    )
    assert SECRET not in repr(ctx) and SECRET not in str(ctx)
