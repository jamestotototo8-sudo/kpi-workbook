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

The lines run from 2024-01-03 to 2024-06-06. The fixture stands for the first
half of 2024, so the tests state that period; otherwise January and June
would be partial months and their growth n/a (tested in test_periods.py).
"""
from datetime import date
from pathlib import Path

import pytest

from kpi_workbook import kpi_sql
from kpi_workbook.clean import clean
from kpi_workbook.reader import read_sheet

FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_kpi_lines.csv"
H1_2024 = (date(2024, 1, 1), date(2024, 6, 30))


@pytest.fixture(scope="module")
def con():
    result = clean(read_sheet(FIXTURE))
    assert len(result.accepted) == 18 and not result.rejected
    return kpi_sql.load(result.accepted, *H1_2024)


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
# The lines run from 2024-01-05 to 2024-02-25; the tests state January and
# February as the period so that February's growth is compared.

LINE_TYPES_FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_line_types.csv"


@pytest.fixture(scope="module")
def typed_con():
    result = clean(read_sheet(LINE_TYPES_FIXTURE))
    assert len(result.accepted) == 18 and not result.rejected
    return kpi_sql.load(result.accepted, date(2024, 1, 1), date(2024, 2, 29))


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


# ---- gross margin -----------------------------------------------------------
# tests/fixtures/synthetic_kpi_lines.csv has a unit cost on every line
# (P1 costs 6.00, P2 3.00, P3 1.00). Cost of goods = quantity x unit cost:
# Jan: O1 2x6 + 1x3 = 15; O2 3x6 = 18; O3 4x1 = 4; C1 -1x6 = -6 -> 31
#      revenue 55.50, margin 55.50 - 31 = 24.50, margin % 24.50/55.50 = 0.441441
# Feb: O4 2x3 + 2x1 = 8; O5 1x6 + 4x3 = 18; O6 5x6 = 30 -> 56
#      revenue 93, margin 37, margin % 37/93 = 0.397849
# Mar: O7 10x1 = 10; C2 -10; O8 2x6 + 2x3 + 2x1 = 20; O9 3 -> 23
#      revenue 41.50, margin 18.50, margin % 18.50/41.50 = 0.445783
# Apr: C3 -1x6 = -6; revenue -10, margin -4, margin % n/a (revenue not above 0),
#      cost coverage n/a (no gross sales)
# May: nothing: 0, 0, 0, n/a, n/a
# Jun: O10 6; revenue 10, margin 4, margin % 0.40
# Total: cost 110, revenue 190, margin 80, margin % 80/190 = 0.421053, coverage 1

def test_margin_matches_hand_calculation_when_every_line_has_a_cost(con):
    assert kpi_sql.has_cost_data(con)
    got = [(m.month, m.revenue_with_cost, m.cost_of_goods, m.gross_margin, m.margin_pct,
            m.cost_coverage) for m in kpi_sql.monthly(con)]
    expected = [("2024-01", 55.50, 31, 24.50, 24.50 / 55.50, 1.0),
                ("2024-02", 93, 56, 37, 37 / 93, 1.0),
                ("2024-03", 41.50, 23, 18.50, 18.50 / 41.50, 1.0),
                ("2024-04", -10, -6, -4, None, None),
                ("2024-05", 0, 0, 0, None, None),
                ("2024-06", 10, 6, 4, 0.40, 1.0)]
    for g, e in zip(got, expected, strict=True):
        assert g[0] == e[0]
        assert [v is None for v in g] == [v is None for v in e]
        assert [v for v in g[1:] if v is not None] == pytest.approx(
            [v for v in e[1:] if v is not None])
    t = kpi_sql.totals(con)
    assert (t.revenue_with_cost, t.cost_of_goods, t.gross_margin, t.margin_pct,
            t.cost_coverage) == pytest.approx((190, 110, 80, 80 / 190, 1.0))
    assert round(t.margin_pct, 6) == 0.421053


# tests/fixtures/synthetic_partial_cost.csv: unit cost is blank on every P2 line.
# Jan: O1 P1 2x10 = 20 (cost 2x6 = 12); O1 POST 5 (postage: its cost is ignored);
#      O2 P2 3x4 = 12 (no cost); C1 P1 -10 (cost -6)
#      gross 32, product revenue 22, revenue with cost 20 - 10 = 10, cost 6,
#      margin 4, margin % 0.40, coverage = sold with cost 20 / gross 32 = 0.625
# Feb: O3 P2 5x4 = 20 (no cost); O4 P3 1x30 = 30 (cost 18)
#      gross 50, revenue with cost 30, cost 18, margin 12, margin % 0.40, coverage 0.60
# Mar: O5 P2 2x4 = 8 (no cost): revenue with cost 0, cost 0, margin 0,
#      margin % n/a, coverage 0
# Total: gross 90, revenue with cost 40, cost 24, margin 16, margin % 0.40,
#        coverage 50/90 = 0.555556; three W202 warnings (the P2 lines)

PARTIAL_COST = Path(__file__).parent / "fixtures" / "synthetic_partial_cost.csv"


def test_partly_filled_cost_gives_margin_on_costed_lines_and_the_coverage():
    result = clean(read_sheet(PARTIAL_COST))
    assert len(result.accepted) == 7 and not result.rejected
    assert result.warnings_by_code() == {"W202": 3}
    assert [w.row for w in result.warnings] == [4, 6, 8]
    con = kpi_sql.load(result.accepted)
    rows = [(m.month, m.gross_sales, m.product_revenue, m.revenue_with_cost, m.cost_of_goods,
             m.gross_margin, m.margin_pct, m.cost_coverage) for m in kpi_sql.monthly(con)]
    assert rows[0][0] == "2024-01"
    assert rows[0][1:] == pytest.approx((32, 22, 10, 6, 4, 0.40, 0.625))
    assert rows[1][0] == "2024-02"
    assert rows[1][1:] == pytest.approx((50, 50, 30, 18, 12, 0.40, 0.60))
    assert rows[2][:6] == ("2024-03", 8, 8, 0, 0, 0)
    assert rows[2][6:] == (None, 0.0)
    t = kpi_sql.totals(con)
    assert (t.gross_sales, t.revenue_with_cost, t.cost_of_goods, t.gross_margin,
            t.margin_pct, t.cost_coverage) == pytest.approx((90, 40, 24, 16, 0.40, 50 / 90))


def test_no_cost_column_means_margin_not_available_not_zero():
    # the line-type fixture without its unit_cost column
    sheet = read_sheet(LINE_TYPES_FIXTURE)
    sheet.columns = {k: v for k, v in sheet.columns.items() if v != "unit_cost"}
    result = clean(sheet)
    assert not result.has_cost and "W202" not in result.warnings_by_code()
    con = kpi_sql.load(result.accepted)
    assert not kpi_sql.has_cost_data(con)
    for m in kpi_sql.monthly(con):
        assert (m.revenue_with_cost, m.cost_of_goods, m.gross_margin, m.margin_pct,
                m.cost_coverage) == (None, None, None, None, None)
    t = kpi_sql.totals(con)
    assert (t.revenue_with_cost, t.cost_of_goods, t.gross_margin, t.margin_pct,
            t.cost_coverage) == (None, None, None, None, None)


def test_cost_on_non_product_lines_only_is_not_cost_data():
    # a postage line with a cost does not make a product margin
    result = clean(read_sheet(PARTIAL_COST))
    postage_only = [ln for ln in result.accepted if ln.line_type == "postage"]
    con = kpi_sql.load(postage_only)
    assert not kpi_sql.has_cost_data(con)
    assert kpi_sql.monthly(con)[0].gross_margin is None


# ---- repeat customers and revenue without a customer ID ---------------------
# tests/fixtures/synthetic_kpi_lines.csv (customers who bought, i.e. a product
# line with quantity above 0; O3 and O9 have no customer ID):
# Jan: A (O1), B (O2) -> 2 customers; first month of the file: rate n/a.
#      Without ID: O3 10.00 of net 55.50 -> 0.180180
# Feb: A (O4, O6: counted once), C (O5) -> 2; A bought in Jan -> 1 repeat, rate 0.50.
#      Without ID: 0 of 93 -> 0
# Mar: D (O7; C2 is D's return), B (O8) -> 2; B bought in Jan -> 1 repeat, rate 0.50.
#      Without ID: O9 5.50 of 41.50 -> 0.132530
# Apr: only C3, a return by C: 0 customers, rate n/a; net -10 -> share n/a
# May: nothing: 0 customers, rate n/a; net 0 -> share n/a
# Jun: A (O10) -> 1 customer, 1 repeat, rate 1.00; without ID 0 of 10 -> 0
# Overall: A, B, C, D bought -> 4 customers. A (Jan, Feb, Jun) and B (Jan, Mar)
#   bought in more than one month -> 2 repeat, rate 0.50. C's April return is
#   not a purchase, so C bought in Feb only. Without ID 15.50 of 190 -> 0.081579

def test_repeat_customers_match_hand_calculation(con):
    got = [(m.month, m.customers, m.repeat_customers, m.repeat_rate, m.revenue_no_customer,
            m.no_customer_share) for m in kpi_sql.monthly(con)]
    expected = [("2024-01", 2, 0, None, 10.00, 10 / 55.50),
                ("2024-02", 2, 1, 0.50, 0, 0.0),
                ("2024-03", 2, 1, 0.50, 5.50, 5.50 / 41.50),
                ("2024-04", 0, 0, None, 0, None),
                ("2024-05", 0, 0, None, 0, None),
                ("2024-06", 1, 1, 1.0, 0, 0.0)]
    for g, e in zip(got, expected, strict=True):
        assert g[:3] == e[:3]
        assert [v is None for v in g] == [v is None for v in e]
        assert [v for v in g[3:] if v is not None] == pytest.approx(
            [v for v in e[3:] if v is not None])
    t = kpi_sql.totals(con)
    assert (t.customers, t.repeat_customers) == (4, 2)
    assert (t.repeat_rate, t.revenue_no_customer) == pytest.approx((0.50, 15.50))
    assert round(t.no_customer_share, 6) == 0.081579


# tests/fixtures/synthetic_repeat_customers.csv, made up for this test:
# Jan: A buys twice (O1 P1 20 + POST 5, O2 P2 8): one customer, not two.
#      O3 has no customer: P1 30 + POST 5 = 35 (postage counts in net revenue)
#      net 20 + 5 + 8 + 30 + 5 = 68; customers 1, repeat 0, rate n/a (first month);
#      without ID 35/68 = 0.514706
# Feb: B buys O4 10; C only returns (C1 -8), so C is not a customer;
#      O5 BANK CHARGES 15 has no customer but is a fee, not revenue
#      net 10 - 8 = 2; customers 1 (B), repeat 0 -> rate 0.00 (not n/a: there is an
#      earlier month, B simply was not in it); without ID 0/2 = 0
# Mar: A (O6 10) and B (O7 16) bought before, D (O8 10) is new;
#      O9 M 4 is an adjustment without customer (in net revenue)
#      net 36 + 4 = 40; customers 3, repeat 2, rate 2/3; without ID 4/40 = 0.10
# Apr: O10 P2 8 without customer; D returns C2 -10
#      net -2; customers 0, rate n/a; without ID 8, share n/a (net not above 0)
# Overall: customers A, B, D = 3 (C never bought); A (Jan, Mar) and B (Feb, Mar)
#   repeat, D (Mar only) does not -> 2/3. Without ID 35 + 0 + 4 + 8 = 47 of net
#   68 + 2 + 40 - 2 = 108 -> 0.435185

REPEAT_FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_repeat_customers.csv"


def test_repeat_fixture_counts_buyers_once_and_keeps_fees_out():
    result = clean(read_sheet(REPEAT_FIXTURE))
    assert len(result.accepted) == 14 and not result.rejected
    assert result.warnings_by_code()["W201"] == 5
    con = kpi_sql.load(result.accepted)
    got = [(m.month, m.net_revenue, m.customers, m.repeat_customers, m.repeat_rate,
            m.revenue_no_customer, m.no_customer_share) for m in kpi_sql.monthly(con)]
    expected = [("2024-01", 68, 1, 0, None, 35, 35 / 68),
                ("2024-02", 2, 1, 0, 0.0, 0, 0.0),
                ("2024-03", 40, 3, 2, 2 / 3, 4, 0.10),
                ("2024-04", -2, 0, 0, None, 8, None)]
    for g, e in zip(got, expected, strict=True):
        assert (g[0], g[2], g[3]) == (e[0], e[2], e[3])
        assert [v is None for v in g] == [v is None for v in e]
        assert [v for v in g[1:] if v is not None] == pytest.approx(
            [v for v in e[1:] if v is not None])
    t = kpi_sql.totals(con)
    assert (t.customers, t.repeat_customers, t.net_revenue) == (3, 2, pytest.approx(108))
    assert t.repeat_rate == pytest.approx(2 / 3)
    assert t.revenue_no_customer == pytest.approx(47)
    assert round(t.no_customer_share, 6) == 0.435185


def test_no_customers_at_all_gives_not_available_rates():
    result = clean(read_sheet(REPEAT_FIXTURE))
    anonymous = [ln for ln in result.accepted if ln.customer_id is None]
    con = kpi_sql.load(anonymous)
    t = kpi_sql.totals(con)
    assert (t.customers, t.repeat_customers, t.repeat_rate) == (0, 0, None)
    # everything that is revenue has no customer: 35 + 4 + 8 = 47, the fee is left out
    assert (t.revenue_no_customer, t.no_customer_share) == pytest.approx((47, 1.0))
