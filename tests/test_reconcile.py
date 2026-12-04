"""Workbook formulas recalculated by LibreOffice must equal the SQL KPIs.

The comparison logic is tested without LibreOffice on hand-made workbooks.
The recalculation tests need LibreOffice; they are skipped when it is not
installed, unless REQUIRE_LIBREOFFICE=1 (set in CI), where a missing
LibreOffice is a failure.
"""

import os
from datetime import date
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from kpi_workbook import kpi_sql, reconcile
from kpi_workbook.clean import clean
from kpi_workbook.cli import main
from kpi_workbook.reader import read_sheet
from kpi_workbook.workbook import CASH_FIELDS, NO_COST_DATA, build_workbook

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "synthetic_kpi_lines.csv"
TYPED = ROOT / "tests" / "fixtures" / "synthetic_line_types.csv"
SAMPLE = ROOT / "data" / "sample" / "online_retail_ii_sample.csv"
PARTIAL_COST = ROOT / "tests" / "fixtures" / "synthetic_partial_cost.csv"
REPEAT = ROOT / "tests" / "fixtures" / "synthetic_repeat_customers.csv"
YOY = ROOT / "tests" / "fixtures" / "synthetic_yoy_partial.csv"
# the two fixtures whose growth is hand-checked stand for whole months (test_kpi_sql.py)
PERIODS = {FIXTURE: (date(2024, 1, 1), date(2024, 6, 30)),
           TYPED: (date(2024, 1, 1), date(2024, 2, 29))}


def kpis(path, mapping="template"):
    result = clean(read_sheet(path, mapping=mapping))
    con = kpi_sql.load(result.accepted, *PERIODS.get(path, (None, None)))
    return result, kpi_sql.monthly(con), kpi_sql.totals(con), kpi_sql.line_type_totals(con)


def book(result, months, src, path):
    """build_workbook with the same period kpis() used for `src`."""
    period = kpi_sql.data_period(result.accepted, *PERIODS.get(src, (None, None)))
    return build_workbook(result, months, path, period=period)


def soffice_or_skip():
    try:
        return reconcile.find_soffice()
    except reconcile.LibreOfficeNotFound:
        if os.environ.get("REQUIRE_LIBREOFFICE") == "1":
            raise
        pytest.skip("LibreOffice not installed")


# ---- comparison logic, no LibreOffice needed -------------------------------

def value_book(path, months, totals, line_types, na=None):
    """A workbook laid out like `build` output but holding plain values. A KPI
    SQL leaves undefined gets `na`, or by default the text `build` writes."""
    wb = Workbook()
    dash = wb.active
    dash.title = "Dashboard"
    monthly = wb.create_sheet("Monthly")
    monthly.append(["month", *reconcile.MONTHLY_COLUMNS.values()])
    def text(name):  # cash cells always carry their own reason
        if name in CASH_FIELDS or na is None:
            return reconcile.not_available_text(name, months, totals)
        return na

    for r, m in enumerate(months, start=2):
        names = list(reconcile.MONTHLY_COLUMNS.values())
        monthly.append([m.month] + [text(n) if getattr(m, n) is None else getattr(m, n)
                                    for n in names])
        # the chart column: growth, or #N/A (no point) where growth is n/a
        monthly[f"AH{r}"] = "#N/A" if m.mom_growth is None else m.mom_growth
    for ref, (label, name) in reconcile.DASHBOARD_CELLS.items():
        dash[f"A{ref[1:]}"] = label
        value = reconcile.dashboard_expected(name, months, totals)
        dash[ref] = text(name) if value is None else value
    types_ws = wb.create_sheet("Line Types")
    types_ws.append(["line_type", "in_revenue", "codes", "lines", "amount"])
    for t in line_types:
        types_ws.append([t.line_type, "", "", t.lines, t.amount])
    wb.save(path)
    return wb


