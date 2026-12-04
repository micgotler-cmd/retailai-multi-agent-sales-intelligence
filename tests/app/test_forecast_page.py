"""The Forecast page (P-13 step 2): smoke, functional and security tests on a complete run built
by the real tools, plus failed, bad and missing artifacts."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
import streamlit

from app import charts
from src.repositories import run_artifacts as ra
from tests.app.test_model_evaluation_page import chart_frames, edit_metrics, metrics_of, shown
from tests.app.test_streamlit_app import start

PIPELINE = "views/pipeline.py"
SERIES_COLUMNS = {"start", "period", "series", "units"}  # tables.forecast_series, predictions only


def detail(at) -> pd.DataFrame:
    """The detailed forecast table (every product and day), not the chart's own table view."""
    return next(d.value for d in at.dataframe if {"Product ID", "Date"} <= set(d.value.columns))


# the run record moved here from Home (redesign E-1)

PAGE = "views/forecast.py"


def forecast_of(run_dir: Path) -> pd.DataFrame:
    return pd.read_csv(run_dir / "forecast.csv", parse_dates=["forecast_date"])


def flow_report(run_dir: Path, status="COMPLETED", gate2="pass", **extra) -> None:
    report = {
        "run_id": run_dir.name,
        "status": status,
        "gates": {"ingestion": {"status": "pass"}, "gate2": {"status": gate2}},
    } | extra
    (run_dir / ra.FLOW_REPORT_FILE).write_text(json.dumps(report), encoding="utf-8")


def metric(at, label: str) -> str:
    return next(m.value for m in at.metric if m.label == label)


@pytest.fixture
def drawn(monkeypatch) -> list[tuple[pd.DataFrame, pd.DataFrame]]:
    """What the history-and-forecast picture is drawn from."""
    captured: list = []
    real = charts.history_and_forecast

    def spy(history, forecast, theme=None):
        captured.append((history.copy(), forecast.copy()))
        return real(history, forecast, theme)

    monkeypatch.setattr(charts, "history_and_forecast", spy)
    return captured


@pytest.fixture
def offered(monkeypatch) -> list[dict]:
    """The arguments of every download button the page creates."""
    captured: list[dict] = []
    real = streamlit.download_button

    def spy(label, **kwargs):
        captured.append({"label": label, **kwargs})
        return real(label, **kwargs)

    monkeypatch.setattr(streamlit, "download_button", spy)
    return captured


# ------------------------------------------------------------------------- smoke and header


def test_the_page_loads_with_header_picture_forecast_chart_table_and_download(crew2_run):
    at = start(PAGE)
    assert [t.value for t in at.title] == ["Forecast"]
    assert len(at.get("image")) == 1 and len(chart_frames(at)) == 1
    assert len(at.get("download_button")) == 1 and not at.error


def test_the_header_names_the_run_model_version_and_the_28_day_horizon(crew2_run):
    captions = start(PAGE).caption
    assert captions[0].value.startswith("Westside Market (CA_1) · Run ")  # shared header
    caption = captions[1].value  # the page's own header line
    metrics, forecast = metrics_of(crew2_run), forecast_of(crew2_run)
    first, last = forecast["forecast_date"].min(), forecast["forecast_date"].max()
    assert crew2_run.name in caption and metrics["refit"]["model_version"] in caption
    assert f"28 days, {first:%d %b %Y} to {last:%d %b %Y}" in caption
    assert (last - first).days == 27 and "days 201 to 228" in caption  # d_201 .. d_228 here


def test_the_page_says_the_future_forecast_has_no_accuracy_score(crew2_run):
    text = shown(start(PAGE))
    assert "no accuracy score" in text and "was not evaluated" in text
    assert "earlier test window" in text


def test_the_headline_numbers_are_sums_of_forecast_csv(crew2_run):
    at = start(PAGE)
    forecast = forecast_of(crew2_run)
    daily = forecast.groupby("forecast_date")["predicted_units"].sum()
    assert (
        metric(at, "Products shown")
        == f"{forecast['item_id'].nunique()} of {forecast['item_id'].nunique()}"
    )
    assert metric(at, "Predicted units, 28 days") == f"{forecast['predicted_units'].sum():,.1f}"
    assert metric(at, "Predicted units per day (average)") == f"{daily.mean():,.1f}"


# ---------------------------------------------------------------------- history and forecast


def test_the_picture_joins_84_days_of_sales_with_the_28_forecast_days(crew2_run, drawn):
    start(PAGE)
    history, future = drawn[-1]
    forecast = forecast_of(crew2_run)
    clean = pd.read_csv(crew2_run / "clean_data.csv", parse_dates=["date"])
    assert len(history) == 84 and len(future) == 28
    assert history["date"].max() == forecast["forecast_date"].min() - pd.Timedelta(days=1)
    assert history["date"].max() == clean["date"].max()  # the periods meet and never overlap
    expected = clean[clean["date"] >= history["date"].min()].groupby("date")["units_sold"].sum()
    assert history["units"].tolist() == pytest.approx(expected.tolist())
    assert future["units"].tolist() == pytest.approx(
        forecast.groupby("forecast_date")["predicted_units"].sum().tolist()
    )


