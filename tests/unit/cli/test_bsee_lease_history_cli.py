"""`worldenergydata bsee lease-history` on the committed BOEM fixtures (#1927)."""

import json
from pathlib import Path

from typer.testing import CliRunner

from worldenergydata.cli.commands.bsee import app

FIXTURES = Path(__file__).resolve().parents[3] / "tests/fixtures/bsee/boem_raw"


def test_block_table():
    result = CliRunner().invoke(
        app,
        ["lease-history", "WR", "53", "--source", str(FIXTURES)],
        env={"COLUMNS": "200"},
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


def test_mcp_tool_matches_cli_json(tmp_path):
    """The MCP tool (#2379) returns the rows the CLI writes, for a lease and a block."""
    from worldenergydata.bsee.boem_lease_history_mcp import McpInputError, mcp_tool

    for args, payload in (
        (["G28148"], {"lease": "G28148"}),
        (["MC", "252"], {"area": "MC", "block": 252}),
    ):
        out = tmp_path / f"{'-'.join(args)}.json"
        result = CliRunner().invoke(
            app, ["lease-history", *args, "-s", str(FIXTURES), "-o", str(out)]
        )
        assert result.exit_code == 0, result.output
        cli_rows = json.loads(out.read_text())
        for row in cli_rows:
            for key, value in row.items():
                if key.endswith("_date") and value:
                    row[key] = value[:10]
        assert mcp_tool(payload, source=FIXTURES)["rows"] == cli_rows

    try:
        mcp_tool({"area": "MC", "block": 9999}, source=FIXTURES)
    except McpInputError as error:
        assert error.field == "block"
        assert (
            "No lease found"
            in CliRunner()
            .invoke(app, ["lease-history", "MC", "9999", "-s", str(FIXTURES)])
            .output
        )
    else:
        raise AssertionError("unknown block was not refused")
