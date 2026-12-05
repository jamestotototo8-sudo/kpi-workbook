"""Write the KPI workbook: KPI cells are live formulas over the Clean Data sheet.

Sheets:
- Summary       one printable page for the owner: headline KPIs, data quality
                and how many months each flag rule calls unusual. Every value
                is a formula over the Dashboard, Flags or Monthly sheet
- Dashboard     headline KPIs (formulas over Monthly), the stated opening
                balance and the cash totals, and data-quality counts; beside
                them two native charts that read the Monthly sheet: a bar
                chart of net revenue by month (partial months in a lighter
                colour) and a line chart of month-over-month growth
- Monthly       one row per calendar month; every KPI column is a formula,
                including the days of the month the data period covers and
                whether the month is full or partial (from the period dates on
                the Dashboard). Growth is n/a when either month is partial.
                Then the cash view: cash in, cash out, net cash flow, opening
                and closing balance. Column AG, flags, counts the rules
                that call the month unusual (a formula over the Flags sheet);
                conditional formatting highlights the month, its net revenue
                and that count when it is above 0. After it, mom_growth_chart
                repeats month-over-month growth for the chart, with #N/A where
                growth is n/a, so the chart has no point there instead of a 0%.
- Flags         each unusual month under each of the three rules in flags.py,
                with the month it was compared with, the numbers that
                triggered it and the rule written out in full; below it, how
                many months each rule called unusual, normal, and so on
- Line Types    each line type, whether it counts in revenue and why, its
                product_id codes, and its lines and amount (formulas)
- Clean Data    the accepted lines with their line type; amount is a formula
                (quantity x unit price). When the file has cost data, two more
                formula columns: cost_amount (quantity x unit cost) and
                amount_with_cost (the amount, only on lines with a unit cost).
                Then the customer columns: customer_month (1 on the first sold
                product line of each customer in a month), first_month and
                last_month (the customer's first and last month with a sale),
                repeat_customer and repeat_overall (formulas), and
                amount_no_customer (the amount on lines without a customer_id)
- Expenses      the accepted expense rows (only when the file has expense data)
- Rejected Rows each quarantined sales or expense row with its sheet, row, column, code, reason and fix
- Unmatched Cancellations
                each cancellation line with no (or not enough) earlier sale of the
                same product to the same customer, or with no customer ID
                (cancellations.py); its unmatched value is a formula
- Definitions   every KPI, data-period and cash term, flag rule and result,
                data-quality count, validation code and line type in plain
                words (definitions.py), with where it is in the workbook and
                the section of docs/HOW_IT_WORKS.md that works an example


Each sheet is written by its own module; this one creates the sheets in order
and passes each writer the rows the others need:
- sheet_cells.py    'not available' texts, number formats, put_text
- data_sheets.py    Clean Data, Expenses, Line Types, Rejected Rows,
                    Unmatched Cancellations
- monthly_sheet.py  Monthly and Flags
- report_sheets.py  Dashboard, Summary and Definitions
- charts.py         the two Dashboard charts

Text from the input file is always stored as text, so a value such as
'=HYPERLINK(...)' or '+1-2' is shown as written and never runs as a formula.
"""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook

from .cancellations import match_cancellations
from .charts import GROWTH_CHART_TITLE, PARTIAL_BAR_COLOUR, REVENUE_CHART_TITLE, add_charts
from .clean import CleanResult
from .data_sheets import (REJECTED_HEADERS, rejected_records, write_cancellations,
                          write_clean_data, write_expenses, write_line_types, write_rejected)
from .expenses import ExpenseResult
from .flags import all_flags, series_from_months
from .kpi_sql import MonthKpi, Period, data_period
from .monthly_sheet import (FLAG_HEADERS, MONTHLY_HEADERS, NO_FLAGS, write_flags,
                            write_monthly)
from .report_sheets import (DEFINITION_HEADERS, SUMMARY_KPIS, SUMMARY_TITLE,
                            write_dashboard, write_definitions, write_summary)
