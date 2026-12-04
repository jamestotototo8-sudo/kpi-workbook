"""Expected values below were worked out by hand from tests/fixtures/synthetic_kpi_lines.csv.

Jan: O1 2x10 + 1x5.50 = 25.50; O2 3x10 = 30; O3 4x2.50 = 10; C1 -1x10 = -10
     gross 65.50, returns -10, net 55.50, 3 orders, AOV 65.50/3 = 21.8333
Feb: O4 2x5.50 + 2x2.50 = 16; O5 1x10 + 4x5.50 = 32; O6 5x9 = 45
     gross 93, net 93, 3 orders, AOV 31, MoM 93/55.50 - 1 = 0.675676
Mar: O7 10x2.50 = 25; C2 -25; O8 20 + 11 + 5 = 36; O9 5.50
     gross 66.50, returns -25, net 41.50, 3 orders, AOV 22.1667, MoM 41.50/93 - 1 = -0.553763
Apr: C3 -10 only: gross 0, net -10, 0 orders, AOV n/a, MoM -10/41.50 - 1 = -1.240964
May: no lines at all: zeros; MoM n/a because April was negative
Jun: O10 10: net 10, 1 order, AOV 10; MoM n/a because May was zero
Total: gross 235, returns -45, net 190, 10 orders, AOV 23.50
"""
from pathlib import Path

import pytest

from kpi_workbook import kpi_sql
from kpi_workbook.clean import clean
from kpi_workbook.reader import read_sheet

FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_kpi_lines.csv"


@pytest.fixture(scope="module")
def con():
    result = clean(read_sheet(FIXTURE))
    assert len(result.accepted) == 18 and not result.rejected
    return kpi_sql.load(result.accepted)


def test_monthly_kpis_match_hand_calculation(con):
    got = {m.month: m for m in kpi_sql.monthly(con)}
    assert list(got) == ["2024-01", "2024-02", "2024-03", "2024-04", "2024-05", "2024-06"]
    expected = {
        # month: gross, returns, net, orders, lines, aov, mom
        "2024-01": (65.50, -10, 55.50, 3, 5, 21.833333, None),
        "2024-02": (93.00, 0, 93.00, 3, 5, 31.0, 0.675676),
        "2024-03": (66.50, -25, 41.50, 3, 6, 22.166667, -0.553763),
        "2024-04": (0, -10, -10, 0, 1, None, -1.240964),
        "2024-05": (0, 0, 0, 0, 0, None, None),
        "2024-06": (10, 0, 10, 1, 1, 10.0, None),
    }
    for month, (gross, ret, net, orders, lines, aov, mom) in expected.items():
        m = got[month]
        assert m.gross_sales == pytest.approx(gross)
        assert m.returns == pytest.approx(ret)
        assert m.net_revenue == pytest.approx(net)
        assert (m.orders, m.lines) == (orders, lines)
        assert (m.aov is None) == (aov is None)
        if aov is not None:
            assert m.aov == pytest.approx(aov, abs=1e-6)
        assert (m.mom_growth is None) == (mom is None)
        if mom is not None:
            assert m.mom_growth == pytest.approx(mom, abs=1e-6)


def test_totals_match_hand_calculation(con):
    t = kpi_sql.totals(con)
    assert (t.gross_sales, t.returns, t.net_revenue, t.orders) == pytest.approx(
        (235.0, -45.0, 190.0, 10))
    assert t.aov == pytest.approx(23.5)


def test_empty_input_gives_zero_totals_and_no_months():
    con = kpi_sql.load([])
    assert kpi_sql.monthly(con) == []
    t = kpi_sql.totals(con)
    assert (t.net_revenue, t.orders, t.aov, t.fees_excluded) == (0.0, 0, None, 0.0)
    assert [(x.line_type, x.lines) for x in kpi_sql.line_type_totals(con)] == [
        ("product", 0), ("postage", 0), ("discount", 0), ("adjustment", 0), ("fee", 0),
        ("test", 0)]


def test_product_only_fixture_has_nothing_outside_product_revenue(con):
    t = kpi_sql.totals(con)
    assert t.product_revenue == pytest.approx(t.net_revenue) == pytest.approx(190.0)
    assert (t.postage, t.discounts, t.adjustments, t.fees_excluded, t.test_excluded) == (
        0, 0, 0, 0, 0)


