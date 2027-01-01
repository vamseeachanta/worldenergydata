"""`landman search --type leases` searches leases offline (#924).

The one packaged lease is synthetic: SYN-TX-MIDLAND-L001, Section 12,
Block 42, T-1-S in Midland, lessor PUBLIC SAMPLE MINERALS LLC, lessee
PUBLIC SAMPLE OPERATING CO, royalty 0.1875 (3/16), 160.0 gross acres.
"""

import json
import socket
from datetime import date, datetime, time, timedelta
from importlib.resources import files

import numpy as np
import pytest
from typer import BadParameter
from typer.testing import CliRunner

from worldenergydata.cli.commands.landman import _search_leases, app
from worldenergydata.landman.providers import fixture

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


@pytest.mark.parametrize(
    ("extra", "count"),
    [
        (["--section", "12"], 1),
        (["--section", "13"], 0),
        (["--section", "1"], 0),  # prefix of 12
        (["--section", "42"], 0),  # block, not section
        (["--township", "1S"], 1),  # T-1-S
        (["--township", "1N"], 0),
        (["--range", "36E"], 0),  # no packaged lease has a range
        (["--section", "12", "--township", "1s", "--owner", "minerals"], 1),
        (["--section", "12", "--township", "2S"], 0),
        (["--section", "12", "--lessee", "OTHER"], 0),
    ],
)
def test_lease_location_filters(tmp_path, extra, count):
    out = tmp_path / "leases.json"
    result = _run(*extra, "--format", "json", "--output", str(out))
    assert result.exit_code == 0, result.output
    payload = json.loads(out.read_text())
    assert payload["total_records"] == count
    assert [r["lease_id"] for r in payload["lease_records"]] == (
        ["SYN-TX-MIDLAND-L001"] if count else []
    )
    assert f"Total records found: {count}" in result.output


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        (["--range", "36e"], ["A", "B", "D"]),
        (["--section", "12", "--township", "1S", "--range", "36E"], ["A", "D"]),
    ],
)
def test_range_and_combined_filters_preserve_matching_leases(
    monkeypatch, tmp_path, extra, expected
):
    path = files("worldenergydata.landman.fixtures").joinpath("county_records_v1.json")
    data = json.loads(path.read_bytes())
    lease = data["leases"][0]
    data["leases"] = [
        dict(lease, lease_id=key, legal_description=legal)
        for key, legal in [
            ("A", "Section 12, T1S, R36E"),
            ("B", "Section 12, T11S, R36E"),
            ("C", "Section 12, T1S, R36W"),
            ("D", "Sec. 12, Township 1 South, Range 36 East"),
        ]
    ]
    (tmp_path / path.name).write_text(json.dumps(data))
    monkeypatch.setattr(fixture, "files", lambda package: tmp_path)
    out = tmp_path / "leases.json"
    result = _run(*extra, "--format", "json", "--output", str(out))
    assert result.exit_code == 0, result.output
    payload = json.loads(out.read_text())
    assert [row["lease_id"] for row in payload["lease_records"]] == expected
    assert payload["total_records"] == len(expected)
    assert payload["search_criteria"]["range"] == "36E"
    assert "legal_description" not in payload["search_criteria"]


@pytest.mark.parametrize(
    ("option", "bad"),
    [
        ("--section", ""),
        ("--section", "NaN"),
        ("--section", "12, Block 42, T-1-S"),
        ("--section", "12.5"),
        ("--section", "0"),
        ("--township", "0N"),
        ("--township", "1E"),
        ("--range", "36N"),
        ("--range", "36E extra"),
        ("--range", " "),
        ("--lessee", "NaN"),
        ("--owner", "NaN"),
    ],
)
def test_invalid_filter_cannot_disappear_or_report_a_miss(option, bad):
    result = _run(option, bad)
    assert result.exit_code == 1, result.output
    assert option in result.output
    assert "Total records found" not in result.output


@pytest.mark.parametrize(
    "key",
    ["state", "county", "provider", "owner", "lessee", "section", "township", "range"],
)
@pytest.mark.parametrize(
    "bad",
    [
        None,
        False,
        np.bool_(True),
        np.ma.masked,
        float("nan"),
        np.int64(12),
        np.uint32(12),
        np.timedelta64(12, "D"),
        np.datetime64("2024-01-01"),
        timedelta(days=12),
        date(2024, 1, 1),
        time(12),
        datetime(2024, 1, 1),
        12 + 0j,
        " NaN ",
        " ",
    ],
)
def test_supplied_lease_filters_require_valid_text(key, bad):
    args = {"state": "TX", "county": "MIDLAND", "provider": "fixture", key: bad}
    with pytest.raises(BadParameter, match=key):
        _search_leases(**args)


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
