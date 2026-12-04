"""The line-type rule, checked line by line on tests/fixtures/synthetic_line_types.csv.

The fixture is made up. Each line's expected type was decided by hand from the
code table in line_types.py.
"""
from pathlib import Path

import pytest

from kpi_workbook.clean import clean
from kpi_workbook.line_types import LINE_TYPES, REVENUE_TYPES, TYPE_OF_CODE, classify
from kpi_workbook.reader import read_sheet

FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_line_types.csv"


@pytest.mark.parametrize("product_id, expected", [
    ("POST", "postage"), ("DOT", "postage"), ("C2", "postage"),
    ("D", "discount"),
    ("M", "adjustment"), ("m", "adjustment"), ("ADJUST", "adjustment"),
    ("ADJUST2", "adjustment"), ("S", "adjustment"), ("B", "adjustment"),
    ("BANK CHARGES", "fee"), ("bank charges", "fee"), ("AMAZONFEE", "fee"),
    ("CRUK", "fee"),
    ("TEST001", "test"), ("TEST002", "test"),
    (" post ", "postage"),
    # ordinary stock codes, and codes that only start like a special one
    ("85123A", "product"), ("DCGS0003", "product"), ("POST2", "product"),
    ("MUG", "product"), ("gift_0001_20", "product"), ("", "product"),
])
def test_classify(product_id, expected):
    assert classify(product_id) == expected


def test_every_code_belongs_to_one_type_and_is_upper_case():
    codes = [c for t in LINE_TYPES for c in t.codes]
    assert len(codes) == len(set(codes)) == len(TYPE_OF_CODE)
    assert all(c == c.upper().strip() for c in codes)


def test_fees_and_tests_are_the_only_types_outside_revenue():
    assert REVENUE_TYPES == ("product", "postage", "discount", "adjustment")
    for t in LINE_TYPES:
        assert t.reason  # each type states why it is in or out of revenue


def test_fixture_lines_get_the_hand_checked_type():
    result = clean(read_sheet(FIXTURE))
    assert len(result.accepted) == 18 and not result.rejected
    got = [(ln.row, ln.product_id, ln.line_type) for ln in result.accepted]
    assert got == [
        (2, "P1", "product"), (3, "POST", "postage"), (4, "P2", "product"),
        (5, "DOT", "postage"), (6, "D", "discount"), (7, "BANK CHARGES", "fee"),
        (8, "P1", "product"), (9, "POST", "postage"), (10, "TEST001", "test"),
        (11, "P3", "product"), (12, "M", "adjustment"), (13, "ADJUST", "adjustment"),
        (14, "AMAZONFEE", "fee"), (15, "CRUK", "fee"), (16, "S", "adjustment"),
        (17, "post", "postage"), (18, "C2", "postage"), (19, "P1", "product"),
    ]
