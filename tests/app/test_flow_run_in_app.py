"""The screens read a run folder written by the Flow (a Flow run has extra files)."""

from __future__ import annotations

from pathlib import Path

import pytest

from app import common
from src.flows import retailai_flow as rf
from src.ml import models
from tests.app.test_streamlit_app import start
from tests.conftest import ITEMS, write_scope_file
from tests.fake_llm import fake_llm
from tests.integration.test_data_analyst_crew import happy_script as crew1_script
from tests.integration.test_data_scientist_crew import happy_script as crew2_script

PIPELINE = "views/pipeline.py"  # the run record moved here from Home (redesign E-1)

RUN_ID = "20261201-130000-flow01"
PAGES = [
    "views/home.py",
    "views/data_quality.py",
    "views/eda.py",
    "views/insights.py",
    "views/forecast.py",
    "views/model_evaluation.py",
    "views/pipeline.py",
]


@pytest.fixture
def flow_run(m5_raw_dir: Path, tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setattr(
        models,
        "GRIDS",
        {
            models.RIDGE: {"alpha": [1.0, 100.0]},
            models.RANDOM_FOREST: {"n_estimators": [10], "max_depth": [3], "min_samples_leaf": [5]},
        },
    )
    scope = write_scope_file(tmp_path / "scope.json", ITEMS)
    runs = tmp_path / "runs"
    run_dir = runs / RUN_ID
    llm = fake_llm(crew1_script(run_dir) + crew2_script(run_dir))
    result = rf.run_flow(llm, m5_raw_dir, scope, runs, RUN_ID, max_calls=100, max_tokens=10**6)
    assert result.status == "COMPLETED"
    monkeypatch.setenv(common.RUNS_DIR_ENV, str(runs))
    return run_dir


@pytest.mark.parametrize("page", PAGES)
def test_every_page_loads_a_flow_run_without_an_exception(flow_run, page):
    at = start(page)
    assert not at.exception, [e.value for e in at.exception]


def test_the_flow_run_is_listed_as_completed(flow_run):
    from src.repositories import run_artifacts as ra

    runs = ra.list_runs(flow_run.parent)
    assert [(r.run_id, r.status) for r in runs] == [(RUN_ID, "completed")]
    loaded = ra.load_run(RUN_ID, flow_run.parent)
    assert loaded.missing == []  # all eight Crew 1 files
    for name in ra.CREW2_FILES:
        assert (flow_run / name).is_file()


def test_the_screens_never_open_the_crew2_data_files(flow_run):
    from src.repositories import run_artifacts as ra

    loaded = ra.load_run(RUN_ID, flow_run.parent)
    for name in ("clean_data.csv", "features.csv", "model.joblib"):
        with pytest.raises(ValueError):
            loaded.text(name)


def test_pipeline_page_shows_both_crews_and_the_total_of_a_real_flow_report(flow_run):
    at = start(PIPELINE)
    assert not at.exception
    banners = [s.value for s in at.success]
    assert "Crew 1 status: **completed**" in banners
    assert "Crew 2 status: **completed**" in banners
    values = {m.label: m.value for m in at.metric}
    assert values["Reports written by"] == "Model Evaluator agent"
    assert values["Total LLM calls"].endswith("/ 100")
    assert "not recorded" not in " ".join(str(v) for v in values.values())
    assert not [w.value for w in at.warning if "disagree" in w.value or "differs" in w.value]
