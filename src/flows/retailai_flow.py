"""The RetailAI Flow: ingestion gate, Crew 1, Gate 1, Crew 2, Gate 2, finish (P-10, M-07 to M-10).

    uv run python -m src.flows.retailai_flow     (calls the OpenAI API; needs approval)

One run is one `run_id` and one folder `artifacts/runs/<run_id>/`. The Flow is a CrewAI Flow
whose steps only sequence work that is already tested elsewhere: the gates (`gates.py`), the
two crew runners (unchanged) and the shared LLM budget (`budget.py`). The run's status lives in
the strict `FlowState` (`state.py`): a step starts only from its own status, so after a failed
gate or a failed crew every later stage is skipped through the `stop` route and the run ends
FAILED with the reasons. A problem after Gate 2 can only become a warning.

CrewAI copies the Flow's initial state, so the state is read back from `flow.state`, and the
parts that must not be copied (the LLM, the budget, the runners) are kept on the Flow itself.

Written to the run folder: `run_manifest.json` (once, before the first LLM call),
`flow_report.json` (a `running` report at the start, the final one at the end, also after an
error or an interrupt) and `flow.log`. Crew outputs are written by the crews, never by the Flow.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from crewai.flow.flow import Flow, listen, router, start
from pydantic import BaseModel, PrivateAttr

from src.crews import data_analyst_crew as crew1_mod
from src.crews import data_scientist_crew as crew2_mod
from src.data.scope import DEFAULT_SCOPE_PATH, DataScope, ScopeError, load_scope
from src.flows import gates, manifest
from src.flows.budget import FlowBudget, InsufficientBudget
from src.flows.run_log import flow_log
from src.flows.state import (
    FlowState,
    FlowStateError,
    FlowStatus,
    IllegalTransition,
    StageNotAllowed,
)
from src.utils.llm import disable_crewai_telemetry
from src.utils.logging_setup import redact

logger = logging.getLogger(__name__)

REPORT_FILE = "flow_report.json"
REPORT_SCHEMA_VERSION = "1.0.0"
CREW1_REPORT = crew1_mod.REPORT_FILE
CREW2_REPORT = crew2_mod.REPORT_FILE
STOP = "stop"
NEXT = {
    "crew1": "run_crew1",
    "gate1": "run_gate1",
    "crew2": "run_crew2",
    "gate2": "run_gate2",
    "finish": "run_finish",
}
FALLBACK_SOURCE = "template"


class FlowHolder(BaseModel):
    """The Flow's state object: it holds the strict FlowState (None only before it is set)."""

    model_config = {"arbitrary_types_allowed": True}
    fs: FlowState | None = None


@dataclass
class FlowResult:
    """What `run_flow` returns; the full record is `flow_report.json`."""

    run_id: str
    run_dir: str
    status: str
    failed_stage: str | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class _Context:
    """Everything a step needs that must not be copied with the state."""

    llm: Any = field(repr=False)  # a CrewAI LLM's repr contains the API key: never print it
    raw_dir: Path
    scope_path: Path
    run_dir: Path
    scope: DataScope | None
    budget: FlowBudget
    secrets: tuple[str, ...] = field(repr=False)  # the values to redact: never print them
    crew1_runner: Callable
    crew2_runner: Callable
    log: Any = None  # the flow.log handler, to stamp each line with its stage
    started_at: str = ""
    crew1_digests: dict[str, str] = field(default_factory=dict)
    crews: dict[str, dict] = field(default_factory=dict)


