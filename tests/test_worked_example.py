"""The end-to-end worked example in docs/WORKED_EXAMPLE.md, checked by hand.

tests/fixtures/synthetic_worked_example.csv is made up: 12 rows of a shop
selling mugs (8.00, cost 3.00) and cards (1.50, cost 0.50) in February and
March 2024. Row numbers count the header as row 1.

Rejected: row 5 repeats row 4 (E108); row 10 has price 0.00 (E106).
12 read = 10 accepted + 2 rejected.

Feb  A1 MUG 3 x 8 = 24.00, A2 CARD 10 x 1.50 = 15.00, A3 MUG 2 x 8 = 16.00
     gross 55.00; CA2 -4 x 1.50 = -6.00; product revenue 49.00
     postage (A1 POST) 4.50; net 53.50; orders A1 A2 A3 = 3; AOV 55 / 3 = 18.33
     cost 9 + 5 + 6 - 2 = 18.00; margin 49 - 18 = 31.00 (63.3%)
     customers K1 K2 (A3 has none) = 2; first month so repeat rate n/a
     no customer ID: A3 16.00 of 53.50 = 29.9%
Mar  A4 CARD 5 x 1.50 = 7.50, A4 MUG 1 x 8 = 8.00, A6 CARD 6 x 1.50 = 9.00
     gross 24.50; CA7 -1 x 8 = -8.00; product revenue = net 16.50
     orders A4 A6 = 2; AOV 24.50 / 2 = 12.25
     cost 2.50 + 3 + 3 - 3 = 5.50; margin 11.00 (66.7%)
     customers K1 K3 = 2; K1 bought in Feb, so 1 repeat, rate 50%
     bank charge A8 2.00 is a fee: not in revenue
     growth 16.50 / 53.50 - 1 = -69.2%: at least 25%, so rule 1 flags March
Total gross 79.50, returns -14.00, product 65.50, net 70.00, 5 orders,
     AOV 79.50 / 5 = 15.90, cost 23.50, margin 42.00 (42 / 65.5 = 64.1%),
     customers K1 K2 K3 = 3, repeat (two months) K1 = 1, 33.3%,
     no customer ID 16.00 of 70.00 = 22.9%
Cancellations: CA2 (K2, CARD, 4) is covered by A2's 10 cards: matched.
     CA7 (K3, MUG, 1): K3's only mug sale was row 10, which was rejected,
     so nothing is left to match: unmatched, value -8.00.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pytest

from kpi_workbook import flags, kpi_sql
from kpi_workbook.cancellations import MATCHED, UNMATCHED, match_cancellations
from kpi_workbook.clean import clean
from kpi_workbook.reader import read_sheet

FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_worked_example.csv"
PERIOD = (date(2024, 2, 1), date(2024, 3, 31))


@pytest.fixture(scope="module")
def result():
    return clean(read_sheet(FIXTURE))


@pytest.fixture(scope="module")
def con(result):
    return kpi_sql.load(result.accepted, *PERIOD)


def test_rows_read_equal_accepted_plus_rejected(result):
    assert len(result.accepted) == 10
    got = [(r.row, [i.code for i in r.issues]) for r in result.rejected]
    assert got == [(5, ["E108"]), (10, ["E106"])]


def test_line_types(result):
    types = {ln.row: ln.line_type for ln in result.accepted}
    assert types[3] == "postage"
    assert types[13] == "fee"
    assert {r for r, t in types.items() if t == "product"} == {2, 4, 6, 7, 8, 9, 11, 12}


def test_months_match_hand_calculation(con):
    feb, mar = kpi_sql.monthly(con)
    assert (feb.month, mar.month) == ("2024-02", "2024-03")
    expected = {
        # gross, returns, product, postage, net, orders, aov, cost, margin, margin %
        "2024-02": (55.00, -6.00, 49.00, 4.50, 53.50, 3, 55 / 3, 18.00, 31.00, 31 / 49),
        "2024-03": (24.50, -8.00, 16.50, 0.00, 16.50, 2, 12.25, 5.50, 11.00, 11 / 16.5),
    }
    for m in (feb, mar):
        gross, ret, prod, post, net, orders, aov, cost, margin, pct = expected[m.month]
        assert m.gross_sales == pytest.approx(gross)
        assert m.returns == pytest.approx(ret)
        assert m.product_revenue == pytest.approx(prod)
        assert m.postage == pytest.approx(post)
        assert m.net_revenue == pytest.approx(net)
        assert m.orders == orders
        assert m.aov == pytest.approx(aov)
        assert m.cost_of_goods == pytest.approx(cost)
        assert m.gross_margin == pytest.approx(margin)
        assert m.margin_pct == pytest.approx(pct)
        assert m.month_status == "full"
    assert feb.fees_excluded == 0 and mar.fees_excluded == pytest.approx(2.00)
    assert feb.mom_growth is None
    assert mar.mom_growth == pytest.approx(16.5 / 53.5 - 1)
    assert round(mar.mom_growth * 100, 1) == -69.2
    assert (feb.customers, feb.repeat_customers, feb.repeat_rate) == (2, 0, None)
    assert (mar.customers, mar.repeat_customers) == (2, 1)
    assert mar.repeat_rate == pytest.approx(0.5)
    assert feb.revenue_no_customer == pytest.approx(16.00)
    assert feb.no_customer_share == pytest.approx(16 / 53.5)
    assert feb.yoy_growth is None and mar.yoy_growth is None


def test_totals_match_hand_calculation(con):
    t = kpi_sql.totals(con)
    assert t.gross_sales == pytest.approx(79.50)
    assert t.returns == pytest.approx(-14.00)
    assert t.product_revenue == pytest.approx(65.50)
    assert t.net_revenue == pytest.approx(70.00)
    assert t.orders == 5
    assert t.aov == pytest.approx(15.90)
    assert t.fees_excluded == pytest.approx(2.00)
    assert t.cost_of_goods == pytest.approx(23.50)
    assert t.gross_margin == pytest.approx(42.00)
    assert round(t.margin_pct * 100, 1) == 64.1
    assert t.cost_coverage == pytest.approx(1.0)
    assert (t.customers, t.repeat_customers) == (3, 1)
    assert t.repeat_rate == pytest.approx(1 / 3)
    assert t.revenue_no_customer == pytest.approx(16.00)
    assert round(t.no_customer_share * 100, 1) == 22.9
    assert t.cash_in == pytest.approx(70.00)
    assert t.cash_out is None


def test_cancellations_matched_and_unmatched(result):
    report = match_cancellations(result.accepted)
    got = {c.line.order_id: (c.status, c.matched_units, c.unmatched_units)
           for c in report.checks}
    assert got == {"CA2": (MATCHED, 4, 0), "CA7": (UNMATCHED, 0, 1)}
    assert report.unmatched_value == pytest.approx(-8.00)


def test_only_march_is_flagged_and_only_by_rule_1(con):
    series = flags.series_from_months(kpi_sql.monthly(con))
    results = flags.all_flags(series)
    unusual = [(f.flag.month, f.flag.rule) for f in flags.unusual_months(series, results)]
    assert unusual == [("2024-03", "mom")]
    for rule in ("yoy", "mad"):
        assert flags.status_counts(results[rule])[flags.NOT_ENOUGH_HISTORY] == 2


# --- docs/WORKED_EXAMPLE.md must stay true to the file and the code ---------

ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "docs" / "WORKED_EXAMPLE.md").read_text()
DOC_COLUMNS = ["order_id", "order_date", "customer_id", "product_id",
               "quantity", "unit_price", "unit_cost"]


def test_doc_input_table_is_the_fixture():
    import csv

    with FIXTURE.open(newline="") as f:
        rows = [[r[c] for c in DOC_COLUMNS] for r in csv.DictReader(f)]
    table = re.findall(r"^\| (\d+) \| (.*) \|$", DOC, flags=re.M)
    got = [[cell.strip() for cell in rest.split("|")] for _, rest in table]
    assert [int(n) for n, _ in table] == list(range(2, 2 + len(rows)))
    assert got == rows


def test_doc_build_output_is_what_build_prints(capsys, tmp_path, monkeypatch):
    from kpi_workbook.cli import main

    monkeypatch.chdir(ROOT)
    out = tmp_path / "worked_example.xlsx"
    code = main(["build", str(FIXTURE.relative_to(ROOT)), "--period-start", "2024-02-01",
                 "--period-end", "2024-03-31", "-o", str(out)])
    assert code == 0
    printed = capsys.readouterr().out.replace(str(out), "out/worked_example.xlsx")
    block = DOC.split("It prints:\n\n```\n", 1)[1].split("```", 1)[0]
    assert block == printed


def test_doc_period_lines_without_a_stated_period(capsys, tmp_path):
    from kpi_workbook.cli import main

    assert main(["build", str(FIXTURE), "-o", str(tmp_path / "x.xlsx")]) == 0
    printed = capsys.readouterr().out
    for line in printed.splitlines():
        if line.lstrip().startswith(("period:", "latest full month:")):
            assert f"    {line.strip()}\n" in DOC, line


def test_doc_command_and_links():
    assert ("kpi-workbook build tests/fixtures/synthetic_worked_example.csv "
            "--period-start 2024-02-01 --period-end 2024-03-31 "
            "-o out/worked_example.xlsx") in DOC
    readme = (ROOT / "README.md").read_text()
    how = (ROOT / "docs" / "HOW_IT_WORKS.md").read_text()
    assert "(docs/WORKED_EXAMPLE.md)" in readme
    assert "(WORKED_EXAMPLE.md)" in how