def test_hand_made_values_reconcile_and_tolerance_is_half_a_penny(tmp_path):
    _, months, totals, types = kpis(FIXTURE)
    # 6 months x 31 KPI columns + 29 Dashboard cells + 6 line types x 2
    wb = value_book(tmp_path / "v.xlsx", months, totals, types)
    report = reconcile.compare(tmp_path / "v.xlsx", months, totals, types)
    assert len(report.checks) == 227 and report.matched == 227 and report.ok

    monthly = wb["Monthly"]
    monthly["B2"] = 65.5 + 0.004      # January gross sales 65.50: within 0.005
    monthly["H2"] = 55.5 - 0.006      # January net revenue 55.50: outside
    monthly["J5"] = 0                 # April AOV is n/a (no orders), 0 must not pass
    monthly["K6"] = 0.0               # May growth is n/a (April net -10.00)
    monthly["I3"] = None              # a formula nobody calculated
    wb["Dashboard"]["B13"] = "#DIV/0!"  # an error cell
    wb["Line Types"]["D6"] = 1        # a fee line where SQL has none
    monthly["U2"] = 0                 # January repeat rate is n/a (no earlier month)
    wb["Dashboard"]["B22"] = 5        # 4 customers bought, not 5
    monthly["AA7"] = "partial"        # June is a full month of the stated period
    monthly["X7"] = 0                 # under 12 months of history: n/a
    wb["Dashboard"]["B27"] = "2024-05"  # the latest full month is June
    wb.save(tmp_path / "v.xlsx")
    report = reconcile.compare(tmp_path / "v.xlsx", months, totals, types)
    assert sorted(c.cell for c in report.mismatches) == ["AA7", "B13", "B22", "B27", "D6",
                                                        "H2", "I3", "J5", "K6", "U2", "X7"]
    assert report.error_cells == [("Dashboard", "B13", "#DIV/0!")]
    assert report.matched == 216 and not report.ok


def test_chart_column_may_hold_na_only_where_growth_is_na(tmp_path):
    _, months, totals, types = kpis(FIXTURE)
    # hand-checked growth (test_kpi_sql.py): Jan n/a, Feb 93/55.50 - 1 = 0.675676,
    # Mar 41.50/93 - 1 = -0.553763, Apr -1.240964, May and Jun n/a (net -10, then 0)
    assert [m.mom_growth is None for m in months] == [True, False, False, False, True, True]
    wb = value_book(tmp_path / "v.xlsx", months, totals, types)
    assert wb["Monthly"]["AH2"].data_type == "e"
    report = reconcile.compare(tmp_path / "v.xlsx", months, totals, types)
    assert report.ok and report.error_cells == []  # #N/A in AH2, AH6, AH7: no chart point

    monthly = wb["Monthly"]
    monthly["AH3"] = "#N/A"   # February has growth (0.675676): #N/A would hide its point
    monthly["AH6"] = 0        # May growth is n/a: a 0 would draw a fake 0% point
    monthly["AH4"] = -0.553763 + 0.004  # March, within 0.005
    monthly["J5"] = "#N/A"    # #N/A outside the chart column is still an error
    wb.save(tmp_path / "v.xlsx")
    report = reconcile.compare(tmp_path / "v.xlsx", months, totals, types)
    assert report.error_cells == [("Monthly", "J5", "#N/A")]
    assert [p.split()[0] for p in report.problems] == ["Monthly!AH3", "Monthly!AH6"]
    assert not report.ok


def test_without_cost_data_margin_cells_must_give_the_reason(tmp_path):
    # the synthetic fixture without its unit_cost column: no month has a cost
    sheet = read_sheet(FIXTURE)
    sheet.columns = {k: v for k, v in sheet.columns.items() if v != "unit_cost"}
    con = kpi_sql.load(clean(sheet).accepted, *PERIODS[FIXTURE])
    months, totals, types = (kpi_sql.monthly(con), kpi_sql.totals(con),
                             kpi_sql.line_type_totals(con))
    # a bare 'n/a' in the margin cells hides why: 6 x 5 Monthly + 5 Dashboard cells fail
    value_book(tmp_path / "v.xlsx", months, totals, types, na="n/a")
    report = reconcile.compare(tmp_path / "v.xlsx", months, totals, types)
    assert len(report.mismatches) == 35
    assert {c.cell[0] for c in report.mismatches if c.sheet == "Monthly"} == set("NOPQR")
    # with the reason written in them, they match; every other n/a still needs 'n/a'
    wb = value_book(tmp_path / "v.xlsx", months, totals, types, na=NO_COST_DATA)
    # AOV, growth, repeat rate and the no-customer share stay plain 'n/a'
    for ref in ("K2", "J5", "J6", "K6", "K7", "U2", "U5", "U6", "W5", "W6",
                "X2", "X3", "X4", "X5", "X6", "X7"):
        wb["Monthly"][ref] = "n/a"
    wb["Dashboard"]["B14"] = wb["Dashboard"]["B28"] = "n/a"
    wb.save(tmp_path / "v.xlsx")
    report = reconcile.compare(tmp_path / "v.xlsx", months, totals, types)
    assert report.ok and report.matched == 227


def test_wrong_month_rows_are_reported(tmp_path):
    _, months, totals, types = kpis(FIXTURE)
    wb = value_book(tmp_path / "v.xlsx", months, totals, types)
    wb["Monthly"].delete_rows(7)  # drop June
    wb.save(tmp_path / "v.xlsx")
    report = reconcile.compare(tmp_path / "v.xlsx", months, totals, types)
    assert "Monthly!A7 is None, SQL month is 2024-06" in report.problems
    assert "Monthly has 5 month rows, SQL has 6" in report.problems


