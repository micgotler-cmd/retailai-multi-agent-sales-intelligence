"""The Flow state: legal status transitions, failure handling and the gate record (P-10).

One `FlowState` describes one run (one `run_id`, one run folder). Its status changes only
through `advance`, `fail`, `apply_gate` and `finish`, which accept the transitions below and
nothing else (a direct assignment raises). A stage may start only from its own status, so a
failed gate, which moves the state to FAILED, stops every later stage. After Gate 2 the
forecast is valid and stays valid: FORECAST_OK can only go to a COMPLETED status, so a later
problem (Agent 7, RAG or a database) becomes a warning, never a failure (CLAUDE.md).

Pure Python: nothing here calls a model, reads data or imports CrewAI.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator

from src.flows.gates import GateResult
from src.repositories.run_artifacts import RUN_ID

logger = logging.getLogger(__name__)


class FlowStatus(StrEnum):
    """The states of a run (docs/architecture.md, Flow states)."""

    PENDING = "PENDING"
    INGESTED = "INGESTED"
    ANALYST_DONE = "ANALYST_DONE"
    CONTRACT_OK = "CONTRACT_OK"
    SCIENTIST_DONE = "SCIENTIST_DONE"
    FORECAST_OK = "FORECAST_OK"
    COMPLETED = "COMPLETED"
    COMPLETED_WITH_WARNINGS = "COMPLETED_WITH_WARNINGS"
    FAILED = "FAILED"


S = FlowStatus
TRANSITIONS: dict[FlowStatus, frozenset[FlowStatus]] = {
    S.PENDING: frozenset({S.INGESTED, S.FAILED}),
    S.INGESTED: frozenset({S.ANALYST_DONE, S.FAILED}),
    S.ANALYST_DONE: frozenset({S.CONTRACT_OK, S.FAILED}),
    S.CONTRACT_OK: frozenset({S.SCIENTIST_DONE, S.FAILED}),
    S.SCIENTIST_DONE: frozenset({S.FORECAST_OK, S.FAILED}),
    S.FORECAST_OK: frozenset({S.COMPLETED, S.COMPLETED_WITH_WARNINGS}),
    S.COMPLETED: frozenset(),
    S.COMPLETED_WITH_WARNINGS: frozenset(),
    S.FAILED: frozenset(),
}
TERMINAL = frozenset(status for status, targets in TRANSITIONS.items() if not targets)

# The status a stage needs before it may start (crew stages) or be judged (gates), and the
# status a passing gate moves to.
STAGE_STARTS_FROM: dict[str, FlowStatus] = {
    "ingestion": S.PENDING,
    "crew1": S.INGESTED,
    "gate1": S.ANALYST_DONE,
    "crew2": S.CONTRACT_OK,
    "gate2": S.SCIENTIST_DONE,
    "finish": S.FORECAST_OK,
}
GATE_PASSES_TO: dict[str, FlowStatus] = {
    "ingestion": S.INGESTED,
    "gate1": S.CONTRACT_OK,
    "gate2": S.FORECAST_OK,
}
_PROTECTED = frozenset({"status", "failed_stage", "transitions"})


class FlowStateError(Exception):
    """Base class of the state errors."""


class IllegalTransition(FlowStateError):
    """The requested status change is not in the transition table."""


class StageNotAllowed(FlowStateError):
    """A stage was started or judged from a status it does not run in."""


class Transition(BaseModel):
    """One logged status change."""

    time: str
    from_status: FlowStatus
    to_status: FlowStatus
    reason: str


class FlowState(BaseModel):
    """The typed state of one run. Change the status only through the methods."""

    run_id: str
    status: FlowStatus = S.PENDING
    failed_stage: str | None = None
    errors: list[str] = Field(default_factory=list)
    transitions: list[Transition] = Field(default_factory=list)
    gates: dict[str, dict] = Field(default_factory=dict)  # gate name -> named checks and reasons
    budget: dict = Field(default_factory=dict)  # the Flow-level LLM budget record
    warnings: list[str] = Field(default_factory=list)
    recommendation_status: str = "not_run"  # Agent 7 is outside P-10

    @field_validator("run_id")
    @classmethod
    def _run_id_is_a_folder_name(cls, value: str) -> str:
        if not RUN_ID.match(value):
            raise ValueError(f"Invalid run id: {value!r}")
        return value

    def __setattr__(self, name: str, value) -> None:
        if name in _PROTECTED:
            raise AttributeError(f"{name} changes only through advance(), fail() or apply_gate()")
        super().__setattr__(name, value)

    # ------------------------------------------------------------------ transitions

    def advance(self, to: FlowStatus, reason: str) -> None:
        """Move to `to` if the transition table allows it; otherwise raise IllegalTransition."""
        to = FlowStatus(to)
        if to not in TRANSITIONS[self.status]:
            raise IllegalTransition(f"{self.status} -> {to} is not allowed (run {self.run_id})")
        self._set_status(to, reason)

    def fail(self, stage: str, reason: str) -> None:
        """Record why the run failed and move to FAILED (only from a status that may fail)."""
        if FlowStatus.FAILED not in TRANSITIONS[self.status]:
            raise IllegalTransition(f"{self.status} cannot fail (run {self.run_id}): {reason}")
        self.errors.append(f"{stage}: {reason}")
        self.__dict__["failed_stage"] = stage
        self._set_status(S.FAILED, f"{stage}: {reason}")

    def apply_gate(self, result: GateResult) -> bool:
        """Record a gate result and move on: pass to the next status, fail to FAILED.

        Returns True if the gate passed. The gate must be judged from its own status, so a
        gate cannot be applied twice or out of order.
        """
        if result.gate not in GATE_PASSES_TO:
            raise StageNotAllowed(f"Unknown gate {result.gate!r}")
        self.ensure_can_start(result.gate)
        self.gates[result.gate] = result.to_dict()
        if result.passed:
            self.advance(GATE_PASSES_TO[result.gate], f"{result.gate} passed")
            return True
        self.fail(result.gate, result.reason)
        return False

    def finish(self, warnings: list[str] | None = None) -> None:
        """After Gate 2: COMPLETED, or COMPLETED_WITH_WARNINGS if there are warnings."""
        self.ensure_can_start("finish")
        self.warnings.extend(warnings or [])
        if self.warnings:
            self.advance(S.COMPLETED_WITH_WARNINGS, f"{len(self.warnings)} warning(s)")
        else:
            self.advance(S.COMPLETED, "no warnings")

    # ----------------------------------------------------------------------- guards

    def ensure_can_start(self, stage: str) -> None:
        """Raise StageNotAllowed unless the state is exactly where `stage` may run.

        After a failure (or any other status) no later stage can start.
        """
        if stage not in STAGE_STARTS_FROM:
            raise StageNotAllowed(f"Unknown stage {stage!r}")
        needed = STAGE_STARTS_FROM[stage]
        if self.status != needed:
            raise StageNotAllowed(
                f"Stage {stage} needs status {needed}, the run is {self.status} (run {self.run_id})"
            )

    def can_start(self, stage: str) -> bool:
        """True if `stage` may start now."""
        return stage in STAGE_STARTS_FROM and self.status == STAGE_STARTS_FROM[stage]

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL

    # ---------------------------------------------------------------------- helpers

    def _set_status(self, to: FlowStatus, reason: str) -> None:
        self.transitions.append(
            Transition(
                time=datetime.now(UTC).isoformat(timespec="seconds"),
                from_status=self.status,
                to_status=to,
                reason=reason,
            )
        )
        logger.info("Run %s: %s -> %s (%s)", self.run_id, self.status, to, reason)
        self.__dict__["status"] = to
