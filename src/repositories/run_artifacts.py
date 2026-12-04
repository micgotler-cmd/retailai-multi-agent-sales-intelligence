"""Read-only access to the run folders `artifacts/runs/<run_id>/` (P-13 step 1).

The Streamlit pages read crew outputs only through this module, so they never
touch file paths, compute statistics or call an LLM. It lists runs, loads one
run's reports and texts, and says which files are missing or unreadable, so a
page can show a message instead of failing. It never reads `clean_data.csv`:
the screens show aggregates and summaries only, never data rows (T-04). The
planned `LocalRepository` (database-design.md) can wrap these functions.

This module imports no CrewAI code, so the app starts fast; a test checks that
its file names match the Crew 1 runner's.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

import pandas as pd

DEFAULT_RUNS_DIR = Path("artifacts/runs")
REPORT_FILE = "crew1_report.json"
CREW1_FILES = (  # the Crew 1 outputs (M-02 artifacts and their supporting files)
    "quality_report.json",
    "clean_data.csv",
    "cleaning_log.json",
    "eda_report.html",
    "eda_summary.json",
    "insights.md",
    "dataset_contract.json",
    "contract_check.json",
)
CREW2_REPORT_FILE = "crew2_report.json"
FLOW_REPORT_FILE = "flow_report.json"
MANIFEST_FILE = "run_manifest.json"
FLOW_LOG_FILE = "flow.log"
CREW2_FILES = (  # the Crew 2 outputs a run must have (forecasts hold predictions only)
    "features.csv",
    "contract_recheck.json",
    "model.joblib",
    "metrics.json",
    "test_forecast.csv",
    "forecast.csv",
    "evaluation_report.md",
    "model_card.md",
)
# Row-level data and the binary model: presence only (T-04). The screens never open them.
NEVER_READ = frozenset({"clean_data.csv", "features.csv", "model.joblib"})
FALLBACK_MARKER = "<!-- insights_source: template -->"  # written by the Crew 1 runner
# --- Crew 2 outputs (P-13) ------------------------------------------------------------------------
# Names and column lists are repeated here so this module stays free of ML and CrewAI imports; a
# test checks that they match `src.ml.train` and `src.ml.reports`.
METRICS_FILE = "metrics.json"
SUPPORTED_METRICS_MAJOR = "2"  # metrics.json schema 2.x (2.1.0 adds the evidence block)
VARIANTS = ("ridge", "random_forest")
BASELINE = "seasonal_naive"
PREDICTION_FILES = {"test": "test_forecast.csv", "future": "forecast.csv"}
PREDICTION_COLUMNS = {
    "test": ["run_id", "store_id", "item_id", "forecast_date", "model", "predicted_units"],
    "future": [
        "run_id",
        "store_id",
        "item_id",
        "forecast_date",
        "model",
        "predicted_units",
        "model_version",
    ],
}
PASSED, FAILED, UNCHECKED = "passed", "failed", "unchecked"  # RunArtifacts.validation()
FLOW_PASSED_STATUSES = ("COMPLETED", "COMPLETED_WITH_WARNINGS")
REPORT_AGENT_MARKER = "<!-- report_source: agent -->"
REPORT_FALLBACK_MARKER = "<!-- report_source: template -->"
ACTUAL_SALES_NAMES = frozenset({"units_sold", "sales", "target", "y", "y_true"})
RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")  # \Z: `$` would accept a trailing newline
RUN_ID_TIME = re.compile(r"^(\d{8}-\d{6})-")


def check_run_id(run_id: str) -> str:
    """The run id if it is safe to use as a folder name, else ValueError.

    Every run id becomes a folder under the runs folder, so one that could leave it
    (`../x`, a path, an empty or very long name) is refused wherever a run is started.
    """
    if not isinstance(run_id, str) or not RUN_ID.match(run_id):
        raise ValueError(f"Invalid run id: {run_id!r}")
    return run_id


class RunNotFound(Exception):
    """The run id is invalid or has no folder."""


OK, MISSING, UNREADABLE, FOREIGN = "ok", "missing", "unreadable", "another run"


@dataclass(frozen=True)
class ReportRead:
    """One run report as found on disk; `data` is set only when `state` is OK."""

    state: str  # OK, MISSING, UNREADABLE or FOREIGN
    data: dict | None = None


# Review states of a run's results (RunArtifacts.review()).
VALIDATED, VALIDATED_WITH_WARNINGS = "validated", "validated with warnings"
UNVALIDATED, INCOMPLETE = "unvalidated", "incomplete"  # FAILED is shared with validation()
APPROVED_STATES = (VALIDATED, VALIDATED_WITH_WARNINGS)


@dataclass(frozen=True)
class Review:
    """Whether a run's results may be presented as validated, and why."""

    state: str  # VALIDATED, VALIDATED_WITH_WARNINGS, FAILED, UNVALIDATED or INCOMPLETE
    message: str
    warnings: tuple[str, ...] = ()  # the Flow's warnings of a validated run

    @property
    def approved(self) -> bool:
        return self.state in APPROVED_STATES


