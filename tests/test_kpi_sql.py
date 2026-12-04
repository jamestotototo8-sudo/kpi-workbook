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
    assert kpi_sql.totals(con) == kpi_sql.Totals(0.0, 0.0, 0.0, 0, None)
