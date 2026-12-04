"""Charts for the Business Insights page, drawn from eda_summary.json tables.

The tables were computed by src/data/eda.py (training period only); these
functions only draw them, they compute nothing. Colors follow the dataviz
reference palette, validated for color-vision deficiency in light and dark
mode: one hue for single-series bars, blue/orange for the two SNAP series,
blue/red (plus sign and label) for above/below "no event". Every chart has a
hover tooltip, and the page offers the same numbers as a table.
"""

from __future__ import annotations

import altair as alt
import pandas as pd

from app import product_names

COLORS = {
    "light": {"series": "#2a78d6", "second": "#eb6834", "negative": "#e34948"},
    "dark": {"series": "#3987e5", "second": "#d95926", "negative": "#e66767"},
}
AVG_TITLE = "Average daily units per item"
BAR = {"cornerRadiusEnd": 4}


def _colors(theme: str | None) -> dict[str, str]:
    return COLORS["dark" if theme == "dark" else "light"]


def _axis(title: str) -> alt.Axis:
    return alt.Axis(title=title, grid=True, gridOpacity=0.25, domain=False, ticks=False)


def segment_bars(rows: list[dict], key: str, label: str, theme: str | None = None) -> alt.Chart:
    """Horizontal bars of the average per item for categories or demand groups."""
    df = pd.DataFrame(rows)
    tooltip = [
        alt.Tooltip(f"{key}:N", title=label),
        alt.Tooltip("avg_daily_units_per_item:Q", title=AVG_TITLE, format=".2f"),
        alt.Tooltip("items:Q", title="Items"),
        alt.Tooltip("share_of_total_units_pct:Q", title="Share of all units (%)", format=".1f"),
    ]
    return (
        alt.Chart(df)
        .mark_bar(size=22, color=_colors(theme)["series"], **BAR)
        .encode(
            y=alt.Y(
                f"{key}:N",
                sort=list(df[key]),
                title=None,
                # every segment keeps its full label
                axis=alt.Axis(ticks=False, labelOverlap=False, labelLimit=240),
            ),
            x=alt.X("avg_daily_units_per_item:Q", axis=_axis(AVG_TITLE)),
            tooltip=tooltip,
        )
        .properties(height=max(150, 60 * len(df)))
    )


def calendar_bars(values: dict[str, float], label: str, theme: str | None = None) -> alt.Chart:
    """Vertical bars of the average per item by weekday or month, in calendar order."""
    df = pd.DataFrame({label: list(values), "avg": list(values.values())})
    return (
        alt.Chart(df)
        .mark_bar(size=24, color=_colors(theme)["series"], **BAR)
        .encode(
            x=alt.X(f"{label}:N", sort=list(df[label]), title=None, axis=alt.Axis(labelAngle=0)),
            y=alt.Y("avg:Q", axis=_axis(AVG_TITLE)),
            tooltip=[
                alt.Tooltip(f"{label}:N"),
                alt.Tooltip("avg:Q", title=AVG_TITLE, format=".2f"),
            ],
        )
        .properties(height=260)
    )


def snap_bars(rows: list[dict], theme: str | None = None) -> alt.Chart:
    """Grouped bars: SNAP days vs other days, per segment (two series, with a legend)."""
    colors = _colors(theme)
    long = pd.DataFrame(
        [
            {"segment": r["segment"], "days": days, "avg": r[col], "diff_pct": r["diff_pct"]}
            for r in rows
            for days, col in (("SNAP days", "with"), ("Other days", "without"))
        ]
    )
    return (
        alt.Chart(long)
        .mark_bar(size=16, **BAR)
        .encode(
            x=alt.X(
                "segment:N",
                sort=[r["segment"] for r in rows],
                title=None,
                # "Household (HOUSEHOLD)" on two lines, the code under the name
                axis=alt.Axis(
                    labelAngle=0, labelExpr="split(replace(datum.label, ' (', '|('), '|')"
                ),
            ),
            xOffset=alt.XOffset("days:N", sort=["SNAP days", "Other days"]),
            y=alt.Y("avg:Q", axis=_axis(AVG_TITLE)),
            color=alt.Color(
                "days:N",
                sort=["SNAP days", "Other days"],
                scale=alt.Scale(range=[colors["series"], colors["second"]]),
                legend=alt.Legend(title=None, orient="top"),
            ),
            tooltip=[
                alt.Tooltip("segment:N", title="Segment"),
                alt.Tooltip("days:N", title="Days"),
                alt.Tooltip("avg:Q", title=AVG_TITLE, format=".2f"),
                alt.Tooltip("diff_pct:Q", title="SNAP vs other days (%)", format=".1f"),
            ],
        )
        .properties(height=280)
    )


