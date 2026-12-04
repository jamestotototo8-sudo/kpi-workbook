# Changelog

All notable changes to this project are listed here.

## [Unreleased]

### Added
- `kpi-workbook reconcile`: recalculates the built workbook in LibreOffice
  (headless) and compares every Monthly and Dashboard KPI cell with the SQL
  result within 0.005, and reports any `#REF!`, `#DIV/0!` or `#VALUE!` cell.
  Exit code 4 on any difference, 5 when LibreOffice is not installed.

## [0.1.0] - 2026-12-04

### Added
- Template, reader with header mappings, row validation with error codes,
  quarantine with row conservation, SQLite KPIs (net revenue, orders, AOV,
  month-over-month growth), workbook with live formulas, `template`,
  `validate` and `build` commands, data fetch script, benchmark and CI.
