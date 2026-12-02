"""Daily sales sums for the local charts of the forecasting pages (D-27, amends D-12; T-04).

The screens never open `clean_data.csv` through the generic readers (`NEVER_READ` in
`run_artifacts.py` is unchanged). This module is the single, narrow exception: for one run it reads
only `<run folder>/clean_data.csv` and returns the SUM of `units_sold` per day over the chosen
products, for a bounded date window (`MAX_DAYS`). It returns dates and sums, never item rows and
never the file; a chart shows the sums, and nothing here is a table or a download of sales.

Rules (tested):
- used only by the Streamlit pages; no agent, tool, crew, Flow or ML code may import it (T-04
  condition 6: LLMs get summaries and metrics, not rows);
- run isolation: it takes a loaded `RunArtifacts` (a validated run id), reads only that run's own
  file, and refuses a symlink or a path that leaves the run folder;
- it never raises on bad input but `SeriesError`, and an unreadable or inconsistent file is an
  error message, not an empty chart.

Charts send their values to the browser even without a download button, so the absence of a
download button is not a data-protection guarantee. The pages are for local project use only
(D-27); a public deployment needs a fresh T-04 review (D-17).
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence

import pandas as pd

from src.repositories.run_artifacts import RunArtifacts

ALLOWED_FILE = "clean_data.csv"
MAX_DAYS = 120  # the history window (84 days) and the test window (28 days) fit in it
MAX_ITEMS = 200
ITEM_ID = re.compile(r"^[A-Z0-9][A-Z0-9_]{0,39}\Z")
COLUMNS = ["item_id", "date", "units_sold"]


class SeriesError(Exception):
    """The daily sums cannot be computed safely (bad request, or an unusable file)."""


def daily_sales(
    run: RunArtifacts,
    item_ids: Sequence[str],
    first_date: str | pd.Timestamp,
    last_date: str | pd.Timestamp,
) -> pd.DataFrame:
    """Sum of `units_sold` per day over `item_ids` from `first_date` to `last_date` (inclusive).

    Returns a table with the columns `date` and `units` (one row per day, sorted); every day of the
    window must have sales rows. Raises SeriesError for an invalid request or file.
    """
    items = _items(item_ids)
    first, last = _window(first_date, last_date)
    path = _own_file(run)
    try:
        table = pd.read_csv(path, usecols=COLUMNS, dtype={"item_id": str}, parse_dates=["date"])
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        raise SeriesError(f"{ALLOWED_FILE} cannot be read ({type(exc).__name__})") from exc
    units = pd.to_numeric(table["units_sold"], errors="coerce")
    if units.isna().any() or not units.map(math.isfinite).all() or (units < 0).any():
        raise SeriesError(f"{ALLOWED_FILE} has missing, non-finite or negative units_sold")
    known = set(table["item_id"])
    unknown = sorted(set(items) - known)
    if unknown:
        raise SeriesError(f"Products not in this run's data: {unknown[:5]}")
    chosen = table[
        table["item_id"].isin(items) & (table["date"] >= first) & (table["date"] <= last)
    ].assign(units_sold=units)
    sums = chosen.groupby("date", as_index=False)["units_sold"].sum().sort_values("date")
    sums = sums.rename(columns={"units_sold": "units"}).reset_index(drop=True)
    expected = (last - first).days + 1
    if len(sums) != expected:
        raise SeriesError(f"Sales cover {len(sums)} of the {expected} requested days")
    return sums[["date", "units"]]


def _items(item_ids: Sequence[str]) -> list[str]:
    if isinstance(item_ids, str) or not isinstance(item_ids, Sequence):
        raise SeriesError("item_ids must be a list of product ids")
    items = list(dict.fromkeys(item_ids))
    if not items or len(items) > MAX_ITEMS:
        raise SeriesError(f"Choose between 1 and {MAX_ITEMS} products")
    bad = [i for i in items if not isinstance(i, str) or not ITEM_ID.match(i)]
    if bad:
        raise SeriesError(f"Invalid product id(s): {[str(b)[:20] for b in bad[:3]]}")
    return items


def _window(first_date, last_date) -> tuple[pd.Timestamp, pd.Timestamp]:
    try:
        first, last = pd.Timestamp(first_date).normalize(), pd.Timestamp(last_date).normalize()
    except (ValueError, TypeError) as exc:
        raise SeriesError("Invalid date window") from exc
    if pd.isna(first) or pd.isna(last) or first > last:
        raise SeriesError("The first date must not be after the last date")
    if (last - first).days + 1 > MAX_DAYS:
        raise SeriesError(f"The window is limited to {MAX_DAYS} days")
    return first, last


def _own_file(run: RunArtifacts):
    """This run's own clean_data.csv: inside its folder, not a symlink, and the run is the one named."""
    if not isinstance(run, RunArtifacts):
        raise SeriesError("A loaded run is required")
    path = run.path / ALLOWED_FILE
    if run.path.name != run.run_id:
        raise SeriesError("The run folder does not match the run id")
    if not path.is_file():
        raise SeriesError(f"{ALLOWED_FILE} is not available for this run")
    if path.is_symlink() or path.resolve().parent != run.path.resolve():
        raise SeriesError(f"{ALLOWED_FILE} must be a regular file inside the run folder")
    return path
