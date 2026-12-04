"""Synthetic product names (D-28): the mapping, and that naming changes labels only.

The fixture runs use ids without a name, so the page tests add test names for them; that also
exercises the fallback. Nothing here runs a crew or calls a model.
"""

from __future__ import annotations

import base64
import hashlib
import html
import re
from pathlib import Path

import pandas as pd
import pytest

from app import charts, eda_display, product_names, tables
from src.data.scope import load_scope
from src.repositories import run_artifacts as ra
from tests.app.test_flow_run_in_app import PAGES
from tests.app.test_streamlit_app import start
from tests.conftest import ITEMS

NAMED = {item: f"Test product {n}" for n, item in enumerate(ITEMS, start=1)}


@pytest.fixture
def names(monkeypatch) -> dict[str, str]:
    for item, value in NAMED.items():
        monkeypatch.setitem(product_names.PRODUCT_NAMES, item, value)
    return NAMED


def frame(at, *columns) -> pd.DataFrame:
    return next(d.value for d in at.dataframe if set(columns) <= set(d.value.columns))


# ---------------------------------------------------------------- the mapping


def test_every_product_of_the_approved_scope_has_exactly_one_unique_name():
    scope = load_scope()
    assert set(product_names.PRODUCT_NAMES) == set(scope.items)
    values = list(product_names.PRODUCT_NAMES.values())
    assert len(values) == 20 == len({v.casefold() for v in values})
    assert all(v.strip() == v and v and not product_names.ITEM_ID.search(v) for v in values)


def test_every_department_and_category_of_the_scope_has_a_label():
    catalog = tables.item_catalog(list(load_scope().items), {})
    assert {r["department"] for r in catalog} == set(product_names.DEPARTMENT_NAMES)
    assert {r["category"] for r in catalog} == set(product_names.CATEGORY_NAMES)
    assert product_names.department_label("HOUSEHOLD_2") == "Pharmacy & personal care (HOUSEHOLD_2)"


def test_labels_keep_the_id_and_unknown_ids_fall_back():
    assert product_names.label("FOODS_1_015") == "Corn Flakes (FOODS_1_015)"
    assert product_names.name("HOUSEHOLD_2_003") == "Adhesive Bandages"
    for unknown in ("FOODS_9_999", "", "all"):
        assert product_names.name(unknown) == unknown == product_names.label(unknown)
        assert product_names.category_label(unknown) == unknown
        assert product_names.department_label(unknown) == unknown


def test_nothing_under_src_knows_the_names():
    """Presentation only: no data, ML, tool, agent or Flow code can read them."""
    users = [p for p in Path("src").rglob("*.py") if "product_names" in p.read_text("utf-8")]
    assert users == []


def test_a_text_gets_names_before_its_codes_and_nothing_else_changes():
    original = (
        "Store CA_1: FOODS_3_234 at 9.32 [F33]; range [F77] (FOODS_1_015). For FOODS, "
        "`HOBBIES_1_002` and HOUSEHOLD_2; unknown FOODS_9_999 and TX_9; FOODS_extra.\n"
        "```\nFOODS_3_234 CA_1\n```\n"
    )
    shown = product_names.annotate(original)
    assert "Store Westside Market (CA_1): Salted Crackers (FOODS_3_234) at 9.32 [F33]" in shown
    assert "[F77] (Corn Flakes (FOODS_1_015)). For Food (FOODS)," in shown
    assert "Acrylic Paint Set (`HOBBIES_1_002`) and Pharmacy & personal care (HOUSEHOLD_2)" in shown
    assert "unknown FOODS_9_999 and TX_9; FOODS_extra." in shown
    assert "```\nFOODS_3_234 CA_1\n```" in shown  # code fences are untouched
    assert re.findall(r"\[F\d+\]|\d+\.\d+", shown) == re.findall(r"\[F\d+\]|\d+\.\d+", original)
    assert product_names.annotate("no codes, 12 [F1]") == "no codes, 12 [F1]"


def test_the_store_has_one_label_that_keeps_the_id():
    assert product_names.store_label(load_scope().store_id) == "Westside Market (CA_1)"
    assert product_names.store_label("TX_1") == "TX_1"


# ---------------------------------------------------------------- numbers are untouched


def forecast_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "item_id": [i for i in ITEMS for _ in range(2)],
            "forecast_date": pd.to_datetime(["2016-05-23", "2016-05-24"] * len(ITEMS)),
            "predicted_units": [float(n) for n in range(2 * len(ITEMS))],
        }
    )


