"""The workbook is written by several modules; these tests check the seams.

One module writes a column or a cell and another reads it by its letter or
address (Monthly reads the period dates on the Dashboard, the charts read
Monthly columns, Monthly reads the Expenses columns). A letter that drifts in
one module and not the other would point a formula at the wrong cell, so each
address is checked against the header or label actually written there.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string

from kpi_workbook import (charts, data_sheets, kpi_sql, monthly_sheet, report_sheets,
                          sheet_cells, workbook)
from kpi_workbook.clean import clean
from kpi_workbook.expenses import clean_expenses, read_expenses
from kpi_workbook.reader import read_sheet

FIXTURES = Path(__file__).parent / "fixtures"
SALES = FIXTURES / "synthetic_cash_sales.csv"
EXPENSES = FIXTURES / "synthetic_cash_expenses.csv"


def header_at(headers: list[str], letter: str) -> str:
    return headers[column_index_from_string(letter) - 1]


def test_monthly_column_letters_name_the_columns_they_mean():
    h = monthly_sheet.MONTHLY_HEADERS
    assert header_at(h, monthly_sheet.FLAG_COLUMN) == "flags"
    assert header_at(h, monthly_sheet.CHART_GROWTH_COLUMN) == "mom_growth_chart"
    assert header_at(h, monthly_sheet.NET_REVENUE_COLUMN) == "net_revenue"
    assert header_at(h, monthly_sheet.MOM_GROWTH_COLUMN) == "mom_growth"
    assert [header_at(h, c) for c in monthly_sheet.FLAG_HIGHLIGHT_COLUMNS] == [
        "month", "net_revenue", "flags"]


def test_expense_range_letters_name_month_and_amount():
    h = data_sheets.EXPENSE_HEADERS
    assert header_at(h, data_sheets.EXPENSE_RANGE_MONTH) == "month"
    assert header_at(h, data_sheets.EXPENSE_RANGE_AMOUNT) == "amount"


def test_clean_data_ranges_follow_the_cost_columns():
    # 14 base columns (A-N); with cost data O, P are cost_amount and
    # amount_with_cost, so the customer columns start at Q instead of O.
    assert data_sheets.customer_columns(cost_data=False)["customer_month"] == "O"
    assert data_sheets.customer_columns(cost_data=True)["customer_month"] == "Q"
    assert data_sheets.customer_columns(cost_data=True)["amount_no_customer"] == "V"
    rng = data_sheets.clean_ranges(10, cost_data=True)
    assert rng["amount"] == "'Clean Data'!$L$2:$L$10"
    assert rng["with_cost"] == "'Clean Data'!$P$2:$P$10"
    # an empty Clean Data sheet still gives a valid two-row range
    assert data_sheets.clean_ranges(1)["month"] == "'Clean Data'!$D$2:$D$2"


def test_names_kept_on_workbook_are_the_ones_the_sheet_modules_define():
    home = {"cash_not_available": sheet_cells, "put_text": sheet_cells,
            "NO_COST_DATA": sheet_cells, "NOT_AVAILABLE": sheet_cells,
            "CASH_FIELDS": sheet_cells, "REJECTED_HEADERS": data_sheets,
            "rejected_records": data_sheets, "MONTHLY_HEADERS": monthly_sheet,
            "FLAG_HEADERS": monthly_sheet, "NO_FLAGS": monthly_sheet,
            "SUMMARY_KPIS": report_sheets, "DEFINITION_HEADERS": report_sheets,
            "add_charts": charts, "REVENUE_CHART_TITLE": charts}
    for name, module in home.items():
        assert name in workbook.__all__
        assert getattr(workbook, name) is getattr(module, name), name


def test_dashboard_cells_that_monthly_reads_hold_the_period_and_opening_balance(tmp_path):
    sales = clean(read_sheet(SALES))
    q1 = (date(2024, 1, 1), date(2024, 3, 31))
    period = kpi_sql.data_period(sales.accepted, *q1)
    exp = clean_expenses(read_expenses(EXPENSES), period)
    con = kpi_sql.load(sales.accepted, *q1, expenses=exp.accepted, opening_balance=500.0)
    path = workbook.build_workbook(sales, kpi_sql.monthly(con), tmp_path / "w.xlsx",
                                   period=period, expenses=exp, opening_balance=500.0)
    dash = load_workbook(path)["Dashboard"]

    def cell(address: str):
        return dash[address.split("!")[1].replace("$", "")]

    assert dash["A29"].value == "Period start"
    assert cell(sheet_cells.PERIOD_START).value.date().isoformat() == "2024-01-01"
    assert cell(sheet_cells.PERIOD_END).value.date().isoformat() == "2024-03-31"
    assert dash["A31"].value == "Opening balance (stated)"
    assert cell(sheet_cells.OPENING_BALANCE).value == 500.0
    assert dash[f"A{sheet_cells.QUALITY_ROW}"].value == "Data quality"
