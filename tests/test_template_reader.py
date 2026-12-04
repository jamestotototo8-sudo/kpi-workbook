from openpyxl import Workbook, load_workbook

from kpi_workbook.reader import read_sheet
from kpi_workbook.template import (EXPENSE_COLUMN_NAMES, REQUIRED_EXPENSE_COLUMNS,
                                   REQUIRED_SALES_COLUMNS, SALES_COLUMN_NAMES,
                                   UCI_ONLINE_RETAIL_MAPPING, map_headers,
                                   write_blank_template)


def test_blank_template_has_every_column_and_a_help_sheet(tmp_path):
    path = write_blank_template(tmp_path / "t.xlsx")
    wb = load_workbook(path)
    assert wb.sheetnames == ["Sales", "Expenses", "Columns"]
    assert [c.value for c in wb["Sales"][1]] == list(SALES_COLUMN_NAMES)
    assert [c.value for c in wb["Expenses"][1]] == ["date", "category", "amount",
                                                     "description"]
    n = len(SALES_COLUMN_NAMES)
    help_rows = list(wb["Columns"].iter_rows(min_row=2, values_only=True))
    sales_rows, expense_rows = help_rows[:n], help_rows[n + 2:]
    assert [r[0] for r in sales_rows] == list(SALES_COLUMN_NAMES)
    assert {r[0] for r in sales_rows if r[1] == "yes"} == set(REQUIRED_SALES_COLUMNS)
    assert help_rows[n + 1][0].startswith("Expenses sheet (optional")
    assert [r[0] for r in expense_rows] == list(EXPENSE_COLUMN_NAMES)
    assert {r[0] for r in expense_rows if r[1] == "yes"} == set(REQUIRED_EXPENSE_COLUMNS)


def test_headers_match_ignoring_case_spaces_and_extra_columns():
    cols = map_headers([" Order_ID", "junk", "QUANTITY"], {"order_id": "order_id",
                                                            "quantity": "quantity"})
    assert cols == {0: "order_id", 2: "quantity"}


def test_uci_mapping_covers_all_required_columns():
    assert set(REQUIRED_SALES_COLUMNS) <= set(UCI_ONLINE_RETAIL_MAPPING.values())


def test_csv_and_xlsx_give_the_same_rows_and_row_numbers(tmp_path):
    rows = [["order_id", "order_date", "quantity"], ["A1", "2024-01-05", "3"],
            ["", "", ""], ["A2", "2024-01-06", "-1"]]
    csv_path = tmp_path / "s.csv"
    csv_path.write_text("\n".join(",".join(r) for r in rows) + "\n", encoding="utf-8")
    wb = Workbook()
    for r in rows:
        wb.active.append([v if v != "" else None for v in r])
    xlsx_path = tmp_path / "s.xlsx"
    wb.save(xlsx_path)

    from_csv = read_sheet(csv_path)
    from_xlsx = read_sheet(xlsx_path)
    # the blank spreadsheet row 3 is skipped, so the next row keeps number 4
    assert [n for n, _ in from_csv.rows] == [2, 4]
    assert [n for n, _ in from_xlsx.rows] == [2, 4]
    assert from_csv.rows[1][1] == {"order_id": "A2", "order_date": "2024-01-06",
                                   "quantity": "-1"}