@dataclass(frozen=True)
class RunSummary:
    """One line of the run list."""

    run_id: str
    started_at: datetime | None  # from the run id (UTC), None for other ids
    status: str  # "completed", "failed", "incomplete" or "unreadable"; the Flow's if it ran
    insights_source: str | None  # "agent", "template", "none", or None without a report
    problem_count: int
    llm_calls: int | None
    llm_tokens: int | None


@dataclass
class RunArtifacts:
    """The readable outputs of one run. Missing or unreadable files are listed, not raised."""

    run_id: str
    path: Path
    report: dict | None
    present: dict[str, bool]
    errors: dict[str, str] = field(default_factory=dict)

    @property
    def missing(self) -> list[str]:
        return [name for name, ok in self.present.items() if not ok]

    def json(self, name: str) -> dict | None:
        """A JSON output, or None if it is missing or unreadable (the reason goes to errors)."""
        text = self.text(name)
        if text is None:
            return None
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            self.errors[name] = f"not valid JSON ({exc.msg}, line {exc.lineno})"
            return None
        if not isinstance(data, dict):
            self.errors[name] = "not a JSON object"
            return None
        return data

    def text(self, name: str) -> str | None:
        """A text output, or None if it is missing or unreadable. Never the clean data."""
        if name in NEVER_READ:
            raise ValueError(f"{name} holds data rows; the screens show only aggregates (T-04)")
        path = self.path / name
        if not path.is_file():
            return None
        try:
            return path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            self.errors[name] = f"cannot be read ({type(exc).__name__})"
            return None

    def has(self, name: str) -> bool:
        """Whether a file exists in the run folder (it is not opened)."""
        return (self.path / name).is_file()

    def report_file(self, name: str) -> ReportRead:
        """A crew or Flow report of THIS run. A report that does not name this run id is
        refused, so a copied or misplaced file never speaks for the run."""
        if not self.has(name):
            return ReportRead(MISSING)
        data = self.json(name)
        if data is None:
            return ReportRead(UNREADABLE)
        if data.get("run_id") != self.run_id:
            return ReportRead(FOREIGN)
        return ReportRead(OK, data)

    def metrics(self) -> tuple[dict | None, list[str]]:
        """metrics.json of THIS run in a supported schema, or (None, the reasons it is unusable).

        Checks the schema major version, the run id and that every value the pages read is there,
        so a page never fails on a missing key.
        """
        if not self.has(METRICS_FILE):
            return None, [f"{METRICS_FILE} is missing"]
        data = self.json(METRICS_FILE)
        if data is None:
            return None, [f"{METRICS_FILE} {self.errors.get(METRICS_FILE, 'cannot be read')}"]
        problems = _metrics_problems(data, self.run_id)
        return (None, problems) if problems else (data, [])

    def predictions(
        self, kind: str, metrics: dict | None = None
    ) -> tuple[pd.DataFrame | None, list[str]]:
        """test_forecast.csv ("test") or forecast.csv ("future") as a checked table.

        Predictions only (T-04, T-22): a file with an actual-sales column, another run's id, a
        wrong column set, duplicates, non-finite or negative predictions or bad dates is refused
        with the reasons. With `metrics`, the model (and for the future forecast the model
        version) must be the ones metrics.json records. `forecast_date` is returned as dates.
        """
        if kind not in PREDICTION_FILES:
            raise ValueError(f"kind must be one of {sorted(PREDICTION_FILES)}")
        name = PREDICTION_FILES[kind]
        path = self.path / name
        if not path.is_file():
            return None, [f"{name} is missing"]
        try:
            table = pd.read_csv(
                path, keep_default_na=False, na_values=[""], dtype={"forecast_date": str}
            )
        except (OSError, ValueError, UnicodeDecodeError) as exc:
            return None, [f"{name} cannot be read ({type(exc).__name__})"]
        problems = _prediction_problems(table, kind, self.run_id, metrics)
        if problems:
            return None, [f"{name}: {p}" for p in problems]
        table["forecast_date"] = pd.to_datetime(table["forecast_date"], format="%Y-%m-%d")
        return table, []

    def prediction_bytes(self, kind: str, metrics: dict | None = None) -> bytes | None:
        """The forecast file exactly as written, for a download, or None unless it passes
        `predictions()` (so a file with an actual-sales column or another run's file is never
        offered)."""
        table, _ = self.predictions(kind, metrics)
        if table is None:
            return None
        try:
            return (self.path / PREDICTION_FILES[kind]).read_bytes()
        except OSError:
            return None

    def validation(self) -> tuple[str, str]:
        """Whether this run's forecast passed validation, with a sentence that says why.

        PASSED: the Flow finished and Gate 2 passed. FAILED: the Flow failed, did not finish,
        its report is unreadable or belongs to another run, or Crew 2 reports failure; such a
        forecast must not be shown as usable. UNCHECKED: no Flow report (a run made by the crews
        on their own), so Gate 2 never looked at it.
        """
        if self.has(FLOW_REPORT_FILE):
            report = self.json(FLOW_REPORT_FILE)
            if report is None:
                return FAILED, "The Flow report cannot be read."
            if report.get("run_id") != self.run_id:
                return FAILED, "The Flow report belongs to another run."
            status = report.get("status")
            gates = report.get("gates")
            gate2 = gates.get("gate2") if isinstance(gates, dict) else None
            passed = isinstance(gate2, dict) and gate2.get("status") == "pass"
            if status in FLOW_PASSED_STATUSES and passed:
                return PASSED, f"The Flow ended {status} and Gate 2 passed."
            stage = report.get("failed_stage")
            where = f" at stage {stage}" if stage else ""
            return FAILED, f"The Flow ended {status}{where}, so this forecast is not validated."
        crew2 = self.json(CREW2_REPORT_FILE) if self.has(CREW2_REPORT_FILE) else None
        if crew2 is not None and crew2.get("status") != "completed":
            return FAILED, f"The Data Scientist Crew reports status {crew2.get('status')!r}."
        return UNCHECKED, "This run was not made by the Flow, so Gate 2 has not checked it."

    def review(self) -> Review:
        """validation() in more detail, for pages that still show the results of a run that
        did not pass: a Flow run that passed (with or without warnings), a failed one, one
        that has not finished, and one that nothing validated."""
        if self.has(FLOW_REPORT_FILE):
            read = self.report_file(FLOW_REPORT_FILE)
            if read.state != OK:
                why = "cannot be read" if read.state == UNREADABLE else "belongs to another run"
                return Review(UNVALIDATED, f"The Flow report {why}.")
            status = read.data.get("status")
            stage = read.data.get("failed_stage")
            if status == "FAILED":
                where = f" at stage {stage}" if stage else ""
                return Review(FAILED, f"The Flow ended FAILED{where}.")
            if status not in FLOW_PASSED_STATUSES:
                return Review(
                    INCOMPLETE, f"The Flow has not finished (last recorded status: {status})."
                )
            state, why = self.validation()
            if state != PASSED:
                return Review(
                    UNVALIDATED, f"The Flow ended {status}, but Gate 2 is not recorded as passed."
                )
            if status == "COMPLETED":
                return Review(VALIDATED, why)
            warnings = read.data.get("warnings")
            warnings = warnings if isinstance(warnings, list) else []
            return Review(VALIDATED_WITH_WARNINGS, why, tuple(str(w) for w in warnings))
        read = self.report_file(CREW2_REPORT_FILE)
        if read.state in (UNREADABLE, FOREIGN):
            why = "cannot be read" if read.state == UNREADABLE else "belongs to another run"
            return Review(UNVALIDATED, f"The Data Scientist Crew report {why}.")
        status = read.data.get("status") if read.data else None
        if status == "failed":
            return Review(FAILED, "The Data Scientist Crew reports that it failed.")
        if status == "running":
            return Review(INCOMPLETE, "The Data Scientist Crew has not finished.")
        return Review(
            UNVALIDATED, "This run was not made by the Flow, so Gate 2 has not checked it."
        )

    def report_text(self, name: str) -> tuple[str | None, str | None]:
        """A report text without its internal source marker, and its source.

        The source is "agent" (the Model Evaluator's narrative passed the check), "template"
        (the deterministic fallback) or None (no marker). Agent-written text inside must be
        shown only through `app.common.plain_markdown`.
        """
        text = self.text(name)
        if text is None:
            return None, None
        for marker, source in (
            (REPORT_AGENT_MARKER, "agent"),
            (REPORT_FALLBACK_MARKER, "template"),
        ):
            if text.startswith(marker):
                return text[len(marker) :].lstrip("\n"), source
        return text, None

    def file_path(self, name: str) -> Path | None:
        """Path of an output for a download link, or None if it is missing."""
        path = self.path / name
        return path if path.is_file() else None

    def insights(self) -> tuple[str | None, bool]:
        """insights.md without the internal fallback marker, and whether it is the fallback."""
        text = self.text("insights.md")
        if text is None:
            return None, False
        fallback = text.startswith(FALLBACK_MARKER)
        if fallback:
            text = text[len(FALLBACK_MARKER) :].lstrip("\n")
        return text, fallback


