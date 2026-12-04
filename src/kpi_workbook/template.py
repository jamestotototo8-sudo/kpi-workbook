"""The documented template: which columns a sheet must have and what they mean.

The Sales sheet is required. The Expenses sheet is optional: without it the
cash view shows cash in only, and cash out and the balance are 'not available'.

A file is in the template when its first row holds these column names (any
order, case and surrounding spaces ignored). Files exported from other systems
can be read through a *mapping* that renames their headers to template names.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Column:
    name: str
    required: bool
    kind: str  # "text", "date", "integer", "number"
    meaning: str
    example: str


SALES_COLUMNS: tuple[Column, ...] = (
    Column("order_id", True, "text",
           "Invoice or order number. Lines with the same order_id form one order. "
           "An order_id starting with 'C' marks a cancellation.", "489434"),
    Column("order_date", True, "date",
           "Date (and optionally time) of the order: YYYY-MM-DD or YYYY-MM-DD HH:MM.",
           "2010-03-15"),
    Column("customer_id", False, "text",
           "Customer number. May be blank; blank lines still count as revenue "
           "but cannot count towards repeat customers.", "13085"),
    Column("product_id", True, "text",
           "Product or stock code. Some codes mark lines that are not products: "
           "POST, DOT, C2 (postage); D (discount); M, ADJUST, ADJUST2, S, B "
           "(adjustments); BANK CHARGES, AMAZONFEE, CRUK (fees, not revenue); "
           "TEST001, TEST002 (tests, not revenue).", "85123A"),
    Column("description", False, "text", "Product name, for reading only.",
           "WHITE HANGING HEART T-LIGHT HOLDER"),
    Column("quantity", True, "integer",
           "Units on the line. Negative means a return or cancellation. Never 0.", "12"),
    Column("unit_price", True, "number",
           "Selling price per unit, before tax. Must be greater than 0.", "2.55"),
    Column("unit_cost", False, "number",
           "Cost per unit. Optional; without it gross margin is shown as 'not available: "
           "no cost data'. Product lines left blank are kept out of margin (W202) and "
           "the share of sales with a cost is shown beside it.",
           "1.40"),
    Column("country", False, "text", "Customer country, for reading only.",
           "United Kingdom"),
)

EXPENSE_SHEET = "Expenses"

EXPENSE_COLUMNS: tuple[Column, ...] = (
    Column("date", True, "date",
           "Day the money was paid out: YYYY-MM-DD. Must fall inside the data period "
           "of the sales file.", "2024-01-01"),
    Column("category", True, "text",
           "What the money was for, in your own words: rent, stock, wages, ...",
           "rent"),
    Column("amount", True, "number",
           "Money paid out, before any refund, as a positive number without a currency "
           "sign. Never 0 or negative.", "150.00"),
    Column("description", False, "text", "Note, for reading only.",
           "shop rent January"),
)

SALES_COLUMN_NAMES: tuple[str, ...] = tuple(c.name for c in SALES_COLUMNS)
EXPENSE_COLUMN_NAMES: tuple[str, ...] = tuple(c.name for c in EXPENSE_COLUMNS)
REQUIRED_EXPENSE_COLUMNS: tuple[str, ...] = tuple(c.name for c in EXPENSE_COLUMNS
                                                  if c.required)
EXPENSE_MAPPING: dict[str, str] = {name: name for name in EXPENSE_COLUMN_NAMES}
REQUIRED_SALES_COLUMNS: tuple[str, ...] = tuple(c.name for c in SALES_COLUMNS if c.required)

# Header names used by the UCI Online Retail II file, mapped to template names.
UCI_ONLINE_RETAIL_MAPPING: dict[str, str] = {
    "Invoice": "order_id",
    "InvoiceDate": "order_date",
    "Customer ID": "customer_id",
    "StockCode": "product_id",
    "Description": "description",
    "Quantity": "quantity",
    "Price": "unit_price",
    "Country": "country",
}

MAPPINGS: dict[str, dict[str, str]] = {
    "template": {name: name for name in SALES_COLUMN_NAMES},
    "uci": UCI_ONLINE_RETAIL_MAPPING,
}


def normalise_header(text: object) -> str:
    """Lower-case a header and strip surrounding spaces so 'Order_ID ' matches 'order_id'."""
    return str(text if text is not None else "").strip().lower()


def map_headers(headers: list[object], mapping: dict[str, str]) -> dict[int, str]:
    """Return {column position: template name} for every header the mapping knows.

    Unknown headers are ignored, so extra columns in a file do no harm.
    """
    lookup = {normalise_header(src): dst for src, dst in mapping.items()}
    result: dict[int, str] = {}
    for pos, header in enumerate(headers):
        name = lookup.get(normalise_header(header))
        if name is not None and name not in result.values():
            result[pos] = name
    return result


def write_blank_template(path: str | Path) -> Path:
    """Write an .xlsx with an empty Sales sheet, an empty (optional) Expenses sheet
    and a Columns sheet explaining each column of both."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    path = Path(path)
    wb = Workbook()
    sales = wb.active
    sales.title = "Sales"
    sales.append(list(SALES_COLUMN_NAMES))
    for cell in sales[1]:
        cell.font = Font(bold=True)
    expenses = wb.create_sheet(EXPENSE_SHEET)
    expenses.append(list(EXPENSE_COLUMN_NAMES))
    for cell in expenses[1]:
        cell.font = Font(bold=True)
    help_ws = wb.create_sheet("Columns")
    help_ws.append(["column", "required", "type", "meaning", "example"])
    for cell in help_ws[1]:
        cell.font = Font(bold=True)
    for col in SALES_COLUMNS:
        help_ws.append([col.name, "yes" if col.required else "no", col.kind,
                        col.meaning, col.example])
    help_ws.append([])
    help_ws.append([f"{EXPENSE_SHEET} sheet (optional: needed for cash out and the "
                    "balance)"])
    help_ws.cell(help_ws.max_row, 1).font = Font(bold=True)
    for col in EXPENSE_COLUMNS:
        help_ws.append([col.name, "yes" if col.required else "no", col.kind,
                        col.meaning, col.example])
    help_ws.column_dimensions["D"].width = 90
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path
