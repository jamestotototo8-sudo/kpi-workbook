"""Every KPI and rule in the workbook in plain words, for the Definitions sheet.

One list, so the sheet, the tests and docs/HOW_IT_WORKS.md can be checked
against each other:

- a term that is also a label in Dashboard column A is written exactly as that
  label, so a reader (and the tests) can find one from the other;
- `monthly` names the Monthly column header the term is calculated in, if any;
- `section` is the section of docs/HOW_IT_WORKS.md with the worked example.

The flag rules take their sentence from flags.rule_text, the line types their
reason from line_types.LINE_TYPES and the validation codes their reason and
fix from validate.CODES, so the sheet says what the code does.
"""

from __future__ import annotations

from dataclasses import dataclass

from .cancellations import MATCHED, NO_CUSTOMER, PARTLY, UNMATCHED
from .flags import (MAD_MIN_HISTORY, NORMAL, NOT_COMPARABLE, NOT_ENOUGH_HISTORY, PARTIAL,
                    RULES, UNUSUAL, rule_text)
from .line_types import LINE_TYPES
from .validate import CODES

KPI, PERIOD, CASH, FLAGS, QUALITY, CODE, LINE_TYPE = (
    "KPI", "data period", "cash", "unusual months", "data quality", "validation code",
    "line type")

NEVER = ""  # always calculated
NO_COST = "not available: no cost data, when no product line has a unit cost."
NO_EXPENSES = "not available: no expense data, when no Expenses sheet is given."
NO_BALANCE = ("not available, with the reason: needs both expense data and an opening "
              "balance (--opening-balance).")


@dataclass(frozen=True)
class Definition:
    term: str
    group: str
    meaning: str
    not_available: str = NEVER
    section: int = 5
    monthly: str | None = None   # Monthly column header, if calculated there
    where: str = ""              # other places it appears (not Dashboard/Monthly cells)


RULE_NAMES = {"mom": "month over month", "yoy": "year over year", "mad": "median/MAD"}
RULE_NEEDS = {"mom": "the month before must be in the file.",
              "yoy": "the same month a year earlier must be in the file (12 earlier months).",
              "mad": (f"12 earlier months, then at least {MAD_MIN_HISTORY} earlier "
                      "year-over-year changes.")}

