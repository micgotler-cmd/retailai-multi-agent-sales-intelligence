"""One LLM budget for the whole Flow run (P-10, decision 2026-12-01).

The Flow has one pair of caps (calls and tokens). Each crew gets what is left when it starts,
as the caps of its own `LLMBudget`. If too little is left to run a crew at all, the run does not
start that crew: `caps_for` raises `InsufficientBudget` with the reason, and `record_refusal`
puts it in the budget record for the Flow report. Numbers come from each crew's own usage
(provider-reported tokens); the token cap is checked before each call, so a stage can end a
little over its share (see src/utils/llm_budget.py), and `remaining` never goes below zero.

The minimums are starting values from the real runs (Crew 1: 8 calls and about 44,000 tokens;
Crew 2: 7 calls and 17,262 tokens, rounded up), to be tuned. Pure Python, no LLM.
"""

from __future__ import annotations

from dataclasses import dataclass, field

MINIMUMS: dict[str, tuple[int, int]] = {"crew1": (8, 50_000), "crew2": (7, 20_000)}


class InsufficientBudget(Exception):
    """Not enough of the Flow's LLM budget is left to run a stage."""


@dataclass(frozen=True)
class StageCaps:
    """The caps a stage's own LLM budget gets."""

    max_calls: int
    max_tokens: int


@dataclass
class FlowBudget:
    """The Flow-level caps, what each stage used, and why a stage was refused."""

    max_calls: int
    max_tokens: int
    used: dict[str, dict] = field(default_factory=dict)  # stage -> {"calls": n, "tokens": n}
    refusals: list[dict] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.max_calls < 1 or self.max_tokens < 1:
            raise ValueError("Flow budget caps must be positive")

    @property
    def calls_used(self) -> int:
        return sum(u["calls"] for u in self.used.values())

    @property
    def tokens_used(self) -> int:
        return sum(u["tokens"] for u in self.used.values())

    def remaining(self) -> StageCaps:
        """What is left (never below zero)."""
        return StageCaps(
            max(0, self.max_calls - self.calls_used), max(0, self.max_tokens - self.tokens_used)
        )

    def caps_for(self, stage: str) -> StageCaps:
        """The caps for `stage`: everything that is left. Raises InsufficientBudget if too little.

        The refusal is recorded in `refusals` (and so in the Flow report) before it is raised.
        """
        if stage not in MINIMUMS:
            raise ValueError(f"Unknown stage {stage!r}")
        left = self.remaining()
        need_calls, need_tokens = MINIMUMS[stage]
        if left.max_calls < need_calls or left.max_tokens < need_tokens:
            reason = (
                f"Not enough LLM budget left for {stage}: {left.max_calls} call(s) and "
                f"{left.max_tokens} token(s) remain of {self.max_calls} and {self.max_tokens}; "
                f"at least {need_calls} call(s) and {need_tokens} token(s) are needed"
            )
            self.refusals.append({"stage": stage, "reason": reason})
            raise InsufficientBudget(reason)
        return left

    def record(self, stage: str, usage: dict) -> None:
        """Add a stage's usage (an `LLMBudget.usage()` dict). A stage is recorded once."""
        if stage in self.used:
            raise ValueError(f"Usage of {stage} was already recorded")
        self.used[stage] = {"calls": int(usage["calls"]), "tokens": int(usage["tokens"])}

    def to_dict(self) -> dict:
        """The record for the Flow report."""
        left = self.remaining()
        return {
            "max_calls": self.max_calls,
            "max_tokens": self.max_tokens,
            "calls_used": self.calls_used,
            "tokens_used": self.tokens_used,
            "calls_remaining": left.max_calls,
            "tokens_remaining": left.max_tokens,
            "used_by_stage": self.used,
            "refusals": self.refusals,
        }
