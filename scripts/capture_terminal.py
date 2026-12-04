"""Run a command and save its real output as a PNG, rendered by headless Chrome.

    python scripts/capture_terminal.py docs/build_output.png -- kpi-workbook build ...

The image shows exactly what the command printed; nothing is edited.
"""

from __future__ import annotations

import html
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

CHROME_CANDIDATES = [
    os.environ.get("CHROME", ""),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "google-chrome", "chromium", "chromium-browser",
]


def main(argv: list[str]) -> int:
    if "--" not in argv or argv.index("--") != 1:
        print(__doc__)
        return 2
    out_png = Path(argv[0]).resolve()
    command = argv[2:]
    proc = subprocess.run(command, capture_output=True, text=True)
    text = f"$ {shlex.join(command)}\n{proc.stdout}{proc.stderr}"
    lines = text.splitlines()
    width = 48 + 8 * max(len(line) for line in lines)
    height = 48 + 19 * len(lines)
    page = ("<html><body style='margin:0;background:#1e1e1e'>"
            "<pre style='margin:0;padding:20px;color:#e6e6e6;font:13px/19px Menlo,monospace;"
            f"white-space:pre'>{html.escape(text)}</pre></body></html>")
    with tempfile.TemporaryDirectory() as tmp:
        page_path = Path(tmp) / "out.html"
        page_path.write_text(page, encoding="utf-8")
        for chrome in filter(None, CHROME_CANDIDATES):
            try:
                subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                                f"--screenshot={out_png}", f"--window-size={width},{height}",
                                page_path.as_uri()], check=True, capture_output=True)
                print(f"wrote {out_png} (command exit code {proc.returncode})")
                return 0
            except (FileNotFoundError, subprocess.CalledProcessError):
                continue
    print("no Chrome or Chromium found; set CHROME=/path/to/chrome", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
