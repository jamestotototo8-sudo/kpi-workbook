"""Command line: kpi-workbook template | validate | build."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, kpi_sql
from .clean import CleanResult, clean
from .reader import read_sheet
from .template import MAPPINGS, write_blank_template
from .workbook import build_workbook

EXIT_OK, EXIT_FILE_UNUSABLE, EXIT_ROWS_REJECTED = 0, 2, 3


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


def cmd_template(args) -> int:
    path = write_blank_template(args.output)
    print(f"wrote {path}")
    return EXIT_OK


def cmd_validate(args) -> int:
    result = _load(args)
    _print_quality(result, args.max_messages)
    if not result.usable:
        return EXIT_FILE_UNUSABLE
    return EXIT_ROWS_REJECTED if result.rejected else EXIT_OK


def cmd_build(args) -> int:
    result = _load(args)
    _print_quality(result, args.max_messages)
    if not result.usable:
        print("not built: the file is missing required columns", file=sys.stderr)
        return EXIT_FILE_UNUSABLE
    con = kpi_sql.load(result.accepted)
    months = kpi_sql.monthly(con)
    totals = kpi_sql.totals(con)
    path = build_workbook(result, months, args.output, Path(args.input).name)
    aov = "n/a" if totals.aov is None else f"{totals.aov:,.2f}"
    print(f"months: {len(months)}  net revenue: {totals.net_revenue:,.2f}  "
          f"orders: {totals.orders:,}  AOV: {aov}")
    print(f"wrote {path}")
    return EXIT_OK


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
            ("build", cmd_build, "check a sales file and write the KPI workbook")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("input", help="sales file (.csv or .xlsx)")
        p.add_argument("--mapping", choices=sorted(MAPPINGS), default="template",
                       help="header names used by the file (default: template)")
        p.add_argument("--sheet", help="sheet name in an .xlsx (default: first sheet)")
        p.add_argument("--max-messages", type=int, default=20,
                       help="how many row problems to print (default 20)")
        if name == "build":
            p.add_argument("-o", "--output", default="kpi_workbook.xlsx")
        p.set_defaults(func=func)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
