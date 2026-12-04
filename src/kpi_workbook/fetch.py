"""Download the two public data files and build the small extracts committed in data/sample/.

Run:  python -m kpi_workbook.fetch            (download, then build extracts)
      python -m kpi_workbook.fetch --offline  (build extracts from files already in data/raw/)

Sources (see docs/DATA.md for licences and citation):
- UCI Online Retail II (dataset 502), CC BY 4.0
- US Census Bureau Monthly Retail Trade Survey, public domain
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import urllib.request
import zipfile
import zlib
from pathlib import Path

UCI_URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
CENSUS_URL = "https://www.census.gov/retail/mrts/www/mrtssales92-present.xlsx"

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data" / "raw"
SAMPLE_DIR = ROOT / "data" / "sample"

# Keep every line of an invoice whose number lands in 1 of every SAMPLE_MODULUS
# buckets of a CRC32 hash. Whole invoices are kept, so order values stay true.
SAMPLE_MODULUS = 50

UCI_HEADERS = ["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate",
               "Price", "Customer ID", "Country"]

# Top-level kinds of business (3-digit NAICS) plus the overall total.
CENSUS_SERIES = {"total", "441", "442", "443", "444", "445", "446", "447", "448",
                 "451", "452", "453", "454", "722"}
CENSUS_TOTAL_LABEL = "Retail and food services sales, total"
_MONTH_RE = re.compile(r"^([A-Z][a-z]{2})\.? (\d{4})(\(p\))?$")
_MONTHS = {m: i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path) -> dict:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "kpi-workbook-fetch/0.1"})
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as out:
        while chunk := resp.read(1 << 20):
            out.write(chunk)
    return {"url": url, "file": dest.name, "bytes": dest.stat().st_size,
            "sha256": sha256_of(dest), "retrieved": dt.date.today().isoformat()}


def in_sample(invoice: object, modulus: int = SAMPLE_MODULUS) -> bool:
    return zlib.crc32(str(invoice).encode("utf-8")) % modulus == 0


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return str(value)


def build_uci_sample(xlsx_path: Path, out_csv: Path,
                     modulus: int = SAMPLE_MODULUS) -> dict:
    """Copy the sampled invoices from both year sheets, unchanged, into one CSV."""
    from openpyxl import load_workbook

    wb = load_workbook(xlsx_path, read_only=True, data_only=True)
    lines_read = lines_kept = 0
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(UCI_HEADERS)
        for ws in wb.worksheets:
            rows = ws.iter_rows(values_only=True)
            header = [str(h) for h in next(rows)]
            if header != UCI_HEADERS:
                raise ValueError(f"{ws.title}: unexpected headers {header}")
            for row in rows:
                if row is None or row[0] is None:
                    continue
                lines_read += 1
                if in_sample(row[0], modulus):
                    lines_kept += 1
                    writer.writerow([_cell_text(v) for v in row])
    wb.close()
    return {"lines_read": lines_read, "lines_kept": lines_kept, "modulus": modulus}


def _parse_month(label: object) -> tuple[str, bool] | None:
    m = _MONTH_RE.match(str(label or "").strip())
    if not m or m.group(1) not in _MONTHS:
        return None
    return f"{m.group(2)}-{_MONTHS[m.group(1)]:02d}", bool(m.group(3))


def _series_code(code: object, label: object) -> str | None:
    if str(label or "").strip() == CENSUS_TOTAL_LABEL:
        return "total"
    text = str(code if code is not None else "").strip()
    return text if text in CENSUS_SERIES else None


def build_census_extract(xlsx_path: Path, out_csv: Path) -> dict:
    """Long-format CSV of the not-seasonally-adjusted monthly sales, one row per series-month."""
    from openpyxl import load_workbook

    wb = load_workbook(xlsx_path, read_only=True, data_only=True)
    records: list[tuple[str, str, str, str, int]] = []
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        months: dict[int, tuple[str, bool]] = {}
        in_nsa = False
        for row in rows:
            if row is None or len(row) < 3:
                continue
            parsed = {i: _parse_month(v) for i, v in enumerate(row)}
            found = {i: p for i, p in parsed.items() if p}
            if found and not months:
                months = found
                continue
            label = str(row[1] or "").strip()
            if label == "NOT ADJUSTED":
                in_nsa = True
                continue
            if label.startswith("ADJUSTED"):
                break  # the seasonally adjusted block follows; not used
            if not in_nsa:
                continue
            code = _series_code(row[0], row[1])
            if code is None:
                continue
            for i, (month, prelim) in months.items():
                value = row[i] if i < len(row) else None
                text = "" if isinstance(value, str) or value is None else str(int(value))
                records.append((code, label, month, text, int(prelim)))
    wb.close()
    records.sort(key=lambda r: (r[0] != "total", r[0], r[2]))
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["series", "kind_of_business", "month", "sales_musd", "preliminary"])
        writer.writerows(records)
    months_total = [r[2] for r in records if r[0] == "total"]
    return {"rows": len(records), "series": len({r[0] for r in records}),
            "first_month": min(months_total), "last_month": max(months_total)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--offline", action="store_true",
                        help="skip downloading; use files already in data/raw/")
    args = parser.parse_args(argv)

    manifest_path = SAMPLE_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    uci_zip = RAW_DIR / "online_retail_ii.zip"
    census_xlsx = RAW_DIR / "mrtssales92-present.xlsx"
    if not args.offline:
        manifest["uci_online_retail_ii"] = download(UCI_URL, uci_zip)
        manifest["census_mrts"] = download(CENSUS_URL, census_xlsx)

    with zipfile.ZipFile(uci_zip) as zf:
        zf.extract("online_retail_II.xlsx", RAW_DIR)
    uci_stats = build_uci_sample(RAW_DIR / "online_retail_II.xlsx",
                                 SAMPLE_DIR / "online_retail_ii_sample.csv")
    census_stats = build_census_extract(census_xlsx, SAMPLE_DIR / "census_mrts_nsa.csv")
    manifest.setdefault("uci_online_retail_ii", {})["sample"] = uci_stats
    manifest.setdefault("census_mrts", {})["extract"] = census_stats
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
