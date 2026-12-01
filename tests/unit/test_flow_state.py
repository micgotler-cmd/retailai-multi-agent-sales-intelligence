"""Tests for the Flow state: legal transitions, failure handling, stage guards and isolation."""

from __future__ import annotations

import itertools
import json

import pytest

from src.flows import state as st
from src.flows.gates import GateCheck, GateResult
from src.flows.state import FlowState, FlowStatus, IllegalTransition, StageNotAllowed

S = FlowStatus
HAPPY_PATH = [
    S.INGESTED,
    S.ANALYST_DONE,
    S.CONTRACT_OK,
    S.SCIENTIST_DONE,
    S.FORECAST_OK,
    S.COMPLETED,
]


def make(status: FlowStatus = S.PENDING) -> FlowState:
    """A state moved along the happy path to `status`."""
    state = FlowState(run_id="20261201-100000-abc123")
    for step in HAPPY_PATH:
        if state.status == status:
            break
        state.advance(step, "test")
    return state


def gate(name: str, passed: bool, reason: str = "broken") -> GateResult:
    return GateResult(name, [GateCheck("a_rule", passed, "fine" if passed else reason)])


# ------------------------------------------------------------------- transitions


def test_the_happy_path_is_legal_and_logged():
    state = make()
    for step in HAPPY_PATH:
        state.advance(step, "ok")
    assert state.status == S.COMPLETED and state.is_terminal
    pairs = [(t.from_status, t.to_status) for t in state.transitions]
    assert pairs == list(itertools.pairwise([S.PENDING, *HAPPY_PATH]))
    assert all(t.time and t.reason == "ok" for t in state.transitions)


@pytest.mark.parametrize(
    ("current", "target"),
    [(a, b) for a in FlowStatus for b in FlowStatus if b not in st.TRANSITIONS[a]],
)
def test_every_transition_outside_the_table_is_refused(current, target):
    state = make()
    state.__dict__["status"] = current  # put the state anywhere, bypassing the guard
    with pytest.raises(IllegalTransition):
        state.advance(target, "not allowed")
    assert state.status == current and len(state.transitions) == 0


def test_stages_cannot_be_skipped():
    state = make()
    with pytest.raises(IllegalTransition):
        state.advance(S.CONTRACT_OK, "skipping Crew 1 and Gate 1")
    assert state.status == S.PENDING


def test_terminal_states_have_no_way_out():
    for terminal in (S.COMPLETED, S.COMPLETED_WITH_WARNINGS, S.FAILED):
        assert st.TRANSITIONS[terminal] == frozenset()
    assert st.TERMINAL == {S.COMPLETED, S.COMPLETED_WITH_WARNINGS, S.FAILED}


def test_a_validated_forecast_cannot_be_failed_afterwards():
    state = make(S.FORECAST_OK)
    with pytest.raises(IllegalTransition):
        state.fail("agent7", "RAG is down")
    assert state.status == S.FORECAST_OK and state.errors == []
    state.finish(["RAG is down"])  # a later problem is a warning
    assert state.status == S.COMPLETED_WITH_WARNINGS and state.warnings == ["RAG is down"]


def test_status_cannot_be_assigned_directly():
    state = make()
    for name, value in (("status", S.COMPLETED), ("failed_stage", None), ("transitions", [])):
        with pytest.raises(AttributeError):
            setattr(state, name, value)
    assert state.status == S.PENDING


def test_a_string_status_is_accepted_only_if_it_is_a_real_status():
    state = make()
    state.advance("INGESTED", "as text")
    assert state.status == S.INGESTED
    with pytest.raises(ValueError):
        state.advance("NOT_A_STATUS", "bad")


# ---------------------------------------------------------------------- failures


def test_fail_records_the_stage_and_the_reason():
    state = make(S.ANALYST_DONE)
    state.fail("gate1", "contract does not match")
    assert state.status == S.FAILED and state.failed_stage == "gate1"
    assert state.errors == ["gate1: contract does not match"]
    assert state.transitions[-1].reason == "gate1: contract does not match"
    with pytest.raises(IllegalTransition):
        state.fail("gate1", "again")  # a failed run cannot fail again or recover


