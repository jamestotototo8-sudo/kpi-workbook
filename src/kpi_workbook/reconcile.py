"""Check that the workbook formulas give the same KPIs as the SQL views.

The workbook written by `build` holds formulas, not numbers, so nothing has
been calculated when the file is saved. This module:

1. opens the file in LibreOffice without a window (headless), forces a full
   recalculation and saves a copy with the calculated values;
2. reads every KPI cell of the Monthly sheet (31 per month: gross sales,
   returns, product revenue, postage, discounts, adjustments, net revenue,
   orders, AOV, growth, fees, test lines, revenue with cost, cost of goods,
   gross margin, margin %, cost coverage, customers, repeat customers, repeat
   rate, net revenue without customer ID and its share, year-over-year growth,
   days in month, days covered, the full/partial label, cash in, cash out,
   net cash flow, opening and closing balance), of the Dashboard (the 24
   headline KPIs and the 5 cash cells) and of the Line Types sheet (lines and
   amount per type);
3. compares each one with the value from kpi_sql. Two numbers match when they
   differ by at most TOLERANCE (half a penny, or 0.005 for a ratio).
   'n/a' matches only 'n/a': an undefined KPI must not come back as a number.
   A text KPI (the 'full'/'partial' label, the latest full month) must be equal.
   Without cost data the margin cells must read 'not available: no cost data';
   a cash cell that cannot be calculated must give its reason (no expense
   data, no opening balance, or both);
4. scans every cell of every sheet for spreadsheet errors such as #REF!,
   #DIV/0! or #VALUE!. The one error allowed is #N/A in the chart column
   (Monthly AH), and only in a month whose growth SQL has no value; where SQL
   has growth, that column must equal it;
5. checks that each value on the Summary sheet that copies a cell
   (=Dashboard!B<row> or =Flags!B<row>, read from the built file) equals that
   cell after recalculation. Those cells are not counted again as KPI cells.

LibreOffice is found through the KPI_WORKBOOK_SOFFICE environment variable,
then `soffice` or `libreoffice` on the PATH, then the usual macOS location.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import load_workbook

from .kpi_sql import LineTypeTotal, MonthKpi, Totals, latest_full_month
from .monthly_sheet import CHART_GROWTH_COLUMN
from .sheet_cells import CASH_FIELDS, NO_COST_DATA, NOT_AVAILABLE, cash_not_available

TOLERANCE = 0.005
MACOS_SOFFICE = "/Applications/LibreOffice.app/Contents/MacOS/soffice"

# Monthly sheet: column letter -> MonthKpi field
MONTHLY_COLUMNS = {"B": "gross_sales", "C": "returns", "D": "product_revenue",
                   "E": "postage", "F": "discounts", "G": "adjustments",
                   "H": "net_revenue", "I": "orders", "J": "aov", "K": "mom_growth",
                   "L": "fees_excluded", "M": "test_excluded", "N": "revenue_with_cost",
                   "O": "cost_of_goods", "P": "gross_margin", "Q": "margin_pct",
                   "R": "cost_coverage", "S": "customers", "T": "repeat_customers",
                   "U": "repeat_rate", "V": "revenue_no_customer", "W": "no_customer_share",
                   "X": "yoy_growth", "Y": "days_in_month", "Z": "days_covered",
                   "AA": "month_status", "AB": "cash_in", "AC": "cash_out",
                   "AD": "net_cash_flow", "AE": "opening_balance", "AF": "closing_balance"}
MARGIN_FIELDS = ("revenue_with_cost", "cost_of_goods", "gross_margin", "margin_pct",
                 "cost_coverage")
# Dashboard: cell -> (label written in column A, Totals field or latest full month field)
DASHBOARD_CELLS = {"B5": ("Net revenue", "net_revenue"),
                   "B6": ("Product revenue", "product_revenue"),
                   "B7": ("Gross sales", "gross_sales"),
                   "B8": ("Returns and cancellations", "returns"),
                   "B9": ("Postage", "postage"),
                   "B10": ("Discounts", "discounts"),
                   "B11": ("Adjustments", "adjustments"),
                   "B12": ("Orders", "orders"),
                   "B13": ("Average order value", "aov"),
                   "B14": ("Month-over-month growth, latest full month", "mom_growth"),
                   "B15": ("Fees (not in revenue)", "fees_excluded"),
                   "B16": ("Test lines (not in revenue)", "test_excluded"),
                   "B17": ("Gross margin", "gross_margin"),
                   "B18": ("Margin %", "margin_pct"),
                   "B19": ("Cost of goods", "cost_of_goods"),
                   "B20": ("Revenue with unit cost", "revenue_with_cost"),
                   "B21": ("Cost coverage", "cost_coverage"),
                   "B22": ("Customers with a sale", "customers"),
                   "B23": ("Repeat customers", "repeat_customers"),
                   "B24": ("Repeat-customer rate", "repeat_rate"),
                   "B25": ("Net revenue without customer ID", "revenue_no_customer"),
                   "B26": ("Share of net revenue without customer ID", "no_customer_share"),
                   "B27": ("Latest full month", "month"),
                   "B28": ("Year-over-year growth, latest full month", "yoy_growth"),
                   "B31": ("Opening balance (stated)", "stated_opening_balance"),
                   "B32": ("Cash in", "cash_in"),
                   "B33": ("Cash out", "cash_out"),
                   "B34": ("Net cash flow", "net_cash_flow"),
                   "B35": ("Closing balance, end of period", "closing_balance")}
# Dashboard fields read from the latest full month instead of the totals
LATEST_FULL_FIELDS = ("mom_growth", "month", "yoy_growth")
# Line Types sheet: column letter -> LineTypeTotal field; one row per type from row 2
LINE_TYPE_COLUMNS = {"D": "lines", "E": "amount"}

# Ask LibreOffice to recalculate every formula when it loads a file, instead
# of trusting values cached in the file (openpyxl writes none).
_RECALC_SETTINGS = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" \
xmlns:xs="http://www.w3.org/2001/XMLSchema" \
xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Calc/Formula/Load">\
<prop oor:name="OOXMLRecalcMode" oor:op="fuse"><value>0</value></prop></item>
<item oor:path="/org.openoffice.Office.Calc/Formula/Load">\
<prop oor:name="ODFRecalcMode" oor:op="fuse"><value>0</value></prop></item>
</oor:items>
"""


