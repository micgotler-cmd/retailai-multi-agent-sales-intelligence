"""The validation gates of the Flow: ingestion, Gate 1 and Gate 2 (P-10, M-08, M-10, M-19).

Every gate is deterministic Python. It reads files and recomputes what it can; it never calls a
model, never trusts an agent's words and never raises for bad input: a missing, stale or
malformed file becomes a failed named check with a reason. A gate returns a `GateResult` with
one `GateCheck` per rule, so the Flow report says exactly what failed and why.

- **Ingestion**: the raw files pass the blocking validation checks (reuses `validation`).
- **Gate 1**: the Crew 1 artifacts exist and belong to this run, and the clean data matches the
  dataset contract. The contract check is run again here (reusing `contract`); Crew 1's own
  `contract_check.json` is only compared with the result, never relied on. The gate also records
  a digest of every Crew 1 file, so Gate 2 can prove Crew 2 changed none of them.
- **Gate 2**: the features, both forecasts, the metrics and the reports belong to this run, and
  the test evaluation is sound. The three guarantees are not read off the existence of valid
  files. They are checked against the evidence the training code recorded from the rows it
  really used (`metrics.json` > `evidence`, see `src/ml/train.py`) and against values recomputed
  here from `features.csv`, `clean_data.csv` and `test_forecast.csv`:
    1. *no test data was fitted on for the model scored on the test window*: the one `test` fit
       ends at or before the test origin, and its row count and day range equal what is
       recomputed from `features.csv`; every backtest fit also ends before the test window;
    2. *the final test was scored once*: exactly two scorings carry the test window (the
       selected model and the baseline), no other model has one, and the test metrics are
       recomputed from `test_forecast.csv` against the clean data;
    3. *the evaluation model is not the final model*: the `test` fit (through the test origin)
       and the `refit` fit (through the last observed day) are separate records, the refit has
       no scores, and `forecast.csv` carries the refit's `model_version`.
  The gate does not open `model.joblib`: unpickling a file is a risk and its content is not
  needed for these checks (its existence and size are checked).

The limits of this evidence are stated in docs/architecture.md: it shows what the pipeline of
this run recorded and that the files agree with it, not that no one ran another pipeline.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pandas as pd

from src.data import contract as contract_mod
from src.data import validation
from src.data.cleaning import CleaningError, date_of_day, day_to_date
from src.data.contract import ContractError
from src.data.etl import M5DataError
from src.data.scope import DataScope, ScopeError
from src.ml import evaluate_baseline as baseline_eval
from src.ml import feature_spec as spec
from src.ml import features as ft
from src.ml import models, outputs_check, train
from src.ml.baseline import HistoryError
from src.ml.feature_spec import FeatureError
from src.ml.metrics import MetricsError, score_forecast
from src.ml.models import ModelError
from src.ml.reports import AGENT_MARKER, FALLBACK_MARKER
from src.ml.windows import WindowError, backtest_windows, final_test_window
from src.repositories import run_artifacts

INGESTION, GATE1, GATE2 = "ingestion", "gate1", "gate2"
CREW1_REPORT = run_artifacts.REPORT_FILE
CREW1_ARTIFACTS = [*run_artifacts.CREW1_FILES, CREW1_REPORT, "insights_attempts.json"]
ROUND_TRIP = 2e-6  # metrics are rounded to 6 decimals before they are written
GATE_ERRORS = (
    OSError,
    ValueError,
    KeyError,
    TypeError,
    IndexError,
    ContractError,
    FeatureError,
    MetricsError,
    ModelError,
    HistoryError,
    baseline_eval.EvaluationError,
    CleaningError,
    WindowError,
    ScopeError,
    M5DataError,
)


class GateInputError(ValueError):
    """An input a gate needs is missing, unreadable, stale or from another run."""


@dataclass(frozen=True)
class GateCheck:
    """One named rule of a gate and whether it held."""

    name: str
    passed: bool
    message: str


@dataclass
class GateResult:
    """The outcome of one gate: every check, so a failure always says which rule and why."""

    gate: str
    checks: list[GateCheck] = field(default_factory=list)
    details: dict = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return bool(self.checks) and all(c.passed for c in self.checks)

    @property
    def failed_checks(self) -> list[GateCheck]:
        return [c for c in self.checks if not c.passed]

    @property
    def reason(self) -> str:
        """The failed checks with their messages, or a note that the gate passed."""
        if self.passed:
            return f"{self.gate} passed"
        if not self.checks:
            return f"{self.gate} ran no checks"
        return "; ".join(f"{c.name}: {c.message}" for c in self.failed_checks)

    def to_dict(self) -> dict:
        return {
            "gate": self.gate,
            "status": "pass" if self.passed else "fail",
            "failed_checks": [c.name for c in self.failed_checks],
            "reason": self.reason,
            "checks": [asdict(c) for c in self.checks],
            "details": self.details,
        }


def _check(name: str, ok_message: str, check: Callable[[], list[str]]) -> GateCheck:
    """Run a rule that returns its problems. An unexpected input error is a failed check."""
    try:
        problems = check()
    except GATE_ERRORS as exc:
        return GateCheck(name, False, f"could not be checked: {type(exc).__name__}: {exc}")
    if problems:
        return GateCheck(name, False, "; ".join(problems))
    return GateCheck(name, True, ok_message)


def file_digests(run_dir: Path, names: list[str]) -> dict[str, str]:
    """SHA-256 of each named file that exists in the run folder."""
    return {
        name: hashlib.sha256((run_dir / name).read_bytes()).hexdigest()
        for name in names
        if (run_dir / name).is_file()
    }


def crew1_digests(run_dir: Path) -> dict[str, str]:
    """Digests of every Crew 1 file present (taken at Gate 1, compared at Gate 2)."""
    return file_digests(Path(run_dir), CREW1_ARTIFACTS)


def crew1_preserved(run_dir: Path, digests: dict[str, str]) -> GateCheck:
    """Check that every Crew 1 file recorded at Gate 1 is still there and unchanged."""

    def problems() -> list[str]:
        if not digests:
            raise GateInputError("no Crew 1 digests were recorded at Gate 1")
        now = crew1_digests(run_dir)
        gone = sorted(set(digests) - set(now))
        changed = sorted(n for n in digests if n in now and now[n] != digests[n])
        added = sorted(set(now) - set(digests))
        return (
            ([f"missing now: {gone}"] if gone else [])
            + ([f"changed: {changed}"] if changed else [])
            + ([f"new since Gate 1: {added}"] if added else [])
        )

    return _check("crew1_artifacts_preserved", "Crew 1 files are unchanged", problems)


# ---------------------------------------------------------------------- ingestion


def ingestion_gate(raw_dir: Path, scope: DataScope) -> GateResult:
    """The raw files pass every blocking validation check (M-19). Warnings do not fail it."""
    result = GateResult(INGESTION)
    try:
        report = validation.run_validation(Path(raw_dir), scope)
    except GATE_ERRORS as exc:
        result.checks.append(
            GateCheck("validation_ran", False, f"could not run: {type(exc).__name__}: {exc}")
        )
        return result
    for check in report["checks"]:
        passed = check["status"] in (validation.PASS, validation.WARN) or not check["blocking"]
        result.checks.append(GateCheck(check["name"], passed, check["message"]))
    result.details = {"quality_status": report["status"], "summary": report["summary"]}
    return result


# ------------------------------------------------------------------------- gate 1

CREW1_REQUIRED = ["clean_data.csv", "eda_report.html", "insights.md", "dataset_contract.json"]


def gate1(run_dir: Path, scope: DataScope) -> GateResult:
    """Gate 1: Crew 1's artifacts belong to this run and the clean data matches the contract."""
    run_dir = Path(run_dir)
    result = GateResult(GATE1)
    independent: dict = {}

    def crew1_report() -> list[str]:
        report = json.loads((run_dir / CREW1_REPORT).read_text(encoding="utf-8"))
        problems = []
        if report.get("run_id") != run_dir.name:
            problems.append(f"the report is for run {report.get('run_id')!r}, not {run_dir.name!r}")
        if report.get("status") != "completed":
            problems.append(f"Crew 1 status is {report.get('status')!r}, not 'completed'")
        return problems

    def artifacts() -> list[str]:
        empty = [
            n
            for n in CREW1_REQUIRED
            if not (run_dir / n).is_file() or (run_dir / n).stat().st_size == 0
        ]
        return [f"missing or empty: {empty}"] if empty else []

    def quality() -> list[str]:
        report = json.loads((run_dir / "quality_report.json").read_text(encoding="utf-8"))
        problems = []
        if report["status"] != validation.PASS:
            problems.append(f"quality_report.json status is {report['status']!r}")
        if report["store_id"] != scope.store_id:
            problems.append(f"it is for store {report['store_id']!r}, not {scope.store_id!r}")
        return problems

    def contract_structure() -> list[str]:
        independent["contract"] = contract_mod.load_contract(run_dir / "dataset_contract.json")
        return []

    def contract_match() -> list[str]:
        clean = pd.read_csv(run_dir / "clean_data.csv")
        report = contract_mod.contract_report(
            contract_mod.check_against_contract(clean, independent["contract"])
        )
        independent["status"] = report["status"]
        independent["clean"] = clean
        return [f"failed rules: {report['failed_rules']}"] if report["status"] != "pass" else []

    def scope_match() -> list[str]:
        clean = independent["clean"]
        problems = []
        wrong = sorted(set(clean["item_id"]) ^ set(scope.item_ids))
        if wrong:
            problems.append(f"items differ from the approved scope: {wrong[:5]}")
        if set(clean["store_id"]) != {scope.store_id}:
            problems.append(f"store is not only {scope.store_id}")
        return problems

    def agrees() -> list[str]:
        written = json.loads((run_dir / "contract_check.json").read_text(encoding="utf-8"))
        if written["status"] != independent["status"]:
            said, found = written["status"], independent["status"]
            return [f"contract_check.json says {said!r} but the independent check says {found!r}"]
        return []

    result.checks = [
        _check("crew1_report", "Crew 1 completed in this run", crew1_report),
        _check("crew1_artifacts_present", "the four Crew 1 artifacts exist", artifacts),
        _check("quality_report_pass", "the raw data validation passed", quality),
        _check("contract_valid", "the dataset contract is well formed", contract_structure),
    ]
    if result.checks[-1].passed:
        result.checks.append(
            _check(
                "contract_matches_clean_data",
                "the clean data matches the contract (checked again here)",
                contract_match,
            )
        )
        if result.checks[-1].passed:
            result.checks.append(
                _check("clean_data_matches_scope", "items and store match the scope", scope_match)
            )
            result.checks.append(
                _check(
                    "contract_check_file_agrees",
                    "contract_check.json agrees with the independent check",
                    agrees,
                )
            )
    result.details = {"crew1_digests": crew1_digests(run_dir)}
    return result


