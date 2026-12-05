"""The month-by-month sheets: Monthly (one row per calendar month, every KPI a
formula over Clean Data and Expenses) and Flags (the unusual months under the
three rules in flags.py, which Monthly column AG counts)."""

from __future__ import annotations

from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .data_sheets import EXPENSE_RANGE_AMOUNT, EXPENSE_RANGE_MONTH, clean_ranges
from .flags import (MAD_SCORE_LIMIT, MOM_LIMIT, RULES, YOY_LIMIT, Flag, Point, rule_text,
                    status_counts, unusual_months)
from .kpi_sql import MonthKpi
from .line_types import LINE_TYPES, PRODUCT
from .sheet_cells import (MONEY, NO_COST_DATA, NOT_AVAILABLE, OPENING_BALANCE, PERCENT,
                          PERIOD_END, PERIOD_START, cash_not_available, put_text,
                          write_header)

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


def month_start(r: int) -> str:
    """Formula for the first day of the 'YYYY-MM' month in column A."""
    return f"DATE(VALUE(LEFT(A{r},4)),VALUE(RIGHT(A{r},2)),1)"


def month_end(r: int) -> str:
    """Formula for the last day of that month (the day before the next month's 1st)."""
    return f"(DATE(VALUE(LEFT(A{r},4)),VALUE(RIGHT(A{r},2))+1,1)-1)"


def growth(r: int, back: int) -> str:
    """Net revenue against the month `back` rows up; n/a if either month is
    partial or the earlier month's net revenue is not above 0."""
    p = r - back
    return (f'=IF(OR(AA{r}<>"full",AA{p}<>"full",H{p}<=0),"{NOT_AVAILABLE}",'
            f"H{r}/H{p}-1)")


def write_cash(ws, r: int, last_expense_row: int, has_expenses: bool,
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


def write_monthly(ws, months: list[MonthKpi], last_clean_row: int, cost_data: bool,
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
    write_header(ws, MONTHLY_HEADERS)
    rng = clean_ranges(last_clean_row, cost_data)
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
            ws.cell(r, 11, growth(r, 1))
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
            ws.cell(r, 24, growth(r, 12))
        ws.cell(r, 25, f"=DAY({month_end(r)})")
        # the period dates on the Dashboard, clipped to this month
        ws.cell(r, 26, f"=MIN({month_end(r)},{PERIOD_END})"
                       f"-MAX({month_start(r)},{PERIOD_START})+1")
        ws.cell(r, 27, f'=IF(Z{r}<Y{r},"partial","full")')
        write_cash(ws, r, last_expense_row, has_expenses, has_opening)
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


def write_flags(ws, series: list[Point], results: dict[str, list[Flag]]) -> int:
    """One row per unusual (month, rule) from row 2: A month, B rule, C net
    revenue, D the month compared with, E its net revenue, F the change (MoM or
    YoY), G-I median, MAD and robust score (mad rule only), J the rule's limit,
    K the numbers in words, L the rule. Then a count of each result per rule.
    Returns the last row of the flag list (1 if there is none)."""
    write_header(ws, FLAG_HEADERS)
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


def flag_count_rows(last_flag_row: int) -> dict[str, int]:
    """Flags sheet row of each rule in the count table write_flags writes two
    rows below the flag list (below the 'no month is unusual' line if none)."""
    header = max(last_flag_row, 2) + 2
    return {rule: header + i for i, rule in enumerate(RULES, 1)}
