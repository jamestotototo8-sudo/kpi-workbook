# kpi-workbook

[![CI](https://github.com/jamestotototo8-sudo/kpi-workbook/actions/workflows/ci.yml/badge.svg)](https://github.com/jamestotototo8-sudo/kpi-workbook/actions/workflows/ci.yml)

A command-line tool that turns a raw sales sheet (CSV or .xlsx) into a checked
monthly KPI workbook that opens in Excel and Google Sheets. Bad rows are not
silently dropped: each one is listed with its row, column, reason and fix.

Status: version 1.0.0 (see CHANGELOG.md). Revenue (split into products, postage,
discounts and adjustments, with fees and test lines kept out), orders, average
order value and month-over-month growth work end to end, cancellations without a
matching sale are listed, gross margin is shown when unit cost is supplied, the
repeat-customer rate is shown with the share of revenue that has no customer
ID, year-over-year growth is shown with partial first and last months marked
and kept out of growth, a cash view (cash in, cash out and a running balance)
is shown when expenses and an opening balance are supplied, and the workbook
formulas are checked against SQL after recalculation in LibreOffice. Three
unusual-month flag rules (month over month, year over year, and a median/MAD
test on the year-over-year change) are written to a Flags sheet with the rule
and the numbers beside each flagged month, and highlighted on Monthly;
`kpi-workbook evaluate-rules` measures the three rules on 35 years of US
Census retail sales. The Dashboard has two native Excel charts, net revenue
by month and month-over-month growth, drawn from the Monthly sheet. The
workbook opens on a one-page Summary for the owner (headline KPIs, data
quality, unusual months) and ends with a Definitions sheet that states every
KPI, rule and code in plain words. `build --export-csv DIR` also writes the
cleaned lines, the rejected rows and the KPI totals as CSV files, with any
text a spreadsheet would run as a formula escaped.

## Problem

An operations or MIS analyst at a small business gets a raw sales export and
has to turn it into a monthly KPI pack the owner can trust. Hand-built
spreadsheets often count cancellations as sales, double-count duplicated rows,
and lose track of how many rows were dropped and why. The owner then sees a
revenue number nobody can trace back to the lines it came from.

## Approach

1. **Template.** A documented set of columns (`kpi-workbook template` writes a
   blank Sales sheet, an optional Expenses sheet and a help sheet). Other exports are read through a header
   mapping; `--mapping uci` reads the public UCI Online Retail II file.
2. **Validate and quarantine.** Every row is checked (dates, whole-number
   quantities, zero or negative prices, exact duplicates, cancellations with a
   positive quantity, missing values). A failing row goes to a Rejected Rows
   sheet with an error code and a fix. Rows read must equal rows accepted plus
   rows rejected, or the program stops. Four habits of exports from European
   or till (POS) systems get their own code instead of a guess: an order date
   after the run date (E112; `--run-date`, default today), before a stated
   `--from` date (E113), a date sent as an Excel serial number such as
   `45352` (E114; the message says it would be 2024-03-01 in Excel's 1900
   date system, but it is not converted because files using the 1904 system
   differ by 1,462 days), and a price written with a decimal comma such as
   `2,50` (E115; `1,234` stays E104, since it is one thousand two hundred
   and thirty-four in the UK). A quantity, price, cost or expense amount of
   10^15 or more, such as `1e30`, is E116: a spreadsheet cannot hold it
   exactly, and before this check such a quantity stopped the build.
3. **Line types.** Each accepted line is labelled product, postage, discount,
   adjustment, fee or test from its product_id (UCI codes such as `POST`,
   `DOT`, `D`, `M`, `BANK CHARGES`, `AMAZONFEE`, `TEST001`). Postage,
   discounts and adjustments count in net revenue but each has its own column;
   fees and test lines are shown but kept out of revenue, with the reason
   written on the Line Types sheet.
4. **Cancellations without a matching sale.** Each product line with a
   negative quantity is matched against earlier sales of the same product to
   the same customer, unit by unit. Lines with no (or not enough) earlier sale
   are counted, valued and listed on an Unmatched Cancellations sheet: in a
   period extract they lower revenue with no sale in the period to offset.
5. **KPIs in SQL.** Accepted lines go into an in-memory SQLite database. Views
   compute gross sales, returns, product revenue, postage, discounts,
   adjustments, net revenue, orders, average order value and month-over-month
   growth for every calendar month, including empty months.
6. **Gross margin, never estimated.** Cost of goods (quantity x unit cost),
   gross margin and margin % are computed on product lines that have a
   `unit_cost`. Lines without one are left out (warning W202) and the cost
   coverage, the share of gross sales that has a cost, is shown beside the
   margin. A file with no unit cost at all shows
   `not available: no cost data` instead of a number.
7. **Repeat customers, with the revenue nobody can be named for.** A customer
   counts in a month when they bought at least one product (returns alone do
   not count). A repeat customer also bought in an earlier month of the file;
   overall, a repeat customer bought in two or more different months. Lines
   with a blank customer_id (warning W201) cannot be counted at all, so the
   net revenue on them, and its share of net revenue, is written beside the
   rate. The first month of a file has no earlier month, so its rate is `n/a`.
8. **Partial months and year-over-year growth.** The data period runs from
   the first to the last order date, or as stated with `--period-start` and
   `--period-end`. A first or last month the period does not cover in full is
   labelled `partial` with its days (UCI ends on 2011-12-09: 9 of 31 days).
   It is shown, but month-over-month and year-over-year growth (same month
   last year) are `n/a` whenever either month is partial, and year-over-year
   is `n/a` with under 12 months of history. The Dashboard reports growth for
   the latest full month.
9. **Cash view, only with expenses and an opening balance.** Expense rows
   (date, category, positive amount) come from the Expenses sheet of an
   .xlsx file or from `--expenses FILE`, and are checked like sales rows
   (plus E110, amount zero or negative, and E111, date outside the data
   period). Per month: cash in = net revenue (sales taken as paid in the
   month of the order), cash out = expenses, net cash flow, and opening and
   closing balance from `--opening-balance`. Without expenses, cash out and
   the balance read `not available: no expense data`; without an opening
   balance, the balance reads `not available: no opening balance`.
10. **KPIs again as spreadsheet formulas.** The workbook does not paste numbers:
   the Monthly sheet uses `SUMIFS` over the Clean Data sheet (filtered by
   month and line type), and the
   Dashboard adds up the Monthly sheet, so every figure can be traced to rows.
   Beside the Dashboard KPIs, a bar chart shows net revenue by month (Monthly
   column H; a partial month's bar is lighter, so a 9-day December does not
   read as a collapse) and a line chart shows month-over-month growth. Both
   charts point at Monthly cell ranges, so they redraw when the formulas do.
   A chart draws the text `n/a` as 0, which would put a false 0% point on
   the line, so growth is read from a chart column (Monthly AH) that repeats
   column K with `#N/A` where growth is `n/a`: that month has no point.
11. **Reconcile.** `kpi-workbook reconcile` opens the workbook in LibreOffice
   (headless), recalculates every formula and compares each KPI cell with the
   SQL result within 0.005. It also looks for `#REF!`, `#DIV/0!`, `#VALUE!` and
   other error cells on every sheet.
12. **Unusual months, by three stated rules.** `flags.py` marks a month
   unusual when net revenue moves at least 25% against the month before
   (rule 1), at least 25% against the same month a year earlier (rule 2), or
   when its year-over-year change is more than 3.5 robust scores from the
   median of the earlier year-over-year changes (rule 3, median/MAD, MAD never
   below 0.01, at least 6 earlier changes). Partial months are not tested;
   a month without the history a rule needs reads `not enough history`.
   Rule 1 flags every seasonal peak; rules 2 and 3 compare like with like.
   The Flags sheet lists each unusual month once per rule, with the month it
   was compared with, both net revenues, the change (and the median, MAD and
   score for rule 3), the limit and the rule in full, so the reader can redo
   the check. Monthly column AG counts the rules that flag the month, and the
   month, its net revenue and that count turn amber when it is above 0.
13. **Testing the rules on real seasonal data.** `kpi-workbook
   evaluate-rules` (`rule_eval.py`) runs the three rules on the 14 committed
   Census Monthly Retail Trade series and reports, per rule, flags per 100
   months, the share of flags on calendar months it flags in most years (the
   season, not news), and whether March and April 2020 are caught.
14. **One page for the owner, definitions for the analyst.** The first
   sheet, Summary, prints on one portrait page: the headline KPIs and data
   quality as references to the Dashboard cells (`=Dashboard!B5` for net
   revenue), and how many months each flag rule calls unusual, read from the
   Flags sheet. The last sheet, Definitions, has one row for each of 82
   terms: every Dashboard KPI and Monthly column, the three flag rules and
   their results, the data-quality counts, every validation code and line
   type, each with where it is in the workbook, its definition, when it is
   not available and the section of docs/HOW_IT_WORKS.md with the worked
   example. The rows come from `definitions.py`, which takes the rule
   sentences, line-type reasons and code fixes from the modules that use
   them. `reconcile` checks that each Summary value equals the cell it copies.
15. **CSV export, safe to open.** `build --export-csv DIR` writes
   `clean_data.csv` (the accepted lines in the template's column names, with
   month, line type and amount), `rejected_rows.csv` (the Rejected Rows
   sheet) and `summary.csv` (data quality, the period and every SQL total;
   a KPI that cannot be measured holds its reason, as in the workbook). A
   CSV has no cell types, so a spreadsheet would run a text field such as
   `=HYPERLINK(...)` or `-2+3` as a formula (CSV injection). Any text field
   starting with `=`, `+`, `-`, `@`, a tab or a carriage return is written
   with an apostrophe in front; a field that already starts with an
   apostrophe gets a second one, so dropping one leading apostrophe always
   gives back the original. Numbers are written as numbers and never
   escaped, so a return of `-1` stays a number.
16. **Undefined is not zero.** AOV with no orders, growth after a month with
   zero or negative revenue, margin % in a month without costed revenue, and
   the repeat rate in the first month or a month without customers, are shown
   as `n/a`, never as 0.

Each rule and KPI is explained with a worked example in
[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md). To see the whole method on one
file, [docs/WORKED_EXAMPLE.md](docs/WORKED_EXAMPLE.md) follows 12 made-up rows
through every step (two rejected, a postage line, a bank charge, a matched and
an unmatched cancellation, unit costs, a line without a customer ID) and works
out each printed figure by hand: net revenue 70.00, 5 orders, AOV 15.90, gross
margin 42.00 (64.1%), repeat rate 33.3% and March flagged at -69.2%.

## Architecture

```mermaid
flowchart LR
    F[fetch.py<br/>download UCI + Census,<br/>checksums, extracts] --> S[(data/sample/*.csv)]
    S --> R[reader.py<br/>CSV / xlsx + header mapping]
    U[your sales file<br/>CSV or xlsx] --> R
    T[template.py<br/>sales + expense columns,<br/>header mappings] --> R
    R --> V[validate.py<br/>row checks, error codes]
    LT[line_types.py<br/>product / postage / fee ...] --> V
    V --> C[clean.py<br/>accept / quarantine,<br/>row conservation]
    C --> CA[cancellations.py<br/>match each cancellation<br/>to earlier sales]
    C --> Q[kpi_sql.py<br/>SQLite views: KPIs, margin,<br/>repeat customers, YoY]
    U --> E[expenses.py<br/>Expenses sheet or --expenses,<br/>row checks, quarantine]
    E --> CASH[kpi_sql.py cash views<br/>monthly_cash, totals_cash:<br/>cash in / out, running balance]
    Q --> CASH
    OB["--opening-balance"] --> CASH
    Q --> FL[flags.py<br/>MoM, YoY, median/MAD<br/>unusual-month rules]
    C --> W[workbook.py<br/>creates the sheets in order,<br/>calls each sheet writer]
    Q --> W
    CASH --> W
    FL --> W
    CA --> W
    E --> W
    SC[sheet_cells.py<br/>n/a texts, formats,<br/>text kept as text] --> DS
    DS[data_sheets.py<br/>Clean Data, Expenses,<br/>Line Types, Rejected Rows,<br/>Unmatched Cancellations] --> W
    DS --> MS[monthly_sheet.py<br/>Monthly, Flags]
    MS --> W
    MS --> RS[report_sheets.py<br/>Dashboard, Summary,<br/>Definitions]
    D[definitions.py<br/>every KPI and rule<br/>in plain words] --> RS
    RS --> W
    MS --> CH[charts.py<br/>revenue bar chart,<br/>growth line chart]
    CH --> W
    C --> EX[export.py<br/>clean data, rejected rows,<br/>summary as escaped CSV]
    Q --> EX
    EX --> CSV[[CSV files]]
    W --> X[[KPI workbook .xlsx]]
    X --> RC[reconcile.py<br/>LibreOffice recalculation,<br/>formula vs SQL, cash cells,<br/>Summary copies, error cells]
    Q --> RC
    CASH --> RC
    X --> SS[screenshot.py<br/>one sheet as PNG<br/>through LibreOffice]
    RC --> SS
    CEN[(census_mrts_nsa.csv)] --> RE[rule_eval.py<br/>the three rules on<br/>14 Census series]
    FL --> RE
    M["__main__.py<br/>python -m kpi_workbook"] --> CLI[cli.py<br/>template / validate /<br/>build / reconcile /<br/>evaluate-rules]
    CLI -.-> R
    CLI -.-> E
    CLI -.-> W
    CLI -.-> RC
    CLI -.-> RE
```

Solid arrows carry data; dotted arrows are the CLI calling a step. Cash has
no module of its own: `expenses.py` checks the expense rows and the cash views
in `kpi_sql.py` turn them, the sales and the opening balance into cash in,
cash out and a running balance.

| module | one job |
|---|---|
| `template.py` | the sales and expense column definitions, the blank template, header mappings |
| `reader.py` | read CSV or the first (or named) sheet of an .xlsx into raw rows |
| `validate.py` | check one row; return the parsed line or issues with codes |
| `line_types.py` | the product_id code table: product, postage, discount, adjustment, fee or test, and why |
| `clean.py` | split rows into accepted and rejected; find duplicates; check counts add up |
| `expenses.py` | find the expense rows (Expenses sheet or `--expenses`); accept or reject each; check counts add up |
| `cancellations.py` | match each cancellation to earlier sales of the same product and customer; count and value the rest |
| `kpi_sql.py` | load lines and expenses into SQLite; monthly KPIs, gross margin, repeat customers, partial months, year-over-year growth, totals and line-type totals as SQL views; the cash views (`monthly_cash_flow`, `monthly_cash`, `totals_cash`) give cash in, cash out and the running balance |
| `workbook.py` | `build_workbook`: create the sheets in order and hand each sheet writer the rows the others need |
| `sheet_cells.py` | what every sheet writer shares: the 'not available' texts, number formats, header style, the Dashboard cells Monthly reads; write input text safely as text |
| `data_sheets.py` | the sheets that list one record per row: Clean Data (the ranges every KPI formula reads), Expenses, Line Types, Rejected Rows, Unmatched Cancellations |
| `monthly_sheet.py` | the Monthly sheet (one formula row per month, including the cash columns) and the Flags sheet it counts |
| `report_sheets.py` | the Dashboard, the printable one-page Summary and the Definitions sheet |
| `charts.py` | the two native Dashboard charts, drawn from Monthly cell ranges |
| `export.py` | write clean_data.csv, rejected_rows.csv and summary.csv; escape formula-like text; read them back |
| `definitions.py` | each KPI, rule, code and line type in plain words, with its HOW_IT_WORKS section |
| `flags.py` | the three unusual-month rules on the monthly net revenue series, partial months not tested, written to the Flags sheet; `python -m kpi_workbook.flags FILE` prints them |
| `rule_eval.py` | run the three flag rules on the Census series; flags per 100 months, seasonal share, 2020 shock caught |
| `reconcile.py` | recalculate the .xlsx in LibreOffice; compare each Monthly, Dashboard (including the 5 cash cells) and Line Types KPI cell with SQL; check the Summary copies; find error cells |
| `screenshot.py` | picture one sheet of the built workbook as PNG: recalculate, hide the other sheets, set the print area, convert in LibreOffice |
| `cli.py` | the `kpi-workbook` command: template, validate, build, reconcile, evaluate-rules |
| `__main__.py` | lets `python -m kpi_workbook` run the same command |
| `fetch.py` | download the public data and rebuild the committed extracts |

## Results

Data: the committed extract of UCI Online Retail II (real invoice lines of a UK
online giftware retailer, 2009-12 to 2011-12; about 1 in 50 invoices, see
[docs/DATA.md](docs/DATA.md)). Produced by:

    kpi-workbook build data/sample/online_retail_ii_sample.csv --mapping uci -o out/uci_sample_kpis.xlsx

![Real output of kpi-workbook build on the UCI extract](docs/build_output.png)

| measure | value |
|---|---|
| rows read | 18,969 |
| accepted | 18,323 |
| rejected: zero unit price (E106) | 133 |
| rejected: exact duplicate line (E108) | 513 |
| accepted lines without a customer ID (W201) | 3,714 |
| calendar months | 25 |
| gross product sales (GBP) | 424,070.08 |
| product returns and cancellations (GBP) | -6,843.61 |
| product revenue (GBP) | 417,226.47 |
| postage, 88 lines (GBP) | 9,153.25 |
| discounts, 6 lines (GBP) | -177.00 |
| manual adjustments, 32 lines (GBP) | -5,760.55 |
| net revenue of the extract (GBP) | 420,442.17 |
| fees, 4 lines, not in revenue (GBP) | -164.52 |
| test lines, 1 line, not in revenue (GBP) | 22.50 |
| orders (with at least one sold product line) | 770 |
| average order value, product sales only (GBP) | 550.74 |
| product cancellation lines checked | 339 |
| matched to an earlier sale / partly / unmatched | 21 / 1 / 317 |
| value without a matching sale (GBP) | -6,642.62 |
| gross margin | not available: no cost data |
| cash in / cash out / closing balance | 420,442.17 / not available: no expense data / not available: no expense data or opening balance |
| customers with a sale / repeat customers | 585 / 89 |
| repeat-customer rate | 15.2% |
| net revenue without a customer ID (GBP, share of net revenue) | 42,006.56 (10.0%) |
| data period / partial months | 2009-12-01 to 2011-12-09 / 2011-12 (9 of 31 days) |
| latest full month: month-over-month / year-over-year growth | 2011-11: -33.8% / -6.7% |

What the line types changed, measured on the same extract before and after:
net revenue went from 420,300.15 to 420,442.17 (+142.02: the -164.52 of bank
charges and CRUK commission and the 22.50 test line no longer count), orders
from 782 to 770 (12 invoices sold only postage, adjustment, fee or test lines) and
AOV from 557.92 to 550.74. Postage of 9,153.25 is now shown beside product
revenue instead of inside it.

Because the extract holds about 2% of invoices, these revenue figures are not
the shop's real totals; they show what the tool computes on real, messy rows.
For the same reason most of its cancellations are unmatched: the extract keeps
whole invoices chosen at random, so the invoice a cancellation undoes is
usually not in it. The 317 unmatched lines measure the sampling, not the shop.

### The workbook itself

The two pictures below are the workbook built from the UCI extract, as
LibreOffice prints it after recalculating every formula. They come from

    python scripts/screenshot_sheets.py

which builds the extract into a temporary file, recalculates it in
LibreOffice headless, and for each sheet writes a copy with every other sheet
hidden and one print area fitted to an A3 landscape page, then converts that
copy to PNG (1588 x 1124 pixels). Only the view and print settings of the
copy are changed; no cell, formula or chart is edited, and nothing is drawn
by hand. Made with LibreOffice 26.8.3 on macOS; the script took about 8
seconds. On Ubuntu or Debian the PNG export needs `libreoffice-draw` as well
as `libreoffice-calc` (without it LibreOffice stops with "no export filter");
CI installs both and runs the script on every push and pull request. Text that is wider than its column is cut off at the column edge,
as it is on screen in LibreOffice.

The Dashboard (cells A1:Q50): the KPI table with the values the formulas
give, the data-quality counts, and the two charts read from the Monthly
sheet. The light last bar is the partial December 2011 (9 of 31 days).

![Dashboard sheet of the workbook built from the UCI extract, recalculated in LibreOffice](docs/dashboard.png)

Rejected Rows (cells A1:G31): the header and the first 30 of the 646
rejected rows, each with its input row, column, code, reason and fix. For a
duplicate line (E108) the value column names the earlier row it repeats.

![First 30 rows of the Rejected Rows sheet of the workbook built from the UCI extract](docs/rejected_rows.png)

The UCI file has no cost column, so `build` prints
`gross margin: not available: no cost data` and the five margin cells of each
month and of the Dashboard (130 cells) say the same. Margin working with costs
is shown only on made-up test files: on `tests/fixtures/synthetic_partial_cost.csv`,
where one product has no cost, `build` prints
`gross margin: 16.00  margin %: 40.0%  cost of goods: 24.00  revenue with unit cost: 40.00  cost coverage: 55.6%`.
No finding is drawn from that file; it is worked through by hand in
[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

### Cash view: only on a made-up file

The UCI file has sales only, so on it `build` prints cash in (420,442.17,
equal to net revenue) and `not available` for cash out and the balance,
with the reason. The cash view working is shown only on two made-up test
files, `tests/fixtures/synthetic_cash_sales.csv` and
`tests/fixtures/synthetic_cash_expenses.csv`; no finding is drawn from them:

    kpi-workbook build tests/fixtures/synthetic_cash_sales.csv --expenses tests/fixtures/synthetic_cash_expenses.csv --period-start 2024-01-01 --period-end 2024-03-31 --opening-balance 500 -o out/cash.xlsx

prints `expense rows read: 13  accepted: 6  rejected: 7` (one each of
E101, E102, E104, E108 and E111, two of E110) and
`cash: opening balance 500.00  cash in 685.00  cash out 635.50  net cash flow 49.50  closing balance 549.50`.
Month by month the balance is 550.00, 445.00 and 549.50, worked through by
hand in [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

### Margin and cash together: a made-up illustration shop

**This shop is made up. No finding comes from it.** The UCI data has no unit
cost and no expenses, so on it margin and cash out can only say
`not available`. To show those paths working in one file, a small illustration
was typed by hand in the template:
`tests/fixtures/synthetic_illustration_shop.xlsx`, written by
`python scripts/make_synthetic_illustration.py`. It has a Sales sheet (13
lines of three made-up products, each with a unit cost, January to April
2024), an Expenses sheet (8 rows: rent, stock, card fees, wages) and an
"About this file" sheet that says it is made up. The figures below show that
the calculations run; they say nothing about any real business.

    kpi-workbook build tests/fixtures/synthetic_illustration_shop.xlsx --period-start 2024-01-01 --period-end 2024-04-30 --opening-balance 400 -o out/illustration.xlsx

![Real output of kpi-workbook build on the made-up illustration shop](docs/illustration_build_output.png)

The image is the real output, captured with
`python scripts/capture_terminal.py docs/illustration_build_output.png -- <the command above>`.
Month by month, as the tool computes them and as worked by hand in
`tests/test_synthetic_illustration.py` and
[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md):

| month | net revenue | cost of goods | gross margin | margin % | cash out | closing balance |
|---|---|---|---|---|---|---|
| 2024-01 | 120.50 | 48.00 | 68.00 | 58.6% | 250.00 | 270.50 |
| 2024-02 | 140.00 | 57.00 | 83.00 | 59.3% | 104.20 | 306.30 |
| 2024-03 | 132.00 | 55.00 | 77.00 | 58.3% | 190.00 | 248.30 |
| 2024-04 | 96.50 | 37.00 | 55.00 | 59.8% | 160.00 | 184.80 |
| total | 489.00 | 197.00 | 283.00 | 59.0% | 704.20 | 184.80 |

Margin % is gross margin over product revenue (480.00); the 9.00 of postage
is in net revenue and cash in but not in margin. February's cost of goods
includes a returned print taken back at its cost (-9.00). CI builds this file
and runs `kpi-workbook reconcile` on it; LibreOffice was not installed on the
machine where this section was written, so the recalculation was not run there.

### Repeat customers: the extract against the full file

The 15.2% repeat rate of the extract is low because of the sampling, not the
shop: the extract keeps about 1 invoice in 50, so a customer's other invoices
are mostly not in it. Built from each full year sheet (in `data/raw/`, not
committed):

    kpi-workbook build data/raw/online_retail_II.xlsx --mapping uci --sheet "Year 2009-2010" -o out/full_2009-2010.xlsx --max-messages 0
    kpi-workbook build data/raw/online_retail_II.xlsx --mapping uci --sheet "Year 2010-2011" -o out/full_2010-2011.xlsx --max-messages 0

| input | customers with a sale | repeat customers | repeat-customer rate | net revenue without customer ID (GBP) | share of net revenue |
|---|---|---|---|---|---|
| committed extract, 25 months | 585 | 89 | 15.2% | 42,006.56 | 10.0% |
| Year 2009-2010, 13 months | 4,285 | 2,715 | 63.4% | 1,394,908.50 | 14.4% |
| Year 2010-2011, 13 months | 4,334 | 2,695 | 62.2% | 1,698,472.79 | 17.0% |

So on the real year sheets about 6 in 10 identified customers bought in more
than one month, but 14% to 17% of net revenue sits on lines without a
customer ID and is outside that rate. Each build took about 86 seconds.
In single months of the extract the share without a customer ID runs from
-6.9% to 59.2%: a negative share comes from manual credit lines without a
customer ID in a month with little other anonymous revenue.

### A 9-day December on the full UCI file

Each year sheet of the full file ends on the 9th of December, so its last
month is partial. From the same two `build` commands as above, which print
the period, the partial month and the latest full month with their net
revenue:

| year sheet | partial month | its net revenue (GBP) | latest full month | its net revenue (GBP) | plain month-over-month | per day: December / November |
|---|---|---|---|---|---|---|
| Year 2009-2010 | 2010-12, 9 of 31 days | 415,590.28 | 2010-11 | 1,416,682.20 | -70.7% | 46,176.70 / 47,222.74 (-2.2%) |
| Year 2010-2011 | 2011-12, 9 of 31 days | 463,227.46 | 2011-11 | 1,474,189.80 | -68.6% | 51,469.72 / 49,139.66 (+4.7%) |

The last two columns are worked out from those figures (net revenue / days
covered). A plain month-over-month figure would report a fall of about 70%
in both Decembers; per day, sales were within 5% of November. The tool now
shows those Decembers as `partial` with `n/a` growth, and the Dashboard
reports November's growth instead (+31.0% and +35.7%). Year-over-year growth
is `n/a` on both sheets: each holds 13 months, and the only month with a
year before it is the partial December. On the committed extract it is
measured for the 12 months 2010-12 to 2011-11. Those extract figures swing
from -71.0% to +344.0% because the extract keeps 1 invoice in 50; they show
the calculation, not the shop's growth.

### Cancellations without a matching sale on the full UCI file

Each year sheet of the full file (in `data/raw/`, not committed) is a real
period extract. Produced by:

    kpi-workbook validate data/raw/online_retail_II.xlsx --mapping uci --sheet "Year 2009-2010" --max-messages 0
    kpi-workbook validate data/raw/online_retail_II.xlsx --mapping uci --sheet "Year 2010-2011" --max-messages 0

| year sheet | cancellation lines checked | matched | partly matched | unmatched | no customer ID | value without a matching sale (GBP) | value not checked, no customer ID (GBP) |
|---|---|---|---|---|---|---|---|
| Year 2009-2010 | 9,560 | 7,867 | 82 | 1,424 | 187 | -26,446.32 | -2,611.37 |
| Year 2010-2011 | 8,668 | 7,398 | 56 | 1,052 | 162 | -23,847.32 | -4,150.45 |

So 16% of product cancellation lines in 2009-2010 (1,506 of 9,560, counting
partly matched) and 13% in 2010-2011 (1,108 of 8,668) cannot be tied to a
sale in the same sheet. They can undo sales from before the sheet starts, or
sales to the same customer recorded under another stock code, or were never sales
in this file. The tool does not guess which: it lists them for a person to
check. Each command took about 12 seconds.

### Unusual-month flags on the UCI extract

    python -m kpi_workbook.flags data/sample/online_retail_ii_sample.csv --mapping uci

| rule | months tested | unusual | not enough history | partial, not tested |
|---|---|---|---|---|
| month over month, 25% | 23 | 17 | 1 | 1 |
| year over year, 25% | 12 | 9 | 12 | 1 |
| median/MAD on year-over-year change, score 3.5 | 6 | 2 (2011-06, 2011-10) | 18 | 1 |

The extract keeps 1 invoice in 50, so its months swing much more than the
shop's did (year-over-year changes from -71.0% to +344.0%); with that much
noise a fixed 25% limit flags most months. These counts show the rules
running on real rows; they do not show which rule is better. In the workbook
built from the extract (`kpi-workbook build ... --mapping uci`) the Flags
sheet has 28 rows (17 + 9 + 2) covering 19 of the 25 months, so on this
sample nearly every month is highlighted on Monthly. Which rule is better is
measured on the long Census retail series below. Each
rule is worked through by hand, including a MAD of zero and an 18-month
file, in [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

### Which flag rule: 35 years of US Census retail sales

The 14 committed Census Monthly Retail Trade series (total retail and food
services and 13 kinds of business, not seasonally adjusted, 1992-01 to
2026-09, 417 months each), each rule with its default limit, nothing tuned:

    kpi-workbook evaluate-rules

| rule | months tested | flags | flags per 100 months | on recurring seasonal months | 2020-03 caught | 2020-04 caught |
|---|---|---|---|---|---|---|
| month over month, 25% | 5,824 | 390 | 6.7 | 263 (67.4%) | 2 of 14 | 5 of 14 |
| year over year, 25% | 5,670 | 116 | 2.0 | 0 (0.0%) | 4 of 14 | 9 of 14 |
| median/MAD on YoY change, 3.5 | 5,586 | 230 | 4.1 | 0 (0.0%) | 8 of 14 | 12 of 14 |

A calendar month is recurring when the rule flags it in more than half of
the years it tested it (at least 3). Month over month is mostly the
calendar: two flags in three are Januaries and Decembers (and Marches for
garden stores) flagged nearly every year, and it misses the 2020 shock in
most series (total retail fell 14.01% from March to April 2020, under 25%).
Year over year flags least but misses the shock in big, steady series (total
retail 19.01% below April 2019, not flagged) and fires often on volatile ones
(gasoline stations: 11.4 per 100 months). Median/MAD caught April 2020 in
every series except the two whose April sales were within 5% of a year
earlier (building and garden +4.82%, general merchandise -2.95%); 189 of its
230 flags fall in 2008-2009 and 2020-2021. On this evidence median/MAD is
the better default on long files, with year over year beside it; the
workbook still shows all three. National totals are much smoother than one
shop, and 2020 is the only named shock tested. Per-series tables, flags by
year and the limits of the test are in
[docs/RULE_EVALUATION.md](docs/RULE_EVALUATION.md). The run takes about a
quarter of a second.

### Formulas versus SQL

The same KPIs are calculated twice: by SQLite and by the workbook formulas.
`reconcile` recalculates the built workbook in LibreOffice 26.8.3 (headless,
macOS on Apple silicon) and compares every KPI cell, and the lines and amount
of each line type, with SQL:

    kpi-workbook build data/sample/online_retail_ii_sample.csv --mapping uci -o out/uci_sample_kpis.xlsx
    kpi-workbook reconcile data/sample/online_retail_ii_sample.csv --mapping uci --workbook out/uci_sample_kpis.xlsx

| input | KPI cells compared | matched (tolerance 0.005) | error cells |
|---|---|---|---|
| UCI extract, 25 months | 686 | 686 | 0 |
| synthetic fixture, 6 months | 192 | 192 | 0 |
| synthetic line-type fixture, 2 months | 88 | 88 | 0 |
| synthetic partly costed fixture, 3 months | 114 | 114 | 0 |
| synthetic repeat-customer fixture, 4 months | 140 | 140 | 0 |
| synthetic partial-month fixture, 15 months | 426 | 426 | 0 |

Before the cash view, a month had 26 KPI cells (gross sales, returns,
product revenue, postage, discounts, adjustments, net revenue, orders, AOV, growth, fees, test lines,
revenue with unit cost, cost of goods, gross margin, margin %, cost coverage,
customers, repeat customers, repeat rate, net revenue without customer ID and
its share, year-over-year growth, days in month, days covered and the
full/partial status), the Dashboard had 24 (the totals, and the latest full
month with its two growth figures) and the Line Types sheet 6 x 2 (lines,
amount), so 25 x 26 + 24 + 12 = 686. Recalculation took 1.6 seconds. `n/a`
cells count as matched only when SQL also has no value, and without cost data
the margin cells must read `not available: no cost data`. The fixture rows
come from `kpi-workbook reconcile tests/fixtures/<file>.csv`. CI runs the same
command on Ubuntu with `libreoffice-calc`.

The table was measured before the cash view was added. With the five cash
cells (cash in, cash out, net cash flow, opening and closing balance) a month
has 31 KPI cells and the Dashboard 29, so `reconcile` compares 816 cells on the
UCI extract (25 x 31 + 29 + 12), 134 on the made-up cash files, and 227, 103,
134, 165 and 506 on the five fixtures above. Re-run with LibreOffice
26.8.3 after the charts were added, every one of those cells matched with 0
error cells (UCI extract 816 of 816, recalculated in 1.9 seconds; the cash
example 134 of 134). After the Summary sheet was added, `reconcile` also
compares each Summary value with the Dashboard or Flags cell it copies:
23 of 23 equal on the UCI extract (816 of 816 KPI cells still matched,
recalculated in 2.0 seconds) and 24 of 24 on the cash example, where the
Summary also shows the expense rows rejected. Without expense data the cash cells after cash in
must give the reason, as the margin cells do. The chart column (Monthly AH)
is not counted as a KPI cell: `reconcile` checks it separately, and `#N/A`
there is accepted only in a month whose growth SQL leaves undefined.

### CSV export on the UCI extract

    kpi-workbook build data/sample/online_retail_ii_sample.csv --mapping uci -o out/uci.xlsx --max-messages 0 --export-csv out/uci_csv

prints `wrote out/uci_csv/clean_data.csv (18,323 rows, 0 text fields escaped)`,
`wrote out/uci_csv/rejected_rows.csv (646 rows, 0 text fields escaped)` and
`wrote out/uci_csv/summary.csv (37 rows, 0 text fields escaped)`. No text
field of the real extract starts with `=`, `+`, `-` or `@`, so nothing needed
escaping there; the escape is tested on made-up rows instead. On the made-up
cash files one value is escaped: the refund typed as `-5.00` in the expense
sheet (rejected E110) is written `'-5.00` in rejected_rows.csv. The amounts
of the four revenue line types in clean_data.csv add up to 420,442.17, the
net revenue in summary.csv. Writing the three files took 0.11 seconds
(median of 5 runs, macOS on Apple silicon); clean_data.csv is 2.1 MB.

Tests (`tests/test_export.py`) read the files back: clean_data.csv run
through the tool's own checks gives the same accepted lines, row numbers
included; every summary value equals the SQL figure exactly; rejected_rows.csv
equals the Rejected Rows sheet cell for cell; and formula-like text in every
text column comes back as typed. With LibreOffice installed, a test imports
the exported files into Calc and finds no formula cell, while a control file
holding an unescaped `=1+1` does give one.

Speed, from `python benchmarks/bench.py` (median of 5 runs, Python 3.12.14,
macOS on Apple silicon; full output in `benchmarks/results.json`):

| stage | median seconds |
|---|---|
| read CSV | 0.022 |
| validate and clean | 0.157 |
| SQL KPIs | 0.203 |
| write workbook (with the cancellation check) | 2.038 |
| total | 2.420 |

That is about 7,800 lines per second for the whole pipeline; writing the
.xlsx takes most of the time. The customer views and the six customer columns
on Clean Data made the run about 0.75 seconds slower than before (1.664).

### The full UCI file, one year sheet at a time

The extract above is about 2% of the data. The full file (`data/raw/`, from
`python -m kpi_workbook.fetch`, not committed) has two sheets of real invoice
lines, each about 530,000 rows. Each sheet was put through the whole
pipeline on its own (read the .xlsx, validate and clean, SQL KPIs, write the
workbook), three times, with:

    python benchmarks/bench.py --input data/raw/online_retail_II.xlsx --sheet "Year 2009-2010" --sheet "Year 2010-2011" --repeats 3 --output benchmarks/results_full_uci.json

The table is printed by that command from `benchmarks/results_full_uci.json`
(committed; a test checks that this README table equals it). Python
3.12.14, macOS on Apple silicon (M3 Ultra); peak memory of the whole run
4,584.7 MB.

| measure | Year 2009-2010 | Year 2010-2011 |
|---|---|---|
| rows read | 525,461 | 541,910 |
| accepted | 514,911 | 534,130 |
| rejected | 10,550 | 7,780 |
| rejected E106 | 3,687 | 2,515 |
| rejected E107 | 3 | 2 |
| rejected E108 | 6,859 | 5,263 |
| rejected E109 | 1 | 0 |
| warning W201 (kept) | 104,179 | 132,565 |
| calendar months | 13 | 13 |
| net revenue (GBP) | 9,709,380.58 | 9,984,778.64 |
| orders | 20,573 | 19,773 |
| read, median seconds | 7.8 | 8.0 |
| validate and clean, median seconds | 2.0 | 2.2 |
| SQL KPIs, median seconds | 9.4 | 10.0 |
| write workbook, median seconds | 67.4 | 72.2 |
| total, median seconds | 86.7 | 92.4 |
| lines per second | 6,060 | 5,865 |

What the counts say:

- Rows read equal accepted plus rejected on both sheets. The counts equal
  those printed by `kpi-workbook validate ... --sheet NAME --max-messages 0`.
- 2.0% of the 2009-2010 lines and 1.4% of the 2010-2011 lines are rejected.
  Most are exact duplicate lines (E108: 6,859 and 5,263), then zero-price
  lines (E106: 3,687 and 2,515). On the Rejected Rows sheet of 2010-2011
  almost all E106 lines have no customer ID, and most have a blank
  description or a stock note such as "check", "damaged" or "found": they
  look like stock movements, not sales.
- The few E107 lines are "Adjust bad debt" entries with a negative unit
  price (the largest is -53,594.36); E109 is one manual credit line (`C`
  order, product `M`) with a positive quantity. Both are listed with their
  row on the Rejected Rows sheet after `build`.
- None of E101-E105 or E110-E116 fires on the real sheets, so those paths
  rest on the made-up fixtures.
- About one accepted line in five (20.2% and 24.8%, W201) has no customer
  ID. Those lines stay in revenue; they are left out of the repeat-customer
  rate.

Speed: about 6,000 lines per second for the whole pipeline (7,800 on the
extract), so a year sheet takes about one and a half minutes. Writing the
workbook is about 78% of the time; reading the .xlsx and checking every row
together take about 10 seconds. With 28 times the lines of the extract the
run takes about 36 times as long, so each line costs about 30% more.
Memory matters more than time: the process peaked at about 4.6 GB. The tool
keeps the whole sheet in memory (the raw rows, the accepted lines, the
SQLite tables and the workbook being written), so a laptop with 8 GB may
need to close other programs to build a full year sheet.

## How to run

Requires Python 3.10 or newer.

To use the tool only, install the wheel attached to the GitHub release
(made by `.github/workflows/release.yml` from the tag `v1.0.0`):

    python -m venv kpi && . kpi/bin/activate
    pip install kpi_workbook-1.0.0-py3-none-any.whl
    kpi-workbook --version                             # kpi-workbook 1.0.0

The release also carries `kpi-workbook-1.0.0-uci-sample.xlsx`, the workbook
built from the committed UCI extract by that installed wheel.

To work on the code and run the tests, clone the repository instead:

    python -m venv .venv && . .venv/bin/activate
    pip install -e ".[dev]"

    kpi-workbook template sales_template.xlsx          # blank template + column help
    kpi-workbook validate my_sales.csv                 # list problems; exit 3 if rows rejected
    kpi-workbook build my_sales.xlsx -o kpis.xlsx      # write the KPI workbook
    kpi-workbook build my_sales.xlsx -o kpis.xlsx --period-start 2024-01-01 --period-end 2024-06-30
                                                       # the file covers whole months, although
                                                       # the first sale was on the 3rd
    kpi-workbook build my_shop.xlsx -o kpis.xlsx --opening-balance 2500
                                                       # with an Expenses sheet in the same
                                                       # file: cash in, cash out and balance
    kpi-workbook build my_sales.csv --expenses my_expenses.csv --opening-balance 2500 -o kpis.xlsx
    kpi-workbook validate my_sales.csv --from 2024-01-01
                                                       # lines before 1 January are rejected
                                                       # (E113); after today, E112
    kpi-workbook build my_sales.csv -o kpis.xlsx --export-csv out/csv
                                                       # also clean_data.csv, rejected_rows.csv
                                                       # and summary.csv
    kpi-workbook reconcile my_sales.xlsx --workbook kpis.xlsx
                                                       # recalculate; exit 4 if a KPI differs
                                                       # (give it the same --expenses and
                                                       # --opening-balance as build)

    # the real UCI extract, read with its own header names
    kpi-workbook build data/sample/online_retail_ii_sample.csv --mapping uci -o out/uci.xlsx

    pytest -q                                          # tests, offline (recalculation tests
                                                       # are skipped without LibreOffice)
    python benchmarks/bench.py                         # timing on the real extract
    python benchmarks/bench.py --input data/raw/online_retail_II.xlsx --sheet "Year 2009-2010" \
        --sheet "Year 2010-2011" --repeats 3 --output benchmarks/results_full_uci.json
                                                       # each full UCI year sheet on its own
    python -m kpi_workbook.flags my_sales.csv          # unusual-month flags, three rules
    kpi-workbook evaluate-rules                        # the three rules on the Census series
    python -m kpi_workbook.fetch                       # re-download the public data
    python scripts/screenshot_sheets.py                # docs/dashboard.png and
                                                       # docs/rejected_rows.png (needs LibreOffice)
    python scripts/release_notes.py v1.0.0 --check     # the 1.0.0 CHANGELOG entry; exit 1 if
                                                       # the tag and the code's version differ

Open the workbook in Excel, LibreOffice or Google Sheets (File > Import). The
KPI cells are formulas, so the spreadsheet program calculates them on opening.

## Limitations

- Only revenue, orders, AOV, month-over-month and year-over-year growth,
  gross margin, the repeat-customer rate and the cash view exist so far.
- The Summary is set to fit one portrait page; converted to PDF by
  LibreOffice it is one page on the UCI extract. Excel and Google Sheets
  choose their own fonts and paper size, so the page may print slightly
  differently there. Its notes are fixed text: they say how to read a value,
  not what this month's value means.
- The two charts are checked by tests on their type, title and cell ranges,
  and by opening and re-saving the file in LibreOffice. Nobody has looked at
  them in Excel or Google Sheets for this release. Their look is fixed when
  the file is built: the lighter partial-month bars follow the period given
  to `build`, not later edits to the Dashboard period cells. LibreOffice
  joins the line across an `n/a` month; Excel and Google Sheets may draw it
  the same way or leave a gap, depending on their settings.
- The unusual-month flags on the Flags sheet are values computed when the
  workbook is built, not formulas: editing a sales line in the workbook does
  not move them, and `reconcile` does not check them (it checks the net
  revenue they start from). Their limits (25%, 25%, a score of 3.5, 6
  earlier changes, MAD at least 0.01) are stated defaults, not tuned on any
  data (their test on the Census series is in `docs/RULE_EVALUATION.md`).
  A flag means "look at this month", not "this month is wrong"; moving
  holidays such as Easter can make a normal month look unusual year over year.
- The cash view is a simple cash picture, not accounting. Every sale counts
  as cash in the month of the order: invoices paid later, card settlement
  delays and VAT are not known. Fee lines on the sales sheet (bank charges)
  are not cash out; list them on the Expenses sheet. A supplier refund
  cannot be entered (E110 rejects negative amounts). Expenses must lie
  inside the sales period (E111), so rent paid on the 1st of a month whose
  first sale is on the 3rd needs `--period-start`.
- E112 to E115 refuse rather than repair. A file whose dates are all Excel
  serials, or whose prices all use decimal commas, is rejected row by row
  until it is exported again with dates and dots. On the real UCI data none
  of them fire (the full 2009-2010 and 2010-2011 sheets reject only E106,
  E107, E108 and E109), so their only test is the made-up fixture.
  `--from` also removes the earlier sales a later cancellation could match:
  on the UCI extract `--from 2010-01-01` rejects 362 December 2009 lines
  (E113) and matched cancellations fall from 21 to 18.
- Without a stated period, a month counts as partial when the first sale is
  after its 1st or the last sale before its last day. A shop that sold nothing
  on 1 January would see a whole January marked partial; state the period
  with `--period-start` / `--period-end` when the export covers whole months.
  Days are calendar days: a month that ends on a Sunday the shop is closed is
  still partial if the data stops on the Saturday.
- "Repeat" means repeat within the file. A customer who last bought the day
  before the file starts counts as new, so early months understate the rate,
  and a sampled extract understates it a lot (15.2% against about 62% on the
  full year sheets). Customers are told apart by customer_id only: one person
  with two IDs counts twice, and a guest checkout with no ID is not counted.
- Gross margin uses the unit cost as given on each line; the tool does not
  know whether it is purchase price, average or standard cost. Margin is on
  product lines only: postage income counts in net revenue but its cost is
  not in the data. A return's cost is taken back at the cost on the return
  line, as if the goods went back into stock.
- `reconcile` needs LibreOffice (`apt install libreoffice-calc`, or the
  installer from libreoffice.org; set `KPI_WORKBOOK_SOFFICE` if it is not on the
  PATH). The formulas are recalculated by LibreOffice only. They use just
  `SUM`, `SUMIFS`, `COUNTIF`, `IF`, `OR`, `AND`, `ISNUMBER`, `ISBLANK`, `MIN`,
  `MAX`, `DATE`, `DAY`, `VALUE`, `LEFT`, `RIGHT` and `NA`, which Excel and Google
  Sheets also support, but no automatic check runs in Excel or Google Sheets.
- Line types are set from a fixed table of product_id codes taken from the
  UCI file. Another shop's export with its own postage or fee codes is read as
  all products until its codes are added to `line_types.py`; and a real
  product whose code happens to be `D`, `M` or `S` would be misread.
- Manual `M` lines are a mix: some are real sales keyed without a stock code,
  many are credit notes. They all go to adjustments, so they stay in net
  revenue but not in product revenue, orders or AOV.
- Gift vouchers (`gift_0001_*`) are counted as product sales when sold. Strictly
  a voucher is income only when it is redeemed; the data does not show that.
- An Excel sheet holds at most 1,048,575 data rows. The full UCI file has
  1,067,371 lines, so it must be split by period before `build`; the tool
  refuses with a clear message instead of writing a broken file. Each year sheet
  fits on its own (timings in the full-file table under Results).
- Only `YYYY-MM-DD` dates (optionally with a time) are accepted in text files,
  on purpose: `05/01/2024` is ambiguous.
- Duplicate detection treats lines identical in every column as copies. A real
  second identical sale on the same order at the same minute would be rejected.
- The CSV apostrophe is a guard, not a hidden marker. LibreOffice Calc
  shows it as part of the text (`'=1+1`), checked by the test above; how
  Excel and Google Sheets show it has not been checked. A tool that reads the CSV
  as data, not as a spreadsheet, sees the apostrophe and must drop one
  leading apostrophe itself (`kpi_workbook.export.read_export` does).
  Expense rows that were accepted are not exported yet; their totals are in
  summary.csv.
- Amounts are added as floating-point numbers and shown to 2 decimals.
- The wheel carries the code, not the data folder. Installed from the wheel,
  `kpi-workbook evaluate-rules` needs the Census CSV path
  (`data/sample/census_mrts_nsa.csv` in the repository) and `python -m
  kpi_workbook.fetch` is meant for a clone of the repository.
- Cancellation matching needs the same customer_id and the same product_id.
  A cancellation without a customer ID cannot be checked and is listed as
  "no customer". A sale and its cancellation keyed under different stock codes
  would show as unmatched. Only product lines are checked; postage refunds
  and adjustment credits are not. The unmatched figures are a check, not a
  correction: net revenue is not changed by them.

## What I learned

- A KPI is a definition before it is a number. In the UCI data, postage,
  bank charges, manual adjustments and a test line sit in the same columns
  as product sales. Once they were classed by stock code, net revenue on the
  extract moved from 420,300.15 to 420,442.17 and orders from 782 to 770,
  so AOV went from 557.92 to 550.74. None of the rows changed; only what
  counts as a sale did.
- The last month of a file is usually not a whole month. Both UCI year
  sheets stop on 9 December, which a plain month-over-month figure shows as
  a fall of about 70% against November, although sales per day were within
  5%.
  Marking partial months and keeping them out of growth matters more than
  any growth formula.
- Most bad rows are dull. Of the 646 lines rejected on the extract, 513 are
  exact duplicates (E108) and 133 zero prices (E106); on the full year
  sheets it is the same story at 10,550 and 7,780 rejections. Listing each
  one with its row and a fix is what makes the totals believable.
- Computing every KPI twice, once in SQL and once as a spreadsheet formula,
  catches mistakes that tests on one side miss. `reconcile` compares 816
  cells on the extract; it is the check that runs on every change.
- A sample can mislead on customer measures. The 2% extract gives a repeat
  rate of 15.2%; the full year sheets give 63.4% and 62.2%, because the
  extract keeps about 1 invoice in 50 and so misses most of a customer's
  other orders.
- A simple rule can be checked, but it should be tested on real series
  first. On 35 years of US Census retail data, a 25% month-over-month rule
  put 67.4% of its flags on recurring seasonal months; the median/MAD rule
  on the year-over-year change put none there and caught April 2020 in 12
  of 14 series.
- Refusing is safer than guessing. A date sent as an Excel serial number or
  a price written `2,50` is rejected with the reason, not converted, because
  a wrong guess would change a total without anyone seeing it.

## Next steps

- Ship the Census extract inside the package, so `evaluate-rules` works
  from the 1.0.0 wheel without a path.
- Open the workbook in Excel and Google Sheets and check the charts, the
  printed Summary and the CSV apostrophe there; so far only LibreOffice has
  recalculated or shown them.
- Let a shop supply its own postage and fee codes instead of the fixed UCI
  table in `line_types.py`.
- Allow supplier refunds and expenses dated outside the sales period in the
  cash view, and export the accepted expense rows to CSV.
- Recompute the unusual-month flags as formulas, or at least check them in
  `reconcile`, so that editing a sales line in the workbook updates them.
- Read dates in other unambiguous formats when the file says which one it
  uses, rather than rejecting everything that is not `YYYY-MM-DD`.

## How this was built

Built by Kishore Balaji with AI-assisted coding tools. Kishore reviewed, ran and can
explain the code, the tests and every number in this README.

## Licence

Code: MIT (see `LICENSE`). Data: UCI Online Retail II under CC BY 4.0
(Chen, D., UCI Machine Learning Repository); US Census Bureau Monthly Retail
Trade Survey, public domain. Details in [docs/DATA.md](docs/DATA.md).
