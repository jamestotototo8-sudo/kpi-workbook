"""Unusual-month flags: three stated rules on a monthly net revenue series.

Each rule looks at one month at a time and gives one of five results:

- ``unusual``             the rule's limit is crossed
- ``normal``              the rule could be applied and the limit is not crossed
- ``not enough history``  the earlier months the rule needs are not in the data
- ``not comparable``      the month it is compared with is partial, or its
                          revenue is zero or negative, so a % change means nothing
- ``partial month``       the month itself is partial and is not tested

The rules (defaults in brackets; each can be changed by the caller):

1. **Month over month** (``mom``): unusual when net revenue is at least 25%
   above or below the month before. Simple, but it calls every seasonal peak
   unusual: a giftware shop's November is always far above October.
2. **Year over year** (``yoy``): unusual when net revenue is at least 25%
   above or below the same month a year earlier. The seasonal swing is in both
   months, so it cancels. Needs 12 earlier months.
3. **Median / MAD on the year-over-year change** (``mad``): the month's
   year-over-year change is compared with the year-over-year changes of all
   earlier months. Robust score = 0.6745 x (change - median) / MAD, where MAD
   is the median absolute deviation of those earlier changes from their
   median; unusual when the score is above 3.5 or below -3.5 (the
   Iglewicz-Hoaglin cut-off). Needs at least 6 earlier year-over-year changes.
   The median and MAD are not pulled by one extreme month the way a mean and
   standard deviation are. When every earlier change is the same, MAD is 0
   and any difference would give an infinite score, so MAD is never taken
   below a floor of 0.01 (1 percentage point of growth).

Months are the calendar months of the data in order, with none missing (the
SQL month spine gives every month, empty ones as zero revenue).
"""

from __future__ import annotations

import argparse
import statistics
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

UNUSUAL = "unusual"
NORMAL = "normal"
NOT_ENOUGH_HISTORY = "not enough history"
NOT_COMPARABLE = "not comparable"
PARTIAL = "partial month"

MOM_LIMIT = 0.25
YOY_LIMIT = 0.25
MAD_SCORE_LIMIT = 3.5
MAD_MIN_HISTORY = 6
MAD_FLOOR = 0.01
MAD_SCALE = 0.6745  # makes the score comparable with a z-score for normal data

RULES = ("mom", "yoy", "mad")


def rule_text(rule: str, mom_limit: float = MOM_LIMIT, yoy_limit: float = YOY_LIMIT,
              score_limit: float = MAD_SCORE_LIMIT, min_history: int = MAD_MIN_HISTORY,
              floor: float = MAD_FLOOR) -> str:
    """The rule in one plain sentence, to be written beside a flagged month."""
    if rule == "mom":
        return (f"Month over month: unusual when net revenue is at least {mom_limit:.0%} "
                f"above or below the month before.")
    if rule == "yoy":
        return (f"Year over year: unusual when net revenue is at least {yoy_limit:.0%} "
                f"above or below the same month a year earlier.")
    if rule == "mad":
        return (f"Median/MAD: unusual when the year-over-year change is more than "
                f"{score_limit} robust scores from the median of at least {min_history} "
                f"earlier year-over-year changes (score = 0.6745 x (change - median) / MAD, "
                f"MAD at least {floor}).")
    raise ValueError(f"unknown rule {rule!r}")


@dataclass(frozen=True)
class Point:
    """One month of the series: month as 'YYYY-MM', net revenue, partial or not."""
    month: str
    value: float
    partial: bool = False


@dataclass(frozen=True)
class Flag:
    month: str
    rule: str
    status: str
    change: float | None = None   # MoM or YoY change as a fraction (0.30 = +30%)
    score: float | None = None    # robust score (mad rule only)
    median: float | None = None   # median of the earlier YoY changes (mad rule only)
    mad: float | None = None      # MAD of the earlier YoY changes, before the floor
    reason: str = ""

    @property
    def unusual(self) -> bool:
        return self.status == UNUSUAL


def _month_index(month: str) -> int:
    year, mon = month.split("-")
    return int(year) * 12 + int(mon) - 1


def _check_consecutive(series: list[Point]) -> None:
    for prev, cur in zip(series, series[1:]):
        if _month_index(cur.month) != _month_index(prev.month) + 1:
            raise ValueError(f"months must be consecutive: {prev.month} is followed by "
                             f"{cur.month}")


def _compare(series: list[Point], i: int, lag: int, rule: str, limit: float,
             name: str) -> Flag:
    """Compare month i with month i - lag: the shared logic of the mom and yoy rules."""
    cur = series[i]
    if cur.partial:
        return Flag(cur.month, rule, PARTIAL, reason=f"{cur.month} is partial; not tested")
    if i < lag:
        return Flag(cur.month, rule, NOT_ENOUGH_HISTORY,
                    reason=f"no {name} in the data")
    base = series[i - lag]
    if base.partial:
        return Flag(cur.month, rule, NOT_COMPARABLE,
                    reason=f"{name} {base.month} is partial")
    if base.value <= 0:
        return Flag(cur.month, rule, NOT_COMPARABLE,
                    reason=f"{name} {base.month} has net revenue {base.value:,.2f}")
    change = cur.value / base.value - 1
    status = UNUSUAL if abs(change) >= limit else NORMAL
    return Flag(cur.month, rule, status, change=change,
                reason=f"{cur.value:,.2f} against {base.value:,.2f} in {base.month}: "
                       f"{change:+.1%}, limit {limit:.0%}")


