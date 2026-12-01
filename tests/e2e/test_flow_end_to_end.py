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
from tests.conftest import ITEMS, write_scope_file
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
