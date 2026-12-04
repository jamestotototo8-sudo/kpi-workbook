# kpi-workbook

A command-line tool that turns a raw sales sheet (CSV or .xlsx) into a checked
monthly KPI workbook that opens in Excel and Google Sheets. Bad rows are not
silently dropped: each one is listed with its row, column, reason and fix.

Status: version 0.1.0, the foundation. Revenue, orders, average order value
and month-over-month growth work end to end, and their workbook formulas are
checked against SQL after recalculation in LibreOffice. Margin, repeat customers, the cash
view, charts and unusual-month flags are planned in `docs/ROADMAP.md`.

## Problem

An operations or MIS analyst at a small business gets a raw sales export and
has to turn it into a monthly KPI pack the owner can trust. Hand-built
spreadsheets often count cancellations as sales, double-count duplicated rows,
and lose track of how many rows were dropped and why. The owner then sees a
revenue number nobody can trace back to the lines it came from.

## Approach

1. **Template.** A documented set of columns (`kpi-workbook template` writes a
   blank one with a help sheet). Other exports are read through a header
   mapping; `--mapping uci` reads the public UCI Online Retail II file.
2. **Validate and quarantine.** Every row is checked (dates, whole-number
   quantities, zero or negative prices, exact duplicates, cancellations with a
   positive quantity, missing values). A failing row goes to a Rejected Rows
   sheet with an error code and a fix. Rows read must equal rows accepted plus
   rows rejected, or the program stops.
3. **KPIs in SQL.** Accepted lines go into an in-memory SQLite database. Views
   compute gross sales, returns, net revenue, orders, average order value and
   month-over-month growth for every calendar month, including empty months.
4. **KPIs again as spreadsheet formulas.** The workbook does not paste numbers:
   the Monthly sheet uses `SUMIFS` over the Clean Data sheet, and the
   Dashboard adds up the Monthly sheet, so every figure can be traced to rows.
5. **Reconcile.** `kpi-workbook reconcile` opens the workbook in LibreOffice
   (headless), recalculates every formula and compares each KPI cell with the
   SQL result within 0.005. It also looks for `#REF!`, `#DIV/0!`, `#VALUE!` and
   other error cells on every sheet.
6. **Undefined is not zero.** AOV with no orders, and growth after a month with
   zero or negative revenue, are shown as `n/a`, never as 0.

