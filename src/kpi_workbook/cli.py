"""Command line: kpi-workbook template | validate | build | reconcile | evaluate-rules."""

from __future__ import annotations

import argparse
import sys
import tempfile
from datetime import date
from pathlib import Path

from . import __version__, kpi_sql, rule_eval
from .cancellations import match_cancellations
from .clean import CleanResult, clean
from .export import export_csv
from .expenses import ExpenseResult, clean_expenses, expense_source, read_expenses
from .reconcile import TOLERANCE, LibreOfficeNotFound, reconcile
from .reader import read_sheet
from .sheet_cells import NO_COST_DATA, cash_not_available
from .template import MAPPINGS, write_blank_template
from .workbook import build_workbook

EXIT_OK, EXIT_FILE_UNUSABLE, EXIT_ROWS_REJECTED = 0, 2, 3
EXIT_NOT_RECONCILED, EXIT_NO_LIBREOFFICE = 4, 5


def _load(args) -> CleanResult:
    return clean(read_sheet(args.input, mapping=args.mapping, sheet=args.sheet),
                 run_date=args.run_date, date_from=args.date_from)


def _print_quality(result: CleanResult, max_messages: int) -> None:
    print(f"rows read: {result.rows_read}  accepted: {len(result.accepted)}  "
          f"rejected: {len(result.rejected)}")
    for code, n in result.rejected_by_code().items():
        print(f"  rejected {code}: {n}")
    for code, n in result.warnings_by_code().items():
        print(f"  warning  {code}: {n}")
    for issue in result.file_issues:
        print(issue.message())
    shown = 0
    for rej in result.rejected:
        for issue in rej.issues:
            if issue.is_error and shown < max_messages:
                print(issue.message())
                shown += 1
    if len(result.rejected) > shown and not result.file_issues:
        print(f"... {len(result.rejected) - shown} more rejected rows; "
              f"see the Rejected Rows sheet after `build`.")


def _load_expenses(args, result: CleanResult) -> ExpenseResult | None:
    """Check the expense rows (from --expenses, or the Expenses sheet of an .xlsx
    sales file) against the data period; None when there are no expenses.
    Raises ValueError when a stated period cuts off sales lines."""
    source = expense_source(args.input, args.expenses)
    if source is None:
        return None
    period = kpi_sql.data_period(result.accepted, args.period_start, args.period_end)
    return clean_expenses(read_expenses(*source), period)


def _print_expense_quality(expenses: ExpenseResult | None, max_messages: int) -> None:
    if expenses is None:
        print("expenses: none given (an Expenses sheet or --expenses), so cash out and "
              "the balance are not available")
        return
    print(f"expense rows read: {expenses.rows_read}  accepted: {len(expenses.accepted)}  "
          f"rejected: {len(expenses.rejected)}")
    for code, n in expenses.rejected_by_code().items():
        print(f"  rejected {code}: {n}")
    for issue in expenses.file_issues:
        print(issue.message())
    if expenses.file_issues:
        return
    shown = [i for rej in expenses.rejected for i in rej.issues if i.is_error]
    for issue in shown[:max_messages]:
        print(issue.message())
    if len(shown) > max_messages:
        print(f"... {len(shown) - max_messages} more rejected expense rows; "
              f"see the Rejected Rows sheet after `build`.")


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def margin_summary(totals: kpi_sql.Totals) -> str:
    if totals.gross_margin is None:
        return f"gross margin: {NO_COST_DATA}"
    return (f"gross margin: {totals.gross_margin:,.2f}  margin %: {_pct(totals.margin_pct)}  "
            f"cost of goods: {totals.cost_of_goods:,.2f}  revenue with unit cost: "
            f"{totals.revenue_with_cost:,.2f}  cost coverage: {_pct(totals.cost_coverage)}")


def repeat_summary(totals: kpi_sql.Totals) -> str:
    return (f"customers: {totals.customers:,}  repeat customers: {totals.repeat_customers:,}  "
            f"repeat rate: {_pct(totals.repeat_rate)}  net revenue without customer ID: "
            f"{totals.revenue_no_customer:,.2f} ({_pct(totals.no_customer_share)})")


def cash_summary(totals: kpi_sql.Totals) -> str:
    has_exp = totals.cash_out is not None
    has_open = totals.stated_opening_balance is not None

    def show(name: str) -> str:
        reason = cash_not_available(name, has_exp, has_open)
        return reason if reason is not None else f"{getattr(totals, name):,.2f}"

    return (f"cash: opening balance {show('stated_opening_balance')}  cash in "
            f"{totals.cash_in:,.2f}  cash out {show('cash_out')}  net cash flow "
            f"{show('net_cash_flow')}  closing balance {show('closing_balance')}")


