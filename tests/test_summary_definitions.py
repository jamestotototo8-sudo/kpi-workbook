"""The one-page Summary sheet and the Definitions sheet, on made-up fixtures.

synthetic_yoy_partial.csv (hand-checked in test_flags.py and test_flags_sheet.py):
15 months, 2023-01 (20, partial) to 2024-03 (15, partial), 15 lines and none
rejected. Net revenue 20 + 40 + 8 x 50 + 60 + 100 + 30 + 50 + 15 = 715.00.
The latest full month is 2024-02: month over month 50 / 30 - 1 = +66.7%,
year over year 50 / 40 - 1 = +25.0%. The Flags sheet lists 5 flags and its
count table is in rows 8-11: month over month 4 unusual of 12 tested (4 + 8
normal), year over year 1 of 1, median/MAD 0 of 0. Four months (2023-03,
2023-12, 2024-01, 2024-02) are flagged by at least one rule.

The LibreOffice test is skipped when LibreOffice is not installed, unless
REQUIRE_LIBREOFFICE=1 (set in CI).
"""
import os
import re
from datetime import date
from pathlib import Path

import pytest
from openpyxl import load_workbook

from kpi_workbook import kpi_sql, reconcile
from kpi_workbook.clean import clean
from kpi_workbook.definitions import BY_TERM, DEFINITIONS
from kpi_workbook.expenses import clean_expenses, read_expenses
from kpi_workbook.flags import RULES, rule_text
from kpi_workbook.line_types import LINE_TYPES
from kpi_workbook.reader import read_sheet
from kpi_workbook.validate import CODES
from kpi_workbook.workbook import (DEFINITION_HEADERS, MONTHLY_HEADERS, SUMMARY_KPIS,
                                   SUMMARY_TITLE, build_workbook)

FIXTURES = Path(__file__).parent / "fixtures"
HOW_IT_WORKS = Path(__file__).parent.parent / "docs" / "HOW_IT_WORKS.md"


def build(tmp_path, name="synthetic_yoy_partial.csv"):
    result = clean(read_sheet(FIXTURES / name))
    con = kpi_sql.load(result.accepted)
    months = kpi_sql.monthly(con)
    path = build_workbook(result, months, tmp_path / "out.xlsx", name, kpi_sql.period(con))
    return path, months, kpi_sql.totals(con), kpi_sql.line_type_totals(con)


def summary_rows(ws):
    return {ws.cell(r, 1).value: r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value}


# ---- Summary ----------------------------------------------------------------

def test_summary_is_the_first_sheet_and_opens_first(tmp_path):
    wb = load_workbook(build(tmp_path)[0])
    assert wb.sheetnames[0] == "Summary" and wb.active.title == "Summary"
    assert wb["Summary"]["A1"].value == SUMMARY_TITLE == "KPI summary"
    assert wb["Summary"]["A2"].value == "Source: synthetic_yoy_partial.csv"


def test_summary_kpis_copy_the_dashboard_cell_with_the_same_label(tmp_path):
    wb = load_workbook(build(tmp_path)[0])
    ws, dash = wb["Summary"], wb["Dashboard"]
    rows = summary_rows(ws)
    for label, _ in SUMMARY_KPIS:
        formula = ws.cell(rows[label], 2).value
        (n,) = re.fullmatch(r"=Dashboard!B(\d+)", formula).groups()
        assert dash[f"A{n}"].value == label
        assert ws.cell(rows[label], 2).number_format == dash[f"B{n}"].number_format
        assert ws.cell(rows[label], 2).alignment.wrap_text  # long n/a reasons wrap
    # by hand, against the Dashboard layout (KPIs from row 5, period 29-30, cash 31-35)
    assert [ws.cell(rows[k], 2).value for k in (
        "Net revenue", "Orders", "Average order value",
        "Month-over-month growth, latest full month", "Latest full month",
        "Year-over-year growth, latest full month", "Period start", "Period end",
        "Gross margin", "Repeat-customer rate", "Closing balance, end of period")] == [
        "=Dashboard!B5", "=Dashboard!B12", "=Dashboard!B13", "=Dashboard!B14",
        "=Dashboard!B27", "=Dashboard!B28", "=Dashboard!B29", "=Dashboard!B30",
        "=Dashboard!B17", "=Dashboard!B24", "=Dashboard!B35"]
    assert ws.cell(rows["Net revenue"], 2).number_format == "#,##0.00"
    assert ws.cell(rows["Period start"], 2).number_format == "yyyy-mm-dd"
    assert ws.cell(rows["Month-over-month growth, latest full month"], 2).number_format == "0.0%"


