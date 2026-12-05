"""The made-up illustration shop: gross margin and the cash view, worked by hand.

tests/fixtures/synthetic_illustration_shop.xlsx is MADE UP (written by
scripts/make_synthetic_illustration.py). It is in the template, with unit_cost
on every product line and an Expenses sheet, because the real UCI data has
neither. No finding is drawn from it. Period stated as 2024-01-01 to
2024-04-30, opening balance 400.

Products (price / cost per unit): mug 8 / 3, candle 12 / 5, print 20 / 9.

    month  lines                                    product  postage  net rev  cost  margin
    Jan    S1001 5 mugs 40 + post 4.50;
           S1002 3 candles 36; S1003 2 prints 40      116      4.50    120.50    48     68
    Feb    S1004 4 prints 80; C1001 -1 print -20;
           S1005 10 mugs 80                           140      0       140.00    57     83
    Mar    S1006 6 mugs 48 + 2 candles 24;
           S1007 3 prints 60                          132      0       132.00    55     77
    Apr    S1008 5 candles 60;
           S1009 4 mugs 32 + post 4.50                 92      4.50     96.50    37     55
    total                                             480      9.00    489.00   197    283

    Feb cost: 36 - 9 (the returned print goes back at cost) + 30 = 57.
    Margin % = 283 / 480 = 58.96%, shown as 59.0%. Cost coverage 100%:
    every product line has a cost. Postage is not in margin.
    Orders 9 (S1001-S1009; C1001 is a return); gross product sales 500
    (480 plus the 20 returned), AOV 500 / 9 = 55.56.
    Repeat customers: K1 (Jan, Feb), K2 (Jan, Mar), K3 (Jan, Apr),
    K4 (Feb, Apr) bought again in a later month, K5 only in March: 4 of 5 = 80%.

    month  cash in  cash out                    net flow  opening  closing
    Jan    120.50   rent 100 + stock 150 = 250   -129.50   400.00   270.50
    Feb    140.00   rent 100 + card fees 4.20     35.80    270.50   306.30
    Mar    132.00   rent 100 + stock 90 = 190    -58.00    306.30   248.30
    Apr     96.50   rent 100 + wages 60 = 160    -63.50    248.30   184.80
    total  489.00   704.20                       -215.20   closing 184.80 = 400 + 489 - 704.20
"""
from datetime import date
from pathlib import Path

import pytest
from openpyxl import load_workbook

from kpi_workbook import kpi_sql, reconcile
from kpi_workbook.clean import clean
from kpi_workbook.cli import main
from kpi_workbook.expenses import clean_expenses, expense_source, read_expenses
from kpi_workbook.reader import read_sheet

ROOT = Path(__file__).resolve().parents[1]
SHOP = ROOT / "tests" / "fixtures" / "synthetic_illustration_shop.xlsx"
PERIOD = (date(2024, 1, 1), date(2024, 4, 30))
BUILD_ARGS = [str(SHOP), "--period-start", "2024-01-01", "--period-end", "2024-04-30",
              "--opening-balance", "400"]


def load():
    sales = clean(read_sheet(SHOP))
    exp = clean_expenses(read_expenses(*expense_source(SHOP, None)),
                         kpi_sql.data_period(sales.accepted, *PERIOD))
    con = kpi_sql.load(sales.accepted, *PERIOD, expenses=exp.accepted, opening_balance=400.0)
    return sales, exp, con


def sheet_values(path):
    book = load_workbook(path)
    return {ws.title: [list(r) for r in ws.iter_rows(values_only=True)] for ws in book}


