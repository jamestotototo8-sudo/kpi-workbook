"""The optional Expenses sheet: find it, check its rows, quarantine bad ones.

Expenses come from the Expenses sheet of an .xlsx sales file in the template,
or from a separate CSV or .xlsx given with --expenses. Each row is one payment
out of the business: date, category, amount (positive) and an optional note.

As with sales rows, nothing is dropped silently: every expense row read is
either accepted or rejected with a code, and the counts must add up.

An expense must fall inside the data period of the sales file (E111). The
cash view is built month by month over that period, and an expense outside
it has no month to go in; moving the period to fit the expenses would change
which sales months count as partial.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .clean import RejectedRow
from .kpi_sql import Period
from .reader import RawSheet, read_sheet
from .template import EXPENSE_MAPPING, EXPENSE_SHEET, REQUIRED_EXPENSE_COLUMNS
from .validate import ExpenseLine, Issue, check_columns, check_expense_row


@dataclass
class ExpenseResult:
    sheet: str
    file_issues: list[Issue] = field(default_factory=list)
    accepted: list[ExpenseLine] = field(default_factory=list)
    rejected: list[RejectedRow] = field(default_factory=list)
    rows_read: int = 0

    @property
    def usable(self) -> bool:
        return not self.file_issues

    def rejected_by_code(self) -> dict[str, int]:
        return dict(sorted(Counter(r.code for r in self.rejected).items()))

    def check_conservation(self) -> None:
        if len(self.accepted) + len(self.rejected) != self.rows_read:
            raise AssertionError(
                f"expense row count does not reconcile: read {self.rows_read}, accepted "
                f"{len(self.accepted)}, rejected {len(self.rejected)}")


def expense_source(sales_path: str | Path, expenses_path: str | Path | None
                   ) -> tuple[Path, str | None] | None:
    """(file, sheet name or None) to read expenses from, or None when there are none.

    --expenses wins; otherwise an .xlsx sales file with a sheet named 'Expenses'."""
    if expenses_path is not None:
        return Path(expenses_path), None
    sales_path = Path(sales_path)
    if sales_path.suffix.lower() not in (".xlsx", ".xlsm"):
        return None
    from openpyxl import load_workbook

    wb = load_workbook(sales_path, read_only=True)
    try:
        names = wb.sheetnames
    finally:
        wb.close()
    return (sales_path, EXPENSE_SHEET) if EXPENSE_SHEET in names else None


def read_expenses(path: str | Path, sheet: str | None = None) -> RawSheet:
    """Read an expense sheet; a CSV or the first sheet of an .xlsx when `sheet` is None."""
    return read_sheet(path, sheet=sheet, column_map=EXPENSE_MAPPING)


def clean_expenses(sheet: RawSheet, period: Period | None) -> ExpenseResult:
    """Accept or reject each expense row. `period` is the sales data period
    (kpi_sql.data_period); with no period every row is outside it."""
    result = ExpenseResult(sheet=sheet.sheet,
                           file_issues=check_columns(sheet, REQUIRED_EXPENSE_COLUMNS),
                           rows_read=len(sheet.rows))
    if not result.usable:
        for row, record in sheet.rows:
            result.rejected.append(RejectedRow(row, record, list(result.file_issues)))
        result.check_conservation()
        return result

    seen: dict[tuple, int] = {}
    for row, record in sheet.rows:
        line, issues = check_expense_row(sheet.sheet, row, record)
        if line is not None and (period is None
                                 or not period.start <= line.expense_date <= period.end):
            issues = [Issue(sheet.sheet, row, "date", "E111", line.expense_date.isoformat())]
            line = None
        if line is not None:
            key = (line.expense_date, line.category, line.amount, line.description)
            if key in seen:
                issues = [Issue(sheet.sheet, row, "date", "E108", f"same as row {seen[key]}")]
                line = None
            else:
                seen[key] = row
        if line is None:
            result.rejected.append(RejectedRow(row, record, issues))
        else:
            result.accepted.append(line)
    result.check_conservation()
    return result
