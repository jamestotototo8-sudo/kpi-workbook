"""Unusual-month flag rules on small series worked out by hand.

Defaults: month over month and year over year are unusual at a change of 25%
or more either way; the median/MAD rule at a robust score above 3.5 either
way, with at least 6 earlier year-over-year changes and MAD never below 0.01.
Score = 0.6745 x (change - median) / max(MAD, 0.01).
"""
from pathlib import Path

import pytest

from kpi_workbook import flags, kpi_sql
from kpi_workbook.clean import clean
from kpi_workbook.flags import (NORMAL, NOT_COMPARABLE, NOT_ENOUGH_HISTORY, PARTIAL,
                                UNUSUAL, Point)
from kpi_workbook.reader import read_sheet

FIXTURES = Path(__file__).parent / "fixtures"


def months(start_year: int, n: int, start_month: int = 1) -> list[str]:
    out = []
    y, m = start_year, start_month
    for _ in range(n):
        out.append(f"{y}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def series(values, start_year=2022, partial=()):
    return [Point(mo, v, mo in partial) for mo, v in zip(months(start_year, len(values)), values)]


def statuses(result):
    return {f.month: f.status for f in result}


# --- rule 1: month over month -------------------------------------------------

def test_mom_hand_checked_with_partial_and_zero_months():
    # 2024-01 partial 20, then 100, 130, 120, 0, 50, and a partial 2024-07 of 10
    s = series([20, 100, 130, 120, 0, 50, 10], 2024, partial=("2024-01", "2024-07"))
    got = flags.mom_flags(s)
    assert statuses(got) == {
        "2024-01": PARTIAL,          # the month itself is partial
        "2024-02": NOT_COMPARABLE,   # January is partial
        "2024-03": UNUSUAL,          # 130 / 100 - 1 = +30%
        "2024-04": NORMAL,           # 120 / 130 - 1 = -7.7%
        "2024-05": UNUSUAL,          # 0 / 120 - 1 = -100%
        "2024-06": NOT_COMPARABLE,   # May has zero revenue: no % change
        "2024-07": PARTIAL,
    }
    assert got[2].change == pytest.approx(0.30)
    assert got[3].change == pytest.approx(-10 / 130)
    assert got[4].change == pytest.approx(-1.0)
    assert "+30.0%" in got[2].reason and "2024-02" in got[2].reason


def test_mom_first_month_has_not_enough_history_and_limit_is_inclusive():
    got = flags.mom_flags(series([100, 125, 100]))
    assert got[0].status == NOT_ENOUGH_HISTORY
    assert got[1].change == 0.25 and got[1].status == UNUSUAL  # exactly 25% counts
    assert got[2].status == NORMAL  # 100 / 125 - 1 = -20%


def test_months_must_be_consecutive():
    with pytest.raises(ValueError, match="2024-01 is followed by 2024-03"):
        flags.mom_flags([Point("2024-01", 1), Point("2024-03", 1)])


# --- the reason for rule 2: a seasonal peak ------------------------------------

def test_seasonal_peak_is_unusual_month_over_month_but_not_year_over_year():
    # 2022: 100 a month, December 200. 2023: 10% more in every month (110, December 220).
    s = series([100] * 11 + [200] + [110] * 11 + [220])
    mom = statuses(flags.mom_flags(s))
    yoy = flags.yoy_flags(s)
    # MoM: December +100%, January 110 / 200 - 1 = -45%, December 2023 +100%
    assert [m for m, st in mom.items() if st == UNUSUAL] == ["2022-12", "2023-01", "2023-12"]
    # YoY: 2022 has no year before; every 2023 month is +10%, normal
    assert all(f.status == NOT_ENOUGH_HISTORY for f in yoy[:12])
    assert all(f.status == NORMAL and f.change == pytest.approx(0.10) for f in yoy[12:])


def test_yoy_partial_base_and_zero_base_are_not_comparable():
    # 2022-01 partial, 2022-02 zero; 2023-01..03 are 100 each; 2023-03 against 2022-03 (50)
    values = [40, 0, 50] + [60] * 9 + [100, 100, 100]
    got = flags.yoy_flags(series(values, partial=("2022-01",)))
    assert got[12].status == NOT_COMPARABLE and "partial" in got[12].reason
    assert got[13].status == NOT_COMPARABLE and "0.00" in got[13].reason
    assert got[14].status == UNUSUAL and got[14].change == pytest.approx(1.0)  # 100/50 - 1


def test_twelve_months_is_too_short_for_year_over_year():
    got = flags.yoy_flags(series([100] * 12))
    assert {f.status for f in got} == {NOT_ENOUGH_HISTORY}


# --- rule 3: median / MAD on the year-over-year change ---------------------------

def test_mad_flags_a_jump_that_the_fixed_yoy_limit_misses():
    # 2022: 100 every month. 2023 Jan-Jun: 104, 108, 106, 110, 102, 108
    # (YoY +4, +8, +6, +10, +2, +8%), July 120 (+20%), August 107 (+7%).
    s = series([100] * 12 + [104, 108, 106, 110, 102, 108, 120, 107])
    mad = flags.mad_flags(s)
    yoy = flags.yoy_flags(s)
    # 2022: no YoY change. Jan-Jun 2023: 0 to 5 earlier changes, 6 needed.
    assert all(f.status == NOT_ENOUGH_HISTORY for f in mad[:18])
    assert "5 earlier year-over-year changes, 6 needed" in mad[17].reason
    # July: history .02 .04 .06 .08 .08 .10 -> median .07;
    # deviations .05 .03 .01 .01 .01 .03 -> sorted .01 .01 .01 .03 .03 .05 -> MAD .02;
    # score = 0.6745 x (.20 - .07) / .02 = 4.384 > 3.5
    jul = mad[18]
    assert jul.median == pytest.approx(0.07) and jul.mad == pytest.approx(0.02)
    assert jul.score == pytest.approx(4.384, abs=0.001)
    assert jul.status == UNUSUAL
    assert yoy[18].status == NORMAL  # +20% is under the fixed 25% limit
    # August: history now also has .20 -> median .08; deviations
    # .04 0 .02 .02 .06 0 .12 -> MAD .02; score = 0.6745 x (.07 - .08) / .02 = -0.337
    aug = mad[19]
    assert aug.median == pytest.approx(0.08) and aug.mad == pytest.approx(0.02)
    assert aug.score == pytest.approx(-0.337, abs=0.001)
    assert aug.status == NORMAL


def test_mad_of_zero_uses_the_floor():
    # 2022: 100 every month; 2023 Jan-Jun: 110 each (+10%), so every earlier
    # change is the same and MAD = 0. July 111 (+11%), August 116 (+16%), September 110.
    s = series([100] * 12 + [110] * 6 + [111, 116, 110])
    mad = flags.mad_flags(s)
    jul, aug, sep = mad[18], mad[19], mad[20]
    # July: median .10, MAD 0 -> floor .01; score = 0.6745 x .01 / .01 = 0.6745
    assert jul.mad == pytest.approx(0.0, abs=1e-12)
    assert jul.score == pytest.approx(0.6745)
    assert jul.status == NORMAL
    assert "floor 0.01 used" in jul.reason
    # August: history six .10 and one .11 -> median .10, MAD 0;
    # score = 0.6745 x .06 / .01 = 4.047 > 3.5
    assert aug.median == pytest.approx(0.10) and aug.mad == pytest.approx(0.0, abs=1e-12)
    assert aug.score == pytest.approx(4.047, abs=0.001)
    assert aug.status == UNUSUAL
    # September is back at +10%: score 0
    assert sep.score == pytest.approx(0.0, abs=1e-9) and sep.status == NORMAL


def test_mad_without_a_floor_would_flag_a_one_point_wobble():
    s = series([100] * 12 + [110] * 6 + [111])
    with_floor = flags.mad_flags(s)[18]
    tiny_floor = flags.mad_flags(s, floor=1e-9)[18]
    assert with_floor.status == NORMAL
    assert tiny_floor.status == UNUSUAL


def test_mad_short_history_is_not_enough_history():
    # 18 months: 6 YoY changes exist, but the 6th has only 5 before it
    got = flags.mad_flags(series([100] * 12 + [130, 90, 100, 100, 100, 200]))
    assert {f.status for f in got} == {NOT_ENOUGH_HISTORY}
    # while the fixed YoY rule already flags +30%, -10% normal, and +100%
    yoy = statuses(flags.yoy_flags(series([100] * 12 + [130, 90, 100, 100, 100, 200])))
    assert [m for m, st in yoy.items() if st == UNUSUAL] == ["2023-01", "2023-06"]


def test_mad_skips_partial_months_and_keeps_them_out_of_the_history():
    # 2023-07 is partial (30); its YoY change is not tested and not in the history,
    # so August still sees only the six Jan-Jun changes as in the test above.
    values = [100] * 12 + [104, 108, 106, 110, 102, 108, 30, 120]
    got = flags.mad_flags(series(values, partial=("2023-07",)))
    assert got[18].status == PARTIAL
    assert got[19].median == pytest.approx(0.07) and got[19].mad == pytest.approx(0.02)
    assert got[19].status == UNUSUAL


# --- the rules on the SQL monthly series ------------------------------------------

def test_rules_on_the_partial_month_fixture():
    """synthetic_yoy_partial.csv (see test_periods.py): 2023-01 (20, partial),
    2023-02 40, 2023-03..10 50, 2023-11 60, 2023-12 100, 2024-01 30,
    2024-02 50, 2024-03 15 (partial)."""
    result = clean(read_sheet(FIXTURES / "synthetic_yoy_partial.csv"))
    s = flags.series_from_months(kpi_sql.monthly(kpi_sql.load(result.accepted)))
    got = flags.all_flags(s)
    mom = statuses(got["mom"])
    assert mom["2023-01"] == PARTIAL and mom["2023-02"] == NOT_COMPARABLE
    assert mom["2024-03"] == PARTIAL
    # +25% (50/40), +66.7% (100/60), -70% (30/100), +66.7% (50/30)
    assert [m for m, st in mom.items() if st == UNUSUAL] == [
        "2023-03", "2023-12", "2024-01", "2024-02"]
    assert mom["2023-11"] == NORMAL  # 60/50 - 1 = +20%
    yoy = statuses(got["yoy"])
    assert yoy["2024-01"] == NOT_COMPARABLE  # 2023-01 is partial
    assert yoy["2024-02"] == UNUSUAL         # 50/40 - 1 = +25%
    assert yoy["2024-03"] == PARTIAL
    assert yoy["2023-01"] == PARTIAL         # partial is checked before history
    assert all(yoy[m] == NOT_ENOUGH_HISTORY for m in yoy
               if m.startswith("2023") and m != "2023-01")
    # only one YoY change exists, so the MAD rule never has enough history
    assert set(statuses(got["mad"]).values()) == {NOT_ENOUGH_HISTORY, PARTIAL,
                                                  NOT_COMPARABLE}


def test_rule_text_states_the_limits():
    assert "at least 25%" in flags.rule_text("mom")
    assert "same month a year earlier" in flags.rule_text("yoy")
    assert "3.5" in flags.rule_text("mad") and "at least 6" in flags.rule_text("mad")
    with pytest.raises(ValueError):
        flags.rule_text("other")


def test_command_prints_a_row_per_month(capsys):
    assert flags.main([str(FIXTURES / "synthetic_yoy_partial.csv")]) == 0
    out = capsys.readouterr().out
    assert "2024-02" in out and "UNUSUAL" in out
    assert "mom: unusual 4  normal 8  not enough history 0  not comparable 1  " \
           "partial month 2  unusual months: 2023-03, 2023-12, 2024-01, 2024-02" in out