class LibreOfficeNotFound(RuntimeError):
    pass


@dataclass(frozen=True)
class Check:
    sheet: str
    cell: str
    kpi: str
    expected: float | int | str | None   # SQL value; None means not available
    actual: object                 # value after recalculation
    na_text: str = NOT_AVAILABLE   # the text a not-available cell must hold

    @property
    def matches(self) -> bool:
        if self.expected is None:
            return self.actual == self.na_text
        if isinstance(self.expected, str):
            return self.actual == self.expected
        if isinstance(self.actual, bool) or not isinstance(self.actual, (int, float)):
            return False
        return abs(self.actual - self.expected) <= TOLERANCE

    def message(self) -> str:
        want = (self.na_text if self.expected is None else repr(self.expected)
                if isinstance(self.expected, str) else f"{self.expected:.6f}")
        return (f"{self.sheet}!{self.cell} {self.kpi}: workbook {self.actual!r}, "
                f"SQL {want}")


@dataclass
class Report:
    checks: list[Check] = field(default_factory=list)
    error_cells: list[tuple[str, str, str]] = field(default_factory=list)  # sheet, cell, error
    problems: list[str] = field(default_factory=list)  # layout problems (wrong month, label)
    summary_checked: int = 0  # Summary cells compared with the cell they copy
    summary_mismatches: list[str] = field(default_factory=list)
    recalc_seconds: float = 0.0

    @property
    def mismatches(self) -> list[Check]:
        return [c for c in self.checks if not c.matches]

    @property
    def matched(self) -> int:
        return len(self.checks) - len(self.mismatches)

    @property
    def ok(self) -> bool:
        return (not self.mismatches and not self.error_cells and not self.problems
                and not self.summary_mismatches)


def dashboard_expected(name: str, months: list[MonthKpi], totals: Totals):
    """The SQL value a Dashboard KPI cell must hold."""
    if name in LATEST_FULL_FIELDS:
        latest = latest_full_month(months)
        return None if latest is None else getattr(latest, name)
    return getattr(totals, name)