def test_committed_file_is_what_the_script_writes(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "make_illustration", ROOT / "scripts" / "make_synthetic_illustration.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    fresh = script.write(tmp_path / "shop.xlsx")
    assert sheet_values(fresh) == sheet_values(SHOP)


def test_the_file_says_it_is_made_up():
    book = load_workbook(SHOP)
    assert book.sheetnames == ["Sales", "Expenses", "About this file"]
    assert book["About this file"]["A1"].value.startswith("MADE-UP DATA.")
    assert "No finding is drawn from it." in book["About this file"]["A3"].value
    descriptions = [r[4] for r in book["Sales"].iter_rows(min_row=2, values_only=True)
                    if r[3] != "POST"]
    assert descriptions and all(d.startswith("made-up") for d in descriptions)
    assert all(r[3].startswith("made-up")
               for r in book["Expenses"].iter_rows(min_row=2, values_only=True))


def test_every_row_is_accepted():
    sales, exp, _ = load()
    assert (sales.rows_read, len(sales.accepted), len(sales.rejected)) == (13, 13, 0)
    # no W201 (every line has a customer) and no W202 (every product line has a cost)
    assert sales.warnings_by_code() == {}
    assert (exp.rows_read, len(exp.accepted), len(exp.rejected)) == (8, 8, 0)


def test_monthly_margin_matches_hand_calculation():
    _, _, con = load()
    got = [(m.month, m.product_revenue, m.postage, m.net_revenue, m.cost_of_goods,
            m.gross_margin, round(m.margin_pct, 4), m.cost_coverage)
           for m in kpi_sql.monthly(con)]
    assert got == [
        ("2024-01", 116, 4.5, 120.5, 48, 68, round(68 / 116, 4), 1.0),
        ("2024-02", 140, 0, 140, 57, 83, round(83 / 140, 4), 1.0),
        ("2024-03", 132, 0, 132, 55, 77, round(77 / 132, 4), 1.0),
        ("2024-04", 92, 4.5, 96.5, 37, 55, round(55 / 92, 4), 1.0),
    ]


def test_monthly_cash_matches_hand_calculation():
    _, _, con = load()
    got = [(m.cash_in, round(m.cash_out, 2), round(m.net_cash_flow, 2),
            round(m.opening_balance, 2), round(m.closing_balance, 2))
           for m in kpi_sql.monthly(con)]
    assert got == [(120.5, 250, -129.5, 400, 270.5), (140, 104.2, 35.8, 270.5, 306.3),
                   (132, 190, -58, 306.3, 248.3), (96.5, 160, -63.5, 248.3, 184.8)]


def test_totals_match_hand_calculation():
    _, _, con = load()
    t = kpi_sql.totals(con)
    assert (t.net_revenue, t.product_revenue, t.orders) == (489, 480, 9)
    assert round(t.aov, 2) == 55.56
    assert (t.gross_margin, t.cost_of_goods, t.revenue_with_cost) == (283, 197, 480)
    assert round(t.margin_pct, 4) == 0.5896 and t.cost_coverage == 1.0
    assert (t.customers, t.repeat_customers, t.repeat_rate) == (5, 4, 0.8)
    assert (t.cash_in, round(t.cash_out, 2), round(t.net_cash_flow, 2),
            round(t.closing_balance, 2)) == (489, 704.2, -215.2, 184.8)


def test_build_prints_margin_and_cash(tmp_path, capsys):
    assert main(["build", *BUILD_ARGS, "-o", str(tmp_path / "i.xlsx")]) == 0
    out = capsys.readouterr().out
    assert "rows read: 13  accepted: 13  rejected: 0" in out
    assert "expense rows read: 8  accepted: 8  rejected: 0" in out
    assert ("gross margin: 283.00  margin %: 59.0%  cost of goods: 197.00  "
            "revenue with unit cost: 480.00  cost coverage: 100.0%") in out
    assert ("cash: opening balance 400.00  cash in 489.00  cash out 704.20  "
            "net cash flow -215.20  closing balance 184.80") in out
    assert "not available" not in out.split("latest full month")[0]


def test_margin_and_cash_cells_are_formulas(tmp_path):
    path = tmp_path / "i.xlsx"
    assert main(["build", *BUILD_ARGS, "-o", str(path)]) == 0
    book = load_workbook(path)
    ws, dash = book["Monthly"], book["Dashboard"]
    assert [ws.cell(1, c).value for c in range(14, 19)] == [
        "revenue_with_cost", "cost_of_goods", "gross_margin", "margin_pct", "cost_coverage"]
    assert ws["P3"].value == "=N3-O3"
    assert ws["Q3"].value == '=IF(N3<=0,"n/a",P3/N3)'
    assert ws["AC3"].value == "=SUMIFS(Expenses!$F$2:$F$9,Expenses!$C$2:$C$9,A3)"
    assert ws["AF5"].value == "=AE5+AD5"
    assert (dash["B17"].value, dash["B31"].value, dash["B35"].value) == (
        "=SUM(Monthly!P2:P5)", 400, "=Monthly!AF5")
    assert dash["A2"].value == "Source: synthetic_illustration_shop.xlsx"


def test_workbook_values_laid_out_like_build_reconcile_with_sql(tmp_path):
    from test_reconcile import value_book  # a workbook laid out like `build` output

    _, _, con = load()
    months, totals = kpi_sql.monthly(con), kpi_sql.totals(con)
    types = kpi_sql.line_type_totals(con)
    value_book(tmp_path / "v.xlsx", months, totals, types)
    report = reconcile.compare(tmp_path / "v.xlsx", months, totals, types)
    assert report.checks and report.matched == len(report.checks)


def test_recalculated_workbook_matches_sql(tmp_path):
    from test_reconcile import soffice_or_skip

    soffice = soffice_or_skip()
    path = tmp_path / "i.xlsx"
    assert main(["build", *BUILD_ARGS, "-o", str(path)]) == 0
    out = reconcile.recalculate(path, tmp_path / "calc", soffice)
    ws = load_workbook(out, data_only=True)["Monthly"]
    assert [ws.cell(r, 32).value for r in (2, 3, 4, 5)] == pytest.approx(
        [270.5, 306.3, 248.3, 184.8])
    _, _, con = load()
    report = reconcile.compare(out, kpi_sql.monthly(con), kpi_sql.totals(con),
                               kpi_sql.line_type_totals(con))
    assert report.ok and report.error_cells == []