# ------------------------------------------------------------------------- gate 2

CREW2_REQUIRED = [
    "features.csv",
    "contract_recheck.json",
    "model.joblib",
    "metrics.json",
    "test_forecast.csv",
    "forecast.csv",
    "evaluation_report.md",
    "model_card.md",
]
SCORE_KEYS = frozenset({"overall", "per_item", "per_demand_group", "mae", "rmse"})


class _Inputs:
    """The files Gate 2 reads, loaded once. A bad file fails every check that needs it."""

    def __init__(self, run_dir: Path, scope: DataScope) -> None:
        self.run_dir, self.scope, self.run_id = run_dir, scope, run_dir.name
        self._cache: dict[str, tuple[str, object]] = {}

    def _get(self, key: str, load: Callable[[], object]):
        if key not in self._cache:
            try:
                self._cache[key] = ("ok", load())
            except (*GATE_ERRORS, GateInputError) as exc:
                self._cache[key] = ("error", exc)
        kind, value = self._cache[key]
        if kind == "error":
            raise GateInputError(f"{key} is unusable: {value}") from value
        return value

    @property
    def metrics(self) -> dict:
        return self._get("metrics.json", self._load_metrics)

    def _load_metrics(self) -> dict:
        metrics = json.loads((self.run_dir / "metrics.json").read_text(encoding="utf-8"))
        if metrics.get("schema_version") != train.SCHEMA_VERSION:
            raise GateInputError(
                f"schema version {metrics.get('schema_version')!r}, expected "
                f"{train.SCHEMA_VERSION!r}; train again"
            )
        if metrics.get("run_id") != self.run_id:
            raise GateInputError(
                f"it belongs to run {metrics.get('run_id')!r}, not {self.run_id!r}"
            )
        return metrics

    @property
    def features(self) -> pd.DataFrame:
        return self._get("features.csv", lambda: ft.read_features(self.run_dir / "features.csv"))

    @property
    def clean(self) -> pd.DataFrame:
        return self._get(
            "clean_data.csv", lambda: baseline_eval.load_clean_data(self.run_dir / "clean_data.csv")
        )

    @property
    def day_1(self) -> pd.Timestamp:
        return self._get("day_1", lambda: day_to_date(self.clean, self.scope))

    @property
    def evidence(self) -> dict:
        return self._get("evidence", self._load_evidence)

    def _load_evidence(self) -> dict:
        evidence = self.metrics["evidence"]
        for key in ("fits", "scorings"):
            if not isinstance(evidence[key], list) or not evidence[key]:
                raise GateInputError(f"evidence has no {key}")
        return evidence


