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

Text from the input file is always stored as text, so a value such as
'=HYPERLINK(...)' or '+1-2' is shown as written and never runs as a formula.
"""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.cell import Cell
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.marker import DataPoint
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import column_index_from_string, get_column_letter

from .cancellations import (MATCHED, NO_CUSTOMER, PARTLY, UNMATCHED, CancellationReport,
                            match_cancellations)
from .clean import CleanResult, record_as_text
from .definitions import DEFINITIONS, RULE_NAMES
from .expenses import ExpenseResult
from .flags import (MAD_SCORE_LIMIT, MOM_LIMIT, RULES, YOY_LIMIT, Flag, Point,
                    all_flags, rule_text, series_from_months, status_counts,
                    unusual_months)
from .kpi_sql import MonthKpi, Period, data_period
from .line_types import LINE_TYPES, PRODUCT

EXCEL_MAX_ROWS = 1_048_576
NOT_AVAILABLE = "n/a"
NO_COST_DATA = "not available: no cost data"
HEADER_FONT = Font(bold=True, color="FFFFFF")
HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
MONEY = "#,##0.00"
PERCENT = "0.0%"
NO_EXPENSE_DATA = "not available: no expense data"
NO_OPENING_BALANCE = "not available: no opening balance"
NO_EXPENSES_OR_OPENING = "not available: no expense data or opening balance"
# Dashboard: KPIs in rows 5-28, period 29-30, cash 31-35, data quality from row 38
QUALITY_ROW = 38
PERIOD_START, PERIOD_END = "Dashboard!$B$29", "Dashboard!$B$30"
OPENING_BALANCE = "Dashboard!$B$31"
PARTIAL_FILL = PatternFill("solid", fgColor="FCE4D6")
FLAG_FILL = PatternFill("solid", fgColor="FFEB9C", bgColor="FFEB9C")
FLAG_FONT = Font(bold=True, color="9C5700")
FLAG_COLUMN = "AG"  # Monthly: number of rules that call the month unusual
# Monthly columns highlighted when a month is flagged: month, net revenue, flags
FLAG_HIGHLIGHT_COLUMNS = ("A", "H", FLAG_COLUMN)
NO_FLAGS = "No month is unusual under any of the three rules."
# Monthly: month-over-month growth for the chart, #N/A where growth is n/a.
# A line chart draws text such as "n/a" as 0 (a fake 0% month); #N/A is skipped.
CHART_GROWTH_COLUMN = "AH"
NET_REVENUE_COLUMN, MOM_GROWTH_COLUMN = "H", "K"
REVENUE_CHART_TITLE = "Net revenue by month (light bar = partial month)"
GROWTH_CHART_TITLE = "Month-over-month growth (no point = n/a)"
REVENUE_CHART_ANCHOR, GROWTH_CHART_ANCHOR = "E4", "E22"
BAR_COLOUR, PARTIAL_BAR_COLOUR = "1F4E79", "F4B183"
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

CLEAN_HEADERS = ["source_row", "order_id", "order_date", "month", "customer_id",
                 "product_id", "description", "line_type", "quantity", "unit_price",
                 "unit_cost", "amount", "order_count", "country"]
COST_HEADERS = ["cost_amount", "amount_with_cost"]  # Clean Data O, P; only with cost data
# Clean Data, after the cost columns (Q-V with cost data, O-T without)
CUSTOMER_HEADERS = ["customer_month", "first_month", "last_month", "repeat_customer",
                    "repeat_overall", "amount_no_customer"]
MONTHLY_HEADERS = ["month", "gross_sales", "returns", "product_revenue", "postage",
                   "discounts", "adjustments", "net_revenue", "orders", "aov", "mom_growth",
                   "fees_excluded", "test_excluded", "revenue_with_cost", "cost_of_goods",
                   "gross_margin", "margin_pct", "cost_coverage", "customers",
                   "repeat_customers", "repeat_rate", "revenue_no_customer",
                   "no_customer_share", "yoy_growth", "days_in_month", "days_covered",
                   "month_status", "cash_in", "cash_out", "net_cash_flow",
                   "opening_balance", "closing_balance", "flags", "mom_growth_chart"]
FLAG_HEADERS = ["month", "rule", "net_revenue", "compared_with", "compared_value", "change",
                "median", "mad", "score", "limit", "numbers", "rule_text"]
FLAG_COUNT_HEADERS = ["rule", "unusual", "normal", "not enough history", "not comparable",
                      "partial month", "rule_text"]
LIMITS = {"mom": MOM_LIMIT, "yoy": YOY_LIMIT, "mad": MAD_SCORE_LIMIT}
EXPENSE_HEADERS = ["source_row", "date", "month", "category", "description", "amount"]
EXPENSE_RANGE_MONTH, EXPENSE_RANGE_AMOUNT = "C", "F"
CASH_FIELDS = ("cash_out", "net_cash_flow", "opening_balance", "closing_balance",
               "stated_opening_balance")
LINE_TYPE_HEADERS = ["line_type", "in_revenue", "product_id codes", "lines", "amount",
                     "why"]
REJECTED_HEADERS = ["sheet", "row", "column", "code", "reason", "fix", "value"]
CANCELLATION_HEADERS = ["source_row", "order_id", "order_date", "customer_id", "product_id",
                        "description", "quantity", "unit_price", "amount", "status",
                        "matched_units", "unmatched_units", "unmatched_value"]


def cash_not_available(name: str, has_expenses: bool, has_opening: bool) -> str | None:
    """The text a cash cell holds when it cannot be calculated, or None when it can.

    Cash out and net cash flow need expenses; the stated opening balance needs
    --opening-balance; the monthly opening and closing balances need both."""
    if name in ("cash_out", "net_cash_flow"):
        return None if has_expenses else NO_EXPENSE_DATA
    if name == "stated_opening_balance":
        return None if has_opening else NO_OPENING_BALANCE
    if name in ("opening_balance", "closing_balance"):
        if not has_expenses and not has_opening:
            return NO_EXPENSES_OR_OPENING
        if not has_expenses:
            return NO_EXPENSE_DATA
        return None if has_opening else NO_OPENING_BALANCE
    raise ValueError(f"{name} is not a cash field")


def put_text(cell: Cell, value: str) -> None:
    """Store a value as plain text even if it starts with =, +, - or @."""
    cell.value = value
    cell.data_type = "s"


def _header(ws, headers: list[str]) -> None:
    ws.append(headers)
    for cell in ws[1]:
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
    ws.freeze_panes = "A2"


def _customer_columns(cost_data: bool) -> dict[str, str]:
    """Clean Data column letters of the customer columns."""
    first = len(CLEAN_HEADERS) + (len(COST_HEADERS) if cost_data else 0) + 1
    return {name: get_column_letter(first + i) for i, name in enumerate(CUSTOMER_HEADERS)}


def customer_spans(result: CleanResult) -> dict[str, tuple[str, str]]:
    """customer_id -> (first month, last month) with a sold product line."""
    spans: dict[str, tuple[str, str]] = {}
    for line in result.accepted:
        if line.customer_id is None or line.line_type != PRODUCT or line.quantity <= 0:
            continue
        month = line.order_date.strftime("%Y-%m")
        first, last = spans.get(line.customer_id, (month, month))
        spans[line.customer_id] = (min(first, month), max(last, month))
    return spans


def _write_clean_data(ws, result: CleanResult, cost_data: bool) -> int:
    _header(ws, CLEAN_HEADERS + (COST_HEADERS if cost_data else []) + CUSTOMER_HEADERS)
    cc = _customer_columns(cost_data)
    spans = customer_spans(result)
    counted: set[tuple[str, str]] = set()
    customer_counted: set[tuple[str, str]] = set()
    r = 1
    for line in result.accepted:
        r += 1
        month = line.order_date.strftime("%Y-%m")
        line_type = line.line_type
        # 1 on the first sold product line of each order in a month, so SUMIFS counts orders
        key = (month, line.order_id)
        first = line_type == PRODUCT and line.quantity > 0 and key not in counted
        if first:
            counted.add(key)
        # 1 on the first sold product line of each customer in a month
        ckey = (month, line.customer_id or "")
        first_of_customer = (line_type == PRODUCT and line.quantity > 0
                             and line.customer_id is not None
                             and ckey not in customer_counted)
        if first_of_customer:
            customer_counted.add(ckey)
        ws.cell(r, 1, line.row)
        put_text(ws.cell(r, 2), line.order_id)
        ws.cell(r, 3, line.order_date).number_format = "yyyy-mm-dd hh:mm"
        put_text(ws.cell(r, 4), month)
        if line.customer_id is not None:
            put_text(ws.cell(r, 5), line.customer_id)
        put_text(ws.cell(r, 6), line.product_id)
        put_text(ws.cell(r, 7), line.description)
        put_text(ws.cell(r, 8), line_type)
        ws.cell(r, 9, line.quantity)
        ws.cell(r, 10, line.unit_price).number_format = MONEY
        if line.unit_cost is not None:
            ws.cell(r, 11, line.unit_cost).number_format = MONEY
        ws.cell(r, 12, f"=I{r}*J{r}").number_format = MONEY
        ws.cell(r, 13, 1 if first else 0)
        put_text(ws.cell(r, 14), line.country)
        if cost_data:
            # blank text when the line has no unit cost, so SUMIFS skips it
            ws.cell(r, 15, f'=IF(ISNUMBER(K{r}),I{r}*K{r},"")').number_format = MONEY
            ws.cell(r, 16, f'=IF(ISNUMBER(K{r}),L{r},"")').number_format = MONEY
        flag, fm, lm = cc["customer_month"], cc["first_month"], cc["last_month"]
        ws[f"{flag}{r}"] = 1 if first_of_customer else 0
        if line.customer_id in spans:
            put_text(ws[f"{fm}{r}"], spans[line.customer_id][0])
            put_text(ws[f"{lm}{r}"], spans[line.customer_id][1])
        # months are 'YYYY-MM' text, so comparing them as text compares dates
        ws[f"{cc['repeat_customer']}{r}"] = f"=IF(AND({flag}{r}=1,{fm}{r}<D{r}),1,0)"
        ws[f"{cc['repeat_overall']}{r}"] = (f"=IF(AND({flag}{r}=1,{fm}{r}=D{r},"
                                            f"{lm}{r}>{fm}{r}),1,0)")
        ws[f"{cc['amount_no_customer']}{r}"] = f"=IF(ISBLANK(E{r}),L{r},0)"
        ws[f"{cc['amount_no_customer']}{r}"].number_format = MONEY
    widths = [10, 10, 17, 9, 11, 13, 36, 11, 9, 10, 10, 11, 11, 16]
    widths += [12, 16] if cost_data else []
    widths += [15, 12, 11, 16, 15, 19]
    for i, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    return r


def _clean_ranges(last_clean_row: int, cost_data: bool = False) -> dict[str, str]:
    n = max(last_clean_row, 2)
    cols = [("month", "D"), ("type", "H"), ("qty", "I"), ("amount", "L"), ("count", "M"),
            ("cost", "O"), ("with_cost", "P")]
    cols += list(_customer_columns(cost_data).items())
    return {name: f"'Clean Data'!${col}$2:${col}${n}" for name, col in cols}


def _month_start(r: int) -> str:
    """Formula for the first day of the 'YYYY-MM' month in column A."""
    return f"DATE(VALUE(LEFT(A{r},4)),VALUE(RIGHT(A{r},2)),1)"


def _month_end(r: int) -> str:
    """Formula for the last day of that month (the day before the next month's 1st)."""
    return f"(DATE(VALUE(LEFT(A{r},4)),VALUE(RIGHT(A{r},2))+1,1)-1)"


def _growth(r: int, back: int) -> str:
    """Net revenue against the month `back` rows up; n/a if either month is
    partial or the earlier month's net revenue is not above 0."""
    p = r - back
    return (f'=IF(OR(AA{r}<>"full",AA{p}<>"full",H{p}<=0),"{NOT_AVAILABLE}",'
            f"H{r}/H{p}-1)")


def _write_expenses(ws, expenses: ExpenseResult) -> int:
    _header(ws, EXPENSE_HEADERS)
    r = 1
    for e in expenses.accepted:
        r += 1
        ws.cell(r, 1, e.row)
        ws.cell(r, 2, e.expense_date).number_format = "yyyy-mm-dd"
        put_text(ws.cell(r, 3), e.month)
        put_text(ws.cell(r, 4), e.category)
        put_text(ws.cell(r, 5), e.description)
        ws.cell(r, 6, e.amount).number_format = MONEY
    for col, width in zip("ABCDEF", (10, 12, 9, 16, 36, 12)):
        ws.column_dimensions[col].width = width
    return r


def _write_cash(ws, r: int, last_expense_row: int, has_expenses: bool,
                has_opening: bool) -> None:
    """Monthly columns AB cash in, AC cash out, AD net cash flow, AE opening
    balance, AF closing balance; a reason in place of what cannot be calculated."""
    ws.cell(r, 28, f"=H{r}")
    n = max(last_expense_row, 2)
    month_rng = f"Expenses!${EXPENSE_RANGE_MONTH}$2:${EXPENSE_RANGE_MONTH}${n}"
    amount_rng = f"Expenses!${EXPENSE_RANGE_AMOUNT}$2:${EXPENSE_RANGE_AMOUNT}${n}"
    formulas = {
        "cash_out": f"=SUMIFS({amount_rng},{month_rng},A{r})",
        "net_cash_flow": f"=AB{r}-AC{r}",
        # the first month opens with the balance stated on the Dashboard
        "opening_balance": f"={OPENING_BALANCE}" if r == 2 else f"=AF{r - 1}",
        "closing_balance": f"=AE{r}+AD{r}",
    }
    for col, (name, formula) in enumerate(formulas.items(), start=29):
        reason = cash_not_available(name, has_expenses, has_opening)
        if reason is None:
            ws.cell(r, col, formula)
        else:
            put_text(ws.cell(r, col), reason)
    for c in range(28, 33):
        ws.cell(r, c).number_format = MONEY


def _write_monthly(ws, months: list[MonthKpi], last_clean_row: int, cost_data: bool,
                   last_expense_row: int = 1, has_expenses: bool = False,
                   has_opening: bool = False, last_flag_row: int = 2) -> int:
    """Columns: A month, B gross sales, C returns, D product revenue, E postage,
    F discounts, G adjustments, H net revenue, I orders, J AOV, K growth,
    L fees (excluded), M test lines (excluded), N revenue with cost,
    O cost of goods, P gross margin, Q margin %, R cost coverage, S customers,
    T repeat customers, U repeat rate, V net revenue without customer ID,
    W its share of net revenue, X year-over-year growth, Y days in month,
    Z days the data period covers, AA 'full' or 'partial', AB cash in,
    AC cash out, AD net cash flow, AE opening balance, AF closing balance,
    AG flags (how many rules list the month on the Flags sheet), AH growth for
    the Dashboard chart (K, or #N/A where K is n/a).

    Without cost data N to R hold the text 'not available: no cost data'."""
    _header(ws, MONTHLY_HEADERS)
    rng = _clean_ranges(last_clean_row, cost_data)
    in_revenue = [t.name for t in LINE_TYPES if t.in_revenue]

    def total(r: int, line_type: str, extra: str = "") -> str:
        return (f'=SUMIFS({rng["amount"]},{rng["month"]},A{r},'
                f'{rng["type"]},"{line_type}"{extra})')

    for i, m in enumerate(months):
        r = i + 2
        put_text(ws.cell(r, 1), m.month)
        ws.cell(r, 2, total(r, PRODUCT, f',{rng["qty"]},">0"'))
        ws.cell(r, 3, total(r, PRODUCT, f',{rng["qty"]},"<0"'))
        ws.cell(r, 4, f"=B{r}+C{r}")
        ws.cell(r, 5, total(r, "postage"))
        ws.cell(r, 6, total(r, "discount"))
        ws.cell(r, 7, total(r, "adjustment"))
        ws.cell(r, 8, f"=D{r}+E{r}+F{r}+G{r}")
        ws.cell(r, 9, f"=SUMIFS({rng['count']},{rng['month']},A{r})")
        ws.cell(r, 10, f'=IF(I{r}=0,"{NOT_AVAILABLE}",B{r}/I{r})')
        if r == 2:
            put_text(ws.cell(r, 11), NOT_AVAILABLE)
        else:
            ws.cell(r, 11, _growth(r, 1))
        ws.cell(r, 12, total(r, "fee"))
        ws.cell(r, 13, total(r, "test"))
        if cost_data:
            ws.cell(r, 14, f'=SUMIFS({rng["with_cost"]},{rng["month"]},A{r},'
                           f'{rng["type"]},"{PRODUCT}")')
            ws.cell(r, 15, f'=SUMIFS({rng["cost"]},{rng["month"]},A{r},'
                           f'{rng["type"]},"{PRODUCT}")')
            ws.cell(r, 16, f"=N{r}-O{r}")
            ws.cell(r, 17, f'=IF(N{r}<=0,"{NOT_AVAILABLE}",P{r}/N{r})')
            ws.cell(r, 18, f'=IF(B{r}=0,"{NOT_AVAILABLE}",SUMIFS({rng["with_cost"]},'
                           f'{rng["month"]},A{r},{rng["type"]},"{PRODUCT}",'
                           f'{rng["qty"]},">0")/B{r})')
        else:
            for c in range(14, 19):
                put_text(ws.cell(r, c), NO_COST_DATA)
        ws.cell(r, 19, f"=SUMIFS({rng['customer_month']},{rng['month']},A{r})")
        ws.cell(r, 20, f"=SUMIFS({rng['repeat_customer']},{rng['month']},A{r})")
        if r == 2:  # the first month has no earlier month to look in
            put_text(ws.cell(r, 21), NOT_AVAILABLE)
        else:
            ws.cell(r, 21, f'=IF(S{r}=0,"{NOT_AVAILABLE}",T{r}/S{r})')
        ws.cell(r, 22, "=" + "+".join(
            f'SUMIFS({rng["amount_no_customer"]},{rng["month"]},A{r},{rng["type"]},"{t}")'
            for t in in_revenue))
        ws.cell(r, 23, f'=IF(H{r}<=0,"{NOT_AVAILABLE}",V{r}/H{r})')
        if r < 14:  # no month 12 rows up: under 12 months of history
            put_text(ws.cell(r, 24), NOT_AVAILABLE)
        else:
            ws.cell(r, 24, _growth(r, 12))
        ws.cell(r, 25, f"=DAY({_month_end(r)})")
        # the period dates on the Dashboard, clipped to this month
        ws.cell(r, 26, f"=MIN({_month_end(r)},{PERIOD_END})"
                       f"-MAX({_month_start(r)},{PERIOD_START})+1")
        ws.cell(r, 27, f'=IF(Z{r}<Y{r},"partial","full")')
        _write_cash(ws, r, last_expense_row, has_expenses, has_opening)
        ws[f"{FLAG_COLUMN}{r}"] = f"=COUNTIF(Flags!$A$2:$A${max(last_flag_row, 2)},A{r})"
        ws[f"{CHART_GROWTH_COLUMN}{r}"] = f"=IF(ISNUMBER(K{r}),K{r},NA())"
        ws[f"{CHART_GROWTH_COLUMN}{r}"].number_format = PERCENT
        if m.partial:
            for c in (1, 27):
                ws.cell(r, c).fill = PARTIAL_FILL
        for c in (2, 3, 4, 5, 6, 7, 8, 10, 12, 13, 14, 15, 16, 22):
            ws.cell(r, c).number_format = MONEY
        for c in (11, 17, 18, 21, 23, 24):
            ws.cell(r, c).number_format = PERCENT
    widths = (10, 13, 12, 16, 11, 11, 12, 13, 9, 11, 12, 14, 14, 17, 14, 13, 11, 13, 11, 17,
              12, 20, 18, 11, 13, 13, 13, 12, 12, 14, 16, 16, 8, 18)
    for i, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    if months:
        n = len(months) + 1
        ws.conditional_formatting.add(
            " ".join(f"{c}2:{c}{n}" for c in FLAG_HIGHLIGHT_COLUMNS),
            FormulaRule(formula=[f"${FLAG_COLUMN}2>0"], fill=FLAG_FILL, font=FLAG_FONT))
    return len(months) + 1


def _write_flags(ws, series: list[Point], results: dict[str, list[Flag]]) -> int:
    """One row per unusual (month, rule) from row 2: A month, B rule, C net
    revenue, D the month compared with, E its net revenue, F the change (MoM or
    YoY), G-I median, MAD and robust score (mad rule only), J the rule's limit,
    K the numbers in words, L the rule. Then a count of each result per rule.
    Returns the last row of the flag list (1 if there is none)."""
    _header(ws, FLAG_HEADERS)
    flagged = unusual_months(series, results)
    r = 1
    for fm in flagged:
        r += 1
        f = fm.flag
        put_text(ws.cell(r, 1), f.month)
        put_text(ws.cell(r, 2), f.rule)
        ws.cell(r, 3, fm.value).number_format = MONEY
        put_text(ws.cell(r, 4), fm.base_month)
        ws.cell(r, 5, fm.base_value).number_format = MONEY
        ws.cell(r, 6, f.change).number_format = PERCENT
        if f.rule == "mad":
            ws.cell(r, 7, f.median).number_format = PERCENT
            ws.cell(r, 8, f.mad).number_format = "0.0000"
            ws.cell(r, 9, f.score).number_format = "0.00"
        ws.cell(r, 10, LIMITS[f.rule]).number_format = "0.0" if f.rule == "mad" else "0%"
        put_text(ws.cell(r, 11), f.reason)
        put_text(ws.cell(r, 12), rule_text(f.rule))
    last = r
    if not flagged:
        put_text(ws.cell(2, 1), NO_FLAGS)
        r = 2
    r += 2
    for c, name in enumerate(FLAG_COUNT_HEADERS, 1):
        ws.cell(r, c, name).font = Font(bold=True)
    for rule in RULES:
        r += 1
        put_text(ws.cell(r, 1), rule)
        for c, n in enumerate(status_counts(results[rule]).values(), 2):
            ws.cell(r, c, n)
        put_text(ws.cell(r, 7), rule_text(rule))
    r += 2
    ws.cell(r, 1, "Net revenue is the SQL monthly figure that Monthly column H is "
                  "reconciled with. A partial month is never tested. A flag means "
                  "'look at this month', not 'this month is wrong'.")
    for i, width in enumerate((10, 8, 13, 14, 15, 10, 10, 9, 9, 8, 62, 100), 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    return last


def _write_line_types(ws, last_clean_row: int) -> None:
    _header(ws, LINE_TYPE_HEADERS)
    rng = _clean_ranges(last_clean_row)
    for r, t in enumerate(LINE_TYPES, start=2):
        put_text(ws.cell(r, 1), t.name)
        ws.cell(r, 2, "yes" if t.in_revenue else "no")
        put_text(ws.cell(r, 3), ", ".join(t.codes) if t.codes else "every other code")
        ws.cell(r, 4, f"=COUNTIF({rng['type']},A{r})").number_format = "#,##0"
        ws.cell(r, 5, f"=SUMIFS({rng['amount']},{rng['type']},A{r})").number_format = MONEY
        ws.cell(r, 6, t.reason)
    note = len(LINE_TYPES) + 3
    ws.cell(note, 1, "The type is set from product_id only: spaces trimmed, case ignored, "
                     "exact match with a code above.")
    for col, width in zip("ABCDEF", (12, 11, 36, 9, 13, 100)):
        ws.column_dimensions[col].width = width


def rejected_records(result: CleanResult, expenses: ExpenseResult | None = None
                     ) -> list[tuple[str, int, str, str, str, str, str]]:
    """One record per error on a rejected sales or expense row, in the order of
    REJECTED_HEADERS: sheet, row, column, code, reason, fix, value."""
    records = []
    rejected = result.rejected + (expenses.rejected if expenses is not None else [])
    for rej in rejected:
        raw = record_as_text(rej.record)
        for issue in rej.issues:
            if issue.is_error:
                records.append((issue.sheet, issue.row, issue.column, issue.code,
                                issue.reason, issue.fix,
                                issue.value or raw.get(issue.column, "")))
    return records


def _write_rejected(ws, result: CleanResult, expenses: ExpenseResult | None = None) -> None:
    _header(ws, REJECTED_HEADERS)
    for r, record in enumerate(rejected_records(result, expenses), start=2):
        for c, value in enumerate(record, 1):
            if c == 2:
                ws.cell(r, c, value)
            else:
                put_text(ws.cell(r, c), value)
    for col, width in zip("ABCDEFG", (24, 7, 12, 7, 32, 70, 24)):
        ws.column_dimensions[col].width = width


def _write_cancellations(ws, report: CancellationReport) -> None:
    _header(ws, CANCELLATION_HEADERS)
    for r, check in enumerate(report.listed(), start=2):
        line = check.line
        ws.cell(r, 1, line.row)
        put_text(ws.cell(r, 2), line.order_id)
        ws.cell(r, 3, line.order_date).number_format = "yyyy-mm-dd hh:mm"
        if line.customer_id is not None:
            put_text(ws.cell(r, 4), line.customer_id)
        put_text(ws.cell(r, 5), line.product_id)
        put_text(ws.cell(r, 6), line.description)
        ws.cell(r, 7, line.quantity)
        ws.cell(r, 8, line.unit_price).number_format = MONEY
        ws.cell(r, 9, f"=G{r}*H{r}").number_format = MONEY
        put_text(ws.cell(r, 10), check.status)
        ws.cell(r, 11, check.matched_units)
        ws.cell(r, 12, check.unmatched_units)
        ws.cell(r, 13, f"=-L{r}*H{r}").number_format = MONEY
    for i, width in enumerate((10, 10, 17, 11, 13, 36, 9, 10, 11, 15, 13, 15, 15), 1):
        ws.column_dimensions[get_column_letter(i)].width = width


def _latest_full(col: str, last_month_row: int) -> str:
    """Column `col` of the last full month on Monthly. Only the first and the last
    month can be partial, so it is the last month or the one before; n/a if
    neither is full."""
    lr = last_month_row
    inner = f'"{NOT_AVAILABLE}"'
    if lr >= 3:
        inner = f'IF(Monthly!AA{lr - 1}="full",Monthly!{col}{lr - 1},"{NOT_AVAILABLE}")'
    return f'=IF(Monthly!AA{lr}="full",Monthly!{col}{lr},{inner})'


def _write_dashboard(ws, result: CleanResult, last_month_row: int, source_name: str,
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
        ("Month-over-month growth, latest full month", _latest_full("K", lr), PERCENT,
         "Net revenue of the latest full month / the month before - 1; n/a if the "
         "month before was partial, zero or negative."),
        ("Fees (not in revenue)", f"=SUM(Monthly!L2:L{lr})", MONEY,
         "Bank charges, Amazon fees, commission: costs, not sales. See Line Types."),
        ("Test lines (not in revenue)", f"=SUM(Monthly!M2:M{lr})", MONEY,
         "Test products entered to try the system: not real sales."),
    ]
    rng = _clean_ranges(last_clean_row, cost_data)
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
        ("Latest full month", _latest_full("A", lr), None,
         "The last month the data covers from its first to its last day. A partial "
         "month (Monthly column AA) is shown but never used for growth."),
        ("Year-over-year growth, latest full month", _latest_full("X", lr), PERCENT,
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


def flag_count_rows(last_flag_row: int) -> dict[str, int]:
    """Flags sheet row of each rule in the count table _write_flags writes two
    rows below the flag list (below the 'no month is unusual' line if none)."""
    header = max(last_flag_row, 2) + 2
    return {rule: header + i for i, rule in enumerate(RULES, 1)}


def _section(ws, r: int, title: str) -> None:
    for c, text in enumerate((title, "Value", "How to read it"), 1):
        cell = ws.cell(r, c, text)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL


def _write_summary(ws, dashboard_ws, dash_rows: dict[str, int], source_name: str,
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


def _write_definitions(ws, dash_rows: dict[str, int]) -> None:
    """One row per entry of definitions.DEFINITIONS, with where it is in this
    workbook: its Dashboard cell (when the term is a Dashboard label), its
    Monthly column and any other place."""
    _header(ws, DEFINITION_HEADERS)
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


def _monthly_ref(monthly_ws, col: str, last_month_row: int, header: bool) -> Reference:
    c = column_index_from_string(col)
    return Reference(monthly_ws, min_col=c, max_col=c, min_row=1 if header else 2,
                     max_row=last_month_row)


def _show_axes(chart, value_format: str) -> None:
    # openpyxl 3.1 leaves <c:delete> unset and Excel then hides both axes
    chart.x_axis.delete = False
    chart.y_axis.delete = False
    chart.y_axis.number_format = value_format
    chart.x_axis.tickLblPos = "low"  # month labels under the plot, not on the 0 line
    chart.legend = None
    chart.width, chart.height = 22, 8


def add_charts(dashboard, monthly_ws, months: list[MonthKpi]) -> None:
    """Two native charts on the Dashboard. Their series are cell ranges on
    Monthly, so they redraw whenever the formulas there recalculate.

    - bar chart of net revenue (Monthly column H) by month (column A); a
      partial month's bar is lighter so a 9-day December is not read as a
      collapse
    - line chart of month-over-month growth from Monthly column AH, which is
      column K with #N/A for n/a: such a month gets no point instead of a 0%
      point (a chart draws text as 0), and the line joins its neighbours

    No months, no charts."""
    if not months:
        return
    last = len(months) + 1
    months_ref = _monthly_ref(monthly_ws, "A", last, header=False)

    bar = BarChart()
    bar.type = "col"
    bar.title = REVENUE_CHART_TITLE
    bar.y_axis.title = "Net revenue"
    bar.add_data(_monthly_ref(monthly_ws, NET_REVENUE_COLUMN, last, header=True),
                 titles_from_data=True)
    bar.set_categories(months_ref)
    series = bar.series[0]
    series.graphicalProperties = GraphicalProperties(solidFill=BAR_COLOUR)
    for i, m in enumerate(months):
        if m.partial:
            series.dPt.append(DataPoint(idx=i, invertIfNegative=False,
                                        spPr=GraphicalProperties(solidFill=PARTIAL_BAR_COLOUR)))
    _show_axes(bar, "#,##0")
    dashboard.add_chart(bar, REVENUE_CHART_ANCHOR)

    line = LineChart()
    line.title = GROWTH_CHART_TITLE
    line.y_axis.title = "Growth on the month before"
    line.add_data(_monthly_ref(monthly_ws, CHART_GROWTH_COLUMN, last, header=True),
                  titles_from_data=True)
    line.set_categories(months_ref)
    line.series[0].marker.symbol = "circle"
    line.series[0].smooth = False  # a smoothed curve draws values no month had
    line.series[0].graphicalProperties.line.solidFill = BAR_COLOUR
    # LibreOffice draws #N/A as 0 unless the chart spans missing points; Excel
    # and Google Sheets skip #N/A either way. Each real month has a marker.
    line.display_blanks = "span"
    _show_axes(line, "0%")
    dashboard.add_chart(line, GROWTH_CHART_ANCHOR)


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
        last_expense = _write_expenses(wb.create_sheet("Expenses", 6), expenses)
    cancellations = match_cancellations(result.accepted)
    # the SQL view decides: margin fields are None (not available) without cost data
    cost_data = any(m.revenue_with_cost is not None for m in months)
    if period is None:
        period = data_period(result.accepted)
    last_clean = _write_clean_data(clean_ws, result, cost_data)
    series = series_from_months(months)
    last_flag = _write_flags(flags_ws, series, all_flags(series))
    last_month = _write_monthly(monthly_ws, months, last_clean, cost_data, last_expense,
                                has_expenses, opening_balance is not None, last_flag)
    _write_line_types(line_types_ws, last_clean)
    _write_rejected(rejected_ws, result, expenses)
    _write_cancellations(cancellations_ws, cancellations)
    dash_rows = _write_dashboard(dashboard, result, last_month, source_name, cancellations,
                                 cost_data, last_clean, period, expenses, has_expenses,
                                 opening_balance)
    _write_summary(summary_ws, dashboard, dash_rows, source_name, last_month, last_flag)
    _write_definitions(definitions_ws, dash_rows)
    add_charts(dashboard, monthly_ws, months)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path

