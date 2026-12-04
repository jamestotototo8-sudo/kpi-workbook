from pathlib import Path

from openpyxl import Workbook, load_workbook

from kpi_workbook.cli import main

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
SAMPLE = ROOT / "data" / "sample" / "online_retail_ii_sample.csv"


def test_template_command_writes_file(tmp_path, capsys):
    assert main(["template", str(tmp_path / "t.xlsx")]) == 0
    assert (tmp_path / "t.xlsx").exists()


def test_validate_exit_codes(tmp_path, capsys):
    assert main(["validate", str(FIXTURES / "synthetic_kpi_lines.csv")]) == 0
    assert main(["validate", str(FIXTURES / "synthetic_bad_rows.csv")]) == 3
    out = capsys.readouterr().out
    assert "rows read: 13  accepted: 4  rejected: 9" in out
    assert "synthetic_bad_rows.csv row 5, column order_date: E102" in out
    # the UCI headers are not template headers, so without --mapping the file is unusable
    assert main(["validate", str(SAMPLE)]) == 2
    assert "E001" in capsys.readouterr().out


def test_build_end_to_end_on_csv_and_xlsx_gives_same_workbook(tmp_path, capsys):
    src = FIXTURES / "synthetic_kpi_lines.csv"
    assert main(["build", str(src), "-o", str(tmp_path / "a.xlsx")]) == 0
    out = capsys.readouterr().out
    assert "months: 6  net revenue: 190.00  orders: 10  AOV: 23.50" in out
    assert ("gross margin: 80.00  margin %: 42.1%  cost of goods: 110.00  "
            "revenue with unit cost: 190.00  cost coverage: 100.0%") in out
    assert ("customers: 4  repeat customers: 2  repeat rate: 50.0%  "
            "net revenue without customer ID: 15.50 (8.2%)") in out

    wb = Workbook()
    for line in src.read_text().splitlines():
        wb.active.append(line.split(","))
    wb.save(tmp_path / "same.xlsx")
    assert main(["build", str(tmp_path / "same.xlsx"), "-o", str(tmp_path / "b.xlsx")]) == 0
    assert "months: 6  net revenue: 190.00  orders: 10  AOV: 23.50" in capsys.readouterr().out

    a, b = load_workbook(tmp_path / "a.xlsx"), load_workbook(tmp_path / "b.xlsx")
    for name in ("Monthly", "Clean Data"):
        assert list(a[name].values) == list(b[name].values)


def test_build_on_committed_real_sample(tmp_path, capsys):
    out_path = tmp_path / "uci.xlsx"
    assert main(["build", str(SAMPLE), "--mapping", "uci", "-o", str(out_path)]) == 0
    out = capsys.readouterr().out
    assert "rows read: 18969  accepted: 18323  rejected: 646" in out
    assert "months: 25  net revenue: 420,442.17  orders: 770  AOV: 550.74" in out
    assert ("customers: 585  repeat customers: 89  repeat rate: 15.2%  "
            "net revenue without customer ID: 42,006.56 (10.0%)") in out
    # non-product lines of the real extract, by line type
    assert "postage    lines:     88  amount:     9,153.25" in out
    assert "fee        lines:      4  amount:      -164.52" in out
    assert "test       lines:      1  amount:        22.50" in out
    assert ("cancellation lines checked: 339  matched: 21  partly matched: 1  "
            "unmatched: 317  no customer ID: 0") in out
    assert "value without a matching sale: -6,642.62" in out
    # the extract ends on 2011-12-09: December is partial and kept out of growth
    assert ("period: 2009-12-01 to 2011-12-09 (first to last order date)  partial months: "
            "2011-12 (9 of 31 days, net revenue 9,072.00)") in out
    assert ("latest full month: 2011-11 (net revenue 22,205.80)  month-over-month growth: "
            "-33.8%  year-over-year growth: -6.7%") in out
    # the UCI file has no unit cost: margin is not available, and says why
    assert "gross margin: not available: no cost data" in out
    wb = load_workbook(out_path, read_only=True)
    assert wb["Monthly"].max_row == 26  # 2009-12 .. 2011-12
    assert wb["Dashboard"]["A17"].value == "Gross margin"
    assert wb["Dashboard"]["B17"].value == "not available: no cost data"
    assert wb["Monthly"]["Q2"].value == "not available: no cost data"
    assert wb["Clean Data"].max_row == 18324


def test_validate_warns_about_product_lines_without_cost(capsys):
    assert main(["validate", str(FIXTURES / "synthetic_partial_cost.csv")]) == 0
    assert "  warning  W202: 3" in capsys.readouterr().out
