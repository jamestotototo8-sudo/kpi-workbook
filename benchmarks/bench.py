"""Measure the build pipeline on the committed real extract or on named sheets.

Runs read -> clean -> SQL KPIs -> workbook several times and reports the median
time of each stage, lines per second, and the data-quality counts. Results are
written to benchmarks/results.json and printed as a Markdown table.

    python benchmarks/bench.py [--repeats 5] [--input FILE --mapping uci]

With one or more --sheet options each sheet of an .xlsx is measured on its own
and the report holds one entry per sheet, for example the full UCI file:

    python benchmarks/bench.py --input data/raw/online_retail_II.xlsx \
        --sheet "Year 2009-2010" --sheet "Year 2010-2011" --repeats 3 \
        --output benchmarks/results_full_uci.json
"""

from __future__ import annotations

import argparse
import json
import platform
import resource
import statistics
import sys
import tempfile
import time
from pathlib import Path

from kpi_workbook import __version__, kpi_sql
from kpi_workbook.clean import clean
from kpi_workbook.reader import read_sheet
from kpi_workbook.workbook import build_workbook

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "data" / "sample" / "online_retail_ii_sample.csv"


STAGES = {"read": "read", "validate_clean": "validate and clean", "sql_kpis": "SQL KPIs",
          "workbook": "write workbook", "total": "total"}


def run_once(path: Path, mapping: str, out_dir: Path,
             sheet_name: str | None = None) -> tuple[dict, dict]:
    t0 = time.perf_counter()
    sheet = read_sheet(path, mapping=mapping, sheet=sheet_name)
    t1 = time.perf_counter()
    result = clean(sheet)
    t2 = time.perf_counter()
    con = kpi_sql.load(result.accepted)
    months = kpi_sql.monthly(con)
    totals = kpi_sql.totals(con)
    t3 = time.perf_counter()
    build_workbook(result, months, out_dir / "bench.xlsx", path.name)
    t4 = time.perf_counter()
    times = {"read": t1 - t0, "validate_clean": t2 - t1, "sql_kpis": t3 - t2,
             "workbook": t4 - t3, "total": t4 - t0}
    facts = {"rows_read": result.rows_read, "accepted": len(result.accepted),
             "rejected": len(result.rejected), "rejected_by_code": result.rejected_by_code(),
             "warnings_by_code": result.warnings_by_code(), "months": len(months),
             "net_revenue": round(totals.net_revenue, 2),
             "product_revenue": round(totals.product_revenue, 2),
             "postage": round(totals.postage, 2), "discounts": round(totals.discounts, 2),
             "adjustments": round(totals.adjustments, 2),
             "fees_excluded": round(totals.fees_excluded, 2),
             "test_excluded": round(totals.test_excluded, 2), "orders": totals.orders,
             "aov": None if totals.aov is None else round(totals.aov, 2)}
    return times, facts


def measure(path: Path, mapping: str, repeats: int, sheet_name: str | None = None) -> dict:
    """Median stage times over `repeats` runs, lines per second and the
    data-quality facts (identical on every run)."""
    runs = []
    with tempfile.TemporaryDirectory() as tmp:
        for _ in range(repeats):
            times, facts = run_once(path, mapping, Path(tmp), sheet_name)
            runs.append(times)
    median = {k: statistics.median(r[k] for r in runs) for k in runs[0]}
    return {"median_seconds": {k: round(v, 3) for k, v in median.items()},
            "lines_per_second": round(facts["rows_read"] / median["total"]),
            "result": facts}


def peak_memory_mb() -> float:
    """Peak resident memory of this process so far (macOS reports bytes,
    Linux kilobytes)."""
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1024 * 1024 if sys.platform == "darwin" else 1024), 1)


def _codes(counts: dict) -> str:
    return ", ".join(f"{code} {n:,}" for code, n in sorted(counts.items())) or "none"


