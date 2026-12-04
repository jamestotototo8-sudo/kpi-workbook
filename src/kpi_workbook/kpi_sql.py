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
  not available when the previous month's net revenue is zero or negative,
  or when either month is partial (see below)
- year-over-year growth = net revenue / net revenue of the same month one year
  earlier - 1; not available when the file has no month 12 months earlier,
  when that month's net revenue is zero or negative, or when either month is
  partial

Partial months: the data period runs from the first to the last order date in
the file, unless the user states it (period_start, period_end). A month is
partial when the period covers fewer of its days than the month has: only the
first and the last month can be. The UCI file ends on 2011-12-09, so its
December holds 9 of 31 days; compared with a whole November it would look like
a collapse. Partial months are shown and labelled but never used in growth.

Gross margin uses product lines that carry a unit cost; it is never estimated
for lines without one:
- revenue with cost = sum of amounts on product lines with a unit cost
- cost of goods   = sum of quantity x unit cost on those lines (a return, with
                    negative quantity, takes its cost back out)
- gross margin    = revenue with cost - cost of goods
- margin %        = gross margin / revenue with cost; not available when
                    revenue with cost is zero or negative
- cost coverage   = gross sales on product lines with a unit cost / gross sales;
                    the share of sales the margin speaks for. Not available
                    when gross sales are zero.
When no product line in the file has a unit cost, all five are not available
(NULL): there is no cost data, and a margin of 100% would be false.

Repeat customers count only lines with a customer_id; the revenue without one
is stated beside them, because a repeat rate says nothing about it:
- customers       = distinct customer_ids with at least one sold product line
                    (quantity > 0) in the month; a customer who only returned
                    goods is not counted
- repeat customers = those customers who also bought in an earlier month of
                    the file
- repeat rate     = repeat customers / customers; not available in the first
                    month of the file (there is no earlier month to look in)
                    and in a month without customers
- net revenue without customer ID = net revenue on lines with no customer_id
- share without customer ID = that / net revenue; not available when net
                    revenue is zero or negative
Overall: customers = distinct customer_ids with a sale anywhere in the file,
repeat customers = those who bought in two or more different months.

Cash view: a simple month-by-month cash picture, not accounting. Sales are
taken as paid in the month of the order (no credit terms are known), and
expenses come from the optional Expenses sheet:
- cash in         = net revenue of the month (refunds of returns lower it; fee
                    and test lines are not counted: list real fees as expenses)
- cash out        = sum of expense amounts dated in the month; not available
                    when the file has no expense data
- net cash flow   = cash in - cash out
- opening balance = the stated --opening-balance for the first month, then the
                    closing balance of the month before
- closing balance = opening balance + net cash flow
Without expense data, cash out, net cash flow and both balances are not
available (NULL); without an opening balance, the two balances are not
available. Cash in is always shown.

Every calendar month of the data period appears, with zeros for months that
have no lines, so growth is always measured against the month actually before
it (and the month 12 rows up is the same month one year earlier).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Iterable

from .line_types import LINE_TYPES
from .validate import ExpenseLine, SaleLine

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

CREATE TABLE expense_lines (
    source_row   INTEGER PRIMARY KEY,    -- row on the Expenses sheet
    expense_date TEXT NOT NULL,          -- 'YYYY-MM-DD'
    month        TEXT NOT NULL,          -- 'YYYY-MM'
    category     TEXT NOT NULL,
    amount       REAL NOT NULL CHECK (amount > 0)
);

-- exactly one row: whether expenses were supplied, and the stated opening balance
CREATE TABLE cash_inputs (
    has_expenses    INTEGER NOT NULL,
    opening_balance REAL                 -- NULL when not stated
);

-- the data period: one row, or none when there are no lines and no stated period
CREATE TABLE period (
    start_date   TEXT NOT NULL,          -- 'YYYY-MM-DD', first day with data
    end_date     TEXT NOT NULL,          -- 'YYYY-MM-DD', last day with data
    stated       INTEGER NOT NULL,       -- 1 when given by the user, 0 when from the data
    CHECK (start_date <= end_date)
);

