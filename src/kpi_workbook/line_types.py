"""Line types: is an invoice line a product sale, postage, a fee, a discount,
an adjustment or a test?

A sales export does not only hold products. The UCI Online Retail II file
also records postage, bank charges, marketplace fees, discounts, manual credit
notes and test lines as invoice lines with a special stock code. Counting
them all as product sales makes postage look like goods sold and makes bank
charges reduce sales.

The rule looks only at product_id: surrounding spaces are removed, case is
ignored ('m' and 'M' are the same code), and the code must match exactly.
Every other product_id is a product. The codes below were taken from the full
UCI file (both year sheets); docs/HOW_IT_WORKS.md lists them with examples.

How each type is reported:

- product     counts in revenue; split into gross sales (quantity > 0) and
              returns (quantity < 0); the only type that counts orders and AOV
- postage     counts in revenue, in its own column: the customer pays it, but
              it is a delivery charge, not goods sold
- discount    counts in revenue (it lowers it), in its own column
- adjustment  counts in revenue, in its own column: manual lines change what
              the customer paid, but they are not tied to a product
- fee         excluded from revenue: a charge the business pays (bank, Amazon,
              charity commission); it is a cost, not a sale
- test        excluded from revenue: not a real sale
"""

from __future__ import annotations

from dataclasses import dataclass

PRODUCT, POSTAGE, DISCOUNT, ADJUSTMENT, FEE, TEST = (
    "product", "postage", "discount", "adjustment", "fee", "test")


@dataclass(frozen=True)
class LineType:
    name: str
    in_revenue: bool
    codes: tuple[str, ...]   # product_id values, upper case; empty for product
    reason: str


LINE_TYPES: tuple[LineType, ...] = (
    LineType(PRODUCT, True, (),
             "Goods sold. Gross sales, returns, orders and AOV use only these lines."),
    LineType(POSTAGE, True, ("POST", "DOT", "C2"),
             "Postage and carriage charged to the customer. Counted in net revenue "
             "but shown apart from product revenue, because it pays for delivery."),
    LineType(DISCOUNT, True, ("D",),
             "Discount given to the customer. Lowers net revenue; shown in its own "
             "column."),
    LineType(ADJUSTMENT, True, ("M", "ADJUST", "ADJUST2", "S", "B"),
             "Manual lines, adjustments, sample credits and bad-debt adjustments typed "
             "in by staff. They change what customers paid, so they count in net "
             "revenue, but in their own column because no product is behind them."),
    LineType(FEE, False, ("BANK CHARGES", "AMAZONFEE", "CRUK"),
             "Bank charges, Amazon fees and CRUK commission are costs the business "
             "pays, not sales. Excluded from revenue; they belong with expenses."),
    LineType(TEST, False, ("TEST001", "TEST002"),
             "Test product lines entered to try the system. Not a real sale, so "
             "excluded from revenue."),
)

BY_NAME: dict[str, LineType] = {t.name: t for t in LINE_TYPES}
TYPE_OF_CODE: dict[str, str] = {code: t.name for t in LINE_TYPES for code in t.codes}
REVENUE_TYPES: tuple[str, ...] = tuple(t.name for t in LINE_TYPES if t.in_revenue)


def classify(product_id: str) -> str:
    """Return the line type of a product_id: 'POST' -> 'postage', '85123A' -> 'product'."""
    return TYPE_OF_CODE.get(product_id.strip().upper(), PRODUCT)
