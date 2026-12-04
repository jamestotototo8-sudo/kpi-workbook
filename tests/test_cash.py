"""The cash view and the Expenses sheet, worked out by hand.

tests/fixtures/synthetic_cash_sales.csv (made up), period stated as
2024-01-01 to 2024-03-31:
    Jan: O1 10 x 20 = 200; O2 5 x 20 = 100; C1 -1 x 20 = -20   net revenue 280
    Feb: O3 4 x 25 = 100 + postage 5                            net revenue 105
    Mar: O4 15 x 20 = 300; a bank charge of -2.50 is a fee,
         not revenue, so it is not cash in either              net revenue 300

tests/fixtures/synthetic_cash_expenses.csv (made up): 13 rows, 6 accepted
    Jan: rent 150 + stock 80   = 230
    Feb: rent 150 + wages 60   = 210
    Mar: rent 150 + stock 45.50 = 195.50
    rejected: row 8 E102 (30 February), row 9 E101 (blank category),
    row 10 E104 (a pound sign), row 11 E110 (0), row 12 E110 (-5.00),
    row 13 E108 (copy of row 6), row 14 E111 (April, after the period)

Opening balance 500:
    month  cash in  cash out  net flow  opening  closing
    Jan    280      230        50       500      550
    Feb    105      210      -105       550      445
    Mar    300      195.50    104.50    445      549.50
    total  685      635.50     49.50    closing balance 549.50 = 500 + 49.50
"""
from datetime import date
from pathlib import Path

import pytest
from openpyxl import Workbook

from kpi_workbook import kpi_sql
from kpi_workbook.clean import clean
from kpi_workbook.expenses import clean_expenses, expense_source, read_expenses
from kpi_workbook.reader import RawSheet, read_sheet
from kpi_workbook.validate import CODES

FIXTURES = Path(__file__).parent / "fixtures"
SALES = FIXTURES / "synthetic_cash_sales.csv"
EXPENSES = FIXTURES / "synthetic_cash_expenses.csv"
Q1_2024 = (date(2024, 1, 1), date(2024, 3, 31))


def cash(opening=500.0, with_expenses=True, period=Q1_2024):
    sales = clean(read_sheet(SALES))
    exp = clean_expenses(read_expenses(EXPENSES), kpi_sql.data_period(sales.accepted, *period))
    con = kpi_sql.load(sales.accepted, *period,
                       expenses=exp.accepted if with_expenses else None,
                       opening_balance=opening)
    return exp, kpi_sql.monthly(con), kpi_sql.totals(con)


def test_expense_rows_are_accepted_or_rejected_with_a_code():
    exp, _, _ = cash()
    assert exp.rows_read == 13 and len(exp.accepted) == 6 and len(exp.rejected) == 7
    assert [(r.row, r.issues[0].column, r.code) for r in exp.rejected] == [
        (8, "date", "E102"), (9, "category", "E101"), (10, "amount", "E104"),
        (11, "amount", "E110"), (12, "amount", "E110"), (13, "date", "E108"),
        (14, "date", "E111")]
    assert exp.rejected_by_code() == {"E101": 1, "E102": 1, "E104": 1, "E108": 1,
                                      "E110": 2, "E111": 1}
    messages = [r.issues[0].message() for r in exp.rejected]
    assert messages[4] == ("synthetic_cash_expenses.csv row 12, column amount: E110 "
                           "expense amount is zero or negative (value: '-5.00'). Fix: "
                           + CODES["E110"][1])
    assert messages[5].endswith(f"(value: 'same as row 6'). Fix: {CODES['E108'][1]}")
    assert "(value: '2024-04-02')" in messages[6]


def test_without_a_stated_period_the_rent_of_1_january_is_outside_it():
    # the sales run from 2024-01-05 to 2024-03-28; rent paid on 1 January is
    # before the first sale, so it is rejected (E111) and the period must be stated
    sales = clean(read_sheet(SALES))
    exp = clean_expenses(read_expenses(EXPENSES), kpi_sql.data_period(sales.accepted))
    assert len(exp.accepted) == 5
    assert [r.row for r in exp.rejected if r.code == "E111"] == [2, 14]


