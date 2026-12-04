"""CSV export: round trips give identical values, formula-like text is escaped."""

import csv
from pathlib import Path

import pytest
from openpyxl import load_workbook

from kpi_workbook import kpi_sql
from kpi_workbook.clean import clean
from kpi_workbook.cli import main
from kpi_workbook.export import (CLEAN_FILE, REJECTED_FILE, SUMMARY_FILE, escape,
                                 export_csv, read_export, unescape)
from kpi_workbook.reader import RawSheet, read_sheet
from kpi_workbook.workbook import REJECTED_HEADERS, build_workbook
from test_reconcile import soffice_or_skip

FIXTURES = Path(__file__).parent / "fixtures"
EVIL = ['=HYPERLINK("http://x","click")', "+1+2", "-2+3", "@SUM(A1)", "\t=1+1",
        "'=1+1"]


def export(tmp_path, sheet, **load):
    result = clean(sheet)
    con = kpi_sql.load(result.accepted, **load)
    months, totals = kpi_sql.monthly(con), kpi_sql.totals(con)
    report = export_csv(tmp_path / "csv", result, totals, months, kpi_sql.period(con))
    return result, totals, report


def raw_fields(path):
    """The fields exactly as written, without undoing the escape."""
    with Path(path).open(newline="", encoding="utf-8-sig") as fh:
        return list(csv.reader(fh))


@pytest.mark.parametrize("text, written", [
    ("=1+1", "'=1+1"),
    ("+44 20 7946 0000", "'+44 20 7946 0000"),
    ("-2+3", "'-2+3"),
    ("@SUM(A1)", "'@SUM(A1)"),
    ("\t=1+1", "'\t=1+1"),
    ("\r=1+1", "'\r=1+1"),
    ("'quoted", "''quoted"),      # so that one apostrophe can always be dropped
    ("A=B", "A=B"),               # only the first character matters
    ("SET OF 3 CAKE TINS", "SET OF 3 CAKE TINS"),
    ("", ""),
])
def test_escape_and_unescape(text, written):
    assert escape(text) == written
    assert unescape(written) == text


def test_clean_data_round_trips_through_the_reader(tmp_path):
    """clean_data.csv read back by the tool itself gives the same accepted lines,
    row numbers included, on the hand-checked fixture."""
    result, _, report = export(tmp_path, read_sheet(FIXTURES / "synthetic_kpi_lines.csv"))
    assert report.rows == {CLEAN_FILE: 18, REJECTED_FILE: 0, SUMMARY_FILE: 35}
    rows = read_export(report.paths[CLEAN_FILE])
    headers = list(rows[0])
    sheet = RawSheet("clean_data.csv", headers, dict(enumerate(headers)),
                     [(int(r["source_row"]), r) for r in rows])
    again = clean(sheet)
    assert again.accepted == result.accepted and not again.rejected
    # first line by hand: O1, 2 x 10.00, cost 6.00
    assert rows[0] == {"source_row": "2", "order_id": "O1", "order_date": "2024-01-03 10:00:00",
                       "month": "2024-01", "customer_id": "A", "product_id": "P1",
                       "description": "made-up product 1", "line_type": "product",
                       "quantity": "2", "unit_price": "10.0", "unit_cost": "6.0",
                       "amount": "20.0", "country": "UK"}
    # a blank customer stays blank, not 'None'
    assert rows[3]["customer_id"] == ""


