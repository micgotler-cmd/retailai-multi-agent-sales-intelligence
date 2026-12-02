"""Tests for the Flow gates: ingestion, Gate 1 and Gate 2, on a real small run folder.

The golden run folder is built once with the real Crew 1 and Crew 2 tools (synthetic data, small
grids, no LLM). Each test works on its own copy and breaks one thing.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path

import pandas as pd
import pytest

from src.data.scope import load_scope
from src.flows import gates
from src.ml import models
from src.tools import data_tools as dt
from src.tools import ml_tools as mt
from tests.conftest import ITEMS, write_scope_file, write_synthetic_m5

RUN_ID = "run-1"


@pytest.fixture(scope="module")
def golden(tmp_path_factory) -> dict:
    """A complete run folder: Crew 1 outputs, Crew 2 outputs and both reports."""
    base = tmp_path_factory.mktemp("golden")
    raw = write_synthetic_m5(base / "raw")
    scope_path = write_scope_file(base / "scope.json", ITEMS)
    run_dir = base / "runs" / RUN_ID
    run_dir.mkdir(parents=True)
    paths = dt.RunPaths(raw, scope_path, run_dir)
    small = {
        models.RIDGE: {"alpha": [1.0, 100.0]},
        models.RANDOM_FOREST: {"n_estimators": [10], "max_depth": [3, 6], "min_samples_leaf": [5]},
    }
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(models, "GRIDS", small)
        for tool in (dt.ValidateRawDataTool, dt.BuildCleanDataTool, dt.WriteContractTool):
            tool(paths=paths).run()
        (run_dir / "eda_report.html").write_text("<html>eda</html>", encoding="utf-8")
        (run_dir / "insights.md").write_text("# Insights\n", encoding="utf-8")
        report = {"run_id": RUN_ID, "status": "completed", "insights_source": "template"}
        (run_dir / "crew1_report.json").write_text(json.dumps(report), encoding="utf-8")
        mt.BuildFeaturesTool(paths=paths).run()
        mt.TrainModelsTool(paths=paths).run()
        mt.write_template_reports(paths, "test")
    return {"raw": raw, "scope_path": scope_path, "dir": run_dir}


@pytest.fixture
def scope(golden):
    return load_scope(golden["scope_path"])


@pytest.fixture
def run(golden, tmp_path) -> Path:
    """A private copy of the golden run folder."""
    target = tmp_path / "runs" / RUN_ID
    shutil.copytree(golden["dir"], target)
    return target


@pytest.fixture
def digests(run) -> dict[str, str]:
    return gates.crew1_digests(run)


def edit_json(path: Path, change: Callable[[dict], None]) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def edit_metrics(run: Path, change: Callable[[dict], None]) -> None:
    edit_json(run / "metrics.json", change)


def failed(result: gates.GateResult) -> list[str]:
    return [c.name for c in result.failed_checks]


def message(result: gates.GateResult, name: str) -> str:
    return next(c.message for c in result.checks if c.name == name)


# ------------------------------------------------------------------ result objects


def test_a_result_needs_checks_and_all_of_them_to_pass():
    assert not gates.GateResult("gate1").passed
    ok, bad = gates.GateCheck("a", True, "fine"), gates.GateCheck("b", False, "broken")
    assert gates.GateResult("gate1", [ok]).passed
    result = gates.GateResult("gate1", [ok, bad])
    assert not result.passed and result.reason == "b: broken"
    assert result.to_dict()["failed_checks"] == ["b"] and result.to_dict()["status"] == "fail"


def test_crew1_file_names_match_the_crew1_runner():
    from src.crews import data_scientist_crew as c2

    assert gates.CREW1_ARTIFACTS == c2.CREW1_PROTECTED
    assert set(gates.CREW2_REQUIRED) == set(c2.REQUIRED_OUTPUTS) | {"contract_recheck.json"}


# --------------------------------------------------------------------- ingestion


def test_ingestion_passes_on_valid_raw_files(golden, scope):
    result = gates.ingestion_gate(golden["raw"], scope)
    assert result.passed, result.reason
    assert result.details["quality_status"] == "pass"
    assert {"files_present", "required_columns"} <= {c.name for c in result.checks}


def test_ingestion_fails_on_a_broken_raw_file_and_names_the_check(golden, scope, tmp_path):
    raw = tmp_path / "raw"
    shutil.copytree(golden["raw"], raw)
    calendar = pd.read_csv(raw / "calendar.csv")
    calendar.drop(index=[30]).to_csv(raw / "calendar.csv", index=False)
    result = gates.ingestion_gate(raw, scope)
    assert not result.passed and failed(result)
    assert result.to_dict()["reason"] and result.details["quality_status"] == "fail"


def test_ingestion_fails_cleanly_when_files_are_missing(scope, tmp_path):
    result = gates.ingestion_gate(tmp_path / "nothing", scope)
    assert not result.passed and "files_present" in failed(result)


# ------------------------------------------------------------------------ gate 1


def test_gate1_passes_and_records_the_crew1_digests(run, scope):
    result = gates.gate1(run, scope)
    assert result.passed, result.reason
    assert set(result.details["crew1_digests"]) >= set(gates.CREW1_REQUIRED)
    assert "features.csv" not in result.details["crew1_digests"]  # a Crew 2 file
    assert len(result.checks) == 7


@pytest.mark.parametrize("name", gates.CREW1_REQUIRED)
def test_gate1_fails_when_a_crew1_artifact_is_missing(run, scope, name):
    (run / name).unlink()
    result = gates.gate1(run, scope)
    assert "crew1_artifacts_present" in failed(result) and name in message(
        result, "crew1_artifacts_present"
    )


def test_gate1_fails_for_an_empty_artifact(run, scope):
    (run / "insights.md").write_text("", encoding="utf-8")
    assert "crew1_artifacts_present" in failed(gates.gate1(run, scope))


def test_gate1_rejects_a_crew1_report_of_another_run(run, scope):
    edit_json(run / "crew1_report.json", lambda r: r.update(run_id="other-run"))
    result = gates.gate1(run, scope)
    assert failed(result) == ["crew1_report"] and "other-run" in message(result, "crew1_report")


def test_gate1_rejects_a_crew1_run_that_did_not_complete(run, scope):
    edit_json(run / "crew1_report.json", lambda r: r.update(status="failed"))
    assert "crew1_report" in failed(gates.gate1(run, scope))


def test_gate1_fails_when_the_quality_report_failed(run, scope):
    edit_json(run / "quality_report.json", lambda r: r.update(status="fail"))
    assert "quality_report_pass" in failed(gates.gate1(run, scope))


def test_gate1_rechecks_the_contract_instead_of_trusting_contract_check_json(run, scope):
    """The old contract_check.json still says pass, but the clean data was changed since."""
    clean = pd.read_csv(run / "clean_data.csv")
    clean.loc[0, "units_sold"] = -5
    clean.to_csv(run / "clean_data.csv", index=False)
    assert json.loads((run / "contract_check.json").read_text())["status"] == "pass"
    result = gates.gate1(run, scope)
    assert "contract_matches_clean_data" in failed(result)
    assert "value_ranges" in message(result, "contract_matches_clean_data")


def test_gate1_fails_when_contract_check_json_disagrees_with_the_independent_check(run, scope):
    edit_json(run / "contract_check.json", lambda r: r.update(status="fail"))
    result = gates.gate1(run, scope)
    assert failed(result) == ["contract_check_file_agrees"]
    assert "independent check says 'pass'" in message(result, "contract_check_file_agrees")


def test_gate1_fails_without_contract_check_json(run, scope):
    (run / "contract_check.json").unlink()
    assert "contract_check_file_agrees" in failed(gates.gate1(run, scope))


def test_gate1_fails_for_a_malformed_contract_without_raising(run, scope):
    (run / "dataset_contract.json").write_text("not json", encoding="utf-8")
    result = gates.gate1(run, scope)
    assert "contract_valid" in failed(result)
    assert "contract_matches_clean_data" not in {c.name for c in result.checks}


def test_gate1_never_raises_on_garbage(run, scope):
    for name in ("crew1_report.json", "quality_report.json", "contract_check.json"):
        (run / name).write_bytes(b"\xff\xfe garbage")
    result = gates.gate1(run, scope)
    assert not result.passed and all(c.message for c in result.checks)


def test_gate1_fails_when_the_clean_data_has_other_items(run, scope):
    from tests.conftest import make_scope

    result = gates.gate1(run, make_scope(items=ITEMS[:3]))
    assert failed(result) == ["clean_data_matches_scope"]
    assert "HOBBIES_1_001" in message(result, "clean_data_matches_scope")


def test_gate1_in_an_empty_folder_fails_without_raising(scope, tmp_path):
    folder = tmp_path / "runs" / "empty-run"
    folder.mkdir(parents=True)
    result = gates.gate1(folder, scope)
    assert not result.passed and result.details["crew1_digests"] == {}


# ------------------------------------------------------------------------ gate 2


def test_gate2_passes_on_a_valid_run(run, scope, digests):
    result = gates.gate2(run, scope, digests)
    assert result.passed, result.reason
    assert len(result.checks) == 14
    assert result.details["model_version"].endswith(f"-{RUN_ID}")


def test_gate2_is_deterministic(run, scope, digests):
    first = gates.gate2(run, scope, digests).to_dict()
    assert gates.gate2(run, scope, digests).to_dict() == first


# --- Crew 1 preserved, files, run isolation -------------------------------------------------


def test_gate2_fails_if_a_crew1_artifact_changed_after_gate1(run, scope, digests):
    (run / "insights.md").write_text("# Changed\n", encoding="utf-8")
    result = gates.gate2(run, scope, digests)
    assert "crew1_artifacts_preserved" in failed(result)
    assert "changed: ['insights.md']" in message(result, "crew1_artifacts_preserved")


def test_gate2_fails_if_a_crew1_artifact_was_deleted(run, scope, digests):
    (run / "dataset_contract.json").unlink()
    assert "missing now" in message(gates.gate2(run, scope, digests), "crew1_artifacts_preserved")


def test_gate2_fails_without_crew1_digests(run, scope):
    assert "crew1_artifacts_preserved" in failed(gates.gate2(run, scope, {}))


@pytest.mark.parametrize("name", gates.CREW2_REQUIRED)
def test_gate2_fails_when_a_crew2_file_is_missing(run, scope, digests, name):
    (run / name).unlink()
    result = gates.gate2(run, scope, digests)
    assert not result.passed and "required_files" in failed(result)
    assert name in message(result, "required_files")


def test_gate2_fails_for_an_empty_model_file(run, scope, digests):
    (run / "model.joblib").write_bytes(b"")
    assert "required_files" in failed(gates.gate2(run, scope, digests))


def test_gate2_rejects_another_runs_artifacts_copied_into_this_run(golden, scope, tmp_path):
    other = tmp_path / "runs" / "run-2"  # same files, but the run id inside is run-1
    shutil.copytree(golden["dir"], other)
    result = gates.gate2(other, scope, gates.crew1_digests(other))
    assert not result.passed
    assert "belongs to run 'run-1', not 'run-2'" in message(result, "metrics_belong_to_run")
    for dependent in ("selection_without_test_data", "test_scored_once", "test_metrics_recomputed"):
        assert dependent in failed(result)


def test_gate2_rejects_a_stale_metrics_schema(run, scope, digests):
    edit_metrics(run, lambda m: m.update(schema_version="2.0.0"))
    result = gates.gate2(run, scope, digests)
    assert "train again" in message(result, "metrics_belong_to_run")


def test_gate2_rejects_a_forecast_of_another_run(run, scope, digests):
    table = pd.read_csv(run / "forecast.csv")
    table["run_id"] = "run-9"
    table.to_csv(run / "forecast.csv", index=False)
    result = gates.gate2(run, scope, digests)
    assert failed(result) == ["future_forecast_valid"]
    assert "belongs to run run-9" in message(result, "future_forecast_valid")


def test_gate2_rejects_features_from_other_data(run, scope, digests):
    table = pd.read_csv(run / "features.csv")
    table.loc[table["day"] == 10, "units_sold"] += 1
    table.to_csv(run / "features.csv", index=False)
    result = gates.gate2(run, scope, digests)
    assert "features_match_clean_data" in failed(result)
    assert "different sales" in message(result, "features_match_clean_data")


def test_gate2_rejects_a_failed_contract_recheck(run, scope, digests):
    edit_json(run / "contract_recheck.json", lambda r: r.update(status="fail"))
    assert "contract_recheck.json status" in message(
        gates.gate2(run, scope, digests), "required_files"
    )


def test_gate2_rejects_reports_of_another_run(run, scope, digests):
    text = (run / "model_card.md").read_text(encoding="utf-8").replace(RUN_ID, "run-77")
    (run / "model_card.md").write_text(text, encoding="utf-8")
    assert "reports_belong_to_run" in failed(gates.gate2(run, scope, digests))


def test_gate2_never_raises_on_corrupt_inputs(run, scope, digests):
    (run / "metrics.json").write_text("{broken", encoding="utf-8")
    (run / "features.csv").write_bytes(b"\xff\xfe")
    result = gates.gate2(run, scope, digests)
    assert not result.passed and all(c.message for c in result.checks)
    assert "metrics.json is unusable" in message(result, "metrics_belong_to_run")


# --- forecast files ---------------------------------------------------------------------------


def test_gate2_fails_for_a_negative_prediction(run, scope, digests):
    table = pd.read_csv(run / "forecast.csv")
    table.loc[0, "predicted_units"] = -1.0
    table.to_csv(run / "forecast.csv", index=False)
    result = gates.gate2(run, scope, digests)
    assert failed(result) == ["future_forecast_valid"] and "negative" in message(
        result, "future_forecast_valid"
    )


def test_gate2_fails_for_actual_sales_in_the_test_forecast(run, scope, digests):
    table = pd.read_csv(run / "test_forecast.csv")
    table["actual_units"] = 1
    table.to_csv(run / "test_forecast.csv", index=False)
    assert "actual-sales column" in message(gates.gate2(run, scope, digests), "test_forecast_valid")


def test_gate2_fails_for_a_missing_forecast_day(run, scope, digests):
    table = pd.read_csv(run / "forecast.csv")
    table.iloc[1:].to_csv(run / "forecast.csv", index=False)
    assert "no forecast" in message(gates.gate2(run, scope, digests), "future_forecast_valid")


def test_gate2_fails_when_the_forecast_model_differs_from_the_selected_model(run, scope, digests):
    table = pd.read_csv(run / "forecast.csv")
    selected = table["model"].iloc[0]
    other = "random_forest" if selected == "ridge" else "ridge"
    table["model"] = other
    table["model_version"] = f"{other}-d{scope.last_day}-{RUN_ID}"
    table.to_csv(run / "forecast.csv", index=False)
    assert "differs from metrics.json" in message(
        gates.gate2(run, scope, digests), "future_forecast_valid"
    )


def test_gate2_fails_when_the_future_forecast_carries_another_model_version(run, scope, digests):
    table = pd.read_csv(run / "forecast.csv")
    table["model_version"] = table["model_version"].str.replace(f"d{scope.last_day}", "d1")
    table.to_csv(run / "forecast.csv", index=False)
    assert "future_forecast_valid" in failed(gates.gate2(run, scope, digests))


# --- the three guarantees: no test data in the fit, scored once, evaluation vs final model ------


def test_gate2_fails_if_the_test_model_was_fitted_on_a_test_window_day(run, scope, digests):
    def leak(m):
        fit = next(f for f in m["evidence"]["fits"] if f["purpose"] == "test")
        fit["last_training_day"] = scope.last_day - 20  # inside the test window

    edit_metrics(run, leak)
    result = gates.gate2(run, scope, digests)
    assert "test_model_fitted_before_test" in failed(result)
    assert "inside or after the test window" in message(result, "test_model_fitted_before_test")


def test_gate2_fails_if_the_recorded_training_rows_do_not_match_the_features(run, scope, digests):
    def fewer(m):
        next(f for f in m["evidence"]["fits"] if f["purpose"] == "test")["n_training_rows"] -= 1

    edit_metrics(run, fewer)
    result = gates.gate2(run, scope, digests)
    assert "recomputed from features.csv" in message(result, "test_model_fitted_before_test")


def test_gate2_fails_if_the_evidence_is_missing(run, scope, digests):
    edit_metrics(run, lambda m: m.pop("evidence"))
    result = gates.gate2(run, scope, digests)
    for name in (
        "selection_without_test_data",
        "test_model_fitted_before_test",
        "test_scored_once",
    ):
        assert name in failed(result)


def test_gate2_fails_if_a_backtest_fit_reached_the_test_window(run, scope, digests):
    def leak(m):
        fit = next(f for f in m["evidence"]["fits"] if f["purpose"] == "backtest_3")
        fit["last_training_day"] = scope.last_day - 10

    edit_metrics(run, leak)
    result = gates.gate2(run, scope, digests)
    assert "selection_without_test_data" in failed(result)
    assert "after its origin" in message(result, "selection_without_test_data")


def test_gate2_fails_if_a_candidate_skipped_a_backtest_window(run, scope, digests):
    def drop(m):
        fits = m["evidence"]["fits"]
        fits.remove(next(f for f in fits if f["purpose"] == "backtest_2"))

    edit_metrics(run, drop)
    result = gates.gate2(run, scope, digests)
    assert "not fitted on every backtest window" in message(result, "selection_without_test_data")


def test_gate2_fails_if_the_selection_rule_is_not_reproduced(run, scope, digests):
    def switch(m):
        m["selected_model"] = "random_forest" if m["selected_model"] == "ridge" else "ridge"

    edit_metrics(run, switch)
    result = gates.gate2(run, scope, digests)
    assert "selection_without_test_data" in failed(result)
    assert "selected another model" in message(result, "selection_without_test_data")


def test_gate2_fails_if_another_model_was_scored_on_the_test_window(run, scope, digests):
    def extra(m):
        selected = m["selected_model"]
        other = "random_forest" if selected == "ridge" else "ridge"
        m["evidence"]["scorings"].append({"model": other, "window": "test", "role": "test"})

    edit_metrics(run, extra)
    result = gates.gate2(run, scope, digests)
    assert "test_scored_once" in failed(result)
    assert "expected exactly" in message(result, "test_scored_once")


def test_gate2_fails_if_the_selected_model_was_scored_twice_on_the_test_window(run, scope, digests):
    def twice(m):
        m["evidence"]["scorings"].append(
            {"model": m["selected_model"], "window": "test", "role": "test"}
        )

    edit_metrics(run, twice)
    assert "test_scored_once" in failed(gates.gate2(run, scope, digests))


def test_gate2_fails_if_the_baseline_was_not_scored_on_the_test_window(run, scope, digests):
    def drop(m):
        m["evidence"]["scorings"] = [
            s
            for s in m["evidence"]["scorings"]
            if not (s["model"] == "seasonal_naive" and s["window"] == "test")
        ]

    edit_metrics(run, drop)
    assert "test_scored_once" in failed(gates.gate2(run, scope, digests))


def test_gate2_fails_if_test_scores_are_attached_to_a_backtest_candidate(run, scope, digests):
    edit_metrics(run, lambda m: m["backtest_candidates"][0].update(test={"overall": {"mae": 1}}))
    assert "test_scored_once" in failed(gates.gate2(run, scope, digests))


def test_gate2_fails_if_the_test_window_is_not_the_final_28_days(run, scope, digests):
    edit_metrics(run, lambda m: m["test"].update(first_day=m["test"]["first_day"] - 7))
    assert "test_window_is_final_28_days" in failed(gates.gate2(run, scope, digests))


def test_gate2_fails_if_the_evaluation_model_is_the_refitted_model(run, scope, digests):
    def same(m):
        m["test"]["fitted_through_day"] = m["refit"]["fitted_through_day"]
        next(f for f in m["evidence"]["fits"] if f["purpose"] == "test")["last_training_day"] = m[
            "refit"
        ]["fitted_through_day"]

    edit_metrics(run, same)
    result = gates.gate2(run, scope, digests)
    assert {"test_model_fitted_before_test", "evaluation_and_final_model_distinct"} <= set(
        failed(result)
    )
    assert "fitted through the same day" in message(result, "evaluation_and_final_model_distinct")


def test_gate2_fails_without_a_refit_record(run, scope, digests):
    def drop(m):
        m["evidence"]["fits"] = [f for f in m["evidence"]["fits"] if f["purpose"] != "refit"]

    edit_metrics(run, drop)
    assert "expected one refit per variant" in message(
        gates.gate2(run, scope, digests), "evaluation_and_final_model_distinct"
    )


def test_gate2_fails_if_the_refit_did_not_use_all_history(run, scope, digests):
    def short(m):
        for fit in m["evidence"]["fits"]:
            if fit["purpose"] == "refit":
                fit["last_training_day"] = scope.last_day - 40

    edit_metrics(run, short)
    assert "evaluation_and_final_model_distinct" in failed(gates.gate2(run, scope, digests))


def test_gate2_fails_if_the_refit_block_carries_scores(run, scope, digests):
    edit_metrics(run, lambda m: m["refit"].update(overall={"mae": 1.0, "rmse": 1.0}))
    result = gates.gate2(run, scope, digests)
    assert "the refitted model is not evaluated" in message(
        result, "evaluation_and_final_model_distinct"
    )


def test_gate2_fails_if_the_model_version_does_not_match(run, scope, digests):
    edit_metrics(run, lambda m: m["refit"].update(model_version="ridge-d1-run-1"))
    result = gates.gate2(run, scope, digests)
    assert "evaluation_and_final_model_distinct" in failed(result)
    assert "future_forecast_valid" in failed(result)


# --- recomputed metrics ----------------------------------------------------------------------------


def test_gate2_recomputes_the_test_metrics_from_the_forecast_file(run, scope, digests):
    edit_metrics(run, lambda m: m["test"]["overall"].update(mae=m["test"]["overall"]["mae"] + 0.1))
    result = gates.gate2(run, scope, digests)
    assert failed(result) == ["test_metrics_recomputed"]
    assert "when recomputed" in message(result, "test_metrics_recomputed")


def test_gate2_catches_a_forecast_file_that_does_not_produce_the_reported_metrics(
    run, scope, digests
):
    table = pd.read_csv(run / "test_forecast.csv")
    table["predicted_units"] = table["predicted_units"] + 0.5  # still valid, different scores
    table.to_csv(run / "test_forecast.csv", index=False)
    assert failed(gates.gate2(run, scope, digests)) == ["test_metrics_recomputed"]


def test_gate2_recomputes_the_baseline_test_metrics(run, scope, digests):
    def change(m):
        m["test"]["seasonal_naive"]["overall"]["mae"] += 0.2

    edit_metrics(run, change)
    result = gates.gate2(run, scope, digests)
    assert "the baseline's test MAE differs" in message(result, "test_metrics_recomputed")


def test_gate2_fails_when_the_clean_data_changed_so_nothing_matches(run, scope, digests):
    clean = pd.read_csv(run / "clean_data.csv")
    clean["units_sold"] = clean["units_sold"] + 1
    clean.to_csv(run / "clean_data.csv", index=False)
    result = gates.gate2(run, scope, digests)
    assert "crew1_artifacts_preserved" in failed(result)
    assert "features_match_clean_data" in failed(result)
    assert "test_metrics_recomputed" in failed(result)