def not_available_text(name: str, months: list[MonthKpi], totals: Totals) -> str:
    """The text a cell for KPI `name` must hold when SQL has no value for it."""
    if name in MARGIN_FIELDS and months and all(m.revenue_with_cost is None for m in months):
        return NO_COST_DATA  # no cost data at all
    if name in CASH_FIELDS:
        return cash_not_available(name, totals.cash_out is not None,
                                  totals.stated_opening_balance is not None) or NOT_AVAILABLE
    return NOT_AVAILABLE


def find_soffice() -> str:
    candidates = [os.environ.get("KPI_WORKBOOK_SOFFICE"), shutil.which("soffice"),
                  shutil.which("libreoffice"), MACOS_SOFFICE]
    for c in candidates:
        if c and Path(c).is_file():
            return c
    raise LibreOfficeNotFound(
        "LibreOffice was not found. Install it (Ubuntu: apt install libreoffice-calc; "
        "macOS: libreoffice.org) or set KPI_WORKBOOK_SOFFICE to the soffice program.")


def recalculate(path: str | Path, out_dir: str | Path, soffice: str | None = None,
                timeout: int = 600) -> Path:
    """Recalculate `path` in LibreOffice and save the result as out_dir/<same name>."""
    return convert(path, out_dir, "xlsx:Calc MS Excel 2007 XML", ".xlsx", soffice, timeout)


def convert(path: str | Path, out_dir: str | Path, target: str, suffix: str,
            soffice: str | None = None, timeout: int = 600) -> Path:
    """Open `path` in LibreOffice, recalculate every formula, and save it with the
    --convert-to `target` filter as out_dir/<same name><suffix>."""
    path, out_dir = Path(path).resolve(), Path(out_dir).resolve()
    if out_dir == path.parent:
        raise ValueError("out_dir must differ from the workbook's folder")
    out_dir.mkdir(parents=True, exist_ok=True)
    soffice = soffice or find_soffice()
    # A fresh LibreOffice profile: no clash with a running LibreOffice, and the
    # always-recalculate setting does not touch the user's own settings.
    with tempfile.TemporaryDirectory(prefix="kpi_lo_profile_") as profile:
        user = Path(profile) / "user"
        user.mkdir()
        (user / "registrymodifications.xcu").write_text(_RECALC_SETTINGS, encoding="utf-8")
        cmd = [soffice, f"-env:UserInstallation={Path(profile).as_uri()}", "--headless",
               "--norestore", "--nologo", "--convert-to", target,
               "--outdir", str(out_dir), str(path)]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    out = out_dir / (path.stem + suffix)
    if proc.returncode != 0 or not out.exists():
        raise RuntimeError(f"LibreOffice could not convert {path.name} "
                           f"(exit {proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}")
    return out


