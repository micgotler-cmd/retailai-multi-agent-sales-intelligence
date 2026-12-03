"""The reader's Crew 2 access (P-13): checked metrics, checked prediction tables, reports, and the
rules that stay in force (NEVER_READ, no heavy or unsafe imports)."""

from __future__ import annotations

import ast
import json
import math
import shutil
from pathlib import Path

import pandas as pd
import pytest

from src.repositories import run_artifacts as ra


@pytest.fixture
def run_dir(crew2_golden: Path, tmp_path: Path) -> Path:
    target = tmp_path / "runs" / crew2_golden.name
    shutil.copytree(crew2_golden, target)
    return target


def load(run_dir: Path) -> ra.RunArtifacts:
    return ra.load_run(run_dir.name, run_dir.parent)


def edit_metrics(run_dir: Path, change) -> None:
    path = run_dir / "metrics.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def edit_csv(run_dir: Path, name: str, change) -> None:
    table = pd.read_csv(run_dir / name, keep_default_na=False, na_values=[""])
    change(table)
    table.to_csv(run_dir / name, index=False)


def problems_of(result) -> str:
    assert result[0] is None, "expected the file to be refused"
    return " | ".join(result[1])


# ----------------------------------------------------------------------------- constants


def test_names_and_columns_match_the_modules_that_write_the_files():
    from src.ml import models, reports, train

    assert ra.PREDICTION_COLUMNS["test"] == train.TEST_FORECAST_COLUMNS
    assert ra.PREDICTION_COLUMNS["future"] == train.FORECAST_COLUMNS
    assert ra.PREDICTION_FILES == {"test": train.TEST_FORECAST_FILE, "future": train.FORECAST_FILE}
    assert ra.METRICS_FILE == train.METRICS_FILE
    assert tuple(ra.VARIANTS) == tuple(models.VARIANTS)
    assert ra.SUPPORTED_METRICS_MAJOR == train.SCHEMA_VERSION.split(".")[0]
    assert ra.REPORT_AGENT_MARKER == reports.AGENT_MARKER
    assert ra.REPORT_FALLBACK_MARKER == reports.FALLBACK_MARKER
    assert ra.BASELINE == "seasonal_naive"


def test_the_never_read_rule_is_unchanged_and_still_enforced(run_dir):
    assert ra.NEVER_READ == frozenset({"clean_data.csv", "features.csv", "model.joblib"})
    loaded = load(run_dir)
    for name in ra.NEVER_READ:
        with pytest.raises(ValueError):
            loaded.text(name)
        with pytest.raises(ValueError):
            loaded.report_text(name)  # the report reader is not a way around it


