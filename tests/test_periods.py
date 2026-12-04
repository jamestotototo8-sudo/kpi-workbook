"""Partial months and year-over-year growth, worked out by hand.

tests/fixtures/synthetic_yoy_partial.csv (made up): one product line a month,
from 2023-01-16 to 2024-03-10. Net revenue per month (quantity x price):

    2023-01  20   (2 x 10, data starts on the 16th: 16 of 31 days, partial)
    2023-02  40   2023-03..2023-10  50 each   2023-11  60   2023-12 100
    2024-01  30   2024-02  50 (29 days, a leap year)
    2024-03  15   (1 x 15, data ends on the 10th: 10 of 31 days, partial)

Month-over-month growth (n/a when either month is partial):
    2023-01 n/a (first month), 2023-02 n/a (January partial),
    2023-03 50/40 - 1 = 0.25, 2023-11 60/50 - 1 = 0.20,
    2023-12 100/60 - 1 = 0.666667, 2024-01 30/100 - 1 = -0.70,
    2024-02 50/30 - 1 = 0.666667, 2024-03 n/a (partial; would be 15/50 - 1 = -0.70)
Year-over-year growth (same month a year earlier; n/a when either is partial):
    2023 months: n/a, no month 12 months earlier
    2024-01 n/a: 2023-01 is partial (it would be 30/20 - 1 = +0.50)
    2024-02 50/40 - 1 = 0.25
    2024-03 n/a: partial (it would be 15/50 - 1 = -0.70)
Latest full month: 2024-02, MoM 0.666667, YoY 0.25.

With the period stated as 2023-01-01 to 2024-03-31 every month is full, and
the comparisons the partial rule blocks come back: 2023-02 MoM 40/20 - 1 = 1.0,
2024-01 YoY 0.50, 2024-03 MoM and YoY -0.70.
"""
import os
from datetime import date, datetime
from pathlib import Path

import pytest
from openpyxl import load_workbook

from kpi_workbook import kpi_sql, reconcile
from kpi_workbook.clean import clean
from kpi_workbook.cli import main
from kpi_workbook.reader import read_sheet
from kpi_workbook.validate import SaleLine
from kpi_workbook.workbook import build_workbook

FIXTURES = Path(__file__).parent / "fixtures"
YOY = FIXTURES / "synthetic_yoy_partial.csv"
SHORT = FIXTURES / "synthetic_kpi_lines.csv"  # 2024-01-03 to 2024-06-06, 6 months

MONTHS = ["2023-01", "2023-02", "2023-03", "2023-04", "2023-05", "2023-06", "2023-07",
          "2023-08", "2023-09", "2023-10", "2023-11", "2023-12", "2024-01", "2024-02",
          "2024-03"]


def months_of(path, start=None, end=None):
    result = clean(read_sheet(path))
    con = kpi_sql.load(result.accepted, start, end)
    return result, con, kpi_sql.monthly(con)


def test_first_and_last_month_are_partial_with_their_days():
    _, con, months = months_of(YOY)
    assert [m.month for m in months] == MONTHS
    assert kpi_sql.period(con) == kpi_sql.Period(date(2023, 1, 16), date(2024, 3, 10), False)
    status = {m.month: (m.days_covered, m.days_in_month, m.month_status) for m in months}
    assert status["2023-01"] == (16, 31, "partial")
    assert status["2023-02"] == (28, 28, "full")
    assert status["2024-02"] == (29, 29, "full")
    assert status["2024-03"] == (10, 31, "partial")
    assert [m.month for m in months if m.partial] == ["2023-01", "2024-03"]
    # partial months are still shown with their revenue
    assert (months[0].net_revenue, months[-1].net_revenue) == (20, 15)


def test_growth_skips_partial_months():
    _, _, months = months_of(YOY)
    mom = {m.month: m.mom_growth for m in months}
    yoy = {m.month: m.yoy_growth for m in months}
    assert mom["2023-01"] is None and mom["2023-02"] is None and mom["2024-03"] is None
    assert [mom[k] for k in ("2023-03", "2023-11", "2023-12", "2024-01", "2024-02")] == \
        pytest.approx([0.25, 0.20, 100 / 60 - 1, -0.70, 50 / 30 - 1])
    assert all(yoy[k] is None for k in MONTHS[:12])  # no month 12 months earlier
    assert yoy["2024-01"] is None   # 2023-01 is partial
    assert yoy["2024-02"] == pytest.approx(0.25)
    assert yoy["2024-03"] is None   # partial
    latest = kpi_sql.latest_full_month(months)
    assert latest.month == "2024-02"
    assert (latest.mom_growth, latest.yoy_growth) == pytest.approx((50 / 30 - 1, 0.25))