def _require_scope(ctx: _Context) -> DataScope:
    """The approved scope; ingestion fails the run without one, so a later stage never lacks it."""
    if ctx.scope is None:
        raise FlowStateError("The approved scope is missing")
    return ctx.scope


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class RetailAIFlow(Flow[FlowHolder]):
    """The sequence of stages. Each stage guards itself, records its outcome and never raises."""

    _ctx: _Context | None = PrivateAttr(default=None)

    # ------------------------------------------------------------------- plumbing

    def _guard(self) -> tuple[FlowState, _Context]:
        """The state and context, or an error: nothing runs without a valid FlowState."""
        fs, ctx = self.state.fs, self._ctx
        if fs is None or ctx is None:
            raise FlowStateError("The Flow has no initialized FlowState and context")
        return fs, ctx

    def _stage(self, name: str, work: Callable[[FlowState, _Context], None]) -> None:
        """Run one stage: enter it only from its own status; any error fails the run."""
        fs, ctx = self._guard()
        if ctx.log is not None:
            ctx.log.stage = name
        try:
            fs.ensure_can_start(name)
            work(fs, ctx)
        except InsufficientBudget as exc:
            self._fail(fs, name, str(exc))
        except StageNotAllowed:
            raise
        except Exception as exc:  # a stage must fail the run cleanly, never crash the Flow
            logger.exception("Stage %s raised an error", name)
            self._fail(fs, name, f"{type(exc).__name__}: {exc}")
        write_report(self.state.fs, ctx)

    @staticmethod
    def _fail(fs: FlowState, stage: str, reason: str) -> None:
        logger.error("Run %s failed at %s: %s", fs.run_id, stage, reason)
        try:
            fs.fail(stage, reason)
        except IllegalTransition:
            fs.errors.append(f"{stage}: {reason}")  # cannot move (a validated forecast stays)

    def _route(self, next_stage: str) -> str:
        """The label of the next stage, or STOP once the run has failed or ended."""
        fs, _ = self._guard()
        return STOP if fs.is_terminal else NEXT[next_stage]

    # ----------------------------------------------------------------------- steps

    @start()
    def ingestion(self) -> None:
        def work(fs: FlowState, ctx: _Context) -> None:
            if ctx.scope is None:
                self._fail(fs, "ingestion", "The approved scope could not be read")
                return
            fs.apply_gate(gates.ingestion_gate(ctx.raw_dir, ctx.scope))

        self._stage("ingestion", work)

    @router(ingestion)
    def after_ingestion(self) -> str:
        return self._route("crew1")

    @listen(NEXT["crew1"])
    def crew1(self) -> None:
        def work(fs: FlowState, ctx: _Context) -> None:
            caps = ctx.budget.caps_for("crew1")
            result = ctx.crew1_runner(
                ctx.llm,
                ctx.raw_dir,
                ctx.scope_path,
                ctx.run_dir.parent,
                fs.run_id,
                max_calls=caps.max_calls,
                max_tokens=caps.max_tokens,
                secrets=ctx.secrets,
            )
            ctx.budget.record("crew1", result.llm_budget)
            ctx.crews["crew1"] = {
                "status": result.status,
                "insights_source": result.insights_source,
                "report": CREW1_REPORT,
            }
            if result.status != "completed":
                self._fail(fs, "crew1", f"Crew 1 failed: {'; '.join(result.problems[:5])}")
                return
            fs.advance(FlowStatus.ANALYST_DONE, "Crew 1 completed")
            if result.insights_source != "agent":
                fs.warnings.append(
                    f"crew1: the {result.insights_source} insights replaced the agent's "
                    f"({result.fallback_reason})"
                )

        self._stage("crew1", work)

    @router(crew1)
    def after_crew1(self) -> str:
        return self._route("gate1")

    @listen(NEXT["gate1"])
    def gate1(self) -> None:
        def work(fs: FlowState, ctx: _Context) -> None:
            scope = _require_scope(ctx)
            result = gates.gate1(ctx.run_dir, scope)
            ctx.crew1_digests = result.details.get("crew1_digests", {})
            fs.apply_gate(result)

        self._stage("gate1", work)

    @router(gate1)
    def after_gate1(self) -> str:
        return self._route("crew2")

    @listen(NEXT["crew2"])
    def crew2(self) -> None:
        def work(fs: FlowState, ctx: _Context) -> None:
            caps = ctx.budget.caps_for("crew2")  # InsufficientBudget fails the run, no LLM call
            result = ctx.crew2_runner(
                ctx.llm,
                ctx.raw_dir,
                ctx.scope_path,
                ctx.run_dir.parent,
                fs.run_id,
                max_calls=caps.max_calls,
                max_tokens=caps.max_tokens,
                secrets=ctx.secrets,
            )
            ctx.budget.record("crew2", result.llm_budget)
            ctx.crews["crew2"] = {
                "status": result.status,
                "narrative_source": result.narrative_source,
                "selected_model": result.selected_model,
                "model_version": result.model_version,
                "report": CREW2_REPORT,
            }
            if result.status != "completed":
                self._fail(fs, "crew2", f"Crew 2 failed: {'; '.join(result.problems[:5])}")
                return
            fs.advance(FlowStatus.SCIENTIST_DONE, "Crew 2 completed")
            if result.narrative_source == FALLBACK_SOURCE:
                fs.warnings.append(
                    "crew2: the template evaluation report and model card replaced the "
                    f"agent's ({result.fallback_reason})"
                )

        self._stage("crew2", work)

    @router(crew2)
    def after_crew2(self) -> str:
        return self._route("gate2")

    @listen(NEXT["gate2"])
    def gate2(self) -> None:
        def work(fs: FlowState, ctx: _Context) -> None:
            scope = _require_scope(ctx)
            fs.apply_gate(gates.gate2(ctx.run_dir, scope, ctx.crew1_digests))

        self._stage("gate2", work)

    @router(gate2)
    def after_gate2(self) -> str:
        return self._route("finish")

    @listen(NEXT["finish"])
    def finish(self) -> None:
        def work(fs: FlowState, ctx: _Context) -> None:
            fs.finish()
            logger.info("Run %s finished: %s", fs.run_id, fs.status)

        self._stage("finish", work)

    @listen(STOP)
    def stopped(self) -> None:
        fs, ctx = self._guard()
        if ctx.log is not None:
            ctx.log.stage = "stop"
        logger.warning("Run %s stopped: %s", fs.run_id, "; ".join(fs.errors) or fs.status)
        write_report(self.state.fs, ctx)


