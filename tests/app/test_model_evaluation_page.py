"""The Model Evaluation page (P-13 step 1): smoke, functional and security tests on a complete run
built by the real tools, plus bad and missing artifacts."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
import pytest

from src.repositories import run_artifacts as ra
from tests.app.test_streamlit_app import start

PAGE = "views/model_evaluation.py"
HOSTILE = (
    "# Report\n\nRidge has a test MAE of 1.35 [F10].\n\n"
    "![pixel](https://evil.example/p.png?leak=1)\n\n[read more](https://evil.example/a) and "
    "https://evil.example/b <script>alert(1)</script>\n\n[ref]: https://evil.example/c\n"
)


def metrics_of(run_dir: Path) -> dict:
    return json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))


def edit_metrics(run_dir: Path, change) -> None:
    data = metrics_of(run_dir)
    change(data)
    (run_dir / "metrics.json").write_text(json.dumps(data), encoding="utf-8")


def shown(at) -> str:
    parts = [m.value for m in at.markdown]
    for elements in (at.info, at.warning, at.success, at.caption):
        parts += [e.value for e in elements]
    parts += [e.value for e in at.error]
    return "\n".join(parts)


def chart_specs(at) -> list[dict]:
    return [
        json.loads(c.proto.spec)
        for c in at.get("arrow_vega_lite_chart") + at.get("vega_lite_chart")
    ]


def chart_frames(at) -> list[pd.DataFrame]:
    """The data each chart sends to the browser (Streamlit ships it as Arrow bytes)."""
    import pyarrow as pa

    elements = [*at.get("arrow_vega_lite_chart"), *at.get("vega_lite_chart")]
    return [
        pa.ipc.open_stream(c.proto.datasets[0].data.data).read_all().to_pandas() for c in elements
    ]


@pytest.fixture
def drawn(monkeypatch) -> list[pd.DataFrame]:
    """What the actual-vs-predicted picture is drawn from (the page calls charts.actual_vs_predicted)."""
    from app import charts

    captured: list[pd.DataFrame] = []
    real = charts.actual_vs_predicted

    def spy(df, theme=None):
        captured.append(df.copy())
        return real(df, theme)

    monkeypatch.setattr(charts, "actual_vs_predicted", spy)
    return captured


def series(frames: list[pd.DataFrame]) -> dict[str, list[float]]:
    """The last drawing's values by series, in date order."""
    frame = frames[-1].sort_values("date")
    return {
        name: frame.loc[frame["Series"] == name, "Units"].tolist()
        for name in ("Actual", "Predicted")
    }


# --------------------------------------------------------------------------------- smoke


def test_the_page_loads_on_a_complete_run(crew2_run):
    at = start(PAGE)
    assert [t.value for t in at.title] == ["Model Evaluation"]
    assert [t.label for t in at.tabs] == [
        "Backtest",
        "Final test",
        "By group and product",
        "Actual vs predicted",
        "Report",
        "Model card",
    ]
    assert not at.error and len(chart_specs(at)) == 5 and len(at.get("image")) == 1


def test_the_page_is_registered_in_the_navigation():
    source = Path("app/streamlit_app.py").read_text(encoding="utf-8")
    assert '"Analysis & trust"' in source and "views/model_evaluation.py" in source


def test_the_headline_numbers_are_the_values_in_metrics(crew2_run):
    flow = {"run_id": crew2_run.name, "status": "COMPLETED", "gates": {"gate2": {"status": "pass"}}}
    (crew2_run / "flow_report.json").write_text(json.dumps(flow), encoding="utf-8")
    metrics = metrics_of(crew2_run)
    labels = {m.label: m for m in start(PAGE).metric}
    model = {"ridge": "Ridge", "random_forest": "Random Forest"}[metrics["selected_model"]]
    base = metrics["test"]["seasonal_naive"]["overall"]["mae"]
    gain = metrics["test"]["improvement_over_baseline_mae"]
    assert labels[f"{model}: test MAE"].value == f"{metrics['test']['overall']['mae']:.4f}"
    assert labels[f"{model}: test RMSE"].value == f"{metrics['test']['overall']['rmse']:.4f}"
    assert labels["Seasonal Naive: test MAE"].value == f"{base:.4f}"
    assert labels["Improvement in MAE"].value == f"{gain / base * 100:.1f}%"
    assert labels["Improvement in MAE"].delta.startswith(f"{gain:.4f}")


def test_header_names_the_run_model_version_and_the_fixed_selection(crew2_run):
    captions = start(PAGE).caption
    assert captions[0].value.startswith("Westside Market (CA_1) · Run ")  # shared header
    caption = captions[1].value  # the page's own header line
    metrics = metrics_of(crew2_run)
    assert crew2_run.name in caption and metrics["refit"]["model_version"] in caption
    assert "fixed rule in code" in caption and "no agent chooses" in caption


