"""Row-level checks with an error code, a plain reason and a suggested fix.

Every problem is reported with the sheet, the spreadsheet row number (the
header is row 1) and the column, so the person who owns the file can find and
correct it. Codes starting with E stop a row from being used; codes starting
with W are warnings and the row is still used. Rows of the optional Expenses
sheet go through the same date, blank and number checks (including E114 and
E115 and E116), plus E110 and E111.

Three habits of exported files are named rather than lumped in with
"not readable": a date sent as an Excel serial number (E114), a price written
with a decimal comma such as '2,50' (E115), and dates that cannot belong to
the run, after the run date (E112) or before a stated --from date (E113).
None of them is converted silently: a serial number depends on the date
system of the file that produced it, and '1,234' means 1.234 in Germany and
1234 in the UK.

A number of 10**15 or more (E116) is refused as well. Excel keeps 15
significant digits, so such a number cannot be held exactly in a cell; in a
sales file it is a misread value, such as '1e30' or a barcode pasted into the
quantity column. Without the check a quantity of 1e30 stopped the build when
SQLite could not store it, and a price of 1e308 made net revenue 'inf'.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass

from .line_types import PRODUCT, classify
from .reader import RawSheet
from .template import REQUIRED_EXPENSE_COLUMNS, REQUIRED_SALES_COLUMNS

# code -> (short title, fix shown to the user)
CODES: dict[str, tuple[str, str]] = {
    "E001": ("required column missing",
             "Add the column to the header row, or pick the right --mapping."),
    "E101": ("required value is blank", "Fill in the value or delete the line."),
    "E102": ("date not readable",
             "Write the date as YYYY-MM-DD (optionally with HH:MM)."),
    "E103": ("quantity is not a whole number", "Use a whole number of units, e.g. 3 or -1."),
    "E104": ("not a number", "Use digits with a dot for decimals and no currency sign."),
    "E105": ("quantity is zero",
             "A line with 0 units sells nothing: delete it or correct the quantity."),
    "E106": ("unit price is zero",
             "Zero-price lines are not sales (often stock write-offs): leave them out, "
             "or enter the real price."),
    "E107": ("negative price or cost",
             "Prices and costs must be positive; record a return as a negative quantity."),
    "E108": ("duplicate line",
             "This line is identical in every column to an earlier line; delete the "
             "copy, or add a distinguishing field if it was a real second sale "
             "or payment."),
    "E109": ("cancellation with positive quantity",
             "Lines on a cancellation order (order_id starting with C) must have a "
             "negative quantity."),
    "E110": ("expense amount is zero or negative",
             "Write the money paid out as a positive amount. A supplier refund cannot "
             "be entered yet: take it off the expense it refunds."),
    "E111": ("expense date outside the data period",
             "The cash view covers the sales file's period only. State a wider period "
             "with --period-start / --period-end if the sales file covers it, or keep "
             "the expense for the file of its own period."),
    "E112": ("date is after the run date",
             "A sale cannot be dated after the day the file is checked: correct the "
             "year, or the day and month if the export swapped them."),
    "E113": ("date is before the --from date",
             "The line is older than the first day stated for this run: keep it for "
             "the file of its own period, or give an earlier --from date."),
    "E114": ("date sent as an Excel serial number",
             "Format the column as a date (YYYY-MM-DD) before exporting. The number is "
             "not converted because a file using Excel's 1904 date system counts "
             "1,462 days differently."),
    "E115": ("number written with a decimal comma",
             "Use a dot for decimals and no thousands separator, e.g. 2.50 for '2,50', "
             "or export with the dot as the decimal sign."),
    "E116": ("number too large to be a sales figure",
             "Numbers of 1,000,000,000,000,000 (10^15) or more cannot be held exactly "
             "in a spreadsheet; check the column for a misread value, such as a "
             "barcode or a number written as 1e30."),
    "W201": ("customer_id is blank",
             "Kept for revenue, but the line cannot count towards repeat customers."),
    "W202": ("unit_cost is blank on a product line",
             "Kept for revenue, but left out of gross margin; fill in the cost to "
             "include it."),
}

DATE_FORMATS = ("%Y-%m-%d", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S")

# Excel's 1900 date system: serial 25569 is 1970-01-01 and 73050 is 2099-12-31.
# A plain number in that range in a date column is read as a serial (E114);
# other numbers, such as 20240115, stay E102.
SERIAL_FIRST, SERIAL_LAST = 25569, 73050
EXCEL_EPOCH = dt.datetime(1899, 12, 30)  # serial 0, allowing for Excel's 1900 leap-year bug
_SERIAL_TEXT = re.compile(r"\d+(\.\d+)?")
# '2,50', '-3,99', '1.234,50': one or two digits after a comma. '1,234' is left
# as E104 because it is a thousands separator in the UK and US.
_DECIMAL_COMMA = re.compile(r"[+-]?(\d{1,3}(\.\d{3})+|\d+),\d{1,2}")
# Excel holds 15 significant digits; a quantity, price, cost or expense amount
# this large or larger is E116.
NUMBER_LIMIT = 10 ** 15


@dataclass(frozen=True)
class Issue:
    sheet: str
    row: int          # spreadsheet row number; 1 for problems with the header
    column: str
    code: str
    value: str        # the offending value as text ('' when blank)

    @property
    def is_error(self) -> bool:
        return self.code.startswith("E")

    @property
    def reason(self) -> str:
        return CODES[self.code][0]

    @property
    def fix(self) -> str:
        return CODES[self.code][1]

    def message(self) -> str:
        shown = f" (value: {self.value!r})" if self.value else ""
        return (f"{self.sheet} row {self.row}, column {self.column}: {self.code} "
                f"{self.reason}{shown}. Fix: {self.fix}")


@dataclass(frozen=True)
class SaleLine:
    row: int
    order_id: str
    order_date: dt.datetime
    customer_id: str | None
    product_id: str
    description: str
    quantity: int
    unit_price: float
    unit_cost: float | None
    country: str

    @property
    def amount(self) -> float:
        return self.quantity * self.unit_price

    @property
    def line_type(self) -> str:
        """product, postage, discount, adjustment, fee or test (see line_types.py)."""
        return classify(self.product_id)

    @property
    def is_cancellation(self) -> bool:
        return self.order_id.upper().startswith("C")


@dataclass(frozen=True)
class ExpenseLine:
    row: int
    expense_date: dt.date
    category: str
    amount: float      # money paid out, always > 0
    description: str

    @property
    def month(self) -> str:
        return self.expense_date.strftime("%Y-%m")


def as_text(value: object) -> str:
    """Text form of a cell: 13085.0 -> '13085', None -> '', spaces trimmed."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return str(value).strip()


