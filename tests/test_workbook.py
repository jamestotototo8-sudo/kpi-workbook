from pathlib import Path

import pytest
from openpyxl import load_workbook

from kpi_workbook import kpi_sql
from kpi_workbook.clean import clean
from kpi_workbook.reader import RawSheet, read_sheet
from kpi_workbook.workbook import NO_COST_DATA, build_workbook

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
    assert kpi_book.sheetnames == ["Summary", "Dashboard", "Monthly", "Flags", "Line Types",
                                   "Clean Data", "Rejected Rows", "Unmatched Cancellations",
                                   "Definitions"]


def test_monthly_rows_are_formulas_over_clean_data(kpi_book):
    ws = kpi_book["Monthly"]
    assert [ws.cell(r, 1).value for r in range(2, 8)] == [
        "2024-01", "2024-02", "2024-03", "2024-04", "2024-05", "2024-06"]
    # 18 lines -> Clean Data rows 2..19
    assert ws["B3"].value == ("=SUMIFS('Clean Data'!$L$2:$L$19,'Clean Data'!$D$2:$D$19,A3,"
                              "'Clean Data'!$H$2:$H$19,\"product\",'Clean Data'!$I$2:$I$19,\">0\")")
    assert ws["D3"].value == "=B3+C3"
    assert ws["E3"].value == ("=SUMIFS('Clean Data'!$L$2:$L$19,'Clean Data'!$D$2:$D$19,A3,"
                              "'Clean Data'!$H$2:$H$19,\"postage\")")
    assert ws["H3"].value == "=D3+E3+F3+G3"
    assert ws["I3"].value == "=SUMIFS('Clean Data'!$M$2:$M$19,'Clean Data'!$D$2:$D$19,A3)"
    assert ws["J3"].value == '=IF(I3=0,"n/a",B3/I3)'
    assert ws["K2"].value == "n/a"  # first month has nothing to compare with
    assert ws["K3"].value == '=IF(OR(AA3<>"full",AA2<>"full",H2<=0),"n/a",H3/H2-1)'
    assert ws["L3"].value.endswith(",'Clean Data'!$H$2:$H$19,\"fee\")")
    assert ws["M3"].value.endswith(",'Clean Data'!$H$2:$H$19,\"test\")")


def test_order_count_column_counts_each_order_once_per_month(kpi_book):
    ws = kpi_book["Clean Data"]
    counts: dict[str, int] = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        counts[row[3]] = counts.get(row[3], 0) + row[12]
    # same order counts as kpi_sql: Jan 3, Feb 3, Mar 3, Apr 0 (cancellation only), Jun 1
    assert counts == {"2024-01": 3, "2024-02": 3, "2024-03": 3, "2024-04": 0, "2024-06": 1}
    assert ws["L2"].value == "=I2*J2"


def test_dashboard_kpis_reference_monthly(kpi_book):
    ws = kpi_book["Dashboard"]
    assert ws["A5"].value == "Net revenue" and ws["B5"].value == "=SUM(Monthly!H2:H7)"
    assert ws["A6"].value == "Product revenue" and ws["B6"].value == "=SUM(Monthly!D2:D7)"
    assert ws["A9"].value == "Postage" and ws["B9"].value == "=SUM(Monthly!E2:E7)"
    assert ws["A12"].value == "Orders" and ws["B12"].value == "=SUM(Monthly!I2:I7)"
    assert ws["A13"].value == "Average order value"
    assert ws["B13"].value == '=IF(B12=0,"n/a",B7/B12)'
    assert ws["A14"].value == "Month-over-month growth, latest full month"
    assert ws["B14"].value == ('=IF(Monthly!AA7="full",Monthly!K7,'
                               'IF(Monthly!AA6="full",Monthly!K6,"n/a"))')
    assert ws["A15"].value == "Fees (not in revenue)" and ws["B15"].value == "=SUM(Monthly!L2:L7)"
    assert ws["A16"].value == "Test lines (not in revenue)"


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
    quality = {dash.cell(r, 1).value: dash.cell(r, 2).value for r in range(38, 54)}
    assert quality["Rows read"] == 13 and quality["Rows accepted"] == 4
    assert quality["Rows rejected"] == 9 and quality["  warning W201"] == 1