def period_summary(con, months: list[kpi_sql.MonthKpi]) -> list[str]:
    period = kpi_sql.period(con)
    if period is None:
        return []
    how = "stated" if period.stated else "first to last order date"
    partial = [f"{m.month} ({m.days_covered} of {m.days_in_month} days, net revenue "
               f"{m.net_revenue:,.2f})" for m in months if m.partial]
    lines = [f"period: {period.start} to {period.end} ({how})  partial months: "
             + (", ".join(partial) or "none")]
    latest = kpi_sql.latest_full_month(months)
    if latest is None:
        lines.append("latest full month: none, so no growth is shown")
    else:
        lines.append(f"latest full month: {latest.month} (net revenue "
                     f"{latest.net_revenue:,.2f})  month-over-month growth: "
                     f"{_pct(latest.mom_growth)}  year-over-year growth: "
                     f"{_pct(latest.yoy_growth)}")
    return lines


def _stopped(exc: ValueError) -> None:
    print(f"stopped: {exc}. Give a period that contains every order date.", file=sys.stderr)


def _load_sql(args, result: CleanResult, expenses: ExpenseResult | None = None):
    """Load the accepted lines and expenses into SQLite with the stated period
    and opening balance, if any. Returns None (after printing why) when the
    period cuts off lines."""
    try:
        return kpi_sql.load(result.accepted, args.period_start, args.period_end,
                            expenses.accepted if expenses is not None else None,
                            args.opening_balance)
    except ValueError as exc:
        _stopped(exc)
        return None


def cmd_template(args) -> int:
    path = write_blank_template(args.output)
    print(f"wrote {path}")
    return EXIT_OK


def cmd_validate(args) -> int:
    result = _load(args)
    _print_quality(result, args.max_messages)
    if not result.usable:
        return EXIT_FILE_UNUSABLE
    print(match_cancellations(result.accepted).summary())
    try:
        expenses = _load_expenses(args, result)
    except ValueError as exc:
        _stopped(exc)
        return EXIT_FILE_UNUSABLE
    _print_expense_quality(expenses, args.max_messages)
    rejected = result.rejected or (expenses is not None and expenses.rejected)
    return EXIT_ROWS_REJECTED if rejected else EXIT_OK


def cmd_build(args) -> int:
    result = _load(args)
    _print_quality(result, args.max_messages)
    if not result.usable:
        print("not built: the file is missing required columns", file=sys.stderr)
        return EXIT_FILE_UNUSABLE
    try:
        expenses = _load_expenses(args, result)
    except ValueError as exc:
        _stopped(exc)
        return EXIT_FILE_UNUSABLE
    _print_expense_quality(expenses, args.max_messages)
    con = _load_sql(args, result, expenses)
    if con is None:
        return EXIT_FILE_UNUSABLE
    months = kpi_sql.monthly(con)
    totals = kpi_sql.totals(con)
    path = build_workbook(result, months, args.output, Path(args.input).name,
                          kpi_sql.period(con), expenses, args.opening_balance)
    aov = "n/a" if totals.aov is None else f"{totals.aov:,.2f}"
    print(f"months: {len(months)}  net revenue: {totals.net_revenue:,.2f}  "
          f"orders: {totals.orders:,}  AOV: {aov}")
    print(f"  product revenue: {totals.product_revenue:,.2f}  postage: {totals.postage:,.2f}  "
          f"discounts: {totals.discounts:,.2f}  adjustments: {totals.adjustments:,.2f}")
    print(f"  not in revenue: fees {totals.fees_excluded:,.2f}  "
          f"test lines {totals.test_excluded:,.2f}")
    print("  " + margin_summary(totals))
    print("  " + repeat_summary(totals))
    for line in period_summary(con, months):
        print("  " + line)
    print("  " + cash_summary(totals))
    for t in kpi_sql.line_type_totals(con):
        print(f"  {t.line_type:<10} lines: {t.lines:>6,}  amount: {t.amount:>12,.2f}")
    print(match_cancellations(result.accepted).summary())
    print(f"wrote {path}")
    if args.export_csv:
        report = export_csv(args.export_csv, result, totals, months, kpi_sql.period(con),
                            expenses)
        for line in report.summary():
            print(line)
    return EXIT_OK


