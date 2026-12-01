"""One check for forecast files, shared by the Crew 2 runner and Gate 2 (P-09, P-10).

Two forecast files exist: `test_forecast.csv` (the final test window, scored once) and
`forecast.csv` (the 28 future days). Both hold predictions only. This module checks that a
file has exactly the documented columns and no actual-sales column, covers every scoped item
on every day of its window once, uses real dates inside the window, belongs to one run,
store and model, and holds finite predictions that are not negative. It returns the list of
problems (empty means valid) and never changes a file.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.data.cleaning import date_of_day
from src.data.scope import DataScope
from src.ml import train
from src.ml.windows import ForecastWindow, final_test_window, future_window

TEST = "test"
FUTURE = "future"
KINDS = (TEST, FUTURE)
MAX_LISTED = 5  # items or values named in one message
FORBIDDEN_NAMES = frozenset({"units_sold", "sales", "target", "y", "y_true"})


def expected_columns(kind: str) -> list[str]:
    """The documented columns of a forecast file."""
    _check_kind(kind)
    return list(train.TEST_FORECAST_COLUMNS if kind == TEST else train.FORECAST_COLUMNS)


def forbidden_columns(columns) -> list[str]:
    """Columns that would carry actual sales (never allowed in a forecast file)."""
    return [c for c in columns if "actual" in str(c).lower() or str(c).lower() in FORBIDDEN_NAMES]


def check_forecast_file(
    path: Path, scope: DataScope, kind: str, day_1: pd.Timestamp, run_id: str | None = None
) -> list[str]:
    """Check a forecast CSV; an unreadable or missing file is a problem, not an exception."""
    _check_kind(kind)
    path = Path(path)
    if not path.is_file():
        return [f"{path.name} is missing"]
    try:
        df = pd.read_csv(path, keep_default_na=False, na_values=[""], dtype={"forecast_date": str})
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        return [f"{path.name} cannot be read ({type(exc).__name__})"]
    return check_forecast(df, scope, kind, day_1, run_id)


def check_forecast(
    df: pd.DataFrame, scope: DataScope, kind: str, day_1: pd.Timestamp, run_id: str | None = None
) -> list[str]:
    """Problems found in a forecast table for the test window or the future window.

    `day_1` is the date of M5 day 1 (see `day_one`); it anchors the window dates. `run_id`, when given, must match the file's run_id column. The messages say what is wrong
    and for how many rows or items, never print row values.
    """
    _check_kind(kind)
    problems = _column_problems(df, kind)
    if problems:
        return problems  # the rest cannot be checked without the right columns
    if df.empty:
        return ["The forecast has no rows"]
    window = final_test_window(scope) if kind == TEST else future_window(scope)
    problems += _label_problems(df, scope, kind, run_id)
    problems += _prediction_problems(df)
    problems += _coverage_problems(df, scope, window, day_1)
    return problems


def _check_kind(kind: str) -> None:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, not {kind!r}")


def _column_problems(df: pd.DataFrame, kind: str) -> list[str]:
    problems = []
    forbidden = forbidden_columns(df.columns)
    if forbidden:
        problems.append(
            f"The forecast contains actual-sales column(s) {forbidden}; forecast files hold "
            "predictions only"
        )
    wanted = expected_columns(kind)
    missing = [c for c in wanted if c not in df.columns]
    extra = [c for c in df.columns if c not in wanted and c not in forbidden]
    if missing or extra:
        problems.append(
            f"Forecast columns differ from the interface: missing {missing}, extra {extra}"
        )
    elif not problems and list(df.columns) != wanted:
        problems.append(f"Forecast columns are in the wrong order: expected {wanted}")
    return problems


def _label_problems(df: pd.DataFrame, scope: DataScope, kind: str, run_id: str | None) -> list[str]:
    problems = []
    singles = ["run_id", "store_id", "model"] + (["model_version"] if kind == FUTURE else [])
    for column in singles:
        values = df[column]
        if values.isna().any() or (values.astype(str).str.strip() == "").any():
            problems.append(f"Column {column} has empty values")
        elif values.nunique() != 1:
            problems.append(f"Column {column} must hold one value, found {values.nunique()}")
    if "run_id" in df and df["run_id"].nunique() == 1:
        found = str(df["run_id"].iloc[0])
        if run_id is not None and found != run_id:
            problems.append(f"The forecast belongs to run {found}, not run {run_id}")
        if kind == FUTURE and df["model_version"].nunique() == 1 and df["model"].nunique() == 1:
            wanted = train.model_version(str(df["model"].iloc[0]), scope.last_day, found)
            if str(df["model_version"].iloc[0]) != wanted:
                problems.append("model_version does not match the model, training day and run")
    if df["store_id"].nunique() == 1 and str(df["store_id"].iloc[0]) != scope.store_id:
        problems.append(f"The forecast store differs from the scope store {scope.store_id}")
    return problems


def _prediction_problems(df: pd.DataFrame) -> list[str]:
    values = pd.to_numeric(df["predicted_units"], errors="coerce").to_numpy(dtype=float)
    problems = []
    n_bad = int((~np.isfinite(values)).sum())
    if n_bad:
        problems.append(f"{n_bad} prediction(s) are missing or not finite")
    n_negative = int((values[np.isfinite(values)] < 0).sum())
    if n_negative:
        problems.append(f"{n_negative} prediction(s) are negative")
    return problems


def _coverage_problems(
    df: pd.DataFrame, scope: DataScope, window: ForecastWindow, day_1: pd.Timestamp
) -> list[str]:
    problems = []
    unknown = sorted(set(df["item_id"].astype(str)) - set(scope.item_ids))
    absent = sorted(set(scope.item_ids) - set(df["item_id"].astype(str)))
    if unknown:
        problems.append(f"Items not in the approved scope: {unknown[:MAX_LISTED]}")
    if absent:
        problems.append(f"Scope items without a forecast: {absent[:MAX_LISTED]}")
    dates = pd.to_datetime(df["forecast_date"], format="%Y-%m-%d", errors="coerce")
    if dates.isna().any():
        problems.append(f"{int(dates.isna().sum())} forecast_date value(s) are not valid dates")
    duplicates = int(df.duplicated(subset=["item_id", "forecast_date"]).sum())
    if duplicates:
        problems.append(f"{duplicates} duplicate item-day row(s)")
    window_dates = pd.date_range(date_of_day(day_1, window.first_day), periods=window.n_days)
    valid = dates.dropna()
    outside = int((~valid.isin(window_dates)).sum())
    if outside:
        problems.append(
            f"{outside} row(s) are outside the {window.name} window "
            f"({window_dates[0].date()} to {window_dates[-1].date()})"
        )
    expected = {(i, d) for i in scope.item_ids for d in window_dates}
    found = set(zip(df["item_id"].astype(str), dates, strict=True))
    n_missing = len(expected - found)
    if n_missing:
        problems.append(f"{n_missing} item-day(s) of the {window.name} window have no forecast")
    return problems


def day_one(features: pd.DataFrame) -> pd.Timestamp:
    """The date of M5 day 1, read from a features table (its `date` and `day` columns)."""
    row = features.iloc[0]
    return pd.Timestamp(row["date"]) - pd.Timedelta(days=int(row["day"]) - 1)
