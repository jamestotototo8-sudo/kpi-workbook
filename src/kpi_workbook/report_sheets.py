"""The sheets an owner reads first: the Dashboard (headline KPIs, data period,
cash and data quality, all formulas over Monthly), the one-page Summary (copies
of Dashboard, Flags and Monthly cells) and the Definitions sheet."""

from __future__ import annotations

from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from .cancellations import MATCHED, NO_CUSTOMER, PARTLY, UNMATCHED, CancellationReport
from .clean import CleanResult
from .data_sheets import clean_ranges
from .definitions import DEFINITIONS, RULE_NAMES
from .expenses import ExpenseResult
from .kpi_sql import Period
from .line_types import PRODUCT
from .monthly_sheet import FLAG_COLUMN, MONTHLY_HEADERS, flag_count_rows
from .sheet_cells import (HEADER_FILL, HEADER_FONT, MONEY, NO_COST_DATA, NOT_AVAILABLE,
                          PERCENT, QUALITY_ROW, cash_not_available, put_text, write_header)

# Summary: Dashboard labels shown, each with a note on how to read it
SUMMARY_KPIS = (
    ("Period start", "Taken from the order dates or stated; see the Dashboard."),
    ("Period end", "The first and last day of the data period."),
    ("Latest full month", "The growth figures below are for this month."),
    ("Net revenue", "Products, postage, discounts and adjustments; no fees or tests."),
    ("Orders", "Distinct orders with at least one sold product line."),
    ("Average order value", "Gross sales / orders."),
    ("Month-over-month growth, latest full month", "n/a when it cannot be measured."),
    ("Year-over-year growth, latest full month", "n/a with under 12 months of history."),
    ("Gross margin", "Only lines with a unit cost: read with cost coverage."),
    ("Margin %", "Gross margin / revenue with unit cost."),
    ("Cost coverage", "Share of gross sales the margin speaks for."),
    ("Repeat-customer rate", "Read with the share without customer ID below."),
    ("Share of net revenue without customer ID",
     "Net revenue that no customer can be tied to."),
    ("Net cash flow", "Cash in (net revenue) - expenses."),
    ("Closing balance, end of period", "Opening balance + net cash flow."),
)
# Summary: (label, Dashboard label, note); a label missing from the Dashboard
# (expense rows without an Expenses sheet) is left out
SUMMARY_QUALITY = (
    ("Rows read", "Rows read", "Rows read = rows accepted + rows rejected."),
    ("Rows accepted", "Rows accepted", "Every KPI uses only these rows."),
    ("Rows rejected", "Rows rejected", "Each is on Rejected Rows with its reason and fix."),
    ("Expense rows rejected", "Expense rows rejected",
     "Each is on Rejected Rows with its reason and fix."),
    ("Cancellation lines without a matching sale", UNMATCHED,
     "No earlier sale of the product to the customer in the file."),
    ("Value without a matching sale", "Value without a matching sale",
     "Lowers revenue with no sale to offset it. See Unmatched Cancellations."),
)
SUMMARY_TITLE = "KPI summary"
SUMMARY_NOTE = ("Every value on this page is a formula over the Dashboard, Flags and "
                "Monthly sheets. n/a means the KPI cannot be measured on this data; "
                "each term is explained on the Definitions sheet.")
DEFINITION_HEADERS = ["term", "group", "where in this workbook", "definition",
                      "not available when", "docs/HOW_IT_WORKS.md section"]


def latest_full(col: str, last_month_row: int) -> str:
    """Column `col` of the last full month on Monthly. Only the first and the last
    month can be partial, so it is the last month or the one before; n/a if
    neither is full."""
    lr = last_month_row
    inner = f'"{NOT_AVAILABLE}"'
    if lr >= 3:
        inner = f'IF(Monthly!AA{lr - 1}="full",Monthly!{col}{lr - 1},"{NOT_AVAILABLE}")'
    return f'=IF(Monthly!AA{lr}="full",Monthly!{col}{lr},{inner})'