def test_line_types_land_in_their_column_and_sheet(tmp_path):
    book, _ = build(tmp_path, read_sheet(FIXTURES / "synthetic_line_types.csv"))
    clean_ws = book["Clean Data"]
    assert clean_ws["H1"].value == "line_type"
    types = [(row[5], row[7], row[12]) for row in clean_ws.iter_rows(min_row=2, values_only=True)]
    # product_id, line_type, order_count; only sold product lines count an order
    assert types == [
        ("P1", "product", 1), ("POST", "postage", 0), ("P2", "product", 1),
        ("DOT", "postage", 0), ("D", "discount", 0), ("BANK CHARGES", "fee", 0),
        ("P1", "product", 0), ("POST", "postage", 0), ("TEST001", "test", 0),
        ("P3", "product", 1), ("M", "adjustment", 0), ("ADJUST", "adjustment", 0),
        ("AMAZONFEE", "fee", 0), ("CRUK", "fee", 0), ("S", "adjustment", 0),
        ("post", "postage", 0), ("C2", "postage", 0), ("P1", "product", 1)]
    ws = book["Line Types"]
    rows = list(ws.iter_rows(min_row=2, max_row=7, values_only=True))
    assert [(r[0], r[1]) for r in rows] == [
        ("product", "yes"), ("postage", "yes"), ("discount", "yes"), ("adjustment", "yes"),
        ("fee", "no"), ("test", "no")]
    assert rows[4][2] == "BANK CHARGES, AMAZONFEE, CRUK"
    assert "costs the business pays, not sales" in rows[4][5]
    assert ws["D2"].value == "=COUNTIF('Clean Data'!$H$2:$H$19,A2)"
    assert ws["E6"].value == "=SUMIFS('Clean Data'!$L$2:$L$19,'Clean Data'!$H$2:$H$19,A6)"


def test_unmatched_cancellations_sheet_lists_hand_checked_lines(tmp_path):
    # expected statuses are worked out in tests/test_cancellations.py
    book, _ = build(tmp_path, read_sheet(FIXTURES / "synthetic_cancellations.csv"))
    ws = book["Unmatched Cancellations"]
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    assert [(r[0], r[1], r[3], r[4], r[6], r[9], r[10], r[11]) for r in rows] == [
        (3, "C4", "B", "P2", -1, "unmatched", 0, 1),
        (7, "C2", "A", "p1", -2, "partly matched", 1, 1),
        (8, "C3", "B", "P1", -1, "unmatched", 0, 1),
        (9, "C5", None, "P1", -1, "no customer", 0, 0),
    ]
    assert ws["I2"].value == "=G2*H2" and ws["M3"].value == "=-L3*H3"
    dash = book["Dashboard"]
    quality = {dash.cell(r, 1).value: dash.cell(r, 2).value for r in range(38, 54)}
    assert quality["Cancellation lines checked"] == 7
    assert (quality["  matched"], quality["  partly matched"], quality["  unmatched"],
            quality["  no customer"]) == (3, 1, 2, 1)
    assert quality["Value without a matching sale"] == -25.00


def test_margin_columns_are_formulas_when_the_file_has_costs(kpi_book):
    ws = kpi_book["Monthly"]
    assert [ws.cell(1, c).value for c in range(14, 19)] == [
        "revenue_with_cost", "cost_of_goods", "gross_margin", "margin_pct", "cost_coverage"]
    assert ws["N3"].value == ("=SUMIFS('Clean Data'!$P$2:$P$19,'Clean Data'!$D$2:$D$19,A3,"
                              "'Clean Data'!$H$2:$H$19,\"product\")")
    assert ws["O3"].value == ("=SUMIFS('Clean Data'!$O$2:$O$19,'Clean Data'!$D$2:$D$19,A3,"
                              "'Clean Data'!$H$2:$H$19,\"product\")")
    assert ws["P3"].value == "=N3-O3"
    assert ws["Q3"].value == '=IF(N3<=0,"n/a",P3/N3)'
    assert ws["R3"].value.startswith('=IF(B3=0,"n/a",SUMIFS(\'Clean Data\'!$P$2:$P$19,')
    assert ws["R3"].value.endswith(",'Clean Data'!$I$2:$I$19,\">0\")/B3)")
    clean_ws = kpi_book["Clean Data"]
    assert (clean_ws["O1"].value, clean_ws["P1"].value) == ("cost_amount", "amount_with_cost")
    assert clean_ws["O2"].value == '=IF(ISNUMBER(K2),I2*K2,"")'
    assert clean_ws["P2"].value == '=IF(ISNUMBER(K2),L2,"")'
    dash = kpi_book["Dashboard"]
    assert (dash["A17"].value, dash["B17"].value) == ("Gross margin", "=SUM(Monthly!P2:P7)")
    assert dash["B18"].value == '=IF(B20<=0,"n/a",B17/B20)'