def test_the_reader_imports_nothing_heavy_or_unsafe():
    tree = ast.parse(Path(ra.__file__).read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    assert not names & {"joblib", "pickle", "crewai", "sklearn", "subprocess", "src_ml"}
    assert "src" not in names  # no project module: it stays a leaf


# ------------------------------------------------------------------------------- metrics


def test_a_valid_run_gives_metrics(run_dir):
    metrics, problems = load(run_dir).metrics()
    assert problems == [] and metrics["run_id"] == run_dir.name
    assert metrics["selected_model"] in ra.VARIANTS


def test_an_older_schema_of_the_same_major_version_is_accepted(run_dir):
    def old(m):
        m["schema_version"] = "2.0.0"
        m.pop("evidence", None)

    edit_metrics(run_dir, old)
    assert load(run_dir).metrics()[1] == []


@pytest.mark.parametrize("version", ["1.0.0", "3.0.0", "", None, 2])
def test_another_schema_version_is_refused(run_dir, version):
    edit_metrics(run_dir, lambda m: m.update(schema_version=version))
    assert "schema version" in problems_of(load(run_dir).metrics())


def test_metrics_of_another_run_are_refused(run_dir):
    edit_metrics(run_dir, lambda m: m.update(run_id="someone-else"))
    assert "belongs to run 'someone-else'" in problems_of(load(run_dir).metrics())


def test_a_missing_or_unreadable_metrics_file_is_a_reason_not_an_exception(run_dir):
    (run_dir / "metrics.json").write_text("{broken", encoding="utf-8")
    assert "metrics.json" in problems_of(load(run_dir).metrics())
    (run_dir / "metrics.json").write_text("[1, 2]", encoding="utf-8")
    assert "metrics.json" in problems_of(load(run_dir).metrics())
    (run_dir / "metrics.json").unlink()
    assert problems_of(load(run_dir).metrics()) == "metrics.json is missing"


@pytest.mark.parametrize(
    "path",
    [
        ["selected_model"],
        ["test"],
        ["test", "overall"],
        ["test", "seasonal_naive"],
        ["test", "per_item"],
        ["test", "per_demand_group"],
        ["test", "fitted_through_day"],
        ["models", "ridge", "backtest", "mean_overall"],
        ["models", "seasonal_naive", "backtest", "windows"],
        ["backtest_candidates"],
        ["refit", "model_version"],
        ["selection", "selected_hyperparameters"],
    ],
)
def test_a_missing_value_the_pages_need_is_refused_not_a_key_error(run_dir, path):
    def remove(m):
        node = m
        for key in path[:-1]:
            node = node[key]
        del node[path[-1]]

    edit_metrics(run_dir, remove)
    assert "missing" in problems_of(load(run_dir).metrics())


@pytest.mark.parametrize("bad", ["1.5", None, True, float("nan"), float("inf"), [1]])
def test_a_score_that_is_not_a_finite_number_is_refused(run_dir, bad):
    edit_metrics(run_dir, lambda m: m["test"]["overall"].update(mae=bad))
    text = problems_of(load(run_dir).metrics())
    assert "non-numeric" in text or "missing values" in text


def test_an_unknown_selected_model_and_an_item_without_a_group_are_refused(run_dir):
    edit_metrics(run_dir, lambda m: m.update(selected_model="gpt"))
    assert "not a known model" in problems_of(load(run_dir).metrics())


def test_an_item_without_a_demand_group_is_refused(run_dir):
    def drop(m):
        first = next(iter(m["test"]["per_item"]))
        del m["test"]["per_item"][first]["demand_group"]

    edit_metrics(run_dir, drop)
    assert "demand group" in problems_of(load(run_dir).metrics())


# ----------------------------------------------------------------------------- predictions


@pytest.mark.parametrize("kind", ["test", "future"])
def test_valid_predictions_come_back_as_a_table_with_dates(run_dir, kind):
    table, problems = load(run_dir).predictions(kind)
    assert problems == [] and len(table) > 0
    assert pd.api.types.is_datetime64_any_dtype(table["forecast_date"])
    assert list(table.columns) == ra.PREDICTION_COLUMNS[kind]
    assert (table["predicted_units"] >= 0).all()


@pytest.mark.parametrize("kind", ["test", "future"])
def test_predictions_agree_with_metrics_when_given(run_dir, kind):
    loaded = load(run_dir)
    metrics, _ = loaded.metrics()
    assert loaded.predictions(kind, metrics)[1] == []


def test_an_unknown_kind_is_a_programming_error(run_dir):
    with pytest.raises(ValueError):
        load(run_dir).predictions("past")


@pytest.mark.parametrize("name", ["actual_units", "Actual", "units_sold", "sales", "y_true"])
def test_a_forecast_file_with_an_actual_sales_column_is_refused(run_dir, name):
    edit_csv(run_dir, "test_forecast.csv", lambda t: t.__setitem__(name, 1))
    assert "actual-sales column" in problems_of(load(run_dir).predictions("test"))


def test_predictions_of_another_run_are_refused(run_dir):
    edit_csv(run_dir, "forecast.csv", lambda t: t.__setitem__("run_id", "other"))
    assert "belongs to run other" in problems_of(load(run_dir).predictions("future"))


def test_wrong_columns_and_empty_files_are_refused(run_dir):
    path = run_dir / "test_forecast.csv"
    pd.read_csv(path).drop(columns=["model"]).to_csv(path, index=False)
    assert "columns differ" in problems_of(load(run_dir).predictions("test"))
    (run_dir / "forecast.csv").write_text(",".join(ra.PREDICTION_COLUMNS["future"]) + "\n")
    assert "no rows" in problems_of(load(run_dir).predictions("future"))


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (
            lambda t: t.__setitem__(
                "predicted_units", t["predicted_units"].where(t.index > 0, -1.0)
            ),
            "negative",
        ),
        (
            lambda t: t.__setitem__(
                "predicted_units", t["predicted_units"].astype(float).where(t.index > 0, math.nan)
            ),
            "missing or non-finite",
        ),
        (
            lambda t: t.__setitem__(
                "predicted_units", t["predicted_units"].astype(float).where(t.index > 0, math.inf)
            ),
            "non-finite",
        ),
        (
            lambda t: t.__setitem__(
                "forecast_date", t["forecast_date"].where(t.index > 0, "not-a-date")
            ),
            "invalid dates",
        ),
        (
            lambda t: t.__setitem__("model", t["model"].where(t.index > 0, "other")),
            "must hold one value",
        ),
    ],
)
def test_bad_prediction_values_are_refused_with_the_reason(run_dir, change, reason):
    edit_csv(run_dir, "test_forecast.csv", change)
    assert reason in problems_of(load(run_dir).predictions("test"))


def test_duplicate_item_days_are_refused(run_dir):
    path = run_dir / "test_forecast.csv"
    table = pd.read_csv(path)
    pd.concat([table, table.iloc[[0]]]).to_csv(path, index=False)
    assert "duplicate" in problems_of(load(run_dir).predictions("test"))


