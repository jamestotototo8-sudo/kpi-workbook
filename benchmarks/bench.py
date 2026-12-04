"""Measure the build pipeline on the committed real extract.

Runs read -> clean -> SQL KPIs -> workbook several times and reports the median
time of each stage, lines per second, and the data-quality counts. Results are
written to benchmarks/results.json and printed as a Markdown table.

    python benchmarks/bench.py [--repeats 5] [--input FILE --mapping uci]
"""

from __future__ import annotations

import argparse
import json
import platform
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


def run_once(path: Path, mapping: str, out_dir: Path) -> tuple[dict, dict]:
    times = {}
    t0 = time.perf_counter()
    sheet = read_sheet(path, mapping=mapping)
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--mapping", default="uci")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--output", type=Path, default=ROOT / "benchmarks" / "results.json")
    args = parser.parse_args(argv)

    runs = []
    with tempfile.TemporaryDirectory() as tmp:
        for _ in range(args.repeats):
            times, facts = run_once(args.input, args.mapping, Path(tmp))
            runs.append(times)
    median = {k: statistics.median(r[k] for r in runs) for k in runs[0]}
    report = {
        "version": __version__,
        "input": str(args.input.relative_to(ROOT) if args.input.is_relative_to(ROOT)
                     else args.input),
        "repeats": args.repeats,
        "python": platform.python_version(),
        "machine": f"{platform.system()} {platform.machine()}",
        "median_seconds": {k: round(v, 3) for k, v in median.items()},
        "lines_per_second": round(facts["rows_read"] / median["total"]),
        "result": facts,
    }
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