def parse_date(value: object) -> dt.datetime | None:
    if isinstance(value, dt.datetime):
        return value
    if isinstance(value, dt.date):
        return dt.datetime(value.year, value.month, value.day)
    text = as_text(value)
    for fmt in DATE_FORMATS:
        try:
            return dt.datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def excel_serial(value: object) -> float | None:
    """The value as an Excel date serial number, or None if it does not look like one."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif _SERIAL_TEXT.fullmatch(as_text(value)):
        number = float(as_text(value))
    else:
        return None
    return number if SERIAL_FIRST <= number <= SERIAL_LAST else None


def serial_reading(serial: float) -> str:
    """How the serial reads in the 1900 date system, for the message; never used as data."""
    day = (EXCEL_EPOCH + dt.timedelta(days=int(serial))).date().isoformat()
    return f"{as_text(serial)}, which would be {day} in Excel's 1900 date system"


def date_problem(value: object) -> tuple[str, str]:
    """Code and shown value for a date parse_date could not read: E114 or E102."""
    serial = excel_serial(value)
    if serial is not None:
        return "E114", serial_reading(serial)
    return "E102", as_text(value)


def number_problem(value: object) -> str:
    """Code for a number parse_number could not read: E115 or E104."""
    return "E115" if _DECIMAL_COMMA.fullmatch(as_text(value)) else "E104"


def parse_number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        number = float(as_text(value))
    except ValueError:
        return None
    return number if number == number and abs(number) != float("inf") else None


def too_large(number: float) -> bool:
    """True when a parsed number is at or above NUMBER_LIMIT in size (E116)."""
    return abs(number) >= NUMBER_LIMIT


def parse_quantity(value: object) -> int | None:
    number = parse_number(value)
    if number is None or not number.is_integer():
        return None
    return int(number)


def check_columns(sheet: RawSheet,
                  required: tuple[str, ...] = REQUIRED_SALES_COLUMNS) -> list[Issue]:
    present = set(sheet.columns.values())
    return [Issue(sheet.sheet, 1, name, "E001", "")
            for name in required if name not in present]


def check_expense_row(sheet_name: str, row: int, record: dict[str, object]
                      ) -> tuple[ExpenseLine | None, list[Issue]]:
    """Check one Expenses row; return the parsed line (None if any E-issue) and
    its issues. Whether the date is inside the data period (E111) and whether
    the row repeats an earlier one (E108) are checked in expenses.py."""
    issues: list[Issue] = []

    def add(column: str, code: str, shown: str | None = None) -> None:
        issues.append(Issue(sheet_name, row, column, code,
                            as_text(record.get(column)) if shown is None else shown))

    for name in REQUIRED_EXPENSE_COLUMNS:
        if as_text(record.get(name)) == "":
            add(name, "E101")
    blank = {i.column for i in issues}

    day = None
    if "date" not in blank:
        day = parse_date(record["date"])
        if day is None:
            add("date", *date_problem(record["date"]))

    amount = None
    if "amount" not in blank:
        amount = parse_number(record["amount"])
        if amount is None:
            add("amount", number_problem(record["amount"]))
        elif too_large(amount):
            add("amount", "E116")
        elif amount <= 0:
            add("amount", "E110")

    if issues:
        return None, issues
    return ExpenseLine(row=row, expense_date=day.date(), category=as_text(record["category"]),
                       amount=amount, description=as_text(record.get("description"))), []


def check_row(sheet_name: str, row: int, record: dict[str, object],
              has_cost: bool, run_date: dt.date | None = None,
              date_from: dt.date | None = None) -> tuple[SaleLine | None, list[Issue]]:
    """Check one data row; return the parsed line (None if any E-issue) and all issues.

    An order date after `run_date` is E112 and one before `date_from` is E113;
    each check is skipped when its date is None."""
    issues: list[Issue] = []

    def add(column: str, code: str, shown: str | None = None) -> None:
        issues.append(Issue(sheet_name, row, column, code,
                            as_text(record.get(column)) if shown is None else shown))

    for name in REQUIRED_SALES_COLUMNS:
        if as_text(record.get(name)) == "":
            add(name, "E101")
    blank = {i.column for i in issues}

    order_date = None
    if "order_date" not in blank:
        order_date = parse_date(record["order_date"])
        if order_date is None:
            add("order_date", *date_problem(record["order_date"]))
        elif run_date is not None and order_date.date() > run_date:
            add("order_date", "E112")
        elif date_from is not None and order_date.date() < date_from:
            add("order_date", "E113")

    quantity = None
    if "quantity" not in blank:
        quantity = parse_quantity(record["quantity"])
        if quantity is None:
            add("quantity", "E103")
        elif too_large(quantity):
            add("quantity", "E116")
        elif quantity == 0:
            add("quantity", "E105")

    unit_price = None
    if "unit_price" not in blank:
        unit_price = parse_number(record["unit_price"])
        if unit_price is None:
            add("unit_price", number_problem(record["unit_price"]))
        elif too_large(unit_price):
            add("unit_price", "E116")
        elif unit_price < 0:
            add("unit_price", "E107")
        elif unit_price == 0:
            add("unit_price", "E106")

    unit_cost = None
    if has_cost and as_text(record.get("unit_cost")) != "":
        unit_cost = parse_number(record["unit_cost"])
        if unit_cost is None:
            add("unit_cost", number_problem(record["unit_cost"]))
        elif too_large(unit_cost):
            add("unit_cost", "E116")
        elif unit_cost < 0:
            add("unit_cost", "E107")

    order_id = as_text(record.get("order_id"))
    if order_id.upper().startswith("C") and quantity is not None and quantity > 0:
        add("quantity", "E109")

    customer_id = as_text(record.get("customer_id")) or None
    if any(i.is_error for i in issues):
        return None, issues
    if customer_id is None:
        add("customer_id", "W201")
    product_id = as_text(record["product_id"])
    if has_cost and unit_cost is None and classify(product_id) == PRODUCT:
        add("unit_cost", "W202")
    line = SaleLine(row=row, order_id=order_id, order_date=order_date,
                    customer_id=customer_id, product_id=product_id,
                    description=as_text(record.get("description")), quantity=quantity,
                    unit_price=unit_price, unit_cost=unit_cost,
                    country=as_text(record.get("country")))
    return line, issues
