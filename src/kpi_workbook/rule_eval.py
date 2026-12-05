"""Evaluate the three unusual-month rules on long real series.

Each rule in flags.py is run, with its default limits, on every series of a
long monthly sales file (by default the committed Census Monthly Retail Trade
extract: 14 series, 1992-01 to 2026-09, not seasonally adjusted). Three
measures are reported per rule:

1. **Flags per 100 months tested.** Unusual results / months the rule could
   test (unusual + normal) x 100. Months with not enough history are not
   counted, so a rule that needs 12 or 18 earlier months is not made to look
   quieter by its untested start.
2. **Share of flags on recurring seasonal months.** For one series and one
   rule, a calendar month (January, February, ...) is *recurring* when the
   rule flags it in more than half of the years in which it tested that
   calendar month, and it tested it in at least 3 years (one flagged year out
   of one is not a pattern). A flag that comes back nearly every year marks the season,
   not news: if every December is flagged, a December flag tells the owner
   nothing. Share = flags on recurring calendar months / all flags.
3. **Known shock months caught.** Whether each of the given months (by
   default 2020-03 and 2020-04, the first COVID-19 closures in the United
   States) is flagged. A rule that misses them would miss a real shock.

A good default flags few months, few of them seasonal, and still catches the
shock months. The numbers are written up in docs/RULE_EVALUATION.md.
"""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import dataclass
from pathlib import Path

from .flags import NORMAL, RULES, UNUSUAL, Flag, Point, all_flags

DEFAULT_CENSUS = Path(__file__).resolve().parents[2] / "data" / "sample" / "census_mrts_nsa.csv"
SHOCK_MONTHS = ("2020-03", "2020-04")
RECURRING_SHARE = 0.5  # a calendar month flagged in MORE than this share of its years
RECURRING_MIN_YEARS = 3  # ... and tested in at least this many years

RULE_NAMES = {"mom": "month over month, 25%", "yoy": "year over year, 25%",
              "mad": "median/MAD on YoY change, 3.5"}


@dataclass(frozen=True)
class Series:
    code: str
    label: str
    points: list[Point]


def read_series(path: Path) -> list[Series]:
    """Read a long CSV with columns series, kind_of_business, month, sales_musd
    into one Series per code, in file order. A blank value (a suppressed
    Census figure) stops the run: the rules need every month."""
    by_code: dict[str, Series] = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for line_no, row in enumerate(csv.DictReader(fh), start=2):
            code = row["series"].strip()
            value = (row.get("sales_musd") or "").strip()
            if not value:
                raise ValueError(f"{path}:{line_no}: series {code} has no value for "
                                 f"{row['month']}; the rules need every month")
            if code not in by_code:
                by_code[code] = Series(code, row["kind_of_business"].strip(), [])
            by_code[code].points.append(Point(row["month"].strip(), float(value)))
    return list(by_code.values())


@dataclass(frozen=True)
class RuleResult:
    """One rule on one series."""
    rule: str
    tested: int                     # months with an unusual or normal result
    flagged: list[str]              # unusual months, in order
    recurring: list[int]            # calendar months (1-12) that recur, see module doc
    seasonal_flags: int             # flags that fall on a recurring calendar month
    shocks: dict[str, bool]         # shock month -> flagged?

    @property
    def per_100(self) -> float | None:
        return 100 * len(self.flagged) / self.tested if self.tested else None

    @property
    def seasonal_share(self) -> float | None:
        return self.seasonal_flags / len(self.flagged) if self.flagged else None


def evaluate_rule(rule: str, results: list[Flag],
                  shock_months: tuple[str, ...] = SHOCK_MONTHS,
                  recurring_share: float = RECURRING_SHARE,
                  min_years: int = RECURRING_MIN_YEARS) -> RuleResult:
    """The three measures for one rule's results on one series."""
    tested_by_cal = [0] * 13
    flagged_by_cal = [0] * 13
    for f in results:
        if f.status in (UNUSUAL, NORMAL):
            cal = int(f.month[5:7])
            tested_by_cal[cal] += 1
            flagged_by_cal[cal] += f.status == UNUSUAL
    recurring = [c for c in range(1, 13)
                 if tested_by_cal[c] >= max(min_years, 1)
                 and flagged_by_cal[c] / tested_by_cal[c] > recurring_share]
    flagged = [f.month for f in results if f.status == UNUSUAL]
    status = {f.month: f.status for f in results}
    return RuleResult(
        rule=rule,
        tested=sum(tested_by_cal),
        flagged=flagged,
        recurring=recurring,
        seasonal_flags=sum(1 for m in flagged if int(m[5:7]) in recurring),
        shocks={m: status.get(m) == UNUSUAL for m in shock_months},
    )


def evaluate_series(series: Series, shock_months: tuple[str, ...] = SHOCK_MONTHS
                    ) -> dict[str, RuleResult]:
    """All three rules, with their default limits, on one series."""
    results = all_flags(series.points)
    return {rule: evaluate_rule(rule, results[rule], shock_months) for rule in RULES}


