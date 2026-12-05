"""Save one sheet of a built workbook as a PNG picture, drawn by LibreOffice.

LibreOffice's PNG export draws only the first printed page of a whole
workbook. To picture one sheet, this module:

1. recalculates the built workbook in LibreOffice (reconcile.recalculate), so
   every formula holds the value LibreOffice calculated;
2. writes a copy of that file in which every other sheet is hidden (hidden
   sheets are not printed), the sheet is the active one, and its print area is
   the range to show, fitted to one landscape A3 page. Only the workbook's view
   and print settings are changed in the copy; no cell, formula, number format
   or chart is touched;
3. converts the copy to PNG with LibreOffice headless. The picture is the
   page at 96 pixels per inch: an A3 landscape page is 1588 x 1124 pixels.
   A3 rather than A4 so the Dashboard is not shrunk to unreadable text.

Nothing is drawn or edited by hand: the picture is what LibreOffice prints.
"""

from __future__ import annotations

import re
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from . import reconcile

# The pictures in the README: sheet -> range shown. Dashboard: the KPI table,
# the data-quality block and both charts (anchored at E4 and E22, about 13
# columns wide). Rejected Rows: the header and the first 30 rejected rows.
README_SHOTS = {"Dashboard": "A1:Q50", "Rejected Rows": "A1:G31"}
A3 = "8"  # paperSize code for A3 in the xlsx format (1 is Letter, 9 is A4)

_SHEET_TAG = re.compile(rb"<sheet\b[^>]*/>")
_DEFINED_NAMES = re.compile(rb"<definedNames>.*?</definedNames>|<definedNames/>", re.S)
_RANGE = re.compile(r"^\$?[A-Z]{1,3}\$?\d+:\$?[A-Z]{1,3}\$?\d+$")


def _attr(tag: bytes, name: str) -> str | None:
    m = re.search(rb'\b' + name.encode() + rb'="([^"]*)"', tag)
    return m.group(1).decode() if m else None


def _set_attr(tag: bytes, name: str, value: str) -> bytes:
    """Set attribute `name` on the XML start tag `tag` (add it if missing)."""
    pattern = rb'\b' + re.escape(name.encode()) + rb'="[^"]*"'
    new = name.encode() + b'="' + value.encode() + b'"'
    if re.search(pattern, tag):
        return re.sub(pattern, new, tag, count=1)
    head = re.match(rb"<[\w:]+", tag).group(0)
    return head + b" " + new + tag[len(head):]


def _absolute(cell_range: str) -> str:
    return ":".join("$" + re.sub(r"(\d)", r"$\1", ref.replace("$", ""), count=1)
                    for ref in cell_range.split(":"))


def sheet_files(workbook_xml: bytes, rels_xml: bytes) -> list[tuple[str, str]]:
    """(sheet name, part name inside the zip) for each sheet, in tab order."""
    targets = {}
    for rel in re.findall(rb"<Relationship\b[^>]*/>", rels_xml):
        target = _attr(rel, "Target")
        part = target.lstrip("/") if target.startswith("/") else str(PurePosixPath("xl") / target)
        targets[_attr(rel, "Id")] = part
    names = []
    for tag in _SHEET_TAG.findall(workbook_xml):
        names.append((_attr(tag, "name"), targets[_attr(tag, "r:id")]))
    return names


def isolate_workbook_xml(workbook_xml: bytes, sheet: str, cell_range: str) -> bytes:
    """workbook.xml with only `sheet` visible and active and its print area set."""
    tags = _SHEET_TAG.findall(workbook_xml)
    names = [_attr(t, "name") for t in tags]
    if sheet not in names:
        raise KeyError(f"no sheet named {sheet!r}; the workbook has {names}")
    index = names.index(sheet)
    for tag, name in zip(tags, names):
        state = "visible" if name == sheet else "hidden"
        workbook_xml = workbook_xml.replace(tag, _set_attr(tag, "state", state), 1)
    workbook_xml = re.sub(rb"<workbookView\b[^>]*?/?>",
                          lambda m: _set_attr(_set_attr(m.group(0), "activeTab", str(index)),
                                              "firstSheet", str(index)),
                          workbook_xml, count=1)
    quoted = "'" + sheet.replace("'", "''") + "'"
    names_xml = (f'<definedNames><definedName name="_xlnm.Print_Area" localSheetId="{index}">'
                 f"{quoted}!{_absolute(cell_range)}</definedName></definedNames>").encode()
    if _DEFINED_NAMES.search(workbook_xml):
        return _DEFINED_NAMES.sub(lambda _: names_xml, workbook_xml, count=1)
    return workbook_xml.replace(b"</sheets>", b"</sheets>" + names_xml, 1)


