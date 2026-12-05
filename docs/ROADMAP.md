# Roadmap

Version 0.1.0 is the foundation: template, reader, validation with error codes,
quarantine with row conservation, SQLite KPIs (revenue, orders, AOV,
month-over-month growth), a workbook with live formulas, the CLI, the data
fetch script with committed extracts, tests, a benchmark and CI.

Version 0.2.0 holds items 1 to 18 below (pull requests #21 to #38) and item
19; CHANGELOG.md lists each change with the pull request that made it.

The rest is built one pull request per item, in this order. Each item adds its
own tests; numbers go into the README only after the code has produced them.

1. **Reconcile recalculated workbook formulas with the SQL results** (done: `kpi-workbook reconcile`)
   What: add reconcile.py and a `kpi-workbook reconcile` command that recalculates the built .xlsx with LibreOffice headless, reads every KPI cell (Monthly and Dashboard) and compares it with kpi_sql within a stated tolerance (0.005). Install libreoffice-calc in CI. Why: the design promises every KPI computed twice; today the formulas are only checked by their text. Done when: tests recalculate the synthetic fixture and the UCI extract, assert zero mismatches and no #REF!/#DIV/0!/#VALUE! cells, and the README reports the measured match count.

2. **Classify non-product lines in the UCI data (postage, fees, discounts, manual adjustments)** (done: `line_types.py`, Line Types sheet)
   What: a line-type rule (product, postage, fee, discount, adjustment, test) based on product_id with a documented mapping for UCI codes POST, DOT, M, BANK CHARGES, D, AMAZONFEE, CRUK, ADJUST, TEST001, S. Product revenue and postage are reported separately; fees and tests are excluded from revenue with a stated reason. Why: today postage counts as product revenue and bank charges reduce it. Done when: hand-checked fixture lines of each type land in the right column in SQL and in the workbook, and the Results table is re-measured.

3. **Report cancellations without a matching sale** (done: `cancellations.py`, Unmatched Cancellations sheet)
   What: for each cancellation line, look for an earlier sale of the same product to the same customer; count unmatched cancellations and their value, and list them on a sheet. Why: in a period extract, a cancellation of a sale from before the period lowers revenue with no sale to offset. Done when: a fixture with a matched and an unmatched cancellation gives the hand-checked counts and values, and the UCI extract count is reported.

4. **Gross margin and margin percentage when unit cost is supplied** (done: `monthly_margin` view, Monthly columns N-R, warning W202)
   What: SQL view and workbook formulas for cost of goods, gross margin and margin % per month; 'not available: no cost data' when the column is missing, and the share of revenue with cost when it is partly filled. Why: margin is a core KPI but must never be estimated. Done when: the synthetic fixture's hand-calculated margin matches in SQL and formulas, and the UCI build shows the not-available reason.

5. **Repeat-customer rate with the share of revenue lacking a customer ID** (done: `monthly_repeat` view, Monthly columns S-W, Dashboard rows 22-26)
   What: per month and overall, the share of identified customers who ordered in an earlier month, plus the share of net revenue on lines without customer_id written beside it. Why: repeat rate alone hides how much revenue cannot be attributed to a customer. Done when: hand-checked fixture values pass, workbook formulas exist, and the UCI value is measured.

6. **Year-over-year growth and partial-month marking** (done: `monthly_coverage` view, Monthly columns X-AA, `--period-start` / `--period-end`)
   What: YoY revenue growth (same month last year) and a partial flag for the first and last month when the data does not cover the whole month (UCI ends 2011-12-09). Partial months are shown, labelled, and excluded from growth comparisons. Why: a 9-day December looks like a collapse. Done when: fixtures with partial first/last months and with under 12 months of history give the expected n/a and labels.

7. **Expense template and simple cash view with running balance** (done: `expenses.py`, `monthly_cash` view, Monthly columns AB-AF, `--expenses`, `--opening-balance`)
   What: an optional Expenses sheet in the template (date, category, amount), an --opening-balance option, and SQL plus formulas for cash in, cash out and running balance by month; 'not available' with the reason when expenses or the opening balance are missing. Why: owners ask 'how much cash do we have', not only revenue. Done when: a synthetic, labelled fixture gives hand-checked balances and the validation rules cover expense rows.

8. **Unusual-month flag rules with hand-checked series** (done: `flags.py`, `python -m kpi_workbook.flags`)
   What: flags.py with three stated rules: fixed month-over-month threshold, year-over-year change threshold, and median/MAD outlier test on YoY change; partial months excluded; too little history returns 'not enough history'. Why: a fixed MoM rule calls every seasonal peak unusual. Done when: small hand-checked series, including a MAD of zero and short history, give the expected flags.

9. **Flags sheet with the rule written beside each flagged month** (done: Flags sheet, Monthly column AG and its conditional format)
   What: a Flags sheet and conditional formatting on Monthly that highlight flagged months, each with the rule text and the numbers that triggered it. Why: a flag without its rule cannot be checked by the reader. Done when: workbook tests assert the flagged rows, rule text and formatting ranges on a fixture.

10. **Evaluate the flag rules on the Census Monthly Retail Trade series** (done: `rule_eval.py`, `kpi-workbook evaluate-rules`, docs/RULE_EVALUATION.md)
   What: rule_eval.py and `kpi-workbook evaluate-rules` run each rule on the 14 committed Census series (1992-2026) and report flags per 100 months, share of flags on recurring seasonal months, and whether March-April 2020 are caught. Write docs/RULE_EVALUATION.md with whatever the result is. Why: the default rule should rest on evidence. Done when: tests on a small hand-made series pass and the measured table is in the README.

11. **Native Excel charts on the Dashboard** (done: `add_charts` in workbook.py, Monthly column AH, tests/test_charts.py)
   What: openpyxl bar chart of monthly net revenue and line chart of MoM growth, referencing the Monthly sheet so they update with the formulas. Why: the owner reads the trend at a glance. Done when: tests assert the chart types, series references and titles, and the file opens in LibreOffice without repair.

12. **One-page Summary sheet and a Definitions sheet** (done: Summary and Definitions sheets, `definitions.py`, tests/test_summary_definitions.py)
   What: a printable Summary sheet (headline KPIs, data quality, flags) and a Definitions sheet with every KPI and rule in plain words, matching docs/HOW_IT_WORKS.md. Why: the owner needs one page; the analyst needs the definitions inside the file they send. Done when: tests check the cells reference the right formulas and every KPI on the Dashboard has a definition row.

13. **Export cleaned data and rejected rows as CSV with formula escaping** (done: `export.py`, `build --export-csv DIR`, tests/test_export.py)
   What: `build --export-csv DIR` writes clean_data.csv, rejected_rows.csv and summary.csv; text cells starting with = + - @ are prefixed with an apostrophe in CSV. Why: some users load results into other tools; CSV injection must not be possible. Done when: round-trip tests show identical values and escaped dangerous strings.

14. **Stricter validation: future dates, Excel serial dates and decimal commas** (done: codes E112-E115, `--from`, `--run-date`, tests/test_strict_validation.py)
   What: new codes for dates after the run date or before a --from date, numbers sent as Excel date serials, and '2,50' decimal-comma prices, each with row, column and fix. Why: these are common in exports from European or POS systems. Done when: one malformed fixture per new code asserts the row, column and message, and row conservation still holds.

15. **Synthetic illustration with cost and expenses, clearly labelled** (done: `scripts/make_synthetic_illustration.py`, tests/fixtures/synthetic_illustration_shop.xlsx, docs/illustration_build_output.png)
   What: tests/fixtures/synthetic_illustration_*.xlsx in the template, labelled made-up, and a README section showing margin and cash working on it. Why: the UCI data has no cost or expenses, so the margin and cash paths need a visible example. Done when: the build output is captured and the README says plainly that no findings come from it.

16. **Measured results on the full UCI file, split by year sheet** (done: `bench.py --sheet`, benchmarks/results_full_uci.json)
   What: build each UCI year sheet (`--sheet`) from data/raw, record row counts, rejection counts by code and timing with benchmarks/bench.py, and put the table and command in the README. Why: the extract is 2%; the tool must show it handles the real 500k-line sheets. Done when: the README table comes from a committed results file produced by that command.

17. **Screenshots of the Dashboard and Rejected Rows sheets** (done: `screenshot.py`, `scripts/screenshot_sheets.py`, docs/dashboard.png, docs/rejected_rows.png)
   What: a script that converts the built workbook to PNG with LibreOffice headless (after recalculation) and commits docs/dashboard.png and docs/rejected_rows.png, embedded in the README. Why: readers should see the real workbook, not only terminal output. Done when: the images come from the script on the UCI extract and the README shows them.

18. **Update the architecture diagram and add the CI badge** (done: README diagram and module table, docs/DESIGN.md modules, tests/test_architecture.py)
   What: refresh the mermaid diagram and module table for reconcile, flags, rule_eval and cash; add the GitHub Actions badge to the README. Why: the diagram must match the code. Done when: every module in src/ appears in the diagram and table.

19. **CHANGELOG, 'What I learned' and 'Next steps'** (done: CHANGELOG 0.2.0 naming pull requests #21-#38, README sections, tests/test_changelog.py)
   What: CHANGELOG.md with a version heading per release (0.1.0 onwards); README sections 'What I learned' and 'Next steps' written plainly. Why: shows how the project grew and what is still missing. Done when: every merged change since 0.1.0 is listed under a version heading.

20. **Release v1.0.0** (done: version 1.0.0, CHANGELOG 1.0.0, .github/workflows/release.yml, scripts/release_notes.py, CI `wheel` job, tests/test_release.py)
   What: bump the version to 1.0.0, add the 1.0.0 CHANGELOG entry, and a tag-triggered workflow that builds the wheel and attaches it plus a sample workbook to a GitHub release. Why: a versioned tool is easier to install and cite. Done when: CI passes, the wheel installs in a clean environment and `kpi-workbook --version` prints 1.0.0.

## Rules that stay

- The README section 'How this was built' must stay. It says plainly that the
  project was built by Kishore Balaji with AI-assisted coding tools and that
  Kishore reviewed, ran and can explain the code. This disclosure is required
  by the account owner. It belongs in the README only, never in commit messages.
- Real data only from the sources in docs/DATA.md; synthetic fixtures are named
  and described as synthetic and no finding is drawn from them.
- Never present any of this as an employer's work, data or results.
- Every number in the README comes from a command in this repository, given
  next to the number.
- docs/HOW_IT_WORKS.md is updated with every new KPI or rule, with a worked
  example a business student can explain.
- docs/WORKED_EXAMPLE.md follows one made-up file through every step. Its
  input table and printed output are checked against the file and the code
  by tests/test_worked_example.py, so a change to a KPI updates the page too.
