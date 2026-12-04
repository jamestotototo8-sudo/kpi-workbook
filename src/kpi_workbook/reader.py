"""Read a CSV or .xlsx sales sheet into raw rows keyed by template column name.

Values are left exactly as the file gives them (strings from CSV; numbers,
dates or strings from .xlsx). Checking and converting them is the job of
:mod:`kpi_workbook.validate`, so both file types go through the same rules.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

from .template import MAPPINGS, map_headers


@dataclass
class RawSheet:
    sheet: str                       # sheet name, or the file name for CSV
    headers: list[str]               # headers as written in the file
    columns: dict[int, str]          # file position -> template column name
    rows: list[tuple[int, dict[str, object]]] = field(default_factory=list)
    # each row: (spreadsheet row number, {template column: raw value})


def _rows_from_iter(sheet_name: str, it, mapping: dict[str, str]) -> RawSheet:
    try:
        header_row = next(it)
    except StopIteration:
        return RawSheet(sheet_name, [], {}, [])
    headers = ["" if h is None else str(h) for h in header_row]
    columns = map_headers(headers, mapping)
    sheet = RawSheet(sheet_name, headers, columns)
    for row_number, values in enumerate(it, start=2):
        if values is None or all(v is None or str(v).strip() == "" for v in values):
            continue  # fully blank lines are not data
        record = {name: (values[pos] if pos < len(values) else None)
                  for pos, name in columns.items()}
        sheet.rows.append((row_number, record))
    return sheet


def read_sheet(path: str | Path, mapping: str = "template",
               sheet: str | None = None,
               column_map: dict[str, str] | None = None) -> RawSheet:
    """Read the first sheet (or the named one) of an .xlsx, or a UTF-8 CSV.

    `column_map` (file header -> template name) replaces the named mapping;
    the Expenses sheet is read with template.EXPENSE_MAPPING."""
    path = Path(path)
    column_map = column_map or MAPPINGS[mapping]
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as fh:
            return _rows_from_iter(path.name, iter(csv.reader(fh)), column_map)
    if suffix in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook

        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            ws = wb[sheet] if sheet else wb.worksheets[0]
            return _rows_from_iter(ws.title, ws.iter_rows(values_only=True), column_map)
        finally:
            wb.close()
    raise ValueError(f"{path.name}: unsupported file type '{suffix}'. Use .csv or .xlsx.")