def gate2(run_dir: Path, scope: DataScope, crew1_digests_at_gate1: dict[str, str]) -> GateResult:
    """Gate 2: Crew 2's outputs belong to this run, are valid, and the test evaluation is sound."""
    run_dir = Path(run_dir)
    ctx = _Inputs(run_dir, scope)
    checks = [
        crew1_preserved(run_dir, crew1_digests_at_gate1),
        _check("required_files", "all Crew 2 files exist", lambda: _required_files(run_dir)),
        _check("metrics_belong_to_run", "metrics.json is this run's", lambda: _metrics_ok(ctx)),
        _check("features_valid", "features.csv follows the schema", lambda: _features_ok(ctx)),
        _check(
            "features_match_clean_data",
            "the features' sales are this run's clean data",
            lambda: _features_match_clean(ctx),
        ),
        _check(
            "test_forecast_valid",
            "test_forecast.csv covers the test window for every item",
            lambda: _forecast_ok(ctx, outputs_check.TEST),
        ),
        _check(
            "future_forecast_valid",
            "forecast.csv covers the 28 future days for every item",
            lambda: _forecast_ok(ctx, outputs_check.FUTURE),
        ),
        _check(
            "test_window_is_final_28_days",
            "the test window is the final 28 observed days",
            lambda: _test_window(ctx),
        ),
        _check(
            "selection_without_test_data",
            "the selection used only backtest windows ending before the test window",
            lambda: _selection(ctx),
        ),
        _check(
            "test_model_fitted_before_test",
            "the model scored on the test window was fitted only on earlier days",
            lambda: _test_fit(ctx),
        ),
        _check(
            "test_scored_once",
            "the test window was scored once for the selected model and the baseline",
            lambda: _test_scored_once(ctx),
        ),
        _check(
            "evaluation_and_final_model_distinct",
            "the evaluation model and the refitted forecast model are separate",
            lambda: _distinct_models(ctx),
        ),
        _check(
            "test_metrics_recomputed",
            "the test metrics equal the ones recomputed from test_forecast.csv",
            lambda: _recompute(ctx),
        ),
        _check(
            "reports_belong_to_run",
            "both reports carry this run's id and a source label",
            lambda: _reports_ok(ctx),
        ),
    ]
    result = GateResult(GATE2, checks)
    if result.passed:
        result.details = {
            "selected_model": ctx.metrics["selected_model"],
            "model_version": ctx.metrics["refit"]["model_version"],
        }
    return result


