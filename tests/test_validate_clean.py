import datetime as dt
from pathlib import Path

import pytest

from kpi_workbook.clean import clean
from kpi_workbook.reader import RawSheet, read_sheet
from kpi_workbook.validate import CODES, parse_date, parse_quantity

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def bad():
    return clean(read_sheet(FIXTURES / "synthetic_bad_rows.csv"))


def issue_at(result, row):
    rejected = {r.row: r for r in result.rejected}
    return rejected[row].issues


@pytest.mark.parametrize("row,column,code", [
    (4, "order_id", "E101"),
    (5, "order_date", "E102"),
    (6, "quantity", "E103"),
    (7, "unit_price", "E104"),
    (8, "quantity", "E105"),
    (9, "unit_price", "E106"),
    (10, "unit_price", "E107"),
    (11, "order_id", "E108"),
    (12, "quantity", "E109"),
])
def test_each_error_code_points_at_the_row_and_column(bad, row, column, code):
    issues = issue_at(bad, row)
    assert [(i.row, i.column, i.code) for i in issues] == [(row, column, code)]
    message = issues[0].message()
    assert message.startswith(f"synthetic_bad_rows.csv row {row}, column {column}: {code}")
    assert "Fix: " + CODES[code][1] in message


def test_duplicate_names_the_first_copy(bad):
    assert issue_at(bad, 11)[0].value == "same as row 2"


def test_blank_customer_is_a_warning_and_the_line_is_kept(bad):
    assert [(w.row, w.code) for w in bad.warnings] == [(13, "W201")]
    assert 13 in [line.row for line in bad.accepted]


def test_rows_are_conserved_and_counted_by_code(bad):
    assert bad.rows_read == 13
    assert [line.row for line in bad.accepted] == [2, 3, 13, 14]
    assert len(bad.accepted) + len(bad.rejected) == bad.rows_read
    assert bad.rejected_by_code() == {c: 1 for c in
                                      ["E101", "E102", "E103", "E104", "E105", "E106",
                                       "E107", "E108", "E109"]}


def test_missing_required_column_rejects_every_row():
    sheet = RawSheet("s.csv", ["order_id"], {0: "order_id"},
                     [(2, {"order_id": "A"}), (3, {"order_id": "B"})])
    result = clean(sheet)
    assert not result.usable
    assert {i.column for i in result.file_issues} == {
        "order_date", "product_id", "quantity", "unit_price"}
    assert all(i.row == 1 and i.code == "E001" for i in result.file_issues)
    assert len(result.rejected) == 2 and result.accepted == []


def test_parsers_accept_excel_types_and_iso_text():
    assert parse_date(dt.datetime(2024, 1, 2, 9, 30)) == dt.datetime(2024, 1, 2, 9, 30)
    assert parse_date(dt.date(2024, 1, 2)) == dt.datetime(2024, 1, 2)
    assert parse_date("2024-01-02 09:30") == dt.datetime(2024, 1, 2, 9, 30)
    assert parse_date("02/01/2024") is None  # ambiguous day/month order is refused
    assert parse_quantity(12.0) == 12
    assert parse_quantity("-3") == -3
    assert parse_quantity("2.5") is None
