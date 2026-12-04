# Changelog

All notable changes to this project are listed here.

## [Unreleased]

### Added
- `kpi-workbook reconcile`: recalculates the built workbook in LibreOffice
  (headless) and compares every Monthly and Dashboard KPI cell with the SQL
  result within 0.005, and reports any `#REF!`, `#DIV/0!` or `#VALUE!` cell.
  Exit code 4 on any difference, 5 when LibreOffice is not installed.
- Line types: each line is classed as product, postage, discount, adjustment,
  fee or test from its product_id (UCI codes `POST`, `DOT`, `C2`, `D`, `M`,
  `ADJUST`, `S`, `BANK CHARGES`, `AMAZONFEE`, `CRUK`, `TEST001` and others).
  Monthly and Dashboard show product revenue, postage, discounts and
  adjustments separately; a new Line Types sheet states each type's codes and
  why it is in or out of revenue.
- Cancellations without a matching sale: each product line with a negative
  quantity is matched, unit by unit, against earlier sales of the same product
  to the same customer. A new Unmatched Cancellations sheet lists unmatched,
  partly matched and no-customer lines; the Dashboard, `validate` and `build`
  show the counts and the value without a matching sale (UCI extract: 317 of
  339 unmatched, -6,642.62).

### Changed
- Net revenue no longer includes fees or test lines, and gross sales, returns,
  orders and AOV count product lines only. On the UCI extract net revenue is
  420,442.17 (was 420,300.15), orders 770 (was 782), AOV 550.74 (was 557.92).
- The Monthly and Dashboard columns moved to make room for the new KPIs; the
  Clean Data sheet has a new `line_type` column.

## [0.1.0] - 2026-12-04

### Added
- Template, reader with header mappings, row validation with error codes,
  quarantine with row conservation, SQLite KPIs (net revenue, orders, AOV,
  month-over-month growth), workbook with live formulas, `template`,
  `validate` and `build` commands, data fetch script, benchmark and CI.
