"""Turn the run's JSON reports into display rows for the pages (no computation).

These functions only select and rename values that the deterministic tools
already wrote; they never calculate statistics (the one ratio, the improvement in
percent, is the same as evaluation fact F15 and is tested against it). They accept partly missing
fields, so an older or broken report shows what it has instead of failing.
"""

from __future__ import annotations

import pandas as pd

from app import product_names

STATUS_ICON = {"pass": "✅ pass", "warn": "⚠️ warn", "fail": "❌ fail", "skipped": "⏭️ skipped"}
ACTION_TITLES = {
    "drop_rows_before_first_sale": "Drop rows before each item's first sale",
    "flag_store_closed": "Flag store-closure days (25 December)",
    "check_prices": "Check prices (never imputed)",
}
MAX_VALUES_SHOWN = 6


def _n(value) -> str:
    """A count with thousands separators, or '?' if the report does not have it."""
    return f"{value:,}" if isinstance(value, int) and not isinstance(value, bool) else "?"


def status_label(status: str | None) -> str:
    return STATUS_ICON.get(str(status), str(status))


def check_rows(report: dict) -> list[dict]:
    """One row per check of quality_report.json or contract_check.json."""
    checks = report.get("checks") or []
    with_blocking = any("blocking" in c for c in checks)  # only the validation report has it
    rows = []
    for c in checks:
        row = {"Check": c.get("name", "?"), "Status": status_label(c.get("status"))}
        if with_blocking:
            row["Blocking"] = "yes" if c.get("blocking") else "no"
        row["Result"] = c.get("message", "")
        rows.append(row)
    return rows


def action_rows(log: dict) -> list[dict]:
    """One row per cleaning action, with the counts the cleaning wrote."""
    rows = []
    for a in log.get("actions") or []:
        name = a.get("action", "?")
        if name == "drop_rows_before_first_sale":
            result = f"{_n(a.get('rows_dropped'))} rows dropped"
        elif name == "flag_store_closed":
            result = (
                f"{_n(a.get('rows_flagged'))} rows flagged on {len(a.get('dates') or [])} "
                f"dates; {_n(a.get('flagged_rows_with_sales'))} of them had sales"
            )
        elif name == "check_prices":
            result = (
                f"{_n(a.get('missing_prices'))} missing prices in {_n(a.get('rows_checked'))} rows"
            )
        else:
            result = ""
        rows.append(
            {"Action": ACTION_TITLES.get(name, name), "Result": result, "Rule": a.get("rule", "")}
        )
    return rows


def first_sale_rows(log: dict) -> list[dict]:
    """Per item: first sale date and rows dropped before it (counts, not data rows)."""
    action = next(
        (a for a in log.get("actions") or [] if a.get("action") == "drop_rows_before_first_sale"),
        {},
    )
    dates = action.get("first_sale_date_per_item") or {}
    dropped = action.get("rows_dropped_per_item") or {}
    return [
        {
            "Product": product_names.name(item),
            "Product ID": item,
            "First sale": dates.get(item, ""),
            "Rows dropped": dropped.get(item),
        }
        for item in sorted(set(dates) | set(dropped))
    ]


def _rule(field: dict) -> str:
    parts = []
    values = field.get("allowed_values")
    if values is not None:
        shown = ", ".join(str(v) for v in values[:MAX_VALUES_SHOWN])
        more = len(values) - MAX_VALUES_SHOWN
        parts.append(f"one of: {shown}" + (f" (+{more} more)" if more > 0 else ""))
    if "min" in field:
        parts.append(f"min {field['min']}")
    if "exclusive_min" in field:
        parts.append(f"greater than {field['exclusive_min']}")
    if "max" in field:
        parts.append(f"max {field['max']}")
    return "; ".join(parts)


def field_rows(contract: dict) -> list[dict]:
    """One row per field of dataset_contract.json, with its missing-value rule."""
    missing = contract.get("missing_value_rules") or {}
    return [
        {
            "Field": f.get("name", "?"),
            "Type": f.get("type", ""),
            "Description": f.get("description", ""),
            "Allowed values / range": _rule(f),
            "Missing values": missing.get(f.get("name"))
            or ("Allowed" if f.get("nullable") else "Not allowed"),
        }
        for f in contract.get("fields") or []
    ]


