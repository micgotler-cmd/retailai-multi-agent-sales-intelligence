"""Tests for the shared forecast-file check (used by the Crew 2 runner and, later, Gate 2)."""

from __future__ import annotations

import pandas as pd
import pytest

from src.ml import outputs_check as oc
from src.ml import train
from src.ml.windows import final_test_window, future_window
from tests.conftest import ITEMS, STORE, make_scope
from tests.ml_data import DAY_1, day_date

RUN = "run-1"


@pytest.fixture
def scope():
    return make_scope()


def forecast(scope, kind=oc.FUTURE, run_id=RUN, model="ridge", value=2.0) -> pd.DataFrame:
    window = future_window(scope) if kind == oc.FUTURE else final_test_window(scope)
    rows = [
        {
            "run_id": run_id,
            "store_id": STORE,
            "item_id": item,
            "forecast_date": day_date(day).strftime("%Y-%m-%d"),
            "model": model,
            "predicted_units": value,
        }
        for item in scope.item_ids
        for day in range(window.first_day, window.last_day + 1)
    ]
    table = pd.DataFrame(rows)
    if kind == oc.FUTURE:
        table["model_version"] = train.model_version(model, scope.last_day, run_id)
    return table[oc.expected_columns(kind)]


def check(table, scope, kind=oc.FUTURE, run_id=RUN):
    return oc.check_forecast(table, scope, kind, DAY_1, run_id)


def has(problems: list[str], text: str) -> bool:
    return any(text in p for p in problems)


@pytest.mark.parametrize("kind", oc.KINDS)
def test_a_valid_forecast_has_no_problems(scope, kind):
    assert check(forecast(scope, kind), scope, kind) == []


def test_zero_predictions_are_valid(scope):
    assert check(forecast(scope, value=0.0), scope) == []


def test_day_one_comes_from_the_features_table():
    features = pd.DataFrame({"date": [day_date(5)], "day": [5]})
    assert oc.day_one(features) == DAY_1


def test_unknown_kind_is_a_programming_error(scope):
    with pytest.raises(ValueError):
        oc.check_forecast(forecast(scope), scope, "past", DAY_1)


# --- columns and forbidden actual-sales columns ------------------------------------------------


@pytest.mark.parametrize("name", ["actual_units", "Actual", "units_sold", "sales", "y_true"])
def test_actual_sales_columns_are_forbidden(scope, name):
    table = forecast(scope).assign(**{name: 1})
    problems = check(table, scope)
    assert has(problems, "actual-sales column")


def test_a_missing_column_is_reported_and_stops_further_checks(scope):
    problems = check(forecast(scope).drop(columns="model_version"), scope)
    assert has(problems, "missing ['model_version']") and len(problems) == 1


def test_extra_and_misordered_columns(scope):
    table = forecast(scope)
    assert has(check(table.assign(note="x"), scope), "extra ['note']")
    assert has(check(table[table.columns[::-1]], scope), "wrong order")


def test_test_forecast_has_no_model_version_column(scope):
    table = forecast(scope, oc.TEST)
    assert has(check(table.assign(model_version="x"), scope, oc.TEST), "extra ['model_version']")


# --- coverage, dates, items, duplicates ----------------------------------------------------------


def test_missing_item_days_are_reported(scope):
    table = forecast(scope).iloc[3:]
    assert has(check(table, scope), "3 item-day(s) of the future window have no forecast")


def test_a_missing_item_is_reported(scope):
    table = forecast(scope)
    problems = check(table[table["item_id"] != ITEMS[0]], scope)
    assert has(problems, f"Scope items without a forecast: ['{ITEMS[0]}']")


def test_unknown_items_are_reported(scope):
    table = forecast(scope)
    table.loc[0, "item_id"] = "FOODS_9_999"
    assert has(check(table, scope), "Items not in the approved scope: ['FOODS_9_999']")


def test_duplicates_are_reported(scope):
    table = forecast(scope)
    problems = check(pd.concat([table, table.iloc[[0]]]), scope)
    assert has(problems, "1 duplicate item-day row(s)")


