from pathlib import Path

import pytest
from openpyxl import load_workbook

from kpi_workbook import kpi_sql
from kpi_workbook.clean import clean
from kpi_workbook.reader import RawSheet, read_sheet
from kpi_workbook.workbook import build_workbook

FIXTURES = Path(__file__).parent / "fixtures"


def build(tmp_path, sheet):
    result = clean(sheet)
    months = kpi_sql.monthly(kpi_sql.load(result.accepted))
    path = build_workbook(result, months, tmp_path / "out.xlsx", "test")
    return load_workbook(path), result


@pytest.fixture
def kpi_book(tmp_path):
    return build(tmp_path, read_sheet(FIXTURES / "synthetic_kpi_lines.csv"))[0]


def test_sheets_in_order(kpi_book):
    assert kpi_book.sheetnames == ["Dashboard", "Monthly", "Clean Data", "Rejected Rows"]


def test_monthly_rows_are_formulas_over_clean_data(kpi_book):
    ws = kpi_book["Monthly"]
    assert [ws.cell(r, 1).value for r in range(2, 8)] == [
        "2024-01", "2024-02", "2024-03", "2024-04", "2024-05", "2024-06"]
    # 18 lines -> Clean Data rows 2..19
    assert ws["B3"].value == ("=SUMIFS('Clean Data'!$K$2:$K$19,'Clean Data'!$D$2:$D$19,A3,"
                              "'Clean Data'!$H$2:$H$19,\">0\")")
    assert ws["D3"].value == "=B3+C3"
    assert ws["E3"].value == "=SUMIFS('Clean Data'!$L$2:$L$19,'Clean Data'!$D$2:$D$19,A3)"
    assert ws["F3"].value == '=IF(E3=0,"n/a",B3/E3)'
    assert ws["G2"].value == "n/a"  # first month has nothing to compare with
    assert ws["G3"].value == '=IF(D2<=0,"n/a",D3/D2-1)'


def test_order_count_column_counts_each_order_once_per_month(kpi_book):
    ws = kpi_book["Clean Data"]
    counts: dict[str, int] = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        counts[row[3]] = counts.get(row[3], 0) + row[11]
    # same order counts as kpi_sql: Jan 3, Feb 3, Mar 3, Apr 0 (cancellation only), Jun 1
    assert counts == {"2024-01": 3, "2024-02": 3, "2024-03": 3, "2024-04": 0, "2024-06": 1}
    assert ws["K2"].value == "=H2*I2"


def test_dashboard_kpis_reference_monthly(kpi_book):
    ws = kpi_book["Dashboard"]
    assert ws["A5"].value == "Net revenue" and ws["B5"].value == "=SUM(Monthly!D2:D7)"
    assert ws["A9"].value == "Average order value" and ws["B9"].value == '=IF(B8=0,"n/a",B6/B8)'
    assert ws["B10"].value == "=Monthly!G7"


def test_formula_like_text_from_input_stays_text(tmp_path):
    evil = ["=HYPERLINK(\"http://x\",\"click\")", "+1+2", "-2+3", "@SUM(A1)"]
    rows = [(i + 2, {"order_id": f"O{i}", "order_date": "2024-01-01", "product_id": "P",
                     "description": text, "quantity": "1", "unit_price": "1",
                     "customer_id": text})
            for i, text in enumerate(evil)]
    rows.append((9, {"order_id": "=1+1", "order_date": "2024-01-01", "product_id": "P",
                     "description": "", "quantity": "0", "unit_price": "1"}))
    sheet = RawSheet("x.csv", [], {0: "order_id", 1: "order_date", 2: "product_id",
                                   3: "description", 4: "quantity", 5: "unit_price",
                                   6: "customer_id"}, rows)
    book, _ = build(tmp_path, sheet)
    clean_ws = book["Clean Data"]
    for r, text in enumerate(evil, start=2):
        for col in (5, 7):  # customer_id, description
            cell = clean_ws.cell(r, col)
            assert cell.value == text and cell.data_type == "s"
    rejected_ws = book["Rejected Rows"]
    assert rejected_ws["A2"].value == "x.csv" and rejected_ws["D2"].value == "E105"


def test_rejected_rows_sheet_lists_reason_and_fix(tmp_path):
    book, result = build(tmp_path, read_sheet(FIXTURES / "synthetic_bad_rows.csv"))
    ws = book["Rejected Rows"]
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    assert len(rows) == len(result.rejected) == 9
    assert rows[1][:5] == ("synthetic_bad_rows.csv", 5, "order_date", "E102",
                           "date not readable")
    assert rows[1][6] == "05/01/2024"
    dash = book["Dashboard"]
    quality = {dash.cell(r, 1).value: dash.cell(r, 2).value for r in range(14, 30)}
    assert quality["Rows read"] == 13 and quality["Rows accepted"] == 4
    assert quality["Rows rejected"] == 9 and quality["  warning W201"] == 1