def test_summary_values_equal_sql_and_hand_checked_figures(tmp_path):
    _, totals, report = export(tmp_path, read_sheet(FIXTURES / "synthetic_kpi_lines.csv"))
    values = {r["metric"]: r["value"] for r in read_export(report.paths[SUMMARY_FILE])}
    for name in ("net_revenue", "gross_sales", "aov", "gross_margin", "margin_pct",
                 "repeat_rate", "no_customer_share"):
        assert float(values[name]) == getattr(totals, name)  # identical, not approx
    # the figures worked by hand in docs/HOW_IT_WORKS.md
    assert (values["net_revenue"], values["orders"], values["aov"]) == ("190.0", "10", "23.5")
    assert (values["gross_margin"], values["cost_of_goods"]) == ("80.0", "110.0")
    assert (values["customers"], values["repeat_customers"]) == ("4", "2")
    assert values["rows_read"] == values["rows_accepted"] == "18"
    assert values["period_start"] == "2024-01-03" and values["months"] == "6"
    # not available is written as the reason, never as 0
    assert values["cash_out"] == "not available: no expense data"
    assert values["stated_opening_balance"] == "not available: no opening balance"


def test_summary_without_cost_data_says_why(tmp_path):
    _, _, report = export(tmp_path, read_sheet(FIXTURES / "synthetic_repeat_customers.csv"))
    values = {r["metric"]: r["value"] for r in read_export(report.paths[SUMMARY_FILE])}
    for name in ("gross_margin", "margin_pct", "cost_coverage"):
        assert values[name] == "not available: no cost data"


def evil_sheet():
    cols = ["order_id", "order_date", "customer_id", "product_id", "description",
            "quantity", "unit_price", "country"]
    rows = [(i + 2, {"order_id": f"O{i}", "order_date": "2024-01-01", "customer_id": text,
                     "product_id": text, "description": text, "quantity": "-1" if i else "2",
                     "unit_price": "1.5", "country": text})
            for i, text in enumerate(EVIL)]
    # a rejected row whose bad value is itself formula-like
    rows.append((9, {"order_id": "O9", "order_date": "=NOW()", "customer_id": "C",
                     "product_id": "P", "description": "", "quantity": "1",
                     "unit_price": "-5.00", "country": "UK"}))
    return RawSheet("evil.csv", cols, dict(enumerate(cols)), rows)


def test_formula_like_text_is_escaped_and_round_trips(tmp_path):
    result, _, report = export(tmp_path, evil_sheet())
    written = raw_fields(report.paths[CLEAN_FILE])
    header = written[0]
    text_cols = [header.index(c) for c in ("customer_id", "product_id", "description",
                                           "country")]
    for line, fields in zip(result.accepted, written[1:]):
        for c in text_cols:
            assert fields[c] == "'" + line.description  # every text field, escaped
    # numbers stay numbers: a return of one unit is -1, not '-1
    assert [f[header.index("quantity")] for f in written[1:]] == ["2", "-1", "-1", "-1",
                                                                  "-1", "-1"]
    assert [f[header.index("amount")] for f in written[1:]] == ["3.0"] + ["-1.5"] * 5
    # 4 text columns x 6 lines; month, order_id and line_type are safe
    assert report.escaped[CLEAN_FILE] == 24
    back = read_export(report.paths[CLEAN_FILE])
    # the reader trims spaces and tabs, so "\t=1+1" arrives as "=1+1"
    kept = [t.strip() for t in EVIL]
    assert [ln.description for ln in result.accepted] == kept
    assert [r["description"] for r in back] == kept
    assert [r["customer_id"] for r in back] == kept

    rejected = raw_fields(report.paths[REJECTED_FILE])
    assert rejected[0] == REJECTED_HEADERS
    assert [(r[2], r[3], r[6]) for r in rejected[1:]] == [
        ("order_date", "E102", "'=NOW()"), ("unit_price", "E107", "'-5.00")]
    assert [r["value"] for r in read_export(report.paths[REJECTED_FILE])] == ["=NOW()",
                                                                              "-5.00"]