def test_dates_outside_the_window_are_reported(scope):
    table = forecast(scope)
    table.loc[0, "forecast_date"] = day_date(future_window(scope).last_day + 1).strftime("%Y-%m-%d")
    problems = check(table, scope)
    assert has(problems, "1 row(s) are outside the future window")
    assert has(problems, "1 item-day(s)")  # and the replaced day has no forecast


def test_the_test_window_is_not_accepted_as_the_future_window(scope):
    table = forecast(scope, oc.TEST).assign(model_version="x")
    assert has(check(table, scope), "outside the future window")


def test_invalid_dates_are_reported(scope):
    table = forecast(scope)
    table.loc[0, "forecast_date"] = "not-a-date"
    assert has(check(table, scope), "not valid dates")


def test_a_short_window_is_reported(scope):
    table = forecast(scope)
    last = day_date(future_window(scope).last_day).strftime("%Y-%m-%d")
    problems = check(table[table["forecast_date"] != last], scope)
    assert has(problems, f"{len(ITEMS)} item-day(s)")


# --- predictions ---------------------------------------------------------------------------------


def test_missing_predictions_are_reported(scope):
    table = forecast(scope)
    table.loc[[0, 1], "predicted_units"] = [float("nan"), float("inf")]
    assert has(check(table, scope), "2 prediction(s) are missing or not finite")


def test_negative_predictions_are_reported(scope):
    table = forecast(scope)
    table.loc[0, "predicted_units"] = -0.1
    assert has(check(table, scope), "1 prediction(s) are negative")


def test_text_predictions_are_reported(scope):
    table = forecast(scope).astype({"predicted_units": object})
    table.loc[0, "predicted_units"] = "abc"
    assert has(check(table, scope), "missing or not finite")


# --- labels --------------------------------------------------------------------------------------


def test_another_runs_forecast_is_rejected(scope):
    assert has(check(forecast(scope, run_id="other"), scope), "belongs to run other, not run run-1")


def test_without_a_run_id_only_consistency_is_checked(scope):
    assert check(forecast(scope, run_id="other"), scope, run_id=None) == []


def test_mixed_labels_are_reported(scope):
    table = forecast(scope)
    table.loc[0, "model"] = "random_forest"
    table.loc[1, "store_id"] = "TX_1"
    problems = check(table, scope)
    assert has(problems, "Column model must hold one value")
    assert has(problems, "Column store_id must hold one value")


def test_the_store_must_be_the_scope_store(scope):
    table = forecast(scope).assign(store_id="TX_1")
    assert has(check(table, scope), f"differs from the scope store {STORE}")


def test_empty_labels_are_reported(scope):
    table = forecast(scope)
    table.loc[0, "model"] = ""
    assert has(check(table, scope), "Column model has empty values")


def test_model_version_must_match_model_day_and_run(scope):
    table = forecast(scope).assign(model_version="ridge-d1-wrong")
    assert has(check(table, scope), "model_version does not match")


def test_an_empty_forecast_is_rejected(scope):
    assert check(forecast(scope).iloc[:0], scope) == ["The forecast has no rows"]


# --- files ---------------------------------------------------------------------------------------


def test_a_valid_file_passes_and_a_missing_one_is_a_problem(scope, tmp_path):
    path = tmp_path / "forecast.csv"
    forecast(scope).to_csv(path, index=False)
    assert oc.check_forecast_file(path, scope, oc.FUTURE, DAY_1, RUN) == []
    assert oc.check_forecast_file(tmp_path / "none.csv", scope, oc.FUTURE, DAY_1) == [
        "none.csv is missing"
    ]


def test_an_unreadable_file_is_a_problem_not_an_exception(scope, tmp_path):
    path = tmp_path / "forecast.csv"
    path.write_bytes(b"\xff\xfe\x00bad")
    problems = oc.check_forecast_file(path, scope, oc.FUTURE, DAY_1)
    assert problems and "forecast.csv" in problems[0]


def test_a_real_empty_cell_in_a_file_is_a_missing_prediction(scope, tmp_path):
    path = tmp_path / "forecast.csv"
    table = forecast(scope)
    table.loc[0, "predicted_units"] = None
    table.to_csv(path, index=False)
    problems = oc.check_forecast_file(path, scope, oc.FUTURE, DAY_1, RUN)
    assert has(problems, "1 prediction(s) are missing or not finite")
