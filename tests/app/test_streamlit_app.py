"""Smoke tests of the Streamlit app with fixture run folders (P-13, testing-strategy.md).

Each page must load without an exception, with runs and without any run.
AppTest runs the scripts in this process: no browser, no network, no LLM.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from app import common
from src.repositories import run_artifacts as ra

PIPELINE = "views/pipeline.py"  # the run record moved here from Home (redesign E-1)

APP = str(Path(__file__).resolve().parents[2] / "app" / "streamlit_app.py")
PAGES = ["views/home.py", "views/data_quality.py", "views/eda.py", "views/insights.py"]
DONE = "20261124-164623-7d1d1d"
OLDER = "20261123-182519-44fd68"
FAILED = "20261125-080000-bbbbbb"


def write_run(runs: Path, run_id: str, report: dict | None, files=ra.CREW1_FILES) -> None:
    path = runs / run_id
    path.mkdir(parents=True)
    for name in files:
        (path / name).write_text("{}" if name.endswith(".json") else "x", encoding="utf-8")
    if report is not None:
        report = {**report, "run_id": run_id}  # a report speaks only for its own run
        (path / ra.REPORT_FILE).write_text(json.dumps(report), encoding="utf-8")


def report(status="completed", source="agent", problems=(), reason=None) -> dict:
    return {
        "run_id": "x",
        "status": status,
        "insights_source": source,
        "fallback_reason": reason,
        "problems": list(problems),
        "llm_budget": {"calls": 10, "max_calls": 100, "tokens": 44069, "max_tokens": 200000},
    }


@pytest.fixture
def runs(tmp_path: Path, monkeypatch) -> Path:
    runs = tmp_path / "runs"
    write_run(runs, DONE, report())
    write_run(runs, OLDER, report(source="template", reason="Agent 3 did not call save_insights"))
    write_run(
        runs, FAILED, report("failed", "none", ["Crew error: boom"]), files=ra.CREW1_FILES[:1]
    )
    monkeypatch.setenv(common.RUNS_DIR_ENV, str(runs))
    return runs


def start(page: str | None = None) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    if page:
        at.switch_page(page)
        at.run()
    assert not at.exception, [e.message for e in at.exception]
    return at


def text(at: AppTest) -> str:
    parts = [m.value for m in at.markdown] + [e.value for e in at.info] + [e.body for e in at.error]
    parts += (
        [e.value for e in at.success] + [e.value for e in at.warning] + [c.value for c in at.code]
    )
    parts += [str(m.value) for m in at.metric] + [m.label for m in at.metric]
    return "\n".join(str(p) for p in parts)


def files_table(at: AppTest):
    """The first file list on Home (the Crew 1 outputs)."""
    return next(d.value for d in at.dataframe if "File" in d.value.columns)


# ----------------------------------------------------------- with fixture runs


@pytest.mark.parametrize("page", PAGES)
def test_every_page_loads(runs, page):
    start(page)


def test_run_picker_defaults_to_the_newest_completed_run(runs):
    at = start()
    picker = at.sidebar.selectbox[0]
    assert picker.value == DONE  # the newer FAILED run is listed but not the default
    assert picker.options[0].startswith("2026-11-25 08:00 UTC · failed")
    assert len(picker.options) == 3


def test_pipeline_page_shows_status_usage_and_outputs(runs):
    at = start(PIPELINE)
    shown = text(at)
    assert "Crew 1 status: **completed**" in shown
    assert "Business Analyst agent" in shown
    assert "10 / 100" in shown and "44,069 / 200,000" in shown
    files = files_table(at)
    assert list(files["File"]) == list(ra.CREW1_FILES) and files["Present"].all()


def test_pipeline_page_shows_fallback_and_problems_of_another_run(runs):
    at = start(PIPELINE)
    at.sidebar.selectbox[0].set_value(OLDER).run()
    assert not at.exception
    shown = text(at)
    assert "Template (fallback)" in shown
    assert "Fallback reason: Agent 3 did not call save_insights" in shown


def test_pipeline_page_marks_a_failed_run_and_missing_files(runs):
    at = start(PIPELINE)
    at.sidebar.selectbox[0].set_value(FAILED).run()
    assert not at.exception
    assert any("failed" in e.body for e in at.error)
    assert "Problems recorded (1)" in [e.label for e in at.expander]
    files = files_table(at)
    assert files["Present"].sum() == 1


def test_run_without_report_shows_a_message(runs):
    write_run(runs, "20261126-000000-cccccc", None, files=())
    at = start()
    at.sidebar.selectbox[0].set_value("20261126-000000-cccccc").run()
    assert not at.exception
    assert any("no crew1_report.json" in w.value for w in at.warning)


# ------------------------------------------------------------------- no runs


@pytest.mark.parametrize("page", PAGES)
def test_pages_without_any_run_show_the_run_command(tmp_path, monkeypatch, page):
    monkeypatch.setenv(common.RUNS_DIR_ENV, str(tmp_path / "no-runs-yet"))
    at = start(page)
    assert any("No pipeline run found yet" in i.value for i in at.info)
    assert any(common.RUN_COMMAND in c.value for c in at.code)


# --------------------------------------------------------------- app settings


def test_streamlit_usage_statistics_are_off():
    import tomllib

    config = tomllib.loads(Path(".streamlit/config.toml").read_text(encoding="utf-8"))
    assert config["browser"]["gatherUsageStats"] is False
    assert config["server"]["address"] == "localhost"


def test_chosen_run_is_kept_when_changing_page(runs):
    """AppTest drops sidebar widgets from its element tree after a rerun under
    st.navigation (the app itself keeps them), so the page content is checked."""
    at = start()
    at.sidebar.selectbox[0].set_value(OLDER).run()
    at.switch_page("views/insights.py")
    at.run()
    assert not at.exception
    assert any("Fallback insights" in w.value for w in at.warning)  # OLDER is a fallback run


def test_overview_shows_the_scope_the_run_at_a_glance_and_where_to_look(runs):
    """Redesign E-1: Home is a short business overview; the run record is one link away."""
    at = start()
    shown = text(at)
    assert "CA_1" in shown and "28 days" in shown  # the data scope stays on the overview
    assert [h.value for h in at.header] == ["This run at a glance", "Where to look", "Data scope"]
    assert "Crew 1 status: **completed**" in shown  # one line per crew, from the same view
    assert "10 / 100" not in shown  # LLM usage is on Pipeline & architecture, not here
    links = [e.proto.label for e in at.get("page_link")]
    assert links == [
        "Forecast",
        "Business Insights",
        "Model Evaluation",
        "Data Quality",
        "Pipeline & architecture",
    ]


def test_navigation_has_three_sections_and_keeps_the_page_addresses():
    from pathlib import Path

    source = Path("app/streamlit_app.py").read_text(encoding="utf-8")
    sections = ['"Business"', '"Analysis & trust"', '"Operations"']
    assert all(s in source for s in sections)
    assert source.index(sections[0]) < source.index(sections[1]) < source.index(sections[2])
    assert "url_path" not in source  # addresses stay the file names (deep links unchanged)
