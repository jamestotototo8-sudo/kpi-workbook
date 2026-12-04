"""Write the KPI workbook: KPI cells are live formulas over the Clean Data sheet.

Sheets:
- Dashboard     headline KPIs (formulas over Monthly) and data-quality counts
- Monthly       one row per calendar month; every KPI column is a formula
- Line Types    each line type, whether it counts in revenue and why, its
                product_id codes, and its lines and amount (formulas)
- Clean Data    the accepted lines with their line type; amount is a formula
                (quantity x unit price)
- Rejected Rows each quarantined row with its sheet, row, column, code, reason and fix
- Unmatched Cancellations
                each cancellation line with no (or not enough) earlier sale of the
                same product to the same customer, or with no customer ID
                (cancellations.py); its unmatched value is a formula

Text from the input file is always stored as text, so a value such as
'=HYPERLINK(...)' or '+1-2' is shown as written and never runs as a formula.
"""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.cell import Cell
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .cancellations import (MATCHED, NO_CUSTOMER, PARTLY, UNMATCHED, CancellationReport,
                            match_cancellations)
from .clean import CleanResult, record_as_text
from .kpi_sql import MonthKpi
from .line_types import LINE_TYPES, PRODUCT

EXCEL_MAX_ROWS = 1_048_576
NOT_AVAILABLE = "n/a"
HEADER_FONT = Font(bold=True, color="FFFFFF")
HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
MONEY = "#,##0.00"
PERCENT = "0.0%"
QUALITY_ROW = 19  # Dashboard: KPIs in rows 5-16, data quality from row 19

CLEAN_HEADERS = ["source_row", "order_id", "order_date", "month", "customer_id",
                 "product_id", "description", "line_type", "quantity", "unit_price",
                 "unit_cost", "amount", "order_count", "country"]
MONTHLY_HEADERS = ["month", "gross_sales", "returns", "product_revenue", "postage",
                   "discounts", "adjustments", "net_revenue", "orders", "aov", "mom_growth",
                   "fees_excluded", "test_excluded"]
LINE_TYPE_HEADERS = ["line_type", "in_revenue", "product_id codes", "lines", "amount",
                     "why"]
REJECTED_HEADERS = ["sheet", "row", "column", "code", "reason", "fix", "value"]
CANCELLATION_HEADERS = ["source_row", "order_id", "order_date", "customer_id", "product_id",
                        "description", "quantity", "unit_price", "amount", "status",
                        "matched_units", "unmatched_units", "unmatched_value"]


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


def _write_clean_data(ws, result: CleanResult) -> int:
    _header(ws, CLEAN_HEADERS)
    counted: set[tuple[str, str]] = set()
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
    for i, width in enumerate((10, 10, 17, 9, 11, 13, 36, 11, 9, 10, 10, 11, 11, 16), 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    return r


def _clean_ranges(last_clean_row: int) -> dict[str, str]:
    n = max(last_clean_row, 2)
    return {name: f"'Clean Data'!${col}$2:${col}${n}" for name, col in
            (("month", "D"), ("type", "H"), ("qty", "I"), ("amount", "L"), ("count", "M"))}


def _write_monthly(ws, months: list[MonthKpi], last_clean_row: int) -> int:
    """Columns: A month, B gross sales, C returns, D product revenue, E postage,
    F discounts, G adjustments, H net revenue, I orders, J AOV, K growth,
    L fees (excluded), M test lines (excluded)."""
    _header(ws, MONTHLY_HEADERS)
    rng = _clean_ranges(last_clean_row)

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
            ws.cell(r, 11, f'=IF(H{r - 1}<=0,"{NOT_AVAILABLE}",H{r}/H{r - 1}-1)')
        ws.cell(r, 12, total(r, "fee"))
        ws.cell(r, 13, total(r, "test"))
        for c in (2, 3, 4, 5, 6, 7, 8, 10, 12, 13):
            ws.cell(r, c).number_format = MONEY
        ws.cell(r, 11).number_format = PERCENT
    for col, width in zip("ABCDEFGHIJKLM", (10, 13, 12, 16, 11, 11, 12, 13, 9, 11, 12, 14, 14)):
        ws.column_dimensions[col].width = width
    return len(months) + 1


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


def _write_rejected(ws, result: CleanResult) -> None:
    _header(ws, REJECTED_HEADERS)
    for rej in result.rejected:
        raw = record_as_text(rej.record)
        for issue in rej.issues:
            if not issue.is_error:
                continue
            ws.append([None] * len(REJECTED_HEADERS))
            r = ws.max_row
            put_text(ws.cell(r, 1), issue.sheet)
            ws.cell(r, 2, issue.row)
            put_text(ws.cell(r, 3), issue.column)
            put_text(ws.cell(r, 4), issue.code)
            put_text(ws.cell(r, 5), issue.reason)
            put_text(ws.cell(r, 6), issue.fix)
            put_text(ws.cell(r, 7), issue.value or raw.get(issue.column, ""))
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


def _write_dashboard(ws, result: CleanResult, last_month_row: int, source_name: str,
                     cancellations: CancellationReport) -> None:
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
        ("Latest month-over-month growth", f"=Monthly!K{lr}", PERCENT,
         "Net revenue of the last month / the month before - 1; n/a if that month "
         "was zero or negative."),
        ("Fees (not in revenue)", f"=SUM(Monthly!L2:L{lr})", MONEY,
         "Bank charges, Amazon fees, commission: costs, not sales. See Line Types."),
        ("Test lines (not in revenue)", f"=SUM(Monthly!M2:M{lr})", MONEY,
         "Test products entered to try the system: not real sales."),
    ]
    for i, (label, formula, fmt, meaning) in enumerate(rows, start=5):
        ws.cell(i, 1, label)
        ws.cell(i, 2, formula).number_format = fmt
        ws.cell(i, 3, meaning)
    ws[f"A{QUALITY_ROW}"] = "Data quality"
    ws[f"A{QUALITY_ROW}"].font = Font(bold=True)
    quality = [("Rows read", result.rows_read), ("Rows accepted", len(result.accepted)),
               ("Rows rejected", len(result.rejected))]
    quality += [(f"  rejected {code}", n) for code, n in result.rejected_by_code().items()]
    quality += [(f"  warning {code}", n) for code, n in result.warnings_by_code().items()]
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


def build_workbook(result: CleanResult, months: list[MonthKpi], path: str | Path,
                   source_name: str = "") -> Path:
    if len(result.accepted) + 1 > EXCEL_MAX_ROWS:
        raise ValueError(
            f"{len(result.accepted):,} accepted lines do not fit on one Excel sheet "
            f"(limit {EXCEL_MAX_ROWS - 1:,} data rows). Split the file by period.")
    wb = Workbook()
    dashboard = wb.active
    dashboard.title = "Dashboard"
    monthly_ws = wb.create_sheet("Monthly")
    line_types_ws = wb.create_sheet("Line Types")
    clean_ws = wb.create_sheet("Clean Data")
    rejected_ws = wb.create_sheet("Rejected Rows")
    cancellations_ws = wb.create_sheet("Unmatched Cancellations")
    cancellations = match_cancellations(result.accepted)
    last_clean = _write_clean_data(clean_ws, result)
    last_month = _write_monthly(monthly_ws, months, last_clean)
    _write_line_types(line_types_ws, last_clean)
    _write_rejected(rejected_ws, result)
    _write_cancellations(cancellations_ws, cancellations)
    _write_dashboard(dashboard, result, last_month, source_name, cancellations)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path

