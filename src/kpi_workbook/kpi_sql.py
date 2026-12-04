"""Monthly KPIs computed in SQLite from the accepted sales lines.

Definitions (also in docs/HOW_IT_WORKS.md):
- line amount     = quantity x unit price (negative for returns/cancellations)
- gross sales     = sum of amounts on lines with quantity > 0
- returns         = sum of amounts on lines with quantity < 0 (a negative number)
- net revenue     = gross sales + returns
- orders          = distinct order_ids with at least one positive line in the month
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

from .validate import SaleLine

SCHEMA = """
CREATE TABLE sales_lines (
    source_row   INTEGER PRIMARY KEY,
    order_id     TEXT NOT NULL,
    order_date   TEXT NOT NULL,          -- ISO 'YYYY-MM-DD HH:MM:SS'
    month        TEXT NOT NULL,          -- 'YYYY-MM'
    customer_id  TEXT,
    product_id   TEXT NOT NULL,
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
       COALESCE(SUM(CASE WHEN l.quantity > 0 THEN l.amount END), 0) AS gross_sales,
       COALESCE(SUM(CASE WHEN l.quantity < 0 THEN l.amount END), 0) AS returns,
       COALESCE(SUM(l.amount), 0)                                   AS net_revenue,
       COUNT(DISTINCT CASE WHEN l.quantity > 0 THEN l.order_id END) AS orders,
       COUNT(l.source_row)                                          AS lines
FROM month_spine s LEFT JOIN sales_lines l ON l.month = s.month
GROUP BY s.month;

CREATE VIEW monthly_kpis AS
SELECT month, gross_sales, returns, net_revenue, orders, lines,
       CASE WHEN orders > 0 THEN gross_sales / orders END AS aov,
       LAG(net_revenue) OVER (ORDER BY month)              AS prev_net_revenue,
       CASE WHEN LAG(net_revenue) OVER (ORDER BY month) > 0
            THEN net_revenue / LAG(net_revenue) OVER (ORDER BY month) - 1 END AS mom_growth
FROM monthly_base;

CREATE VIEW totals AS
SELECT SUM(gross_sales) AS gross_sales, SUM(returns) AS returns,
       SUM(net_revenue) AS net_revenue, SUM(orders) AS orders,
       CASE WHEN SUM(orders) > 0 THEN SUM(gross_sales) / SUM(orders) END AS aov
FROM monthly_base;
"""


@dataclass(frozen=True)
class MonthKpi:
    month: str
    gross_sales: float
    returns: float
    net_revenue: float
    orders: int
    lines: int
    aov: float | None
    mom_growth: float | None


@dataclass(frozen=True)
class Totals:
    gross_sales: float
    returns: float
    net_revenue: float
    orders: int
    aov: float | None


def load(lines: Iterable[SaleLine]) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA)
    con.executemany(
        "INSERT INTO sales_lines VALUES (?,?,?,?,?,?,?,?,?,?)",
        ((ln.row, ln.order_id, ln.order_date.strftime("%Y-%m-%d %H:%M:%S"),
          ln.order_date.strftime("%Y-%m"), ln.customer_id, ln.product_id, ln.quantity,
          ln.unit_price, ln.unit_cost, ln.amount) for ln in lines))
    con.commit()
    return con


def monthly(con: sqlite3.Connection) -> list[MonthKpi]:
    rows = con.execute(
        "SELECT month, gross_sales, returns, net_revenue, orders, lines, aov, mom_growth "
        "FROM monthly_kpis ORDER BY month").fetchall()
    return [MonthKpi(*r) for r in rows]


def totals(con: sqlite3.Connection) -> Totals:
    row = con.execute("SELECT gross_sales, returns, net_revenue, orders, aov FROM totals").fetchone()
    if row[0] is None:
        return Totals(0.0, 0.0, 0.0, 0, None)
    return Totals(*row)