CREATE VIEW month_spine AS
WITH RECURSIVE months(month) AS (
    SELECT strftime('%Y-%m', start_date) FROM period
    UNION ALL
    SELECT strftime('%Y-%m', date(month || '-01', '+1 month')) FROM months
    WHERE month < (SELECT strftime('%Y-%m', end_date) FROM period)
)
SELECT month FROM months WHERE month IS NOT NULL;

-- how many days of each month the data period covers
CREATE VIEW monthly_coverage AS
SELECT month, days_in_month, days_covered,
       CASE WHEN days_covered < days_in_month THEN 'partial' ELSE 'full' END AS month_status
FROM (
    SELECT s.month,
           CAST(strftime('%d', date(s.month || '-01', '+1 month', '-1 day')) AS INTEGER)
                                                                        AS days_in_month,
           CAST(julianday(MIN(date(s.month || '-01', '+1 month', '-1 day'), p.end_date))
                - julianday(MAX(s.month || '-01', p.start_date)) AS INTEGER) + 1
                                                                        AS days_covered
    FROM month_spine s CROSS JOIN period p
);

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
       COUNT(l.source_row)                                              AS lines,
       COALESCE(SUM(CASE WHEN l.line_type = 'product' AND l.unit_cost IS NOT NULL
                         THEN l.amount END), 0)                         AS revenue_with_cost,
       COALESCE(SUM(CASE WHEN l.line_type = 'product' AND l.unit_cost IS NOT NULL
                          AND l.quantity > 0 THEN l.amount END), 0)     AS sales_with_cost,
       COALESCE(SUM(CASE WHEN l.line_type = 'product' AND l.unit_cost IS NOT NULL
                         THEN l.quantity * l.unit_cost END), 0)         AS cost_of_goods,
       COALESCE(SUM(CASE WHEN l.customer_id IS NULL AND l.line_type IN
                             (SELECT line_type FROM line_type_names WHERE in_revenue = 1)
                         THEN l.amount END), 0)                         AS revenue_no_customer
FROM month_spine s LEFT JOIN sales_lines l ON l.month = s.month
GROUP BY s.month;

-- growth compares two whole months only: n/a when either month is partial
CREATE VIEW monthly_kpis AS
SELECT b.month, b.gross_sales, b.returns, b.product_revenue, b.postage, b.discounts,
       b.adjustments, b.net_revenue, b.orders, b.lines,
       CASE WHEN b.orders > 0 THEN b.gross_sales / b.orders END AS aov,
       CASE WHEN c.month_status = 'full'
             AND LAG(c.month_status) OVER w = 'full'
             AND LAG(b.net_revenue) OVER w > 0
            THEN b.net_revenue / LAG(b.net_revenue) OVER w - 1 END     AS mom_growth,
       b.fees_excluded, b.test_excluded,
       -- the spine has every month, so 12 rows back is the same month last year
       CASE WHEN c.month_status = 'full'
             AND LAG(c.month_status, 12) OVER w = 'full'
             AND LAG(b.net_revenue, 12) OVER w > 0
            THEN b.net_revenue / LAG(b.net_revenue, 12) OVER w - 1 END AS yoy_growth,
       c.days_in_month, c.days_covered, c.month_status
FROM monthly_base b JOIN monthly_coverage c ON c.month = b.month
WINDOW w AS (ORDER BY b.month);

-- 1 when at least one product line has a unit cost, else 0
CREATE VIEW cost_data AS
SELECT EXISTS (SELECT 1 FROM sales_lines
               WHERE line_type = 'product' AND unit_cost IS NOT NULL) AS has_cost;

-- margin per month; every column NULL (not available) when there is no cost data
CREATE VIEW monthly_margin AS
SELECT b.month,
       CASE WHEN c.has_cost THEN b.revenue_with_cost END                AS revenue_with_cost,
       CASE WHEN c.has_cost THEN b.cost_of_goods END                    AS cost_of_goods,
       CASE WHEN c.has_cost THEN b.revenue_with_cost - b.cost_of_goods END AS gross_margin,
       CASE WHEN c.has_cost AND b.revenue_with_cost > 0
            THEN (b.revenue_with_cost - b.cost_of_goods) / b.revenue_with_cost END
                                                                        AS margin_pct,
       CASE WHEN c.has_cost AND b.gross_sales > 0
            THEN b.sales_with_cost / b.gross_sales END                  AS cost_coverage
