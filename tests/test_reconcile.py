"""Workbook formulas recalculated by LibreOffice must equal the SQL KPIs.

The comparison logic is tested without LibreOffice on hand-made workbooks.
The recalculation tests need LibreOffice; they are skipped when it is not
installed, unless REQUIRE_LIBREOFFICE=1 (set in CI), where a missing
LibreOffice is a failure.
"""

import os
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from kpi_workbook import kpi_sql, reconcile
from kpi_workbook.clean import clean
from kpi_workbook.cli import main
from kpi_workbook.reader import read_sheet
from kpi_workbook.workbook import build_workbook

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "synthetic_kpi_lines.csv"
SAMPLE = ROOT / "data" / "sample" / "online_retail_ii_sample.csv"


def kpis(path, mapping="template"):
    result = clean(read_sheet(path, mapping=mapping))
    con = kpi_sql.load(result.accepted)
    return result, kpi_sql.monthly(con), kpi_sql.totals(con)


def soffice_or_skip():
    try:
        return reconcile.find_soffice()
    except reconcile.LibreOfficeNotFound:
        if os.environ.get("REQUIRE_LIBREOFFICE") == "1":
            raise
        pytest.skip("LibreOffice not installed")


# ---- comparison logic, no LibreOffice needed -------------------------------

def value_book(path, months, totals):
    """A workbook laid out like `build` output but holding plain values."""
    wb = Workbook()
    dash = wb.active
    dash.title = "Dashboard"
    monthly = wb.create_sheet("Monthly")
    monthly.append(["month", "gross_sales", "returns", "net_revenue", "orders", "aov",
                    "mom_growth"])
    for m in months:
        monthly.append([m.month, m.gross_sales, m.returns, m.net_revenue, m.orders,
                        "n/a" if m.aov is None else m.aov,
                        "n/a" if m.mom_growth is None else m.mom_growth])
    for ref, (label, name) in reconcile.DASHBOARD_CELLS.items():
        dash[f"A{ref[1:]}"] = label
        value = months[-1].mom_growth if name == "mom_growth" else getattr(totals, name)
        dash[ref] = "n/a" if value is None else value
    wb.save(path)
    return wb


def test_hand_made_values_reconcile_and_tolerance_is_half_a_penny(tmp_path):
    _, months, totals = kpis(FIXTURE)
    # 6 months x 6 KPI columns + 6 Dashboard cells
    wb = value_book(tmp_path / "v.xlsx", months, totals)
    report = reconcile.compare(tmp_path / "v.xlsx", months, totals)
    assert len(report.checks) == 42 and report.matched == 42 and report.ok

    monthly = wb["Monthly"]
    monthly["B2"] = 65.5 + 0.004      # January gross sales 65.50: within 0.005
    monthly["D2"] = 55.5 - 0.006      # January net revenue 55.50: outside
    monthly["F5"] = 0                 # April AOV is n/a (no orders), 0 must not pass
    monthly["G6"] = 0.0               # May growth is n/a (April net -10.00)
    monthly["E3"] = None              # a formula nobody calculated
    wb["Dashboard"]["B9"] = "#DIV/0!"  # an error cell
    wb.save(tmp_path / "v.xlsx")
    report = reconcile.compare(tmp_path / "v.xlsx", months, totals)
    assert sorted(c.cell for c in report.mismatches) == ["B9", "D2", "E3", "F5", "G6"]
    assert report.error_cells == [("Dashboard", "B9", "#DIV/0!")]
    assert report.matched == 37 and not report.ok


def test_wrong_month_rows_are_reported(tmp_path):
    _, months, totals = kpis(FIXTURE)
    wb = value_book(tmp_path / "v.xlsx", months, totals)
    wb["Monthly"].delete_rows(7)  # drop June
    wb.save(tmp_path / "v.xlsx")
    report = reconcile.compare(tmp_path / "v.xlsx", months, totals)
    assert "Monthly!A7 is None, SQL month is 2024-06" in report.problems
    assert "Monthly has 5 month rows, SQL has 6" in report.problems


