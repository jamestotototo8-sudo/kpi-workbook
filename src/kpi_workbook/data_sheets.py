"""The sheets that list records one per row: Clean Data, Expenses, Line Types,
Rejected Rows and Unmatched Cancellations.

Clean Data is the base of every KPI formula: clean_ranges gives the
'Clean Data'!$X$2:$X$n range of each column the SUMIFS formulas read."""

from __future__ import annotations

from openpyxl.utils import get_column_letter

from .cancellations import CancellationReport
from .clean import CleanResult, record_as_text
from .expenses import ExpenseResult
from .line_types import LINE_TYPES, PRODUCT
from .sheet_cells import MONEY, put_text, write_header

CLEAN_HEADERS = ["source_row", "order_id", "order_date", "month", "customer_id",
                 "product_id", "description", "line_type", "quantity", "unit_price",
                 "unit_cost", "amount", "order_count", "country"]
COST_HEADERS = ["cost_amount", "amount_with_cost"]  # Clean Data O, P; only with cost data
# Clean Data, after the cost columns (Q-V with cost data, O-T without)
CUSTOMER_HEADERS = ["customer_month", "first_month", "last_month", "repeat_customer",
                    "repeat_overall", "amount_no_customer"]
EXPENSE_HEADERS = ["source_row", "date", "month", "category", "description", "amount"]
EXPENSE_RANGE_MONTH, EXPENSE_RANGE_AMOUNT = "C", "F"
LINE_TYPE_HEADERS = ["line_type", "in_revenue", "product_id codes", "lines", "amount",
                     "why"]
REJECTED_HEADERS = ["sheet", "row", "column", "code", "reason", "fix", "value"]
CANCELLATION_HEADERS = ["source_row", "order_id", "order_date", "customer_id", "product_id",
                        "description", "quantity", "unit_price", "amount", "status",
                        "matched_units", "unmatched_units", "unmatched_value"]


def customer_columns(cost_data: bool) -> dict[str, str]:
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


def write_clean_data(ws, result: CleanResult, cost_data: bool) -> int:
    write_header(ws, CLEAN_HEADERS + (COST_HEADERS if cost_data else []) + CUSTOMER_HEADERS)
    cc = customer_columns(cost_data)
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


def clean_ranges(last_clean_row: int, cost_data: bool = False) -> dict[str, str]:
    n = max(last_clean_row, 2)
    cols = [("month", "D"), ("type", "H"), ("qty", "I"), ("amount", "L"), ("count", "M"),
            ("cost", "O"), ("with_cost", "P")]
    cols += list(customer_columns(cost_data).items())
    return {name: f"'Clean Data'!${col}$2:${col}${n}" for name, col in cols}


def write_expenses(ws, expenses: ExpenseResult) -> int:
    write_header(ws, EXPENSE_HEADERS)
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


def write_line_types(ws, last_clean_row: int) -> None:
    write_header(ws, LINE_TYPE_HEADERS)
    rng = clean_ranges(last_clean_row)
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


def write_rejected(ws, result: CleanResult, expenses: ExpenseResult | None = None) -> None:
    write_header(ws, REJECTED_HEADERS)
    for r, record in enumerate(rejected_records(result, expenses), start=2):
        for c, value in enumerate(record, 1):
            if c == 2:
                ws.cell(r, c, value)
            else:
                put_text(ws.cell(r, c), value)
    for col, width in zip("ABCDEFG", (24, 7, 12, 7, 32, 70, 24)):
        ws.column_dimensions[col].width = width


def write_cancellations(ws, report: CancellationReport) -> None:
    write_header(ws, CANCELLATION_HEADERS)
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
