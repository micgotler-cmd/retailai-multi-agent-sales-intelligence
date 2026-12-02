"""Tests for the Flow-level LLM budget: remaining caps, explicit refusal, one record per stage."""

from __future__ import annotations

import pytest

from src.flows.budget import MINIMUMS, FlowBudget, InsufficientBudget, StageCaps


def test_the_first_stage_gets_the_whole_budget():
    budget = FlowBudget(max_calls=25, max_tokens=120_000)
    assert budget.caps_for("crew1") == StageCaps(25, 120_000)


def test_the_next_stage_gets_what_is_left():
    budget = FlowBudget(25, 120_000)
    budget.record("crew1", {"calls": 10, "tokens": 44_000, "max_calls": 25})
    assert budget.caps_for("crew2") == StageCaps(15, 76_000)
    record = budget.to_dict()
    assert record["calls_used"] == 10 and record["tokens_remaining"] == 76_000
    assert record["used_by_stage"] == {"crew1": {"calls": 10, "tokens": 44_000}}
    assert record["refusals"] == []


def test_too_little_budget_is_refused_explicitly_and_recorded():
    budget = FlowBudget(25, 120_000)
    budget.record("crew1", {"calls": 20, "tokens": 110_000})
    with pytest.raises(InsufficientBudget) as info:
        budget.caps_for("crew2")
    need_calls, need_tokens = MINIMUMS["crew2"]
    message = str(info.value)
    assert "Not enough LLM budget left for crew2" in message
    assert "5 call(s) and 10000 token(s) remain" in message
    assert f"at least {need_calls} call(s) and {need_tokens} token(s) are needed" in message
    assert budget.to_dict()["refusals"] == [{"stage": "crew2", "reason": message}]


@pytest.mark.parametrize(("calls", "tokens"), [(19, 0), (0, 99_000), (25, 120_000)])
def test_either_cap_running_out_refuses_the_stage(calls, tokens):
    budget = FlowBudget(25, 120_000)
    budget.record("crew1", {"calls": calls, "tokens": tokens})
    if budget.remaining().max_calls < 7 or budget.remaining().max_tokens < 20_000:
        with pytest.raises(InsufficientBudget):
            budget.caps_for("crew2")
    else:
        assert budget.caps_for("crew2").max_calls >= 7


def test_remaining_never_goes_below_zero_when_a_stage_overshoots():
    budget = FlowBudget(10, 1_000)
    budget.record("crew1", {"calls": 10, "tokens": 1_150})  # one call can pass the token cap
    assert budget.remaining() == StageCaps(0, 0)
    with pytest.raises(InsufficientBudget):
        budget.caps_for("crew2")
    assert budget.to_dict()["tokens_used"] == 1_150


def test_a_stage_is_recorded_once_and_unknown_stages_are_refused():
    budget = FlowBudget(25, 120_000)
    budget.record("crew1", {"calls": 1, "tokens": 1})
    with pytest.raises(ValueError):
        budget.record("crew1", {"calls": 1, "tokens": 1})
    with pytest.raises(ValueError):
        budget.caps_for("agent7")


@pytest.mark.parametrize(("calls", "tokens"), [(0, 100), (10, 0), (-1, 5)])
def test_caps_must_be_positive(calls, tokens):
    with pytest.raises(ValueError):
        FlowBudget(calls, tokens)
