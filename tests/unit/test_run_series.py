"""The narrow aggregator (D-27): daily sums only, one run's own file, never reachable from agents."""

from __future__ import annotations

import ast
import shutil
from pathlib import Path

import pandas as pd
import pytest

from src.repositories import run_artifacts as ra
from src.repositories import run_series as rs
from tests.conftest import symlink_or_skip

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def run_dir(crew2_golden: Path, tmp_path: Path) -> Path:
    target = tmp_path / "runs" / crew2_golden.name
    shutil.copytree(crew2_golden, target)
    return target


def load(run_dir: Path) -> ra.RunArtifacts:
    return ra.load_run(run_dir.name, run_dir.parent)


def clean(run_dir: Path) -> pd.DataFrame:
    return pd.read_csv(run_dir / "clean_data.csv", parse_dates=["date"])


def window(run_dir: Path, days: int = 28) -> tuple[pd.Timestamp, pd.Timestamp]:
    last = clean(run_dir)["date"].max()
    return last - pd.Timedelta(days=days - 1), last


def manual_sums(run_dir: Path, items: list[str], first, last) -> list[float]:
    table = clean(run_dir)
    chosen = table[table["item_id"].isin(items) & table["date"].between(first, last)]
    return chosen.groupby("date")["units_sold"].sum().sort_index().tolist()


def items_of(run_dir: Path) -> list[str]:
    return sorted(clean(run_dir)["item_id"].unique())


# ------------------------------------------------------------------------------- the sums


def test_the_sums_equal_a_manual_computation(run_dir):
    items = items_of(run_dir)
    first, last = window(run_dir)
    result = rs.daily_sales(load(run_dir), items, first, last)
    assert list(result.columns) == ["date", "units"] and len(result) == 28
    assert result["units"].tolist() == manual_sums(run_dir, items, first, last)
    assert result["date"].is_monotonic_increasing


def test_a_subset_and_a_single_product_are_summed_over_the_chosen_products_only(run_dir):
    items = items_of(run_dir)
    first, last = window(run_dir)
    for chosen in (items[:2], items[:1], [items[-1]]):
        result = rs.daily_sales(load(run_dir), chosen, first, last)
        assert result["units"].tolist() == manual_sums(run_dir, chosen, first, last)


def test_duplicate_ids_do_not_double_count(run_dir):
    items = items_of(run_dir)
    first, last = window(run_dir, 10)
    twice = rs.daily_sales(load(run_dir), [items[0], items[0]], first, last)
    once = rs.daily_sales(load(run_dir), [items[0]], first, last)
    assert twice.equals(once)


def test_the_result_has_no_item_column_and_one_row_per_day_whatever_the_products(run_dir):
    items = items_of(run_dir)
    first, last = window(run_dir)
    result = rs.daily_sales(load(run_dir), items, first, last)
    assert "item_id" not in result.columns and len(result) == 28 < len(clean(run_dir))


def test_text_dates_and_timestamps_are_both_accepted(run_dir):
    items = items_of(run_dir)
    first, last = window(run_dir, 7)
    a = rs.daily_sales(load(run_dir), items, first, last)
    b = rs.daily_sales(load(run_dir), items, f"{first:%Y-%m-%d}", f"{last:%Y-%m-%d}")
    assert a.equals(b)


# ------------------------------------------------------------------- the request is bounded


@pytest.mark.parametrize(
    "bad",
    [[], "FOODS_1_001", None, ["../x"], ["a b"], ["foods_1_001"], ["X\n"], [""], [1], ["A" * 41]],
)
def test_invalid_product_lists_are_refused(run_dir, bad):
    first, last = window(run_dir, 5)
    with pytest.raises(rs.SeriesError):
        rs.daily_sales(load(run_dir), bad, first, last)


def test_too_many_products_and_unknown_products_are_refused(run_dir):
    first, last = window(run_dir, 5)
    with pytest.raises(rs.SeriesError, match="between 1 and"):
        rs.daily_sales(load(run_dir), [f"P_{i}" for i in range(rs.MAX_ITEMS + 1)], first, last)
    with pytest.raises(rs.SeriesError, match="not in this run's data"):
        rs.daily_sales(load(run_dir), ["FOODS_9_999"], first, last)


def test_the_window_is_bounded_and_ordered(run_dir):
    items = items_of(run_dir)
    last = clean(run_dir)["date"].max()
    with pytest.raises(rs.SeriesError, match="limited to"):
        rs.daily_sales(load(run_dir), items, last - pd.Timedelta(days=rs.MAX_DAYS), last)
    assert (
        len(rs.daily_sales(load(run_dir), items, last - pd.Timedelta(days=rs.MAX_DAYS - 1), last))
        == rs.MAX_DAYS
    )
    with pytest.raises(rs.SeriesError, match="must not be after"):
        rs.daily_sales(load(run_dir), items, last, last - pd.Timedelta(days=1))
    with pytest.raises(rs.SeriesError):
        rs.daily_sales(load(run_dir), items, "not a date", last)


def test_a_window_with_missing_days_is_an_error_not_a_short_chart(run_dir):
    items = items_of(run_dir)
    last = clean(run_dir)["date"].max()
    with pytest.raises(rs.SeriesError, match="of the 8 requested days"):
        rs.daily_sales(load(run_dir), items, last, last + pd.Timedelta(days=7))


