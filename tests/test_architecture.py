"""The README architecture diagram and module table must match src/.

Each test lists the modules from the files on disk, so a new module that is
not drawn and described fails here instead of drifting out of the docs.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "kpi_workbook"
README = (ROOT / "README.md").read_text()
DESIGN = (ROOT / "docs" / "DESIGN.md").read_text()

REPO = "jamestotototo8-sudo/kpi-workbook"


def source_modules() -> set[str]:
    """Every .py file in the package except the package marker __init__.py."""
    return {p.name for p in PACKAGE.glob("*.py") if p.name != "__init__.py"}


def mermaid_block() -> str:
    blocks = re.findall(r"```mermaid\n(.*?)```", README, flags=re.S)
    assert len(blocks) == 1, "the README should have exactly one mermaid diagram"
    return blocks[0]


def table_modules() -> list[str]:
    section = README.split("| module | one job |", 1)[1].split("\n\n", 1)[0]
    return re.findall(r"^\| `([\w.]+\.py)` \|", section, flags=re.M)


def test_package_has_the_modules_this_test_was_written_against():
    # A floor, not the full list: removing one of these would be a real change.
    assert {"reconcile.py", "flags.py", "rule_eval.py", "expenses.py",
            "kpi_sql.py", "cli.py", "__main__.py"} <= source_modules()


def test_every_module_is_in_the_diagram():
    drawn = set(re.findall(r"\b([\w]+\.py)\b", mermaid_block()))
    assert source_modules() - drawn == set()
    assert drawn - source_modules() == set(), "diagram names a module that does not exist"


def test_every_module_is_in_the_table_once():
    rows = table_modules()
    assert sorted(rows) == sorted(set(rows)), "a module is listed twice"
    assert set(rows) == source_modules()


def test_cash_path_is_drawn():
    # Cash has no module of its own: expenses.py feeds the cash views in
    # kpi_sql.py, which feed the workbook and are checked by reconcile.py.
    diagram = mermaid_block()
    assert "E --> CASH" in diagram
    assert "CASH --> W" in diagram
    assert "CASH --> RC" in diagram
    for view in ("monthly_cash", "totals_cash"):
        assert view in diagram
        assert f"CREATE VIEW {view} AS" in (PACKAGE / "kpi_sql.py").read_text()


def test_flag_rules_feed_the_workbook_and_the_evaluation():
    diagram = mermaid_block()
    assert "FL --> W" in diagram
    assert "FL --> RE" in diagram


def test_cli_commands_in_diagram_exist():
    cli = (PACKAGE / "cli.py").read_text()
    node = re.search(r"CLI\[cli\.py<br/>(.*?)\]", mermaid_block()).group(1)
    commands = [c.strip() for c in re.split(r"<br/>|/", node) if c.strip()]
    assert commands == ["template", "validate", "build", "reconcile", "evaluate-rules"]
    for command in commands:
        assert f'"{command}"' in cli


def test_design_lists_every_module():
    section = DESIGN.split("## Modules", 1)[1].split("\n## ", 1)[0]
    listed = set(re.findall(r"^- ([\w]+):", section, flags=re.M))
    assert {m.removesuffix(".py") for m in source_modules()} <= listed


def test_readme_has_the_ci_badge():
    badge = (f"[![CI](https://github.com/{REPO}/actions/workflows/ci.yml/badge.svg)]"
             f"(https://github.com/{REPO}/actions/workflows/ci.yml)")
    assert README.splitlines()[2] == badge
    assert (ROOT / ".github" / "workflows" / "ci.yml").exists()


def test_ci_runs_on_push_and_pull_request():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    on = ci.split("\non:", 1)[1].split("\njobs:", 1)[0]
    assert re.search(r"^\s+push:", on, flags=re.M)
    assert re.search(r"^\s+pull_request:", on, flags=re.M)