def cmd_reconcile(args) -> int:
    result = _load(args)
    print(f"rows read: {result.rows_read}  accepted: {len(result.accepted)}  "
          f"rejected: {len(result.rejected)}")
    if not result.usable:
        print("not reconciled: the file is missing required columns", file=sys.stderr)
        return EXIT_FILE_UNUSABLE
    try:
        expenses = _load_expenses(args, result)
    except ValueError as exc:
        _stopped(exc)
        return EXIT_FILE_UNUSABLE
    con = _load_sql(args, result, expenses)
    if con is None:
        return EXIT_FILE_UNUSABLE
    months, totals = kpi_sql.monthly(con), kpi_sql.totals(con)
    try:
        with tempfile.TemporaryDirectory(prefix="kpi_build_") as tmp:
            book = args.workbook or build_workbook(
                result, months, Path(tmp) / "kpi_workbook.xlsx", Path(args.input).name,
                kpi_sql.period(con), expenses, args.opening_balance)
            report = reconcile(book, months, totals, kpi_sql.line_type_totals(con))
    except LibreOfficeNotFound as exc:
        print(exc, file=sys.stderr)
        return EXIT_NO_LIBREOFFICE
    print(f"workbook: {args.workbook or '(built from the input)'}  "
          f"recalculated by LibreOffice in {report.recalc_seconds:.1f} s")
    print(f"KPI cells compared: {len(report.checks)}  matched: {report.matched}  "
          f"mismatched: {len(report.mismatches)}  (tolerance {TOLERANCE})")
    print(f"error cells (#REF!, #DIV/0!, #VALUE!, ...): {len(report.error_cells)}")
    print(f"Summary cells equal to the cell they copy: "
          f"{report.summary_checked - len(report.summary_mismatches)} of "
          f"{report.summary_checked}")
    for check in report.mismatches[:args.max_messages]:
        print("  mismatch " + check.message())
    for sheet, cell, err in report.error_cells[:args.max_messages]:
        print(f"  error {sheet}!{cell}: {err}")
    for problem in report.problems:
        print("  layout " + problem)
    for problem in report.summary_mismatches:
        print("  summary " + problem)
    return EXIT_OK if report.ok else EXIT_NOT_RECONCILED


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kpi-workbook",
        description="Turn a sales sheet into a checked monthly KPI workbook.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("template", help="write a blank sales template .xlsx")
    p.add_argument("output", nargs="?", default="sales_template.xlsx")
    p.set_defaults(func=cmd_template)

    for name, func, helptext in (
            ("validate", cmd_validate, "check a sales file and list problems"),
            ("build", cmd_build, "check a sales file and write the KPI workbook"),
            ("reconcile", cmd_reconcile,
             "recalculate the workbook in LibreOffice and compare every KPI with SQL")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("input", help="sales file (.csv or .xlsx)")
        p.add_argument("--mapping", choices=sorted(MAPPINGS), default="template",
                       help="header names used by the file (default: template)")
        p.add_argument("--sheet", help="sheet name in an .xlsx (default: first sheet)")
        p.add_argument("--max-messages", type=int, default=20,
                       help="how many row problems to print (default 20)")
        p.add_argument("--period-start", type=date.fromisoformat, metavar="YYYY-MM-DD",
                       help="first day the file covers (default: first order date)")
        p.add_argument("--period-end", type=date.fromisoformat, metavar="YYYY-MM-DD",
                       help="last day the file covers (default: last order date)")
        p.add_argument("--from", dest="date_from", type=date.fromisoformat,
                       metavar="YYYY-MM-DD",
                       help="reject sales lines dated before this day (E113)")
        p.add_argument("--run-date", type=date.fromisoformat, metavar="YYYY-MM-DD",
                       help="day the file is checked; sales lines dated after it are "
                            "rejected (E112) (default: today)")
        p.add_argument("--expenses", metavar="FILE",
                       help="expense file (.csv or .xlsx) with date, category, amount "
                            "(default: the Expenses sheet of an .xlsx input, if any)")
        if name in ("build", "reconcile"):
            p.add_argument("--opening-balance", type=float, metavar="AMOUNT",
                           help="cash at the start of the period; without it the "
                                "balance is not available")
        if name == "build":
            p.add_argument("-o", "--output", default="kpi_workbook.xlsx")
            p.add_argument("--export-csv", metavar="DIR",
                           help="also write clean_data.csv, rejected_rows.csv and "
                                "summary.csv to DIR; text that a spreadsheet would read "
                                "as a formula gets an apostrophe in front")
        if name == "reconcile":
            p.add_argument("--workbook", help="workbook made by `build` from the same input "
                                              "(default: build one in a temporary folder)")
        p.set_defaults(func=func)

    p = sub.add_parser("evaluate-rules",
                       help="run the unusual-month rules on the Census retail series and "
                            "report flags per 100 months, seasonal flags and the 2020 shock")
    rule_eval.add_arguments(p)
    p.set_defaults(func=rule_eval.run)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
