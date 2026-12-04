"""The copy of the EDA report that the app shows, with names (D-28).

eda_report.html stays as the pipeline wrote it, and it is what the download offers. For the
screen only, the codes get names: the store line and tables (`product_names.name_report`),
and the pictures that print codes are drawn again here from the same values in
eda_summary.json. A picture whose values the summary does not hold is left as it is.
"""

from __future__ import annotations

import base64
import html
import io
import re

from matplotlib.figure import Figure

from app import product_names

# Titles written by src/data/eda.py; the colors and orders are the report's own.
AVERAGE = "Average daily units per item, by demand group"
ZERO_DAYS = "Share of zero-sales days per item"
SNAP = "SNAP days and event days"
MONTHLY = "Monthly average daily units per item, by category"
SHADES = {"high": "#1f4e79", "medium": "#5b8dbf", "low": "#a9c4e0"}
DARK, LIGHT = SHADES["high"], SHADES["low"]


def item_figure(items: list[dict], column: str, axis_title: str) -> Figure:
    """One bar per product, top to bottom in the order of the report, shaded by demand group."""
    fig = Figure(figsize=(10, 5.6))
    ax = fig.subplots()
    positions = range(len(items))
    ax.barh(
        positions,
        [row[column] for row in items],
        color=[SHADES.get(row["demand_group"], DARK) for row in items],
    )
    ax.set_yticks(positions, [product_names.label(row["item_id"]) for row in items])
    ax.invert_yaxis()
    ax.tick_params(labelsize=8)
    ax.set_xlabel(axis_title)
    return fig


def snap_figure(snap: list[dict], events: list[dict]) -> Figure:
    """The report's two panels: SNAP days by category, and event days by type."""
    fig = Figure(figsize=(10, 3.6))
    left, right = fig.subplots(1, 2)
    x = range(len(snap))
    left.bar([i - 0.2 for i in x], [r["with"] for r in snap], 0.4, label="SNAP day", color=DARK)
    left.bar(
        [i + 0.2 for i in x], [r["without"] for r in snap], 0.4, label="other day", color=LIGHT
    )
    names = [product_names.category_label(r["segment"]).replace(" (", "\n(") for r in snap]
    left.set_xticks(list(x), names)
    left.set_title("SNAP vs other days, by category", fontsize=10)
    left.legend(fontsize=8)
    right.bar(
        [r["event_type"] for r in events],
        [r["avg_daily_units_per_item"] for r in events],
        color=[LIGHT] + [DARK] * (len(events) - 1),
    )
    right.set_title("Event days by type vs days without an event", fontsize=10)
    for ax in (left, right):
        ax.tick_params(labelsize=8)
        ax.set_ylabel("units per item per day")
    return fig


def _png(fig: Figure) -> str:
    fig.tight_layout()
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=90, bbox_inches="tight")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def _figures(tables: dict) -> dict[str, Figure]:
    """The pictures that can be drawn again from the summary's tables (others are left out)."""
    drawn: dict[str, Figure] = {}
    for title, column, axis_title in (
        (AVERAGE, "avg_daily_units", "units per day"),
        (ZERO_DAYS, "zero_sales_share_pct", "% of days with 0 units"),
    ):
        try:
            drawn[title] = item_figure(tables["items"], column, axis_title)
        except (KeyError, TypeError, ValueError):
            pass
    try:
        drawn[SNAP] = snap_figure(tables["snap"], tables["event_types"])
    except (KeyError, TypeError, ValueError, AttributeError):
        pass
    return drawn


def _replace_picture(report: str, title: str, png: str) -> str:
    start = f"<img alt='{html.escape(title)}' src='data:image/png;base64,"
    pattern = re.escape(start) + r"[A-Za-z0-9+/=]*'"
    return re.sub(pattern, lambda _: f"{start}{png}'", report, count=1)


def _explain_codes(report: str) -> str:
    """The monthly chart keeps its legend of codes, so its caption says what they are."""
    start = report.find(f"<h3>{html.escape(MONTHLY)}</h3>")
    end = report.find("</figcaption>", start)
    if start < 0 or end < 0:
        return report
    codes = ", ".join(f"{code} = {name}" for code, name in product_names.CATEGORY_NAMES.items())
    return report[:end] + html.escape(f" In the legend: {codes}.") + report[end:]


def displayed_report(report: str, summary: dict | None) -> str:
    """The report as the app shows it; the original text is not changed."""
    tables = (summary or {}).get("tables")
    if isinstance(tables, dict):
        for title, figure in _figures(tables).items():
            report = _replace_picture(report, title, _png(figure))
    return product_names.name_report(_explain_codes(report))
