"""Reference-only and configured-only sources get their own label (#924)."""

import json
import os
from pathlib import Path

import pytest
from rich.text import Text
from typer import BadParameter
from typer.testing import CliRunner

from worldenergydata.cli.commands.landman import app, status
from worldenergydata.landman.landman import Landman

_EXPECTED = {
    "county_reference": "reference_only",
    "blm": "configured_only",
    "state_gis": "configured_only",
}


def test_each_package_source_has_its_label():
    assert Landman().get_source_status() == _EXPECTED


def test_source_status_is_a_copy():
    landman = Landman()
    landman.get_source_status()["blm"] = "implemented"
    assert landman.get_source_status()["blm"] == "configured_only"


def test_no_source_is_a_router_provider():
    # A labelled source is never accepted as a search provider, so the
    # "N of M provider names work" count is unchanged by this table.
    assert not set(_EXPECTED) & set(Landman.VALID_PROVIDERS)


def _providers_json():
    result = CliRunner().invoke(app, ["providers", "--format", "json"])
    assert result.exit_code == 0, result.output
    start = result.output.index("{")
    payload, _ = json.JSONDecoder().raw_decode(result.output, start)
    return payload


def test_providers_json_lists_source_status():
    payload = _providers_json()
    assert payload["source_status"] == _EXPECTED
    assert "county_reference" not in payload["provider_status"]


def test_providers_table_shows_both_labels():
    result = CliRunner().invoke(app, ["providers"])
    assert result.exit_code == 0, result.output
    text = " ".join(result.output.split())
    assert "Reference only" in text
    assert "Configured only" in text
    assert "state_gis" in text


def test_verbose_status_shows_both_labels(tmp_path):
    args = ["status", "--verbose", "--data-path", str(tmp_path)]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    text = " ".join(result.output.split())
    assert "Reference only" in text
    assert "Configured only" in text


def test_status_reports_decimal_megabytes(tmp_path):
    with (tmp_path / "county.json").open("wb") as data:
        data.truncate(10_000_000)
    result = CliRunner().invoke(app, ["status", "--data-path", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "10.00 MB" in result.output


@pytest.mark.parametrize("value", ["county.json", "missing", "", "  "])
def test_status_requires_an_existing_directory_for_explicit_path(
    tmp_path, monkeypatch, value
):
    monkeypatch.chdir(tmp_path)
    with (tmp_path / "county.json").open("wb") as data:
        data.truncate(10_000_000)
    if value.isspace():
        (tmp_path / value).mkdir(exist_ok=True)
    result = CliRunner().invoke(app, ["status", "--data-path", value])
    assert result.exit_code == 2, result.output
    assert "No data files found" not in result.output
    assert "Data Directory" not in result.output
    assert "10.00 MB" not in result.output


def test_status_allows_missing_default_cache(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    default = CliRunner().invoke(app, ["status"])
    assert default.exit_code == 0, default.output
    assert "No data files found" in default.output


@pytest.mark.parametrize("nested", [False, True])
def test_status_distinguishes_unreadable_and_empty_cache(tmp_path, monkeypatch, nested):
    args = ["status", "--data-path", str(tmp_path)]
    empty = CliRunner().invoke(app, args)
    assert empty.exit_code == 0, empty.output
    assert "No data files found" in empty.output

    denied = tmp_path / "county" if nested else tmp_path
    denied.mkdir(exist_ok=True)
    with (denied / "leases.json").open("wb") as data:
        data.truncate(10_000_000)
    assert "10.00 MB" in CliRunner().invoke(app, args).output
    scandir = os.scandir

    def deny_listing(path):
        if Path(path) == denied:
            raise PermissionError("listing denied")
        return scandir(path)

    monkeypatch.setattr(os, "scandir", deny_listing)
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 2, result.output
    # Typer can add separate ANSI styles to the dashes and the option name.
    message = Text.from_ansi(result.output).plain
    assert "--data-path" in message
    assert "listing denied" in message
    assert "No data files found" not in message
    assert "Data Size" not in message


def test_status_requires_boolean_verbose(tmp_path):
    with pytest.raises(BadParameter):
        status(data_path=str(tmp_path), verbose="false")
