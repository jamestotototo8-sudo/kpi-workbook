"""Write the cleaned lines, the rejected rows and the KPI totals as CSV files.

`build --export-csv DIR` writes three files for people who load the results
into another tool (a database, Power BI, a second spreadsheet):

- clean_data.csv     one row per accepted sales line, in the template's column
                     names, plus source_row, month, line_type and amount
- rejected_rows.csv  one row per error on a rejected sales or expense row: the
                     same columns as the Rejected Rows sheet
- summary.csv        section, metric, value: data quality, the data period and
                     every total from the SQL views

CSV injection. A CSV file has no cell types: a spreadsheet that opens it reads
a field such as `=HYPERLINK("http://x","click")`, `+1+2`, `-2+3` or `@SUM(A1)`
as a formula and runs it. Any text field that starts with = + - @, a tab or a
carriage return is therefore written with an apostrophe in front, so it opens
as text. A text field that already starts with an apostrophe gets a second
one, so the rule can be undone without guessing: drop one leading apostrophe
(`unescape`). Numbers (quantity, prices, amounts, counts) are written as
numbers and never escaped: `-1` is a return of one unit, not a formula.

Numbers are written with Python's shortest exact form (repr), so reading a
file back gives the identical float. The one rounded column is amount
(quantity x unit price), rounded to 6 decimals to drop binary noise such as
0.30000000000000004.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from .clean import CleanResult
from .data_sheets import REJECTED_HEADERS, rejected_records
from .expenses import ExpenseResult
from .kpi_sql import MonthKpi, Period, Totals, latest_full_month
from .sheet_cells import NO_COST_DATA, NOT_AVAILABLE, cash_not_available

DANGEROUS_STARTS = ("=", "+", "-", "@", "\t", "\r")
ESCAPE = "'"
ENCODING = "utf-8-sig"  # with a byte-order mark, so Excel reads accents correctly
CLEAN_FILE, REJECTED_FILE, SUMMARY_FILE = "clean_data.csv", "rejected_rows.csv", "summary.csv"
CLEAN_COLUMNS = ["source_row", "order_id", "order_date", "month", "customer_id",
                 "product_id", "description", "line_type", "quantity", "unit_price",
                 "unit_cost", "amount", "country"]
SUMMARY_COLUMNS = ["section", "metric", "value"]
AMOUNT_DECIMALS = 6
# Totals fields that are a share or ratio: n/a (not 0) when they cannot be measured
RATIO_FIELDS = ("aov", "margin_pct", "cost_coverage", "repeat_rate", "no_customer_share")
MARGIN_FIELDS = ("revenue_with_cost", "cost_of_goods", "gross_margin")
CASH_FIELDS = ("cash_out", "net_cash_flow", "stated_opening_balance", "closing_balance")


def escape(text: str) -> str:
    """Prefix an apostrophe when a spreadsheet could read the text as a formula
    (or when it already starts with an apostrophe, so `unescape` is exact)."""
    return ESCAPE + text if text.startswith(DANGEROUS_STARTS + (ESCAPE,)) else text


def unescape(text: str) -> str:
    """Undo `escape`: drop one leading apostrophe."""
    return text[1:] if text.startswith(ESCAPE) else text


def _number(value: int | float) -> str:
    return repr(value) if isinstance(value, float) else str(value)


def _field(value: object) -> str:
    """One CSV field: numbers as numbers, dates in ISO form, None as blank and
    everything else as escaped text."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return escape(str(value))
    if isinstance(value, (int, float)):
        return _number(value)
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    return escape(str(value))


@dataclass
class ExportReport:
    paths: dict[str, Path]
    rows: dict[str, int]       # file name -> data rows written
    escaped: dict[str, int]    # file name -> text fields that got an apostrophe

    def summary(self) -> list[str]:
        return [f"wrote {self.paths[name]} ({self.rows[name]:,} rows, "
                f"{self.escaped[name]:,} text fields escaped)" for name in self.paths]