def test_naming_changes_labels_only_never_numbers_or_order(monkeypatch):
    forecast = forecast_frame()
    catalog = tables.item_catalog(ITEMS, dict.fromkeys(ITEMS, "high"))

    def build():
        return tables.total_rows(forecast, catalog), tables.forecast_table(forecast, ITEMS)

    plain_totals, plain_detail = build()
    for n, item in enumerate(reversed(ITEMS)):  # names that would sort differently
        monkeypatch.setitem(product_names.PRODUCT_NAMES, item, f"Name {n}")
    totals, detail = build()
    for key in ("Product ID", "28-day total", "Average per day", "Demand group"):
        assert [r[key] for r in totals] == [r[key] for r in plain_totals]
    pd.testing.assert_frame_equal(
        detail.drop(columns="Product"), plain_detail.drop(columns="Product")
    )
    assert list(detail["Product"]) == [product_names.name(i) for i in detail["Product ID"]]

    spec = charts.total_bars(totals).to_dict()
    data = next(iter(spec["datasets"].values()))
    assert [d["28-day total"] for d in data] == [r["28-day total"] for r in plain_totals]
    assert data[0]["Label"] == product_names.label(totals[0]["Product ID"])
    assert spec["encoding"]["y"]["field"] == "Label"


def test_the_eda_item_chart_draws_the_summary_values_with_names(names):
    rows = [
        {"item_id": ITEMS[0], "demand_group": "low", "avg_daily_units": 0.5},
        {"item_id": ITEMS[1], "demand_group": "high", "avg_daily_units": 4.25},
    ]
    spec = charts.item_bars(rows, "avg_daily_units", "Units per day").to_dict()
    data = next(iter(spec["datasets"].values()))
    assert [(d["item_id"], d["avg_daily_units"]) for d in data] == [
        (ITEMS[1], 4.25),
        (ITEMS[0], 0.5),
    ]
    assert data[0]["Label"] == f"{names[ITEMS[1]]} ({ITEMS[1]})"


def test_the_displayed_eda_report_only_gains_the_store_name_and_a_name_column(tool_run, names):
    original = (tool_run / "eda_report.html").read_text(encoding="utf-8")
    shown = product_names.name_report(original)
    assert shown.count("<th>product_name (synthetic)</th>") == 2
    assert f"<tr><td>{names[ITEMS[0]]}</td><td>{ITEMS[0]}</td>" in shown
    assert shown.count("<p>Store Westside Market (CA_1),") == 1
    restored = shown.replace("<th>product_name (synthetic)</th>", "").replace(
        "<p>Store Westside Market (CA_1),", "<p>Store CA_1,"
    )
    for item in ITEMS + ["HOBBIES_1_003"]:  # the last has no name: its id fills the column
        restored = restored.replace(
            f"<tr><td>{product_names.name(item)}</td><td>{item}</td>", f"<tr><td>{item}</td>"
        )
    for code in ("FOODS_1", "HOBBIES_1", "FOODS", "HOBBIES"):
        restored = restored.replace(
            f"<td>{html.escape(product_names.annotate(code))}</td>", f"<td>{code}</td>"
        )
    assert restored == original


def test_a_report_of_another_shape_is_left_alone_and_names_are_escaped(monkeypatch):
    other = "<h2>Items (training period)</h2><table><thead><tr><th>x</th></tr></thead></table>"
    assert product_names.name_report(other) == other
    monkeypatch.setitem(product_names.PRODUCT_NAMES, ITEMS[0], "<script>x</script>")
    report = (
        "<h2>Items (training period)</h2><table><thead><tr><th>item_id</th></tr></thead>"
        f"<tbody><tr><td>{ITEMS[0]}</td></tr></tbody></table>"
    )
    assert "<script>" not in product_names.name_report(report)


# ---------------------------------------------------------------- on the screens


@pytest.mark.parametrize("page", PAGES)
def test_every_page_says_the_names_are_synthetic(crew2_run, page):
    at = start(page)
    assert product_names.NOTE in [c.value for c in at.sidebar.caption]


