"""Cancellations without a matching sale.

A cancellation or return lowers revenue. Normally the sale it undoes is in the
same file, so the two cancel out. In an extract for one period, a cancellation
of a sale made before the period has no sale to offset: revenue for the period
goes down for something that was sold earlier. This module finds those lines.

Rule (also in docs/HOW_IT_WORKS.md, section 4):
- Checked lines: product lines with a negative quantity (the same lines that
  make up "returns and cancellations"). Postage refunds, discounts,
  adjustments and fees are not checked: they have no product sale behind them.
- A sale can match a cancellation when it is a product line with a positive
  quantity, for the same product_id (spaces trimmed, case ignored) and the same
  customer_id, dated on or before the cancellation. The unit price may differ.
- Each unit sold can be cancelled only once. Lines are taken in date order
  (sales before cancellations at the same minute, then by row), and each
  cancellation uses up units still available from earlier sales.
- Status of each cancellation line:
    matched        earlier sales cover all its units
    partly matched earlier sales cover some of its units
    unmatched      no earlier units left to cover it
    no customer    customer_id is blank, so it cannot be checked
- Unmatched value = units not covered x the cancellation's unit price
  (negative, like the cancellation itself).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from .line_types import PRODUCT
from .validate import SaleLine

MATCHED, PARTLY, UNMATCHED, NO_CUSTOMER = (
    "matched", "partly matched", "unmatched", "no customer")
STATUSES = (MATCHED, PARTLY, UNMATCHED, NO_CUSTOMER)


@dataclass(frozen=True)
class CancellationCheck:
    line: SaleLine
    status: str
    matched_units: int     # units (positive) covered by earlier sales
    unmatched_units: int   # units (positive) with no earlier sale

    @property
    def unmatched_value(self) -> float:
        """Negative amount of the units without a sale; 0 when matched."""
        return -self.unmatched_units * self.line.unit_price


@dataclass
class CancellationReport:
    checks: list[CancellationCheck] = field(default_factory=list)

    def count(self, status: str) -> int:
        return sum(1 for c in self.checks if c.status == status)

    @property
    def lines_checked(self) -> int:
        return len(self.checks)

    @property
    def unmatched_value(self) -> float:
        """Value of units without a sale on unmatched and partly matched lines."""
        return sum(c.unmatched_value for c in self.checks
                   if c.status in (UNMATCHED, PARTLY))

    @property
    def no_customer_value(self) -> float:
        return sum(c.line.amount for c in self.checks if c.status == NO_CUSTOMER)

    def listed(self) -> list[CancellationCheck]:
        """Lines shown on the Unmatched Cancellations sheet, in file order."""
        return [c for c in self.checks if c.status != MATCHED]

    def summary(self) -> str:
        return (f"cancellation lines checked: {self.lines_checked}  matched: "
                f"{self.count(MATCHED)}  partly matched: {self.count(PARTLY)}  "
                f"unmatched: {self.count(UNMATCHED)}  no customer ID: "
                f"{self.count(NO_CUSTOMER)}\n"
                f"  value without a matching sale: {self.unmatched_value:,.2f}  "
                f"value not checked (no customer ID): {self.no_customer_value:,.2f}")


def _key(line: SaleLine) -> tuple[str, str]:
    return (line.customer_id or "", line.product_id.strip().upper())


def match_cancellations(lines: Iterable[SaleLine]) -> CancellationReport:
    """Check every product line with a negative quantity against earlier sales."""
    products = [ln for ln in lines if ln.line_type == PRODUCT]
    # sales (0) before cancellations (1) at the same time, then file order
    ordered = sorted(products, key=lambda ln: (ln.order_date, ln.quantity < 0, ln.row))
    available: dict[tuple[str, str], int] = {}
    found: dict[int, CancellationCheck] = {}
    for ln in ordered:
        key = _key(ln)
        if ln.quantity > 0:
            if ln.customer_id is not None:
                available[key] = available.get(key, 0) + ln.quantity
            continue
        if ln.customer_id is None:
            found[ln.row] = CancellationCheck(ln, NO_CUSTOMER, 0, 0)
            continue
        units = -ln.quantity
        covered = min(units, available.get(key, 0))
        available[key] = available.get(key, 0) - covered
        status = MATCHED if covered == units else PARTLY if covered else UNMATCHED
        found[ln.row] = CancellationCheck(ln, status, covered, units - covered)
    return CancellationReport([found[ln.row] for ln in products if ln.row in found])