def test_missing_expense_column_rejects_every_row():
    sheet = RawSheet("Expenses", ["date", "amount"], {0: "date", 1: "amount"},
                     [(2, {"date": "2024-01-01", "amount": "5"})])
    exp = clean_expenses(sheet, kpi_sql.Period(date(2024, 1, 1), date(2024, 1, 31), True))
    assert not exp.usable and exp.accepted == []
    assert [(i.row, i.column, i.code) for i in exp.file_issues] == [(1, "category", "E001")]
    assert exp.rejected_by_code() == {"E001": 1}


def test_monthly_cash_matches_hand_calculation():
    _, months, _ = cash()
    assert [m.month for m in months] == ["2024-01", "2024-02", "2024-03"]
    expected = [(280, 230, 50, 500, 550), (105, 210, -105, 550, 445),
                (300, 195.5, 104.5, 445, 549.5)]
    for m, want in zip(months, expected):
        got = (m.cash_in, m.cash_out, m.net_cash_flow, m.opening_balance, m.closing_balance)
        assert got == pytest.approx(want)
    # cash in is net revenue: the -2.50 bank charge is not in it
    assert [m.cash_in for m in months] == [m.net_revenue for m in months]
    assert months[2].fees_excluded == -2.5


def test_cash_totals_match_hand_calculation():
    _, _, t = cash()
    assert (t.cash_in, t.cash_out, t.net_cash_flow, t.stated_opening_balance,
            t.closing_balance) == pytest.approx((685, 635.5, 49.5, 500, 549.5))


def test_negative_opening_balance_is_an_overdraft_not_an_error():
    _, months, t = cash(opening=-100.0)
    assert [m.closing_balance for m in months] == pytest.approx([-50, -155, -50.5])
    assert t.closing_balance == pytest.approx(-50.5)


def test_without_opening_balance_only_the_balances_are_not_available():
    _, months, t = cash(opening=None)
    assert [m.cash_out for m in months] == pytest.approx([230, 210, 195.5])
    assert all(m.opening_balance is None and m.closing_balance is None for m in months)
    assert t.stated_opening_balance is None and t.closing_balance is None
    assert t.net_cash_flow == pytest.approx(49.5)


def test_without_expenses_cash_out_and_balances_are_not_available():
    _, months, t = cash(with_expenses=False)
    assert [m.cash_in for m in months] == pytest.approx([280, 105, 300])
    assert all(m.cash_out is None and m.net_cash_flow is None and m.opening_balance is None
               and m.closing_balance is None for m in months)
    assert t.cash_in == pytest.approx(685)
    assert (t.cash_out, t.net_cash_flow, t.closing_balance) == (None, None, None)
    assert t.stated_opening_balance == 500  # stated, but no balance can follow from it


def test_a_month_without_expenses_has_cash_out_zero():
    sales = clean(read_sheet(SALES))
    exp = clean_expenses(read_expenses(EXPENSES), kpi_sql.data_period(sales.accepted, *Q1_2024))
    february_only = [e for e in exp.accepted if e.month == "2024-02"]
    con = kpi_sql.load(sales.accepted, *Q1_2024, expenses=february_only, opening_balance=0)
    months = kpi_sql.monthly(con)
    assert [m.cash_out for m in months] == pytest.approx([0, 210, 0])
    assert [m.closing_balance for m in months] == pytest.approx([280, 175, 475])


def test_expenses_sheet_of_an_xlsx_is_found_and_read(tmp_path):
    wb = Workbook()
    wb.active.title = "Sales"
    for line in SALES.read_text(encoding="utf-8").splitlines():
        wb["Sales"].append(line.split(","))
    ws = wb.create_sheet("Expenses")
    ws.append(["Date", " Category", "AMOUNT", "description"])  # header case and spaces
    ws.append([date(2024, 1, 1), "rent", 150, "made-up"])
    ws.append([date(2024, 2, 1), "rent", 150.0, None])
    path = tmp_path / "shop.xlsx"
    wb.save(path)
    assert expense_source(path, None) == (path, "Expenses")
    assert expense_source(SALES, None) is None
    assert expense_source(SALES, EXPENSES) == (EXPENSES, None)
    exp = clean_expenses(read_expenses(path, "Expenses"),
                         kpi_sql.Period(*Q1_2024, stated=True))
    assert [(e.row, e.month, e.category, e.amount) for e in exp.accepted] == [
        (2, "2024-01", "rent", 150), (3, "2024-02", "rent", 150)]