def test_summary_data_quality_and_flags_reference_the_right_cells(tmp_path):
    wb = load_workbook(build(tmp_path)[0])
    ws, dash, flags_ws = wb["Summary"], wb["Dashboard"], wb["Flags"]
    rows = summary_rows(ws)

    def dashboard_label(label):
        (n,) = re.fullmatch(r"=Dashboard!B(\d+)", ws.cell(rows[label], 2).value).groups()
        return dash[f"A{n}"].value

    assert dashboard_label("Rows read") == "Rows read"
    assert dashboard_label("Rows rejected") == "Rows rejected"
    assert dashboard_label("Cancellation lines without a matching sale") == "  unmatched"
    assert dashboard_label("Value without a matching sale") == "Value without a matching sale"
    assert "Expense rows rejected" not in rows  # no Expenses sheet given
    assert ws.cell(rows["Rows read"], 2).number_format == "#,##0"  # General on Dashboard
    # the count table of the Flags sheet is in rows 8-11 on this fixture
    assert [ws.cell(rows[f"Months unusual, {name} rule"], 2).value for name in (
        "month over month", "year over year", "median/MAD")] == [
        "=Flags!B9", "=Flags!B10", "=Flags!B11"]
    assert [flags_ws[f"A{r}"].value for r in (9, 10, 11)] == list(RULES)
    assert flags_ws["B8"].value == "unusual" and flags_ws["C8"].value == "normal"
    r = rows["Months unusual, month over month rule"]
    assert ws.cell(r, 3).value == '="of "&(Flags!B9+Flags!C9)&" months the rule could test"'
    r = rows["Months flagged by at least one rule"]
    assert ws.cell(r, 2).value == '=COUNTIF(Monthly!AG2:AG16,">0")'  # 15 months: rows 2-16


def test_summary_prints_on_one_portrait_page(tmp_path):
    ws = load_workbook(build(tmp_path)[0])["Summary"]
    last = ws.max_row
    assert ws.print_area == f"'Summary'!$A$1:$C${last}"
    assert ws.page_setup.orientation == "portrait"
    assert ws.sheet_properties.pageSetUpPr.fitToPage is True
    assert (ws.page_setup.fitToWidth, ws.page_setup.fitToHeight) == (1, 1)
    assert ws[f"A{last}"].value.startswith("Every value on this page is a formula")


def test_summary_shows_expense_rows_rejected_when_there_are_expenses(tmp_path):
    # the cash example of test_cash.py: 13 expense rows, 7 rejected
    q1 = (date(2024, 1, 1), date(2024, 3, 31))
    sales = clean(read_sheet(FIXTURES / "synthetic_cash_sales.csv"))
    period = kpi_sql.data_period(sales.accepted, *q1)
    exp = clean_expenses(read_expenses(FIXTURES / "synthetic_cash_expenses.csv"), period)
    con = kpi_sql.load(sales.accepted, *q1, expenses=exp.accepted, opening_balance=500.0)
    path = build_workbook(sales, kpi_sql.monthly(con), tmp_path / "cash.xlsx", period=period,
                          expenses=exp, opening_balance=500.0)
    wb = load_workbook(path)
    ws, dash = wb["Summary"], wb["Dashboard"]
    r = summary_rows(ws)["Expense rows rejected"]
    (n,) = re.fullmatch(r"=Dashboard!B(\d+)", ws.cell(r, 2).value).groups()
    assert dash[f"A{n}"].value == "Expense rows rejected" and dash[f"B{n}"].value == 7
    defs = definition_rows(wb["Definitions"])
    assert defs["Expense rows rejected"][2] == (
        f"Dashboard B{n}; only when an Expenses sheet is given")


def test_summary_values_after_recalculation(tmp_path):
    try:
        soffice = reconcile.find_soffice()
    except reconcile.LibreOfficeNotFound:
        if os.environ.get("REQUIRE_LIBREOFFICE") == "1":
            raise
        pytest.skip("LibreOffice not installed")
    path, months, totals, types = build(tmp_path)
    report = reconcile.reconcile(path, months, totals, types, soffice)
    assert report.ok
    # 15 KPIs + rows read, accepted, rejected, unmatched, value + 3 rule counts
    assert report.summary_checked == 23 and report.summary_mismatches == []
    out = reconcile.recalculate(path, tmp_path / "lo", soffice)
    ws = load_workbook(out, data_only=True)["Summary"]
    rows = summary_rows(ws)

    def value(label, col=2):
        return ws.cell(rows[label], col).value

    assert value("Net revenue") == pytest.approx(715.00)
    assert value("Latest full month") == "2024-02"
    assert value("Month-over-month growth, latest full month") == pytest.approx(50 / 30 - 1)
    assert value("Year-over-year growth, latest full month") == pytest.approx(0.25)
    assert value("Gross margin") == "not available: no cost data"
    assert value("Closing balance, end of period") == (
        "not available: no expense data or opening balance")
    assert (value("Rows read"), value("Rows accepted"), value("Rows rejected")) == (15, 15, 0)
    assert [value(f"Months unusual, {n} rule") for n in (
        "month over month", "year over year", "median/MAD")] == [4, 1, 0]
    assert value("Months unusual, month over month rule", 3) == (
        "of 12 months the rule could test")
    assert value("Months unusual, median/MAD rule", 3) == "of 0 months the rule could test"
    assert value("Months flagged by at least one rule") == 4
    assert value("Months flagged by at least one rule", 3).startswith("of 15 months")