# ----------------------------------------------------------------------- report


def build_report(fs: FlowState, ctx: _Context, final: bool, interrupted: str | None = None) -> dict:
    """The content of flow_report.json."""
    run_dir = ctx.run_dir
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "run_id": fs.run_id,
        "run_dir": str(run_dir),
        "report_state": "final" if final else "running",
        "status": fs.status.value,
        "failed_stage": fs.failed_stage,
        "errors": fs.errors,
        "warnings": fs.warnings,
        "interrupted": interrupted,
        "started_at": ctx.started_at,
        "updated_at": _now(),
        "transitions": [t.model_dump(mode="json") for t in fs.transitions],
        "gates": fs.gates,
        "budget": ctx.budget.to_dict(),
        "crews": ctx.crews,
        "recommendation_status": fs.recommendation_status,
        "files": {
            "run_manifest": (run_dir / manifest.MANIFEST_FILE).is_file(),
            "crew1_report": (run_dir / CREW1_REPORT).is_file(),
            "crew2_report": (run_dir / CREW2_REPORT).is_file(),
            "flow_log": (run_dir / "flow.log").is_file(),
        },
    }


def write_report(
    fs: FlowState | None, ctx: _Context, final: bool = False, interrupted: str | None = None
) -> None:
    """Write flow_report.json atomically and redacted. `final` marks the closing report."""
    if fs is None:
        return
    final = final or fs.is_terminal
    text = redact(json.dumps(build_report(fs, ctx, final, interrupted), indent=2), ctx.secrets)
    path = ctx.run_dir / REPORT_FILE
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


# ----------------------------------------------------------------------- runner


def _prepare_run_dir(runs_dir: Path, run_id: str) -> Path:
    """A new, empty run folder. Refuses an existing run with files in it (run isolation)."""
    run_dir = Path(runs_dir) / run_id
    if run_dir.exists() and any(run_dir.iterdir()):
        raise FileExistsError(f"Run folder {run_dir} is not empty; every run has its own folder")
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