# ---------------------------------------------- backtest, final test and refit stay apart


def test_backtest_and_final_test_are_labeled_and_the_refit_is_marked_not_evaluated(crew2_run):
    text = shown(start(PAGE))
    assert (
        "Backtest: model comparison and tuning only" in text
        and "not** the final performance estimate" in text
    )
    assert "Final test: scored once" in text
    assert "is **not evaluated**" in text and "refitted through day" in text


def test_the_final_test_shows_the_selected_model_and_the_baseline_only(crew2_run):
    at = start(PAGE)
    metrics = metrics_of(crew2_run)
    frames = [d.value for d in at.dataframe]
    final_test = next(f for f in frames if list(f.columns) == ["Model", "MAE", "RMSE"])
    selected = {"ridge": "Ridge", "random_forest": "Random Forest"}[metrics["selected_model"]]
    assert list(final_test["Model"]) == [selected, "Seasonal Naive"]


def test_the_backtest_table_has_all_three_models_and_the_candidates_are_listed(crew2_run):
    at = start(PAGE)
    frames = [d.value for d in at.dataframe]
    backtest = next(
        f for f in frames if "Mean MAE" in f.columns and "Mean RMSE" in f.columns and len(f) == 3
    )
    assert set(backtest["Model"]) == {"Seasonal Naive", "Ridge", "Random Forest"}
    candidates = next(f for f in frames if "Hyperparameters" in f.columns)
    assert len(candidates) == metrics_of(crew2_run)["selection"]["n_candidates"]


def test_group_and_product_tables_cover_every_group_and_product(crew2_run):
    at = start(PAGE)
    frames = [d.value for d in at.dataframe]
    metrics = metrics_of(crew2_run)
    groups = next(f for f in frames if "Demand group" in f.columns and "Products" in f.columns)
    assert set(groups["Demand group"]) == set(metrics["test"]["per_demand_group"])
    products = next(f for f in frames if "Product" in f.columns)
    assert set(products["Product"]) == set(metrics["test"]["per_item"])


# ------------------------------------------------------------ actual versus predicted chart


def sums(crew2_run: Path, items: list[str], kind: str) -> list[float]:
    if kind == "predicted":
        table = pd.read_csv(crew2_run / "test_forecast.csv")
        chosen = table[table["item_id"].isin(items)]
        return chosen.groupby("forecast_date")["predicted_units"].sum().sort_index().tolist()
    clean = pd.read_csv(crew2_run / "clean_data.csv")
    dates = sorted(pd.read_csv(crew2_run / "test_forecast.csv")["forecast_date"].unique())
    chosen = clean[clean["item_id"].isin(items) & clean["date"].isin(dates)]
    return chosen.groupby("date")["units_sold"].sum().sort_index().tolist()


def all_items(crew2_run: Path) -> list[str]:
    return sorted(metrics_of(crew2_run)["test"]["per_item"])


def test_the_picture_is_drawn_from_daily_sums_over_all_products_and_nothing_else(crew2_run, drawn):
    at = start(PAGE)
    items = all_items(crew2_run)
    result = series(drawn)
    assert result["Actual"] == pytest.approx(sums(crew2_run, items, "actual"))
    assert result["Predicted"] == pytest.approx(sums(crew2_run, items, "predicted"))
    assert len(result["Actual"]) == len(result["Predicted"]) == 28
    assert set(drawn[-1].columns) == {"date", "Series", "Units"} and len(drawn[-1]) == 56
    assert not at.exception


def test_actual_sales_are_a_picture_never_an_interactive_chart(crew2_run):
    """Streamlit's interactive charts have a toolbar with "Show data" (a table of the values), a
    PNG download and "Copy Vega-Lite spec" (found in a real browser session); a picture has none."""
    at = start(PAGE)
    assert len(at.get("image")) == 1
    for frame in chart_frames(at):  # every interactive chart on the page: scores only
        assert "Series" not in frame.columns and "Actual" not in set(
            frame.astype(str).to_numpy().ravel()
        )
        assert "Units" not in frame.columns and "date" not in frame.columns
    for spec in chart_specs(at):
        text = json.dumps(spec)
        assert "Actual" not in text and "Units per day" not in text


def test_choosing_one_product_draws_that_product(crew2_run, drawn):
    at = start(PAGE)
    item = all_items(crew2_run)[1]
    at.multiselect[1].set_value([item]).run()
    assert not at.exception
    result = series(drawn)
    assert result["Actual"] == pytest.approx(sums(crew2_run, [item], "actual"))
    assert result["Predicted"] == pytest.approx(sums(crew2_run, [item], "predicted"))