def write_dashboard(ws, result: CleanResult, last_month_row: int, source_name: str,
                     cancellations: CancellationReport, cost_data: bool,
                     last_clean_row: int, period: Period | None,
                     expenses: ExpenseResult | None = None, has_expenses: bool = False,
                     opening_balance: float | None = None) -> dict[str, int]:
    """Returns the row of each label in column A (indented labels stripped)."""
    ws["A1"] = "KPI workbook"
    ws["A1"].font = Font(bold=True, size=14)
    put_text(ws["A2"], f"Source: {source_name}")
    ws["A4"], ws["B4"], ws["C4"] = "KPI", "Value", "Definition"
    for cell in ws[4]:
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
    lr = max(last_month_row, 2)
    rows = [
        ("Net revenue", f"=SUM(Monthly!H2:H{lr})", MONEY,
         "Product revenue + postage + discounts + adjustments. Fees and test lines "
         "are not included."),
        ("Product revenue", f"=SUM(Monthly!D2:D{lr})", MONEY,
         "Gross sales plus returns and cancellations, product lines only."),
        ("Gross sales", f"=SUM(Monthly!B2:B{lr})", MONEY,
         "Sum of quantity x unit price on product lines with quantity above 0."),
        ("Returns and cancellations", f"=SUM(Monthly!C2:C{lr})", MONEY,
         "Sum of quantity x unit price on product lines with negative quantity."),
        ("Postage", f"=SUM(Monthly!E2:E{lr})", MONEY,
         "Postage and carriage charged to customers, less postage refunded."),
        ("Discounts", f"=SUM(Monthly!F2:F{lr})", MONEY, "Discount lines (negative)."),
        ("Adjustments", f"=SUM(Monthly!G2:G{lr})", MONEY,
         "Manual lines, adjustments and sample credits typed in by staff."),
        ("Orders", f"=SUM(Monthly!I2:I{lr})", "#,##0",
         "Distinct order_ids with at least one sold product line, counted per month."),
        ("Average order value", f'=IF(B12=0,"{NOT_AVAILABLE}",B7/B12)', MONEY,
         "Gross sales / orders. Postage is not part of the order value."),
        ("Month-over-month growth, latest full month", latest_full("K", lr), PERCENT,
         "Net revenue of the latest full month / the month before - 1; n/a if the "
         "month before was partial, zero or negative."),
        ("Fees (not in revenue)", f"=SUM(Monthly!L2:L{lr})", MONEY,
         "Bank charges, Amazon fees, commission: costs, not sales. See Line Types."),
        ("Test lines (not in revenue)", f"=SUM(Monthly!M2:M{lr})", MONEY,
         "Test products entered to try the system: not real sales."),
    ]
    rng = clean_ranges(last_clean_row, cost_data)
    margin = [
        ("Gross margin", f"=SUM(Monthly!P2:P{lr})", MONEY,
         "Revenue with unit cost - cost of goods. Product lines with a unit cost only."),
        ("Margin %", f'=IF(B20<=0,"{NOT_AVAILABLE}",B17/B20)', PERCENT,
         "Gross margin / revenue with unit cost; n/a if that revenue is not above 0."),
        ("Cost of goods", f"=SUM(Monthly!O2:O{lr})", MONEY,
         "Quantity x unit cost on product lines with a unit cost (returns take it back)."),
        ("Revenue with unit cost", f"=SUM(Monthly!N2:N{lr})", MONEY,
         "Product revenue on lines that have a unit cost: what the margin is measured on."),
        ("Cost coverage", f'=IF(B7=0,"{NOT_AVAILABLE}",SUMIFS({rng["with_cost"]},'
                          f'{rng["type"]},"{PRODUCT}",{rng["qty"]},">0")/B7)', PERCENT,
         "Share of gross sales on lines with a unit cost. Below 100%, the margin "
         "covers only part of sales; lines without cost are never estimated (W202)."),
    ]
    if not cost_data:
        margin = [(label, None, None, "The file has no unit cost on any product line, "
                                      "so margin cannot be measured and is not estimated.")
                  for label, _, _, _ in margin]
    rows += margin
    rows += [
        ("Customers with a sale", f"=SUM(Monthly!S2:S{lr})-SUM(Monthly!T2:T{lr})", "#,##0",
         "Distinct customer_ids with a sold product line in the file: each customer is "
         "counted once, in the first month they bought (monthly customers - repeat)."),
        ("Repeat customers", f"=SUM({rng['repeat_overall']})", "#,##0",
         "Customers who bought in two or more different months of the file."),
        ("Repeat-customer rate", f'=IF(B22=0,"{NOT_AVAILABLE}",B23/B22)', PERCENT,
         "Repeat customers / customers with a sale. Lines without a customer ID "
         "cannot be counted: read it with the share below."),
        ("Net revenue without customer ID", f"=SUM(Monthly!V2:V{lr})", MONEY,
         "Net revenue on lines with a blank customer_id (W201): not in the repeat rate."),
        ("Share of net revenue without customer ID", f'=IF(B5<=0,"{NOT_AVAILABLE}",B25/B5)',
         PERCENT, "Net revenue without customer ID / net revenue; n/a if net revenue "
                  "is not above 0."),
        ("Latest full month", latest_full("A", lr), None,
         "The last month the data covers from its first to its last day. A partial "
         "month (Monthly column AA) is shown but never used for growth."),
        ("Year-over-year growth, latest full month", latest_full("X", lr), PERCENT,
         "Net revenue of the latest full month / the same month one year earlier - 1; "
         "n/a with under 12 months of history, or if that month was partial, zero or "
         "negative."),
    ]
    for i, (label, formula, fmt, meaning) in enumerate(rows, start=5):
        ws.cell(i, 1, label)
        if formula is None:
            put_text(ws.cell(i, 2), NO_COST_DATA)
        else:
            ws.cell(i, 2, formula)
            if fmt:
                ws.cell(i, 2).number_format = fmt
        ws.cell(i, 3, meaning)
    # the data period: the Monthly days_covered formulas read these two cells
    how = ("stated with --period-start / --period-end" if period and period.stated
           else "first and last order date in the file")
    for i, (label, day) in enumerate((("Period start", period and period.start),
                                      ("Period end", period and period.end)), start=29):
        ws.cell(i, 1, label)
        if day is not None:
            ws.cell(i, 2, day).number_format = "yyyy-mm-dd"
        ws.cell(i, 3, f"Data period: {how}. A first or last month the period does not "
                      "cover in full is marked partial.")
    has_opening = opening_balance is not None
    cash = [
        ("Opening balance (stated)", "stated_opening_balance", opening_balance,
         "Cash at the start of the period, as stated with --opening-balance. Monthly "
         "column AE reads this cell: change it and the balances follow."),
        ("Cash in", "cash_in", f"=SUM(Monthly!AB2:AB{lr})",
         "Net revenue, taken as paid in the month of the order (no credit terms are "
         "known). Fees and test lines are not counted."),
        ("Cash out", "cash_out", f"=SUM(Monthly!AC2:AC{lr})",
         "Sum of the amounts on the Expenses sheet."),
        ("Net cash flow", "net_cash_flow", f"=SUM(Monthly!AD2:AD{lr})",
         "Cash in - cash out."),
        ("Closing balance, end of period", "closing_balance", f"=Monthly!AF{lr}",
         "Opening balance + net cash flow of every month: the last month's closing "
         "balance on Monthly."),
    ]
    for i, (label, name, value, meaning) in enumerate(cash, start=31):
        ws.cell(i, 1, label)
        reason = None if name == "cash_in" else cash_not_available(name, has_expenses,
                                                                   has_opening)
        if reason is None:
            ws.cell(i, 2, value).number_format = MONEY
        else:
            put_text(ws.cell(i, 2), reason)
        ws.cell(i, 3, meaning)
    ws[f"A{QUALITY_ROW}"] = "Data quality"
    ws[f"A{QUALITY_ROW}"].font = Font(bold=True)
    quality = [("Rows read", result.rows_read), ("Rows accepted", len(result.accepted)),
               ("Rows rejected", len(result.rejected))]
    quality += [(f"  rejected {code}", n) for code, n in result.rejected_by_code().items()]
    quality += [(f"  warning {code}", n) for code, n in result.warnings_by_code().items()]
    if expenses is not None:
        quality += [("Expense rows read", expenses.rows_read),
                    ("Expense rows accepted", len(expenses.accepted)),
                    ("Expense rows rejected", len(expenses.rejected))]
        quality += [(f"  rejected expense {code}", n)
                    for code, n in expenses.rejected_by_code().items()]
    quality += [("Cancellation lines checked", cancellations.lines_checked)]
    quality += [(f"  {status}", cancellations.count(status))
                for status in (MATCHED, PARTLY, UNMATCHED, NO_CUSTOMER)]
    quality += [("Value without a matching sale", round(cancellations.unmatched_value, 2))]
    for i, (label, n) in enumerate(quality, start=QUALITY_ROW + 1):
        ws.cell(i, 1, label)
        ws.cell(i, 2, n)
        if label.startswith("Cancellation"):
            ws.cell(i, 3, "Product lines with negative quantity, checked against earlier "
                          "sales of the same product to the same customer. "
                          "See Unmatched Cancellations.")
        if label.startswith("Value"):
            ws.cell(i, 2).number_format = MONEY
            ws.cell(i, 3, "Units with no earlier sale in this file x unit price. "
                          "They lower revenue with no sale to offset, often a sale "
                          "from before the period.")
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 80
    return {str(c.value).strip(): c.row for c in ws["A"][4:] if c.value is not None}


