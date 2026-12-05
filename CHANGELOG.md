# Changelog

All notable changes to this project are listed here.

## [Unreleased]

### Added
- docs/WORKED_EXAMPLE.md follows one 12-row made-up file
  (`tests/fixtures/synthetic_worked_example.csv`) through every step, from
  the rejected rows to the flagged month, with each printed figure worked out
  by hand; linked from the README and HOW_IT_WORKS.md. A test fails if the
  page's input table or build output stop matching the file and the code.
  (issue #43)

### Changed
- workbook.py is split into one module per group of sheets (sheet_cells.py,
  data_sheets.py, monthly_sheet.py, report_sheets.py, charts.py). Built
  workbooks are unchanged. (#45)

### Fixed
- A quantity, price, cost or expense amount of 10^15 or more, such as `1e30`,
  is now rejected as E116 with the row, column and a fix. Before, a quantity
  of `1e30` stopped `build` with a Python traceback (SQLite could not store
  it) and a price of `1e308` made net revenue print as `inf`.
  The Definitions sheet has 82 rows. (#44)

## [1.0.0] - 2026-12-04

Version 1.0.0 is the first release built from a version tag: the wheel, the
source archive and a sample workbook built from the committed UCI extract are
attached to the GitHub release, and the text of the release is this entry.
The workbook, its sheets and the commands are the same as in 0.2.0.

### Added
- README sections 'What I learned' and 'Next steps', and the 0.2.0 entry of
  this file naming the pull request behind each change; tests/test_changelog.py
  fails when a merged pull request is missing from it. (#39)
- `.github/workflows/release.yml`: runs when a tag such as `v1.0.0` is pushed.
  It checks that the tag, pyproject.toml, the package and this file agree
  (`scripts/release_notes.py TAG --check`), builds the wheel and source
  archive, installs the wheel into an empty virtual environment, checks that
  `kpi-workbook --version` prints the tag's version, builds the sample
  workbook with that installed copy and creates the release. (#40)
- A `wheel` job in CI makes the same install check on every push and pull
  request. (#40)

### Changed
- Version 1.0.0 in pyproject.toml and `kpi_workbook.__version__`;
  `kpi-workbook --version` prints `kpi-workbook 1.0.0`. (#40)

### Fixed
- `kpi-workbook evaluate-rules` without a file, run from an installed wheel,
  stopped with a Python traceback: its default Census extract lives in the
  repository's data/sample, which the wheel does not carry. It now says the
  file is missing, asks for the path and exits 2.

## [0.2.0] - 2026-12-04

Everything merged after 0.1.0: pull requests #21 to #38, one per roadmap
item 1 to 18 in docs/ROADMAP.md, plus the 'What I learned' and 'Next steps'
sections of the README. Each entry ends with the pull request that made it.

### Added
- `kpi-workbook reconcile`: recalculates the built workbook in LibreOffice
  (headless) and compares every Monthly and Dashboard KPI cell with the SQL
  result within 0.005, and reports any `#REF!`, `#DIV/0!` or `#VALUE!` cell.
  Exit code 4 on any difference, 5 when LibreOffice is not installed. (#21)
- Line types: each line is classed as product, postage, discount, adjustment,
  fee or test from its product_id (UCI codes `POST`, `DOT`, `C2`, `D`, `M`,
  `ADJUST`, `S`, `BANK CHARGES`, `AMAZONFEE`, `CRUK`, `TEST001` and others).
  Monthly and Dashboard show product revenue, postage, discounts and
  adjustments separately; a new Line Types sheet states each type's codes and
  why it is in or out of revenue. (#22)
- Cancellations without a matching sale: each product line with a negative
  quantity is matched, unit by unit, against earlier sales of the same product
  to the same customer. A new Unmatched Cancellations sheet lists unmatched,
  partly matched and no-customer lines; the Dashboard, `validate` and `build`
  show the counts and the value without a matching sale (UCI extract: 317 of
  339 unmatched, -6,642.62). (#23)
- Gross margin when unit cost is supplied: revenue with unit cost, cost of
  goods, gross margin, margin % and cost coverage per month (Monthly columns
  N-R, as formulas) and on the Dashboard, computed in SQL and reconciled.
  Product lines without a cost are left out and get warning W202; coverage
  states the share of gross sales the margin covers. Without any cost data the
  cells read `not available: no cost data` (as on the UCI data). (#24)
- Repeat-customer rate with the revenue that has no customer ID beside it:
  customers, repeat customers, repeat rate, net revenue without customer ID
  and its share, per month (Monthly columns S-W, as formulas over six new
  Clean Data columns) and overall (Dashboard rows 22-26), computed in SQL and
  reconciled; `build` prints them. The first month's rate is `n/a`. UCI
  extract: 585 customers, 89 repeat (15.2%), 10.0% of net revenue without a
  customer ID; full year sheets 63.4% and 62.2%. (#25)
- Year-over-year growth and partial months: the data period (first to last
  order date, or `--period-start` / `--period-end` on `build` and
  `reconcile`) decides whether the first and last month are covered in full.
  Monthly columns X-AA give year-over-year growth, days in month, days
  covered and `full`/`partial`, as formulas; partial months are shaded and
  growth involving one is `n/a`. `build` prints the period, the partial
  months and the latest full month's growth. On the UCI extract December
  2011 is partial (9 of 31 days); on the full year sheets it would have shown
  about -70% month over month although sales per day were within 5% of
  November. (#26)
- Cash view with running balance: an optional Expenses sheet in the template
  (date, category, amount, description), also readable from a separate file
  with `--expenses`, and `--opening-balance` on `build` and `reconcile`.
  Monthly columns AB-AF give cash in (net revenue), cash out, net cash flow
  and opening and closing balance, as formulas over a new Expenses sheet;
  the Dashboard shows the stated opening balance and the cash totals (rows
  31-35). Expense rows are checked like sales rows, plus E110 (amount zero
  or negative) and E111 (date outside the data period); rejected ones go to
  Rejected Rows and make `validate` exit 3. Without expenses or an opening
  balance the cells say `not available` with the reason (as on the UCI
  data). (#27)
- Unusual-month flags (`flags.py`, `python -m kpi_workbook.flags FILE`):
  three stated rules on monthly net revenue: at least 25% against the month
  before, at least 25% against the same month a year earlier, and a robust
  score above 3.5 for the year-over-year change against the median and MAD
  of earlier changes (MAD at least 0.01, 6 earlier changes needed). Partial
  months are not tested; short files read `not enough history`. On the UCI
  extract the rules flag 17 of 23, 9 of 12 and 2 of 6 testable months. (#28)
- Flags sheet: each unusual month under each rule, with the month it was
  compared with, both net revenues, the change, the median, MAD and score for
  the median/MAD rule, the limit, the numbers in words and the rule in full,
  then a count of each result per rule. Monthly column AG (`flags`) counts the
  rules that flag each month, and a conditional format shades the month, its
  net revenue and that count when it is above 0. UCI extract: 28 flag rows
  over 19 of 25 months. (#29)
- `kpi-workbook evaluate-rules` (`rule_eval.py`): runs the three flag rules
  on the 14 Census Monthly Retail Trade series (1992-01 to 2026-09) and
  reports flags per 100 months, the share on recurring seasonal months and
  whether March and April 2020 are caught. Month over month 6.7 per 100,
  67.4% seasonal, 2 and 5 of 14; year over year 2.0, 0%, 4 and 9; median/MAD
  4.1, 0%, 8 and 12. Written up in docs/RULE_EVALUATION.md. (#30)
- Two native Excel charts on the Dashboard, reading the Monthly sheet so
  they redraw with the formulas: a bar chart of net revenue by month (partial
  months lighter) and a line chart of month-over-month growth. The line reads
  a new Monthly column AH (`mom_growth_chart`: growth, or `#N/A` where it is
  `n/a`), so a month without growth has no point instead of a false 0%.
  `reconcile` checks that column against SQL and accepts `#N/A` only there. (#31)
- A one-page Summary sheet, first in the workbook and set to print on one
  portrait page: headline KPIs and data quality as references to the
  Dashboard cells, and how many months each flag rule calls unusual out of
  the months it could test (UCI extract: 17 of 23, 9 of 12, 2 of 6; 19 of
  25 months flagged by at least one rule). `reconcile` checks that each
  Summary value equals the cell it copies (UCI extract: 23 of 23). (#32)
- A Definitions sheet, last in the workbook, from the new `definitions.py`:
  77 terms (every Dashboard KPI and Monthly column, the three flag rules and
  their five results, the data-quality counts, every validation code and
  line type) with where each is in the workbook, its definition, when it is
  not available and its section of docs/HOW_IT_WORKS.md. (#32)
- `build --export-csv DIR` writes clean_data.csv (accepted lines),
  rejected_rows.csv (as the Rejected Rows sheet) and summary.csv (data
  quality, period and every SQL total, with the reason where a KPI is not
  available). Text fields starting with `=`, `+`, `-`, `@`, a tab or a
  carriage return get a leading apostrophe so a spreadsheet does not run
  them as formulas; numbers are never escaped. UCI extract: 18,323, 646 and
  37 rows, 0 fields needing escape. (#33)
- Four validation codes for exports from European or till systems, each with
  the row, column and a fix: E112 order date after the run date
  (`--run-date`, default today), E113 order date before the new `--from`
  date, E114 a date sent as an Excel serial number (shown with its 1900
  date-system reading, never converted), E115 a price, cost or expense amount
  with a decimal comma such as `2,50` (`1,234` stays E104). None of them
  fires on the UCI extract or the full UCI sheets; the Definitions sheet now
  has 81 rows. (#34)
- A made-up illustration shop, `tests/fixtures/synthetic_illustration_shop.xlsx`
  (written by `scripts/make_synthetic_illustration.py`), in the .xlsx
  template with a unit cost on every product line, an Expenses sheet and an
  "About this file" sheet saying it is made up. The README shows its real
  build output: gross margin 283.00 on 480.00 of product revenue (59.0%)
  and, from an opening balance of 400, a closing balance of 184.80. No
  finding is drawn from it; it shows the margin and cash paths the UCI data
  cannot. (#35)
- `benchmarks/bench.py --sheet NAME` (repeatable) measures each sheet of an
  .xlsx on its own and prints a Markdown table. Run on both full UCI year
  sheets (`benchmarks/results_full_uci.json`, in the README): 525,461 and
  541,910 lines read, 10,550 and 7,780 rejected (mostly E108 duplicates and
  E106 zero prices), about 87 and 92 seconds per sheet for the whole
  pipeline, peak memory about 4.6 GB. (#36)
- `python scripts/screenshot_sheets.py` builds the UCI extract, recalculates
  it in LibreOffice headless and saves the Dashboard (A1:Q50, with both
  charts) and the first 30 rejected rows as `docs/dashboard.png` and
  `docs/rejected_rows.png`, shown in the README. Each picture is LibreOffice's
  print of a copy with the other sheets hidden; no cell is changed. (#37)
- README sections 'What I learned' and 'Next steps'; `kpi-workbook --version`
  prints 0.2.0.

### Changed
- Net revenue no longer includes fees or test lines, and gross sales, returns,
  orders and AOV count product lines only. On the UCI extract net revenue is
  420,442.17 (was 420,300.15), orders 770 (was 782), AOV 550.74 (was 557.92). (#22)
- The Monthly and Dashboard columns moved to make room for the new KPIs; the
  Clean Data sheet has a new `line_type` column. (#22)
- The Dashboard data-quality block starts at row 24 (was 19) to make room for
  the five margin rows, then at row 29 (was 24) for the five customer rows;
  `reconcile` now compares 22 KPI cells per month (584 on the UCI extract). (#24, #25)
- Month-over-month growth is `n/a` when this or the previous month is
  partial. The Dashboard's growth row is now "Month-over-month growth, latest
  full month" (UCI extract: 2011-11, -33.8%, where the old row showed the
  9-day December). Rows 27-30 hold the latest full month, its year-over-year
  growth and the period start and end; data quality moved to row 33;
  `reconcile` compares 26 cells per month and 24 on the Dashboard (686 on the
  UCI extract). (#26)
- The Dashboard data-quality block starts at row 38 (was 33) to make room for
  the cash rows; `reconcile` compares 31 cells per month and 29 on the
  Dashboard (816 on the UCI extract). `validate` also takes `--period-start`
  and `--period-end`, which the expense date check needs. (#27)
- The workbook has a Flags sheet after Monthly, so the Expenses sheet (when
  there is one) is now the sixth sheet; Monthly has a 33rd column, `flags`. (#29)
- The workbook now opens on the Summary sheet; the Dashboard is the second
  sheet and the Expenses sheet (when there is one) the seventh. (#32)
- The README architecture diagram shows every module in `src/kpi_workbook`,
  including the cash path (expenses.py into the cash views of kpi_sql.py,
  into the workbook and reconcile.py), screenshot.py and `__main__.py`; the
  module table and docs/DESIGN.md list them all, and
  `tests/test_architecture.py` fails when a module is missing from any of
  the three. The README opens with the CI status badge. (#38)

### Fixed
- CI installs `libreoffice-draw` next to `libreoffice-calc`. On Ubuntu the
  PNG export filter lives in the Draw package, so the sheet pictures failed
  with "no export filter". `screenshot.py` now says which package to install
  when LibreOffice reports that error. (#37)

## [0.1.0] - 2026-12-04

### Added
- Template, reader with header mappings, row validation with error codes,
  quarantine with row conservation, SQLite KPIs (net revenue, orders, AOV,
  month-over-month growth), workbook with live formulas, `template`,
  `validate` and `build` commands, data fetch script, benchmark and CI.
