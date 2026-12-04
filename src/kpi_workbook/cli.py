"""Command line: kpi-workbook template | validate | build | reconcile."""

from __future__ import annotations

import argparse
import sys
import tempfile
from datetime import date
from pathlib import Path

from . import __version__, kpi_sql
from .cancellations import match_cancellations
from .clean import CleanResult, clean
from .reconcile import TOLERANCE, LibreOfficeNotFound, reconcile
from .reader import read_sheet
from .template import MAPPINGS, write_blank_template
from .workbook import NO_COST_DATA, build_workbook

EXIT_OK, EXIT_FILE_UNUSABLE, EXIT_ROWS_REJECTED = 0, 2, 3
EXIT_NOT_RECONCILED, EXIT_NO_LIBREOFFICE = 4, 5


def _load(args) -> CleanResult:
    return clean(read_sheet(args.input, mapping=args.mapping, sheet=args.sheet))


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


def _load_sql(args, result: CleanResult):
    """Load the accepted lines into SQLite with the stated period, if any.
    Returns None (after printing why) when the period cuts off lines."""
    try:
        return kpi_sql.load(result.accepted, args.period_start, args.period_end)
    except ValueError as exc:
        print(f"stopped: {exc}. Give a period that contains every order date.",
              file=sys.stderr)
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
    return EXIT_ROWS_REJECTED if result.rejected else EXIT_OK


def cmd_build(args) -> int:
    result = _load(args)
    _print_quality(result, args.max_messages)
    if not result.usable:
        print("not built: the file is missing required columns", file=sys.stderr)
        return EXIT_FILE_UNUSABLE
    con = _load_sql(args, result)
    if con is None:
        return EXIT_FILE_UNUSABLE
    months = kpi_sql.monthly(con)
    totals = kpi_sql.totals(con)
    path = build_workbook(result, months, args.output, Path(args.input).name,
                          kpi_sql.period(con))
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
    for t in kpi_sql.line_type_totals(con):
        print(f"  {t.line_type:<10} lines: {t.lines:>6,}  amount: {t.amount:>12,.2f}")
    print(match_cancellations(result.accepted).summary())
    print(f"wrote {path}")
    return EXIT_OK


def cmd_reconcile(args) -> int:
    result = _load(args)
    print(f"rows read: {result.rows_read}  accepted: {len(result.accepted)}  "
          f"rejected: {len(result.rejected)}")
    if not result.usable:
        print("not reconciled: the file is missing required columns", file=sys.stderr)
        return EXIT_FILE_UNUSABLE
    con = _load_sql(args, result)
    if con is None:
        return EXIT_FILE_UNUSABLE
    months, totals = kpi_sql.monthly(con), kpi_sql.totals(con)
    try:
        with tempfile.TemporaryDirectory(prefix="kpi_build_") as tmp:
            book = args.workbook or build_workbook(
                result, months, Path(tmp) / "kpi_workbook.xlsx", Path(args.input).name,
                kpi_sql.period(con))
            report = reconcile(book, months, totals, kpi_sql.line_type_totals(con))
    except LibreOfficeNotFound as exc:
        print(exc, file=sys.stderr)
        return EXIT_NO_LIBREOFFICE
    print(f"workbook: {args.workbook or '(built from the input)'}  "
          f"recalculated by LibreOffice in {report.recalc_seconds:.1f} s")
    print(f"KPI cells compared: {len(report.checks)}  matched: {report.matched}  "
          f"mismatched: {len(report.mismatches)}  (tolerance {TOLERANCE})")
    print(f"error cells (#REF!, #DIV/0!, #VALUE!, ...): {len(report.error_cells)}")
    for check in report.mismatches[:args.max_messages]:
        print("  mismatch " + check.message())
    for sheet, cell, err in report.error_cells[:args.max_messages]:
        print(f"  error {sheet}!{cell}: {err}")
    for problem in report.problems:
        print("  layout " + problem)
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
        if name in ("build", "reconcile"):
            p.add_argument("--period-start", type=date.fromisoformat, metavar="YYYY-MM-DD",
                           help="first day the file covers (default: first order date)")
            p.add_argument("--period-end", type=date.fromisoformat, metavar="YYYY-MM-DD",
                           help="last day the file covers (default: last order date)")
        if name == "build":
            p.add_argument("-o", "--output", default="kpi_workbook.xlsx")
        if name == "reconcile":
            p.add_argument("--workbook", help="workbook made by `build` from the same input "
                                              "(default: build one in a temporary folder)")
        p.set_defaults(func=func)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
