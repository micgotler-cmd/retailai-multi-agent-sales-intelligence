"""Display rows of the Model Evaluation page: values copied from metrics.json, never mixed across
backtest, final test and refit (P-13)."""

from __future__ import annotations

import pytest

from app import tables
from src.ml import evaluation_text
from tests.ml_data import sample_metrics


@pytest.fixture
def metrics() -> dict:
    return sample_metrics()


def fact(metrics: dict, text: str) -> dict:
    return next(f for f in evaluation_text.build_facts(metrics) if text in f["definition"])


def test_model_names_match_the_evaluation_facts():
    assert tables.MODEL_NAMES == evaluation_text.MODEL_NAMES


def test_the_improvement_is_the_value_of_the_cited_evaluation_facts(metrics):
    gain = tables.improvement(metrics)
    assert gain["model"] == metrics["test"]["overall"]["mae"]
    assert gain["baseline"] == metrics["test"]["seasonal_naive"]["overall"]["mae"]
    assert gain["absolute"] == metrics["test"]["improvement_over_baseline_mae"]
    assert round(gain["percent"], 1) == round(
        fact(metrics, "improvement over Seasonal Naive, in percent")["value"], 1
    )


def test_improvement_with_a_zero_baseline_does_not_divide_by_zero(metrics):
    metrics["test"]["seasonal_naive"]["overall"]["mae"] = 0.0
    assert tables.improvement(metrics)["percent"] == 0.0


def test_backtest_rows_hold_the_three_models_in_a_fixed_order_with_their_windows(metrics):
    rows = tables.backtest_rows(metrics)
    assert [r["Model"] for r in rows] == ["Seasonal Naive", "Ridge", "Random Forest"]
    for row, key in zip(rows, tables.BACKTEST_ORDER, strict=True):
        backtest = metrics["models"][key]["backtest"]
        assert row["Mean MAE"] == backtest["mean_overall"]["mae"]
        assert row["Mean RMSE"] == backtest["mean_overall"]["rmse"]
        window_values = [v for k, v in row.items() if k.startswith("MAE ")]
        assert window_values == [w["overall"]["mae"] for w in backtest["windows"]]
    assert len([k for k in rows[0] if k.startswith("MAE ")]) == 3


def test_window_labels_and_the_long_form_use_the_same_dates(metrics):
    labels = tables.window_labels(metrics)
    assert [name for name, _ in labels] == ["backtest_1", "backtest_2", "backtest_3"]
    long = tables.backtest_window_rows(metrics)
    assert len(long) == 9 and {r["Window"] for r in long} == {"Window 1", "Window 2", "Window 3"}
    assert {r["Dates"] for r in long} == {label for _, label in labels}  # the dates stay available
    assert all(" to " in label for _, label in labels)


def test_candidates_are_all_listed_best_first_and_are_backtest_scores(metrics):
    rows = tables.candidate_rows(metrics)
    assert len(rows) == metrics["selection"]["n_candidates"]
    maes = [r["Mean MAE"] for r in rows]
    assert maes == sorted(maes)
    assert rows[0]["Mean MAE"] == min(
        c["mean_overall"]["mae"] for c in metrics["backtest_candidates"]
    )


def test_the_final_test_holds_the_selected_model_and_the_baseline_only(metrics):
    rows = tables.test_rows(metrics)
    assert [r["Model"] for r in rows] == [
        tables.model_name(metrics["selected_model"]),
        "Seasonal Naive",
    ]
    other = "Random Forest" if metrics["selected_model"] == "ridge" else "Ridge"
    assert other not in str(rows)  # the non-selected model was never scored on the test window
    assert rows[0]["MAE"] == metrics["test"]["overall"]["mae"]
    assert rows[1]["RMSE"] == metrics["test"]["seasonal_naive"]["overall"]["rmse"]


def test_group_rows_follow_the_fixed_order_and_carry_both_models_and_both_metrics(metrics):
    rows = tables.group_rows(metrics)
    assert [r["Demand group"] for r in rows] == [
        g for g in tables.GROUPS if g in metrics["test"]["per_demand_group"]
    ]
    model = tables.model_name(metrics["selected_model"])
    for row in rows:
        ours = metrics["test"]["per_demand_group"][row["Demand group"]]
        theirs = metrics["test"]["seasonal_naive"]["per_demand_group"][row["Demand group"]]
        assert (row[f"{model} MAE"], row[f"{model} RMSE"]) == (ours["mae"], ours["rmse"])
        assert (row["Seasonal Naive MAE"], row["Seasonal Naive RMSE"]) == (
            theirs["mae"],
            theirs["rmse"],
        )
        assert row["Products"] == ours["n_items"]
    assert len(tables.group_chart_rows(metrics)) == 2 * len(rows)


def test_item_rows_cover_every_product_sorted_with_their_group(metrics):
    rows = tables.item_rows(metrics)
    items = [r["Product"] for r in rows]
    assert items == sorted(metrics["test"]["per_item"]) and len(items) == metrics["n_items"]
    assert {r["Product"]: r["Demand group"] for r in rows} == tables.item_groups(metrics)


def test_nothing_in_the_rows_comes_from_the_refit(metrics):
    metrics["refit"]["overall"] = {"mae": 999.0, "rmse": 999.0}  # must never be shown
    shown = (
        str(tables.backtest_rows(metrics))
        + str(tables.test_rows(metrics))
        + str(tables.group_rows(metrics))
    )
    assert "999" not in shown


def test_hyperparameter_text(metrics):
    assert tables.hyperparameters({"alpha": 100.0}) == "alpha = 100.0"
    assert tables.hyperparameters({}) == "none"
    assert tables.model_name("unknown_model") == "unknown_model"


# ---------------------------------------------------------------- verdict (redesign E-9)


def verdict_metrics() -> dict:
    ours = {"A": 1.0, "B": 2.0, "C": 3.0, "D": 4.0}
    base = {"A": 2.0, "B": 1.0, "C": 3.0, "D": 5.0}
    return {
        "selected_model": "ridge",
        "test": {
            "overall": {"mae": 2.0},
            "improvement_over_baseline_mae": 0.5,
            "per_item": {k: {"mae": v} for k, v in ours.items()},
            "seasonal_naive": {
                "overall": {"mae": 2.5},
                "per_item": {k: {"mae": v} for k, v in base.items()},
            },
        },
    }


def test_the_verdict_counts_products_from_the_saved_scores():
    from app import tables

    v = tables.verdict(verdict_metrics())
    assert (v["lower"], v["higher"], v["equal"], v["products"]) == (2, 1, 1, 4)
    assert v["model"] == "Ridge" and v["model_mae"] == 2.0 and v["baseline"] == 2.5
    assert v["percent"] == pytest.approx(20.0)


def test_the_verdict_sentence_and_its_unvalidated_label():
    from app import tables

    text = tables.verdict_text(verdict_metrics(), approved=True)
    assert text.startswith(
        "On the final test, **Ridge has a lower error than Seasonal Naive on 2 of 4"
    )
    assert "higher on 1, equal on 1" in text and "2.0000 against 2.5000, 20.0% lower" in text
    worse = verdict_metrics()
    worse["test"]["improvement_over_baseline_mae"] = -0.5
    assert "20.0% higher" in tables.verdict_text(worse, approved=True)
    assert tables.verdict_text(verdict_metrics(), approved=False).startswith(
        "**Not validated, for diagnosis only:**"
    )
