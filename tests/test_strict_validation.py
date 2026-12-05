"""E112-E115 on a made-up file: tests/fixtures/synthetic_strict_rows.csv.

Run date 2024-06-30 and --from 2024-01-01, worked out by hand:
    row 2  2024-03-01, 2 x 2.50             accepted
    row 3  2024-07-01                       E112, one day after the run date
    row 4  2023-12-31                       E113, one day before --from
    row 5  45352                            E114; 45352 - 45292 (2024-01-01)
                                            = 60 days = 31 Jan + 29 Feb -> 2024-03-01
    row 6  unit_price '2,50'                E115
    row 7  unit_cost '1,00'                 E115
    row 8  unit_price '1,234'               E104 (a UK/US thousands separator)
    row 9  20240305                         E102 (above the serial range)
    row 10 2024-06-30 18:00                 accepted: on the run date
    row 11 2024-01-01                       accepted: on the --from date
10 rows read = 3 accepted + 7 rejected; net revenue 5.00 + 2.50 + 2.50 = 10.00.
"""

import datetime as dt
from pathlib import Path

import pytest
from openpyxl import Workbook

from kpi_workbook.cli import main
from kpi_workbook.clean import clean
from kpi_workbook.reader import read_sheet
from kpi_workbook.validate import CODES, check_expense_row, excel_serial

FIXTURES = Path(__file__).parent / "fixtures"
STRICT = FIXTURES / "synthetic_strict_rows.csv"
RUN_DATE, DATE_FROM = dt.date(2024, 6, 30), dt.date(2024, 1, 1)


@pytest.fixture(scope="module")
def strict():
    return clean(read_sheet(STRICT), run_date=RUN_DATE, date_from=DATE_FROM)


def only_issue(result, row):
    issues = {r.row: r.issues for r in result.rejected}[row]
    assert len(issues) == 1
    return issues[0]


@pytest.mark.parametrize("row,column,code,shown", [
    (3, "order_date", "E112", "2024-07-01"),
    (4, "order_date", "E113", "2023-12-31"),
    (5, "order_date", "E114", "45352, which would be 2024-03-01 in Excel's 1900 date system"),
    (6, "unit_price", "E115", "2,50"),
    (7, "unit_cost", "E115", "1,00"),
    (8, "unit_price", "E104", "1,234"),
    (9, "order_date", "E102", "20240305"),
])
def test_each_new_code_gives_row_column_and_message(strict, row, column, code, shown):
    issue = only_issue(strict, row)
    assert (issue.row, issue.column, issue.code) == (row, column, code)
    assert issue.message() == (
        f"synthetic_strict_rows.csv row {row}, column {column}: {code} "
        f"{CODES[code][0]} (value: {shown!r}). Fix: {CODES[code][1]}")


def test_rows_are_conserved(strict):
    assert strict.rows_read == 10
    assert [line.row for line in strict.accepted] == [2, 10, 11]
    assert len(strict.accepted) + len(strict.rejected) == strict.rows_read
    assert strict.rejected_by_code() == {"E102": 1, "E104": 1, "E112": 1, "E113": 1,
                                         "E114": 1, "E115": 2}
    assert sum(line.amount for line in strict.accepted) == pytest.approx(10.00)


def test_without_from_and_with_todays_run_date_the_dated_rows_are_kept():
    result = clean(read_sheet(STRICT))  # run date: today, which is after 2024-07-01
    assert [line.row for line in result.accepted] == [2, 3, 4, 10, 11]
    assert len(result.accepted) + len(result.rejected) == result.rows_read == 10


def test_serial_from_an_xlsx_number_cell_is_e114(tmp_path):
    # an .xlsx date column formatted as a number arrives from openpyxl as an int
    wb = Workbook()
    wb.active.append(["order_id", "order_date", "product_id", "quantity", "unit_price"])
    wb.active.append(["X1", 45352, "P1", 1, 2.5])
    wb.active.append(["X2", 45352.75, "P1", 1, 2.5])  # 18:00 on the same day
    wb.save(tmp_path / "serial.xlsx")
    result = clean(read_sheet(tmp_path / "serial.xlsx"), run_date=RUN_DATE)
    assert [(r.row, r.code) for r in result.rejected] == [(2, "E114"), (3, "E114")]
    assert result.rejected[1].issues[0].value == (
        "45352.75, which would be 2024-03-01 in Excel's 1900 date system")


def test_serial_range_edges():
    assert excel_serial(25569) == 25569.0     # 1970-01-01
    assert excel_serial(73050) == 73050.0     # 2099-12-31
    assert excel_serial(25568) is None
    assert excel_serial(73051) is None
    assert excel_serial("45352") == 45352.0
    assert excel_serial(True) is None
    assert excel_serial("2024-03-01") is None


def test_expense_rows_get_the_serial_and_decimal_comma_codes():
    _, issues = check_expense_row("Expenses", 2, {"date": 45352, "category": "rent",
                                                  "amount": "12,50"})
    assert [(i.row, i.column, i.code) for i in issues] == [
        (2, "date", "E114"), (2, "amount", "E115")]


def test_cli_run_date_and_from(capsys):
    args = ["validate", str(STRICT), "--run-date", "2024-06-30", "--from", "2024-01-01"]
    assert main(args) == 3
    out = capsys.readouterr().out
    assert "rows read: 10  accepted: 3  rejected: 7" in out
    for code, n in (("E112", 1), ("E113", 1), ("E114", 1), ("E115", 2)):
        assert f"  rejected {code}: {n}" in out
    assert ("synthetic_strict_rows.csv row 3, column order_date: E112 date is after "
            "the run date (value: '2024-07-01').") in out
