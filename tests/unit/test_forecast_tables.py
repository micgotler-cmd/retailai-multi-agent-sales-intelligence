"""Rows and sums of the Forecast page: filters from the product ids and demand groups, and
nothing but predictions (P-13 step 2)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from app import tables
from src.repositories import run_artifacts as ra


@pytest.fixture
def loaded(crew2_golden: Path):
    run = ra.load_run(crew2_golden.name, crew2_golden.parent)
    metrics, _ = run.metrics()
    forecast, _ = run.predictions("future", metrics)
    items = sorted(set(forecast["item_id"]))
    catalog = tables.item_catalog(items, tables.item_groups(metrics))
    return crew2_golden, forecast, catalog, metrics


def test_category_and_department_from_the_id_match_the_clean_data(loaded):
    run_dir, _, catalog, _ = loaded
    clean = pd.read_csv(run_dir / "clean_data.csv").drop_duplicates("item_id").set_index("item_id")
    for row in catalog:
        assert row["category"] == clean.loc[row["item"], "cat_id"]
        assert row["department"] == clean.loc[row["item"], "dept_id"]


def test_the_catalog_carries_each_products_demand_group(loaded):
    _, forecast, catalog, metrics = loaded
    assert [r["item"] for r in catalog] == sorted(set(forecast["item_id"]))
    for row in catalog:
        assert row["demand_group"] == metrics["test"]["per_item"][row["item"]]["demand_group"]
    assert tables.item_catalog(["A_1_001"], {})[0]["demand_group"] == "unknown"


def test_filters_narrow_and_none_means_no_restriction(loaded):
    _, _, catalog, _ = loaded
    assert tables.filter_catalog(catalog) == catalog
    foods = tables.filter_catalog(catalog, categories=["FOODS"])
    assert foods and all(r["category"] == "FOODS" for r in foods) and len(foods) < len(catalog)
    assert tables.filter_catalog(catalog, categories=[]) == []
    assert tables.filter_catalog(foods, departments=["HOBBIES_1"]) == []
    group = catalog[0]["demand_group"]
    assert all(r["demand_group"] == group for r in tables.filter_catalog(catalog, groups=[group]))


def test_values_are_sorted_and_demand_groups_follow_high_medium_low():
    catalog = [
        {"item": "b", "category": "Z", "department": "Z_1", "demand_group": "low"},
        {"item": "a", "category": "A", "department": "A_1", "demand_group": "high"},
        {"item": "c", "category": "A", "department": "A_2", "demand_group": "medium"},
        {"item": "d", "category": "A", "department": "A_2", "demand_group": "unknown"},
    ]
    assert tables.values_of(catalog, "category") == ["A", "Z"]
    assert tables.values_of(catalog, "demand_group") == ["high", "medium", "low", "unknown"]


def test_the_daily_forecast_is_the_sum_of_the_chosen_predictions(loaded):
    _, forecast, catalog, _ = loaded
    chosen = [r["item"] for r in catalog][:2]
    daily = tables.daily_forecast(forecast, chosen)
    expected = (
        forecast[forecast["item_id"].isin(chosen)].groupby("forecast_date")["predicted_units"].sum()
    )
    assert list(daily.columns) == ["date", "units"] and len(daily) == 28
    assert daily["units"].tolist() == pytest.approx(expected.tolist())


def test_totals_are_per_product_largest_first_and_add_up_to_the_file(loaded):
    _, forecast, catalog, _ = loaded
    rows = tables.total_rows(forecast, catalog)
    totals = [r["28-day total"] for r in rows]
    assert totals == sorted(totals, reverse=True) and len(rows) == len(catalog)
    assert sum(totals) == pytest.approx(forecast["predicted_units"].sum())
    assert rows[0]["Average per day"] == pytest.approx(rows[0]["28-day total"] / 28)
    assert tables.total_rows(forecast, []) == []


def test_the_detailed_table_holds_only_product_id_date_and_prediction(loaded):
    _, forecast, catalog, _ = loaded
    item = catalog[1]["item"]
    table = tables.forecast_table(forecast, [item])
    assert list(table.columns) == ["Product", "Product ID", "Date", "Predicted units"]
    assert (
        set(table["Product ID"]) == {item}
        and len(table) == 28
        and table["Date"].is_monotonic_increasing
    )
