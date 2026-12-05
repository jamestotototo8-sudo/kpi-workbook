"""The release path: scripts/release_notes.py and the two workflows.

The release notes tests use a small hand-written CHANGELOG in a temporary
folder, so the expected text can be read off the fixture line by line.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

from kpi_workbook import __version__

ROOT = Path(__file__).resolve().parents[1]

spec = importlib.util.spec_from_file_location("release_notes", ROOT / "scripts" / "release_notes.py")
release_notes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release_notes)

SMALL_CHANGELOG = """# Changelog

## [Unreleased]

## [2.0.0] - 2027-01-02

### Added
- Two.

## [1.0.0] - 2026-12-04

### Fixed
- One.
"""


def fake_repo(tmp_path: Path, pyproject_version: str, init_version: str) -> Path:
    (tmp_path / "src" / "kpi_workbook").mkdir(parents=True)
    (tmp_path / "CHANGELOG.md").write_text(SMALL_CHANGELOG)
    (tmp_path / "pyproject.toml").write_text(f'[project]\nname = "x"\nversion = "{pyproject_version}"\n')
    (tmp_path / "src" / "kpi_workbook" / "__init__.py").write_text(f'__version__ = "{init_version}"\n')
    return tmp_path


def test_section_stops_at_the_next_version_heading():
    assert release_notes.section(SMALL_CHANGELOG, "2.0.0") == "### Added\n- Two.\n"
    assert release_notes.section(SMALL_CHANGELOG, "1.0.0") == "### Fixed\n- One.\n"
    assert release_notes.section(SMALL_CHANGELOG, "3.0.0") is None


def test_tag_with_v_prints_that_entry(tmp_path, capsys):
    root = fake_repo(tmp_path, "1.0.0", "1.0.0")
    assert release_notes.main(["v1.0.0", "--check"], root=root) == 0
    assert capsys.readouterr().out == "### Fixed\n- One.\n"


def test_check_fails_when_a_file_carries_another_version(tmp_path, capsys):
    root = fake_repo(tmp_path, "1.0.0", "0.9.0")
    assert release_notes.main(["v1.0.0", "--check"], root=root) == 1
    err = capsys.readouterr().err
    assert "__init__.py says 0.9.0, the tag says 1.0.0" in err
    assert "pyproject.toml" not in err


def test_missing_changelog_entry_exits_2(tmp_path, capsys):
    root = fake_repo(tmp_path, "3.0.0", "3.0.0")
    assert release_notes.main(["3.0.0", "--check"], root=root) == 2
    assert "no '## [3.0.0]' heading" in capsys.readouterr().err


def test_this_repository_is_at_1_0_0_and_has_its_release_notes(capsys):
    assert __version__ == "1.0.0"
    assert release_notes.code_versions() == {"pyproject.toml": "1.0.0", "__init__.py": "1.0.0"}
    assert release_notes.main(["v1.0.0", "--check"]) == 0
    notes = capsys.readouterr().out
    assert notes.startswith("Version 1.0.0")
    # no heading of the next (older) version leaks in
    assert not re.search(r"^## ", notes, flags=re.M)
    assert "0.2.0]" not in notes


WORKFLOWS = ROOT / ".github" / "workflows"


def test_release_workflow_runs_only_on_version_tags():
    text = (WORKFLOWS / "release.yml").read_text()
    on_block = text.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
    assert re.search(r"^\s+tags:\s*\n\s+- \"v\*\.\*\.\*\"", on_block, flags=re.M)
    assert "pull_request" not in on_block and "branches" not in on_block
    assert "contents: write" in text


@pytest.mark.parametrize("step", [
    'scripts/release_notes.py "$GITHUB_REF_NAME" --check',
    "python -m build",
    "python -m venv /tmp/clean",
    "/tmp/clean/bin/pip install dist/*.whl",
    'test "$printed" = "kpi-workbook ${GITHUB_REF_NAME#v}"',
    "/tmp/clean/bin/kpi-workbook build data/sample/online_retail_ii_sample.csv --mapping uci",
    "gh release create \"$GITHUB_REF_NAME\" dist/*.whl dist/*.tar.gz release/*.xlsx",
    "--notes-file release_notes.md",
])
def test_release_workflow_builds_checks_and_attaches(step):
    assert step in (WORKFLOWS / "release.yml").read_text()


def test_ci_runs_on_push_and_pull_request_and_installs_the_wheel():
    text = (WORKFLOWS / "ci.yml").read_text()
    on_block = text.split("\non:\n", 1)[1].split("\njobs:", 1)[0]
    assert re.search(r"^\s+push:", on_block, flags=re.M)
    assert re.search(r"^\s+pull_request:", on_block, flags=re.M)
    wheel_job = text.split("\n  wheel:\n", 1)[1]
    for step in ("python -m build --wheel", "/tmp/clean/bin/pip install dist/*.whl",
                 'test "$printed" = "kpi-workbook $version"'):
        assert step in wheel_job