# ------------------------------------------------------------------------ the file is checked


def test_a_missing_file_is_an_error_message(run_dir):
    (run_dir / "clean_data.csv").unlink()
    with pytest.raises(rs.SeriesError, match="not available for this run"):
        rs.daily_sales(load(run_dir), ["FOODS_1_001"], "2011-06-01", "2011-06-02")


def test_negative_missing_or_unreadable_sales_are_errors(run_dir):
    items = items_of(run_dir)
    first, last = window(run_dir, 5)
    table = clean(run_dir)
    for bad in (-3, float("nan"), float("inf")):
        broken = table.copy()
        broken["units_sold"] = broken["units_sold"].astype(float)
        broken.loc[0, "units_sold"] = bad
        broken.to_csv(run_dir / "clean_data.csv", index=False)
        with pytest.raises(rs.SeriesError, match="missing, non-finite or negative"):
            rs.daily_sales(load(run_dir), items, first, last)
    (run_dir / "clean_data.csv").write_bytes(b"\xff\xfe\x00")
    with pytest.raises(rs.SeriesError):
        rs.daily_sales(load(run_dir), items, first, last)
    (run_dir / "clean_data.csv").write_text("item_id,date\nA,2011-01-01\n", encoding="utf-8")
    with pytest.raises(rs.SeriesError):
        rs.daily_sales(load(run_dir), items, first, last)


# -------------------------------------------------------------------------- run isolation


def test_only_the_given_runs_own_file_is_read(crew2_golden, tmp_path):
    runs = tmp_path / "runs"
    for name, extra in (("20261201-120000-aaaaaa", 0), ("20261201-120000-bbbbbb", 7)):
        shutil.copytree(crew2_golden, runs / name)
        table = pd.read_csv(runs / name / "clean_data.csv")
        table["units_sold"] = table["units_sold"] + extra
        table.to_csv(runs / name / "clean_data.csv", index=False)
    a, b = ra.load_run("20261201-120000-aaaaaa", runs), ra.load_run("20261201-120000-bbbbbb", runs)
    items = items_of(runs / "20261201-120000-aaaaaa")
    first, last = window(runs / "20261201-120000-aaaaaa", 5)
    sums_a = rs.daily_sales(a, items, first, last)["units"]
    sums_b = rs.daily_sales(b, items, first, last)["units"]
    assert (sums_b - sums_a == 7 * len(items)).all()


def test_a_symlink_or_a_path_outside_the_run_folder_is_refused(run_dir, tmp_path):
    outside = tmp_path / "elsewhere.csv"
    shutil.copy(run_dir / "clean_data.csv", outside)
    (run_dir / "clean_data.csv").unlink()
    symlink_or_skip(run_dir / "clean_data.csv", outside)
    with pytest.raises(rs.SeriesError, match="regular file inside the run folder"):
        rs.daily_sales(load(run_dir), ["FOODS_1_001"], "2011-06-01", "2011-06-02")


def test_a_run_object_that_does_not_match_its_folder_is_refused(run_dir):
    loaded = load(run_dir)
    forged = ra.RunArtifacts("20261201-999999-forged", loaded.path, None, {})
    with pytest.raises(rs.SeriesError, match="does not match"):
        rs.daily_sales(forged, ["FOODS_1_001"], "2011-06-01", "2011-06-02")
    with pytest.raises(rs.SeriesError, match="loaded run is required"):
        rs.daily_sales(str(run_dir), ["FOODS_1_001"], "2011-06-01", "2011-06-02")  # type: ignore[arg-type]


def test_the_generic_readers_still_cannot_open_the_clean_data(run_dir):
    loaded = load(run_dir)
    with pytest.raises(ValueError):
        loaded.text("clean_data.csv")
    assert "clean_data.csv" in ra.NEVER_READ


# ------------------------------------------ not reachable from agents, tools, crews or the Flow


def importers() -> list[str]:
    found = []
    for path in ROOT.rglob("*.py"):
        parts = path.relative_to(ROOT).parts
        if (
            parts[0] in {".venv", "artifacts", "tests", "node_modules"}
            or path.name == "run_series.py"
        ):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if "run_series" in node.module or any(a.name == "run_series" for a in node.names):
                    found.append(path.relative_to(ROOT).as_posix())
            elif isinstance(node, ast.Import) and any("run_series" in a.name for a in node.names):
                found.append(path.relative_to(ROOT).as_posix())
    return sorted(set(found))


def test_only_the_streamlit_pages_import_the_aggregator():
    allowed = {"app/views/model_evaluation.py", "app/views/forecast.py"}
    assert set(importers()) <= allowed
    assert not [f for f in importers() if f.startswith("src/")]


@pytest.mark.parametrize("folder", ["tools", "agents", "crews", "flows", "ml", "data", "utils"])
def test_no_agent_tool_crew_flow_or_ml_code_mentions_the_aggregator(folder):
    for path in (ROOT / "src" / folder).rglob("*.py"):
        assert "run_series" not in path.read_text(encoding="utf-8"), path.name


def test_the_import_scan_really_sees_the_page_that_uses_the_aggregator():
    assert "app/views/model_evaluation.py" in importers()  # the scan is not vacuous