def test_a_stated_period_makes_the_edge_months_full():
    _, con, months = months_of(YOY, date(2023, 1, 1), date(2024, 3, 31))
    assert kpi_sql.period(con).stated
    assert not any(m.partial for m in months)
    got = {m.month: m for m in months}
    assert got["2023-02"].mom_growth == pytest.approx(1.0)
    assert got["2024-01"].yoy_growth == pytest.approx(0.50)
    assert (got["2024-03"].mom_growth, got["2024-03"].yoy_growth) == pytest.approx(
        (-0.70, -0.70))


def test_a_stated_period_longer_than_the_data_adds_empty_full_months():
    _, _, months = months_of(YOY, date(2022, 12, 1), date(2024, 4, 30))
    assert [m.month for m in months][:2] == ["2022-12", "2023-01"]
    assert months[-1].month == "2024-04"
    assert (months[0].net_revenue, months[0].month_status) == (0, "full")
    assert months[1].mom_growth is None   # after a month with zero revenue


def test_a_stated_period_must_not_cut_off_lines():
    result = clean(read_sheet(YOY))
    with pytest.raises(ValueError, match="after the first order date 2023-01-16"):
        kpi_sql.load(result.accepted, date(2023, 2, 1), None)
    with pytest.raises(ValueError, match="before the last order date 2024-03-10"):
        kpi_sql.load(result.accepted, None, date(2024, 2, 29))


def test_under_12_months_of_history_gives_no_year_over_year_growth():
    # the six-month fixture, without a stated period: January starts on the 3rd
    # (29 of 31 days) and June ends on the 6th (6 of 30 days)
    _, _, months = months_of(SHORT)
    assert [(m.month, m.days_covered, m.month_status) for m in months] == [
        ("2024-01", 29, "partial"), ("2024-02", 29, "full"), ("2024-03", 31, "full"),
        ("2024-04", 30, "full"), ("2024-05", 31, "full"), ("2024-06", 6, "partial")]
    assert all(m.yoy_growth is None for m in months)
    # February is not compared with a partial January; March is (41.50/93 - 1)
    assert months[1].mom_growth is None
    assert months[2].mom_growth == pytest.approx(41.50 / 93 - 1)
    assert kpi_sql.latest_full_month(months).month == "2024-05"


def line(row, when):
    return SaleLine(row=row, order_id=f"O{row}", order_date=when, customer_id="A",
                    product_id="P1", description="made-up", quantity=1, unit_price=10.0,
                    unit_cost=None, country="UK")


def test_a_single_partial_month_has_no_full_month():
    con = kpi_sql.load([line(2, datetime(2024, 5, 10, 9)), line(3, datetime(2024, 5, 20, 9))])
    (may,) = kpi_sql.monthly(con)
    assert (may.days_covered, may.days_in_month, may.month_status) == (11, 31, "partial")
    assert may.mom_growth is None and may.yoy_growth is None
    assert kpi_sql.latest_full_month([may]) is None


def test_no_lines_and_no_period_gives_no_months():
    con = kpi_sql.load([])
    assert kpi_sql.period(con) is None and kpi_sql.monthly(con) == []


def test_monthly_columns_are_formulas_over_the_period_cells(tmp_path):
    result, con, months = months_of(YOY)
    path = build_workbook(result, months, tmp_path / "y.xlsx", "y", kpi_sql.period(con))
    wb = load_workbook(path)
    ws, dash = wb["Monthly"], wb["Dashboard"]
    assert [ws.cell(1, c).value for c in range(24, 28)] == [
        "yoy_growth", "days_in_month", "days_covered", "month_status"]
    assert ws["X13"].value == "n/a"  # 2023-12: no month 12 rows up
    assert ws["X14"].value == '=IF(OR(AA14<>"full",AA2<>"full",H2<=0),"n/a",H14/H2-1)'
    assert ws["Y2"].value == "=DAY((DATE(VALUE(LEFT(A2,4)),VALUE(RIGHT(A2,2))+1,1)-1))"
    assert ws["Z2"].value == ("=MIN((DATE(VALUE(LEFT(A2,4)),VALUE(RIGHT(A2,2))+1,1)-1),"
                              "Dashboard!$B$30)-MAX(DATE(VALUE(LEFT(A2,4)),"
                              "VALUE(RIGHT(A2,2)),1),Dashboard!$B$29)+1")
    assert ws["AA2"].value == '=IF(Z2<Y2,"partial","full")'
    # partial months are shaded so they stand out
    assert ws["A2"].fill.fgColor.rgb.endswith("FCE4D6")
    assert ws["A3"].fill.fill_type is None
    assert (dash["A29"].value, dash["B29"].value) == ("Period start", datetime(2023, 1, 16))
    assert (dash["A30"].value, dash["B30"].value) == ("Period end", datetime(2024, 3, 10))
    assert "first and last order date" in dash["C29"].value
    assert dash["B27"].value == ('=IF(Monthly!AA16="full",Monthly!A16,'
                                 'IF(Monthly!AA15="full",Monthly!A15,"n/a"))')
    assert dash["A28"].value == "Year-over-year growth, latest full month"
    assert dash["B28"].value.startswith('=IF(Monthly!AA16="full",Monthly!X16,')