def mom_flags(series: list[Point], limit: float = MOM_LIMIT) -> list[Flag]:
    """Rule 1: change against the month before."""
    _check_consecutive(series)
    return [_compare(series, i, 1, "mom", limit, "the month before")
            for i in range(len(series))]


def yoy_flags(series: list[Point], limit: float = YOY_LIMIT) -> list[Flag]:
    """Rule 2: change against the same month a year earlier."""
    _check_consecutive(series)
    return [_compare(series, i, 12, "yoy", limit, "the same month a year earlier")
            for i in range(len(series))]


def mad_flags(series: list[Point], score_limit: float = MAD_SCORE_LIMIT,
              min_history: int = MAD_MIN_HISTORY, floor: float = MAD_FLOOR) -> list[Flag]:
    """Rule 3: robust score of the YoY change against all earlier YoY changes."""
    yoy = yoy_flags(series, limit=float("inf"))  # only the changes are used
    history: list[float] = []
    flags = []
    for f in yoy:
        if f.change is None:  # partial, not comparable or not enough history
            flags.append(Flag(f.month, "mad", f.status,
                              reason=f"no year-over-year change: {f.reason}"))
            continue
        if len(history) < min_history:
            flags.append(Flag(f.month, "mad", NOT_ENOUGH_HISTORY, change=f.change,
                              reason=f"{len(history)} earlier year-over-year changes, "
                                     f"{min_history} needed"))
        else:
            med = statistics.median(history)
            mad = statistics.median(abs(h - med) for h in history)
            score = MAD_SCALE * (f.change - med) / max(mad, floor)
            status = UNUSUAL if abs(score) > score_limit else NORMAL
            floor_note = f" (floor {floor} used)" if mad < floor else ""
            flags.append(Flag(f.month, "mad", status, change=f.change, score=score,
                              median=med, mad=mad,
                              reason=f"change {f.change:+.1%}, median {med:+.1%}, "
                                     f"MAD {mad:.4f}{floor_note}, score {score:+.2f}, "
                                     f"limit {score_limit}"))
        history.append(f.change)
    return flags


def all_flags(series: list[Point]) -> dict[str, list[Flag]]:
    """All three rules with their default limits, keyed by rule name."""
    return {"mom": mom_flags(series), "yoy": yoy_flags(series), "mad": mad_flags(series)}


@dataclass(frozen=True)
class FlaggedMonth:
    """One unusual result with the numbers that triggered it, for the Flags sheet."""
    flag: Flag
    value: float        # the month's net revenue
    base_month: str     # the month it was compared with
    base_value: float   # that month's net revenue


# how many months back each rule compares (mad tests the year-over-year change)
LAGS = {"mom": 1, "yoy": 12, "mad": 12}


def unusual_months(series: list[Point], results: dict[str, list[Flag]]) -> list[FlaggedMonth]:
    """Every unusual (month, rule) pair, in month order and then in RULES order,
    with the month it was compared with."""
    out = []
    for i, pt in enumerate(series):
        for rule in RULES:
            if rule not in results:
                continue
            f = results[rule][i]
            if f.unusual:
                base = series[i - LAGS[rule]]
                out.append(FlaggedMonth(f, pt.value, base.month, base.value))
    return out


def status_counts(results: list[Flag]) -> dict[str, int]:
    """How many months got each of the five results under one rule."""
    return {s: sum(1 for f in results if f.status == s)
            for s in (UNUSUAL, NORMAL, NOT_ENOUGH_HISTORY, NOT_COMPARABLE, PARTIAL)}


def series_from_months(months) -> list[Point]:
    """Net revenue series from kpi_sql.monthly(), with each month's partial mark."""
    return [Point(m.month, m.net_revenue, m.partial) for m in months]


def _cell(f: Flag) -> str:
    if f.status == UNUSUAL:
        return "UNUSUAL"
    return f.status


def main(argv: list[str] | None = None) -> int:
    """python -m kpi_workbook.flags FILE: print each rule's result for every month."""
    from . import kpi_sql
    from .clean import clean
    from .reader import read_sheet
    from .template import MAPPINGS

    p = argparse.ArgumentParser(prog="python -m kpi_workbook.flags",
                                description="Unusual-month flags on monthly net revenue.")
    p.add_argument("input", type=Path)
    p.add_argument("--mapping", choices=sorted(MAPPINGS), default="template")
    p.add_argument("--sheet", default=None)
    p.add_argument("--period-start", type=date.fromisoformat, default=None)
    p.add_argument("--period-end", type=date.fromisoformat, default=None)
    args = p.parse_args(argv)

    result = clean(read_sheet(args.input, mapping=args.mapping, sheet=args.sheet))
    con = kpi_sql.load(result.accepted, args.period_start, args.period_end)
    series = series_from_months(kpi_sql.monthly(con))
    flags = all_flags(series)
    for rule in RULES:
        print(f"{rule}: {rule_text(rule)}")
    print(f"{'month':<8} {'net revenue':>14}  {'mom':<20} {'yoy':<20} {'mad':<20}")
    for i, pt in enumerate(series):
        cells = [_cell(flags[r][i]) for r in RULES]
        print(f"{pt.month:<8} {pt.value:>14,.2f}  " + " ".join(f"{c:<20}" for c in cells))
    for rule in RULES:
        counts = status_counts(flags[rule])
        unusual = [f.month for f in flags[rule] if f.unusual]
        print(f"{rule}: " + "  ".join(f"{s} {n}" for s, n in counts.items())
              + (f"  unusual months: {', '.join(unusual)}" if unusual else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