def test_choosing_a_demand_group_narrows_the_products(crew2_run):
    at = start(PAGE)
    groups = {i: v["demand_group"] for i, v in metrics_of(crew2_run)["test"]["per_item"].items()}
    assert at.multiselect[0].options == sorted(
        set(groups.values()), key=["high", "medium", "low"].index
    )
    assert set(at.multiselect[1].value) == set(groups)


def test_choosing_no_product_asks_for_one_instead_of_an_empty_chart(crew2_run):
    at = start(PAGE)
    at.multiselect[1].set_value([]).run()
    assert not at.exception and "Choose at least one product." in shown(at)


def test_without_the_clean_data_the_chart_says_so_and_the_rest_of_the_page_works(crew2_run):
    (crew2_run / "clean_data.csv").unlink()
    at = start(PAGE)
    assert "Actual sales cannot be shown for this run" in shown(at)
    assert len(at.metric) == 4 and len(at.dataframe) >= 4  # scores, tables and reports remain


def test_a_test_forecast_with_an_actual_sales_column_is_not_charted(crew2_run):
    path = crew2_run / "test_forecast.csv"
    table = pd.read_csv(path)
    table["actual_units"] = 1
    table.to_csv(path, index=False)
    text = shown(start(PAGE))
    assert "The test forecast cannot be shown" in text and "actual-sales column" in text


def test_a_test_forecast_of_another_run_is_not_charted(crew2_run):
    path = crew2_run / "test_forecast.csv"
    table = pd.read_csv(path)
    table["run_id"] = "another-run"
    table.to_csv(path, index=False)
    assert "belongs to run another-run" in shown(start(PAGE))


# ----------------------------------------------------------------- missing or invalid artifacts


def test_a_run_without_crew2_outputs_gets_a_message_not_an_exception(crew2_run):
    for name in ra.CREW2_FILES:
        (crew2_run / name).unlink(missing_ok=True)
    at = start(PAGE)
    assert not at.exception and len(at.metric) == 0 and not at.tabs
    assert any(
        "no `metrics.json`" in w.value and "did not finish for this run" in w.value
        for w in at.warning
    )


def test_a_failed_flow_is_named_in_the_message(crew2_run):
    (crew2_run / "metrics.json").unlink()
    report = {"status": "FAILED", "failed_stage": "gate2", "run_id": crew2_run.name}
    (crew2_run / ra.FLOW_REPORT_FILE).write_text(json.dumps(report), encoding="utf-8")
    text = shown(start(PAGE))
    assert "The Flow ended FAILED at stage gate2" in text


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda m: m.update(schema_version="9.0.0"), "schema version"),
        (lambda m: m.update(run_id="someone-else"), "belongs to run"),
        (lambda m: m["test"].pop("seasonal_naive"), "missing values"),
        (lambda m: m["test"]["overall"].update(mae="1.3"), "non-numeric"),
    ],
)
def test_invalid_metrics_are_explained_and_nothing_is_drawn(crew2_run, change, reason):
    edit_metrics(crew2_run, change)
    at = start(PAGE)
    assert not at.exception and len(at.metric) == 0
    assert reason in shown(at)


def test_unreadable_metrics_are_explained(crew2_run):
    (crew2_run / "metrics.json").write_text("{broken", encoding="utf-8")
    at = start(PAGE)
    assert not at.exception and "metrics.json" in shown(at) and len(at.metric) == 0


def test_an_older_metrics_schema_of_the_same_major_version_still_renders(crew2_run):
    def old(m):
        m["schema_version"] = "2.0.0"
        m.pop("evidence", None)

    edit_metrics(crew2_run, old)
    at = start(PAGE)
    assert not at.exception and len(at.metric) == 4


def test_a_missing_report_and_card_are_a_warning_in_their_tab(crew2_run):
    (crew2_run / "evaluation_report.md").unlink()
    (crew2_run / "model_card.md").unlink()
    at = start(PAGE)
    assert not at.exception
    text = shown(at)
    assert "no `evaluation_report.md`" in text and "no `model_card.md`" in text
    assert "not available for this run" in text  # the limitations panel falls back to general text


# ------------------------------------------------------------- the runs stay separate


def test_the_selected_run_decides_what_is_shown(crew2_run):
    other = crew2_run.parent / "20261202-090000-other1"
    import shutil

    shutil.copytree(crew2_run, other)
    edit_metrics(
        other, lambda m: (m.update(run_id=other.name), m["test"]["overall"].update(mae=9.9999))
    )
    table = pd.read_csv(other / "test_forecast.csv")
    table["run_id"] = other.name
    table.to_csv(other / "test_forecast.csv", index=False)
    report = json.loads((other / "crew1_report.json").read_text())
    (other / "crew1_report.json").write_text(json.dumps(report | {"run_id": other.name}))
    newest = start(PAGE)  # the newest run by default
    assert any(m.value == "9.9999" for m in newest.metric)
    at = start()  # choose the first run before changing page (AppTest drops the sidebar after that)
    at.sidebar.selectbox[0].set_value(crew2_run.name).run()
    at.switch_page(PAGE).run()
    assert not at.exception
    assert not any(m.value == "9.9999" for m in at.metric)
    assert any(
        m.value == f"{metrics_of(crew2_run)['test']['overall']['mae']:.4f}" for m in at.metric
    )


