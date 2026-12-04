"""End-to-end test of the whole Flow (the phase gate after P-10): ingestion gate, Crew 1,
Gate 1, Crew 2, Gate 2, with real agents, tools, gates and runners and a scripted fake LLM
(no API call, no cost, no network). The real-data test runs only when the M5 files are in
data/raw/ (never in the repository)."""

from __future__ import annotations

import json
import socket
from pathlib import Path

import pytest

from src.flows import gates, manifest
from src.flows import retailai_flow as rf
from src.ml import models
from src.tools import data_tools as dt
from tests.conftest import ITEMS, link_without_copy, write_scope_file
from tests.fake_llm import fake_llm
from tests.integration.test_data_analyst_crew import happy_script as crew1_script
from tests.integration.test_data_scientist_crew import happy_script as crew2_script

REAL_RAW = Path("data/raw")
REAL_FILES = ["calendar.csv", "sales_train_evaluation.csv", "sell_prices.csv"]
RUN_ID = "e2e-flow"
CAPS = {"max_calls": 40, "max_tokens": 150_000}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    real_connect = socket.socket.connect

    def guarded(sock, address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"Network access attempted in a test: {address}")
        return real_connect(sock, address, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded)


def run_flow(raw: Path, scope: Path, runs: Path):
    run_dir = runs / RUN_ID
    llm = fake_llm(crew1_script(run_dir) + crew2_script(run_dir))
    result = rf.run_flow(llm, raw, scope, runs, RUN_ID, **CAPS)
    return result, run_dir, llm


def check_flow(result, run_dir: Path, llm, scope_path: Path) -> None:
    assert result.status == "COMPLETED", (result.failed_stage, result.errors)
    assert llm.responses == [] and len(llm.calls) == 15
    data = json.loads((run_dir / rf.REPORT_FILE).read_text(encoding="utf-8"))
    assert data["report_state"] == "final" and data["warnings"] == [] and data["errors"] == []
    assert [g["status"] for g in data["gates"].values()] == ["pass", "pass", "pass"]
    assert len(data["gates"]["gate2"]["checks"]) == 14
    assert data["budget"]["calls_used"] == 15

    # The gates pass again when re-run on the finished folder, from the files alone.
    from src.data.scope import load_scope

    digests = gates.crew1_digests(run_dir)
    scope = load_scope(scope_path)
    assert gates.gate1(run_dir, scope).passed and gates.gate2(run_dir, scope, digests).passed

    # No data rows reach the LLM (T-04).
    prompts = json.dumps(llm.calls, default=str)
    lines = (run_dir / dt.CLEAN_DATA).read_text(encoding="utf-8").splitlines()
    assert not any(line in prompts for line in lines[:200])
    features = (run_dir / "features.csv").read_text(encoding="utf-8").splitlines()
    assert not any(line in prompts for line in features[1:200])

    made = manifest.read_manifest(run_dir)
    assert made["run_id"] == RUN_ID and made["seeds"]["models"] == models.SEED
    assert (run_dir / "flow.log").stat().st_size > 0


def test_flow_end_to_end_on_synthetic_data(m5_raw_dir: Path, tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        models,
        "GRIDS",
        {
            models.RIDGE: {"alpha": [1.0, 100.0]},
            models.RANDOM_FOREST: {
                "n_estimators": [10],
                "max_depth": [3, 6],
                "min_samples_leaf": [5],
            },
        },
    )
    scope = write_scope_file(tmp_path / "scope.json", ITEMS)
    result, run_dir, llm = run_flow(m5_raw_dir, scope, tmp_path / "runs")
    check_flow(result, run_dir, llm, scope)


@pytest.mark.skipif(
    not all((REAL_RAW / f).is_file() for f in REAL_FILES),
    reason="M5 files not in data/raw/ (download them from Kaggle, see README)",
)
def test_flow_end_to_end_on_real_data(tmp_path: Path):
    scope = Path("config/data_scope.json")
    result, run_dir, llm = run_flow(REAL_RAW, scope, tmp_path / "runs")
    check_flow(result, run_dir, llm, scope)
    metrics = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["selected_model"] == "ridge" and metrics["n_items"] == 20
    assert round(metrics["test"]["overall"]["mae"], 4) == 1.3496  # same as the real runs
    log = json.loads((run_dir / dt.CLEANING_LOG).read_text(encoding="utf-8"))
    assert (log["rows_in"], log["rows_out"]) == (38_820, 31_278)
    made = manifest.read_manifest(run_dir)
    assert len(made["dataset"]["files"]) == 3 and made["scope"]["n_items"] == 20