def run_flow(
    llm: Any,
    raw_dir: Path = Path("data/raw"),
    scope_path: Path = DEFAULT_SCOPE_PATH,
    runs_dir: Path = Path("artifacts/runs"),
    run_id: str | None = None,
    *,
    max_calls: int,
    max_tokens: int,
    secrets: Iterable[str] = (),
    log_level: str = "INFO",
    llm_model: str | None = None,
    crew1_runner: Callable = crew1_mod.run_data_analyst_crew,
    crew2_runner: Callable = crew2_mod.run_data_scientist_crew,
) -> FlowResult:
    """Run the whole Flow into its own run folder and return the outcome.

    `max_calls` and `max_tokens` are the caps of the whole Flow (required, so no run is ever
    uncapped); Crew 2 gets what Crew 1 left. The result is never an exception for a failed run:
    read `status`. An interrupt (Ctrl+C) writes the final report and then re-raises.
    Raises ValueError for an invalid run id and FileExistsError if its folder already has files.
    """
    disable_crewai_telemetry()
    secrets = tuple(secrets)
    run_id = run_id or crew1_mod.new_run_id()
    fs = FlowState(run_id=run_id)  # validates the run id (it becomes a folder name)
    run_dir = _prepare_run_dir(Path(runs_dir), run_id)
    try:
        scope = load_scope(Path(scope_path))
    except ScopeError:
        scope = None  # the ingestion step fails the run with this reason, after the manifest
    ctx = _Context(
        llm=llm,
        raw_dir=Path(raw_dir),
        scope_path=Path(scope_path),
        run_dir=run_dir,
        scope=scope,
        budget=FlowBudget(max_calls, max_tokens),
        secrets=secrets,
        crew1_runner=crew1_runner,
        crew2_runner=crew2_runner,
        started_at=_now(),
    )
    flow = RetailAIFlow(initial_state=FlowHolder(fs=fs), suppress_flow_events=True, tracing=False)
    flow._ctx = ctx
    interrupted: str | None = None
    with flow_log(run_dir, log_level, secrets) as log:
        ctx.log = log
        logger.info(
            "Flow run %s started (caps: %d calls, %d tokens)", run_id, max_calls, max_tokens
        )
        try:
            manifest.write_manifest(
                run_dir,
                manifest.build_manifest(
                    run_id, raw_dir, scope_path, max_calls, max_tokens, llm_model
                ),
            )
            write_report(flow.state.fs, ctx)  # a "running" report before any LLM call
            flow.kickoff()
        except BaseException as exc:
            interrupted = type(exc).__name__
            logger.exception("Flow run %s was interrupted by %s", run_id, interrupted)
            _close_after_error(flow.state.fs, ctx, interrupted)
            write_report(flow.state.fs, ctx, final=True, interrupted=interrupted)
            raise
        write_report(flow.state.fs, ctx, final=True)
        final_state = flow.state.fs
        logger.info("Flow run %s: %s", run_id, final_state.status)
    return FlowResult(
        run_id,
        str(run_dir),
        final_state.status.value,
        final_state.failed_stage,
        list(final_state.errors),
        list(final_state.warnings),
    )


def _close_after_error(fs: FlowState | None, ctx: _Context, reason: str) -> None:
    """Bring the state to a final status after an error or interrupt, if it can move."""
    if fs is None or fs.is_terminal:
        return
    if fs.status == FlowStatus.FORECAST_OK:  # the validated forecast stays valid
        fs.finish([f"flow: {reason} before the Flow finished"])
        return
    RetailAIFlow._fail(fs, "flow", f"interrupted by {reason}")


# --------------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    """Run the whole Flow with the configured OpenAI model. Calls the OpenAI API (costs money)."""
    import argparse

    from src.utils.config import (
        ConfigError,
        load_llm_settings,
        load_settings,
        read_env,
        secret_values,
    )
    from src.utils.llm import build_llm
    from src.utils.logging_setup import setup_from_env

    parser = argparse.ArgumentParser(description="Run the RetailAI Flow (both crews and gates).")
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--scope", type=Path, default=DEFAULT_SCOPE_PATH)
    parser.add_argument("--runs-dir", type=Path, default=Path("artifacts/runs"))
    args = parser.parse_args(argv)
    setup_from_env()
    try:
        env = read_env()
        llm_settings = load_llm_settings(env)
        llm = build_llm(llm_settings)
        level = load_settings(env).log_level
    except ConfigError as exc:
        logger.error("%s", exc)
        return 1
    result = run_flow(
        llm,
        args.raw_dir,
        args.scope,
        args.runs_dir,
        max_calls=llm_settings.max_calls_per_run,
        max_tokens=llm_settings.max_tokens_per_run,
        secrets=secret_values(env),
        log_level=level,
        llm_model=llm_settings.model,
    )
    logger.info("Run %s: %s", result.run_id, result.status)
    return 0 if result.status in (FlowStatus.COMPLETED, FlowStatus.COMPLETED_WITH_WARNINGS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
