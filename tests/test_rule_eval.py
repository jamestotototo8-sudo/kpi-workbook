"""Rule evaluation on a small made-up series worked out by hand.

The series: 48 months, 2021-01 to 2024-12, net revenue 100 every month except
each December at 150 (a seasonal peak) and 2024-03 at 50 (a shock).

A calendar month is "recurring" for a rule when the rule flags it in more than
half of the years it tested it, and it tested it in at least 3 years.

Month over month (25%): 47 months tested (2021-01 has no month before).
  Flags: the 4 Decembers (150/100 = +50%), 2022-01, 2023-01, 2024-01
  (100/150 = -33.3%), 2024-03 (50/100 = -50%), 2024-04 (100/50 = +100%): 9.
  Per 100 months: 9 / 47 x 100 = 19.1.
  December flagged in 4 of 4 tested years, January in 3 of 3 (2021-01 is not
  tested): both recurring. March and April 1 of 4: not recurring.
  Seasonal flags 7 of 9 = 77.8%. Shock 2024-03 and 2024-04 both caught.
Year over year (25%): 36 months tested (2022-01 onwards). Every change is 0
  except 2024-03 (50/100 = -50%): 1 flag, 1 / 36 x 100 = 2.8 per 100.
  March flagged in 1 of 3 years: not recurring; seasonal share 0%.
  2024-04 is 100 against 100: not caught.
Median/MAD: YoY changes start in 2022-01; the first 6 lack history, so 30
  months are tested (2022-07 to 2024-12). Earlier changes are all 0, so the
  median is 0, MAD 0 (floor 0.01): 2024-03 scores 0.6745 x -0.5 / 0.01 =
  -33.7, unusual. 2024-04 changes 0 and scores 0. 1 flag, 1 / 30 x 100 = 3.3.
  March is tested in only 2 years (2023, 2024), so it cannot be recurring.
"""
import pytest

from kpi_workbook import cli, rule_eval
from kpi_workbook.flags import NORMAL, NOT_ENOUGH_HISTORY, UNUSUAL, Flag, Point, all_flags
from kpi_workbook.rule_eval import Series

SHOCK = ("2024-03", "2024-04")


def made_up_series(code="X"):
    points = []
    for year in (2021, 2022, 2023, 2024):
        for mon in range(1, 13):
            month = f"{year}-{mon:02d}"
            value = 150 if mon == 12 else 50 if month == "2024-03" else 100
            points.append(Point(month, value))
    return Series(code, "made-up shop", points)


def test_month_over_month_counts_seasonal_flags():
    r = rule_eval.evaluate_series(made_up_series(), SHOCK)["mom"]
    assert r.tested == 47
    assert r.flagged == ["2021-12", "2022-01", "2022-12", "2023-01", "2023-12", "2024-01",
                         "2024-03", "2024-04", "2024-12"]
    assert r.per_100 == pytest.approx(900 / 47)
    assert r.recurring == [1, 12]
    assert r.seasonal_flags == 7
    assert r.seasonal_share == pytest.approx(7 / 9)
    assert r.shocks == {"2024-03": True, "2024-04": True}


def test_year_over_year_ignores_the_season():
    r = rule_eval.evaluate_series(made_up_series(), SHOCK)["yoy"]
    assert r.tested == 36
    assert r.flagged == ["2024-03"]
    assert r.per_100 == pytest.approx(100 / 36)
    assert r.recurring == []          # March: 1 of 3 years
    assert r.seasonal_share == 0
    assert r.shocks == {"2024-03": True, "2024-04": False}


def test_median_mad_needs_six_changes_before_testing():
    r = rule_eval.evaluate_series(made_up_series(), SHOCK)["mad"]
    assert r.tested == 30
    assert r.flagged == ["2024-03"]
    assert r.per_100 == pytest.approx(100 / 30)
    assert r.recurring == []          # March tested in 2 years only
    assert r.seasonal_share == 0
    assert r.shocks == {"2024-03": True, "2024-04": False}