def event_bars(rows: list[dict], theme: str | None = None) -> alt.Chart:
    """Diverging bars: each event type vs days without an event (%), signed labels."""
    colors = _colors(theme)
    df = pd.DataFrame([r for r in rows if r.get("event_type") != "no event"])
    df["direction"] = df["diff_vs_no_event_pct"].map(lambda v: "higher" if v >= 0 else "lower")
    df["label"] = df["diff_vs_no_event_pct"].map(lambda v: f"{v:+.1f}%")
    base = alt.Chart(df).encode(
        y=alt.Y(
            "event_type:N",
            sort=list(df["event_type"]),
            title=None,
            axis=alt.Axis(ticks=False, labelOverlap=False),
        ),
        x=alt.X(
            "diff_vs_no_event_pct:Q",
            axis=_axis("Difference vs days without an event (%)"),
            scale=alt.Scale(padding=48),  # room for the signed labels beside the longest bars
        ),
    )
    bars = base.mark_bar(size=20, **BAR).encode(
        color=alt.Color(
            "direction:N",
            scale=alt.Scale(
                domain=["higher", "lower"], range=[colors["series"], colors["negative"]]
            ),
            legend=None,  # the sign and the label carry the direction, not color alone
        ),
        tooltip=[
            alt.Tooltip("event_type:N", title="Event type"),
            alt.Tooltip("days:Q", title="Days"),
            alt.Tooltip("avg_daily_units_per_item:Q", title=AVG_TITLE, format=".2f"),
            alt.Tooltip("diff_vs_no_event_pct:Q", title="Difference (%)", format="+.1f"),
        ],
    )
    ink = TEXT["dark" if theme == "dark" else "light"]  # readable on both themes
    above = base.transform_filter("datum.diff_vs_no_event_pct >= 0")
    below = base.transform_filter("datum.diff_vs_no_event_pct < 0")
    labels = above.mark_text(dx=6, align="left", color=ink).encode(
        text="label:N"
    ) + below.mark_text(dx=-6, align="right", color=ink).encode(text="label:N")
    zero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(opacity=0.5).encode(x="x:Q")
    return (bars + labels + zero).properties(height=max(150, 55 * len(df)))


# --- Model Evaluation page (P-13) ------------------------------------------------------------------
# The same palette; the selected model and Seasonal Naive keep their colors on every chart, and a
# neutral grey is used for the third model of the backtest.

NEUTRAL = {"light": "#7a828e", "dark": "#9aa3af"}


def _model_scale(models: list[str], selected: str | None, theme: str | None) -> alt.Scale:
    colors = _colors(theme)
    grey = NEUTRAL["dark" if theme == "dark" else "light"]
    palette = {"Seasonal Naive": colors["second"]}
    if selected:
        palette[selected] = colors["series"]
    return alt.Scale(domain=models, range=[palette.get(m, grey) for m in models])


