"""The two native charts on the Dashboard, on a made-up fixture.

synthetic_yoy_partial.csv (hand-checked in test_flags.py): 15 months in Monthly
rows 2-16. Net revenue 2023-01 20 (partial: data starts on the 16th), 2023-02
40, 2023-03..10 50, 2023-11 60, 2023-12 100, 2024-01 30, 2024-02 50, 2024-03 15
(partial: data ends on the 10th). Month-over-month growth is n/a for 2023-01
(no month before), 2023-02 (the month before is partial) and 2024-03 (partial);
2023-03 is 50 / 40 - 1 = +25%, 2024-02 is 50 / 30 - 1 = +66.7%.

The LibreOffice test is skipped when LibreOffice is not installed, unless
REQUIRE_LIBREOFFICE=1 (set in CI).
"""
import os
import re
import zipfile
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, LineChart

from kpi_workbook import kpi_sql, reconcile
from kpi_workbook.clean import clean
from kpi_workbook.reader import read_sheet
from kpi_workbook.workbook import (GROWTH_CHART_TITLE, PARTIAL_BAR_COLOUR,
                                   REVENUE_CHART_TITLE, add_charts, build_workbook)

FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_yoy_partial.csv"


@pytest.fixture
def built(tmp_path):
    result = clean(read_sheet(FIXTURE))
    con = kpi_sql.load(result.accepted)
    months = kpi_sql.monthly(con)
    assert [m.month for m in months if m.partial] == ["2023-01", "2024-03"]
    return build_workbook(result, months, tmp_path / "out.xlsx", "test", kpi_sql.period(con))


def charts(path):
    bar, line = load_workbook(path)["Dashboard"]._charts
    return bar, line


def title(chart) -> str:
    return "".join(run.t for p in chart.title.tx.rich.p for run in (p.r or []))


def refs(chart):
    (s,) = chart.series
    cat = s.cat.strRef or s.cat.numRef
    return s.val.numRef.f.replace("'", ""), cat.f.replace("'", "")


def colour(fill) -> str:
    rgb = fill.srgbClr
    return rgb if isinstance(rgb, str) else rgb.val


def line_chart_xml(path) -> str:
    """The chart part that holds the line chart, as written in the .xlsx."""
    with zipfile.ZipFile(path) as z:
        (xml,) = [z.read(n).decode() for n in z.namelist()
                  if n.startswith("xl/charts/chart") and b"<lineChart>" in z.read(n)]
    return xml


def test_bar_chart_of_net_revenue_reads_monthly_column_h(built):
    bar, _ = charts(built)
    assert isinstance(bar, BarChart) and bar.type == "col"
    assert title(bar) == REVENUE_CHART_TITLE == "Net revenue by month (light bar = partial month)"
    assert refs(bar) == ("Monthly!$H$2:$H$16", "Monthly!$A$2:$A$16")
    assert bar.series[0].tx.strRef.f.replace("'", "") == "Monthly!H1"  # "net_revenue"
    # the two partial months, first (index 0) and last (index 14), are lighter
    assert [(p.idx, colour(p.spPr.solidFill)) for p in bar.series[0].dPt] == [
        (0, PARTIAL_BAR_COLOUR), (14, PARTIAL_BAR_COLOUR)]
    assert bar.x_axis.delete is False and bar.y_axis.delete is False
    assert (bar.anchor._from.col, bar.anchor._from.row) == (4, 3)  # E4


def test_line_chart_of_growth_reads_the_chart_column(built):
    _, line = charts(built)
    assert isinstance(line, LineChart)
    assert title(line) == GROWTH_CHART_TITLE == "Month-over-month growth (no point = n/a)"
    assert refs(line) == ("Monthly!$AH$2:$AH$16", "Monthly!$A$2:$A$16")
    (s,) = line.series
    assert s.smooth is False and s.marker.symbol == "circle"
    # LibreOffice skips #N/A only when the chart spans missing points
    assert re.findall(r'<dispBlanksAs val="(\w+)"', line_chart_xml(built)) == ["span"]
    assert line.y_axis.number_format.formatCode == "0%"
    assert (line.anchor._from.col, line.anchor._from.row) == (4, 21)  # E22


def test_chart_column_is_growth_or_na(built):
    ws = load_workbook(built)["Monthly"]
    assert ws["AH1"].value == "mom_growth_chart"
    assert ws["AH2"].value == "=IF(ISNUMBER(K2),K2,NA())"
    assert ws["AH16"].value == "=IF(ISNUMBER(K16),K16,NA())"
    assert ws["K2"].value == "n/a"  # the text a chart would draw as 0%


def test_no_months_no_charts():
    wb = Workbook()
    add_charts(wb.active, wb.create_sheet("Monthly"), [])
    assert wb.active._charts == []


def test_libreoffice_opens_the_file_and_keeps_the_charts(built, tmp_path):
    try:
        soffice = reconcile.find_soffice()
    except reconcile.LibreOfficeNotFound:
        if os.environ.get("REQUIRE_LIBREOFFICE") == "1":
            raise
        pytest.skip("LibreOffice not installed")
    # LibreOffice loads the file, recalculates it and saves it again; a file it
    # had to repair or could not read would fail here or lose its charts
    out = reconcile.recalculate(built, tmp_path / "lo", soffice)
    bar, line = charts(out)
    assert isinstance(bar, BarChart) and isinstance(line, LineChart)
    assert (title(bar), title(line)) == (REVENUE_CHART_TITLE, GROWTH_CHART_TITLE)
    assert refs(bar) == ("Monthly!$H$2:$H$16", "Monthly!$A$2:$A$16")
    assert refs(line) == ("Monthly!$AH$2:$AH$16", "Monthly!$A$2:$A$16")
    monthly = load_workbook(out, data_only=True)["Monthly"]
    ah = {monthly[f"A{r}"].value: monthly[f"AH{r}"].value for r in range(2, 17)}
    assert ah["2023-01"] == ah["2023-02"] == ah["2024-03"] == "#N/A"
    assert ah["2023-03"] == pytest.approx(0.25)
    assert ah["2024-02"] == pytest.approx(50 / 30 - 1)
    assert ah["2023-04"] == pytest.approx(0.0)  # 50 after 50: a real 0%, a point