# --- Model Evaluation page (P-13): rows built from metrics.json, nothing is recomputed -----------
# Backtest, final test and the future forecast are different things and are built by different
# functions; no function here mixes two of them.

MODEL_NAMES = {
    "seasonal_naive": "Seasonal Naive",
    "ridge": "Ridge",
    "random_forest": "Random Forest",
}
BACKTEST_ORDER = ("seasonal_naive", "ridge", "random_forest")
GROUPS = ("high", "medium", "low")


def model_name(key: str) -> str:
    """Display name of a model key (unknown keys are shown as they are)."""
    return MODEL_NAMES.get(key, key)


def hyperparameters(params: dict) -> str:
    """`alpha = 100.0` style text for a hyperparameter dict."""
    return ", ".join(f"{k} = {v}" for k, v in params.items()) or "none"


def improvement(metrics: dict) -> dict:
    """The selected model's final-test MAE against Seasonal Naive: both values, the difference
    and the relative improvement in percent (positive means the model is better)."""
    model = metrics["test"]["overall"]["mae"]
    base = metrics["test"]["seasonal_naive"]["overall"]["mae"]
    absolute = metrics["test"]["improvement_over_baseline_mae"]  # written by src/ml/train.py
    return {
        "model": model,
        "baseline": base,
        "absolute": absolute,
        "percent": absolute / base * 100 if base else 0.0,  # the same ratio as evaluation fact F15
    }


def verdict(metrics: dict) -> dict:
    """Final-test comparison per product, for the one-line verdict (redesign E-9).

    Counts the products where the selected model's MAE is lower, higher or equal to Seasonal
    Naive's, from the scores metrics.json holds (written by src/ml); nothing is re-scored.
    """
    ours = metrics["test"]["per_item"]
    base = metrics["test"]["seasonal_naive"]["per_item"]
    shared = [item for item in ours if item in base]
    lower = sum(ours[i]["mae"] < base[i]["mae"] for i in shared)
    higher = sum(ours[i]["mae"] > base[i]["mae"] for i in shared)
    gain = improvement(metrics)
    return {
        "model": model_name(metrics["selected_model"]),
        "products": len(shared),
        "lower": lower,
        "higher": higher,
        "equal": len(shared) - lower - higher,
        "model_mae": gain["model"],
        "baseline": gain["baseline"],
        "percent": gain["percent"],
    }


def verdict_text(metrics: dict, approved: bool) -> str:
    """One sentence a manager can read first; the numbers are the page's own KPIs."""
    v = verdict(metrics)
    direction = "lower" if v["percent"] >= 0 else "higher"
    text = (
        f"On the final test, **{v['model']} has a lower error than Seasonal Naive on {v['lower']} of "
        f"{v['products']} products** (higher on {v['higher']}, equal on {v['equal']}); overall MAE "
        f"{v['model_mae']:.4f} against {v['baseline']:.4f}, {abs(v['percent']):.1f}% {direction}."
    )
    if not approved:
        text = "**Not validated, for diagnosis only:** " + text
    return text


def window_labels(metrics: dict) -> list[tuple[str, str]]:
    """(window name, "first date to last date") of the three backtest windows, in order."""
    windows = metrics["models"]["ridge"]["backtest"]["windows"]
    return [(w["window"], f"{w['first_date']} to {w['last_date']}") for w in windows]


def backtest_rows(metrics: dict) -> list[dict]:
    """One row per model: mean MAE and RMSE over the three backtest windows, and the MAE of each."""
    labels = dict(window_labels(metrics))
    rows = []
    for key in BACKTEST_ORDER:
        backtest = metrics["models"][key]["backtest"]
        row = {
            "Model": model_name(key),
            "Mean MAE": backtest["mean_overall"]["mae"],
            "Mean RMSE": backtest["mean_overall"]["rmse"],
        }
        for window in backtest["windows"]:
            row[f"MAE {labels[window['window']]}"] = window["overall"]["mae"]
        rows.append(row)
    return rows


def backtest_window_rows(metrics: dict) -> list[dict]:
    """Long form of the per-window MAE (for the grouped chart)."""
    labels = dict(window_labels(metrics))
    names = {name: f"Window {n}" for n, (name, _) in enumerate(window_labels(metrics), start=1)}
    return [
        {
            "Model": model_name(key),
            "Window": names[w["window"]],
            "Dates": labels[w["window"]],
            "MAE": w["overall"]["mae"],
        }
        for key in BACKTEST_ORDER
        for w in metrics["models"][key]["backtest"]["windows"]
    ]