FROM monthly_base b CROSS JOIN cost_data c;

CREATE VIEW totals_margin AS
SELECT CASE WHEN c.has_cost THEN SUM(b.revenue_with_cost) END          AS revenue_with_cost,
       CASE WHEN c.has_cost THEN SUM(b.cost_of_goods) END              AS cost_of_goods,
       CASE WHEN c.has_cost THEN SUM(b.revenue_with_cost) - SUM(b.cost_of_goods) END
                                                                        AS gross_margin,
       CASE WHEN c.has_cost AND SUM(b.revenue_with_cost) > 0
            THEN (SUM(b.revenue_with_cost) - SUM(b.cost_of_goods)) / SUM(b.revenue_with_cost)
       END                                                              AS margin_pct,
       CASE WHEN c.has_cost AND SUM(b.gross_sales) > 0
            THEN SUM(b.sales_with_cost) / SUM(b.gross_sales) END        AS cost_coverage
FROM monthly_base b CROSS JOIN cost_data c;

-- one row per customer and month with at least one sold product line
CREATE VIEW customer_months AS
SELECT DISTINCT customer_id, month FROM sales_lines
WHERE line_type = 'product' AND quantity > 0 AND customer_id IS NOT NULL;

CREATE VIEW customer_span AS
SELECT customer_id, MIN(month) AS first_month, MAX(month) AS last_month
FROM customer_months GROUP BY customer_id;

CREATE VIEW monthly_customers AS
SELECT s.month,
       COUNT(c.customer_id)                                             AS customers,
       COUNT(CASE WHEN f.first_month < s.month THEN 1 END)              AS repeat_customers
FROM month_spine s
LEFT JOIN customer_months c ON c.month = s.month
LEFT JOIN customer_span f ON f.customer_id = c.customer_id
GROUP BY s.month;

CREATE VIEW monthly_repeat AS
SELECT c.month, c.customers, c.repeat_customers,
       CASE WHEN c.month > (SELECT MIN(month) FROM month_spine) AND c.customers > 0
            THEN CAST(c.repeat_customers AS REAL) / c.customers END     AS repeat_rate,
       b.revenue_no_customer,
       CASE WHEN b.net_revenue > 0 THEN b.revenue_no_customer / b.net_revenue END
                                                                        AS no_customer_share
FROM monthly_customers c JOIN monthly_base b ON b.month = c.month;

CREATE VIEW totals_repeat AS
SELECT (SELECT COUNT(*) FROM customer_span)                             AS customers,
       (SELECT COUNT(*) FROM customer_span WHERE last_month > first_month)
                                                                        AS repeat_customers,
       (SELECT CASE WHEN COUNT(*) > 0
                    THEN CAST(SUM(last_month > first_month) AS REAL) / COUNT(*) END
        FROM customer_span)                                             AS repeat_rate,
       (SELECT COALESCE(SUM(revenue_no_customer), 0) FROM monthly_base) AS revenue_no_customer,
       (SELECT CASE WHEN SUM(net_revenue) > 0
                    THEN SUM(revenue_no_customer) / SUM(net_revenue) END
        FROM monthly_base)                                              AS no_customer_share;

CREATE VIEW totals AS
SELECT SUM(gross_sales) AS gross_sales, SUM(returns) AS returns,
       SUM(product_revenue) AS product_revenue, SUM(postage) AS postage,
       SUM(discounts) AS discounts, SUM(adjustments) AS adjustments,
       SUM(net_revenue) AS net_revenue, SUM(orders) AS orders,
       CASE WHEN SUM(orders) > 0 THEN SUM(gross_sales) / SUM(orders) END AS aov,
       SUM(fees_excluded) AS fees_excluded, SUM(test_excluded) AS test_excluded
FROM monthly_base;

CREATE VIEW monthly_cash_flow AS
SELECT b.month,
       b.net_revenue                                                    AS cash_in,
       CASE WHEN i.has_expenses
            THEN COALESCE((SELECT SUM(e.amount) FROM expense_lines e
                           WHERE e.month = b.month), 0) END             AS cash_out,
       i.has_expenses, i.opening_balance
