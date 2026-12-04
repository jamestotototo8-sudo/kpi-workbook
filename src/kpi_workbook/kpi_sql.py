"""Monthly KPIs computed in SQLite from the accepted sales lines.

Each line has a line type (line_types.py): product, postage, discount,
adjustment, fee or test. Definitions (also in docs/HOW_IT_WORKS.md):
- line amount     = quantity x unit price (negative for returns/cancellations)
- gross sales     = sum of amounts on product lines with quantity > 0
- returns         = sum of amounts on product lines with quantity < 0 (negative)
- product revenue = gross sales + returns
- postage, discounts, adjustments = sum of amounts on lines of that type
- net revenue     = product revenue + postage + discounts + adjustments
- fees, test lines = sum of amounts on those lines; shown, but NOT in revenue
- orders          = distinct order_ids with at least one product line with
                    quantity > 0 in the month
- average order value (AOV) = gross sales / orders; not available when orders = 0
- month-over-month growth = net revenue / previous month's net revenue - 1;
  not available when the previous month's net revenue is zero or negative

Every calendar month between the first and last order appears, with zeros for
months that have no lines, so growth is always measured against the month
actually before it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Iterable

from .line_types import LINE_TYPES
from .validate import SaleLine

SCHEMA = """
-- filled from line_types.LINE_TYPES when the database is loaded
CREATE TABLE line_type_names (
    line_type    TEXT PRIMARY KEY,
    position     INTEGER NOT NULL,
    in_revenue   INTEGER NOT NULL
);

CREATE TABLE sales_lines (
    source_row   INTEGER PRIMARY KEY,
    order_id     TEXT NOT NULL,
    order_date   TEXT NOT NULL,          -- ISO 'YYYY-MM-DD HH:MM:SS'
    month        TEXT NOT NULL,          -- 'YYYY-MM'
    customer_id  TEXT,
    product_id   TEXT NOT NULL,
    line_type    TEXT NOT NULL REFERENCES line_type_names (line_type),
    quantity     INTEGER NOT NULL CHECK (quantity <> 0),
    unit_price   REAL NOT NULL CHECK (unit_price > 0),
    unit_cost    REAL,
    amount       REAL NOT NULL
);

CREATE VIEW month_spine AS
WITH RECURSIVE months(month) AS (
    SELECT MIN(month) FROM sales_lines
    UNION ALL
    SELECT strftime('%Y-%m', date(month || '-01', '+1 month')) FROM months
    WHERE month < (SELECT MAX(month) FROM sales_lines)
)
SELECT month FROM months WHERE month IS NOT NULL;

CREATE VIEW monthly_base AS
SELECT s.month,
       COALESCE(SUM(CASE WHEN l.line_type = 'product' AND l.quantity > 0
                         THEN l.amount END), 0)                         AS gross_sales,
       COALESCE(SUM(CASE WHEN l.line_type = 'product' AND l.quantity < 0
                         THEN l.amount END), 0)                         AS returns,
       COALESCE(SUM(CASE WHEN l.line_type = 'product' THEN l.amount END), 0)
                                                                        AS product_revenue,
       COALESCE(SUM(CASE WHEN l.line_type = 'postage' THEN l.amount END), 0) AS postage,
       COALESCE(SUM(CASE WHEN l.line_type = 'discount' THEN l.amount END), 0) AS discounts,
       COALESCE(SUM(CASE WHEN l.line_type = 'adjustment' THEN l.amount END), 0)
                                                                        AS adjustments,
       COALESCE(SUM(CASE WHEN l.line_type IN
                             (SELECT line_type FROM line_type_names WHERE in_revenue = 1)
                         THEN l.amount END), 0)                         AS net_revenue,
       COUNT(DISTINCT CASE WHEN l.line_type = 'product' AND l.quantity > 0
                           THEN l.order_id END)                         AS orders,
       COALESCE(SUM(CASE WHEN l.line_type = 'fee' THEN l.amount END), 0) AS fees_excluded,
       COALESCE(SUM(CASE WHEN l.line_type = 'test' THEN l.amount END), 0) AS test_excluded,
       COUNT(l.source_row)                                              AS lines