# ------------------------------------------------------------------ security regressions


def write_report(run_dir: Path, name: str, marker: str, body: str) -> None:
    (run_dir / name).write_text(f"{marker}\n\n{body}", encoding="utf-8")


@pytest.mark.parametrize("name", ["evaluation_report.md", "model_card.md"])
def test_agent_text_in_the_reports_has_no_links_images_or_urls(crew2_run, name):
    write_report(crew2_run, name, ra.REPORT_AGENT_MARKER, HOSTILE)
    at = start(PAGE)
    text = shown(at)
    assert "Ridge has a test MAE of 1.35 [F10]" in text and "read more" in text
    for leak in ("evil.example", "](", "[ref]:"):
        assert leak not in text, leak
    assert all(not m.proto.allow_html for m in at.markdown)


def test_hostile_text_in_the_limitations_section_is_cleaned_too(crew2_run):
    body = "## Limitations\n\n- Stay away ![x](https://evil.example/l.png) [a](https://evil.example)\n\n## Next\n"
    write_report(crew2_run, "model_card.md", ra.REPORT_AGENT_MARKER, body)
    text = shown(start(PAGE))
    assert "Stay away" in text and "evil.example" not in text and "](" not in text


def test_the_source_banner_distinguishes_agent_template_and_unknown(crew2_run):
    write_report(crew2_run, "evaluation_report.md", ra.REPORT_AGENT_MARKER, "# R\n")
    write_report(crew2_run, "model_card.md", ra.REPORT_FALLBACK_MARKER, "# C\n")
    at = start(PAGE)
    assert any("Narrative written by the Model Evaluator agent" in s.value for s in at.success)
    assert any("Fallback model card" in w.value for w in at.warning)
    (crew2_run / "evaluation_report.md").write_text("# R without a marker\n", encoding="utf-8")
    assert any(
        "source of this evaluation report is not recorded" in i.value for i in start(PAGE).info
    )


def test_the_internal_source_marker_is_never_shown(crew2_run):
    write_report(crew2_run, "evaluation_report.md", ra.REPORT_AGENT_MARKER, "# R\n")
    assert "report_source" not in shown(start(PAGE))


def test_no_actual_sales_table_and_no_download_on_the_page(crew2_run):
    at = start(PAGE)
    assert not at.get("download_button")
    clean = pd.read_csv(crew2_run / "clean_data.csv")
    for frame in (d.value for d in at.dataframe):
        columns = " ".join(map(str, frame.columns)).lower()
        assert "actual" not in columns and "units_sold" not in columns and "date" not in columns
        assert "item_id" not in columns
    # no table holds a row of the clean data
    flat = " ".join(" ".join(map(str, d.value.to_numpy().ravel())) for d in at.dataframe)
    rows = [",".join(map(str, row)) for row in clean.head(40).to_numpy()]
    assert not any(row in flat for row in rows)


def test_the_page_states_that_the_chart_is_local_use_and_not_a_data_protection_guarantee(crew2_run):
    text = shown(start(PAGE))
    assert "Local project use only (T-04, D-27)" in text
    assert (
        "no table, no data view and no download" in text and "the browser receives an image" in text
    )
    assert "not a data-protection guarantee" in text


def test_the_model_file_is_never_loaded(crew2_run, monkeypatch):
    import pickle

    import joblib

    def refuse(*_args, **_kwargs):
        raise AssertionError("the page loaded a model file")

    monkeypatch.setattr(joblib, "load", refuse)
    monkeypatch.setattr(pickle, "load", refuse)
    monkeypatch.setattr(pickle, "loads", refuse)
    (crew2_run / "model.joblib").write_bytes(b"not a model")  # would fail loudly if opened
    at = start(PAGE)
    assert not at.exception and len(at.metric) == 4


def test_no_app_module_loads_models_or_reads_files_itself():
    """Pages get everything through the reader modules: no joblib or pickle, and no direct file
    reads (so no page can open clean_data.csv, features.csv or model.joblib)."""
    imports = re.compile(r"^\s*(import|from)\s+(joblib|pickle)\b", re.MULTILINE)
    reads = re.compile(r"\b(read_csv|read_parquet|open|read_text|read_bytes|load)\(")
    for path in Path("app").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not imports.search(text), path.as_posix()
        assert not reads.search(text), (path.as_posix(), reads.search(text).group(0))