def test_actual_sales_never_reach_an_interactive_chart_a_table_or_the_download(crew2_run, offered):
    at = start(PAGE)
    assert len(at.get("image")) == 1
    for frame in chart_frames(at):
        assert set(frame.columns) <= SERIES_COLUMNS and len(frame) == 28  # the forecast only
    first = forecast_of(crew2_run)["forecast_date"].min()
    for frame in chart_frames(at):
        assert pd.to_datetime(frame["start"]).min() >= first
    for table in (d.value for d in at.dataframe):
        columns = " ".join(map(str, table.columns)).lower()
        assert "actual" not in columns and "units_sold" not in columns and "history" not in columns
        if "Date" in table.columns:
            assert pd.to_datetime(table["Date"]).min() >= first
    assert len(offered) == 1 and b"units_sold" not in offered[0]["data"]
    for level in ("Per week", "28-day total"):
        at.button_group[0].set_value(level).run()
        for frame in chart_frames(at):
            assert not {"units_sold", "Actual", "actual", "history"} & set(frame.columns)
    at.button_group[0].set_value("Per day").run()
    at.toggle[0].set_value(True).run()  # one line per product: still predictions only
    for frame in chart_frames(at):
        assert set(frame.columns) <= SERIES_COLUMNS
        assert pd.to_datetime(frame["start"]).min() >= first


def test_the_page_states_local_use_and_no_data_protection_guarantee(crew2_run):
    text = shown(start(PAGE))
    assert "Local project use only (T-04, D-27)" in text
    assert (
        "no table, no data view and no download" in text
        and "not a data-protection guarantee" in text
    )


def test_without_clean_data_the_history_says_so_and_the_forecast_remains(crew2_run):
    (crew2_run / "clean_data.csv").unlink()
    at = start(PAGE)
    assert "The sales history cannot be shown for this run" in shown(at)
    assert not at.get("image") and len(chart_frames(at)) == 1 and at.get("download_button")


# ---------------------------------------------------------------------- daily and 28-day views


def test_the_daily_view_charts_the_summed_predictions(crew2_run):
    at = start(PAGE)
    frame = chart_frames(at)[0].sort_values("start")
    assert set(frame["series"]) == {"All chosen products"}
    expected = forecast_of(crew2_run).groupby("forecast_date")["predicted_units"].sum()
    assert frame["units"].tolist() == pytest.approx(expected.tolist())


def test_the_total_view_shows_a_total_per_product(crew2_run):
    at = start(PAGE)
    at.button_group[0].set_value("28-day total").run()
    assert not at.exception
    forecast = forecast_of(crew2_run)
    totals = forecast.groupby("item_id")["predicted_units"].sum()
    frame = chart_frames(at)[0].set_index("Product")
    assert frame["28-day total"].to_dict() == pytest.approx(totals.to_dict())
    table = next(d.value for d in at.dataframe if "28-day total" in d.value.columns)
    assert table["28-day total"].is_monotonic_decreasing and len(table) == len(totals)


def test_the_detailed_table_lists_every_chosen_product_and_day(crew2_run):
    at = start(PAGE)
    table = detail(at)
    forecast = forecast_of(crew2_run)
    assert len(table) == len(forecast)
    assert table["Predicted units"].sum() == pytest.approx(forecast["predicted_units"].sum())


# -------------------------------------------------------------------------------- filters


def test_the_filters_offer_what_the_products_support(crew2_run):
    at = start(PAGE)
    assert [m.label for m in at.multiselect] == [
        "Category",
        "Department",
        "Demand group",
        "Products",
    ]
    assert at.multiselect[0].options == ["Food (FOODS)", "Hobbies (HOBBIES)"]
    assert at.multiselect[1].options == ["Breakfast (FOODS_1)", "Arts & crafts (HOBBIES_1)"]


def test_a_category_filter_narrows_departments_products_table_totals_and_picture(crew2_run, drawn):
    at = start(PAGE)
    at.multiselect[0].set_value(["HOBBIES"]).run()
    assert not at.exception
    assert at.multiselect[1].options == ["Arts & crafts (HOBBIES_1)"]
    assert set(detail(at)["Product ID"]) == {"HOBBIES_1_001"}
    forecast = forecast_of(crew2_run)
    one = forecast[forecast["item_id"] == "HOBBIES_1_001"]
    assert metric(at, "Predicted units, 28 days") == f"{one['predicted_units'].sum():,.1f}"
    history, future = drawn[-1]
    clean = pd.read_csv(crew2_run / "clean_data.csv", parse_dates=["date"])
    own = clean[(clean["item_id"] == "HOBBIES_1_001") & (clean["date"] >= history["date"].min())]
    assert history["units"].tolist() == pytest.approx(
        own.sort_values("date")["units_sold"].tolist()
    )
    assert future["units"].sum() == pytest.approx(one["predicted_units"].sum())


