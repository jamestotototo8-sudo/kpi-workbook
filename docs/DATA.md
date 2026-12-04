# Data

Two public files are used. Neither is any company's private data shared with
this project; both are published openly by their owners. Nothing in this
repository claims to show the results of any employer.

The full files are downloaded into `data/raw/` (not committed) by

    python -m kpi_workbook.fetch

which also writes their size and SHA-256 checksum to `data/sample/manifest.json`
and rebuilds the small extracts in `data/sample/` that are committed so the
tests and CI run offline. `python -m kpi_workbook.fetch --offline` rebuilds the
extracts from files already in `data/raw/`.

## 1. UCI Online Retail II

- Source: https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip
  (dataset page: https://archive.ics.uci.edu/dataset/502/online+retail+ii)
- Licence: Creative Commons Attribution 4.0 (CC BY 4.0)
- Citation: Chen, D. (2012). Online Retail II [Dataset]. UCI Machine Learning
  Repository. https://doi.org/10.24432/C5CG6D
- Retrieved: 2026-12-04. SHA-256 of the zip:
  `572e36277c2390fbfde10664750731e0a86f55e33470d91919085f0408e67bfb`
- What it is: every invoice line of a UK-based online giftware retailer from
  2009-12-01 to 2011-12-09 (1,067,371 lines in two year sheets). It includes
  cancellations (invoice numbers starting with `C`), lines without a customer
  ID, zero-price lines and exact duplicate lines.
- Non-product lines: besides goods, the file records postage (`POST`, `DOT`,
  `C2`), discounts (`D`), manual lines and adjustments (`M`, `ADJUST`,
  `ADJUST2`, `S`, `B`), fees (`BANK CHARGES`, `AMAZONFEE`, `CRUK`) and test
  lines (`TEST001`, `TEST002`) as invoice lines with these stock codes. These
  are all the special codes found in both year sheets; `kpi_workbook.line_types`
  maps each to a line type (see docs/HOW_IT_WORKS.md, section 3).
- What it lacks: unit cost and expenses. Gross margin and the cash view are
  therefore reported as "not available" for this data, never estimated.

### Committed extract: `data/sample/online_retail_ii_sample.csv`

All lines of about 1 in 50 invoices, chosen by `crc32(invoice number) % 50 == 0`
(`kpi_workbook.fetch.in_sample`). Whole invoices are kept, so order values are
real; but totals are roughly 2% of the shop's real totals. The extract has
18,969 lines, 1,045 invoices (376 of them cancellations) and 3,967 lines
without a customer ID. Column names and values are copied unchanged, except
that dates are written as `YYYY-MM-DD HH:MM:SS` text.

## 2. US Census Bureau Monthly Retail Trade Survey

- Source: https://www.census.gov/retail/mrts/www/mrtssales92-present.xlsx
  (series page: https://www.census.gov/retail/sales.html)
- Licence: work of the US Government, public domain. Cite as: US Census
  Bureau, Monthly Retail Trade Survey, "Estimates of Monthly Retail and Food
  Services Sales by Kind of Business".
- Retrieved: 2026-12-04. SHA-256:
  `50dc85091a4b0e815acb08956d24fbdd3ba6ea139dd2ad4c8980bdaaa98793ae`
- Used only to test which unusual-month flag rule works on a long seasonal
  series. It is not mixed with the retail invoices.

### Committed extract: `data/sample/census_mrts_nsa.csv`

The not seasonally adjusted block of each year sheet, for the total of retail
and food services and the 13 three-digit NAICS kinds of business: 14 series,
1992-01 to 2026-09, 417 months each, 5,838 rows. Values are millions of US
dollars. `preliminary = 1` marks months the Census labels `(p)`. Suppressed
values (`(S)`) would be left blank; none occur in these series.

## Synthetic fixtures

Files under `tests/fixtures/` are made up by hand to test the arithmetic.
They are labelled as synthetic in their file names and are never used for any
finding.