def test_reconcile_reports_a_summary_cell_that_differs(tmp_path):
    path = build(tmp_path)[0]
    built = load_workbook(path)
    # stands in for the recalculated file: each copied cell and its copy hold 1.0
    recalculated = load_workbook(path)
    for cell in built["Summary"]["B"]:
        match = reconcile.SUMMARY_COPY.match(str(cell.value))
        if match:
            recalculated[match.group(1)][f"B{match.group(2)}"] = 1.0
            recalculated["Summary"][cell.coordinate] = 1.0
    recalculated["Dashboard"]["B5"] = 715.0
    recalculated["Summary"]["B8"] = 715.004  # within half a penny
    report = reconcile.Report()
    reconcile.check_summary(built, recalculated, report)
    assert report.summary_mismatches == []
    recalculated["Summary"]["B8"] = 700.0
    report = reconcile.Report()
    reconcile.check_summary(built, recalculated, report)
    assert report.summary_mismatches == [
        "Summary!B8 shows 700.0, but Dashboard!B5 it copies is 715.0"]
    assert not report.ok


# ---- Definitions ------------------------------------------------------------

def definition_rows(ws):
    assert [c.value for c in ws[1]] == DEFINITION_HEADERS
    return {row[0]: row for row in ws.iter_rows(min_row=2, values_only=True)}


def test_every_dashboard_kpi_has_a_definition_row(tmp_path):
    wb = load_workbook(build(tmp_path)[0])
    dash, defs = wb["Dashboard"], definition_rows(wb["Definitions"])
    # KPIs in rows 5-28, period 29-30, cash 31-35
    labels = [dash[f"A{r}"].value for r in range(5, 36) if dash[f"A{r}"].value]
    assert len(labels) == 31
    for r, label in enumerate(labels, start=5):
        assert label in defs, label
        assert defs[label][2].startswith(f"Dashboard B{r}")
        assert defs[label][3]  # a definition in words
    # the data-quality labels that are not error codes
    quality = [c.value.strip() for c in dash["A"][38:] if c.value
               and not c.value.strip().startswith(("rejected", "warning"))]
    assert quality == ["Rows read", "Rows accepted", "Rows rejected",
                       "Cancellation lines checked", "matched", "partly matched",
                       "unmatched", "no customer", "Value without a matching sale"]
    assert all(q in defs for q in quality)


def test_every_monthly_column_and_rule_is_defined(tmp_path):
    defs = definition_rows(load_workbook(build(tmp_path)[0])["Definitions"])
    defined = {d.monthly for d in DEFINITIONS if d.monthly}
    assert defined == set(MONTHLY_HEADERS) - {"month"}
    assert defs["Net revenue"][2] == "Dashboard B5; Monthly H (net_revenue)"
    assert defs["Flags on a month"][2] == "Monthly AG (flags)"
    # each rule in the words flags.py writes beside a flagged month
    for name, rule in zip(("month over month", "year over year", "median/MAD"), RULES):
        assert defs[f"Flag rule: {name}"][3] == rule_text(rule)
    for status in ("unusual", "normal", "not enough history", "not comparable",
                   "partial month"):
        assert status in defs
    for code, (title, fix) in CODES.items():
        word = "Fix" if code.startswith("E") else "Effect"  # a W row is still used
        assert defs[code][3] == f"{title}. {word}: {fix}"
    assert defs["E106"][3].startswith("unit price is zero. Fix: Zero-price lines")
    for t in LINE_TYPES:
        assert defs[f"Line type: {t.name}"][3].startswith(t.reason)


def test_definitions_in_plain_words_hand_checked(tmp_path):
    defs = definition_rows(load_workbook(build(tmp_path)[0])["Definitions"])
    assert defs["Average order value"][3] == (
        "Gross sales / orders. Postage is not part of the order value.")
    assert defs["Average order value"][4] == (
        "n/a when there are no orders: there is nothing to average.")
    assert defs["Margin %"][4].startswith("n/a when revenue with unit cost is zero or negative")
    assert defs["Repeat-customer rate"][5] == "section 7"
    assert defs["Net revenue"][4] is None  # always calculated
    assert defs["Line type: fee"][3].endswith(
        "Codes: BANK CHARGES, AMAZONFEE, CRUK. In revenue: no.")


def test_each_term_is_defined_once_and_its_section_exists():
    assert len(BY_TERM) == len(DEFINITIONS) == 77  # the count docs/HOW_IT_WORKS.md gives
    headings = dict(re.findall(r"^## (\d+)\. (.+)$", HOW_IT_WORKS.read_text(), re.M))
    for d in DEFINITIONS:
        assert str(d.section) in headings, (d.term, d.section)
    assert "Summary" in headings[str(max(int(n) for n in headings) - 1)]