def test_a_single_product_filter(crew2_run):
    at = start(PAGE)
    item = sorted(forecast_of(crew2_run)["item_id"].unique())[2]
    at.multiselect[3].set_value([item]).run()
    assert not at.exception and set(detail(at)["Product"]) == {item} and len(detail(at)) == 28


def test_choosing_nothing_asks_for_a_product_and_keeps_the_download(crew2_run):
    at = start(PAGE)
    at.multiselect[3].set_value([]).run()
    assert not at.exception and "Choose at least one product." in shown(at)
    assert not at.get("image") and at.get("download_button")


# ------------------------------------------------------------------------------ download


def test_the_download_is_forecast_csv_exactly_and_holds_predictions_only(crew2_run, offered):
    start(PAGE)
    button = offered[-1]
    assert button["data"] == (crew2_run / "forecast.csv").read_bytes()
    assert button["file_name"] == f"forecast_{crew2_run.name}.csv" and button["mime"] == "text/csv"
    header = button["data"].decode().splitlines()[0].split(",")
    assert header == ra.PREDICTION_COLUMNS["future"]


def test_the_download_is_the_whole_file_whatever_the_filters(crew2_run, offered):
    at = start(PAGE)
    at.multiselect[0].set_value(["HOBBIES"]).run()
    assert offered[-1]["data"] == (crew2_run / "forecast.csv").read_bytes()


# --------------------------------------------------------- validation: failed runs are not shown


def test_a_validated_flow_run_says_so(crew2_run):
    flow_report(crew2_run, "COMPLETED_WITH_WARNINGS")
    at = start(PAGE)
    badge = next(m for m in at.markdown if "-badge[" in m.value)  # the header says it (E-6)
    assert "Validated" in badge.value and "Gate 2 passed" in badge.proto.help
    assert not at.success and at.get("download_button")  # no second, duplicate banner


def test_a_run_without_a_flow_is_labeled_not_validated(crew2_run):
    assert any("Not validated by the Flow" in w.value for w in start(PAGE).warning)


@pytest.mark.parametrize(
    ("status", "gate2", "extra"),
    [
        ("FAILED", "fail", {"failed_stage": "gate2"}),
        ("FAILED", "pass", {"failed_stage": "flow"}),
        ("SCIENTIST_DONE", "fail", {}),
    ],
)
def test_the_forecast_of_a_failed_flow_is_never_shown_or_offered(
    crew2_run, offered, status, gate2, extra
):
    flow_report(crew2_run, status, gate2, **extra)
    at = start(PAGE)
    assert not at.exception and any("forecast is not shown" in e.value for e in at.error)
    assert not at.get("image") and not at.get("download_button") and not offered
    assert not at.metric and not at.dataframe and not chart_frames(at)


def test_a_failed_crew2_without_a_flow_is_not_shown_either(crew2_run):
    (crew2_run / ra.CREW2_REPORT_FILE).write_text(
        json.dumps({"status": "failed"}), encoding="utf-8"
    )
    at = start(PAGE)
    assert any("forecast is not shown" in e.value for e in at.error) and not at.get(
        "download_button"
    )


# -------------------------------------------------------------- missing or invalid artifacts


@pytest.mark.parametrize("name", ["forecast.csv", "metrics.json"])
def test_a_missing_file_gets_a_message_not_an_exception(crew2_run, name):
    (crew2_run / name).unlink()
    at = start(PAGE)
    assert not at.exception and any(name in w.value for w in at.warning)
    assert not at.get("download_button")


def test_a_forecast_with_actual_sales_is_refused_and_not_offered(crew2_run, offered):
    table = pd.read_csv(crew2_run / "forecast.csv")
    table["actual_units"] = 1
    table.to_csv(crew2_run / "forecast.csv", index=False)
    at = start(PAGE)
    assert "actual-sales column" in shown(at) and not offered and not at.dataframe


@pytest.mark.parametrize(
    ("column", "value", "reason"),
    [("run_id", "other", "belongs to run other"), ("predicted_units", -1.0, "negative")],
)
def test_an_invalid_forecast_is_explained(crew2_run, column, value, reason):
    table = pd.read_csv(crew2_run / "forecast.csv")
    table[column] = value
    table.to_csv(crew2_run / "forecast.csv", index=False)
    at = start(PAGE)
    assert not at.exception and reason in shown(at) and not at.get("download_button")