FROM month_spine s LEFT JOIN sales_lines l ON l.month = s.month
GROUP BY s.month;

CREATE VIEW monthly_kpis AS
SELECT month, gross_sales, returns, product_revenue, postage, discounts, adjustments,
       net_revenue, orders, lines,
       CASE WHEN orders > 0 THEN gross_sales / orders END AS aov,
       LAG(net_revenue) OVER (ORDER BY month)              AS prev_net_revenue,
       CASE WHEN LAG(net_revenue) OVER (ORDER BY month) > 0
            THEN net_revenue / LAG(net_revenue) OVER (ORDER BY month) - 1 END AS mom_growth,
       fees_excluded, test_excluded
FROM monthly_base;

CREATE VIEW totals AS
SELECT SUM(gross_sales) AS gross_sales, SUM(returns) AS returns,
       SUM(product_revenue) AS product_revenue, SUM(postage) AS postage,
       SUM(discounts) AS discounts, SUM(adjustments) AS adjustments,
       SUM(net_revenue) AS net_revenue, SUM(orders) AS orders,
       CASE WHEN SUM(orders) > 0 THEN SUM(gross_sales) / SUM(orders) END AS aov,
       SUM(fees_excluded) AS fees_excluded, SUM(test_excluded) AS test_excluded
FROM monthly_base;

-- one row per line type, including types with no lines
CREATE VIEW line_type_totals AS
SELECT n.line_type, COUNT(l.source_row) AS lines, COALESCE(SUM(l.amount), 0) AS amount
FROM line_type_names n LEFT JOIN sales_lines l ON l.line_type = n.line_type
GROUP BY n.line_type, n.position
ORDER BY n.position;
"""


@dataclass(frozen=True)
class MonthKpi:
    month: str
    gross_sales: float
    returns: float
    product_revenue: float
    postage: float
    discounts: float
    adjustments: float
    net_revenue: float
    orders: int
    lines: int
    aov: float | None
    mom_growth: float | None
    fees_excluded: float
    test_excluded: float


@dataclass(frozen=True)
class Totals:
    gross_sales: float
    returns: float
    product_revenue: float
    postage: float
    discounts: float
    adjustments: float
    net_revenue: float
    orders: int
    aov: float | None
    fees_excluded: float
    test_excluded: float


@dataclass(frozen=True)
class LineTypeTotal:
    line_type: str
    lines: int
    amount: float


def load(lines: Iterable[SaleLine]) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO line_type_names VALUES (?,?,?)",
                    ((t.name, i, int(t.in_revenue)) for i, t in enumerate(LINE_TYPES, 1)))
    con.executemany(
        "INSERT INTO sales_lines VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        ((ln.row, ln.order_id, ln.order_date.strftime("%Y-%m-%d %H:%M:%S"),
          ln.order_date.strftime("%Y-%m"), ln.customer_id, ln.product_id, ln.line_type,
          ln.quantity,
          ln.unit_price, ln.unit_cost, ln.amount) for ln in lines))
    con.commit()
    return con


MONTH_FIELDS = ("month, gross_sales, returns, product_revenue, postage, discounts, "
                "adjustments, net_revenue, orders, lines, aov, mom_growth, fees_excluded, "
                "test_excluded")
TOTAL_FIELDS = ("gross_sales, returns, product_revenue, postage, discounts, adjustments, "
                "net_revenue, orders, aov, fees_excluded, test_excluded")


def monthly(con: sqlite3.Connection) -> list[MonthKpi]:
    rows = con.execute(f"SELECT {MONTH_FIELDS} FROM monthly_kpis ORDER BY month").fetchall()
    return [MonthKpi(*r) for r in rows]


def totals(con: sqlite3.Connection) -> Totals:
    row = con.execute(f"SELECT {TOTAL_FIELDS} FROM totals").fetchone()
    if row[0] is None:
        return Totals(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, None, 0.0, 0.0)
    return Totals(*row)


def line_type_totals(con: sqlite3.Connection) -> list[LineTypeTotal]:
    rows = con.execute("SELECT line_type, lines, amount FROM line_type_totals").fetchall()
    return [LineTypeTotal(*r) for r in rows]