# ---------------------------------------------------------------------------------------------
# Reproducibility (M-20). Two Flow runs on the same inputs and seed must give identical
# DETERMINISTIC artifacts: the data, the features, the models' numbers, the metrics and both
# forecasts. Only run-specific metadata may differ: the run id, and the run id inside
# `model_version`. The LLM-written narrative (the summary and the interpretation in the report
# and the model card) is NOT reproducible in general: a real model words it differently each
# time, and only the numbers inside it are checked against the facts. The second run therefore
# uses a different, valid narrative on purpose, to show that it is the only thing that changes.
# ---------------------------------------------------------------------------------------------

import re

import joblib
import numpy as np
import pandas as pd

from src.ml import reports
from tests.fake_llm import action

DETERMINISTIC_FILES = [
    "clean_data.csv",
    "cleaning_log.json",
    "quality_report.json",
    "dataset_contract.json",
    "contract_check.json",
    "contract_recheck.json",
    "eda_summary.json",
    "eda_report.html",
    "features.csv",
]
NARRATIVE_SECTIONS = (r"## 1\. Summary.*?(?=\n## 2\.)", r"## 6\. Interpretation.*?(?=\n## 7\.)")
SMALL_GRIDS = {
    models.RIDGE: {"alpha": [1.0, 100.0]},
    models.RANDOM_FOREST: {"n_estimators": [10], "max_depth": [3, 6], "min_samples_leaf": [5]},
}


def alternative_narrative(run_dir: Path):
    """Agent 6's answer in different (but valid) words: the template minus its last bullet."""

    def respond(_messages):
        metrics = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))
        narrative = reports.template_narrative(metrics)
        bullets = narrative.interpretation.splitlines()[:-1]
        return action(
            "save_evaluation_narrative",
            summary=narrative.summary,
            interpretation="\n".join(bullets),
        )

    return respond


def flow_with_narrative(raw: Path, scope: Path, runs: Path, run_id: str, alternative: bool):
    run_dir = runs / run_id
    second = crew2_script(run_dir)
    if alternative:
        second[5] = alternative_narrative(run_dir)
    llm = fake_llm(crew1_script(run_dir) + second)
    result = rf.run_flow(llm, raw, scope, runs, run_id, **CAPS)
    assert result.status == "COMPLETED", (result.failed_stage, result.errors)
    return run_dir


def without_run_id(value, run_id: str):
    """The same structure with the run id replaced everywhere (run-specific metadata only)."""
    if isinstance(value, str):
        return value.replace(run_id, "<run>")
    if isinstance(value, list):
        return [without_run_id(v, run_id) for v in value]
    if isinstance(value, dict):
        return {k: without_run_id(v, run_id) for k, v in value.items()}
    return value


def python_rendered(text: str, run_id: str) -> str:
    """A report without its LLM-written sections and without the run id."""
    for pattern in NARRATIVE_SECTIONS:
        text = re.sub(pattern, "<narrative>", text, flags=re.DOTALL)
    return text.replace(run_id, "<run>")


def assert_deterministic_artifacts_identical(a: Path, b: Path) -> None:
    for name in DETERMINISTIC_FILES:
        assert (a / name).read_bytes() == (b / name).read_bytes(), f"{name} differs between runs"
    metrics_a = json.loads((a / "metrics.json").read_text(encoding="utf-8"))
    metrics_b = json.loads((b / "metrics.json").read_text(encoding="utf-8"))
    assert metrics_a["run_id"] == a.name and metrics_b["run_id"] == b.name
    assert without_run_id(metrics_a, a.name) == without_run_id(metrics_b, b.name)  # every number
    for name in ("test_forecast.csv", "forecast.csv"):
        table_a, table_b = pd.read_csv(a / name), pd.read_csv(b / name)
        assert (table_a["run_id"] == a.name).all() and (table_b["run_id"] == b.name).all()
        if "model_version" in table_a:
            assert without_run_id(table_a["model_version"].tolist(), a.name) == without_run_id(
                table_b["model_version"].tolist(), b.name
            )
        run_specific = ["run_id", "model_version"]
        pd.testing.assert_frame_equal(
            table_a.drop(columns=run_specific, errors="ignore"),
            table_b.drop(columns=run_specific, errors="ignore"),
            check_exact=True,
        )
    bundle_a, bundle_b = joblib.load(a / "model.joblib"), joblib.load(b / "model.joblib")
    for variant in ("ridge", "random_forest"):
        est_a = bundle_a["variants"][variant]["pipeline"].steps[-1][1]
        est_b = bundle_b["variants"][variant]["pipeline"].steps[-1][1]
        attribute = "coef_" if variant == "ridge" else "feature_importances_"
        assert np.array_equal(getattr(est_a, attribute), getattr(est_b, attribute))
    for name in ("evaluation_report.md", "model_card.md"):
        assert python_rendered((a / name).read_text(encoding="utf-8"), a.name) == python_rendered(
            (b / name).read_text(encoding="utf-8"), b.name
        ), f"the Python-rendered part of {name} differs"
    manifest_a, manifest_b = manifest.read_manifest(a), manifest.read_manifest(b)
    for key in ("created_at", "run_id"):
        manifest_a.pop(key), manifest_b.pop(key)
    assert manifest_a == manifest_b  # versions, seeds, fingerprints, windows, grids, caps