def candidate_rows(metrics: dict) -> list[dict]:
    """Every tuning candidate with its mean backtest scores, best first (backtest only)."""
    rows = [
        {
            "Model": model_name(c["model"]),
            "Hyperparameters": hyperparameters(c["hyperparameters"]),
            "Mean MAE": c["mean_overall"]["mae"],
            "Mean RMSE": c["mean_overall"]["rmse"],
        }
        for c in metrics["backtest_candidates"]
    ]
    return sorted(rows, key=lambda r: (r["Mean MAE"], r["Model"], r["Hyperparameters"]))


def test_rows(metrics: dict) -> list[dict]:
    """The final test: the selected model and Seasonal Naive only (no other model was scored)."""
    selected = metrics["selected_model"]
    return [
        {
            "Model": model_name(selected),
            "MAE": metrics["test"]["overall"]["mae"],
            "RMSE": metrics["test"]["overall"]["rmse"],
        },
        {
            "Model": model_name("seasonal_naive"),
            "MAE": metrics["test"]["seasonal_naive"]["overall"]["mae"],
            "RMSE": metrics["test"]["seasonal_naive"]["overall"]["rmse"],
        },
    ]


def group_rows(metrics: dict) -> list[dict]:
    """Final-test scores per demand group, the selected model next to Seasonal Naive."""
    model, base = model_name(metrics["selected_model"]), model_name("seasonal_naive")
    rows = []
    for group in GROUPS:
        ours = metrics["test"]["per_demand_group"].get(group)
        theirs = metrics["test"]["seasonal_naive"]["per_demand_group"].get(group)
        if ours is None or theirs is None:
            continue
        rows.append(
            {
                "Demand group": group,
                "Products": ours["n_items"],
                f"{model} MAE": ours["mae"],
                f"{base} MAE": theirs["mae"],
                f"{model} RMSE": ours["rmse"],
                f"{base} RMSE": theirs["rmse"],
            }
        )
    return rows


def group_chart_rows(metrics: dict) -> list[dict]:
    """Long form of the MAE per demand group for the chart."""
    model, base = model_name(metrics["selected_model"]), model_name("seasonal_naive")
    rows = []
    for row in group_rows(metrics):
        for name in (model, base):
            rows.append(
                {"Demand group": row["Demand group"], "Model": name, "MAE": row[f"{name} MAE"]}
            )
    return rows


def item_rows(metrics: dict) -> list[dict]:
    """Final-test scores per product, the selected model next to Seasonal Naive."""
    model, base = model_name(metrics["selected_model"]), model_name("seasonal_naive")
    baseline_items = metrics["test"]["seasonal_naive"]["per_item"]
    return [
        {
            "Product": product_names.name(item),
            "Product ID": item,
            "Demand group": ours["demand_group"],
            f"{model} MAE": ours["mae"],
            f"{base} MAE": baseline_items[item]["mae"],
            f"{model} RMSE": ours["rmse"],
            f"{base} RMSE": baseline_items[item]["rmse"],
        }
        for item, ours in sorted(metrics["test"]["per_item"].items())
        if item in baseline_items
    ]


def item_groups(metrics: dict) -> dict[str, str]:
    """Product id to demand group, from the final-test scores (the filters of the pages)."""
    return {item: v["demand_group"] for item, v in metrics["test"]["per_item"].items()}


# --- Forecast page (P-13 step 2): predictions only ------------------------------------------------
# Everything here is built from forecast.csv (predicted units) and the demand groups in
# metrics.json. The only arithmetic is adding up predictions for the chosen products.

CATEGORY_PARTS = 1  # FOODS_1_001: category FOODS, department FOODS_1 (the M5 id format)
DEPARTMENT_PARTS = 2


def item_catalog(item_ids: list[str], groups: dict[str, str]) -> list[dict]:
    """Category, department and demand group of each product, for the filters."""
    catalog = []
    for item in sorted(item_ids):
        parts = item.split("_")
        catalog.append(
            {
                "item": item,
                "category": "_".join(parts[:CATEGORY_PARTS]),
                "department": "_".join(parts[:DEPARTMENT_PARTS]),
                "demand_group": groups.get(item, "unknown"),
            }
        )
    return catalog