FROM monthly_base b CROSS JOIN cash_inputs i;

-- balances need both the expenses and the opening balance
CREATE VIEW monthly_cash AS
SELECT month, cash_in, cash_out, cash_in - cash_out AS net_cash_flow,
       CASE WHEN has_expenses AND opening_balance IS NOT NULL
            THEN opening_balance + COALESCE(SUM(cash_in - cash_out) OVER (
                     ORDER BY month ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0)
       END                                                              AS opening_balance,
       CASE WHEN has_expenses AND opening_balance IS NOT NULL
            THEN opening_balance + SUM(cash_in - cash_out) OVER (
                     ORDER BY month ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
       END                                                              AS closing_balance
FROM monthly_cash_flow;

CREATE VIEW totals_cash AS
SELECT (SELECT COALESCE(SUM(cash_in), 0) FROM monthly_cash)             AS cash_in,
       (SELECT CASE WHEN has_expenses THEN
                   (SELECT COALESCE(SUM(amount), 0) FROM expense_lines) END
        FROM cash_inputs)                                               AS cash_out,
       (SELECT opening_balance FROM cash_inputs)                        AS stated_opening_balance,
       (SELECT closing_balance FROM monthly_cash ORDER BY month DESC LIMIT 1)
                                                                        AS closing_balance;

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
    # gross margin: None means not available (see the module notes)
    revenue_with_cost: float | None = None
    cost_of_goods: float | None = None
    gross_margin: float | None = None
    margin_pct: float | None = None
    cost_coverage: float | None = None
    # repeat customers; None means not available (see the module notes)
    customers: int = 0
    repeat_customers: int = 0
    repeat_rate: float | None = None
    revenue_no_customer: float = 0.0
    no_customer_share: float | None = None
    # year-over-year growth and partial months (see the module notes)
    yoy_growth: float | None = None
    days_in_month: int = 0
    days_covered: int = 0
    month_status: str = "full"
    # cash view; None means not available (see the module notes)
    cash_in: float = 0.0
    cash_out: float | None = None
    net_cash_flow: float | None = None
    opening_balance: float | None = None
    closing_balance: float | None = None

    @property
    def partial(self) -> bool:
        return self.month_status == "partial"


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    stated: bool  # True when given by the user, False when taken from the data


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
    revenue_with_cost: float | None = None
    cost_of_goods: float | None = None
    gross_margin: float | None = None
    margin_pct: float | None = None
    cost_coverage: float | None = None
    customers: int = 0
    repeat_customers: int = 0
    repeat_rate: float | None = None
    revenue_no_customer: float = 0.0
    no_customer_share: float | None = None
    cash_in: float = 0.0
    cash_out: float | None = None
    stated_opening_balance: float | None = None
    closing_balance: float | None = None

    @property
    def net_cash_flow(self) -> float | None:
        return None if self.cash_out is None else self.cash_in - self.cash_out


@dataclass(frozen=True)
class LineTypeTotal:
    line_type: str
    lines: int
    amount: float


def data_period(lines: Iterable[SaleLine], start: date | None = None,
                end: date | None = None) -> Period | None:
    """The period the data covers: from the first to the last order date, or as
    stated. A stated date must not cut off any line. None when there are no
    lines and nothing is stated."""
    days = [ln.order_date.date() for ln in lines]
    first, last = (min(days), max(days)) if days else (None, None)
    if start is not None and first is not None and first < start:
        raise ValueError(f"period start {start} is after the first order date {first}")
    if end is not None and last is not None and last > end:
        raise ValueError(f"period end {end} is before the last order date {last}")
    start, end, stated = start or first, end or last, start is not None or end is not None
    if start is None or end is None:
        return None
    if start > end:
        raise ValueError(f"period start {start} is after period end {end}")
    return Period(start, end, stated)


def load(lines: Iterable[SaleLine], period_start: date | None = None,
         period_end: date | None = None, expenses: Iterable[ExpenseLine] | None = None,
         opening_balance: float | None = None) -> sqlite3.Connection:
    """`expenses` None or empty means no expense data; `opening_balance` None
    means not stated. Expenses must lie in the data period (expenses.py checks)."""
    lines = list(lines)
    expenses = list(expenses or [])
    period = data_period(lines, period_start, period_end)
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
    con.executemany("INSERT INTO expense_lines VALUES (?,?,?,?,?)",
                    ((e.row, e.expense_date.isoformat(), e.month, e.category, e.amount)
                     for e in expenses))
    con.execute("INSERT INTO cash_inputs VALUES (?,?)", (int(bool(expenses)), opening_balance))
    if period is not None:
        con.execute("INSERT INTO period VALUES (?,?,?)",
                    (period.start.isoformat(), period.end.isoformat(), int(period.stated)))
    con.commit()
    return con


def period(con: sqlite3.Connection) -> Period | None:
    row = con.execute("SELECT start_date, end_date, stated FROM period").fetchone()
    if row is None:
        return None
    return Period(date.fromisoformat(row[0]), date.fromisoformat(row[1]), bool(row[2]))


MARGIN_FIELDS = "revenue_with_cost, cost_of_goods, gross_margin, margin_pct, cost_coverage"
REPEAT_FIELDS = ("r.customers, r.repeat_customers, r.repeat_rate, r.revenue_no_customer, "
                 "r.no_customer_share")
CASH_FIELDS = ("c.cash_in, c.cash_out, c.net_cash_flow, c.opening_balance, "
               "c.closing_balance")
MONTH_FIELDS = ("k.month, k.gross_sales, k.returns, k.product_revenue, k.postage, "
                "k.discounts, k.adjustments, k.net_revenue, k.orders, k.lines, k.aov, "
                "k.mom_growth, k.fees_excluded, k.test_excluded, " + MARGIN_FIELDS + ", "
                + REPEAT_FIELDS + ", k.yoy_growth, k.days_in_month, k.days_covered, "
                "k.month_status, " + CASH_FIELDS)
TOTAL_FIELDS = ("t.gross_sales, t.returns, t.product_revenue, t.postage, t.discounts, "
                "t.adjustments, t.net_revenue, t.orders, t.aov, t.fees_excluded, "
                "t.test_excluded, " + MARGIN_FIELDS + ", " + REPEAT_FIELDS + ", c.cash_in, c.cash_out, "
                "c.stated_opening_balance, c.closing_balance")


def monthly(con: sqlite3.Connection) -> list[MonthKpi]:
    rows = con.execute(f"SELECT {MONTH_FIELDS} FROM monthly_kpis k "
                       "JOIN monthly_margin USING (month) "
                       "JOIN monthly_repeat r ON r.month = k.month "
                       "JOIN monthly_cash c ON c.month = k.month "
                       "ORDER BY k.month").fetchall()
    return [MonthKpi(*r) for r in rows]


def totals(con: sqlite3.Connection) -> Totals:
    row = con.execute(f"SELECT {TOTAL_FIELDS} FROM totals t CROSS JOIN totals_margin "
                      "CROSS JOIN totals_repeat r CROSS JOIN totals_cash c").fetchone()
    if row[0] is None:
        return Totals(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, None, 0.0, 0.0,
                      stated_opening_balance=row[-2])
    return Totals(*row)


def latest_full_month(months: list[MonthKpi]) -> MonthKpi | None:
    """The last month that is not partial; None when every month is partial."""
    full = [m for m in months if not m.partial]
    return full[-1] if full else None


def has_cost_data(con: sqlite3.Connection) -> bool:
    """True when at least one product line has a unit cost."""
    return bool(con.execute("SELECT has_cost FROM cost_data").fetchone()[0])


def has_expense_data(con: sqlite3.Connection) -> bool:
    """True when at least one expense row was supplied and accepted."""
    return bool(con.execute("SELECT has_expenses FROM cash_inputs").fetchone()[0])


def line_type_totals(con: sqlite3.Connection) -> list[LineTypeTotal]:
    rows = con.execute("SELECT line_type, lines, amount FROM line_type_totals").fetchall()
    return [LineTypeTotal(*r) for r in rows]