def check_reproducibility(raw: Path, scope: Path, runs: Path) -> None:
    first = flow_with_narrative(raw, scope, runs, "repro-a", alternative=False)
    second = flow_with_narrative(raw, scope, runs, "repro-b", alternative=True)
    assert_deterministic_artifacts_identical(first, second)
    # The narrative is the one thing that differs, and it is LLM-written text, not a result.
    text_a = (first / "evaluation_report.md").read_text(encoding="utf-8")
    text_b = (second / "evaluation_report.md").read_text(encoding="utf-8")
    assert text_a != text_b.replace("repro-b", "repro-a")
    assert reports.AGENT_MARKER in text_a and reports.AGENT_MARKER in text_b


def test_deterministic_artifacts_are_reproducible_on_synthetic_data(
    m5_raw_dir: Path, tmp_path: Path, monkeypatch
):
    monkeypatch.setattr(models, "GRIDS", SMALL_GRIDS)
    scope = write_scope_file(tmp_path / "scope.json", ITEMS)
    check_reproducibility(m5_raw_dir, scope, tmp_path / "runs")


@pytest.mark.skipif(
    not all((REAL_RAW / f).is_file() for f in REAL_FILES),
    reason="M5 files not in data/raw/ (download them from Kaggle, see README)",
)
def test_deterministic_artifacts_are_reproducible_on_real_data(tmp_path: Path):
    check_reproducibility(REAL_RAW, Path("config/data_scope.json"), tmp_path / "runs")


def test_a_changed_input_is_detected_by_the_reproducibility_comparison(
    m5_raw_dir: Path, tmp_path: Path, monkeypatch
):
    """The comparison is not vacuous: different data gives different deterministic artifacts."""
    monkeypatch.setattr(models, "GRIDS", SMALL_GRIDS)
    scope = write_scope_file(tmp_path / "scope.json", ITEMS)
    runs = tmp_path / "runs"
    first = flow_with_narrative(m5_raw_dir, scope, runs, "repro-a", alternative=False)
    sales = pd.read_csv(m5_raw_dir / "sales_train_evaluation.csv")
    sales.loc[0, "d_100"] += 7
    sales.to_csv(m5_raw_dir / "sales_train_evaluation.csv", index=False)
    second = flow_with_narrative(m5_raw_dir, scope, runs, "repro-b", alternative=False)
    with pytest.raises(AssertionError):
        assert_deterministic_artifacts_identical(first, second)


# ---------------------------------------------------------------------------------------------
# Failure: an ingestion failure makes zero LLM calls, also on the real data (M-19).
# ---------------------------------------------------------------------------------------------


@pytest.mark.skipif(
    not all((REAL_RAW / f).is_file() for f in REAL_FILES),
    reason="M5 files not in data/raw/ (download them from Kaggle, see README)",
)
def test_an_ingestion_failure_on_the_real_data_makes_zero_llm_calls(tmp_path: Path):
    raw = tmp_path / "raw"
    raw.mkdir()
    for name in ("sales_train_evaluation.csv", "sell_prices.csv"):
        link_without_copy(raw / name, (REAL_RAW / name).resolve())  # the data is not copied
    calendar = pd.read_csv(REAL_RAW / "calendar.csv")
    calendar.drop(index=[400]).to_csv(raw / "calendar.csv", index=False)  # a missing day
    runs = tmp_path / "runs"
    llm = fake_llm(crew1_script(runs / RUN_ID) + crew2_script(runs / RUN_ID))
    result = rf.run_flow(llm, raw, Path("config/data_scope.json"), runs, RUN_ID, **CAPS)
    run_dir = runs / RUN_ID
    assert result.status == "FAILED" and result.failed_stage == "ingestion"
    assert llm.calls == [] and len(llm.responses) == 15  # not one scripted step was used
    data = json.loads((run_dir / rf.REPORT_FILE).read_text(encoding="utf-8"))
    assert data["budget"]["calls_used"] == 0 and data["gates"]["ingestion"]["status"] == "fail"
    made = manifest.read_manifest(run_dir)  # the manifest survives the failure
    assert made["scope"]["n_items"] == 20 and len(made["dataset"]["files"]) == 3
    assert sorted(p.name for p in run_dir.iterdir()) == [
        "flow.log",
        "flow_report.json",
        "run_manifest.json",
    ]  # no crew output of any kind