def _section(ws, r: int, title: str) -> None:
    for c, text in enumerate((title, "Value", "How to read it"), 1):
        cell = ws.cell(r, c, text)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL


def write_summary(ws, dashboard_ws, dash_rows: dict[str, int], source_name: str,
                   last_month_row: int, last_flag_row: int) -> int:
    """One printable page: headline KPIs and data quality copied from the
    Dashboard (=Dashboard!B<row>, with the Dashboard's number format), then how
    many months each flag rule calls unusual (from the Flags count table) and
    how many months at least one rule flags (from Monthly column AG).
    Returns the last row of the page."""
    ws["A1"] = SUMMARY_TITLE
    ws["A1"].font = Font(bold=True, size=14)
    put_text(ws["A2"], f"Source: {source_name}")
    wrap = Alignment(wrap_text=True, vertical="top")
    # a long 'not available: ...' text wraps inside the value cell, not cut off
    value_wrap = Alignment(wrap_text=True, vertical="top", horizontal="right")

    def copy(r: int, label: str, dash_label: str, note: str, count: bool = False) -> None:
        dr = dash_rows[dash_label]
        ws.cell(r, 1, label).alignment = wrap
        value = ws.cell(r, 2, f"=Dashboard!B{dr}")
        fmt = dashboard_ws.cell(dr, 2).number_format
        # the data-quality counts are plain numbers on the Dashboard
        value.number_format = "#,##0" if count and fmt == "General" else fmt
        value.alignment = value_wrap
        ws.cell(r, 3, note).alignment = wrap

    r = 4
    _section(ws, r, "Headline KPIs")
    for label, note in SUMMARY_KPIS:
        r += 1
        copy(r, label, label, note)
    r += 2
    _section(ws, r, "Data quality")
    for label, dash_label, note in SUMMARY_QUALITY:
        if dash_label in dash_rows:
            r += 1
            copy(r, label, dash_label, note, count=True)
    r += 2
    _section(ws, r, "Unusual months")
    for rule, fr in flag_count_rows(last_flag_row).items():
        r += 1
        ws.cell(r, 1, f"Months unusual, {RULE_NAMES[rule]} rule").alignment = wrap
        ws.cell(r, 2, f"=Flags!B{fr}").alignment = value_wrap
        ws.cell(r, 3, f'="of "&(Flags!B{fr}+Flags!C{fr})&" months the rule could test"'
                ).alignment = wrap
    lr = max(last_month_row, 2)
    r += 1
    ws.cell(r, 1, "Months flagged by at least one rule").alignment = wrap
    ws.cell(r, 2, f'=COUNTIF(Monthly!{FLAG_COLUMN}2:{FLAG_COLUMN}{lr},">0")'
            ).alignment = value_wrap
    ws.cell(r, 3, f'="of "&COUNTA(Monthly!A2:A{lr})&" months; each is on the Flags sheet '
                  f'with its rule and numbers"').alignment = wrap
    r += 2
    ws.cell(r, 1, SUMMARY_NOTE).alignment = wrap
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
    ws.row_dimensions[r].height = 45
    for col, width in zip("ABC", (40, 22, 50)):
        ws.column_dimensions[col].width = width
    # one portrait page when printed or saved as PDF
    ws.print_area = f"A1:C{r}"
    ws.page_setup.orientation = "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    return r


def write_definitions(ws, dash_rows: dict[str, int]) -> None:
    """One row per entry of definitions.DEFINITIONS, with where it is in this
    workbook: its Dashboard cell (when the term is a Dashboard label), its
    Monthly column and any other place."""
    write_header(ws, DEFINITION_HEADERS)
    monthly_col = {h: get_column_letter(i) for i, h in enumerate(MONTHLY_HEADERS, 1)}
    wrap = Alignment(wrap_text=True, vertical="top")
    for r, d in enumerate(DEFINITIONS, start=2):
        where = []
        if d.term in dash_rows:
            where.append(f"Dashboard B{dash_rows[d.term]}")
        if d.monthly:
            where.append(f"Monthly {monthly_col[d.monthly]} ({d.monthly})")
        if d.where:
            where.append(d.where)
        for c, text in enumerate((d.term, d.group, "; ".join(where), d.meaning,
                                  d.not_available, f"section {d.section}"), 1):
            put_text(ws.cell(r, c), text)
            ws.cell(r, c).alignment = wrap
    for col, width in zip("ABCDEF", (36, 15, 34, 80, 44, 14)):
        ws.column_dimensions[col].width = width