def compare(recalculated: str | Path, months: list[MonthKpi], totals: Totals,
            line_types: list[LineTypeTotal], built: str | Path | None = None) -> Report:
    """Compare the calculated values in a recalculated workbook with the SQL results.
    With `built`, the file as written by `build` (holding the formulas), also
    check the Summary sheet's copies."""
    wb = load_workbook(recalculated, data_only=True)
    report = Report()
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if cell.data_type == "e" and not _chart_no_point(ws.title, cell):
                    report.error_cells.append((ws.title, cell.coordinate, str(cell.value)))

    # no cost or expense data: SQL gives None, the workbook the reason
    def na(name: str) -> str:
        return not_available_text(name, months, totals)

    monthly = wb["Monthly"]
    month_rows = sum(1 for (v,) in monthly.iter_rows(min_row=2, max_col=1, values_only=True)
                     if v is not None)
    if month_rows != len(months):
        report.problems.append(f"Monthly has {month_rows} month rows, SQL has {len(months)}")
    for i, m in enumerate(months):
        r = i + 2
        if monthly[f"A{r}"].value != m.month:
            report.problems.append(f"Monthly!A{r} is {monthly[f'A{r}'].value!r}, "
                                   f"SQL month is {m.month}")
        for col, name in MONTHLY_COLUMNS.items():
            report.checks.append(Check("Monthly", f"{col}{r}", f"{m.month} {name}",
                                       getattr(m, name), monthly[f"{col}{r}"].value,
                                       na(name)))
        problem = chart_growth_problem(f"{CHART_GROWTH_COLUMN}{r}", m.mom_growth,
                                       monthly[f"{CHART_GROWTH_COLUMN}{r}"].value)
        if problem:
            report.problems.append(problem)

    dash = wb["Dashboard"]
    for ref, (label, name) in DASHBOARD_CELLS.items():
        if dash[f"A{ref[1:]}"].value != label:
            report.problems.append(f"Dashboard!A{ref[1:]} is {dash[f'A{ref[1:]}'].value!r}, "
                                   f"expected {label!r}")
        report.checks.append(Check("Dashboard", ref, name,
                                   dashboard_expected(name, months, totals),
                                   dash[ref].value, na(name)))

    types_ws = wb["Line Types"]
    for r, t in enumerate(line_types, start=2):
        if types_ws[f"A{r}"].value != t.line_type:
            report.problems.append(f"Line Types!A{r} is {types_ws[f'A{r}'].value!r}, "
                                   f"SQL line type is {t.line_type}")
        for col, name in LINE_TYPE_COLUMNS.items():
            report.checks.append(Check("Line Types", f"{col}{r}", f"{t.line_type} {name}",
                                       getattr(t, name), types_ws[f"{col}{r}"].value))
    if built is not None:
        check_summary(load_workbook(built), wb, report)
    return report


SUMMARY_COPY = re.compile(r"^=(Dashboard|Flags)!B(\d+)$")


def check_summary(built, recalculated, report: Report) -> None:
    """Each Summary B cell that is =Dashboard!B<n> or =Flags!B<n> in the built
    file must, after recalculation, equal the cell it copies."""
    if "Summary" not in built.sheetnames:
        report.problems.append("the workbook has no Summary sheet")
        return
    for cell in built["Summary"]["B"]:
        match = SUMMARY_COPY.match(str(cell.value or ""))
        if not match:
            continue
        sheet, row = match.group(1), int(match.group(2))
        copied = recalculated[sheet][f"B{row}"].value
        shown = recalculated["Summary"][cell.coordinate].value
        report.summary_checked += 1
        if not _same(copied, shown):
            report.summary_mismatches.append(f"Summary!{cell.coordinate} shows {shown!r}, but "
                                   f"{sheet}!B{row} it copies is {copied!r}")


def _same(a: object, b: object) -> bool:
    numbers = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (a, b))
    return abs(a - b) <= TOLERANCE if numbers else a == b


def _chart_no_point(sheet: str, cell) -> bool:
    """#N/A in Monthly AH is how the chart skips an n/a growth, not an error."""
    return (sheet == "Monthly" and cell.column_letter == CHART_GROWTH_COLUMN
            and cell.row >= 2 and cell.value == "#N/A")


def chart_growth_problem(ref: str, expected: float | None, actual: object) -> str | None:
    """Monthly AH must be #N/A where SQL has no growth and the growth otherwise."""
    if expected is None:
        if actual == "#N/A":
            return None
        return f"Monthly!{ref} chart growth: workbook {actual!r}, expected #N/A (growth n/a)"
    if (isinstance(actual, (int, float)) and not isinstance(actual, bool)
            and abs(actual - expected) <= TOLERANCE):
        return None
    return f"Monthly!{ref} chart growth: workbook {actual!r}, SQL {expected:.6f}"


def reconcile(workbook_path: str | Path, months: list[MonthKpi], totals: Totals,
              line_types: list[LineTypeTotal], soffice: str | None = None) -> Report:
    """Recalculate the workbook in LibreOffice and compare every KPI cell with SQL."""
    with tempfile.TemporaryDirectory(prefix="kpi_recalc_") as tmp:
        t0 = time.perf_counter()
        out = recalculate(workbook_path, tmp, soffice)
        seconds = time.perf_counter() - t0
        report = compare(out, months, totals, line_types, workbook_path)
    report.recalc_seconds = seconds
    return report