def test_yoy_fixture_recalculates_to_the_hand_checked_values(tmp_path):
    try:
        soffice = reconcile.find_soffice()
    except reconcile.LibreOfficeNotFound:
        if os.environ.get("REQUIRE_LIBREOFFICE") == "1":
            raise
        pytest.skip("LibreOffice not installed")
    result, con, months = months_of(YOY)
    path = build_workbook(result, months, tmp_path / "book" / "y.xlsx", "y",
                          kpi_sql.period(con))
    out = reconcile.recalculate(path, tmp_path / "calc", soffice)
    wb = load_workbook(out, data_only=True)
    ws, dash = wb["Monthly"], wb["Dashboard"]
    # month, net revenue, MoM, YoY, days in month, days covered, status
    rows = {ws[f"A{r}"].value: (ws[f"H{r}"].value, ws[f"K{r}"].value, ws[f"X{r}"].value,
                                ws[f"Y{r}"].value, ws[f"Z{r}"].value, ws[f"AA{r}"].value)
            for r in range(2, 17)}
    assert rows["2023-01"] == (20, "n/a", "n/a", 31, 16, "partial")
    assert rows["2023-02"] == (40, "n/a", "n/a", 28, 28, "full")
    assert rows["2023-03"][1] == pytest.approx(0.25)
    assert rows["2024-01"][1:] == (pytest.approx(-0.70), "n/a", 31, 31, "full")
    assert rows["2024-02"][1:] == (pytest.approx(50 / 30 - 1), pytest.approx(0.25), 29, 29,
                                   "full")
    assert rows["2024-03"] == (15, "n/a", "n/a", 31, 10, "partial")
    assert dash["B27"].value == "2024-02"
    assert (dash["B14"].value, dash["B28"].value) == pytest.approx((50 / 30 - 1, 0.25))
    report = reconcile.compare(out, months, kpi_sql.totals(con), kpi_sql.line_type_totals(con))
    # 15 months x 26 + 24 Dashboard + 6 line types x 2
    assert (len(report.checks), report.matched, report.error_cells) == (426, 426, [])


def test_build_prints_the_period_and_growth_of_the_latest_full_month(tmp_path, capsys):
    assert main(["build", str(YOY), "-o", str(tmp_path / "y.xlsx")]) == 0
    out = capsys.readouterr().out
    assert ("period: 2023-01-16 to 2024-03-10 (first to last order date)  partial months: "
            "2023-01 (16 of 31 days, net revenue 20.00), 2024-03 (10 of 31 days, "
            "net revenue 15.00)") in out
    assert ("latest full month: 2024-02 (net revenue 50.00)  month-over-month growth: 66.7%  "
            "year-over-year growth: 25.0%") in out
    assert main(["build", str(YOY), "-o", str(tmp_path / "s.xlsx"), "--period-start",
                 "2023-01-01", "--period-end", "2024-03-31"]) == 0
    out = capsys.readouterr().out
    assert "period: 2023-01-01 to 2024-03-31 (stated)  partial months: none" in out
    assert ("latest full month: 2024-03 (net revenue 15.00)  month-over-month growth: -70.0%  "
            "year-over-year growth: -70.0%") in out


def test_build_refuses_a_period_that_cuts_off_lines(tmp_path, capsys):
    assert main(["build", str(YOY), "-o", str(tmp_path / "y.xlsx"),
                 "--period-end", "2024-02-29"]) == 2
    assert "period end 2024-02-29 is before the last order date 2024-03-10" in \
        capsys.readouterr().err
    assert not (tmp_path / "y.xlsx").exists()