def test_forecast_shows_names_and_still_filters_by_id(crew2_run, names):
    at = start("views/forecast.py")
    products = at.multiselect[3]
    assert f"{names[ITEMS[0]]} ({ITEMS[0]})" in products.options
    products.set_value([ITEMS[0]]).run()  # the value behind a label is the id
    assert not at.exception
    detail = frame(at, "Product ID")  # the detailed table, not the chart's table view (E-6)
    assert set(detail["Product ID"]) == {ITEMS[0]} and set(detail["Product"]) == {names[ITEMS[0]]}
    forecast = pd.read_csv(crew2_run / "forecast.csv")
    expected = forecast.loc[forecast["item_id"] == ITEMS[0], "predicted_units"].sum()
    shown = next(m.value for m in at.metric if m.label == "Predicted units, 28 days")
    assert shown == f"{expected:,.1f}"


def test_the_same_names_appear_on_every_page_that_lists_products(crew2_run, names):
    expected = {(names[i], i) for i in ITEMS}

    def pairs(table) -> set:
        return set(zip(table["Product"], table["Product ID"], strict=True))

    assert (
        pairs(frame(start("views/model_evaluation.py"), "Product ID", "Demand group")) == expected
    )
    assert expected <= pairs(frame(start("views/data_quality.py"), "Product ID", "First sale"))
    assert expected <= pairs(frame(start("views/eda.py"), "Product", "Product ID"))
    facts = frame(start("views/insights.py"), "Id", "Definition", "Product")
    assert f"{names[ITEMS[0]]} ({ITEMS[0]})" in set(facts["Product"])


@pytest.mark.parametrize(
    "page", ["views/forecast.py", "views/model_evaluation.py", "views/data_quality.py"]
)
def test_the_store_is_shown_by_name_and_id(crew2_run, page):
    at = start(page)
    shown = [c.value for c in at.caption] + [s.value for s in at.success]
    assert any("Westside Market (CA_1)" in v for v in shown)


def test_home_shows_the_store_by_name_and_id(crew2_run):
    metric = next(m.value for m in start("views/home.py").metric if m.label == "Store")
    assert metric == "Westside Market (CA_1)"


def test_the_contract_texts_and_checks_are_shown_with_the_store_name(crew2_run):
    at = start("views/data_quality.py")
    assert any("One store (Westside Market (CA_1))" in m.value for m in at.markdown)
    results = " ".join(
        str(v) for d in at.dataframe if "Result" in d.value for v in d.value["Result"]
    )
    assert "Westside Market (CA_1)" in results


def test_the_limitations_box_adds_names_to_its_text(crew2_run, names):
    card = crew2_run / "model_card.md"
    card.write_text(f"# Card\n\n## Limitations\n\n- One store (CA_1); {ITEMS[0]}.\n", "utf-8")
    shown = " ".join(m.value for m in start("views/model_evaluation.py").markdown)
    assert f"One store (Westside Market (CA_1)); {names[ITEMS[0]]} ({ITEMS[0]})." in shown


def test_the_actual_vs_predicted_filter_lists_products_by_name(crew2_run, names):
    products = [m for m in start("views/model_evaluation.py").multiselect if m.label == "Products"]
    assert f"{names[ITEMS[0]]} ({ITEMS[0]})" in products[0].options


def test_the_insights_are_shown_with_names_and_citations_and_the_file_is_unchanged(
    crew2_run, names
):
    body = f"# Insights\n\n- Store CA_1. Highest: {ITEMS[0]} at 9.32 [F33] units per day.\n"
    (crew2_run / "insights.md").write_text(body, encoding="utf-8")
    at = start("views/insights.py")
    shown = "\n".join(m.value for m in at.markdown)
    assert (
        f"Store Westside Market (CA_1). Highest: {names[ITEMS[0]]} ({ITEMS[0]}) at 9.32 [F33]"
        in shown
    )
    assert product_names.ADDED_ON_SCREEN in [c.value for c in at.caption]
    assert (crew2_run / "insights.md").read_text(encoding="utf-8") == body


def test_the_evaluation_report_is_shown_with_names_and_the_file_is_unchanged(crew2_run, names):
    path = crew2_run / "evaluation_report.md"
    before = path.read_bytes()
    assert ITEMS[0].encode() in before
    shown = "\n".join(m.value for m in start("views/model_evaluation.py").markdown)
    assert f"{names[ITEMS[0]]} ({ITEMS[0]})" in shown
    assert path.read_bytes() == before