def test_invalid_metrics_stop_the_forecast(crew2_run):
    edit_metrics(crew2_run, lambda m: m.update(run_id="someone-else"))
    at = start(PAGE)
    assert "belongs to run" in shown(at) and not at.metric


def test_a_forecast_for_another_model_version_is_refused(crew2_run):
    edit_metrics(crew2_run, lambda m: m["refit"].update(model_version="ridge-d1-x"))
    assert "model_version differs" in shown(start(PAGE))


def test_the_model_file_is_never_loaded(crew2_run, monkeypatch):
    import pickle

    import joblib

    def refuse(*_a, **_k):
        raise AssertionError("the page loaded a model file")

    for module, name in ((joblib, "load"), (pickle, "load"), (pickle, "loads")):
        monkeypatch.setattr(module, name, refuse)
    (crew2_run / "model.joblib").write_bytes(b"not a model")
    assert not start(PAGE).exception


# ------------------------------------------------------------------------------- Home page


def test_pipeline_page_shows_crew2_in_the_pipeline_and_its_outputs(crew2_run):
    at = start(PIPELINE)
    source = Path("app/views/pipeline.py").read_text(encoding="utf-8")
    assert "(next)" not in source and "Feature Engineer" in source
    files = next(d.value for d in at.dataframe if "features.csv" in list(d.value.get("File", [])))
    assert list(files["File"]) == list(ra.CREW2_FILES) and files["Present"].all()
    assert "not made by the Flow" in shown(at)
    assert "src.flows.retailai_flow" in " ".join(c.value for c in at.code)


def test_pipeline_page_shows_the_flow_result_gates_and_warnings(crew2_run):
    flow_report(crew2_run, "COMPLETED_WITH_WARNINGS", warnings=["crew1: template insights"])
    at = start(PIPELINE)
    assert any("Gate 2 passed" in w.value for w in at.warning)
    gates = next(d.value for d in at.dataframe if "Gate" in d.value.columns)
    assert list(gates["Gate"]) == ["ingestion", "gate2"] and "pass" in gates["Result"].iloc[0]
    assert "crew1: template insights" in shown(at)


def test_pipeline_page_marks_a_failed_flow_and_cleans_its_messages(crew2_run):
    flow_report(
        crew2_run,
        "FAILED",
        "fail",
        failed_stage="gate2",
        errors=["gate2: see https://evil.example/x ![p](https://evil.example/p.png)"],
    )
    at = start(PIPELINE)
    assert any("Not validated" in e.value for e in at.error)
    assert "evil.example" not in shown(at)


def test_pipeline_page_without_crew2_outputs_says_so(crew2_run):
    for name in ra.CREW2_FILES:
        (crew2_run / name).unlink(missing_ok=True)
    at = start(PIPELINE)
    assert not at.exception and "no Data Scientist Crew outputs" in shown(at)


# ------------------------------------------------------------ one configurable chart (E-6)


def test_the_view_control_offers_day_week_and_28_days(crew2_run):
    at = start(PAGE)
    control = at.button_group[0]
    assert control.value == "Per day"
    assert [o.content for o in control.proto.options] == ["Per day", "Per week", "28-day total"]


def test_the_weekly_view_sums_the_predictions_per_week(crew2_run):
    at = start(PAGE)
    at.button_group[0].set_value("Per week").run()
    frame = chart_frames(at)[0]
    forecast = forecast_of(crew2_run)
    assert len(frame) == 4 and frame["units"].sum() == pytest.approx(
        forecast["predicted_units"].sum()
    )
    assert frame["period"].iloc[0].startswith("Week 1 (")


def test_one_line_per_product_names_every_chosen_product(crew2_run):
    at = start(PAGE)
    at.toggle[0].set_value(True).run()
    frame = chart_frames(at)[0]
    items = sorted(set(forecast_of(crew2_run)["item_id"]))
    assert frame["series"].nunique() == len(items) and len(frame) == 28 * len(items)


def test_the_per_product_switch_is_off_for_the_28_day_view(crew2_run):
    at = start(PAGE)
    at.button_group[0].set_value("28-day total").run()
    assert at.toggle[0].proto.disabled


def test_the_chart_table_matches_the_chart_and_the_detail_is_collapsed(crew2_run):
    at = start(PAGE)
    labels = [e.label for e in at.expander]
    assert "Show as table" in labels and "Detailed forecast (every product and day)" in labels
    chart_table = next(d.value for d in at.dataframe if "Products" in d.value.columns)
    assert chart_table["Predicted units"].tolist() == pytest.approx(
        chart_frames(at)[0].sort_values("start")["units"].tolist()
    )
    detail_box = next(e for e in at.expander if e.label.startswith("Detailed forecast"))
    assert not detail_box.proto.expanded
