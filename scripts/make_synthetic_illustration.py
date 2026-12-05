"""Write tests/fixtures/synthetic_illustration_shop.xlsx: a MADE-UP shop in the template.

    python scripts/make_synthetic_illustration.py [output.xlsx]

Every line below was typed by hand to show gross margin and the cash view
working; none of it is real data and no finding is drawn from it. The UCI
file used for the real results has no unit cost and no expenses, so on it
margin and cash out read 'not available'.

The workbook has the template's Sales sheet (with unit_cost on every product
line), its Expenses sheet, and an 'About this file' sheet that says it is made up.
The hand-worked figures are in tests/test_synthetic_illustration.py.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "tests" / "fixtures" / "synthetic_illustration_shop.xlsx"

# Three made-up products: price and cost per unit.
MUG, CANDLE, PRINT = ("MUG01", "made-up mug"), ("CAN02", "made-up candle"), ("PRT03", "made-up print")

# order_id, order_date, customer_id, (product_id, description), quantity, unit_price, unit_cost
SALES = [
    ("S1001", datetime(2024, 1, 6, 10, 15), "K1", MUG, 5, 8.00, 3.00),
    ("S1001", datetime(2024, 1, 6, 10, 15), "K1", ("POST", "POSTAGE"), 1, 4.50, None),
    ("S1002", datetime(2024, 1, 15, 14, 0), "K2", CANDLE, 3, 12.00, 5.00),
    ("S1003", datetime(2024, 1, 27, 11, 30), "K3", PRINT, 2, 20.00, 9.00),
    ("S1004", datetime(2024, 2, 3, 9, 45), "K1", PRINT, 4, 20.00, 9.00),
    ("C1001", datetime(2024, 2, 5, 16, 0), "K1", PRINT, -1, 20.00, 9.00),
    ("S1005", datetime(2024, 2, 18, 12, 20), "K4", MUG, 10, 8.00, 3.00),
    ("S1006", datetime(2024, 3, 9, 10, 0), "K2", MUG, 6, 8.00, 3.00),
    ("S1006", datetime(2024, 3, 9, 10, 0), "K2", CANDLE, 2, 12.00, 5.00),
    ("S1007", datetime(2024, 3, 22, 15, 10), "K5", PRINT, 3, 20.00, 9.00),
    ("S1008", datetime(2024, 4, 11, 13, 5), "K3", CANDLE, 5, 12.00, 5.00),
    ("S1009", datetime(2024, 4, 25, 17, 40), "K4", MUG, 4, 8.00, 3.00),
    ("S1009", datetime(2024, 4, 25, 17, 40), "K4", ("POST", "POSTAGE"), 1, 4.50, None),
]

# date, category, amount, description
EXPENSES = [
    (datetime(2024, 1, 1), "rent", 100.00, "made-up market stall rent January"),
    (datetime(2024, 1, 2), "stock", 150.00, "made-up opening stock"),
    (datetime(2024, 2, 1), "rent", 100.00, "made-up market stall rent February"),
    (datetime(2024, 2, 29), "card fees", 4.20, "made-up card terminal fees"),
    (datetime(2024, 3, 1), "rent", 100.00, "made-up market stall rent March"),
    (datetime(2024, 3, 4), "stock", 90.00, "made-up restock"),
    (datetime(2024, 4, 1), "rent", 100.00, "made-up market stall rent April"),
    (datetime(2024, 4, 20), "wages", 60.00, "made-up weekend helper"),
]

ABOUT = [
    "MADE-UP DATA. This file is a synthetic illustration, not a real shop.",
    "Every line was typed by hand to show gross margin and the cash view of kpi-workbook working.",
    "No finding is drawn from it. The real results in the README come from UCI Online Retail II,",
    "which has no unit cost and no expenses, so margin and cash out are 'not available' there.",
    "Build: kpi-workbook build tests/fixtures/synthetic_illustration_shop.xlsx "
    "--period-start 2024-01-01 --period-end 2024-04-30 --opening-balance 400 -o out/illustration.xlsx",
    "Regenerate: python scripts/make_synthetic_illustration.py",
]


def write(path: Path = DEFAULT_OUT) -> Path:
    wb = Workbook()
    sales = wb.active
    sales.title = "Sales"  # first sheet: build reads the sales from it
    sales.append(["order_id", "order_date", "customer_id", "product_id", "description",
                  "quantity", "unit_price", "unit_cost", "country"])
    for order, when, customer, (product, desc), qty, price, cost in SALES:
        sales.append([order, when, customer, product, desc, qty, price, cost, "UK"])
        sales.cell(sales.max_row, 2).number_format = "yyyy-mm-dd hh:mm"
    expenses = wb.create_sheet("Expenses")
    expenses.append(["date", "category", "amount", "description"])
    for when, category, amount, desc in EXPENSES:
        expenses.append([when, category, amount, desc])
        expenses.cell(expenses.max_row, 1).number_format = "yyyy-mm-dd"
    about = wb.create_sheet("About this file")
    for line in ABOUT:
        about.append([line])
    about["A1"].font = Font(bold=True)
    for ws in (sales, expenses):
        for cell in ws[1]:
            cell.font = Font(bold=True)
    # fixed metadata so the file only changes when the lines above change
    wb.properties.creator = "kpi-workbook synthetic illustration"
    wb.properties.created = wb.properties.modified = datetime(2024, 1, 1)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


if __name__ == "__main__":
    out = write(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT)
    print(f"wrote {out} ({len(SALES)} sales lines, {len(EXPENSES)} expense rows, made up)")
