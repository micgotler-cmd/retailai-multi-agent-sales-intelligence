"""Shared header and validation badge on every page, and the UI components (redesign E-2, E-3).

The badge comes from RunArtifacts.review() only; each state has an icon and a word (never
color alone); the reason shown on hover passes the saved-text filter.
"""

from __future__ import annotations

import json

import pytest

from app import ui
from src.repositories import run_artifacts as ra
from tests.app.test_flow_run_in_app import PAGES
from tests.app.test_run_review import CASES, flow, prepare
from tests.app.test_streamlit_app import start

DATA_PAGE = "views/data_quality.py"


def badges(at) -> list:
    return [m for m in at.markdown if "-badge[" in m.value]


def expected(state: str) -> str:
    style = ui.REVIEW_BADGES[state]
    return f":{style.color}-badge[{style.icon} {style.label}]"


# ------------------------------------------------------------------ every state


@pytest.mark.parametrize(
    ("name", "report", "crew2_status", "state"), CASES, ids=[c[0] for c in CASES]
)
def test_the_badge_shows_the_review_state(crew2_run, name, report, crew2_status, state):
    review = prepare(crew2_run, report, crew2_status).review()
    assert review.state == state
    shown = badges(start(DATA_PAGE))
    assert [b.value for b in shown] == [expected(state)]
    assert shown[0].proto.help == ui.common.plain_markdown(review.message)


# ------------------------------------------------------------------ every page


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize(
    ("report", "state"),
    [(flow("COMPLETED"), ra.VALIDATED), (flow("FAILED", failed_stage="gate2"), ra.FAILED)],
    ids=["validated", "failed"],
)
def test_every_page_has_the_header_and_one_badge(crew2_run, page, report, state):
    prepare(crew2_run, report, "completed")
    at = start(page)
    assert [b.value for b in badges(at)] == [expected(state)]
    header = at.caption[0].value
    assert header.startswith("Westside Market (CA_1) · Run ") and crew2_run.name in header


def test_the_header_shows_the_run_time_from_the_run_id():
    assert ui.run_time("20261201-134501-fbe260") == "2026-12-01 13:45 UTC"
    assert ui.run_time("test-run") == "test-run"  # an id without a time is shown as it is
    assert ui.run_time("20261399-999999-xxxxxx") == "20261399-999999-xxxxxx"  # not a date


@pytest.mark.parametrize("page", PAGES)
def test_without_a_run_the_page_says_so_once_and_shows_no_badge(tmp_path, monkeypatch, page):
    monkeypatch.setenv(ui.common.RUNS_DIR_ENV, str(tmp_path / "none"))
    at = start(page)
    assert sum("No pipeline run found yet" in i.value for i in at.info) == 1
    assert not badges(at)


def test_a_hostile_failure_reason_is_filtered_in_the_badge_help(crew2_run):
    stage = "gate2 [click](http://evil.example) ![x](http://evil.example/p.png)"
    prepare(crew2_run, flow("FAILED", failed_stage=stage), "completed")
    help_text = badges(start(DATA_PAGE))[0].proto.help
    assert "](" not in help_text and "![" not in help_text  # no link or image can form
    assert help_text.startswith("The Flow ended FAILED at stage gate2")


def test_an_unreadable_flow_report_gives_a_word_not_an_error(crew2_run):
    prepare(crew2_run, "{oops", "completed")
    at = start(DATA_PAGE)
    assert not at.exception and [b.value for b in badges(at)] == [expected(ra.UNVALIDATED)]


# ------------------------------------------------------------------ components


def test_every_review_state_has_an_icon_and_a_word():
    states = {ra.VALIDATED, ra.VALIDATED_WITH_WARNINGS, ra.UNVALIDATED, ra.INCOMPLETE, ra.FAILED}
    assert set(ui.REVIEW_BADGES) == states
    for style in [*ui.REVIEW_BADGES.values(), ui.UNKNOWN_BADGE]:
        assert style.icon.startswith(":material/") and len(style.label.split()) >= 1
    labels = [s.label for s in ui.REVIEW_BADGES.values()]
    assert len(set(labels)) == len(labels)  # states never share a word


def test_provenance_labels_are_fixed_and_unknown_kinds_are_refused():
    assert ui.provenance("forecast") == "Forecast (model prediction)"
    assert "hypothetical" in ui.provenance("simulation")
    with pytest.raises(ValueError, match="Unknown provenance"):
        ui.provenance("guess")


def test_kpi_tile_and_empty_state_render():
    from streamlit.testing.v1 import AppTest

    def app():
        from app import ui

        ui.kpi_tile("Predicted units, 28 days", "953.6", "forecast", source="forecast.csv")
        ui.empty_state("missing", "forecast")
        ui.empty_state("failed", "The forecast")

    at = AppTest.from_function(app)
    at.run()
    assert not at.exception
    tile = at.metric[0]
    assert tile.value == "953.6" and tile.proto.help == "Forecast (model prediction) · forecast.csv"
    assert at.info[0].value == "This run has no forecast."
    assert at.error[0].value == "The forecast is not shown because this run failed validation."


def test_unknown_empty_state_is_refused():
    with pytest.raises(ValueError, match="Unknown empty state"):
        ui.empty_state("vanished", "x")


def test_the_theme_uses_the_validated_chart_blue():
    import tomllib
    from pathlib import Path

    from app import charts

    config = tomllib.loads(Path(".streamlit/config.toml").read_text(encoding="utf-8"))
    assert config["theme"]["primaryColor"] == charts.COLORS["light"]["series"]
    assert config["browser"]["gatherUsageStats"] is False  # unchanged
    assert json.dumps(config["server"]["address"]) == '"localhost"'  # unchanged