def test_workbook_that_was_never_calculated_does_not_reconcile(tmp_path):
    # openpyxl saves formulas without results; only the first month's growth and
    # repeat rate and the six year-over-year cells (under 12 months) are plain
    # text 'n/a', and without expense data the four cash cells after cash in of
    # each month and four on the Dashboard hold their reason: 8 + 24 + 4 = 36
    # cells match.
    result, months, totals, types = kpis(FIXTURE)
    path = book(result, months, FIXTURE, tmp_path / "f.xlsx")
    report = reconcile.compare(path, months, totals, types)
    assert len(report.checks) == 227 and report.matched == 36
    assert report.mismatches[0].actual is None


# ---- recalculation in LibreOffice ------------------------------------------

def test_synthetic_fixture_recalculates_to_the_hand_checked_values(tmp_path):
    soffice = soffice_or_skip()
    result, months, totals, types = kpis(FIXTURE)
    path = book(result, months, FIXTURE, tmp_path / "book" / "f.xlsx")
    out = reconcile.recalculate(path, tmp_path / "calc", soffice)
    wb = load_workbook(out, data_only=True)
    monthly, dash = wb["Monthly"], wb["Dashboard"]
    # the worked example in docs/HOW_IT_WORKS.md, calculated by the formulas
    assert monthly["B2"].value == pytest.approx(65.50)
    assert monthly["C2"].value == pytest.approx(-10.00)
    assert monthly["H2"].value == pytest.approx(55.50)
    assert monthly["I2"].value == 3
    assert monthly["J2"].value == pytest.approx(65.50 / 3)
    assert monthly["K3"].value == pytest.approx(93.00 / 55.50 - 1)
    assert monthly["J5"].value == "n/a"   # April: no orders
    assert monthly["K6"].value == "n/a"   # May: April net revenue was -10.00
    assert monthly["K7"].value == "n/a"   # June: May net revenue was 0.00
    assert dash["B5"].value == pytest.approx(190.00)
    assert dash["B12"].value == 10
    assert dash["B13"].value == pytest.approx(23.50)
    # gross margin, hand-checked in test_kpi_sql.py: January cost 31, margin 24.50
    assert [c.value for c in monthly[2]][13:18] == pytest.approx(
        [55.50, 31, 24.50, 24.50 / 55.50, 1.0])
    assert [c.value for c in monthly[5]][13:16] == pytest.approx([-10, -6, -4])
    assert [c.value for c in monthly[5]][16:18] == ["n/a", "n/a"]  # April: revenue -10
    assert [dash[f"A{r}"].value for r in range(17, 22)] == [
        "Gross margin", "Margin %", "Cost of goods", "Revenue with unit cost", "Cost coverage"]
    assert [dash[f"B{r}"].value for r in range(17, 22)] == pytest.approx(
        [80, 80 / 190, 110, 190, 1.0])

    report = reconcile.compare(out, months, totals, types)
    assert (len(report.checks), report.matched, report.error_cells) == (227, 227, [])
    assert report.ok


def test_line_type_fixture_recalculates_each_type_into_its_column(tmp_path):
    # hand-checked values: see the comment above the line-type tests in test_kpi_sql.py
    soffice = soffice_or_skip()
    result, months, totals, types = kpis(TYPED)
    path = book(result, months, TYPED, tmp_path / "book" / "t.xlsx")
    out = reconcile.recalculate(path, tmp_path / "calc", soffice)
    wb = load_workbook(out, data_only=True)
    monthly, dash, types_ws = wb["Monthly"], wb["Dashboard"], wb["Line Types"]
    # month, gross, returns, product rev, postage, discounts, adjustments, net, orders,
    # AOV, growth, fees, test
    jan = [c.value for c in monthly[2]][:13]
    feb = [c.value for c in monthly[3]][:13]
    assert jan[0] == "2024-01" and jan[10] == "n/a"
    assert jan[1:10] + jan[11:] == pytest.approx([35, -10, 25, 4.50, -2, 0, 27.50, 2, 17.50,
                                                  15, 22.50])
    assert feb[1:] == pytest.approx([20, 0, 20, 55, 0, 16, 91, 2, 10, 91 / 27.50 - 1, -52, 0])
    assert [dash[f"B{r}"].value for r in range(5, 17)] == pytest.approx(
        [118.50, 45, 55, -10, 59.50, -2, 16, 4, 13.75, 91 / 27.50 - 1, -37, 22.50])
    assert [(r[0], r[3], r[4]) for r in types_ws.iter_rows(min_row=2, max_row=7,
                                                          values_only=True)] == [
        ("product", 5, 45), ("postage", 5, 59.5), ("discount", 1, -2),
        ("adjustment", 3, 16), ("fee", 3, -37), ("test", 1, 22.5)]

    report = reconcile.compare(out, months, totals, types)
    assert (len(report.checks), report.matched, report.error_cells) == (103, 103, [])


