import csv

from openpyxl import Workbook

from kpi_workbook import fetch


def test_sampling_keeps_or_drops_whole_invoices():
    # the decision depends only on the invoice number, so all lines of one invoice agree
    assert fetch.in_sample("489434") == fetch.in_sample("489434")
    kept = sum(fetch.in_sample(str(n)) for n in range(100000))
    assert 1600 < kept < 2400  # about 1 in 50


def test_month_labels_including_preliminary_marker():
    assert fetch._parse_month("Jan. 2026") == ("2026-01", False)
    assert fetch._parse_month("May 2026") == ("2026-05", False)
    assert fetch._parse_month("Sep. 2026(p)") == ("2026-09", True)
    assert fetch._parse_month("TOTAL") is None
    assert fetch._parse_month("CY CUM") is None


def test_census_extract_reads_only_the_not_adjusted_block(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "2020"
    ws.append(["Estimates of Monthly Retail ...", None, None, None])
    ws.append(["NAICS  Code", "Kind of Business", "", ""])
    ws.append(["", "", "Jan. 2020", "Feb. 2020", "TOTAL"])
    ws.append(["", "NOT ADJUSTED", "", ""])
    ws.append(["", fetch.CENSUS_TOTAL_LABEL, 100, 90, 190])
    ws.append([441, "Motor vehicle and parts dealers", 20, "(S)", 20])
    ws.append([4411, "Automobile dealers", 15, 14, 29])  # not a 3-digit series
    ws.append(["", "ADJUSTED(2)", "", ""])
    ws.append(["", fetch.CENSUS_TOTAL_LABEL, 999, 999])
    src = tmp_path / "mrts.xlsx"
    wb.save(src)

    out = tmp_path / "out.csv"
    stats = fetch.build_census_extract(src, out)
    rows = list(csv.DictReader(out.open()))
    assert [(r["series"], r["month"], r["sales_musd"]) for r in rows] == [
        ("total", "2020-01", "100"), ("total", "2020-02", "90"),
        ("441", "2020-01", "20"), ("441", "2020-02", ""),  # suppressed value left blank
    ]
    assert stats == {"rows": 4, "series": 2, "first_month": "2020-01",
                     "last_month": "2020-02"}