def test_workbook_that_was_never_calculated_does_not_reconcile(tmp_path):
    # openpyxl saves formulas without results; only the first month's growth is
    # plain text 'n/a', so it is the one cell that matches.
    result, months, totals = kpis(FIXTURE)
    path = build_workbook(result, months, tmp_path / "f.xlsx")
    report = reconcile.compare(path, months, totals)
    assert len(report.checks) == 42 and report.matched == 1
    assert report.mismatches[0].actual is None


# ---- recalculation in LibreOffice ------------------------------------------

def test_synthetic_fixture_recalculates_to_the_hand_checked_values(tmp_path):
    soffice = soffice_or_skip()
    result, months, totals = kpis(FIXTURE)
    path = build_workbook(result, months, tmp_path / "book" / "f.xlsx")
    out = reconcile.recalculate(path, tmp_path / "calc", soffice)
    wb = load_workbook(out, data_only=True)
    monthly, dash = wb["Monthly"], wb["Dashboard"]
    # the worked example in docs/HOW_IT_WORKS.md, calculated by the formulas
    assert monthly["B2"].value == pytest.approx(65.50)
    assert monthly["C2"].value == pytest.approx(-10.00)
    assert monthly["E2"].value == 3
    assert monthly["F2"].value == pytest.approx(65.50 / 3)
    assert monthly["G3"].value == pytest.approx(93.00 / 55.50 - 1)
    assert monthly["F5"].value == "n/a"   # April: no orders
    assert monthly["G6"].value == "n/a"   # May: April net revenue was -10.00
    assert monthly["G7"].value == "n/a"   # June: May net revenue was 0.00
    assert dash["B5"].value == pytest.approx(190.00)
    assert dash["B8"].value == 10
    assert dash["B9"].value == pytest.approx(23.50)

    report = reconcile.compare(out, months, totals)
    assert (len(report.checks), report.matched, report.error_cells) == (42, 42, [])
    assert report.ok


def test_uci_extract_reconciles_with_no_error_cells(tmp_path):
    soffice = soffice_or_skip()
    result, months, totals = kpis(SAMPLE, "uci")
    path = build_workbook(result, months, tmp_path / "uci.xlsx")
    report = reconcile.reconcile(path, months, totals, soffice)
    # 25 months x 6 KPI columns + 6 Dashboard cells
    assert len(report.checks) == 156
    assert report.mismatches == [] and report.error_cells == [] and report.problems == []


def test_spreadsheet_errors_are_found_after_recalculation(tmp_path):
    soffice = soffice_or_skip()
    wb = Workbook()
    ws = wb.active
    ws["A1"], ws["A2"], ws["A3"], ws["A4"] = "=1/0", '=1+"x"', "=INDEX(B1:B2,3)", "#REF! as text"
    ws["A4"].data_type = "s"
    wb.save(tmp_path / "bad.xlsx")
    out = reconcile.recalculate(tmp_path / "bad.xlsx", tmp_path / "calc", soffice)
    book = load_workbook(out, data_only=True)
    errors = {c.coordinate: c.value for c in book.active["A"] if c.data_type == "e"}
    assert errors == {"A1": "#DIV/0!", "A2": "#VALUE!", "A3": "#REF!"}


def test_reconcile_command(tmp_path, capsys):
    soffice_or_skip()
    assert main(["reconcile", str(FIXTURE)]) == 0
    out = capsys.readouterr().out
    assert "KPI cells compared: 42  matched: 42  mismatched: 0  (tolerance 0.005)" in out
    assert "error cells (#REF!, #DIV/0!, #VALUE!, ...): 0" in out

    # a workbook built from another file must not pass
    other = tmp_path / "uci.xlsx"
    assert main(["build", str(SAMPLE), "--mapping", "uci", "-o", str(other)]) == 0
    capsys.readouterr()
    assert main(["reconcile", str(FIXTURE), "--workbook", str(other)]) == 4
    assert "mismatch Monthly!B2 2024-01 gross_sales" in capsys.readouterr().out


def test_reconcile_command_without_libreoffice(monkeypatch, capsys):
    def missing():
        raise reconcile.LibreOfficeNotFound("LibreOffice was not found.")
    monkeypatch.setattr(reconcile, "find_soffice", missing)
    assert main(["reconcile", str(FIXTURE)]) == 5
    assert "LibreOffice was not found." in capsys.readouterr().err
