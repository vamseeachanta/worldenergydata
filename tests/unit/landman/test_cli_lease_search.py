"""`landman search --type leases` searches leases offline (#924).

The one packaged lease is synthetic: SYN-TX-MIDLAND-L001, Section 12,
Block 42, T-1-S in Midland, lessor PUBLIC SAMPLE MINERALS LLC, lessee
PUBLIC SAMPLE OPERATING CO, royalty 0.1875 (3/16), 160.0 gross acres.
"""

import json
import os
import socket
import stat
from datetime import datetime, timedelta

import numpy as np
import pytest
from typer import BadParameter
from typer.testing import CliRunner

from worldenergydata.cli.commands import landman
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


@pytest.mark.parametrize(
    ("filters", "matches"),
    [
        (["--section", "12"], True),
        (["--section", "1"], False),
        (["--section", "13"], False),
        (["--section", "12, Block 42, T-1-S"], True),
        (["--township", "1S"], True),
        (["--township", "T1S"], True),
        (["--township", "T01S"], True),
        (["--township", "T-1-S"], True),
        (["--section", "012", "--township", "01S"], True),
        (["--section", "12", "--township", "1S"], True),
        (["--section", "12", "--township", "2S"], False),
        (["--section", "12", "--range", "36E"], False),
    ],
)
def test_lease_location_components(tmp_path, filters, matches):
    out = tmp_path / "leases.json"
    result = _run(*filters, "--format", "json", "--output", str(out))
    assert result.exit_code == 0, result.output
    data = json.loads(out.read_text())
    expected = ["SYN-TX-MIDLAND-L001"] if matches else []
    assert [row["lease_id"] for row in data["lease_records"]] == expected
    assert data["total_records"] == len(expected)


@pytest.mark.parametrize(
    "filters",
    [
        ["--township", "01S"],
        ["--township", "001S"],
        ["--township", "T-01-S"],
        ["--section", "012"],
        ["--section", "12, Block 042"],
    ],
)
def test_padded_location_keeps_matching_lease(tmp_path, filters):
    out = tmp_path / "saved.json"
    export = ["-f", "json", "--output", str(out)]
    assert _run("--township", "1S", *export).exit_code == 0
    original = json.loads(out.read_text())["lease_records"]
    assert [row["gross_acres"] for row in original] == [160]
    result = _run(*filters, *export)
    assert result.exit_code == 0, result.output
    assert json.loads(out.read_text())["lease_records"] == original


def test_padded_record_components_match_unpadded_query():
    assert landman._location_components(
        "Section 010, Block 0020, T-001-S, R-036-E"
    ) == {
        "SECTION 10",
        "BLOCK 20",
        "T1S",
        "R36E",
    }


@pytest.mark.parametrize(
    "description",
    [
        None,
        True,
        np.bool_(False),
        np.ma.masked,
        float("nan"),
        np.int32(12),
        timedelta(days=1),
        np.timedelta64(1, "D"),
        datetime(2026, 1, 1),
        np.datetime64("2026-01-01"),
        1j,
        "",
        " ",
        "NaN",
        "Section 12, garbage",
        "T--01-S",
        "R001N",
    ],
)
def test_location_components_require_fixture_text(description):
    with pytest.raises(BadParameter):
        landman._location_components(description)


@pytest.mark.parametrize("township", [" 1S ", "T-1-S", " t-1-s "])
def test_township_spelling_preserves_matching_acres(tmp_path, township):
    out = tmp_path / "saved.json"
    result = _run("--township", township, "-f", "json", "--output", str(out))
    assert result.exit_code == 0, result.output
    leases = json.loads(out.read_text())["lease_records"]
    assert [(row["lease_id"], row["gross_acres"]) for row in leases] == [
        ("SYN-TX-MIDLAND-L001", 160)
    ]


@pytest.mark.parametrize(
    "filters",
    [
        ["--township", "NaN"],
        ["--range", "nan"],
        ["--township", "11:07"],
        ["--section", "NaN"],
        ["--section", "12, Block 42, garbage"],
        ["--section", "12", "--township", "NaN"],
        ["--section", "12", "--range", "2026-01-01"],
        ["--section", "12", "--township", "1E"],
        ["--township", "T-1-S", "--range", "36N"],
        ["--township", "T1S extra"],
        ["--township", "1S", "--range", "nan"],
        ["--township=-1S"],
        ["--range=-36E"],
    ],
)
def test_invalid_component_preserves_export(tmp_path, monkeypatch, filters):
    from worldenergydata.landman.landman import Landman

    out = tmp_path / "saved.json"
    export = ["-f", "json", "--output", str(out)]
    assert _run(*export).exit_code == 0
    saved = out.read_bytes()
    assert json.loads(saved)["lease_records"][0]["gross_acres"] == 160

    def unexpected_search(*args, **kwargs):
        pytest.fail("Invalid location reached the provider")

    monkeypatch.setattr(Landman, "get_lease_records", unexpected_search)
    result = _run(*filters, *export)
    assert result.exit_code == 1, result.output
    assert out.read_bytes() == saved
    assert "Results saved" not in result.output