def test_recurring_needs_more_than_half_and_three_years():
    def flags_for(statuses):  # March of 2020, 2021, ... with the given results
        return [Flag(f"{2020 + i}-03", "mom", st) for i, st in enumerate(statuses)]

    half = rule_eval.evaluate_rule("mom", flags_for([UNUSUAL, UNUSUAL, NORMAL, NORMAL]))
    assert half.recurring == [] and half.seasonal_flags == 0      # 2 of 4: not more
    most = rule_eval.evaluate_rule("mom", flags_for([UNUSUAL, UNUSUAL, UNUSUAL, NORMAL]))
    assert most.recurring == [3] and most.seasonal_flags == 3     # 3 of 4
    short = rule_eval.evaluate_rule("mom", flags_for([UNUSUAL, UNUSUAL]))
    assert short.recurring == []                                  # 2 of 2, but 2 years
    untested = flags_for([UNUSUAL, UNUSUAL, UNUSUAL]) + [
        Flag("2023-03", "mom", NOT_ENOUGH_HISTORY)]
    assert rule_eval.evaluate_rule("mom", untested).tested == 3   # untested not counted


def test_no_flags_gives_no_seasonal_share():
    flat = Series("F", "flat", [Point(f"2023-{m:02d}", 100) for m in range(1, 13)])
    r = rule_eval.evaluate_rule("mom", all_flags(flat.points)["mom"], SHOCK)
    assert r.tested == 11 and r.flagged == []
    assert r.per_100 == 0 and r.seasonal_share is None
    assert r.shocks == {"2024-03": False, "2024-04": False}  # not in the data


def test_summary_pools_counts_over_series():
    per = [rule_eval.evaluate_series(made_up_series(c), SHOCK) for c in ("A", "B")]
    mom = rule_eval.summarise(per, SHOCK)[0]
    assert (mom.rule, mom.series, mom.tested, mom.flagged, mom.seasonal_flags) == \
        ("mom", 2, 94, 18, 14)
    assert mom.per_100 == pytest.approx(1800 / 94)
    assert mom.seasonal_share == pytest.approx(14 / 18)
    assert mom.shocks_caught == {"2024-03": 2, "2024-04": 2}
    assert rule_eval.flags_by_year([p["mom"] for p in per]) == {
        "2021": 2, "2022": 4, "2023": 4, "2024": 8}


def write_csv(path, series_list, blank=None):
    rows = ["series,kind_of_business,month,sales_musd,preliminary"]
    for s in series_list:
        for p in s.points:
            value = "" if (s.code, p.month) == blank else f"{p.value:g}"
            rows.append(f'{s.code},"{s.label}",{p.month},{value},0')
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def test_read_series_and_cli_report(tmp_path, capsys):
    path = tmp_path / "long.csv"
    write_csv(path, [made_up_series("A"), made_up_series("B")])
    got = rule_eval.read_series(path)
    assert [s.code for s in got] == ["A", "B"]
    assert got[0].points == made_up_series("A").points

    assert cli.main(["evaluate-rules", str(path), "--shock-months", "2024-03,2024-04"]) == 0
    out = capsys.readouterr().out
    assert "2 series, 2021-01 to 2024-12" in out
    assert "| month over month, 25% | 94 | 18 | 19.1 | 14 (77.8%) | 2 of 2 | 2 of 2 |" in out
    assert "| year over year, 25% | 72 | 2 | 2.8 | 0 (0.0%) | 2 of 2 | 0 of 2 |" in out
    assert "| median/MAD on YoY change, 3.5 | 60 | 2 | 3.3 | 0 (0.0%) | 2 of 2 | 0 of 2 |" in out
    assert "| A made-up shop | 19.1 | 77.8% | Jan, Dec | yes | yes |" in out
    assert "- month over month, 25%: 2021 2, 2022 4, 2023 4, 2024 8" in out


def test_blank_value_stops_the_run(tmp_path):
    path = tmp_path / "gap.csv"
    write_csv(path, [made_up_series("A")], blank=("A", "2023-05"))
    with pytest.raises(ValueError, match="no value for 2023-05"):
        rule_eval.read_series(path)


def test_committed_census_extract_runs():
    series = rule_eval.read_series(rule_eval.DEFAULT_CENSUS)
    assert len(series) == 14
    assert all(len(s.points) == 417 for s in series)
    summary = rule_eval.summarise([rule_eval.evaluate_series(s) for s in series])
    # months tested: 416, 405 and 399 per series (1, 12 and 18 months of history)
    assert [s.tested for s in summary] == [14 * 416, 14 * 405, 14 * 399]


def test_missing_census_file_exits_2_with_a_hint(tmp_path, capsys):
    # What an installed wheel sees: the default path points into a checkout
    # of the repository, which is not there.
    missing = tmp_path / "data" / "sample" / "census_mrts_nsa.csv"
    assert cli.main(["evaluate-rules", str(missing)]) == 2
    err = capsys.readouterr().err
    assert f"no such file: {missing}" in err
    assert "Give the Census CSV as the first argument" in err
