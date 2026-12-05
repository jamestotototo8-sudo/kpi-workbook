"""E116: numbers too large to be a sales figure, found by trying boundary input.

Before E116, a quantity written as '1e30' passed every check (it is a whole
number) and `build` stopped with a Python traceback when SQLite could not hold
10**30 as an INTEGER; a price written as '1e308' was accepted and net revenue
printed as 'inf'. Both now become rejected rows with a reason and a fix.

The limit is 10**15. Excel keeps 15 significant digits, so a number from
1,000,000,000,000,000 up cannot be held exactly in a spreadsheet cell, and the
largest real values on the full UCI sheets are far below it (quantity 80,995).
Hand-checked rows of the made-up file below:
    row 2  quantity 2, price 2.50              accepted, 5.00
    row 3  quantity '1e30'                     E116
    row 4  unit_price '1e308'                  E116
    row 5  unit_cost '1e15' (exactly 10**15)   E116
    row 6  quantity 999999999999999, price 1   accepted, 999,999,999,999,999.00
    row 7  quantity '-1e15' on a C order       E116 (the size counts, not the sign)
6 rows read = 2 accepted + 4 rejected.
"""

from pathlib import Path

import pytest

from kpi_workbook import kpi_sql
from kpi_workbook.cli import main
from kpi_workbook.clean import clean
from kpi_workbook.reader import read_sheet
from kpi_workbook.validate import CODES, check_expense_row

HEADER = "order_id,order_date,customer_id,product_id,description,quantity,unit_price,unit_cost,country"
ROWS = [
    "O1,2024-01-03,A,P1,made-up,2,2.50,1.00,UK",
    "O2,2024-01-04,A,P1,made-up,1e30,2.50,1.00,UK",
    "O3,2024-01-05,A,P1,made-up,2,1e308,1.00,UK",
    "O4,2024-01-06,A,P1,made-up,2,2.50,1e15,UK",
    "O5,2024-01-07,B,P2,made-up,999999999999999,1,0.50,UK",
    "C6,2024-01-08,A,P1,made-up,-1e15,2.50,1.00,UK",
]


@pytest.fixture
def big_numbers(tmp_path) -> Path:
    path = tmp_path / "synthetic_big_numbers.csv"
    path.write_text("\n".join([HEADER, *ROWS]) + "\n")
    return path


def test_too_large_numbers_are_rejected_with_e116(big_numbers):
    result = clean(read_sheet(big_numbers))
    found = [(r.row, i.column, i.code, i.value) for r in result.rejected for i in r.issues]
    assert found == [(3, "quantity", "E116", "1e30"),
                     (4, "unit_price", "E116", "1e308"),
                     (5, "unit_cost", "E116", "1e15"),
                     (7, "quantity", "E116", "-1e15")]
    assert [line.row for line in result.accepted] == [2, 6]
    assert len(result.accepted) + len(result.rejected) == result.rows_read == 6
    issue = result.rejected[0].issues[0]
    assert issue.message() == (
        "synthetic_big_numbers.csv row 3, column quantity: E116 "
        f"{CODES['E116'][0]} (value: '1e30'). Fix: {CODES['E116'][1]}")


def test_one_below_the_limit_is_kept_and_sql_holds_it(big_numbers):
    result = clean(read_sheet(big_numbers))
    con = kpi_sql.load(result.accepted)
    revenue = con.execute("SELECT net_revenue FROM totals").fetchone()[0]
    assert revenue == pytest.approx(5.00 + 999_999_999_999_999.00)


def test_build_no_longer_crashes_and_revenue_is_finite(big_numbers, tmp_path, capsys):
    out = tmp_path / "big.xlsx"
    assert main(["build", str(big_numbers), "-o", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "rows read: 6  accepted: 2  rejected: 4" in printed
    assert "  rejected E116: 4" in printed
    assert "inf" not in printed
    assert out.exists()


def test_expense_amount_over_the_limit_is_e116():
    _, issues = check_expense_row("Expenses", 2, {"date": "2024-01-03",
                                                  "category": "rent", "amount": "2e15"})
    assert [(i.row, i.column, i.code) for i in issues] == [(2, "amount", "E116")]
    line, issues = check_expense_row("Expenses", 3, {"date": "2024-01-03",
                                                     "category": "rent",
                                                     "amount": "999999999999999"})
    assert issues == [] and line.amount == 999_999_999_999_999.0