@dataclass(frozen=True)
class Summary:
    """One rule over many series."""
    rule: str
    series: int
    tested: int
    flagged: int
    seasonal_flags: int
    shocks_caught: dict[str, int]   # shock month -> number of series where it is flagged

    @property
    def per_100(self) -> float | None:
        return 100 * self.flagged / self.tested if self.tested else None

    @property
    def seasonal_share(self) -> float | None:
        return self.seasonal_flags / self.flagged if self.flagged else None


def summarise(per_series: list[dict[str, RuleResult]],
              shock_months: tuple[str, ...] = SHOCK_MONTHS) -> list[Summary]:
    """Add each rule's counts over all series (pooled, not averaged)."""
    out = []
    for rule in RULES:
        rs = [s[rule] for s in per_series]
        out.append(Summary(
            rule=rule, series=len(rs),
            tested=sum(r.tested for r in rs),
            flagged=sum(len(r.flagged) for r in rs),
            seasonal_flags=sum(r.seasonal_flags for r in rs),
            shocks_caught={m: sum(r.shocks[m] for r in rs) for m in shock_months}))
    return out


def flags_by_year(results: list[RuleResult]) -> dict[str, int]:
    """How many flags fall in each year, over several series, in year order."""
    counts: dict[str, int] = {}
    for r in results:
        for m in r.flagged:
            counts[m[:4]] = counts.get(m[:4], 0) + 1
    return dict(sorted(counts.items()))


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.1%}"


def _num(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.1f}"


MONTH_ABBR = ("", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct",
              "Nov", "Dec")


def report(all_series: list[Series], shock_months: tuple[str, ...] = SHOCK_MONTHS,
           per_series: bool = True) -> str:
    """The evaluation as plain text tables (Markdown pipe tables)."""
    results = [evaluate_series(s, shock_months) for s in all_series]
    first = min(s.points[0].month for s in all_series)
    last = max(s.points[-1].month for s in all_series)
    lines = [f"{len(all_series)} series, {first} to {last}; shock months: "
             f"{', '.join(shock_months)}", ""]
    head = "| rule | months tested | flags | flags per 100 months | on recurring seasonal months |"
    head += "".join(f" {m} caught |" for m in shock_months)
    lines += [head, "|" + "---|" * (5 + len(shock_months))]
    for s in summarise(results, shock_months):
        row = (f"| {RULE_NAMES[s.rule]} | {s.tested:,} | {s.flagged:,} | {_num(s.per_100)} | "
               f"{s.seasonal_flags:,} ({_pct(s.seasonal_share)}) |")
        row += "".join(f" {s.shocks_caught[m]} of {s.series} |" for m in shock_months)
        lines.append(row)
    lines += ["", "Flags by year, all series together (years without a flag left out):", ""]
    for rule in RULES:
        lines.append(f"- {RULE_NAMES[rule]}: " + ", ".join(
            f"{y} {n}" for y, n in flags_by_year([res[rule] for res in results]).items()))
    if not per_series:
        return "\n".join(lines)
    for rule in RULES:
        lines += ["", f"{RULE_NAMES[rule]}, by series:", ""]
        head = "| series | flags per 100 months | on recurring months | recurring calendar months |"
        head += "".join(f" {m} |" for m in shock_months)
        lines += [head, "|" + "---|" * (4 + len(shock_months))]
        for ser, res in zip(all_series, results):
            r = res[rule]
            rec = ", ".join(MONTH_ABBR[c] for c in r.recurring) or "none"
            row = (f"| {ser.code} {ser.label} | {_num(r.per_100)} | {_pct(r.seasonal_share)} | "
                   f"{rec} |")
            row += "".join(f" {'yes' if r.shocks[m] else 'no'} |" for m in shock_months)
            lines.append(row)
    return "\n".join(lines)


def add_arguments(p: argparse.ArgumentParser) -> None:
    p.add_argument("input", nargs="?", type=Path, default=DEFAULT_CENSUS,
                   help="long CSV with series, kind_of_business, month, sales_musd "
                        "(default: the committed Census extract)")
    p.add_argument("--shock-months", default=",".join(SHOCK_MONTHS), metavar="YYYY-MM,...",
                   help="months a good rule must catch (default: 2020-03,2020-04)")
    p.add_argument("--summary-only", action="store_true",
                   help="print only the table over all series")


def run(args) -> int:
    if not Path(args.input).is_file():
        # An installed wheel does not carry data/sample, so the default path
        # only exists in a checkout of the repository.
        print(f"no such file: {args.input}\n"
              "Give the Census CSV as the first argument, for example "
              "data/sample/census_mrts_nsa.csv from the repository.", file=sys.stderr)
        return 2
    shocks = tuple(m.strip() for m in args.shock_months.split(",") if m.strip())
    print(report(read_series(args.input), shocks, per_series=not args.summary_only))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m kpi_workbook.rule_eval",
                                description="Evaluate the unusual-month rules on long series.")
    add_arguments(p)
    return run(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