def test_rejected_rows_csv_matches_the_rejected_rows_sheet(tmp_path):
    sheet = read_sheet(FIXTURES / "synthetic_bad_rows.csv")
    result, _, report = export(tmp_path, sheet)
    months = kpi_sql.monthly(kpi_sql.load(result.accepted))
    book = load_workbook(build_workbook(result, months, tmp_path / "b.xlsx"))
    on_sheet = [[("" if v is None else str(v)) for v in row]
                for row in book["Rejected Rows"].iter_rows(min_row=2, values_only=True)]
    in_csv = [list(r.values()) for r in read_export(report.paths[REJECTED_FILE])]
    assert in_csv == on_sheet and len(in_csv) == 9
    assert ["synthetic_bad_rows.csv", "10", "unit_price", "E107"] in [r[:4] for r in in_csv]


def test_build_export_csv_command(tmp_path, capsys):
    out = tmp_path / "export"
    assert main(["build", str(FIXTURES / "synthetic_cash_sales.csv"), "--expenses",
                 str(FIXTURES / "synthetic_cash_expenses.csv"), "--period-start", "2024-01-01",
                 "--period-end", "2024-03-31", "--opening-balance", "500",
                 "-o", str(tmp_path / "cash.xlsx"), "--export-csv", str(out)]) == 0
    printed = capsys.readouterr().out
    assert f"wrote {out / CLEAN_FILE} (7 rows, 0 text fields escaped)" in printed
    # the expense refund typed as -5.00 (E110) is the one escaped value
    assert f"wrote {out / REJECTED_FILE} (7 rows, 1 text fields escaped)" in printed
    values = {r["metric"]: r["value"] for r in read_export(out / SUMMARY_FILE)}
    # hand-checked in tests/test_cash.py: 500 + 685 - 635.50 = 549.50
    assert (values["cash_in"], values["cash_out"], values["net_cash_flow"],
            values["stated_opening_balance"], values["closing_balance"]) == (
        "685.0", "635.5", "49.5", "500.0", "549.5")
    assert values["expense_rows_rejected"] == "7"


def test_spreadsheet_opens_escaped_fields_as_text(tmp_path):
    """LibreOffice imports the exported CSV; no escaped field becomes a formula,
    while the same text without the apostrophe does (the control)."""
    soffice = soffice_or_skip()
    from kpi_workbook.reconcile import recalculate

    _, _, report = export(tmp_path, evil_sheet())
    control = tmp_path / "control" / "control.csv"
    control.parent.mkdir()
    control.write_text("value\n=1+1\n", encoding="utf-8")
    for csv_path in (report.paths[CLEAN_FILE], report.paths[REJECTED_FILE], control):
        ws = load_workbook(recalculate(csv_path, tmp_path / "lo" / csv_path.stem,
                                       soffice)).active
        formulas = [c.coordinate for row in ws.iter_rows() for c in row if c.data_type == "f"]
        assert formulas == (["A2"] if csv_path == control else [])


def test_export_on_the_real_uci_extract(tmp_path, capsys):
    sample = Path(__file__).parents[1] / "data" / "sample" / "online_retail_ii_sample.csv"
    out = tmp_path / "uci"
    assert main(["build", str(sample), "--mapping", "uci", "-o", str(tmp_path / "u.xlsx"),
                 "--max-messages", "0", "--export-csv", str(out)]) == 0
    printed = capsys.readouterr().out
    assert f"wrote {out / CLEAN_FILE} (18,323 rows, 0 text fields escaped)" in printed
    assert f"wrote {out / REJECTED_FILE} (646 rows, 0 text fields escaped)" in printed
    values = {r["metric"]: r["value"] for r in read_export(out / SUMMARY_FILE)}
    assert (values["rows_read"], values["rejected_E106"], values["rejected_E108"]) == (
        "18969", "133", "513")
    assert (values["net_revenue"], values["orders"]) == ("420442.17", "770")
    assert values["gross_margin"] == "not available: no cost data"
    amounts = [float(r["amount"]) for r in read_export(out / CLEAN_FILE)
               if r["line_type"] in ("product", "postage", "discount", "adjustment")]
    assert round(sum(amounts), 2) == 420442.17