def filter_catalog(
    catalog: list[dict],
    categories: list[str] | None = None,
    departments: list[str] | None = None,
    groups: list[str] | None = None,
) -> list[dict]:
    """The products matching every given filter (None means no restriction)."""
    return [
        row
        for row in catalog
        if (categories is None or row["category"] in categories)
        and (departments is None or row["department"] in departments)
        and (groups is None or row["demand_group"] in groups)
    ]


def values_of(catalog: list[dict], key: str) -> list[str]:
    """The distinct values of a catalog column; demand groups in high, medium, low order."""
    found = {row[key] for row in catalog}
    if key == "demand_group":
        ordered = [g for g in GROUPS if g in found]
        return ordered + sorted(found - set(ordered))
    return sorted(found)


def daily_forecast(forecast, items: list[str]):
    """Predicted units per day summed over the products (columns `date`, `units`)."""
    chosen = forecast[forecast["item_id"].isin(items)]
    daily = chosen.groupby("forecast_date", as_index=False)["predicted_units"].sum()
    return daily.rename(columns={"forecast_date": "date", "predicted_units": "units"})


FORECAST_LEVELS = ("day", "week")
ALL_CHOSEN = "All chosen products"


def forecast_series(forecast, items: list[str], level: str, per_product: bool):
    """Predicted units of the chosen products per day or per week (redesign E-6).

    Columns: `start` (first day of the period), `period` (its label), `series` (the product's
    display label, or "All chosen products" when summed) and `units`. Weeks are counted from
    the first forecast day, so a 28-day horizon gives exactly weeks 1 to 4. Predictions only:
    the forecast holds no actual sales (`RunArtifacts.predictions()` refuses such a file).
    """
    if level not in FORECAST_LEVELS:
        raise ValueError(f"Unknown level {level!r}; use one of {FORECAST_LEVELS}")
    chosen = forecast[forecast["item_id"].isin(items)].copy()
    if level == "day":
        chosen["start"] = chosen["forecast_date"]
    else:
        first = chosen["forecast_date"].min()
        week = (chosen["forecast_date"] - first).dt.days // 7
        chosen["start"] = first + pd.to_timedelta(week * 7, unit="D")
    keys = ["start", "item_id"] if per_product else ["start"]
    series = chosen.groupby(keys, as_index=False)["predicted_units"].sum()
    series = series.rename(columns={"predicted_units": "units"})
    series["series"] = series["item_id"].map(product_names.label) if per_product else ALL_CHOSEN
    if level == "day":
        series["period"] = series["start"].dt.strftime("%d %b %Y")
    else:
        number = (series["start"] - series["start"].min()).dt.days // 7 + 1
        end = series["start"] + pd.Timedelta(days=6)
        series["period"] = [
            f"Week {n} ({s:%d %b}–{e:%d %b})"
            for n, s, e in zip(number, series["start"], end, strict=True)
        ]
    return (
        series[["start", "period", "series", "units"]]
        .sort_values(["start", "series"])
        .reset_index(drop=True)
    )


def total_rows(forecast, catalog: list[dict]) -> list[dict]:
    """One row per product: the predicted total over the horizon and per day, largest first."""
    rows = []
    for entry in catalog:
        units = forecast.loc[forecast["item_id"] == entry["item"], "predicted_units"]
        if units.empty:
            continue
        rows.append(
            {
                "Product": product_names.name(entry["item"]),
                "Product ID": entry["item"],
                "Category": product_names.category_label(entry["category"]),
                "Department": product_names.department_label(entry["department"]),
                "Demand group": entry["demand_group"],
                "28-day total": float(units.sum()),
                "Average per day": float(units.mean()),
            }
        )
    return sorted(rows, key=lambda r: (-r["28-day total"], r["Product ID"]))


def forecast_table(forecast, items: list[str]):
    """The detailed forecast rows of the products: product, id, date, predicted units."""
    chosen = forecast[forecast["item_id"].isin(items)].sort_values(["item_id", "forecast_date"])
    table = chosen.rename(
        columns={
            "item_id": "Product ID",
            "forecast_date": "Date",
            "predicted_units": "Predicted units",
        }
    )
    table.insert(0, "Product", table["Product ID"].map(product_names.name))
    return table[["Product", "Product ID", "Date", "Predicted units"]].reset_index(drop=True)