def test_no_cost_column_writes_the_reason_not_a_number(tmp_path):
    sheet = read_sheet(FIXTURES / "synthetic_kpi_lines.csv")
    sheet.columns = {k: v for k, v in sheet.columns.items() if v != "unit_cost"}
    book, _ = build(tmp_path, sheet)
    ws = book["Monthly"]
    for r in range(2, 8):
        for c in range(14, 19):
            cell = ws.cell(r, c)
            assert cell.value == NO_COST_DATA == "not available: no cost data"
            assert cell.data_type == "s"
    dash = book["Dashboard"]
    assert [dash[f"B{r}"].value for r in range(17, 22)] == [NO_COST_DATA] * 5
    assert "not estimated" in dash["C17"].value
    # no cost helper columns: the six customer columns follow column N
    clean_ws = book["Clean Data"]
    assert clean_ws.max_column == 20 and clean_ws["O1"].value == "customer_month"


def test_customer_columns_and_formulas(kpi_book):
    clean_ws = kpi_book["Clean Data"]
    # with cost data the customer columns are Q to V, after cost_amount and amount_with_cost
    assert [clean_ws.cell(1, c).value for c in range(17, 23)] == [
        "customer_month", "first_month", "last_month", "repeat_customer", "repeat_overall",
        "amount_no_customer"]
    rows = list(clean_ws.iter_rows(min_row=2, max_col=18, values_only=True))
    # customer_id, month, customer_month, first_month per line (see test_kpi_sql.py)
    assert [(r[4], r[3], r[16], r[17]) for r in rows] == [
        ("A", "2024-01", 1, "2024-01"), ("A", "2024-01", 0, "2024-01"),
        ("B", "2024-01", 1, "2024-01"), (None, "2024-01", 0, None),
        ("B", "2024-01", 0, "2024-01"),
        ("A", "2024-02", 1, "2024-01"), ("A", "2024-02", 0, "2024-01"),
        ("C", "2024-02", 1, "2024-02"), ("C", "2024-02", 0, "2024-02"),
        ("A", "2024-02", 0, "2024-01"),
        ("D", "2024-03", 1, "2024-03"), ("D", "2024-03", 0, "2024-03"),
        ("B", "2024-03", 1, "2024-01"), ("B", "2024-03", 0, "2024-01"),
        ("B", "2024-03", 0, "2024-01"), (None, "2024-03", 0, None),
        ("C", "2024-04", 0, "2024-02"),  # a return: C is not a customer in April
        ("A", "2024-06", 1, "2024-01")]
    assert clean_ws["S2"].value == "2024-06"  # A's last month with a sale
    assert clean_ws["T2"].value == "=IF(AND(Q2=1,R2<D2),1,0)"
    assert clean_ws["U2"].value == "=IF(AND(Q2=1,R2=D2,S2>R2),1,0)"
    assert clean_ws["V5"].value == "=IF(ISBLANK(E5),L5,0)"
    ws = kpi_book["Monthly"]
    assert [ws.cell(1, c).value for c in range(19, 24)] == [
        "customers", "repeat_customers", "repeat_rate", "revenue_no_customer",
        "no_customer_share"]
    assert ws["S3"].value == "=SUMIFS('Clean Data'!$Q$2:$Q$19,'Clean Data'!$D$2:$D$19,A3)"
    assert ws["T3"].value == "=SUMIFS('Clean Data'!$T$2:$T$19,'Clean Data'!$D$2:$D$19,A3)"
    assert ws["U2"].value == "n/a"  # the first month has no earlier month
    assert ws["U3"].value == '=IF(S3=0,"n/a",T3/S3)'
    # net revenue without customer: the four revenue line types, never fees or tests
    v3 = ws["V3"].value
    assert v3.count("SUMIFS('Clean Data'!$V$2:$V$19,") == 4
    assert all(f'"{t}"' in v3 for t in ("product", "postage", "discount", "adjustment"))
    assert '"fee"' not in v3 and '"test"' not in v3
    assert ws["W3"].value == '=IF(H3<=0,"n/a",V3/H3)'
    dash = kpi_book["Dashboard"]
    assert [dash[f"A{r}"].value for r in range(22, 27)] == [
        "Customers with a sale", "Repeat customers", "Repeat-customer rate",
        "Net revenue without customer ID", "Share of net revenue without customer ID"]
    assert dash["B22"].value == "=SUM(Monthly!S2:S7)-SUM(Monthly!T2:T7)"
    assert dash["B23"].value == "=SUM('Clean Data'!$U$2:$U$19)"
    assert dash["B24"].value == '=IF(B22=0,"n/a",B23/B22)'
    assert dash["B26"].value == '=IF(B5<=0,"n/a",B25/B5)'
    assert dash["A38"].value == "Data quality"
