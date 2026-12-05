"""Print one version's CHANGELOG entry, for the body of a GitHub release.

    python scripts/release_notes.py 1.0.0             # the 1.0.0 entry
    python scripts/release_notes.py v1.0.0 --check    # also check the tag

A leading `v` is dropped, so the git tag can be passed as it is. With
`--check` the script also fails (exit 1) unless pyproject.toml and
src/kpi_workbook/__init__.py both carry that version, so a tag that does not
match the code cannot produce a release. Exit 2 when the CHANGELOG has no
heading for the version.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADING = re.compile(r"^## \[([^\]]+)\](?: - (\d{4}-\d{2}-\d{2}))?\s*$", re.M)


def normalise(tag: str) -> str:
    return tag[1:] if tag.startswith("v") else tag


def section(changelog: str, version: str) -> str | None:
    """Text under `## [version] - date`, up to the next `## ` heading."""
    found = list(HEADING.finditer(changelog))
    for i, m in enumerate(found):
        if m.group(1) == version:
            end = found[i + 1].start() if i + 1 < len(found) else len(changelog)
            return changelog[m.end():end].strip() + "\n"
    return None


def code_versions(root: Path = ROOT) -> dict[str, str | None]:
    """The version written in pyproject.toml and in the package."""
    pyproject = (root / "pyproject.toml").read_text()
    init = (root / "src" / "kpi_workbook" / "__init__.py").read_text()
    p = re.search(r'^version = "([^"]+)"$', pyproject, flags=re.M)
    i = re.search(r'^__version__ = "([^"]+)"$', init, flags=re.M)
    return {"pyproject.toml": p and p.group(1), "__init__.py": i and i.group(1)}


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("version", help="version or tag, for example 1.0.0 or v1.0.0")
    p.add_argument("--check", action="store_true",
                   help="fail unless pyproject.toml and the package carry this version")
    args = p.parse_args(argv)
    version = normalise(args.version)

    if args.check:
        wrong = {f: v for f, v in code_versions(root).items() if v != version}
        if wrong:
            for f, v in wrong.items():
                print(f"{f} says {v}, the tag says {version}", file=sys.stderr)
            return 1

    body = section((root / "CHANGELOG.md").read_text(), version)
    if body is None:
        print(f"CHANGELOG.md has no '## [{version}]' heading", file=sys.stderr)
        return 2
    sys.stdout.write(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