def test_a_failed_run_cannot_start_any_stage():
    for status in (S.PENDING, S.INGESTED, S.ANALYST_DONE, S.CONTRACT_OK, S.SCIENTIST_DONE):
        state = make(status)
        state.fail("somewhere", "boom")
        for stage in st.STAGE_STARTS_FROM:
            assert not state.can_start(stage)
            with pytest.raises(StageNotAllowed):
                state.ensure_can_start(stage)


# ------------------------------------------------------------------------ gates


def test_a_passing_gate_moves_to_the_next_status():
    state = make(S.ANALYST_DONE)
    assert state.apply_gate(gate("gate1", True)) is True
    assert state.status == S.CONTRACT_OK
    assert state.gates["gate1"]["status"] == "pass"


def test_a_failing_gate_fails_the_run_with_its_reason_and_blocks_the_next_stage():
    state = make(S.ANALYST_DONE)
    assert state.apply_gate(gate("gate1", False, "columns differ")) is False
    assert state.status == S.FAILED and state.failed_stage == "gate1"
    assert "a_rule: columns differ" in state.errors[0]
    assert state.gates["gate1"]["failed_checks"] == ["a_rule"]
    assert not state.can_start("crew2")
    with pytest.raises(StageNotAllowed):
        state.ensure_can_start("crew2")


def test_a_gate_with_no_checks_does_not_pass():
    state = make(S.ANALYST_DONE)
    assert state.apply_gate(GateResult("gate1")) is False and state.status == S.FAILED


@pytest.mark.parametrize(
    ("gate_name", "wrong_status"),
    [
        ("gate1", S.PENDING),
        ("gate1", S.CONTRACT_OK),
        ("gate2", S.CONTRACT_OK),
        ("ingestion", S.INGESTED),
        ("gate2", S.FORECAST_OK),
    ],
)
def test_a_gate_cannot_be_judged_out_of_order_or_twice(gate_name, wrong_status):
    state = make(wrong_status)
    with pytest.raises(StageNotAllowed):
        state.apply_gate(gate(gate_name, True))
    assert state.status == wrong_status and state.gates == {}


def test_an_unknown_gate_is_refused():
    with pytest.raises(StageNotAllowed):
        make().apply_gate(gate("gate9", True))


def test_stage_guards_follow_the_happy_path():
    state = make()
    order = [
        ("ingestion", S.INGESTED),
        ("crew1", S.ANALYST_DONE),
        ("gate1", S.CONTRACT_OK),
        ("crew2", S.SCIENTIST_DONE),
        ("gate2", S.FORECAST_OK),
        ("finish", S.COMPLETED),
    ]
    for stage, after in order:
        assert state.can_start(stage)
        assert [s for s in st.STAGE_STARTS_FROM if state.can_start(s)] == [stage]
        state.advance(after, stage)
    with pytest.raises(StageNotAllowed):
        state.ensure_can_start("nonsense")


def test_finish_without_warnings_completes():
    state = make(S.FORECAST_OK)
    state.finish()
    assert state.status == S.COMPLETED
    with pytest.raises(StageNotAllowed):
        state.finish()  # only once


# ---------------------------------------------------------------- run isolation


@pytest.mark.parametrize("run_id", ["", "../other", "a/b", "x" * 80, ".hidden", "a b", "run\n"])
def test_run_ids_that_could_leave_the_runs_folder_are_refused(run_id):
    with pytest.raises(ValueError):
        FlowState(run_id=run_id)


def test_two_states_do_not_share_anything():
    one, two = make(), FlowState(run_id="other-run")
    one.fail("gate1", "boom")
    one.budget["x"] = 1
    assert two.status == S.PENDING and two.errors == [] and two.budget == {} and two.gates == {}
    assert two.transitions == [] and two.warnings == []


def test_the_state_serializes_for_the_flow_report():
    state = make(S.ANALYST_DONE)
    state.apply_gate(gate("gate1", False, "boom"))
    data = json.loads(state.model_dump_json())
    assert data["status"] == "FAILED" and data["failed_stage"] == "gate1"
    assert data["gates"]["gate1"]["reason"] == "a_rule: boom"
    assert data["recommendation_status"] == "not_run"
