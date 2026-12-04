"""The static actual-vs-predicted picture (D-27): drawn from the given sums, a picture and not an
interactive chart, and independent of global matplotlib state."""

from __future__ import annotations

import altair as alt
import pandas as pd
import pytest
from matplotlib.figure import Figure

from app import charts


def frame(n: int = 5) -> pd.DataFrame:
    dates = pd.date_range("2016-04-25", periods=n)
    return pd.concat(
        [
            pd.DataFrame(
                {"date": dates, "Series": "Actual", "Units": [10.0 + i for i in range(n)]}
            ),
            pd.DataFrame(
                {"date": dates, "Series": "Predicted", "Units": [20.0 + i for i in range(n)]}
            ),
        ]
    )


@pytest.mark.parametrize("theme", [None, "light", "dark"])
def test_the_picture_is_a_matplotlib_figure_not_an_altair_chart(theme):
    figure = charts.actual_vs_predicted(frame(), theme)
    assert isinstance(figure, Figure) and not isinstance(figure, alt.TopLevelMixin)


def test_the_lines_hold_exactly_the_given_sums_in_date_order():
    data = frame(7).sample(frac=1, random_state=1)  # shuffled input
    lines = {line.get_label(): line for line in charts.actual_vs_predicted(data).axes[0].lines}
    assert set(lines) == {"Actual", "Predicted"}
    assert list(lines["Actual"].get_ydata()) == [10.0 + i for i in range(7)]
    assert list(lines["Predicted"].get_ydata()) == [20.0 + i for i in range(7)]


def test_the_axis_starts_at_zero_and_is_labeled_as_a_sum():
    ax = charts.actual_vs_predicted(frame()).axes[0]
    assert ax.get_ylim()[0] == 0 and "sum over the chosen products" in ax.get_ylabel()


def test_the_figure_does_not_touch_global_pyplot_state():
    import matplotlib.pyplot as plt

    before = plt.get_fignums()
    charts.actual_vs_predicted(frame())
    assert plt.get_fignums() == before  # nothing leaks between reruns


def test_the_picture_renders_to_png_bytes_without_data_in_a_spec():
    import io

    buffer = io.BytesIO()
    charts.actual_vs_predicted(frame()).savefig(buffer, format="png")
    assert buffer.getvalue()[:8] == b"\x89PNG\r\n\x1a\n"


def history_and_future() -> tuple[pd.DataFrame, pd.DataFrame]:
    past = pd.DataFrame({"date": pd.date_range("2016-02-29", periods=84), "units": range(84)})
    future = pd.DataFrame(
        {"date": pd.date_range("2016-05-23", periods=28), "units": range(100, 128)}
    )
    return past, future


def as_series(daily: pd.DataFrame) -> pd.DataFrame:
    """A summed daily forecast in the shape of tables.forecast_series (redesign E-6)."""
    return pd.DataFrame(
        {
            "start": daily["date"],
            "period": daily["date"].dt.strftime("%d %b %Y"),
            "series": "All chosen products",
            "units": daily["units"],
        }
    )


def test_history_and_forecast_is_a_picture_with_the_two_periods_apart():
    past, future = history_and_future()
    figure = charts.history_and_forecast(past, future)
    assert isinstance(figure, Figure) and not isinstance(figure, alt.TopLevelMixin)
    ax = figure.axes[0]
    lines = {line.get_label(): line for line in ax.lines}
    assert list(lines["Actual sales (history)"].get_ydata()) == list(range(84))
    assert list(lines["Forecast (predicted)"].get_ydata()) == list(range(100, 128))
    import matplotlib.dates as md

    boundary = next(line for line in ax.lines if line.get_linestyle() == ":").get_xdata()[0]
    boundary = md.date2num(boundary)
    assert md.date2num(past["date"].max()) < boundary < md.date2num(future["date"].min())
    assert any("forecast" in t.get_text() for t in ax.texts) and ax.patches  # the shaded region
    assert ax.get_ylim()[0] == 0


@pytest.mark.parametrize("theme", [None, "dark"])
def test_history_and_forecast_leaves_no_global_figure(theme):
    import matplotlib.pyplot as plt

    before = plt.get_fignums()
    charts.history_and_forecast(*history_and_future(), theme)
    assert plt.get_fignums() == before


def test_the_forecast_charts_are_interactive_and_carry_predictions_only():
    _, future = history_and_future()
    line = charts.forecast_chart(as_series(future), "day").to_dict()
    assert "units" in str(line["encoding"]) and "Actual" not in str(line)
    bars = charts.total_bars(
        [
            {
                "Product": "A",
                "Product ID": "A_1_001",
                "Demand group": "high",
                "28-day total": 3.0,
                "Average per day": 0.1,
            }
        ]
    ).to_dict()
    assert "Predicted units" in str(bars) and "Actual" not in str(bars)


def test_every_product_name_is_kept_on_the_total_bars_and_points_match_the_line():
    rows = [
        {
            "Product": f"HOUSEHOLD_1_{i:03d}",
            "Product ID": f"HOUSEHOLD_1_{i:03d}",
            "Demand group": "high",
            "28-day total": float(i),
            "Average per day": 1.0,
        }
        for i in range(20)
    ]
    axis = charts.total_bars(rows).to_dict()["encoding"]["y"]["axis"]
    assert axis["labelOverlap"] is False and axis["labelLimit"] >= 150
    mark = charts.forecast_chart(as_series(history_and_future()[1]), "day").to_dict()["mark"]
    assert mark["point"]["color"] == mark["color"]


def test_the_segment_charts_keep_every_label():
    rows = [
        {
            "cat_id": f"Household ({i})",
            "items": 1,
            "avg_daily_units_per_item": 1.0,
            "share_of_total_units_pct": 1.0,
        }
        for i in range(3)
    ]
    spec = charts.segment_bars(rows, "cat_id", "Category").to_dict()
    axis = spec["encoding"]["y"]["axis"]
    assert axis["labelOverlap"] is False and axis["labelLimit"] >= 200
    assert spec["height"] >= 150


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_event_chart_keeps_every_label_readable(theme):
    rows = [
        {
            "event_type": name,
            "days": 1,
            "avg_daily_units_per_item": 1.0,
            "diff_vs_no_event_pct": diff,
        }
        for name, diff in (("Cultural", 18.2), ("National", -14.7))
    ]
    spec = charts.event_bars(rows, theme).to_dict()
    assert spec["layer"][0]["encoding"]["y"]["axis"]["labelOverlap"] is False
    nested = next(layer["layer"] for layer in spec["layer"] if "layer" in layer)
    texts = [layer["mark"] for layer in nested]
    assert len(texts) == 2 and all(m["color"] == charts.TEXT[theme] for m in texts)