def fit_sheet_xml(sheet_xml: bytes) -> bytes:
    """Sheet XML set to print on one landscape A3 page, as the tab shown."""
    if re.search(rb"<pageSetUpPr\b", sheet_xml):
        sheet_xml = re.sub(rb"<pageSetUpPr\b[^>]*?/?>",
                           lambda m: _set_attr(m.group(0), "fitToPage", "true"), sheet_xml, count=1)
    elif re.search(rb"<sheetPr\b[^>]*/>", sheet_xml):
        sheet_xml = re.sub(rb"<sheetPr\b([^>]*)/>",
                           rb'<sheetPr\1><pageSetUpPr fitToPage="true"/></sheetPr>', sheet_xml, count=1)
    elif re.search(rb"<sheetPr\b", sheet_xml):
        sheet_xml = re.sub(rb"(<sheetPr\b[^>]*>)", rb'\1<pageSetUpPr fitToPage="true"/>',
                           sheet_xml, count=1)
    else:
        sheet_xml = re.sub(rb"(<worksheet\b[^>]*>)", rb'\1<sheetPr><pageSetUpPr fitToPage="true"/></sheetPr>',
                           sheet_xml, count=1)
    settings = {"paperSize": A3, "orientation": "landscape", "fitToWidth": "1",
                "fitToHeight": "1"}
    setup = b"<pageSetup " + " ".join(f'{k}="{v}"' for k, v in settings.items()).encode() + b"/>"

    def page_setup(m):
        tag = m.group(0)
        for name, value in settings.items():
            tag = _set_attr(tag, name, value)
        return tag

    if re.search(rb"<pageSetup\b", sheet_xml):
        sheet_xml = re.sub(rb"<pageSetup\b[^>]*?/?>", page_setup, sheet_xml, count=1)
    else:
        # schema order: pageSetup follows printOptions and pageMargins
        anchor = re.search(rb"<pageMargins\b[^>]*/>|</sheetData>", sheet_xml)
        sheet_xml = sheet_xml[:anchor.end()] + setup + sheet_xml[anchor.end():]
    return re.sub(rb"<sheetView\b[^>]*?/?>",
                  lambda m: _set_attr(m.group(0), "tabSelected", "true"), sheet_xml, count=1)


def isolate_sheet(xlsx: str | Path, out: str | Path, sheet: str, cell_range: str) -> Path:
    """Copy `xlsx` to `out` with only `sheet` printable, over `cell_range`, on one page."""
    if not _RANGE.match(cell_range):
        raise ValueError(f"not a cell range like A1:G31: {cell_range!r}")
    out = Path(out)
    with zipfile.ZipFile(xlsx) as zin:
        workbook_xml = zin.read("xl/workbook.xml")
        files = dict(sheet_files(workbook_xml, zin.read("xl/_rels/workbook.xml.rels")))
        if sheet not in files:
            raise KeyError(f"no sheet named {sheet!r}; the workbook has {list(files)}")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "xl/workbook.xml":
                    data = isolate_workbook_xml(data, sheet, cell_range)
                elif item.filename == files[sheet]:
                    data = fit_sheet_xml(data)
                zout.writestr(item, data)
    return out


def screenshot(recalculated: str | Path, sheet: str, cell_range: str, out_png: str | Path,
               soffice: str | None = None) -> Path:
    """Save `cell_range` of `sheet` in an already recalculated workbook as `out_png`."""
    out_png = Path(out_png)
    with tempfile.TemporaryDirectory(prefix="kpi_shot_") as tmp:
        copy = isolate_sheet(recalculated, Path(tmp) / "sheet.xlsx", sheet, cell_range)
        try:
            png = reconcile.convert(copy, Path(tmp) / "png", "png", ".png", soffice)
        except RuntimeError as err:
            if "no export filter" not in str(err):
                raise
            # Ubuntu/Debian split LibreOffice into packages; the PNG export
            # filter is in libreoffice-draw, not libreoffice-calc.
            raise RuntimeError(f"{err}\nThis LibreOffice cannot export PNG. On Ubuntu "
                               "or Debian install libreoffice-draw as well "
                               "(apt install libreoffice-draw).") from err
        out_png.parent.mkdir(parents=True, exist_ok=True)
        out_png.write_bytes(png.read_bytes())
    return out_png


def screenshots(workbook: str | Path, shots: dict[str, tuple[str, str | Path]],
                soffice: str | None = None) -> list[Path]:
    """Recalculate the built `workbook` once, then save each sheet in `shots`
    (sheet -> (cell range, PNG path))."""
    soffice = soffice or reconcile.find_soffice()
    with tempfile.TemporaryDirectory(prefix="kpi_shot_recalc_") as tmp:
        recalculated = reconcile.recalculate(workbook, tmp, soffice)
        return [screenshot(recalculated, sheet, cell_range, png, soffice)
                for sheet, (cell_range, png) in shots.items()]