from .sheet_cells import (CASH_FIELDS, NO_COST_DATA, NO_EXPENSE_DATA, NO_EXPENSES_OR_OPENING,
                          NO_OPENING_BALANCE, NOT_AVAILABLE, cash_not_available, put_text)

# The names above that build_workbook does not use are kept importable from
# kpi_workbook.workbook, where they were before the sheets had their own modules.
__all__ = ["CASH_FIELDS", "DEFINITION_HEADERS", "EXCEL_MAX_ROWS", "FLAG_HEADERS",
           "GROWTH_CHART_TITLE", "MONTHLY_HEADERS", "NO_COST_DATA", "NO_EXPENSE_DATA",
           "NO_EXPENSES_OR_OPENING", "NO_FLAGS", "NO_OPENING_BALANCE", "NOT_AVAILABLE",
           "PARTIAL_BAR_COLOUR", "REJECTED_HEADERS", "REVENUE_CHART_TITLE", "SUMMARY_KPIS",
           "SUMMARY_TITLE", "add_charts", "build_workbook", "cash_not_available", "put_text",
           "rejected_records"]

EXCEL_MAX_ROWS = 1_048_576


def build_workbook(result: CleanResult, months: list[MonthKpi], path: str | Path,
                   source_name: str = "", period: Period | None = None,
                   expenses: ExpenseResult | None = None,
                   opening_balance: float | None = None) -> Path:
    """`period` must be the one the months were computed with (kpi_sql.period);
    by default it is taken from the first and last order date, as in kpi_sql.
    `expenses` and `opening_balance` must be the ones given to kpi_sql.load."""
    if len(result.accepted) + 1 > EXCEL_MAX_ROWS:
        raise ValueError(
            f"{len(result.accepted):,} accepted lines do not fit on one Excel sheet "
            f"(limit {EXCEL_MAX_ROWS - 1:,} data rows). Split the file by period.")
    wb = Workbook()
    summary_ws = wb.active  # the first sheet: the file opens on the one-page summary
    summary_ws.title = "Summary"
    dashboard = wb.create_sheet("Dashboard")
    monthly_ws = wb.create_sheet("Monthly")
    flags_ws = wb.create_sheet("Flags")
    line_types_ws = wb.create_sheet("Line Types")
    clean_ws = wb.create_sheet("Clean Data")
    rejected_ws = wb.create_sheet("Rejected Rows")
    cancellations_ws = wb.create_sheet("Unmatched Cancellations")
    definitions_ws = wb.create_sheet("Definitions")
    # the SQL view decides: cash out is None (not available) without expense data
    has_expenses = any(m.cash_out is not None for m in months)
    last_expense = 1
    if has_expenses:
        last_expense = write_expenses(wb.create_sheet("Expenses", 6), expenses)
    cancellations = match_cancellations(result.accepted)
    # the SQL view decides: margin fields are None (not available) without cost data
    cost_data = any(m.revenue_with_cost is not None for m in months)
    if period is None:
        period = data_period(result.accepted)
    last_clean = write_clean_data(clean_ws, result, cost_data)
    series = series_from_months(months)
    last_flag = write_flags(flags_ws, series, all_flags(series))
    last_month = write_monthly(monthly_ws, months, last_clean, cost_data, last_expense,
                               has_expenses, opening_balance is not None, last_flag)
    write_line_types(line_types_ws, last_clean)
    write_rejected(rejected_ws, result, expenses)
    write_cancellations(cancellations_ws, cancellations)
    dash_rows = write_dashboard(dashboard, result, last_month, source_name, cancellations,
                                cost_data, last_clean, period, expenses, has_expenses,
                                opening_balance)
    write_summary(summary_ws, dashboard, dash_rows, source_name, last_month, last_flag)
    write_definitions(definitions_ws, dash_rows)
    add_charts(dashboard, monthly_ws, months)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path
