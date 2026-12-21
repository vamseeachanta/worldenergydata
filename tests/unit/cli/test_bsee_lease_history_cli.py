"""`worldenergydata bsee lease-history` on the committed BOEM fixtures (#1927)."""

import json
from pathlib import Path

from rich.console import Console
from typer.testing import CliRunner

from worldenergydata.cli.commands import bsee as bsee_commands
from worldenergydata.cli.commands.bsee import app

FIXTURES = Path(__file__).resolve().parents[3] / "tests/fixtures/bsee/boem_raw"


def test_block_table(monkeypatch):
    # The command module keeps one Console, sized when the module is first
    # imported; a COLUMNS value set later does not reach it. Give it its width.
    monkeypatch.setattr(bsee_commands, "console", Console(width=200))
    result = CliRunner().invoke(
        app, ["lease-history", "WR", "53", "--source", str(FIXTURES)]
    )
    assert result.exit_code == 0, result.output
    assert "G28148" in result.output
    assert "Hunt Oil Company" in result.output


def test_lease_json_output(tmp_path):
    out = tmp_path / "g37022.json"
    result = CliRunner().invoke(
        app, ["lease-history", "G37022", "-s", str(FIXTURES), "-o", str(out)]
    )
    assert result.exit_code == 0, result.output
    rows = json.loads(out.read_text())
    assert [r["event"] for r in rows] == ["operator_designation", "segregation"]
    assert rows[1]["source_file"] == "SerialRegRawData/mv_serreg_remarks.txt"


def test_unknown_block_exits_nonzero():
    result = CliRunner().invoke(
        app, ["lease-history", "MC", "9999", "-s", str(FIXTURES)]
    )
    assert result.exit_code == 1
    assert "No lease found" in result.output
