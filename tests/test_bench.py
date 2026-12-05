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


def _two_sheet_file(path: Path) -> Path:
    """The January lines of the synthetic KPI fixture on one sheet (plus an
    exact copy of its second line) and the February lines on another."""
    from openpyxl import Workbook

    rows = [line.split(",") for line in
            (ROOT / "tests" / "fixtures" / "synthetic_kpi_lines.csv").read_text().splitlines()]
    header, lines = rows[0], rows[1:]

    def typed(r):
        return r[:5] + [int(r[5]), float(r[6]), float(r[7]), r[8]]

    wb = Workbook()
    jan = wb.active
    jan.title = "Jan"
    jan.append(header)
    for r in lines[:5] + [lines[1]]:
        jan.append(typed(r))
    feb = wb.create_sheet("Feb")
    feb.append(header)
    for r in lines[5:10]:
        feb.append(typed(r))
    wb.save(path)
    return path


def test_each_sheet_measured_on_its_own(tmp_path, capsys):
    src = _two_sheet_file(tmp_path / "two.xlsx")
    out = tmp_path / "r.json"
    assert bench.main(["--input", str(src), "--mapping", "template", "--sheet", "Jan",
                       "--sheet", "Feb", "--repeats", "1", "--output", str(out)]) == 0
    report = json.loads(out.read_text())
    assert [e["sheet"] for e in report["sheets"]] == ["Jan", "Feb"]
    jan, feb = (e["result"] for e in report["sheets"])
    # Jan: 5 lines + 1 exact copy -> the copy is rejected E108.
    # 2x10 + 1x5.50 + 3x10 + 4x2.50 - 1x10 = 55.50; orders O1, O2, O3.
    assert (jan["rows_read"], jan["accepted"], jan["rejected"]) == (6, 5, 1)
    assert jan["rejected_by_code"] == {"E108": 1}
    assert jan["warnings_by_code"] == {"W201": 1}
    assert (jan["months"], jan["net_revenue"], jan["orders"]) == (1, 55.5, 3)
    # Feb: 2x5.50 + 2x2.50 + 1x10 + 4x5.50 + 5x9 = 93.00; orders O4, O5, O6.
    assert (feb["rows_read"], feb["accepted"], feb["rejected"]) == (5, 5, 0)
    assert (feb["months"], feb["net_revenue"], feb["orders"]) == (1, 93.0, 3)
    assert report["peak_memory_mb"] > 0

    table = bench.sheet_table(report)
    assert table[0] == "| measure | Jan | Feb |"
    assert "| rejected E108 | 1 | 0 |" in table
    assert "| net revenue (GBP) | 55.50 | 93.00 |" in table
    assert "| rows read | 6 | 5 |" in capsys.readouterr().out


def test_readme_full_uci_table_is_the_committed_results():
    """The README table on the full UCI sheets must be printed from the
    committed results file, not typed by hand."""
    report = json.loads((ROOT / "benchmarks" / "results_full_uci.json").read_text())
    assert report["input"] == "data/raw/online_retail_II.xlsx"
    assert [e["sheet"] for e in report["sheets"]] == ["Year 2009-2010", "Year 2010-2011"]
    for e in report["sheets"]:
        f = e["result"]
        assert f["accepted"] + f["rejected"] == f["rows_read"]
        assert sum(f["rejected_by_code"].values()) == f["rejected"]
    readme = (ROOT / "README.md").read_text()
    assert "\n".join(bench.sheet_table(report)) in readme
