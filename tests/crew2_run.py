"""A complete run folder for the app and repository tests: the real Crew 1 and Crew 2 tools on
synthetic M5-shaped data, with the deterministic template reports. No LLM, no network, never real
M5 rows (T-04)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.conftest import ITEMS, write_scope_file, write_synthetic_m5

RUN_ID = "20261201-120000-eval01"


def build_run(base: Path, run_id: str = RUN_ID) -> Path:
    """Build `<base>/runs/<run_id>/` with every Crew 1 and Crew 2 output and return it."""
    from src.ml import models
    from src.tools import data_tools as dt
    from src.tools import ml_tools as mt

    raw = write_synthetic_m5(base / "raw")
    scope = write_scope_file(base / "scope.json", ITEMS)
    run_dir = base / "runs" / run_id
    run_dir.mkdir(parents=True)
    paths = dt.RunPaths(raw, scope, run_dir)
    small = {
        models.RIDGE: {"alpha": [1.0, 100.0]},
        models.RANDOM_FOREST: {"n_estimators": [10], "max_depth": [3], "min_samples_leaf": [5]},
    }
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(models, "GRIDS", small)
        for tool in (
            dt.ValidateRawDataTool,
            dt.BuildCleanDataTool,
            dt.RunEdaTool,
            dt.WriteContractTool,
        ):
            tool(paths=paths).run()
        (run_dir / "insights.md").write_text("# Insights\n", encoding="utf-8")
        report = {"run_id": run_id, "status": "completed", "insights_source": "template"}
        (run_dir / "crew1_report.json").write_text(json.dumps(report), encoding="utf-8")
        mt.BuildFeaturesTool(paths=paths).run()
        mt.TrainModelsTool(paths=paths).run()
        mt.write_template_reports(paths, "test")
    return run_dir