def _number(value) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _metrics_problems(data: dict, run_id: str) -> list[str]:
    """Why a metrics.json cannot be shown (empty if the pages can read all they need)."""
    version = data.get("schema_version")
    if not isinstance(version, str) or version.split(".")[0] != SUPPORTED_METRICS_MAJOR:
        return [
            f"metrics.json has schema version {version!r}; this app reads {SUPPORTED_METRICS_MAJOR}.x"
        ]
    if data.get("run_id") != run_id:
        return [f"metrics.json belongs to run {data.get('run_id')!r}, not {run_id!r}"]
    try:
        selected = data["selected_model"]
        if selected not in VARIANTS:
            return [f"selected_model {selected!r} is not a known model"]
        test = data["test"]
        scores = [test["overall"], test[BASELINE]["overall"]]
        for model in (*VARIANTS, BASELINE):
            backtest = data["models"][model]["backtest"]
            scores.append(backtest["mean_overall"])
            scores += [w["overall"] for w in backtest["windows"]]
        scores += [c["mean_overall"] for c in data["backtest_candidates"]]
        for block in (test, test[BASELINE]):
            for key in ("per_item", "per_demand_group"):
                scores += [v for v in block[key].values()]
        if not all(_number(s["mae"]) and _number(s["rmse"]) for s in scores):
            return ["metrics.json holds a non-numeric or non-finite score"]
        if not all(isinstance(v.get("demand_group"), str) for v in test["per_item"].values()):
            return ["metrics.json has an item without a demand group"]
        refit = data["refit"]
        if not (_number(refit["fitted_through_day"]) and isinstance(refit["model_version"], str)):
            return ["metrics.json has an incomplete refit block"]
        if not isinstance(data["selection"]["selected_hyperparameters"], dict):
            return ["metrics.json has no selected hyperparameters"]
        if not _number(test["fitted_through_day"]) or not isinstance(test["first_date"], str):
            return ["metrics.json has an incomplete test block"]
    except (KeyError, TypeError, AttributeError, IndexError):
        return ["metrics.json is missing values this app needs"]
    return []


