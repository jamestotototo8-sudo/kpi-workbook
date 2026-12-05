"""CHANGELOG.md lists every merged change under a version heading.

The 0.2.0 entry was written by hand from pull requests #21 to #38 (roadmap
items 1 to 18). The tests check the shape of the file, that the newest
version is the one the package reports, and that every one of those pull
requests is named. When the full git history is present (not in a shallow
CI checkout) they also read the merge commits, so a pull request merged
later without a CHANGELOG line fails here.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from kpi_workbook import __version__
from kpi_workbook.cli import main

ROOT = Path(__file__).resolve().parents[1]
CHANGELOG = (ROOT / "CHANGELOG.md").read_text()
README = (ROOT / "README.md").read_text()

HEADING = re.compile(r"^## \[(Unreleased|\d+\.\d+\.\d+)\](?: - (\d{4}-\d{2}-\d{2}))?$", re.M)
PR_REF = re.compile(r"#(\d+)")


def sections() -> list[tuple[str, str | None, str]]:
    """(version, date, body) for each `## [...]` heading, in file order."""
    found = list(HEADING.finditer(CHANGELOG))
    out = []
    for i, m in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(CHANGELOG)
        out.append((m.group(1), m.group(2), CHANGELOG[m.end():end]))
    return out


def released() -> list[tuple[str, str, str]]:
    return [(v, d, b) for v, d, b in sections() if v != "Unreleased"]


def as_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(x) for x in version.split("."))


def section_body(version: str) -> str:
    for v, _, body in sections():
        if v == version:
            return body
    raise AssertionError(f"no ## [{version}] heading")


def test_every_level_two_heading_is_a_version():
    level_two = re.findall(r"^## .*$", CHANGELOG, flags=re.M)
    assert len(level_two) == len(sections()), level_two


def test_unreleased_first_then_versions_newest_first_down_to_0_1_0():
    names = [v for v, _, _ in sections()]
    assert names[0] == "Unreleased"
    versions = [as_tuple(v) for v in names[1:]]
    assert versions == sorted(versions, reverse=True)
    assert len(set(versions)) == len(versions)
    assert names[-1] == "0.1.0"


def test_every_release_has_a_date_and_unreleased_has_none():
    for version, date, _ in sections():
        if version == "Unreleased":
            assert date is None
        else:
            assert date is not None, version


def test_newest_release_is_the_package_version():
    assert released()[0][0] == __version__
    pyproject = (ROOT / "pyproject.toml").read_text()
    assert re.search(r'^version = "(.+)"$', pyproject, flags=re.M).group(1) == __version__


def test_version_flag_prints_the_package_version(capsys):
    with pytest.raises(SystemExit) as stop:
        main(["--version"])
    assert stop.value.code == 0
    assert capsys.readouterr().out.strip() == f"kpi-workbook {__version__}"


def test_each_release_uses_each_subsection_once():
    allowed = {"Added", "Changed", "Fixed", "Removed"}
    for version, _, body in released():
        subs = re.findall(r"^### (.+)$", body, flags=re.M)
        assert subs, version
        assert set(subs) <= allowed, (version, subs)
        assert len(subs) == len(set(subs)), (version, subs)


def test_0_2_0_names_every_pull_request_from_21_to_38():
    body = section_body("0.2.0")
    entries = re.findall(r"^- .*?(?=^- |^### |\Z)", body, flags=re.M | re.S)
    named: set[int] = set()
    for entry in entries:
        tail = re.search(r"\(([#\d, ]+)\)\s*$", entry)
        if tail:
            named |= {int(n) for n in PR_REF.findall(tail.group(1))}
    assert named == set(range(21, 39))


def merged_pull_requests() -> list[int] | None:
    """PR numbers of merge commits after 0.1.0, or None without full history."""
    try:
        shallow = subprocess.run(
            ["git", "rev-parse", "--is-shallow-repository"],
            cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout.strip()
        if shallow != "false":
            return None
        log = subprocess.run(
            ["git", "log", "--merges", "--format=%s"],
            cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return [int(n) for n in re.findall(r"^Merge pull request #(\d+)", log, flags=re.M)]


def test_every_merged_pull_request_is_under_a_version_heading():
    merged = merged_pull_requests()
    if merged is None:
        pytest.skip("no full git history here (shallow clone or no git)")
    # #21 is the first pull request after 0.1.0; everything before it was the
    # 0.1.0 foundation, committed directly. A pull request merged after the
    # newest release is named under [Unreleased] until the next release.
    after_0_1_0 = {n for n in merged if n >= 21}
    named = {int(n) for _, _, body in sections() for n in PR_REF.findall(body)}
    assert after_0_1_0 <= named, sorted(after_0_1_0 - named)


def test_readme_has_what_i_learned_and_next_steps_before_the_disclosure():
    heads = re.findall(r"^## (.+)$", README, flags=re.M)
    assert "What I learned" in heads and "Next steps" in heads
    assert heads.index("What I learned") < heads.index("Next steps") < heads.index("How this was built")
    built = README.split("## How this was built", 1)[1].split("\n## ", 1)[0]
    assert "Kishore Balaji" in built and "AI-assisted coding tools" in built
    assert "reviewed, ran and can" in built


def test_next_steps_are_not_empty_and_point_at_the_release():
    steps = README.split("## Next steps", 1)[1].split("\n## ", 1)[0]
    bullets = re.findall(r"^- ", steps, flags=re.M)
    assert len(bullets) >= 3
    assert "1.0.0" in steps
