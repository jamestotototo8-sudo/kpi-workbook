"""What every sheet writer shares: the 'not available' texts, number formats,
header style, the Dashboard cells other sheets read, and put_text, which keeps
input text from ever running as a formula."""

from __future__ import annotations

from openpyxl.cell.cell import Cell
from openpyxl.styles import Font, PatternFill

NOT_AVAILABLE = "n/a"
NO_COST_DATA = "not available: no cost data"
HEADER_FONT = Font(bold=True, color="FFFFFF")
HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
MONEY = "#,##0.00"
PERCENT = "0.0%"
NO_EXPENSE_DATA = "not available: no expense data"
NO_OPENING_BALANCE = "not available: no opening balance"
NO_EXPENSES_OR_OPENING = "not available: no expense data or opening balance"
CASH_FIELDS = ("cash_out", "net_cash_flow", "opening_balance", "closing_balance",
               "stated_opening_balance")
# Dashboard: KPIs in rows 5-28, period 29-30, cash 31-35, data quality from row 38
QUALITY_ROW = 38
# Dashboard cells the Monthly formulas read
PERIOD_START, PERIOD_END = "Dashboard!$B$29", "Dashboard!$B$30"
OPENING_BALANCE = "Dashboard!$B$31"


def cash_not_available(name: str, has_expenses: bool, has_opening: bool) -> str | None:
    """The text a cash cell holds when it cannot be calculated, or None when it can.

    Cash out and net cash flow need expenses; the stated opening balance needs
    --opening-balance; the monthly opening and closing balances need both."""
    if name in ("cash_out", "net_cash_flow"):
        return None if has_expenses else NO_EXPENSE_DATA
    if name == "stated_opening_balance":
        return None if has_opening else NO_OPENING_BALANCE
    if name in ("opening_balance", "closing_balance"):
        if not has_expenses and not has_opening:
            return NO_EXPENSES_OR_OPENING
        if not has_expenses:
            return NO_EXPENSE_DATA
        return None if has_opening else NO_OPENING_BALANCE
    raise ValueError(f"{name} is not a cash field")


def put_text(cell: Cell, value: str) -> None:
    """Store a value as plain text even if it starts with =, +, - or @."""
    cell.value = value
    cell.data_type = "s"


def write_header(ws, headers: list[str]) -> None:
    ws.append(headers)
    for cell in ws[1]:
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
    ws.freeze_panes = "A2"