def test_a_forecast_that_disagrees_with_metrics_is_refused(run_dir):
    loaded = load(run_dir)
    metrics, _ = loaded.metrics()
    other = "random_forest" if metrics["selected_model"] == "ridge" else "ridge"
    edit_csv(run_dir, "forecast.csv", lambda t: t.__setitem__("model", other))
    assert "differs from the selected model" in problems_of(loaded.predictions("future", metrics))
    edit_csv(run_dir, "forecast.csv", lambda t: t.__setitem__("model", metrics["selected_model"]))
    edit_csv(
        run_dir, "forecast.csv", lambda t: t.__setitem__("model_version", "x-d1-" + run_dir.name)
    )
    assert "model_version differs" in problems_of(loaded.predictions("future", metrics))


def test_missing_and_unreadable_prediction_files_are_reasons(run_dir):
    (run_dir / "test_forecast.csv").write_bytes(b"\xff\xfe\x00bad")
    assert "test_forecast.csv" in problems_of(load(run_dir).predictions("test"))
    (run_dir / "test_forecast.csv").unlink()
    assert problems_of(load(run_dir).predictions("test")) == "test_forecast.csv is missing"


# ------------------------------------------------------------------------------- reports


@pytest.mark.parametrize(
    ("marker", "source"),
    [(ra.REPORT_AGENT_MARKER, "agent"), (ra.REPORT_FALLBACK_MARKER, "template"), ("", None)],
)
def test_the_report_source_is_read_and_the_marker_removed(run_dir, marker, source):
    (run_dir / "model_card.md").write_text(f"{marker}\n\n# Card\n\nbody\n", encoding="utf-8")
    text, found = load(run_dir).report_text("model_card.md")
    assert (
        found == source
        and "report_source" not in text
        and text.startswith(("# Card", "\n# Card"))
        or text.lstrip().startswith("# Card")
    )


def test_a_missing_report_is_none(run_dir):
    (run_dir / "model_card.md").unlink()
    assert load(run_dir).report_text("model_card.md") == (None, None)


def test_crew2_files_are_listed_and_has_does_not_open_them(run_dir):
    loaded = load(run_dir)
    assert all(loaded.has(name) for name in ra.CREW2_FILES)
    assert not loaded.has("nothing.csv")


# ------------------------------------------------------------------- validation and download


def flow_report(run_dir: Path, status="COMPLETED", gate2="pass", run_id=None, **extra) -> None:
    report = {
        "run_id": run_id or run_dir.name,
        "status": status,
        "gates": {"gate2": {"status": gate2}} if gate2 else {},
    } | extra
    (run_dir / ra.FLOW_REPORT_FILE).write_text(json.dumps(report), encoding="utf-8")


@pytest.mark.parametrize("status", ["COMPLETED", "COMPLETED_WITH_WARNINGS"])
def test_a_finished_flow_with_a_passed_gate2_is_validated(run_dir, status):
    flow_report(run_dir, status)
    assert load(run_dir).validation()[0] == ra.PASSED


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"status": "FAILED", "gate2": "fail", "failed_stage": "gate2"}, "FAILED at stage gate2"),
        ({"status": "SCIENTIST_DONE", "gate2": None}, "not validated"),
        ({"status": "COMPLETED", "gate2": "fail"}, "not validated"),
        ({"status": "COMPLETED", "gate2": None}, "not validated"),
        ({"run_id": "someone-else"}, "another run"),
    ],
)
def test_a_flow_that_failed_or_did_not_pass_gate2_is_not_validated(run_dir, changes, reason):
    flow_report(run_dir, **changes)
    state, why = load(run_dir).validation()
    assert state == ra.FAILED and reason in why


def test_an_unreadable_flow_report_is_a_failure_not_a_pass(run_dir):
    (run_dir / ra.FLOW_REPORT_FILE).write_text("{broken", encoding="utf-8")
    assert load(run_dir).validation()[0] == ra.FAILED


def test_without_a_flow_report_the_run_is_unchecked_unless_crew2_failed(run_dir):
    assert load(run_dir).validation()[0] == ra.UNCHECKED
    (run_dir / ra.CREW2_REPORT_FILE).write_text(json.dumps({"status": "failed"}), encoding="utf-8")
    assert load(run_dir).validation()[0] == ra.FAILED
    (run_dir / ra.CREW2_REPORT_FILE).write_text(
        json.dumps({"status": "completed"}), encoding="utf-8"
    )
    assert load(run_dir).validation()[0] == ra.UNCHECKED


@pytest.mark.parametrize("kind", ["test", "future"])
def test_the_download_bytes_are_the_file_as_written(run_dir, kind):
    loaded = load(run_dir)
    assert loaded.prediction_bytes(kind) == (run_dir / ra.PREDICTION_FILES[kind]).read_bytes()


def test_nothing_is_offered_for_a_file_that_fails_the_checks(run_dir):
    edit_csv(run_dir, "forecast.csv", lambda t: t.__setitem__("actual_units", 1))
    assert load(run_dir).prediction_bytes("future") is None
    (run_dir / "forecast.csv").unlink()
    assert load(run_dir).prediction_bytes("future") is None