def metric_bars(
    rows: list[dict], value: str, selected: str | None = None, theme: str | None = None
) -> alt.Chart:
    """One bar per model for a score column (`value`, for example "Mean MAE")."""
    df = pd.DataFrame(rows)
    models = list(df["Model"])
    return (
        alt.Chart(df)
        .mark_bar(size=34, **BAR)
        .encode(
            x=alt.X("Model:N", sort=models, title=None, axis=alt.Axis(labelAngle=0)),
            y=alt.Y(f"{value}:Q", axis=_axis(f"{value} (units per item-day)")),
            color=alt.Color("Model:N", scale=_model_scale(models, selected, theme), legend=None),
            tooltip=[alt.Tooltip("Model:N"), alt.Tooltip(f"{value}:Q", format=".4f")],
        )
        .properties(height=240)
    )


def grouped_bars(
    rows: list[dict],
    category: str,
    value: str,
    selected: str | None = None,
    theme: str | None = None,
    extra: tuple[str, ...] = (),
) -> alt.Chart:
    """Bars of `value` per `category`, one bar per model next to each other; `extra` columns are
    added to the tooltip (for example the dates behind a short window label)."""
    df = pd.DataFrame(rows)
    models = list(dict.fromkeys(df["Model"]))
    order = list(dict.fromkeys(df[category]))
    return (
        alt.Chart(df)
        .mark_bar(**BAR)
        .encode(
            x=alt.X(f"{category}:N", sort=order, title=None, axis=alt.Axis(labelAngle=0)),
            xOffset=alt.XOffset("Model:N", sort=models),
            y=alt.Y(f"{value}:Q", axis=_axis(f"{value} (units per item-day)")),
            color=alt.Color(
                "Model:N",
                sort=models,
                scale=_model_scale(models, selected, theme),
                legend=alt.Legend(title=None, orient="top"),
            ),
            tooltip=[
                alt.Tooltip(f"{category}:N"),
                *[alt.Tooltip(f"{name}:N") for name in extra],
                alt.Tooltip("Model:N"),
                alt.Tooltip(f"{value}:Q", format=".4f"),
            ],
        )
        .properties(height=260)
    )


TEXT = {"light": "#31333f", "dark": "#fafafa"}


def actual_vs_predicted(df: pd.DataFrame, theme: str | None = None):
    """A static picture of two lines over the test window: actual daily sales and the model's
    predictions, both the SUM over the chosen products (columns `date`, `Series`, `Units`).

    It is an image on purpose (D-27): Streamlit's interactive charts carry a toolbar with "Show
    data" (a table of the values), a PNG download and "Copy Vega-Lite spec", and ship the values
    to the browser. A picture offers none of that, so actual sales are never shown as a table or a
    download. It is still a picture of the numbers, so this is not a data-protection guarantee.
    Returns a matplotlib Figure (no global pyplot state); the caller shows it and discards it.
    """
    from matplotlib.dates import DateFormatter
    from matplotlib.figure import Figure

    colors = _colors(theme)
    ink = TEXT["dark" if theme == "dark" else "light"]
    fig = Figure(figsize=(10, 3.6), dpi=140, facecolor="none")
    ax = fig.subplots()
    ax.set_facecolor("none")
    styles = {
        "Actual": {"color": colors["series"], "linestyle": "-"},
        "Predicted": {"color": colors["second"], "linestyle": (0, (5, 3))},
    }
    for name, style in styles.items():
        part = df[df["Series"] == name].sort_values("date")
        ax.plot(
            part["date"],
            part["Units"],
            marker="o",
            markersize=3.5,
            linewidth=2,
            label=name,
            **style,
        )
    ax.set_ylabel("Units per day (sum over the chosen products)", color=ink, fontsize=9)
    ax.xaxis.set_major_formatter(DateFormatter("%d %b"))
    ax.tick_params(colors=ink, labelsize=8, length=0)
    ax.grid(axis="y", alpha=0.25)
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(False)
    ax.set_ylim(bottom=0)
    ax.legend(
        frameon=False, ncols=2, loc="upper center", bbox_to_anchor=(0.5, 1.14), labelcolor=ink
    )
    fig.tight_layout()
    return fig


# --- Forecast page (P-13 step 2) -----------------------------------------------------------------


