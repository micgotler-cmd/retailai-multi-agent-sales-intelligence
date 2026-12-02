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