DEFINITIONS: tuple[Definition, ...] = (
    # ---- headline KPIs (Dashboard rows 5-28) --------------------------------
    Definition("Net revenue", KPI,
               "Product revenue + postage + discounts + adjustments. Fees and test lines "
               "are never added.", monthly="net_revenue"),
    Definition("Product revenue", KPI,
               "Gross sales + returns and cancellations, product lines only.",
               monthly="product_revenue"),
    Definition("Gross sales", KPI,
               "Sum of quantity x unit price on product lines with a quantity above 0.",
               monthly="gross_sales"),
    Definition("Returns and cancellations", KPI,
               "Sum of quantity x unit price on product lines with a negative quantity. "
               "It is negative: money given back.", monthly="returns"),
    Definition("Postage", KPI,
               "Postage and carriage lines (POST, DOT, C2): postage charged less postage "
               "refunded. In net revenue, but kept apart from product revenue.",
               section=3, monthly="postage"),
    Definition("Discounts", KPI,
               "Discount lines (D). They lower net revenue.", section=3, monthly="discounts"),
    Definition("Adjustments", KPI,
               "Manual lines, adjustments, sample credits and bad-debt adjustments typed in "
               "by staff (M, ADJUST, ADJUST2, S, B). In net revenue, in their own column.",
               section=3, monthly="adjustments"),
    Definition("Orders", KPI,
               "Distinct order ids with at least one sold product line, counted in each "
               "month. A cancellation is not an order, and neither is an invoice holding "
               "only postage, a fee or a test line.", monthly="orders"),
    Definition("Average order value", KPI,
               "Gross sales / orders. Postage is not part of the order value.",
               "n/a when there are no orders: there is nothing to average.", monthly="aov"),
    Definition("Month-over-month growth, latest full month", KPI,
               "Net revenue of a month / net revenue of the month before - 1. The "
               "Dashboard shows it for the latest full month.",
               "n/a in the first month, when this month or the month before is partial, "
               "and when the month before had zero or negative net revenue.",
               monthly="mom_growth"),
    Definition("Fees (not in revenue)", KPI,
               "Bank charges, Amazon fees and CRUK commission (BANK CHARGES, AMAZONFEE, "
               "CRUK): costs the business pays, so they are kept out of revenue.",
               section=3, monthly="fees_excluded"),
    Definition("Test lines (not in revenue)", KPI,
               "Test products entered to try the system (TEST001, TEST002): not sales, "
               "so kept out of revenue.", section=3, monthly="test_excluded"),
    Definition("Gross margin", KPI,
               "Revenue with unit cost - cost of goods. Only product lines with a unit "
               "cost count; a cost is never estimated.", NO_COST, section=6,
               monthly="gross_margin"),
    Definition("Margin %", KPI,
               "Gross margin / revenue with unit cost.",
               "n/a when revenue with unit cost is zero or negative; " + NO_COST,
               section=6, monthly="margin_pct"),
    Definition("Cost of goods", KPI,
               "Quantity x unit cost on product lines with a unit cost. A return has a "
               "negative quantity, so its cost comes back off.", NO_COST, section=6,
               monthly="cost_of_goods"),
    Definition("Revenue with unit cost", KPI,
               "Product revenue on lines that have a unit cost: what the margin is "
               "measured on.", NO_COST, section=6, monthly="revenue_with_cost"),
    Definition("Cost coverage", KPI,
               "Gross sales on product lines with a unit cost / gross sales: the share of "
               "sales the margin speaks for. Lines without a cost get warning W202.",
               "n/a when gross sales are 0; " + NO_COST, section=6,
               monthly="cost_coverage"),
    Definition("Customers with a sale", KPI,
               "Distinct customer ids that bought at least one product (quantity above "
               "0). The Dashboard counts each customer once; Monthly counts them in each "
               "month they bought. A customer who only returned goods is not counted.",
               section=7, monthly="customers"),
    Definition("Repeat customers", KPI,
               "Dashboard: customers who bought in two or more different months of the "
               "file. Monthly: customers of the month who also bought in an earlier month.",
               section=7, monthly="repeat_customers"),
    Definition("Repeat-customer rate", KPI,
               "Repeat customers / customers with a sale. Lines without a customer ID "
               "cannot be counted, so read it with the share of net revenue without "
               "customer ID.",
               "n/a in the first month (no earlier month to look in) and when there are "
               "no customers.", section=7, monthly="repeat_rate"),
    Definition("Net revenue without customer ID", KPI,
               "Net revenue on lines with a blank customer_id (warning W201). Fees and "
               "test lines are left out, as in net revenue.", section=7,
               monthly="revenue_no_customer"),
    Definition("Share of net revenue without customer ID", KPI,
               "Net revenue without customer ID / net revenue. It can be negative when "
               "credits without a customer ID outweigh sales without one.",
               "n/a when net revenue is zero or negative.", section=7,
               monthly="no_customer_share"),
    Definition("Latest full month", KPI,
               "The last month the data period covers from its first to its last day. "
               "The Dashboard's growth figures are for this month.",
               "n/a when no month is full.", section=8),
    Definition("Year-over-year growth, latest full month", KPI,
               "Net revenue of a month / net revenue of the same month one year earlier "
               "- 1. The seasonal swing is in both months, so it cancels.",
               "n/a with under 12 months of history, when either month is partial, and "
               "when the earlier month had zero or negative net revenue.", section=8,
               monthly="yoy_growth"),
    # ---- the data period (Dashboard rows 29-30, Monthly Y-AA) -----------------
    Definition("Period start", PERIOD,
               "First day of the data period: the first order date in the file, or the "
               "date stated with --period-start.", section=8),
    Definition("Period end", PERIOD,
               "Last day of the data period: the last order date in the file, or the date "
               "stated with --period-end.", section=8),
    Definition("Days in month", PERIOD, "Calendar days in the month.", section=8,
               monthly="days_in_month"),
    Definition("Days covered", PERIOD,
               "Days of the month inside the data period: the earlier of month end and "
               "period end, minus the later of month start and period start, plus 1.",
               section=8, monthly="days_covered"),
    Definition("Month status", PERIOD,
               "full when the data period covers every day of the month, partial "
               "otherwise. Only the first and the last month can be partial. A partial "
               "month is shown and shaded but never used for growth or flags.",
               section=8, monthly="month_status"),
    # ---- cash (Dashboard rows 31-35, Monthly AB-AF) ---------------------------
    Definition("Opening balance (stated)", CASH,
               "Cash at the start of the period, as stated with --opening-balance. The "
               "first month's opening balance reads this cell.",
               "not available: no opening balance, when --opening-balance is not given.",
               section=9),
    Definition("Cash in", CASH,
               "Net revenue, taken as paid in the month of the order (credit terms are "
               "not known). Fees and test lines are not counted.", section=9,
               monthly="cash_in"),
    Definition("Cash out", CASH, "Sum of the expense amounts dated in the month.",
               NO_EXPENSES, section=9, monthly="cash_out"),
    Definition("Net cash flow", CASH, "Cash in - cash out.", NO_EXPENSES, section=9,
               monthly="net_cash_flow"),
    Definition("Opening balance, each month", CASH,
               "The stated opening balance in the first month, then the closing balance "
               "of the month before.", NO_BALANCE, section=9, monthly="opening_balance"),
    Definition("Closing balance, end of period", CASH,
               "Opening balance + net cash flow. The Dashboard shows the last month's.",
               NO_BALANCE, section=9, monthly="closing_balance"),
    # ---- unusual months (Flags sheet, Monthly AG-AH) --------------------------
    *(Definition(f"Flag rule: {RULE_NAMES[rule]}", FLAGS, rule_text(rule),
                 f"not enough history unless {RULE_NEEDS[rule]}", section=12,
                 where=f"Flags column B ({rule}), with the rule in column L")
      for rule in RULES),
    Definition(UNUSUAL, FLAGS, "The rule's limit is crossed: look at this month. It does "
               "not mean the month is wrong.", section=12, where="Flags count table"),
    Definition(NORMAL, FLAGS, "The rule could be applied and the limit is not crossed.",
               section=12, where="Flags count table"),
    Definition(NOT_ENOUGH_HISTORY, FLAGS,
               "The earlier months the rule needs are not in the file.", section=12,
               where="Flags count table"),
    Definition(NOT_COMPARABLE, FLAGS,
               "The month it is compared with is partial, or had zero or negative net "
               "revenue, so a % change means nothing.", section=12,
               where="Flags count table"),
    Definition(PARTIAL, FLAGS, "The month itself is partial and is not tested.",
               section=12, where="Flags count table"),
    Definition("Flags on a month", FLAGS,
               "How many of the three rules call the month unusual (a COUNTIF over the "
               "Flags sheet). Above 0, the month, its net revenue and this count are "
               "highlighted.", section=12, monthly="flags"),
    Definition("Growth for the chart", FLAGS,
               "Month-over-month growth again, with #N/A where growth is n/a, so the "
               "growth chart has no point there instead of a false 0%.", section=14,
               monthly="mom_growth_chart"),
    # ---- data quality (Dashboard from row 38) ---------------------------------
    Definition("Rows read", QUALITY, "Data rows in the sales sheet; the header is not "
               "counted. Rows read = rows accepted + rows rejected.", section=2),
    Definition("Rows accepted", QUALITY, "Rows that passed every check. Every KPI uses "
               "only these rows (Clean Data sheet).", section=2),
    Definition("Rows rejected", QUALITY,
               "Rows with at least one E code. Each is listed on Rejected Rows with its "
               "row, column, reason and fix.", section=2),
    Definition("Expense rows read", QUALITY,
               "Data rows in the Expenses sheet. Expense rows read = accepted + rejected.",
               section=9, where="only when an Expenses sheet is given"),
    Definition("Expense rows accepted", QUALITY,
               "Expense rows that passed every check; cash out uses only these.", section=9,
               where="only when an Expenses sheet is given"),
    Definition("Expense rows rejected", QUALITY,
               "Expense rows with at least one E code, listed on Rejected Rows.", section=9,
               where="only when an Expenses sheet is given"),
    Definition("Cancellation lines checked", QUALITY,
               "Product lines with a negative quantity, checked against earlier sales of "
               "the same product to the same customer. Each unit sold can be cancelled "
               "only once.", section=4),
    Definition(MATCHED, QUALITY, "Earlier sales cover all of the cancellation's units.",
               section=4),
    Definition(PARTLY, QUALITY, "Earlier sales cover some of the cancellation's units.",
               section=4, where="Unmatched Cancellations column J"),
    Definition(UNMATCHED, QUALITY,
               "No earlier units are left to cover the cancellation: often a sale from "
               "before the period.", section=4,
               where="Unmatched Cancellations column J"),
    Definition(NO_CUSTOMER, QUALITY,
               "The cancellation has a blank customer_id, so it cannot be checked.",
               section=4, where="Unmatched Cancellations column J"),
    Definition("Value without a matching sale", QUALITY,
               "Units not covered by an earlier sale x the cancellation's unit price, "
               "over unmatched and partly matched lines. It lowers revenue with no sale "
               "in the file to offset it; net revenue is not changed.", section=4),
    # ---- validation codes and line types -----------------------------------------
    *(Definition(code, CODE, f"{title}. {'Fix' if code[0] == 'E' else 'Effect'}: {fix}",
                 section=2,
                 where=("Rejected Rows column D; Dashboard data quality when it occurs"
                        if code[0] == "E" else
                        "Dashboard data quality when it occurs (a warning: the row is used)"))
      for code, (title, fix) in CODES.items()),
    *(Definition(f"Line type: {t.name}", LINE_TYPE,
                 f"{t.reason} Codes: {', '.join(t.codes) if t.codes else 'every other code'}."
                 f" In revenue: {'yes' if t.in_revenue else 'no'}.",
                 section=3, where="Line Types sheet; Clean Data column H")
      for t in LINE_TYPES),
)

BY_TERM: dict[str, Definition] = {d.term: d for d in DEFINITIONS}