def history_and_forecast(history: pd.DataFrame, forecast: pd.DataFrame, theme: str | None = None):
    """A static picture: actual daily sales before the forecast (`history`) and the predictions
    after it (`forecast`), both sums over the chosen products with columns `date` and `units`.

    The two periods are separated by a vertical line and a shaded forecast region. It is an image
    for the same reason as `actual_vs_predicted` (D-27): actual sales never go into an
    interactive chart. Returns a matplotlib Figure.
    """
    from matplotlib.dates import DateFormatter
    from matplotlib.figure import Figure

    colors = _colors(theme)
    ink = TEXT["dark" if theme == "dark" else "light"]
    past, future = history.sort_values("date"), forecast.sort_values("date")
    boundary = future["date"].min() - pd.Timedelta(hours=12)
    fig = Figure(figsize=(10, 3.8), dpi=140, facecolor="none")
    ax = fig.subplots()
    ax.set_facecolor("none")
    end = future["date"].max() + pd.Timedelta(hours=12)
    ax.axvspan(boundary, end, color=colors["second"], alpha=0.08, linewidth=0)
    ax.axvline(boundary, color=ink, linewidth=1, linestyle=":")
    ax.plot(
        past["date"],
        past["units"],
        color=colors["series"],
        linewidth=1.8,
        label="Actual sales (history)",
    )
    ax.plot(
        future["date"],
        future["units"],
        color=colors["second"],
        linewidth=2,
        linestyle=(0, (5, 3)),
        label="Forecast (predicted)",
    )
    ax.text(
        boundary,
        1.0,
        "  forecast →",
        transform=ax.get_xaxis_transform(),
        color=ink,
        fontsize=8,
        va="top",
    )
    ax.set_ylabel("Units per day (sum over the chosen products)", color=ink, fontsize=9)
    ax.xaxis.set_major_formatter(DateFormatter("%d %b"))
    ax.tick_params(colors=ink, labelsize=8, length=0)
    ax.grid(axis="y", alpha=0.25)
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(False)
    ax.set_ylim(bottom=0)
    ax.legend(
        frameon=False, ncols=2, loc="upper center", bbox_to_anchor=(0.5, 1.14), labelcolor=ink
    )
    fig.tight_layout()
    return fig


# Categorical hues in fixed order (dataviz reference palette, light and dark variants); never
# cycled: more series than hues are not drawn as separate lines (MAX_SERIES).
CATEGORICAL = {
    "light": [
        "#2a78d6",
        "#eb6834",
        "#1baf7a",
        "#eda100",
        "#e87ba4",
        "#008300",
        "#6250d6",
        "#e34948",
    ],
    "dark": [
        "#3987e5",
        "#d95926",
        "#199e70",
        "#c98500",
        "#d55181",
        "#0ca30c",
        "#9085e9",
        "#e66767",
    ],
}
MAX_SERIES = len(CATEGORICAL["light"])


def forecast_chart(df: pd.DataFrame, level: str, theme: str | None = None) -> alt.Chart:
    """One configurable forecast chart (redesign E-6) over `tables.forecast_series` output.

    One series (the chosen products summed): a line per day, bars per week. Several series (one
    per product, at most MAX_SERIES): lines with points, a legend and a tooltip naming the
    product. Predictions only, so the chart is interactive.
    """
    several = df["series"].nunique() > 1
    if several and df["series"].nunique() > MAX_SERIES:
        raise ValueError(f"At most {MAX_SERIES} products can be drawn as separate lines")
    order = list(dict.fromkeys(df.sort_values("start")["period"]))
    x = (
        alt.X("start:T", axis=alt.Axis(title=None, format="%d %b", grid=False))
        if level == "day"
        else alt.X("period:N", sort=order, axis=alt.Axis(title=None, labelAngle=0, labelLimit=200))
    )
    y = alt.Y(
        "units:Q",
        axis=_axis("Predicted units per day" if level == "day" else "Predicted units per week"),
    )
    tooltip = [
        alt.Tooltip("period:N", title="Day" if level == "day" else "Week"),
        alt.Tooltip("series:N", title="Products"),
        alt.Tooltip("units:Q", title="Predicted units", format=".1f"),
    ]
    base = alt.Chart(df).encode(x=x, y=y, tooltip=tooltip)
    if several:
        palette = CATEGORICAL["dark" if theme == "dark" else "light"]
        color = alt.Color(
            "series:N",
            scale=alt.Scale(range=palette),
            legend=alt.Legend(title=None, orient="top", labelLimit=260, columns=2),
        )
        chart = base.mark_line(point=alt.OverlayMarkDef(size=36), strokeWidth=2).encode(color=color)
    elif level == "day":
        tone = _colors(theme)["second"]
        chart = base.mark_line(
            point=alt.OverlayMarkDef(size=36, color=tone), strokeWidth=2, color=tone
        )
    else:
        chart = base.mark_bar(size=40, color=_colors(theme)["second"], **BAR)
    return chart.properties(height=300)