Each rule and KPI is explained with a worked example in
[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

## Architecture

```mermaid
flowchart LR
    F[fetch.py<br/>download UCI + Census,<br/>checksums, extracts] --> S[(data/sample/*.csv)]
    S --> R[reader.py<br/>CSV / xlsx + header mapping]
    U[your sales file<br/>CSV or xlsx] --> R
    T[template.py<br/>column definitions] --> R
    R --> V[validate.py<br/>row checks, error codes]
    V --> C[clean.py<br/>accept / quarantine,<br/>row conservation]
    C --> Q[kpi_sql.py<br/>SQLite views]
    C --> W[workbook.py<br/>Dashboard, Monthly,<br/>Clean Data, Rejected Rows]
    Q --> W
    W --> X[[KPI workbook .xlsx]]
    X --> RC[reconcile.py<br/>LibreOffice recalculation,<br/>formula vs SQL]
    Q --> RC
    CLI[cli.py<br/>template / validate /<br/>build / reconcile] -.-> R
```

| module | one job |
|---|---|
| `template.py` | the column definitions, the blank template, header mappings |
| `reader.py` | read CSV or the first (or named) sheet of an .xlsx into raw rows |
| `validate.py` | check one row; return the parsed line or issues with codes |
| `clean.py` | split rows into accepted and rejected; find duplicates; check counts add up |
| `kpi_sql.py` | load lines into SQLite; monthly KPIs and totals as SQL views |
| `workbook.py` | write the .xlsx with formulas; write input text safely as text |
| `reconcile.py` | recalculate the .xlsx in LibreOffice; compare each KPI cell with SQL; find error cells |
| `cli.py` | the `kpi-workbook` command |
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
| net revenue of the extract (GBP) | 420,300.15 |
| orders | 782 |
| average order value (GBP) | 557.92 |

Because the extract holds about 2% of invoices, these revenue figures are not
the shop's real totals; they show what the tool computes on real, messy rows.

### Formulas versus SQL

The same KPIs are calculated twice: by SQLite and by the workbook formulas.
`reconcile` recalculates the built workbook in LibreOffice 26.8.3 (headless,
macOS on Apple silicon) and compares every KPI cell with SQL:

    kpi-workbook build data/sample/online_retail_ii_sample.csv --mapping uci -o out/uci_sample_kpis.xlsx
    kpi-workbook reconcile data/sample/online_retail_ii_sample.csv --mapping uci --workbook out/uci_sample_kpis.xlsx

| input | KPI cells compared | matched (tolerance 0.005) | error cells |
|---|---|---|---|
| UCI extract, 25 months | 156 | 156 | 0 |
| synthetic fixture, 6 months | 42 | 42 | 0 |

A month has 6 KPI cells (gross sales, returns, net revenue, orders, AOV,
growth) and the Dashboard has 6 more, so 25 x 6 + 6 = 156. The largest
difference between a formula result and SQL on the UCI extract was about
3e-12, floating-point rounding only. Recalculation took 1.4 seconds. `n/a`
cells count as matched only when SQL also has no value. CI runs the same
command on Ubuntu with `libreoffice-calc`.

Speed, from `python benchmarks/bench.py` (median of 5 runs, Python 3.12.14,
macOS on Apple silicon; full output in `benchmarks/results.json`):

| stage | median seconds |
|---|---|
| read CSV | 0.024 |
| validate and clean | 0.221 |
| SQL KPIs | 0.079 |
| write workbook | 1.346 |
| total | 1.677 |

That is about 11,300 lines per second for the whole pipeline; writing the
.xlsx takes most of the time.

## How to run

Requires Python 3.10 or newer.

    python -m venv .venv && . .venv/bin/activate
    pip install -e ".[dev]"

    kpi-workbook template sales_template.xlsx          # blank template + column help
    kpi-workbook validate my_sales.csv                 # list problems; exit 3 if rows rejected
    kpi-workbook build my_sales.xlsx -o kpis.xlsx      # write the KPI workbook
    kpi-workbook reconcile my_sales.xlsx --workbook kpis.xlsx
                                                       # recalculate; exit 4 if a KPI differs

    # the real UCI extract, read with its own header names
    kpi-workbook build data/sample/online_retail_ii_sample.csv --mapping uci -o out/uci.xlsx

    pytest -q                                          # tests, offline (recalculation tests
                                                       # are skipped without LibreOffice)
    python benchmarks/bench.py                         # timing on the real extract
    python -m kpi_workbook.fetch                       # re-download the public data

Open the workbook in Excel, LibreOffice or Google Sheets (File > Import). The
KPI cells are formulas, so the spreadsheet program calculates them on opening.

## Limitations

- Only revenue, orders, AOV and month-over-month growth exist so far. Gross
  margin, repeat-customer rate, the cash view, charts and flags are not built
  yet, and no result is claimed for them.
- `reconcile` needs LibreOffice (`apt install libreoffice-calc`, or the
  installer from libreoffice.org; set `KPI_WORKBOOK_SOFFICE` if it is not on the
  PATH). The formulas are recalculated by LibreOffice only. They use just
  `SUM`, `SUMIFS` and `IF`, which Excel and Google Sheets also support, but no
  automatic check runs in Excel or Google Sheets.
- The UCI data includes non-product lines (postage `POST`/`DOT`, manual
  adjustments `M`, bank charges, discounts `D`). They are currently counted as
  ordinary lines, so revenue includes postage and is reduced by those fees.
- An Excel sheet holds at most 1,048,575 data rows. The full UCI file has
  1,067,371 lines, so it must be split by period before `build`; the tool
  refuses with a clear message instead of writing a broken file.
- Only `YYYY-MM-DD` dates (optionally with a time) are accepted in text files,
  on purpose: `05/01/2024` is ambiguous.
- Duplicate detection treats lines identical in every column as copies. A real
  second identical sale on the same order at the same minute would be rejected.
- Amounts are added as floating-point numbers and shown to 2 decimals.

## How this was built

Built by Kishore Balaji with AI-assisted coding tools. Kishore reviewed, ran and can
explain the code, the tests and every number in this README.

## Licence

Code: MIT (see `LICENSE`). Data: UCI Online Retail II under CC BY 4.0
(Chen, D., UCI Machine Learning Repository); US Census Bureau Monthly Retail
Trade Survey, public domain. Details in [docs/DATA.md](docs/DATA.md).
