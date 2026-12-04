"""The Flags sheet and the flag highlighting on Monthly, on two made-up fixtures.

synthetic_yoy_partial.csv (hand-checked in test_flags.py): 2023-01 (20, partial),
2023-02 40, 2023-03..10 50, 2023-11 60, 2023-12 100, 2024-01 30, 2024-02 50,
2024-03 15 (partial). Month over month flags 2023-03 (+25%), 2023-12 (+66.7%),
2024-01 (-70%) and 2024-02 (+66.7%); year over year flags 2024-02 (50 / 40 - 1
= +25%); median/MAD never has 6 earlier year-over-year changes.

synthetic_flags.csv: the median/MAD worked example of test_flags.py, one line a
month. 2022: 100 every month; 2023: 104, 108, 106, 110, 102, 108, 120, 107. No
month moves 25% on the month before or the year before, but July's +20% against
a median of +7% and MAD of 0.02 scores 0.6745 x 0.13 / 0.02 = 4.384 > 3.5.
"""
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from kpi_workbook import flags, kpi_sql
from kpi_workbook.clean import clean
from kpi_workbook.flags import Point
from kpi_workbook.reader import read_sheet
from kpi_workbook.workbook import (FLAG_HEADERS, NO_FLAGS, _write_flags,
                                   build_workbook)

FIXTURES = Path(__file__).parent / "fixtures"
MOM_TEXT = ("Month over month: unusual when net revenue is at least 25% above or "
            "below the month before.")
YOY_TEXT = ("Year over year: unusual when net revenue is at least 25% above or below "
            "the same month a year earlier.")


def build(tmp_path, name):
    result = clean(read_sheet(FIXTURES / name))
    con = kpi_sql.load(result.accepted)
    path = build_workbook(result, kpi_sql.monthly(con), tmp_path / "out.xlsx", name,
                          kpi_sql.period(con))
    return load_workbook(path)


def rows(ws, first, last, cols=12):
    return [tuple(ws.cell(r, c).value for c in range(1, cols + 1))
            for r in range(first, last + 1)]


def test_flags_sheet_lists_each_flagged_month_with_rule_and_numbers(tmp_path):
    ws = build(tmp_path, "synthetic_yoy_partial.csv")["Flags"]
    assert [c.value for c in ws[1]] == FLAG_HEADERS
    got = rows(ws, 2, 6)
    # month, rule, net revenue, compared with, its revenue
    assert [r[:5] for r in got] == [
        ("2023-03", "mom", 50, "2023-02", 40),
        ("2023-12", "mom", 100, "2023-11", 60),
        ("2024-01", "mom", 30, "2023-12", 100),
        ("2024-02", "mom", 50, "2024-01", 30),
        ("2024-02", "yoy", 50, "2023-02", 40),
    ]
    assert [r[5] for r in got] == pytest.approx([0.25, 100 / 60 - 1, -0.70, 50 / 30 - 1,
                                                 0.25])
    assert all(r[6:9] == (None, None, None) for r in got)  # median/MAD only
    assert [r[9] for r in got] == [0.25] * 5
    assert got[0][10] == "50.00 against 40.00 in 2023-02: +25.0%, limit 25%"
    assert got[2][10] == "30.00 against 100.00 in 2023-12: -70.0%, limit 25%"
    assert got[4][10] == "50.00 against 40.00 in 2023-02: +25.0%, limit 25%"
    assert [r[11] for r in got] == [MOM_TEXT] * 4 + [YOY_TEXT]
    assert ws["A7"].value is None  # nothing else is listed
    # counts per rule, two rows below the list (15 months, 2 partial)
    assert rows(ws, 8, 11, 6) == [
        ("rule", "unusual", "normal", "not enough history", "not comparable",
         "partial month"),
        ("mom", 4, 8, 0, 1, 2),
        ("yoy", 1, 0, 11, 1, 2),
        ("mad", 0, 0, 12, 1, 2),
    ]
    assert ws["G9"].value == MOM_TEXT and ws["G11"].value == flags.rule_text("mad")


def test_monthly_flag_column_and_highlight_ranges(tmp_path):
    ws = build(tmp_path, "synthetic_yoy_partial.csv")["Monthly"]
    # 15 months 2023-01..2024-03 in rows 2-16; flags listed in Flags rows 2-6
    assert ws["AG1"].value == "flags" and ws["AH1"].value == "mom_growth_chart"
    assert ws.max_column == 34  # AH: growth for the Dashboard chart
    assert ws["AG2"].value == "=COUNTIF(Flags!$A$2:$A$6,A2)"
    assert ws["AG15"].value == "=COUNTIF(Flags!$A$2:$A$6,A15)"
    assert ws["A15"].value == "2024-02"  # the month two rules flag
    (cf,) = list(ws.conditional_formatting)
    assert str(cf.sqref) == "A2:A16 H2:H16 AG2:AG16"
    (rule,) = cf.rules
    assert rule.type == "expression" and rule.formula == ["$AG2>0"]
    assert rule.dxf.fill.fgColor.rgb.endswith("FFEB9C")


def test_median_mad_flag_shows_median_mad_and_score(tmp_path):
    wb = build(tmp_path, "synthetic_flags.csv")
    ws = wb["Flags"]
    (row,) = rows(ws, 2, 2)
    assert row[:5] == ("2023-07", "mad", 120, "2022-07", 100)
    assert row[5] == pytest.approx(0.20)
    assert row[6] == pytest.approx(0.07) and row[7] == pytest.approx(0.02)
    assert row[8] == pytest.approx(4.384, abs=0.001)
    assert row[9] == 3.5
    assert row[10] == "change +20.0%, median +7.0%, MAD 0.0200, score +4.38, limit 3.5"
    assert row[11] == flags.rule_text("mad")
    assert ws["A3"].value is None
    # 20 full months: mom tests 19, yoy 8, mad 2 (July and August)
    assert rows(ws, 5, 7, 6) == [("mom", 0, 19, 1, 0, 0), ("yoy", 0, 8, 12, 0, 0),
                                 ("mad", 1, 1, 18, 0, 0)]
    monthly = wb["Monthly"]
    assert monthly["A20"].value == "2023-07"
    assert monthly["AG20"].value == "=COUNTIF(Flags!$A$2:$A$2,A20)"
    (cf,) = list(monthly.conditional_formatting)
    assert str(cf.sqref) == "A2:A21 H2:H21 AG2:AG21"


def test_no_flag_writes_a_sentence_not_an_empty_sheet():
    ws = Workbook().active
    series = [Point("2024-01", 100), Point("2024-02", 110), Point("2024-03", 100)]
    assert _write_flags(ws, series, flags.all_flags(series)) == 1
    assert ws["A2"].value == NO_FLAGS
    assert [ws.cell(5, c).value for c in range(1, 7)] == ["mom", 0, 2, 1, 0, 0]


def test_unusual_months_order_and_base_month():
    s = [Point(f"2024-{m:02d}", v) for m, v in zip(range(1, 5), (100, 200, 100, 100))]
    got = flags.unusual_months(s, flags.all_flags(s))
    # +100% then -50%, each against the month before
    assert [(g.flag.month, g.flag.rule, g.base_month, g.base_value) for g in got] == [
        ("2024-02", "mom", "2024-01", 100), ("2024-03", "mom", "2024-02", 200)]