def total_bars(rows: list[dict], theme: str | None = None) -> alt.Chart:
    """Predicted 28-day totals per product, largest first (predictions only)."""
    df = pd.DataFrame(rows)
    df["Label"] = df["Product ID"].map(product_names.label)
    return (
        alt.Chart(df)
        .mark_bar(color=_colors(theme)["second"], **BAR)
        .encode(
            y=alt.Y(
                "Label:N",
                sort=list(df["Label"]),
                title=None,
                # every product keeps its full name
                axis=alt.Axis(ticks=False, labelOverlap=False, labelLimit=340),
            ),
            x=alt.X("28-day total:Q", axis=_axis("Predicted units, 28-day total")),
            tooltip=[
                alt.Tooltip("Product:N"),
                alt.Tooltip("Product ID:N"),
                alt.Tooltip("Demand group:N"),
                alt.Tooltip("28-day total:Q", format=".1f"),
                alt.Tooltip("Average per day:Q", format=".2f"),
            ],
        )
        .properties(height=max(120, 24 * len(df)))
    )


# --- EDA page: the product charts of the report, with names (D-28) --------------------------------

GROUP_SHADES = {
    "light": ["#1f4e79", "#5b8dbf", "#a9c4e0"],  # high, medium, low: the shades of the report
    "dark": ["#b7d3f5", "#6ea8ea", "#2f6fb8"],
}


def item_bars(rows: list[dict], value: str, title: str, theme: str | None = None) -> alt.Chart:
    """One bar per product for a column of the EDA item table (`value`), largest first and
    shaded by demand group. The values are drawn as eda_summary.json holds them."""
    df = pd.DataFrame(rows)[["item_id", "demand_group", value]].sort_values(
        [value, "item_id"], ascending=[False, True]
    )
    df["Product"] = df["item_id"].map(product_names.name)
    df["Label"] = df["item_id"].map(product_names.label)
    groups = ["high", "medium", "low"]
    shades = GROUP_SHADES["dark" if theme == "dark" else "light"]
    return (
        alt.Chart(df)
        .mark_bar(**BAR)
        .encode(
            y=alt.Y(
                "Label:N",
                sort=list(df["Label"]),
                title=None,
                axis=alt.Axis(ticks=False, labelOverlap=False, labelLimit=340),
            ),
            x=alt.X(f"{value}:Q", axis=_axis(title)),
            color=alt.Color(
                "demand_group:N",
                sort=groups,
                scale=alt.Scale(domain=groups, range=shades),
                legend=alt.Legend(title="Demand group", orient="top"),
            ),
            tooltip=[
                alt.Tooltip("Product:N"),
                alt.Tooltip("item_id:N", title="Product ID"),
                alt.Tooltip("demand_group:N", title="Demand group"),
                alt.Tooltip(f"{value}:Q", title=title, format=".2f"),
            ],
        )
        .properties(height=max(120, 24 * len(df)))
    )
