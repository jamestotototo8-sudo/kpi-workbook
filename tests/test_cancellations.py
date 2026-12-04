"""Cancellations without a matching sale, on tests/fixtures/synthetic_cancellations.csv.

The fixture is made up. Expected values worked out by hand (rows as in Excel):

row order cust product qty  price  earlier units left        status
 3  C4    B    P2      -1   5.00   none (O2 is a day later)  unmatched, -5.00
 5  C1    A    P1      -2  10.00   3 from O1 -> 1 left       matched
 6  C1    A    POST    -1  18.00   postage, not checked
 7  C2    A    p1      -2  10.00   1 left -> 0 left          partly: 1 matched, 1 unmatched, -10.00
 8  C3    B    P1      -1  10.00   B never bought P1         unmatched, -10.00
 9  C5    -    P1      -1  10.00   no customer ID            not checked, -10.00
11  C6    C    P3      -4   2.50   O3 same minute, 4 units   matched
12  C7    B    P2      -2   4.50   2 from O2 (C4 used none)  matched (price may differ)

Checked lines 7: matched 3, partly 1, unmatched 2, no customer 1.
Value without a matching sale = -5.00 - 10.00 - 10.00 = -25.00.
"""
from pathlib import Path

import pytest

from kpi_workbook.cancellations import (MATCHED, NO_CUSTOMER, PARTLY, UNMATCHED,
                                        match_cancellations)
from kpi_workbook.clean import clean
from kpi_workbook.reader import read_sheet

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE = Path(__file__).resolve().parents[1] / "data" / "sample" / "online_retail_ii_sample.csv"


@pytest.fixture
def report():
    result = clean(read_sheet(FIXTURES / "synthetic_cancellations.csv"))
    assert len(result.accepted) == 11 and not result.rejected
    return match_cancellations(result.accepted)


def test_each_cancellation_gets_the_hand_checked_status(report):
    got = [(c.line.row, c.line.order_id, c.status, c.matched_units, c.unmatched_units,
            round(c.unmatched_value, 2)) for c in report.checks]
    assert got == [
        (3, "C4", UNMATCHED, 0, 1, -5.0),
        (5, "C1", MATCHED, 2, 0, 0.0),
        (7, "C2", PARTLY, 1, 1, -10.0),
        (8, "C3", UNMATCHED, 0, 1, -10.0),
        (9, "C5", NO_CUSTOMER, 0, 0, 0.0),
        (11, "C6", MATCHED, 4, 0, 0.0),
        (12, "C7", MATCHED, 2, 0, 0.0),
    ]


def test_counts_and_values(report):
    assert report.lines_checked == 7
    assert [report.count(s) for s in (MATCHED, PARTLY, UNMATCHED, NO_CUSTOMER)] == [3, 1, 2, 1]
    assert report.unmatched_value == pytest.approx(-25.00)
    assert report.no_customer_value == pytest.approx(-10.00)
    assert [c.line.row for c in report.listed()] == [3, 7, 8, 9]


def test_a_unit_sold_once_cannot_be_cancelled_twice():
    result = clean(read_sheet(FIXTURES / "synthetic_cancellations.csv"))
    # without C1, the 3 units of O1 cover C2 (2 units) in full
    lines = [ln for ln in result.accepted if ln.order_id != "C1"]
    statuses = {c.line.order_id: c.status for c in match_cancellations(lines).checks}
    assert statuses["C2"] == MATCHED


def test_existing_fixtures_have_only_matched_cancellations():
    for name in ("synthetic_kpi_lines.csv", "synthetic_line_types.csv"):
        report = match_cancellations(clean(read_sheet(FIXTURES / name)).accepted)
        assert report.lines_checked == report.count(MATCHED) > 0


def test_uci_extract_count():
    # the extract keeps 1 in 50 invoices, so the original sale is usually missing
    report = match_cancellations(clean(read_sheet(SAMPLE, mapping="uci")).accepted)
    assert (report.lines_checked, report.count(MATCHED), report.count(PARTLY),
            report.count(UNMATCHED), report.count(NO_CUSTOMER)) == (339, 21, 1, 317, 0)
    assert round(report.unmatched_value, 2) == -6642.62
