"""Crew 2, the Data Scientist Crew: tasks, crew and a thin runner (M-04 to M-06).

Three agents, three sequential tasks: features (Agent 4) -> training (Agent 5) -> evaluation
narrative (Agent 6). The runner extends the run folder of a finished Crew 1 run
(`artifacts/runs/<run_id>/`), runs the crew, then checks the outputs itself, with the same
forecast check that Gate 2 will use. If Agent 6's narrative fails the citation check, the
template narrative (computed by Python) is used and labeled. The model is selected by Python,
never by an agent. Gate 2 itself belongs to the Flow (P-10).

The runner only ever writes Crew 2's own files; a rerun clears those and nothing else, and
it records a digest of every Crew 1 file before and after the crew to prove they are unchanged.
Tool failure reasons are collected as they happen (src/utils/run_failures.py) into
`crew2_failures.jsonl`, and copied into `crew2_report.json`.

Usage (needs a local .env with the OpenAI settings; this calls the OpenAI API):
    uv run python -m src.crews.data_scientist_crew --run-id <a finished Crew 1 run id>
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pandas as pd
from crewai import Crew, Process, Task
from crewai.llms.base_llm import BaseLLM

from src.agents.data_scientist_agents import (
    create_feature_engineer,
    create_model_evaluator,
    create_model_trainer,
)
from src.data import contract
from src.data.scope import DEFAULT_SCOPE_PATH, ScopeError, load_scope
from src.ml import feature_spec as spec
from src.ml import features as ft
from src.ml import outputs_check, reports
from src.ml.feature_spec import FeatureError
from src.repositories import run_artifacts
from src.tools import data_tools as dt
from src.tools import ml_tools as mt
from src.utils.llm import disable_crewai_telemetry
from src.utils.llm_budget import LLMBudget, enforce_budget
from src.utils.logging_setup import redact
from src.utils.run_failures import collect_failures, read_failures, record_failure

logger = logging.getLogger(__name__)

REPORT_FILE = run_artifacts.CREW2_REPORT_FILE
FAILURES_FILE = "crew2_failures.jsonl"
REQUIRED_OUTPUTS = [
    mt.FEATURES,
    mt.CONTRACT_RECHECK,
    mt.MODEL,
    mt.METRICS,
    mt.TEST_FORECAST,
    mt.FORECAST,
    mt.EVALUATION_REPORT,
    mt.MODEL_CARD,
]
OWN_FILES = [*mt.CREW2_OUTPUTS, REPORT_FILE, FAILURES_FILE]  # all that Crew 2 may write or delete
CREW1_PROTECTED = [*run_artifacts.CREW1_FILES, run_artifacts.REPORT_FILE, dt.INSIGHTS_ATTEMPTS]
NARRATIVE_PREFIX = "Narrative: "  # a non-blocking problem (the template narrative was used)


# --------------------------------------------------------------- definitions


def build_tasks(engineer, trainer, evaluator) -> list[Task]:
    """The three tasks, in order; each later task sees the earlier results."""
    features = Task(
        description=(
            "Call the build_features tool exactly once. Then report, using only the tool "
            "result: the contract re-check status, the number of rows (observed and future), "
            "the items, the feature list, the minimum and longest look-back, and that no price "
            "feature is used. If the tool refuses, report the reason and do not retry."
        ),
        expected_output="A short feature summary with the counts from the tool, or the refusal.",
        agent=engineer,
    )
    training = Task(
        description=(
            "If the features were built, call the train_models tool exactly once. Then report, "
            "using only the tool result: the selected model and its hyperparameters, the "
            "selection metric and data, the mean backtest MAE of each model, and the model "
            "version. State that the selection is fixed by code. If the features were not "
            "built or the tool refuses, do not retry; say that training was skipped and why."
        ),
        expected_output="A short training summary with the tool's numbers, or why it was skipped.",
        agent=trainer,
        context=[features],
    )
    evaluate = Task(
        description=(
            "If the models were trained: "
            "1. Call get_evaluation_facts once. "
            "2. Write a 'summary' (two to four sentences) and an 'interpretation' (a few bullet "
            "points) in Markdown for store managers. Every number must be a fact's 'display' "
            "text copied exactly (keep any minus sign or %) followed by its id, and the same "
            "sentence must name that fact's model, metric and period before the number, for "
            "example 'Ridge has a test MAE of 1.35 [F10] units per item-day'. Keep backtest "
            "(model comparison and tuning only), final test (scored once) and the refitted "
            "future forecast (not scored) apart. Compare models only with cited facts. Write "
            "numbers as digits, never as words. Do not explain results by causes, do not say "
            "any model other than the fixed selection was selected, and do not promise future "
            "accuracy. "
            "Wording rules: report what was measured, not what will happen. (a) Describe "
            "results as observed, for example 'On the test window, Ridge had a test MAE of "
            "1.35 [F10] units per item-day'; never state or imply guaranteed or expected future "
            "reliability. (b) Keep observed test performance apart from future performance: "
            "the next 28 days are forecast but not scored and have no accuracy figure, so do not "
            "say the results show how the model will perform. (c) Describe differences "
            "objectively with cited numbers (a lower or higher MAE); do not call a difference "
            "significant, meaningful, substantial, reliable or robust, because no significance "
            "test or business threshold was run. (d) Do not recommend using or relying on the "
            "model; that decision belongs to people. Acceptable: 'Ridge's test MAE of 1.35 [F10] "
            "units per item-day was lower than Seasonal Naive's test MAE of 1.65 [F12] units "
            "per item-day.' Unacceptable: 'These results provide a reliable basis for using "
            "Ridge for future forecasting.' Unacceptable: 'The improvement is meaningful.' "
            "Unacceptable: 'Ridge will keep outperforming the baseline.' "
            f"3. Call save_evaluation_narrative with both texts. If it returns problems, fix "
            f"those and similar ones in both texts and call it again (at most "
            f"{dt.MAX_SAVE_ATTEMPTS} attempts in total). Your final answer is the saved text or "
            "the remaining problems. If training was skipped, call no tool and say so."
        ),
        expected_output="The saved summary and interpretation, every number cited with its id.",
        agent=evaluator,
        context=[features, training],
    )
    return [features, training, evaluate]


def build_crew(llm: BaseLLM, paths: dt.RunPaths) -> Crew:
    """Crew 2 with its three agents, each limited to its own tools."""
    engineer = create_feature_engineer(llm, mt.feature_tools(paths))
    trainer = create_model_trainer(llm, mt.trainer_tools(paths))
    evaluator = create_model_evaluator(llm, mt.evaluator_tools(paths))
    return Crew(
        agents=[engineer, trainer, evaluator],
        tasks=build_tasks(engineer, trainer, evaluator),
        process=Process.sequential,
        memory=False,
        verbose=False,
    )


# --------------------------------------------------------------------- runner


@dataclass
class Crew2Result:
    """Outcome of one Crew 2 run, also saved as crew2_report.json in the run folder."""

    run_id: str
    run_dir: str
    status: str  # "running" (only in the file while the crew works), "completed" or "failed"
    narrative_source: str  # "agent", "template" or "none"
    problems: list[str] = field(default_factory=list)
    fallback_reason: str | None = None  # why the template narrative was used, if it was
    narrative_attempts: int = 0  # save_evaluation_narrative calls checked
    selected_model: str | None = None  # from metrics.json, chosen by Python
    model_version: str | None = None
    precondition: dict = field(default_factory=dict)  # Gate 1 evidence, checked before any LLM call
    artifacts: dict[str, bool] = field(default_factory=dict)
    crew1_artifacts_unchanged: bool | None = None
    llm_budget: dict = field(default_factory=dict)
    tool_failures: list[dict] = field(default_factory=list)  # reasons of refusals and failures
    agent_summaries: list[str] = field(default_factory=list)


def gate1_problems(paths: dt.RunPaths) -> list[str]:
    """Why Crew 2 may not start (empty when the Crew 1 outputs and Gate 1 evidence are there)."""
    problems = [
        f"Missing Crew 1 output: {n}"
        for n in (dt.CLEAN_DATA, dt.CONTRACT, dt.CONTRACT_CHECK)
        if not paths.out(n).is_file()
    ]
    if problems:
        return problems
    try:
        status = json.loads(paths.out(dt.CONTRACT_CHECK).read_text(encoding="utf-8"))["status"]
    except (OSError, ValueError, KeyError, TypeError):
        return [f"{dt.CONTRACT_CHECK} cannot be read"]
    if status != contract.PASS:
        return [f"Gate 1 did not pass (contract check status: {status})"]
    try:
        load_scope(paths.scope_path)
    except ScopeError as exc:
        return [f"The approved scope cannot be used: {exc}"]
    return []


def narrative_fallback_reason(
    attempts: list[dict], budget_stop: str | None, crew_error: bool, metrics_ok: bool
) -> str:
    """Plain-language reason why Agent 6's own narrative was not saved."""
    if not metrics_ok:
        return "metrics.json was not available, so there was nothing to evaluate"
    if budget_stop:
        return f"the run was stopped by the LLM budget ({budget_stop})"
    if crew_error:
        return "the crew raised an error before the narrative was saved"
    if not attempts:
        return "Agent 6 did not call save_evaluation_narrative"
    last = attempts[-1]["problems"]
    if len(attempts) >= dt.MAX_SAVE_ATTEMPTS:
        return (
            f"the citation check rejected all {len(attempts)} attempts "
            f"({len(last)} problems in the last one)"
        )
    return (
        f"Agent 6 stopped after {len(attempts)} rejected attempt(s) "
        f"({len(last)} problems in the last one)"
    )