def _prediction_problems(
    table: pd.DataFrame, kind: str, run_id: str, metrics: dict | None
) -> list[str]:
    forbidden = [
        c
        for c in table.columns
        if "actual" in str(c).lower() or str(c).lower() in ACTUAL_SALES_NAMES
    ]
    if forbidden:
        return [f"holds actual-sales column(s) {forbidden}; forecast files hold predictions only"]
    wanted = PREDICTION_COLUMNS[kind]
    if list(table.columns) != wanted:
        return [f"columns differ from the interface {wanted}"]
    if table.empty:
        return ["has no rows"]
    problems = []
    for column in ["run_id", "store_id", "model"] + (["model_version"] if kind == "future" else []):
        if table[column].isna().any() or table[column].astype(str).str.strip().eq("").any():
            problems.append(f"column {column} has empty values")
        elif table[column].nunique() != 1:
            problems.append(f"column {column} must hold one value")
    if not problems and str(table["run_id"].iloc[0]) != run_id:
        return [f"belongs to run {table['run_id'].iloc[0]}, not run {run_id}"]
    values = pd.to_numeric(table["predicted_units"], errors="coerce")
    if values.isna().any() or not values.map(math.isfinite).all():
        problems.append("has missing or non-finite predictions")
    elif (values < 0).any():
        problems.append("has negative predictions")
    dates = pd.to_datetime(table["forecast_date"], format="%Y-%m-%d", errors="coerce")
    if dates.isna().any():
        problems.append("has invalid dates")
    if table.duplicated(subset=["item_id", "forecast_date"]).any():
        problems.append("has duplicate item-days")
    if metrics is not None and not problems:
        if str(table["model"].iloc[0]) != metrics["selected_model"]:
            problems.append("the model differs from the selected model in metrics.json")
        if (
            kind == "future"
            and str(table["model_version"].iloc[0]) != metrics["refit"]["model_version"]
        ):
            problems.append("model_version differs from metrics.json")
    return problems


