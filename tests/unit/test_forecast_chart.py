"""One configurable forecast chart (UI/UX redesign E-6): the series and the chart."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from app import charts, tables

DAYS = pd.date_range("2016-05-23", periods=28, freq="D")
ITEMS = ["FOODS_3_234", "HOBBIES_1_002", "HOUSEHOLD_1_494"]


def forecast() -> pd.DataFrame:
    """28 days x 3 products; product i predicts i + 1 units each day."""
    return pd.DataFrame(
        [
            {"item_id": item, "forecast_date": day, "predicted_units": float(i + 1)}
            for i, item in enumerate(ITEMS)
            for day in DAYS
        ]
    )


def test_daily_series_summed_over_the_chosen_products():
    series = tables.forecast_series(forecast(), ITEMS[:2], "day", per_product=False)
    assert len(series) == 28 and set(series["series"]) == {tables.ALL_CHOSEN}
    assert series["units"].tolist() == [3.0] * 28  # 1 + 2 units, the third product is not chosen
    assert series["period"].iloc[0] == "23 May 2016"


def test_weekly_series_has_four_weeks_counted_from_the_first_forecast_day():
    series = tables.forecast_series(forecast(), ITEMS, "week", per_product=False)
    assert series["units"].tolist() == [42.0] * 4  # (1 + 2 + 3) units x 7 days
    assert series["period"].tolist() == [
        "Week 1 (23 May–29 May)",
        "Week 2 (30 May–05 Jun)",
        "Week 3 (06 Jun–12 Jun)",
        "Week 4 (13 Jun–19 Jun)",
    ]


def test_per_product_series_are_labeled_with_names_and_keep_the_totals():
    series = tables.forecast_series(forecast(), ITEMS, "week", per_product=True)
    assert len(series) == 12
    assert "Salted Crackers (FOODS_3_234)" in set(series["series"])
    assert series["units"].sum() == pytest.approx(forecast()["predicted_units"].sum())


def test_unknown_level_is_refused():
    with pytest.raises(ValueError, match="Unknown level"):
        tables.forecast_series(forecast(), ITEMS, "month", per_product=False)


@pytest.mark.parametrize(
    ("level", "mark"),
    [("day", "line"), ("week", "bar")],
)
def test_one_summed_series_is_a_line_per_day_and_bars_per_week(level, mark):
    series = tables.forecast_series(forecast(), ITEMS, level, per_product=False)
    spec = charts.forecast_chart(series, level).to_dict()
    assert spec["mark"]["type"] == mark
    assert "color" not in spec["encoding"]  # one series: no legend
    assert {t["field"] for t in spec["encoding"]["tooltip"]} == {"period", "series", "units"}


@pytest.mark.parametrize("theme", ["light", "dark", None])
def test_several_series_get_the_fixed_palette_and_a_legend(theme):
    series = tables.forecast_series(forecast(), ITEMS, "day", per_product=True)
    spec = charts.forecast_chart(series, "day", theme).to_dict()
    color = spec["encoding"]["color"]
    expected = charts.CATEGORICAL["dark" if theme == "dark" else "light"]
    assert color["scale"]["range"] == expected and color["legend"]["orient"] == "top"
    assert spec["mark"]["type"] == "line"


def test_more_products_than_hues_are_never_drawn_as_separate_lines():
    many = pd.DataFrame(
        {
            "start": DAYS[:1].repeat(charts.MAX_SERIES + 1),
            "period": "23 May 2016",
            "series": [f"P{i}" for i in range(charts.MAX_SERIES + 1)],
            "units": 1.0,
        }
    )
    with pytest.raises(ValueError, match="separate lines"):
        charts.forecast_chart(many, "day")


def test_the_chart_holds_predictions_only():
    series = tables.forecast_series(forecast(), ITEMS, "day", per_product=True)
    data = json.dumps(charts.forecast_chart(series, "day").to_dict()["datasets"])
    assert "units_sold" not in data and "actual" not in data.lower()
