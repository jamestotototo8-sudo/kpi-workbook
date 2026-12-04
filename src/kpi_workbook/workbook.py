"""Write the KPI workbook: KPI cells are live formulas over the Clean Data sheet.

Sheets:
- Dashboard     headline KPIs (formulas over Monthly) and data-quality counts
- Monthly       one row per calendar month; every KPI column is a formula
- Clean Data    the accepted lines; amount is a formula (quantity x unit price)
- Rejected Rows each quarantined row with its sheet, row, column, code, reason and fix

Text from the input file is always stored as text, so a value such as
'=HYPERLINK(...)' or '+1-2' is shown as written and never runs as a formula.
"""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.cell import Cell
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .clean import CleanResult, record_as_text
from .kpi_sql import MonthKpi

EXCEL_MAX_ROWS = 1_048_576
NOT_AVAILABLE = "n/a"
HEADER_FONT = Font(bold=True, color="FFFFFF")
HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
MONEY = "#,##0.00"
PERCENT = "0.0%"

CLEAN_HEADERS = ["source_row", "order_id", "order_date", "month", "customer_id",
                 "product_id", "description", "quantity", "unit_price", "unit_cost",
                 "amount", "order_count", "country"]
MONTHLY_HEADERS = ["month", "gross_sales", "returns", "net_revenue", "orders",
                   "aov", "mom_growth"]
REJECTED_HEADERS = ["sheet", "row", "column", "code", "reason", "fix", "value"]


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
        # 1 on the first positive line of each order in a month, so SUMIFS counts orders
        key = (month, line.order_id)
        first = line.quantity > 0 and key not in counted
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
        ws.cell(r, 8, line.quantity)
        ws.cell(r, 9, line.unit_price).number_format = MONEY
        if line.unit_cost is not None:
            ws.cell(r, 10, line.unit_cost).number_format = MONEY
        ws.cell(r, 11, f"=H{r}*I{r}").number_format = MONEY
        ws.cell(r, 12, 1 if first else 0)
        put_text(ws.cell(r, 13), line.country)
    for i, width in enumerate((10, 10, 17, 9, 11, 11, 36, 9, 10, 10, 11, 11, 16), 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    return r


def _write_monthly(ws, months: list[MonthKpi], last_clean_row: int) -> int:
    _header(ws, MONTHLY_HEADERS)
    n = max(last_clean_row, 2)
    month_rng = f"'Clean Data'!$D$2:$D${n}"
    amount_rng = f"'Clean Data'!$K$2:$K${n}"
    qty_rng = f"'Clean Data'!$H$2:$H${n}"
    count_rng = f"'Clean Data'!$L$2:$L${n}"
    for i, m in enumerate(months):
        r = i + 2
        put_text(ws.cell(r, 1), m.month)
        ws.cell(r, 2, f'=SUMIFS({amount_rng},{month_rng},A{r},{qty_rng},">0")')
        ws.cell(r, 3, f'=SUMIFS({amount_rng},{month_rng},A{r},{qty_rng},"<0")')
        ws.cell(r, 4, f"=B{r}+C{r}")
        ws.cell(r, 5, f"=SUMIFS({count_rng},{month_rng},A{r})")
        ws.cell(r, 6, f'=IF(E{r}=0,"{NOT_AVAILABLE}",B{r}/E{r})')
        if r == 2:
            put_text(ws.cell(r, 7), NOT_AVAILABLE)
        else:
            ws.cell(r, 7, f'=IF(D{r - 1}<=0,"{NOT_AVAILABLE}",D{r}/D{r - 1}-1)')
        for c in (2, 3, 4, 6):
            ws.cell(r, c).number_format = MONEY
        ws.cell(r, 7).number_format = PERCENT
    for col, width in zip("ABCDEFG", (10, 14, 12, 14, 9, 12, 12)):
        ws.column_dimensions[col].width = width
    return len(months) + 1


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


def _write_dashboard(ws, result: CleanResult, last_month_row: int, source_name: str) -> None:
    ws["A1"] = "KPI workbook"
    ws["A1"].font = Font(bold=True, size=14)
    put_text(ws["A2"], f"Source: {source_name}")
    ws["A4"], ws["B4"], ws["C4"] = "KPI", "Value", "Definition"
    for cell in ws[4]:
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
    lr = max(last_month_row, 2)
    rows = [
        ("Net revenue", f"=SUM(Monthly!D2:D{lr})", MONEY,
         "Gross sales plus returns and cancellations (which are negative)."),
        ("Gross sales", f"=SUM(Monthly!B2:B{lr})", MONEY,
         "Sum of quantity x unit price on lines with quantity above 0."),
        ("Returns and cancellations", f"=SUM(Monthly!C2:C{lr})", MONEY,
         "Sum of quantity x unit price on lines with negative quantity."),
        ("Orders", f"=SUM(Monthly!E2:E{lr})", "#,##0",
         "Distinct order_ids with at least one sold line, counted per month."),
        ("Average order value", f'=IF(B8=0,"{NOT_AVAILABLE}",B6/B8)', MONEY,
         "Gross sales / orders."),
        ("Latest month-over-month growth", f"=Monthly!G{lr}", PERCENT,
         "Net revenue of the last month / the month before - 1; n/a if that month "
         "was zero or negative."),
    ]
    for i, (label, formula, fmt, meaning) in enumerate(rows, start=5):
        ws.cell(i, 1, label)
        ws.cell(i, 2, formula).number_format = fmt
        ws.cell(i, 3, meaning)
    ws["A13"] = "Data quality"
    ws["A13"].font = Font(bold=True)
    quality = [("Rows read", result.rows_read), ("Rows accepted", len(result.accepted)),
               ("Rows rejected", len(result.rejected))]
    quality += [(f"  rejected {code}", n) for code, n in result.rejected_by_code().items()]
    quality += [(f"  warning {code}", n) for code, n in result.warnings_by_code().items()]
    for i, (label, n) in enumerate(quality, start=14):
        ws.cell(i, 1, label)
        ws.cell(i, 2, n)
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
    clean_ws = wb.create_sheet("Clean Data")
    rejected_ws = wb.create_sheet("Rejected Rows")
    last_clean = _write_clean_data(clean_ws, result)
    last_month = _write_monthly(monthly_ws, months, last_clean)
    _write_rejected(rejected_ws, result)
    _write_dashboard(dashboard, result, last_month, source_name)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path