def test_partly_costed_fixture_recalculates_margin_and_coverage(tmp_path):
    # hand-checked values: see the comment above the partial-cost test in test_kpi_sql.py
    soffice = soffice_or_skip()
    result, months, totals, types = kpis(PARTIAL_COST)
    path = book(result, months, PARTIAL_COST, tmp_path / "book" / "p.xlsx")
    out = reconcile.recalculate(path, tmp_path / "calc", soffice)
    wb = load_workbook(out, data_only=True)
    monthly, dash, clean_ws = wb["Monthly"], wb["Dashboard"], wb["Clean Data"]
    # revenue with cost, cost of goods, gross margin, margin %, cost coverage
    assert [c.value for c in monthly[2]][13:18] == pytest.approx([10, 6, 4, 0.40, 0.625])
    assert [c.value for c in monthly[3]][13:18] == pytest.approx([30, 18, 12, 0.40, 0.60])
    assert [c.value for c in monthly[4]][13:18] == [0, 0, 0, "n/a", 0]
    assert [dash[f"B{r}"].value for r in range(17, 22)] == pytest.approx(
        [16, 0.40, 24, 40, 50 / 90])
    # Clean Data: the P2 line has no cost, so both helper cells are blank text
    assert [c.value for c in clean_ws[4]][14:16] == [None, None]  # empty text reads back as None
    assert [c.value for c in clean_ws[2]][14:16] == pytest.approx([12, 20])
    report = reconcile.compare(out, months, totals, types)
    # 3 months x 31 + 29 Dashboard + 6 line types x 2
    assert (len(report.checks), report.matched, report.error_cells) == (134, 134, [])


def test_repeat_fixture_recalculates_to_the_hand_checked_values(tmp_path):
    # hand-checked values: see the comment above the repeat tests in test_kpi_sql.py
    soffice = soffice_or_skip()
    result, months, totals, types = kpis(REPEAT)
    path = book(result, months, REPEAT, tmp_path / "book" / "r.xlsx")
    out = reconcile.recalculate(path, tmp_path / "calc", soffice)
    wb = load_workbook(out, data_only=True)
    monthly, dash = wb["Monthly"], wb["Dashboard"]
    # customers, repeat customers, repeat rate, net revenue without ID, its share
    rows = [[c.value for c in monthly[r]][18:23] for r in range(2, 6)]
    assert rows[0][:2] == [1, 0] and rows[0][2] == "n/a"
    assert rows[0][3:] == pytest.approx([35, 35 / 68])
    assert rows[1] == pytest.approx([1, 0, 0.0, 0, 0.0])
    assert rows[2] == pytest.approx([3, 2, 2 / 3, 4, 0.10])
    assert rows[3][:3] == [0, 0, "n/a"] and rows[3][3] == pytest.approx(8)
    assert rows[3][4] == "n/a"  # April net revenue is -2.00
    assert [dash[f"B{r}"].value for r in range(22, 27)] == pytest.approx(
        [3, 2, 2 / 3, 47, 47 / 108])
    report = reconcile.compare(out, months, totals, types)
    # 4 months x 31 + 29 Dashboard + 6 line types x 2
    assert (len(report.checks), report.matched, report.error_cells) == (165, 165, [])


def test_uci_extract_reconciles_with_no_error_cells(tmp_path):
    soffice = soffice_or_skip()
    result, months, totals, types = kpis(SAMPLE, "uci")
    path = build_workbook(result, months, tmp_path / "uci.xlsx")
    report = reconcile.reconcile(path, months, totals, types, soffice)
    # 25 months x 31 KPI columns + 29 Dashboard cells + 6 line types x 2
    assert len(report.checks) == 816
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
    # without a stated period January and June are partial: 6 x 31 + 29 + 12 cells
    assert "KPI cells compared: 227  matched: 227  mismatched: 0  (tolerance 0.005)" in out
    assert "error cells (#REF!, #DIV/0!, #VALUE!, ...): 0" in out
    # 15 headline KPIs, 5 data-quality cells and 3 flag-rule counts on Summary
    assert "Summary cells equal to the cell they copy: 23 of 23" in out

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
