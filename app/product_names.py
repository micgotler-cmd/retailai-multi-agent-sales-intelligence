"""Fictional display names for the store, products, departments and categories (D-28).

The M5 dataset has no product or store names, only anonymous ids. These labels are invented for the
demonstration; they are not Walmart's names and say nothing about the products. They are for
the screens only: data, models, joins, filters and sums keep using the ids, nothing under
`src/` imports this module (so no agent or LLM ever sees a name), and no run file is changed.
An id without a name is shown as it is.
"""

from __future__ import annotations

import html
import re

NOTE = (
    "Store and product names, with their department and category labels, are fictional or "
    "simplified labels for demonstration only; they are not Walmart's names. The original ids "
    "stay next to them."
)

STORE_NAMES = {"CA_1": "Westside Market"}

# Readable forms of the three M5 categories.
CATEGORY_NAMES = {"FOODS": "Food", "HOUSEHOLD": "Household", "HOBBIES": "Hobbies"}

# Invented themes: M5 departments are anonymous.
DEPARTMENT_NAMES = {
    "FOODS_1": "Breakfast",
    "FOODS_2": "Pantry",
    "FOODS_3": "Everyday grocery",
    "HOUSEHOLD_1": "Cleaning & disposables",
    "HOUSEHOLD_2": "Pharmacy & personal care",
    "HOBBIES_1": "Arts & crafts",
}

# The 20 products of the approved scope (T-03), in id order.
PRODUCT_NAMES = {
    "FOODS_1_015": "Corn Flakes",
    "FOODS_1_162": "Oat Granola",
    "FOODS_2_007": "Penne Pasta",
    "FOODS_2_107": "Basmati Rice",
    "FOODS_2_179": "Tomato Pasta Sauce",
    "FOODS_2_189": "Canned Chickpeas",
    "FOODS_3_060": "Whole Milk",
    "FOODS_3_190": "Sliced Sandwich Bread",
    "FOODS_3_208": "Plain Yogurt",
    "FOODS_3_234": "Salted Crackers",
    "FOODS_3_427": "Orange Juice",
    "FOODS_3_433": "Cheddar Cheese Slices",
    "FOODS_3_488": "Chocolate Chip Cookies",
    "HOBBIES_1_002": "Acrylic Paint Set",
    "HOUSEHOLD_1_091": "All-Purpose Cleaner",
    "HOUSEHOLD_1_180": "Dish Soap",
    "HOUSEHOLD_1_299": "Paper Towels",
    "HOUSEHOLD_1_494": "Trash Bags",
    "HOUSEHOLD_2_003": "Adhesive Bandages",
    "HOUSEHOLD_2_219": "Cotton Swabs",
}

ITEM_ID = re.compile(r"\b(?:FOODS|HOUSEHOLD|HOBBIES)_\d_\d{3}\b")
# A product, department, category or store code, alone or as its own `code span`.
_CODE = r"(?:(?:FOODS|HOUSEHOLD|HOBBIES)(?:_\d(?:_\d{3})?)?|(?:CA|TX|WI)_\d)"
_CODES = re.compile(rf"`({_CODE})`|\b({_CODE})\b")
_FENCE = re.compile(r"(^```.*?^```[ \t]*$)", re.DOTALL | re.MULTILINE)

ADDED_ON_SCREEN = (
    "Names are added on screen next to the codes (fictional labels for demonstration only). "
    "The saved file and downloads hold the codes only."
)


def _label(names: dict[str, str], code: str) -> str:
    return f"{names[code]} ({code})" if code in names else code


def name(item_id: str) -> str:
    """The display name of a product, or the id itself if it has none."""
    return PRODUCT_NAMES.get(item_id, item_id)


def label(item_id: str) -> str:
    """`Corn Flakes (FOODS_1_015)`, or the id itself."""
    return _label(PRODUCT_NAMES, item_id)


def store_label(store_id: str) -> str:
    """`Westside Market (CA_1)`, or the id itself."""
    return _label(STORE_NAMES, store_id)


def category_label(code: str) -> str:
    return _label(CATEGORY_NAMES, code)


def department_label(code: str) -> str:
    return _label(DEPARTMENT_NAMES, code)


def _any_label(code: str) -> str:
    """The name of any kind of code, or None if it has none."""
    for names in (PRODUCT_NAMES, DEPARTMENT_NAMES, CATEGORY_NAMES, STORE_NAMES):
        if code in names:
            return names[code]
    return None


def annotate(text: str) -> str:
    """A text for display with the name put before every known code: `FOODS_3_234` becomes
    `Salted Crackers (FOODS_3_234)`. Nothing else changes, so numbers and `[Fnn]` citations
    stay; unknown codes and code fences are left as they are. Never write the result back."""

    def named(match: re.Match) -> str:
        code = match.group(1) or match.group(2)
        found = _any_label(code)
        if found is None:
            return match.group(0)
        return f"{found} ({match.group(0)})"

    parts = _FENCE.split(text)
    for i in range(0, len(parts), 2):  # even parts are outside code fences
        parts[i] = _CODES.sub(named, parts[i])
    return "".join(parts)


# The two product tables of eda_report.html (src/data/eda.py render_html).
EDA_TABLES = ("Items (training period)", "Weekly prices per item")


def name_report(report: str) -> str:
    """A copy of the EDA report for display, with the store's name in its opening line and a
    product name column before `item_id` in its two product tables. Nothing else changes, and
    a part of another shape is left as it is."""
    report = re.sub(
        r"<p>Store ([A-Z]{2}_\d),",
        lambda m: f"<p>Store {html.escape(store_label(m.group(1)))},",
        report,
        count=1,
    )
    for title in EDA_TABLES:
        start = report.find(f"<h2>{title}</h2><table><thead><tr><th>item_id</th>")
        if start < 0:
            continue
        end = report.find("</table>", start)
        if end < 0:
            continue
        table = report[start:end].replace(
            "<th>item_id</th>", "<th>product_name (synthetic)</th><th>item_id</th>", 1
        )
        table = re.sub(
            r"<tr><td>([^<]*)</td>",
            lambda m: f"<tr><td>{html.escape(name(m.group(1)))}</td><td>{m.group(1)}</td>",
            table,
        )
        report = report[:start] + table + report[end:]
    return _name_group_cells(report)


def _name_group_cells(report: str) -> str:
    """Category and department codes in the report's category and item tables, with names."""
    for title, first in (("Categories", "cat_id"), ("Items (training period)", None)):
        heading = f"<h2>{title}</h2><table>"
        start = report.find(heading)
        end = report.find("</table>", start)
        if start < 0 or end < 0:
            continue
        table = re.sub(
            r"<td>((?:FOODS|HOUSEHOLD|HOBBIES)(?:_\d)?)</td>",
            lambda m: f"<td>{html.escape(annotate(m.group(1)))}</td>",
            report[start:end],
        )
        report = report[:start] + table + report[end:]
    return report
