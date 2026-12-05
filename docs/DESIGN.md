# Design: kpi-workbook

## Problem
An operations or MIS analyst at a small business gets a raw sales sheet, and sometimes an expense sheet, and must turn it into a monthly KPI pack that the owner can open and trust. Hand-built spreadsheets silently count cancellations, duplicates and blank customer IDs. They also call every seasonal peak 'unusual'.

kpi-workbook is a versioned command-line tool, the project's form of the requested Small-Business KPI Dashboard. It takes a CSV or .xlsx file in a documented template and rejects or quarantines bad rows, giving the sheet, row, column, reason and fix for each. It writes one Excel dashboard workbook, which also opens in Google Sheets, containing:
- cleaned data and a rejected-rows log
- KPI cells as live formulas: revenue, gross margin, average order value, repeat-customer rate and month-over-month growth
- a simple cash view
- native charts
- flagged months, each with its rule written beside it
- a one-page summary sheet

Every KPI is computed twice, once in SQL and once by the workbook formulas, and the two must reconcile. A metric whose inputs are missing, such as margin without unit cost, is shown as 'not available' with the reason and is never estimated.

The tool also tests its own flag rule on a real, long, seasonal retail series, so the choice of rule rests on evidence.

Target roles: Entry-level and internship roles in business operations, MIS, business analyst, reporting and BI analyst, sales or revenue operations, and commercial analyst work.

## Data (real, public)
- UCI Online Retail II: real invoice lines from a UK online giftware retailer, 2009-2011, with cancellations and missing customer IDs. Used for the demo. It has no cost or expense fields, so margin and cash show as not available on it.: https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip (CC BY 4.0 (Chen, D., UCI Machine Learning Repository, dataset 502))
- US Census Bureau Monthly Retail Trade Survey, monthly sales by kind of business, 1992 to present. Used only to evaluate the unusual-month flag rules.: https://www.census.gov/retail/mrts/www/mrtssales92-present.xlsx (US Government work, public domain; cite the US Census Bureau)

Project type: cli-or-library-package

## Architecture
cli-tool; UI: spreadsheet; stack: Python, openpyxl (reading, formulas, native Excel charts, conditional formatting), SQL, SQLite (standard library), argparse, pytest, LibreOffice headless (free; recalculates formulas for reconciliation tests), Excel / Google Sheets compatible .xlsx, GitHub Actions (tests and tagged versioned releases)

## Modules
- template: documented sales and expense column definitions, a blank template generator, and column mapping for the UCI file
- fetch: downloads the two public files, records checksums, and builds a small committed sample with attribution
- reader: reads CSV or the first (or named) sheet of an .xlsx into raw rows, values left as the file gives them
- line_types: labels each line product, postage, discount, adjustment, fee or test from its product_id, with the reason
- validate: type, date, range, duplicate and cancellation checks with row-level error codes and plain-language fixes, including future dates, dates before --from, Excel serial dates and decimal commas
- clean: quarantines bad rows, nets returns and keeps a row-count reconciliation from input to output
- expenses: finds the expense rows (Expenses sheet or --expenses), checks each and quarantines bad ones with row conservation
- cancellations: matches each cancellation unit by unit to earlier sales of the same product and customer; lists the unmatched ones
- kpi_sql: SQLite views for revenue, gross margin, average order value, repeat-customer rate, month-over-month growth and cash in/out with running balance (the monthly_cash_flow, monthly_cash and totals_cash views; there is no separate cash module)
- flags: stated rules (fixed month-over-month threshold, year-over-year change, median/MAD on year-over-year change), with partial months marked and excluded
- rule_eval: compares the flag rules on the Census series and writes the findings
- workbook: builds the workbook: creates the Summary, Dashboard, Monthly, Flags, Line Types, Clean Data, Expenses, Rejected Rows, Unmatched Cancellations and Definitions sheets in order and calls the module that writes each one
- sheet_cells: what every sheet writer shares: 'not available' texts, number formats, header style and put_text, which stores input text as text so it can never run as a formula
- data_sheets: the record sheets (Clean Data, Expenses, Line Types, Rejected Rows, Unmatched Cancellations) and the Clean Data ranges the KPI formulas read
- monthly_sheet: the Monthly sheet of live KPI and cash formulas and the Flags sheet it counts
- report_sheets: the Dashboard, the one-page Summary and the Definitions sheet
- charts: the native Excel charts on the Dashboard, reading Monthly cell ranges
- definitions: every KPI, rule, code and line type in plain words for the Definitions sheet
- export: writes the cleaned data, rejected rows and KPI totals as CSV, with formula-like text escaped by an apostrophe
- reconcile: recalculates the workbook in LibreOffice headless and compares each KPI cell, including the cash cells, with the SQL result; checks the Summary copies and scans for error cells
- screenshot: pictures one sheet of the built workbook as PNG through LibreOffice for the README
- cli: template, validate, build, evaluate-rules and reconcile commands
- __main__: lets `python -m kpi_workbook` run the same command
- docs/HOW_IT_WORKS.md: each KPI and rule with a worked example a business student can explain

## Results to measure
- Revenue net of cancellations and returns, by month
- Gross margin and margin percentage, only when unit cost is supplied
- Average order value
- Repeat-customer rate, with the share of revenue lacking a customer ID stated beside it
- Month-over-month and year-over-year revenue growth
- Cash in, cash out and running balance, only when expenses and an opening balance are supplied
- Data quality: rows read, accepted and rejected by error code, which must add up
- Reconciliation: number of KPI cells matching SQL within a stated tolerance
- Flag-rule evaluation: flags per 100 months for each rule, share falling on recurring seasonal months, and whether the 2020 shock months are caught

## Tests
- Hand-calculated fixture of about 20 invoice lines with expected values for every KPI, including margin and cash
- One malformed-input fixture per validation error code, asserting the row, column and message
- Row conservation: accepted plus rejected equals rows read
- Edge cases: zero-revenue prior month, partial final month, missing customer ID, cancellation without a matching sale, missing cost column
- Flag rules on small hand-checked series, including a MAD of zero and too little history
- Recalculated workbook formulas equal the SQL results, with no #REF!, #DIV/0! or #VALUE! cells
- CSV and .xlsx versions of the same input give identical results
- Formula-injection strings in input are written as plain text
- GitHub Actions runs offline on the committed samples

## Demo
Run `kpi-workbook build` on the real Online Retail II file and open the result in Excel or Google Sheets. The screenshot shows the Dashboard sheet with KPI cells, monthly revenue and growth charts, and highlighted months with the rule written next to them. Margin and cash read 'not available: no cost or expense data'.

A second screenshot shows the Rejected Rows sheet with real problem rows and their reasons. A third run on a small, clearly labelled made-up template example shows margin and cash working. It is only an illustration and no findings are drawn from it.

The README reports the measured reconciliation count and the flag-rule comparison from the Census data, whatever the result.