@pytest.mark.parametrize("option", ["--section", "--township", "--range"])
@pytest.mark.parametrize("value", ["", "  "])
def test_blank_location_is_refused(option, value):
    result = _run(option, value)
    assert result.exit_code != 0
    assert "Total records found" not in result.output


def test_csv_does_not_claim_success_with_stale_acres(tmp_path):
    out = tmp_path / "leases.csv"
    out.write_text("gross_acres\n80\n")
    result = _run("--format", "csv", "--output", str(out))
    assert result.exit_code != 0
    assert "csv" in result.output.lower()
    assert out.read_text() == "gross_acres\n80\n"


def test_interrupted_json_write_preserves_export(tmp_path, monkeypatch):
    out = tmp_path / "leases.json"
    out.write_text('{"gross_acres": 160}')

    def fail(data, stream, **kwargs):
        stream.write("{")
        raise OSError("interrupted export")

    monkeypatch.setattr(json, "dump", fail)
    result = _run("--format", "json", "--output", str(out))
    assert result.exit_code != 0
    assert "interrupted export" in result.output
    assert out.read_text() == '{"gross_acres": 160}'
    assert list(tmp_path.iterdir()) == [out]


def test_oversized_lease_location_is_refused():
    result = _run("--section", "1" * 1000)
    assert result.exit_code == 1
    assert "maximum length" in result.output
    assert "Total records found" not in result.output


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
@pytest.mark.parametrize("existing_mode", [None, 0o640])
def test_json_export_permissions(tmp_path, existing_mode):
    out = tmp_path / "leases.json"
    if existing_mode is not None:
        out.write_text("previous")
        out.chmod(existing_mode)
    previous = os.umask(0o022)
    try:
        result = _run("-f", "json", "--output", str(out))
    finally:
        os.umask(previous)
    assert result.exit_code == 0, result.output
    assert stat.S_IMODE(out.stat().st_mode) == (existing_mode or 0o644)


@pytest.mark.skipif(
    os.name != "posix" or os.geteuid() == 0,
    reason="POSIX write permission; root bypasses it",
)
def test_read_only_export_keeps_its_bytes(tmp_path):
    """A 0444 export in a writable directory is refused, not replaced (r7-1)."""
    out = tmp_path / "saved.json"
    assert _run("-f", "json", "--output", str(out)).exit_code == 0
    saved = out.read_bytes()
    assert json.loads(saved)["total_records"] == 1
    out.chmod(0o444)
    try:
        result = _run("--section", "13", "-f", "json", "--output", str(out))
        assert result.exit_code == 1, result.output
        assert "Results saved" not in result.output
        assert out.read_bytes() == saved
        assert stat.S_IMODE(out.stat().st_mode) == 0o444
        assert list(tmp_path.iterdir()) == [out]
    finally:
        out.chmod(0o644)


@pytest.mark.skipif(os.name != "posix", reason="POSIX device paths")
@pytest.mark.parametrize("device", ["/dev/stdout", "/dev/null"])
def test_json_device_export(tmp_path, capfd, device):
    # Use a disposable link so even a broken writer cannot replace a device.
    out = tmp_path / "stream"
    out.symlink_to(device)
    result = _run("-f", "json", "--output", str(out))
    assert result.exit_code == 0, result.output
    assert out.is_symlink()
    if device == "/dev/stdout":
        assert json.loads(capfd.readouterr().out)["total_records"] == 1


@pytest.mark.parametrize("record_type", ["all", "ownership", "leases"])
@pytest.mark.parametrize("owner", ["", "  ", "X"])
def test_invalid_owner_with_township_preserves_export(tmp_path, record_type, owner):
    """An explicit bad --owner is refused for every type, not dropped (r6-1)."""
    out = tmp_path / "saved.json"
    export = ["-f", "json", "--output", str(out)]
    assert _run(*export).exit_code == 0
    saved = out.read_bytes()
    assert json.loads(saved)["lease_records"][0]["lease_id"] == "SYN-TX-MIDLAND-L001"

    base = [a for a in _BASE if a not in ("--type", "leases")]
    result = CliRunner().invoke(
        app,
        base + ["--type", record_type, "--township", "1S", "--owner", owner, *export],
    )
    assert result.exit_code != 0, result.output
    assert out.read_bytes() == saved
    assert "Results saved" not in result.output


@pytest.mark.parametrize("name", ["owner", "lessee"])
@pytest.mark.parametrize(
    "value",
    [
        float("nan"),
        np.int32(7),
        True,
        np.bool_(True),
        np.timedelta64(1, "D"),
        timedelta(days=1),
        datetime(2026, 12, 30),
        1j,
        np.ma.masked,
    ],
)
def test_non_text_owner_or_lessee_is_refused(name, value):
    kwargs = dict(section=None, township=None, range_=None, owner=None, lessee=None)
    kwargs[name] = value
    with pytest.raises(BadParameter):
        landman.search(state="TX", county="MIDLAND", provider="fixture", **kwargs)