def _required_files(run_dir: Path) -> list[str]:
    missing = [
        n
        for n in CREW2_REQUIRED
        if not (run_dir / n).is_file() or (run_dir / n).stat().st_size == 0
    ]
    problems = [f"missing or empty: {missing}"] if missing else []
    if "contract_recheck.json" not in missing:
        status = json.loads((run_dir / "contract_recheck.json").read_text(encoding="utf-8"))[
            "status"
        ]
        if status != contract_mod.PASS:
            problems.append(f"contract_recheck.json status is {status!r}")
    return problems


def _metrics_ok(ctx: _Inputs) -> list[str]:
    m, scope = ctx.metrics, ctx.scope
    problems = []
    for key, expected in (
        ("store_id", scope.store_id),
        ("n_items", len(scope.item_ids)),
        ("horizon_days", scope.horizon_days),
    ):
        if m.get(key) != expected:
            problems.append(f"{key} is {m.get(key)!r}, expected {expected!r}")
    if m["selected_model"] not in models.VARIANTS:
        problems.append(f"selected_model {m['selected_model']!r} is not a known variant")
    return problems


def _features_ok(ctx: _Inputs) -> list[str]:
    spec.validate_features(ctx.features, ctx.scope)  # raises FeatureError with the reason
    return []


def _features_match_clean(ctx: _Inputs) -> list[str]:
    features = ctx.features
    observed = features[features["day"] <= ctx.scope.last_day][["item_id", "date", "units_sold"]]
    joined = observed.merge(
        ctx.clean[["item_id", "date", "units_sold"]],
        on=["item_id", "date"],
        how="outer",
        suffixes=("_features", "_clean"),
        indicator=True,
    )
    problems = []
    unmatched = int((joined["_merge"] != "both").sum())
    if unmatched:
        problems.append(f"{unmatched} item-day(s) are in only one of features and clean data")
    both = joined[joined["_merge"] == "both"]
    different = int((both["units_sold_features"] != both["units_sold_clean"]).sum())
    if different:
        problems.append(f"{different} item-day(s) have different sales in features and clean data")
    if outputs_check.day_one(features) != ctx.day_1:
        problems.append("the features' d_1 date differs from the clean data's")
    return problems


