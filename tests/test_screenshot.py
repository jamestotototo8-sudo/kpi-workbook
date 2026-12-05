"""Sheet pictures: the copy LibreOffice prints shows one sheet over one range.

The XML tests need no LibreOffice. The last tests draw real PNGs and are
skipped without LibreOffice, unless REQUIRE_LIBREOFFICE=1 (set in CI).
"""

import struct
import sys
import zipfile
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from kpi_workbook import screenshot
from kpi_workbook.cli import main
from test_reconcile import soffice_or_skip

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "synthetic_bad_rows.csv"


def small_book(path):
    """Three sheets; B1 of 'Rejected Rows' is a formula over Dashboard."""
    wb = Workbook()
    wb.active.title = "Summary"
    wb["Summary"]["A1"] = "summary"
    wb["Summary"].print_area = "A1:B2"
    dash = wb.create_sheet("Dashboard")
    dash["A1"], dash["B1"] = "Net revenue", 120.5
    rejected = wb.create_sheet("Rejected Rows")
    rejected["A1"], rejected["B1"] = "copy", "=Dashboard!B1"
    wb.save(path)
    return path


def png_size(path):
    data = Path(path).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", data[16:24])  # width, height from the IHDR chunk


# ---- the copy's XML, no LibreOffice ----------------------------------------

def test_sheet_files_follow_tab_order(tmp_path):
    path = small_book(tmp_path / "b.xlsx")
    with zipfile.ZipFile(path) as z:
        files = screenshot.sheet_files(z.read("xl/workbook.xml"),
                                       z.read("xl/_rels/workbook.xml.rels"))
    assert [name for name, _ in files] == ["Summary", "Dashboard", "Rejected Rows"]
    assert all(part.startswith("xl/worksheets/sheet") for _, part in files)


def test_isolated_copy_shows_one_sheet_over_its_range(tmp_path):
    path = small_book(tmp_path / "b.xlsx")
    copy = screenshot.isolate_sheet(path, tmp_path / "copy.xlsx", "Rejected Rows", "A1:G31")
    wb = load_workbook(copy)
    assert [ws.sheet_state for ws in wb] == ["hidden", "hidden", "visible"]
    assert wb.active.title == "Rejected Rows"
    ws = wb["Rejected Rows"]
    assert ws.print_area == "'Rejected Rows'!$A$1:$G$31"
    assert not wb["Summary"].print_area  # the old print area is gone
    assert ws.page_setup.paperSize == 8 and ws.page_setup.orientation == "landscape"
    assert ws.page_setup.fitToWidth == 1 and ws.page_setup.fitToHeight == 1
    assert ws.sheet_properties.pageSetUpPr.fitToPage is True
    assert ws.sheet_view.tabSelected is True


def test_isolated_copy_keeps_every_cell(tmp_path):
    path = small_book(tmp_path / "b.xlsx")
    copy = screenshot.isolate_sheet(path, tmp_path / "copy.xlsx", "Dashboard", "A1:Q50")
    before, after = load_workbook(path), load_workbook(copy)
    for name in before.sheetnames:
        assert ([[c.value for c in row] for row in before[name].iter_rows()]
                == [[c.value for c in row] for row in after[name].iter_rows()])
    assert after["Rejected Rows"]["B1"].value == "=Dashboard!B1"
    # only workbook.xml and the shown sheet's XML differ
    with zipfile.ZipFile(path) as a, zipfile.ZipFile(copy) as b:
        changed = [n for n in a.namelist() if a.read(n) != b.read(n)]
        assert sorted(changed) == ["xl/workbook.xml", "xl/worksheets/sheet2.xml"]
        assert sorted(a.namelist()) == sorted(b.namelist())


def test_unknown_sheet_and_bad_range_are_refused(tmp_path):
    path = small_book(tmp_path / "b.xlsx")
    with pytest.raises(KeyError, match="Monthly"):
        screenshot.isolate_sheet(path, tmp_path / "c.xlsx", "Monthly", "A1:B2")
    with pytest.raises(ValueError, match="cell range"):
        screenshot.isolate_sheet(path, tmp_path / "c.xlsx", "Dashboard", "Dashboard!A1")