# ---- line types: tests/fixtures/synthetic_line_types.csv --------------------
# Worked out by hand, line by line (type in brackets):
# Jan: O1 P1 2x10 = 20 [product], O1 POST 18 [postage]; O2 P2 3x5 = 15 [product],
#      O2 DOT 4.50 [postage], O2 D -1x2 = -2 [discount]; O3 BANK CHARGES 15 [fee];
#      C1 P1 -10 [product return], C1 POST -18 [postage refund]; O4 TEST001 5x4.50 = 22.50 [test]
#      gross 35, returns -10, product revenue 25, postage 18 + 4.50 - 18 = 4.50,
#      discounts -2, adjustments 0, net 25 + 4.50 - 2 = 27.50,
#      orders 2 (O1, O2; O3 is only a fee, O4 only a test), AOV 35/2 = 17.50,
#      fees 15, test 22.50
# Feb: O5 P3 4x2.50 = 10 [product], O5 M 30 [adjustment]; C2 ADJUST -6 [adjustment];
#      C3 AMAZONFEE -40 [fee]; C4 CRUK -12 [fee]; C5 S -8 [adjustment];
#      O6 'post' 5 [postage, lower case]; O7 C2 50 [postage, carriage], O7 P1 10 [product]
#      gross 20, returns 0, product revenue 20, postage 55, discounts 0,
#      adjustments 30 - 6 - 8 = 16, net 20 + 55 + 16 = 91,
#      orders 2 (O5, O7; O6 has only postage), AOV 10, MoM 91/27.50 - 1 = 2.309091,
#      fees -52, test 0
# Before line types, every line counted: Jan net 65.00, Feb 39.00, total 104.00.

LINE_TYPES_FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_line_types.csv"


@pytest.fixture(scope="module")
def typed_con():
    result = clean(read_sheet(LINE_TYPES_FIXTURE))
    assert len(result.accepted) == 18 and not result.rejected
    return kpi_sql.load(result.accepted)


def test_each_line_type_lands_in_its_own_monthly_column(typed_con):
    jan, feb = kpi_sql.monthly(typed_con)
    fields = ("gross_sales", "returns", "product_revenue", "postage", "discounts",
              "adjustments", "net_revenue", "orders", "aov", "fees_excluded", "test_excluded")
    assert [getattr(jan, f) for f in fields] == pytest.approx(
        [35, -10, 25, 4.50, -2, 0, 27.50, 2, 17.50, 15, 22.50])
    assert [getattr(feb, f) for f in fields] == pytest.approx(
        [20, 0, 20, 55, 0, 16, 91, 2, 10, -52, 0])
    assert jan.mom_growth is None
    assert feb.mom_growth == pytest.approx(91 / 27.50 - 1)
    assert (jan.lines, feb.lines) == (9, 9)


def test_line_type_totals_and_net_revenue_exclude_fees_and_tests(typed_con):
    t = kpi_sql.totals(typed_con)
    assert (t.gross_sales, t.returns, t.product_revenue, t.postage, t.discounts,
            t.adjustments, t.net_revenue, t.orders, t.aov, t.fees_excluded,
            t.test_excluded) == pytest.approx(
        (55, -10, 45, 59.50, -2, 16, 118.50, 4, 13.75, -37, 22.50))
    by_type = {x.line_type: (x.lines, x.amount) for x in kpi_sql.line_type_totals(typed_con)}
    assert by_type == {"product": (5, 45.0), "postage": (5, 59.5), "discount": (1, -2.0),
                       "adjustment": (3, 16.0), "fee": (3, -37.0), "test": (1, 22.5)}
    # all lines together still add up to the old, unsplit total
    assert sum(a for _, a in by_type.values()) == pytest.approx(104.0)


def test_unknown_line_type_is_refused_by_the_database(typed_con):
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):
        typed_con.execute("INSERT INTO sales_lines VALUES (999,'X','2024-01-01 00:00:00',"
                          "'2024-01',NULL,'P','shipping',1,1.0,NULL,1.0)")