def _forecast_ok(ctx: _Inputs, kind: str) -> list[str]:
    name = "test_forecast.csv" if kind == outputs_check.TEST else "forecast.csv"
    day_1 = outputs_check.day_one(ctx.features)
    problems = outputs_check.check_forecast_file(
        ctx.run_dir / name, ctx.scope, kind, day_1, run_id=ctx.run_id
    )
    if problems:
        return problems
    columns = ["model"] + (["model_version"] if kind == outputs_check.FUTURE else [])
    table = pd.read_csv(ctx.run_dir / name, usecols=columns)
    if str(table["model"].iloc[0]) != ctx.metrics["selected_model"]:
        problems.append("the model differs from metrics.json's selected model")
    if kind == outputs_check.FUTURE:
        expected = ctx.metrics["refit"]["model_version"]
        if str(table["model_version"].iloc[0]) != expected:
            problems.append("model_version differs from metrics.json's refit model_version")
    return problems


def _test_window(ctx: _Inputs) -> list[str]:
    window, test = final_test_window(ctx.scope), ctx.metrics["test"]
    problems = []
    for key, expected in (
        ("origin_day", window.origin_day),
        ("first_day", window.first_day),
        ("last_day", window.last_day),
        ("n_item_days", window.n_days * len(ctx.scope.item_ids)),
    ):
        if test.get(key) != expected:
            problems.append(f"test.{key} is {test.get(key)!r}, expected {expected!r}")
    if window.last_day != ctx.scope.last_day:
        problems.append("the test window does not end at the last observed day")
    if ctx.metrics["refit"].get("fitted_through_day") != ctx.scope.last_day:
        problems.append("the refit does not run through the last observed day")
    return problems


def _fits(ctx: _Inputs, purpose: str) -> list[dict]:
    return [f for f in ctx.evidence["fits"] if f["purpose"] == purpose]


def _selection(ctx: _Inputs) -> list[str]:
    m, scope = ctx.metrics, ctx.scope
    test_first = final_test_window(scope).first_day
    windows = {w.name: w for w in backtest_windows(scope)}
    problems = []
    candidates: dict[str, set[str]] = {}
    for fit in ctx.evidence["fits"]:
        if fit["purpose"] in ("test", "refit"):
            continue
        window = windows.get(fit["purpose"])
        if window is None:
            problems.append(f"a fit has the unknown purpose {fit['purpose']!r}")
            continue
        key = json.dumps([fit["model"], fit["hyperparameters"]], sort_keys=True)
        if fit["purpose"] in candidates.setdefault(key, set()):
            problems.append(f"{fit['purpose']} was fitted twice for {key}")
        candidates[key].add(fit["purpose"])
        if fit["origin_day"] != window.origin_day:
            problems.append(f"{fit['purpose']} has origin {fit['origin_day']}, expected it")
        if fit["last_training_day"] > window.origin_day or window.origin_day >= test_first:
            problems.append(
                f"a {fit['model']} fit for {fit['purpose']} used day {fit['last_training_day']}, "
                f"after its origin {window.origin_day} (the test window starts at day {test_first})"
            )
    incomplete = [k for k, seen in candidates.items() if seen != set(windows)]
    if incomplete:
        problems.append(f"{len(incomplete)} candidate(s) were not fitted on every backtest window")
    if len(candidates) != m["selection"]["n_candidates"]:
        problems.append(
            f"{len(candidates)} candidates in the evidence, selection says "
            f"{m['selection']['n_candidates']}"
        )
    for scoring in ctx.evidence["scorings"]:
        if scoring["role"] == "backtest" and scoring["window"] not in windows:
            problems.append(f"{scoring['model']} was scored on {scoring['window']} as a backtest")
    return problems + _selection_rule(m)