def test_fit_sheet_xml_adds_missing_page_settings():
    bare = (b'<worksheet xmlns="x"><sheetViews><sheetView workbookViewId="0"/></sheetViews>'
            b'<sheetData/><pageMargins left="0.7"/></worksheet>')
    out = screenshot.fit_sheet_xml(bare)
    assert b'<sheetPr><pageSetUpPr fitToPage="true"/></sheetPr>' in out
    assert (b'<pageMargins left="0.7"/><pageSetup paperSize="8" orientation="landscape" '
            b'fitToWidth="1" fitToHeight="1"/>') in out
    assert b'<sheetView tabSelected="true" workbookViewId="0"/>' in out


def test_fit_sheet_xml_overwrites_libreoffice_settings():
    lo = (b'<worksheet><sheetPr filterMode="false"><pageSetUpPr fitToPage="false"/></sheetPr>'
          b'<sheetViews><sheetView tabSelected="false"/></sheetViews><sheetData/>'
          b'<pageSetup paperSize="1" scale="100" fitToWidth="1" fitToHeight="1" '
          b'orientation="portrait"/></worksheet>')
    out = screenshot.fit_sheet_xml(lo)
    assert b'<pageSetUpPr fitToPage="true"/>' in out
    assert b'<sheetView tabSelected="true"/>' in out
    assert (b'<pageSetup paperSize="8" scale="100" fitToWidth="1" fitToHeight="1" '
            b'orientation="landscape"/>') in out


def test_readme_shots_name_real_sheets(tmp_path):
    out = tmp_path / "b.xlsx"
    main(["build", str(FIXTURE), "-o", str(out), "--max-messages", "0"])
    names = load_workbook(out, read_only=True).sheetnames
    assert set(screenshot.README_SHOTS) <= set(names)


def test_missing_png_filter_says_what_to_install(tmp_path, monkeypatch):
    """The message LibreOffice gave on Ubuntu with only libreoffice-calc."""
    def no_filter(*args, **kwargs):
        raise RuntimeError("LibreOffice could not convert sheet.xlsx (exit 1): "
                           "Error: no export filter for sheet.png found, aborting.")
    monkeypatch.setattr(screenshot.reconcile, "convert", no_filter)
    path = small_book(tmp_path / "b.xlsx")
    with pytest.raises(RuntimeError, match="install libreoffice-draw"):
        screenshot.screenshot(path, "Dashboard", "A1:B2", tmp_path / "d.png", soffice="x")


def test_other_conversion_errors_pass_through(tmp_path, monkeypatch):
    def timeout(*args, **kwargs):
        raise RuntimeError("LibreOffice could not convert sheet.xlsx (exit 81): crash")
    monkeypatch.setattr(screenshot.reconcile, "convert", timeout)
    path = small_book(tmp_path / "b.xlsx")
    with pytest.raises(RuntimeError) as err:
        screenshot.screenshot(path, "Dashboard", "A1:B2", tmp_path / "d.png", soffice="x")
    assert "libreoffice-draw" not in str(err.value)


# ---- real pictures, LibreOffice needed -------------------------------------

def test_pictures_of_a_built_workbook(tmp_path):
    soffice = soffice_or_skip()
    built = tmp_path / "b.xlsx"
    main(["build", str(FIXTURE), "-o", str(built), "--max-messages", "0"])
    pngs = screenshot.screenshots(built, {
        "Dashboard": ("A1:Q50", tmp_path / "png" / "dashboard.png"),
        "Rejected Rows": ("A1:G31", tmp_path / "png" / "rejected_rows.png")}, soffice)
    assert [p.name for p in pngs] == ["dashboard.png", "rejected_rows.png"]
    for png in pngs:
        # one A3 landscape page at 96 pixels per inch (420 x 297 mm)
        assert png_size(png) == (1588, 1124)
    assert pngs[0].read_bytes() != pngs[1].read_bytes()


def test_script_writes_both_readme_pictures(tmp_path):
    soffice_or_skip()
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import screenshot_sheets
    finally:
        sys.path.pop(0)
    assert screenshot_sheets.main(["--out-dir", str(tmp_path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["dashboard.png", "rejected_rows.png"]