def _run_dir(runs_dir: Path, run_id: str) -> Path:
    """The folder of a run id; refuses ids that could leave the runs folder."""
    if not RUN_ID.match(run_id):
        raise RunNotFound(f"Invalid run id: {run_id!r}")
    path = Path(runs_dir) / run_id
    if not path.is_dir():
        raise RunNotFound(f"No run folder for {run_id!r} in {runs_dir}")
    return path


def _started_at(run_id: str) -> datetime | None:
    m = RUN_ID_TIME.match(run_id)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%Y%m%d-%H%M%S")
    except ValueError:
        return None


def _flow_summary_status(path: Path) -> str | None:
    """The run's status according to its Flow report, or None if the Flow did not make the run.

    The Flow can fail after Crew 1 has completed, so its report outranks Crew 1's status.
    """
    if not (path / FLOW_REPORT_FILE).is_file():
        return None
    run = RunArtifacts(path.name, path, None, {})
    read = run.report_file(FLOW_REPORT_FILE)
    if read.state != OK:
        return "unreadable"
    status = read.data.get("status")
    if status in FLOW_PASSED_STATUSES:
        return "completed" if run.validation()[0] == PASSED else "failed"
    if status == "FAILED":
        return "failed"
    return "incomplete"  # still running, or the process died before the Flow ended


def _summary(path: Path) -> RunSummary:
    summary = _crew1_summary(path)
    status = _flow_summary_status(path)
    return summary if status is None else replace(summary, status=status)


def _crew1_summary(path: Path) -> RunSummary:
    run_id = path.name
    report_path = path / REPORT_FILE
    if not report_path.is_file():
        return RunSummary(run_id, _started_at(run_id), "incomplete", None, 0, None, None)
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        budget = report.get("llm_budget") or {}
        return RunSummary(
            run_id,
            _started_at(run_id),
            str(report["status"]),
            report.get("insights_source"),
            len(report.get("problems") or []),
            budget.get("calls"),
            budget.get("tokens"),
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, AttributeError):
        return RunSummary(run_id, _started_at(run_id), "unreadable", None, 0, None, None)


def list_runs(runs_dir: Path = DEFAULT_RUNS_DIR) -> list[RunSummary]:
    """All run folders, newest first ([] if the runs folder does not exist yet)."""
    runs_dir = Path(runs_dir)
    if not runs_dir.is_dir():
        return []
    folders = [p for p in runs_dir.iterdir() if p.is_dir() and RUN_ID.match(p.name)]
    return sorted((_summary(p) for p in folders), key=lambda r: r.run_id, reverse=True)


def latest_completed(runs: list[RunSummary]) -> RunSummary | None:
    """The newest completed run, the default on every page."""
    return next((r for r in runs if r.status == "completed"), None)


def load_run(run_id: str, runs_dir: Path = DEFAULT_RUNS_DIR) -> RunArtifacts:
    """The outputs of one run. Raises RunNotFound for an unknown or invalid id."""
    path = _run_dir(Path(runs_dir), run_id)
    run = RunArtifacts(run_id, path, None, {n: (path / n).is_file() for n in CREW1_FILES})
    run.report = run.json(REPORT_FILE)
    return run
