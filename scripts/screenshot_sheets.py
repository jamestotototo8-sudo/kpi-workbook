"""Build the workbook from the UCI extract and save the Dashboard and Rejected
Rows sheets as PNG pictures, drawn by LibreOffice after recalculation.

    python scripts/screenshot_sheets.py                  # writes docs/dashboard.png
                                                         # and docs/rejected_rows.png
    python scripts/screenshot_sheets.py --workbook out/uci_sample_kpis.xlsx --out-dir out/png
                                                         # pictures of an already built file

Needs LibreOffice (set KPI_WORKBOOK_SOFFICE if soffice is not on the PATH).
What each picture shows is set in kpi_workbook.screenshot.README_SHOTS.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from kpi_workbook.cli import main as cli_main
from kpi_workbook.screenshot import README_SHOTS, screenshots

ROOT = Path(__file__).resolve().parent.parent
UCI_EXTRACT = ROOT / "data" / "sample" / "online_retail_ii_sample.csv"
FILE_NAMES = {"Dashboard": "dashboard.png", "Rejected Rows": "rejected_rows.png"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workbook", help="a built workbook; default: build the UCI extract")
    parser.add_argument("--out-dir", default=str(ROOT / "docs"), help="default: docs/")
    args = parser.parse_args(argv)

    out_dir = Path(args.out_dir)
    shots = {sheet: (cell_range, out_dir / FILE_NAMES[sheet])
             for sheet, cell_range in README_SHOTS.items()}
    with tempfile.TemporaryDirectory(prefix="kpi_shots_") as tmp:
        workbook = args.workbook
        if workbook is None:
            workbook = str(Path(tmp) / "uci_sample_kpis.xlsx")
            code = cli_main(["build", str(UCI_EXTRACT), "--mapping", "uci", "-o", workbook,
                             "--max-messages", "0"])
            if code not in (0, 3):  # 3: some rows were rejected, which is expected
                return code
        for png in screenshots(workbook, shots):
            print(f"wrote {png}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
