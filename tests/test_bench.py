import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))

import bench  # noqa: E402


def test_benchmark_runs_and_counts_reconcile(tmp_path, capsys):
    out = tmp_path / "r.json"
    assert bench.main(["--repeats", "1", "--output", str(out)]) == 0
    report = json.loads(out.read_text())
    facts = report["result"]
    assert facts["accepted"] + facts["rejected"] == facts["rows_read"] == 18969
    assert set(report["median_seconds"]) == {"read", "validate_clean", "sql_kpis",
                                             "workbook", "total"}
    assert report["lines_per_second"] > 0
