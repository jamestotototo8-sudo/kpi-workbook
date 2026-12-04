"""Split a raw sheet into accepted lines and quarantined (rejected) rows.

Nothing is silently dropped: every row read ends up either accepted or
rejected, and :class:`CleanResult` checks that the counts add up.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
from dataclasses import dataclass, field

from .reader import RawSheet
from .validate import Issue, SaleLine, as_text, check_columns, check_row


@dataclass
class RejectedRow:
    row: int
    record: dict[str, object]
    issues: list[Issue]

    @property
    def code(self) -> str:
        """The first error code; used to count each rejected row once."""
        return next(i.code for i in self.issues if i.is_error)


@dataclass
class CleanResult:
    sheet: str
    has_cost: bool
    file_issues: list[Issue] = field(default_factory=list)
    accepted: list[SaleLine] = field(default_factory=list)
    rejected: list[RejectedRow] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)
    rows_read: int = 0

    @property
    def usable(self) -> bool:
        return not self.file_issues

    def rejected_by_code(self) -> dict[str, int]:
        return dict(sorted(Counter(r.code for r in self.rejected).items()))

    def warnings_by_code(self) -> dict[str, int]:
        return dict(sorted(Counter(w.code for w in self.warnings).items()))

    def check_conservation(self) -> None:
        if len(self.accepted) + len(self.rejected) != self.rows_read:
            raise AssertionError(
                f"row count does not reconcile: read {self.rows_read}, accepted "
                f"{len(self.accepted)}, rejected {len(self.rejected)}")


def _duplicate_key(line: SaleLine) -> tuple:
    return (line.order_id, line.order_date, line.customer_id, line.product_id,
            line.description, line.quantity, line.unit_price, line.unit_cost, line.country)


def clean(sheet: RawSheet, run_date: dt.date | None = None,
          date_from: dt.date | None = None) -> CleanResult:
    """Check every row. Order dates after `run_date` (default: today) are
    rejected with E112 and, when `date_from` is given, dates before it with E113."""
    run_date = run_date or dt.date.today()
    has_cost = "unit_cost" in sheet.columns.values()
    result = CleanResult(sheet=sheet.sheet, has_cost=has_cost,
                         file_issues=check_columns(sheet), rows_read=len(sheet.rows))
    if not result.usable:
        # without a required column no row can be checked; all are rejected
        for row, record in sheet.rows:
            result.rejected.append(RejectedRow(row, record, list(result.file_issues)))
        result.check_conservation()
        return result

    seen: dict[tuple, int] = {}
    for row, record in sheet.rows:
        line, issues = check_row(sheet.sheet, row, record, has_cost, run_date, date_from)
        if line is not None:
            key = _duplicate_key(line)
            if key in seen:
                issues = issues + [Issue(sheet.sheet, row, "order_id", "E108",
                                         f"same as row {seen[key]}")]
                line = None
            else:
                seen[key] = row
        if line is None:
            result.rejected.append(RejectedRow(row, record, issues))
        else:
            result.accepted.append(line)
            result.warnings.extend(i for i in issues if not i.is_error)
    result.check_conservation()
    return result


def record_as_text(record: dict[str, object]) -> dict[str, str]:
    return {k: as_text(v) for k, v in record.items()}