def _write(path: Path, header: list[str], rows: list[list[object]]) -> int:
    """Write the rows; return how many text fields were escaped."""
    escaped = 0
    with path.open("w", newline="", encoding=ENCODING) as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for row in rows:
            fields = [_field(v) for v in row]
            escaped += sum(1 for v, f in zip(row, fields)
                           if isinstance(v, str) and f != v)
            writer.writerow(fields)
    return escaped


def clean_rows(result: CleanResult) -> list[list[object]]:
    return [[ln.row, ln.order_id, ln.order_date, ln.order_date.strftime("%Y-%m"),
             ln.customer_id, ln.product_id, ln.description, ln.line_type, ln.quantity,
             ln.unit_price, ln.unit_cost, round(ln.amount, AMOUNT_DECIMALS), ln.country]
            for ln in result.accepted]


def _total(totals: Totals, name: str) -> object:
    """A total, or the reason it is not available (as in the workbook)."""
    value = getattr(totals, name)
    if name in CASH_FIELDS:
        reason = cash_not_available(name, totals.cash_out is not None,
                                    totals.stated_opening_balance is not None)
        return value if reason is None else reason
    if value is None and name in MARGIN_FIELDS + ("margin_pct", "cost_coverage") \
            and totals.revenue_with_cost is None:
        return NO_COST_DATA
    return NOT_AVAILABLE if value is None else value


def summary_rows(result: CleanResult, totals: Totals, months: list[MonthKpi],
                 period: Period | None,
                 expenses: ExpenseResult | None = None) -> list[list[object]]:
    rows: list[list[object]] = [
        ["data quality", "rows_read", result.rows_read],
        ["data quality", "rows_accepted", len(result.accepted)],
        ["data quality", "rows_rejected", len(result.rejected)],
    ]
    rows += [["data quality", f"rejected_{code}", n]
             for code, n in result.rejected_by_code().items()]
    if expenses is not None:
        rows += [["data quality", "expense_rows_read", expenses.rows_read],
                 ["data quality", "expense_rows_accepted", len(expenses.accepted)],
                 ["data quality", "expense_rows_rejected", len(expenses.rejected)]]
    latest = latest_full_month(months)
    rows += [
        ["period", "period_start", period.start if period else None],
        ["period", "period_end", period.end if period else None],
        ["period", "months", len(months)],
        ["period", "latest_full_month", latest.month if latest else NOT_AVAILABLE],
        ["period", "mom_growth_latest_full_month",
         NOT_AVAILABLE if latest is None or latest.mom_growth is None else latest.mom_growth],
        ["period", "yoy_growth_latest_full_month",
         NOT_AVAILABLE if latest is None or latest.yoy_growth is None else latest.yoy_growth],
    ]
    names = [f for f in Totals.__dataclass_fields__] + ["net_cash_flow"]
    rows += [["kpi", name, _total(totals, name)] for name in names]
    return rows


def export_csv(directory: str | Path, result: CleanResult, totals: Totals,
               months: list[MonthKpi], period: Period | None,
               expenses: ExpenseResult | None = None) -> ExportReport:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    tables = {
        CLEAN_FILE: (CLEAN_COLUMNS, clean_rows(result)),
        REJECTED_FILE: (REJECTED_HEADERS, [list(r) for r in rejected_records(result, expenses)]),
        SUMMARY_FILE: (SUMMARY_COLUMNS, summary_rows(result, totals, months, period, expenses)),
    }
    report = ExportReport({}, {}, {})
    for name, (header, rows) in tables.items():
        path = directory / name
        report.escaped[name] = _write(path, header, rows)
        report.paths[name] = path
        report.rows[name] = len(rows)
    return report


def read_export(path: str | Path) -> list[dict[str, str]]:
    """Read an exported CSV back, undoing the apostrophe escape on every field."""
    with Path(path).open(newline="", encoding=ENCODING) as fh:
        return [{k: unescape(v) for k, v in row.items()} for row in csv.DictReader(fh)]