def _selection_rule(m: dict) -> list[str]:
    """Redo the selection from the recorded backtest scores (ties go to the earlier entry)."""
    problems = []
    best_params: dict[str, dict] = {}
    for variant in models.VARIANTS:
        rows = [c for c in m["backtest_candidates"] if c["model"] == variant]
        best = min(rows, key=lambda c: c["mean_overall"]["mae"])  # min keeps the first on a tie
        best_params[variant] = best["hyperparameters"]
        if best["hyperparameters"] != m["models"][variant]["hyperparameters"]:
            problems.append(f"the recorded {variant} hyperparameters are not the best candidate")
    chosen = min(models.VARIANTS, key=lambda v: m["models"][v]["backtest"]["mean_overall"]["mae"])
    if chosen != m["selected_model"]:
        problems.append(f"the lowest backtest MAE is {chosen}, metrics.json selected another model")
    if m["selection"]["selected_hyperparameters"] != best_params[m["selected_model"]]:
        problems.append("the selected hyperparameters are not the best candidate's")
    return problems


def _test_fit(ctx: _Inputs) -> list[str]:
    m, scope = ctx.metrics, ctx.scope
    window = final_test_window(scope)
    fits = _fits(ctx, "test")
    if len(fits) != 1:
        return [f"expected exactly one fit for the test window, found {len(fits)}"]
    fit, problems = fits[0], []
    if fit["model"] != m["selected_model"]:
        problems.append(f"the test model {fit['model']!r} is not the selected model")
    selected_params = m["selection"]["selected_hyperparameters"]
    if fit["hyperparameters"] != selected_params or m["test"]["hyperparameters"] != selected_params:
        problems.append("the test fit's hyperparameters differ from the selected ones")
    if fit["origin_day"] != window.origin_day:
        problems.append(
            f"the test fit has origin {fit['origin_day']}, expected {window.origin_day}"
        )
    if fit["last_training_day"] > window.origin_day or fit["last_training_day"] >= window.first_day:
        problems.append(
            f"the model scored on the test window was fitted on day {fit['last_training_day']}, "
            f"inside or after the test window (it starts at day {window.first_day})"
        )
    if m["test"].get("fitted_through_day") != fit["last_training_day"]:
        problems.append("metrics.test.fitted_through_day differs from the recorded fit")
    rows = ft.training_rows(ctx.features, window.origin_day)
    recomputed = (len(rows), int(rows["day"].min()), int(rows["day"].max()))
    recorded = (fit["n_training_rows"], fit["first_training_day"], fit["last_training_day"])
    if recomputed != recorded:
        problems.append(
            f"the recorded training rows {recorded} differ from the rows recomputed from "
            f"features.csv {recomputed} (rows, first day, last day)"
        )
    return problems


def _test_scored_once(ctx: _Inputs) -> list[str]:
    m = ctx.metrics
    on_test = [s for s in ctx.evidence["scorings"] if s["window"] == "test" or s["role"] == "test"]
    problems = []
    expected = sorted([m["selected_model"], "seasonal_naive"])
    if sorted(s["model"] for s in on_test) != expected:
        problems.append(
            f"scorings on the test window are {sorted(s['model'] for s in on_test)}, "
            f"expected exactly {expected} once each"
        )
    if any(s["window"] != "test" or s["role"] != "test" for s in on_test):
        problems.append("a scoring mixes the test window with a backtest role")
    if m["test"]["model"] != m["selected_model"]:
        problems.append("metrics.test.model is not the selected model")
    scored_elsewhere = [
        c["model"] for c in m["backtest_candidates"] if "test" in c or "overall" in c
    ] + [v for v in models.VARIANTS if "test" in m["models"][v]]
    if scored_elsewhere:
        problems.append(f"test scores are attached to backtest entries: {scored_elsewhere}")
    return problems


