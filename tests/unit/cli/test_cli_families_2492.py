"""#2492: the two existing cli.py files are command families; the rest are stated.

Static registry and index checks, plus help invocations that load only the
two new families; no network.
"""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from worldenergydata.cli.registry import COMMAND_FAMILIES, INFO_ROW_ORDER

_INDEX = Path(__file__).resolve().parents[3] / "MODULE_INDEX.md"
NEW = {
    "vessel-hull-models": ("validate", "visualize", "list", "stats", "compare"),
    "well-dashboard": ("run", "analyze", "export", "field"),
}
LIBRARY_ONLY = (
    "pipeline_safety",
    "subsea",
    "vessel_fleet",
    "brazil_anp",
    "ukcs",
    "eia_us",
)


def _families_section() -> str:
    text = _INDEX.read_text(encoding="utf-8")
    start = text.index("## Command-Line Families")
    return text[start : text.index("\n## ", start + 1)]


@pytest.mark.parametrize("name", sorted(NEW))
def test_family_is_registered_and_in_info(name):
    assert name in COMMAND_FAMILIES
    assert name in INFO_ROW_ORDER


@pytest.mark.parametrize("name, commands", sorted(NEW.items()))
def test_family_help_lists_its_commands(name, commands):
    from worldenergydata.cli.main import app

    result = CliRunner().invoke(app, [name, "--help"])
    assert result.exit_code == 0, result.output
    assert all(command in result.output for command in commands)


def test_dashboard_subcommand_help_reaches_the_click_group():
    from worldenergydata.cli.main import app

    result = CliRunner().invoke(app, ["well-dashboard", "export", "--help"])
    assert result.exit_code == 0, result.output
    assert "--output" in result.output


def test_dashboard_unknown_subcommand_is_a_usage_error():
    from worldenergydata.cli.main import app

    result = CliRunner().invoke(app, ["well-dashboard", "bogus"])
    assert result.exit_code == 2
    assert "No such command 'bogus'" in result.output


@pytest.mark.parametrize("module", LIBRARY_ONLY)
def test_index_states_each_library_only_module(module):
    rows = [
        line
        for line in _families_section().splitlines()
        if line.startswith(f"| `{module}` |")
    ]
    assert len(rows) == 1 and "library-only:" in rows[0]


def test_index_states_eia_and_eia_us_relation():
    section = _families_section()
    assert "### `eia` and `eia_us`" in section
    assert "EIABulkClient" in section and "owner decision" in section