def sheet_table(report: dict) -> list[str]:
    """The per-sheet report as Markdown table lines, the form used in the README."""
    lines = ["| measure | " + " | ".join(e["sheet"] for e in report["sheets"]) + " |",
             "|---|" + "---|" * len(report["sheets"])]

    def row(label, values):
        lines.append(f"| {label} | " + " | ".join(values) + " |")

    entries = report["sheets"]
    facts = [e["result"] for e in entries]
    row("rows read", [f"{f['rows_read']:,}" for f in facts])
    row("accepted", [f"{f['accepted']:,}" for f in facts])
    row("rejected", [f"{f['rejected']:,}" for f in facts])
    codes = sorted({c for f in facts for c in f["rejected_by_code"]})
    for code in codes:
        row(f"rejected {code}", [f"{f['rejected_by_code'].get(code, 0):,}" for f in facts])
    for code in sorted({c for f in facts for c in f["warnings_by_code"]}):
        row(f"warning {code} (kept)", [f"{f['warnings_by_code'].get(code, 0):,}"
                                       for f in facts])
    row("calendar months", [str(f["months"]) for f in facts])
    row("net revenue (GBP)", [f"{f['net_revenue']:,.2f}" for f in facts])
    row("orders", [f"{f['orders']:,}" for f in facts])
    for key, label in STAGES.items():
        row(f"{label}, median seconds", [f"{e['median_seconds'][key]:.1f}" for e in entries])
    row("lines per second", [f"{e['lines_per_second']:,}" for e in entries])
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--mapping", default="uci")
    parser.add_argument("--sheet", action="append", metavar="NAME",
                        help="measure this sheet of an .xlsx on its own; repeat for "
                             "several sheets")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--output", type=Path, default=ROOT / "benchmarks" / "results.json")
    args = parser.parse_args(argv)

    header = {
        "version": __version__,
        "input": str(args.input.relative_to(ROOT) if args.input.is_relative_to(ROOT)
                     else args.input),
        "repeats": args.repeats,
        "python": platform.python_version(),
        "machine": f"{platform.system()} {platform.machine()}",
    }
    if args.sheet:
        entries = [{"sheet": name, **measure(args.input, args.mapping, args.repeats, name)}
                   for name in args.sheet]
        report = {**header, "peak_memory_mb": peak_memory_mb(), "sheets": entries}
        args.output.write_text(json.dumps(report, indent=2) + "\n")
        print(f"input: {report['input']}  (median of {args.repeats} runs per sheet, "
              f"Python {report['python']}, {report['machine']}, "
              f"peak memory {report['peak_memory_mb']:,} MB)")
        print("\n".join(sheet_table(report)))
        bad = [e["sheet"] for e in entries
               if e["result"]["accepted"] + e["result"]["rejected"] != e["result"]["rows_read"]]
        if bad:
            print(f"row counts do not reconcile on {bad}", file=sys.stderr)
            return 1
        return 0

    report = {**header, **measure(args.input, args.mapping, args.repeats)}
    facts = report["result"]
    args.output.write_text(json.dumps(report, indent=2) + "\n")

    print(f"input: {report['input']}  ({facts['rows_read']:,} lines, "
          f"median of {args.repeats} runs, Python {report['python']}, {report['machine']})")
    print("| stage | median seconds |")
    print("|---|---|")
    for stage, sec in report["median_seconds"].items():
        print(f"| {stage} | {sec:.3f} |")
    print(f"\nlines per second (whole pipeline): {report['lines_per_second']:,}")
    print(f"accepted {facts['accepted']:,}, rejected {facts['rejected']:,} "
          f"{facts['rejected_by_code']}, warnings {facts['warnings_by_code']}")
    print(f"months {facts['months']}, net revenue {facts['net_revenue']:,.2f}, "
          f"orders {facts['orders']:,}, AOV {facts['aov']}")
    if facts["accepted"] + facts["rejected"] != facts["rows_read"]:
        print("row counts do not reconcile", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