def _digests(paths: dt.RunPaths) -> dict[str, str]:
    """SHA-256 of every Crew 1 file present in the run folder."""
    found = {}
    for name in CREW1_PROTECTED:
        path = paths.out(name)
        if path.is_file():
            found[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


def _read_attempts(paths: dt.RunPaths) -> list[dict]:
    try:
        attempts = mt.read_evaluation_attempts(paths)
    except (OSError, ValueError):
        return []
    return [a for a in attempts if isinstance(a, dict) and isinstance(a.get("problems"), list)]


def read_metrics_or_none(paths: dt.RunPaths) -> dict | None:
    """metrics.json of this run in the current schema, or None."""
    try:
        return mt.read_metrics(paths)
    except (dt.ToolRefused, OSError, ValueError):
        return None


def _check_forecasts(paths: dt.RunPaths, scope, metrics: dict, result: Crew2Result) -> None:
    """The shared forecast check on both forecast files; an invalid one is removed."""
    if not paths.out(mt.FEATURES).is_file():
        return
    try:
        features = ft.read_features(paths.out(mt.FEATURES))
        spec.validate_features(features, scope)
        day_1 = outputs_check.day_one(features)
    except (FeatureError, OSError, ValueError) as exc:
        result.problems.append(f"features.csv is not valid: {exc}")
        return
    for name, kind in ((mt.TEST_FORECAST, outputs_check.TEST), (mt.FORECAST, outputs_check.FUTURE)):
        if not paths.out(name).is_file():
            continue
        found = outputs_check.check_forecast_file(
            paths.out(name), scope, kind, day_1, run_id=result.run_id
        )
        if not found:
            found = _metrics_mismatch(paths.out(name), metrics, kind)
        if found:
            result.problems += [f"{name}: {p}" for p in found]
            mt.clear_outputs(paths, [name])
            logger.warning("Removed invalid %s from run %s", name, result.run_id)


def _metrics_mismatch(path: Path, metrics: dict, kind: str) -> list[str]:
    table = pd.read_csv(path, usecols=["model"] + (["model_version"] if kind == "future" else []))
    problems = []
    if str(table["model"].iloc[0]) != metrics["selected_model"]:
        problems.append("the model differs from the selected model in metrics.json")
    if (
        kind == "future"
        and str(table["model_version"].iloc[0]) != metrics["refit"]["model_version"]
    ):
        problems.append("model_version differs from metrics.json")
    return problems


def _ensure_narrative(
    paths: dt.RunPaths,
    result: Crew2Result,
    metrics: dict | None,
    budget_stop: str | None,
    crew_error: bool,
) -> None:
    """Record the narrative source; write the labeled template reports if the agent's are absent."""
    attempts = _read_attempts(paths)
    result.narrative_attempts = len(attempts)
    for a in attempts:
        if not a.get("saved"):
            logger.warning(
                "Narrative attempt %s rejected with %d problems: %s",
                a.get("attempt"),
                len(a["problems"]),
                "; ".join(map(str, a["problems"][: dt.MAX_PROBLEMS_SHOWN])),
            )
    report, card = paths.out(mt.EVALUATION_REPORT), paths.out(mt.MODEL_CARD)
    if report.is_file() and card.is_file():
        text = report.read_text(encoding="utf-8")
        result.narrative_source = "agent" if reports.AGENT_MARKER in text else "template"
        return
    mt.clear_outputs(paths, [mt.EVALUATION_REPORT, mt.MODEL_CARD])  # never one without the other
    reason = narrative_fallback_reason(attempts, budget_stop, crew_error, metrics is not None)
    if metrics is None:
        result.problems.append(f"No reports were written: {reason}")
        return
    try:
        mt.write_template_reports(paths, reason)
    except (dt.ToolRefused, OSError) as exc:
        result.problems.append(f"The template reports could not be written: {exc}")
        return
    result.narrative_source = "template"
    result.fallback_reason = reason
    result.problems.append(
        f"{NARRATIVE_PREFIX}the agent narrative was not saved ({reason}); the deterministic "
        "template narrative was used and labeled as fallback in the reports"
    )
    logger.warning("Using the template narrative for run %s: %s", result.run_id, reason)


def verify_outputs(
    paths: dt.RunPaths, result: Crew2Result, budget_stop: str | None, crew_error: bool
) -> None:
    """Deterministic check of the run folder after the crew (never trusts the agents' words)."""
    metrics = read_metrics_or_none(paths)
    if metrics is not None:
        result.selected_model = metrics["selected_model"]
        result.model_version = metrics["refit"]["model_version"]
    else:
        if paths.out(mt.METRICS).is_file():
            result.problems.append("metrics.json is not from this run or has an unsupported schema")
        mt.clear_outputs(paths, mt.TRAIN_OUTPUTS)  # nothing downstream may be used
    try:
        scope = load_scope(paths.scope_path)
    except ScopeError as exc:
        result.problems.append(f"The approved scope cannot be used: {exc}")
        scope = None
    if scope is not None and metrics is not None:
        _check_forecasts(paths, scope, metrics, result)
    _ensure_narrative(paths, result, metrics, budget_stop, crew_error)
    result.problems += [
        f"Missing output: {n}" for n in REQUIRED_OUTPUTS if not paths.out(n).is_file()
    ]


def _write_report(paths: dt.RunPaths, result: Crew2Result, secrets: Iterable[str]) -> None:
    """Write crew2_report.json (redacted) through a temp file, so it is never half-written."""
    text = redact(json.dumps(asdict(result), indent=2), secrets)
    tmp = paths.out(f"{REPORT_FILE}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, paths.out(REPORT_FILE))


def _run_crew(llm: BaseLLM, paths: dt.RunPaths, result: Crew2Result, budget: LLMBudget) -> bool:
    """Run the crew under the budget; True if it raised an error (recorded, not re-raised)."""
    try:
        with enforce_budget(budget):
            output = build_crew(llm, paths).kickoff()
        result.agent_summaries = [t.raw for t in output.tasks_output]
    except Exception as exc:  # the crew must fail cleanly, never crash the caller
        logger.exception("Crew 2 run %s raised an error", result.run_id)
        record_failure(result.run_id, "crew", "failed", f"{type(exc).__name__}: {exc}")
        result.problems.append(f"Crew error: {type(exc).__name__}: {exc}")
        return True
    return False


def run_data_scientist_crew(
    llm: BaseLLM,
    raw_dir: Path = Path("data/raw"),
    scope_path: Path = DEFAULT_SCOPE_PATH,
    runs_dir: Path = Path("artifacts/runs"),
    run_id: str = "",
    *,
    max_calls: int,
    max_tokens: int,
    secrets: Iterable[str] = (),
) -> Crew2Result:
    """Run Crew 2 inside the run folder of a Crew 1 run and verify its outputs.

    Raises FileNotFoundError if the run folder does not exist (nothing is created). When Gate 1
    evidence is missing the crew does not start (no LLM call) and the reason is recorded.
    A rerun replaces Crew 2's own files only. max_calls and max_tokens are the per-run caps and
    are required, so no run is ever uncapped. crew2_report.json is redacted like the logs.
    """
    disable_crewai_telemetry()
    run_artifacts.check_run_id(run_id)  # it becomes a folder name: never `../x`
    paths = dt.RunPaths(Path(raw_dir), Path(scope_path), Path(runs_dir) / run_id)
    if not paths.run_dir.is_dir():
        raise FileNotFoundError(f"Crew 1 run folder not found: {paths.run_dir}")
    before = _digests(paths)
    mt.clear_outputs(paths, OWN_FILES)  # a rerun starts clean; only Crew 2's own files
    result = Crew2Result(run_id, str(paths.run_dir), "running", "none")
    _write_report(paths, result, secrets)  # a report exists even if the process dies
    budget = LLMBudget(llm, max_calls=max_calls, max_tokens=max_tokens)
    logger.info("Crew 2 run %s started (caps: %d calls, %d tokens)", run_id, max_calls, max_tokens)
    interrupted: BaseException | None = None
    crew_error = False
    with collect_failures(run_id, paths.out(FAILURES_FILE), secrets):
        try:
            blockers = gate1_problems(paths)
            result.precondition = {
                "gate1": "pass" if not blockers else "fail",
                "problems": blockers,
            }
            if blockers:
                for reason in blockers:
                    record_failure(run_id, "runner", "refused", reason)
                result.problems += blockers
            else:
                crew_error = _run_crew(llm, paths, result, budget)
        except BaseException as exc:  # noqa: BLE001 - re-raised after the final report is written
            interrupted = exc
            record_failure(run_id, "runner", "interrupted", type(exc).__name__)
            result.problems.append(f"Run interrupted: {type(exc).__name__}")
    result.llm_budget = budget.usage()
    logger.info("LLM usage of run %s: %d calls, %d tokens", run_id, budget.calls, budget.tokens)
    if budget.stop_reason:
        result.problems.append(f"Stopped by the LLM budget: {budget.stop_reason}")
    if result.precondition.get("gate1") == "pass" and interrupted is None:
        verify_outputs(paths, result, budget.stop_reason, crew_error)
    result.artifacts = {n: paths.out(n).is_file() for n in REQUIRED_OUTPUTS}
    result.crew1_artifacts_unchanged = _digests(paths) == before
    if not result.crew1_artifacts_unchanged:
        result.problems.append("A Crew 1 artifact changed during the Crew 2 run")
    result.tool_failures = read_failures(paths.out(FAILURES_FILE))
    blocking = [p for p in result.problems if not p.startswith(NARRATIVE_PREFIX)]
    result.status = "failed" if blocking else "completed"
    result.problems = [redact(p, secrets) for p in result.problems]
    result.agent_summaries = [redact(s, secrets) for s in result.agent_summaries]
    _write_report(paths, result, secrets)
    logger.info("Crew 2 run %s: %s (narrative: %s)", run_id, result.status, result.narrative_source)
    if interrupted is not None:
        raise interrupted
    return result


def main(argv: list[str] | None = None) -> int:
    """Run Crew 2 with the configured OpenAI model. Calls the OpenAI API (costs money)."""
    import argparse

    from src.utils.config import (
        ConfigError,
        load_llm_settings,
        load_settings,
        read_env,
        secret_values,
    )
    from src.utils.llm import build_llm
    from src.utils.logging_setup import setup_from_env, setup_logging

    parser = argparse.ArgumentParser(description="Run Crew 2 (Data Scientist Crew).")
    parser.add_argument("--run-id", required=True, help="a finished Crew 1 run id")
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
    run_dir = args.runs_dir / args.run_id
    if not run_dir.is_dir():
        logger.error("Crew 1 run folder not found: %s", run_dir)
        return 1
    setup_logging(level, run_dir / "crew2.log", secret_values(env))
    result = run_data_scientist_crew(
        llm,
        args.raw_dir,
        args.scope,
        args.runs_dir,
        args.run_id,
        max_calls=llm_settings.max_calls_per_run,
        max_tokens=llm_settings.max_tokens_per_run,
        secrets=secret_values(env),
    )
    return 0 if result.status == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