def test_visiting_every_page_changes_no_run_file(crew2_run, names):
    def digests() -> dict:
        return {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(crew2_run.iterdir())
            if p.is_file()
        }

    before = digests()
    for page in PAGES:
        assert not start(page).exception
    assert digests() == before


# ---------------------------------------------------------------- the report pictures


def eda_tables() -> dict:
    items = [
        {
            "item_id": ITEMS[0],
            "demand_group": "high",
            "avg_daily_units": 4.5,
            "zero_sales_share_pct": 12.0,
        },
        {
            "item_id": ITEMS[1],
            "demand_group": "low",
            "avg_daily_units": 0.5,
            "zero_sales_share_pct": 70.0,
        },
    ]
    snap = [
        {"segment": "all", "with": 2.0, "without": 1.5},
        {"segment": "FOODS", "with": 2.5, "without": 2.0},
    ]
    events = [
        {"event_type": "no event", "avg_daily_units_per_item": 1.8},
        {"event_type": "Cultural", "avg_daily_units_per_item": 2.1},
    ]
    return {"items": items, "snap": snap, "event_types": events}


def test_the_redrawn_pictures_hold_the_summary_values_with_names(names):
    tables_ = eda_tables()
    ax = eda_display.item_figure(tables_["items"], "avg_daily_units", "units per day").axes[0]
    assert [bar.get_width() for bar in ax.patches] == [4.5, 0.5]
    assert [t.get_text() for t in ax.get_yticklabels()] == [f"{names[i]} ({i})" for i in ITEMS[:2]]
    left, right = eda_display.snap_figure(tables_["snap"], tables_["event_types"]).axes
    assert [bar.get_height() for bar in left.patches] == [2.0, 2.5, 1.5, 2.0]
    assert [t.get_text() for t in left.get_xticklabels()] == ["all", "Food\n(FOODS)"]
    assert [bar.get_height() for bar in right.patches] == [1.8, 2.1]


def pictures(report: str) -> dict[str, bytes]:
    found = re.findall(r"<img alt='([^']*)' src='data:image/png;base64,([^']*)'", report)
    return {title: base64.b64decode(data) for title, data in found}


def test_only_the_pictures_with_codes_are_drawn_again(tool_run, names):
    original = (tool_run / "eda_report.html").read_text(encoding="utf-8")
    summary = ra.load_run(tool_run.name, tool_run.parent).json("eda_summary.json")
    shown = eda_display.displayed_report(original, summary)
    before, after = pictures(original), pictures(shown)
    assert list(before) == list(after) and len(before) == 8
    redrawn = {eda_display.AVERAGE, eda_display.ZERO_DAYS, eda_display.SNAP}
    assert {t for t in before if before[t] != after[t]} == redrawn
    assert all(data.startswith(b"\x89PNG") for data in after.values())
    assert "In the legend: FOODS = Food" in shown
    assert "<script" not in shown.lower()
    assert (tool_run / "eda_report.html").read_text(encoding="utf-8") == original


@pytest.mark.parametrize("summary", [None, {}, {"tables": {"items": [{"item_id": "x"}]}}])
def test_without_usable_summary_tables_the_pictures_stay(tool_run, summary):
    original = (tool_run / "eda_report.html").read_text(encoding="utf-8")
    assert pictures(eda_display.displayed_report(original, summary)) == pictures(original)


# ---------------------------------------------------------------- no code without its name

CODE = re.compile(r"\b(?:(?:FOODS|HOUSEHOLD|HOBBIES)(?:_\d(?:_\d{3})?)?|CA_1)\b")
IN_BRACKETS = re.compile(r"\(`?" + CODE.pattern + r"`?\)")


def bare(value) -> bool:
    return bool(CODE.search(IN_BRACKETS.sub("", str(value))))


@pytest.mark.parametrize("page", PAGES)
def test_no_screen_shows_a_code_without_its_name(crew2_run, names, page):
    at = start(page)
    found = []
    for table in (d.value for d in at.dataframe):
        for column in table.columns:
            if column == "Product ID":  # always beside the Product column
                assert "Product" in table.columns
                continue
            found += [v for v in table[column].astype(str) if bare(v)]
    found += [o for m in at.multiselect for o in m.options if bare(o)]
    for kind in ("markdown", "caption", "success", "warning", "info"):
        found += [e.value for e in getattr(at, kind) if bare(e.value)]
    found += [m.value for m in at.metric if bare(m.value)]
    assert not found, found[:5]
