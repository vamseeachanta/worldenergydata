"""`landman search --type leases` searches leases offline (#924).

The one packaged lease is synthetic: SYN-TX-MIDLAND-L001, Section 12,
Block 42, T-1-S in Midland, lessor PUBLIC SAMPLE MINERALS LLC, lessee
PUBLIC SAMPLE OPERATING CO, royalty 0.1875 (3/16), 160.0 gross acres.
"""

import json
import socket

import pytest
from typer.testing import CliRunner

from worldenergydata.cli.commands.landman import app

_BASE = ["search", "-s", "TX", "-c", "MIDLAND", "-p", "fixture", "--type", "leases"]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def _run(*extra):
    return CliRunner().invoke(app, _BASE + list(extra))


def test_json_output_file_holds_the_lease_and_no_ownership(tmp_path):
    out = tmp_path / "leases.json"
    result = _run("--format", "json", "--output", str(out))
    assert result.exit_code == 0, result.output
    data = json.loads(out.read_text())
    assert [row["lease_id"] for row in data["lease_records"]] == ["SYN-TX-MIDLAND-L001"]
    assert data["lease_records"][0]["royalty_rate"] == 0.1875
    assert data["ownership_records"] == []
    assert data["total_records"] == 1
    assert "Total records found: 1" in result.output


def test_table_output_shows_the_lease():
    result = _run()
    assert result.exit_code == 0, result.output
    assert "Lease Records" in result.output
    assert "0.1875" in result.output
    assert "SYN-TX-MIDLAND-001" not in result.output


@pytest.mark.parametrize(
    ("extra", "count"),
    [
        (["--owner", "sample minerals"], 1),
        (["--owner", "NOBODY HERE"], 0),
        (["--lessee", "operating co"], 1),
        (["--lessee", "OTHER OPERATOR"], 0),
        (["--owner", "PUBLIC", "--lessee", "OPERATING"], 1),
    ],
)
def test_lessor_and_lessee_filters(extra, count):
    result = _run("--format", "json", *extra)
    assert result.exit_code == 0, result.output
    assert f"Total records found: {count}" in result.output


def test_another_county_finds_no_lease():
    result = CliRunner().invoke(
        app,
        ["search", "-s", "TX", "-c", "REEVES", "-p", "fixture", "--type", "leases"],
    )
    assert result.exit_code == 0, result.output
    assert "Total records found: 0" in result.output


@pytest.mark.parametrize("option", ["--lessee", "--owner"])
@pytest.mark.parametrize("name", ["", " ", "1", "123", "nan" * 70])
def test_malformed_lessee_or_lessor_is_refused(option, name):
    result = _run(option, name)
    assert result.exit_code == 1
    assert "Total records found" not in result.output


def test_lessee_with_ownership_search_is_refused():
    result = CliRunner().invoke(
        app,
        ["search", "-s", "TX", "-c", "MIDLAND", "-p", "fixture"]
        + ["--type", "ownership", "--lessee", "PUBLIC SAMPLE OPERATING CO"],
    )
    assert result.exit_code == 1
    assert "Total records found" not in result.output


def test_auto_still_refuses_lease_search():
    result = CliRunner().invoke(
        app, ["search", "-s", "TX", "-c", "MIDLAND", "--type", "leases"]
    )
    assert result.exit_code == 1
    assert "Total records found" not in result.output


@pytest.mark.parametrize("option", ["--lessee", "--owner"])
@pytest.mark.parametrize(
    ("name", "code"), [("AB", 0), ("A" * 200, 0), ("A", 1), ("A" * 201, 1)]
)
def test_name_length_edges(option, name, code):
    """The validator accepts 2 to 200 characters, both limits included."""
    result = _run(option, name)
    assert result.exit_code == code, result.output