def _distinct_models(ctx: _Inputs) -> list[str]:
    m, scope = ctx.metrics, ctx.scope
    problems = []
    refits = {f["model"]: f for f in _fits(ctx, "refit")}
    if sorted(refits) != sorted(models.VARIANTS) or len(_fits(ctx, "refit")) != len(
        models.VARIANTS
    ):
        problems.append(
            f"expected one refit per variant {list(models.VARIANTS)}, found {sorted(refits)}"
        )
        return problems
    rows = ft.training_rows(ctx.features, scope.last_day)
    expected_rows = (len(rows), int(rows["day"].min()), int(rows["day"].max()))
    for variant, fit in refits.items():
        recorded = (fit["n_training_rows"], fit["first_training_day"], fit["last_training_day"])
        if recorded != expected_rows or fit["origin_day"] != scope.last_day:
            problems.append(f"the {variant} refit rows {recorded} differ from {expected_rows}")
        if fit["hyperparameters"] != m["models"][variant]["hyperparameters"]:
            problems.append(f"the {variant} refit used other hyperparameters than the selection")
    test_fit = _fits(ctx, "test")
    if (
        test_fit
        and test_fit[0]["last_training_day"] >= refits[m["selected_model"]]["last_training_day"]
    ):
        problems.append("the evaluation fit does not end before the final refit")
    if m["test"]["fitted_through_day"] == m["refit"]["fitted_through_day"]:
        problems.append("the evaluation model and the refit are fitted through the same day")
    version = train.model_version(m["selected_model"], scope.last_day, ctx.run_id)
    if m["refit"].get("model_version") != version:
        problems.append(f"model_version is not {version!r}")
    if SCORE_KEYS & set(m["refit"]):
        problems.append("the refit block carries scores; the refitted model is not evaluated")
    return problems


def _close(a: float, b: float) -> bool:
    return abs(float(a) - float(b)) <= ROUND_TRIP


def _recompute(ctx: _Inputs) -> list[str]:
    m, scope = ctx.metrics, ctx.scope
    window = final_test_window(scope)
    forecast = pd.read_csv(ctx.run_dir / "test_forecast.csv", parse_dates=["forecast_date"])
    first, last = date_of_day(ctx.day_1, window.first_day), date_of_day(ctx.day_1, window.last_day)
    clean = ctx.clean
    scores = score_forecast(
        forecast, clean[(clean["date"] >= first) & (clean["date"] <= last)], scope.items
    )
    problems = []
    recorded = m["test"]
    for part in ("mae", "rmse"):
        if not _close(scores["overall"][part], recorded["overall"][part]):
            problems.append(
                f"test {part.upper()} is {recorded['overall'][part]} in metrics.json but "
                f"{scores['overall'][part]:.6f} when recomputed"
            )
    for group, entry in scores["per_demand_group"].items():
        for part in ("mae", "rmse"):
            if not _close(entry[part], recorded["per_demand_group"][group][part]):
                problems.append(f"the {group} group's test {part.upper()} differs when recomputed")
    for item_id, entry in scores["per_item"].items():
        if not _close(entry["mae"], recorded["per_item"][item_id]["mae"]):
            problems.append(f"{item_id}'s test MAE differs when recomputed")
    baseline_metrics, _ = baseline_eval.evaluate(clean, scope, ctx.run_id)
    for part in ("mae", "rmse"):
        if not _close(
            baseline_metrics["test"]["overall"][part], recorded["seasonal_naive"]["overall"][part]
        ):
            problems.append(f"the baseline's test {part.upper()} differs when recomputed")
    return problems


def _reports_ok(ctx: _Inputs) -> list[str]:
    problems = []
    for name in ("evaluation_report.md", "model_card.md"):
        text = (ctx.run_dir / name).read_text(encoding="utf-8")
        if ctx.run_id not in text:
            problems.append(f"{name} does not mention run {ctx.run_id}")
        if AGENT_MARKER not in text and FALLBACK_MARKER not in text:
            problems.append(f"{name} has no source label")
    return problems


__all__ = [
    "CREW1_ARTIFACTS",
    "GATE1",
    "GATE2",
    "INGESTION",
    "GateCheck",
    "GateInputError",
    "GateResult",
    "crew1_digests",
    "crew1_preserved",
    "file_digests",
    "gate1",
    "gate2",
    "ingestion_gate",
]
