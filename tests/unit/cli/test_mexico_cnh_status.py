"""Regression tests for the Mexico CNH well key and local data inventory."""

import os
from datetime import datetime

import pytest
from rich.console import Console
from typer.testing import CliRunner

from worldenergydata.cli.commands import mexico_cnh


@pytest.mark.parametrize(
    "key",
    [
        "01-58-030-036-0000",
        "01-58-030-036-00006-0",
        "00-58-030-036-00006-00",
        "01-58-030-036-0000A-00",
    ],
)
def test_invalid_well_key(key):
    result = CliRunner().invoke(mexico_cnh.app, ["validate-clave", key])
    assert result.exit_code == 1
    assert "Invalid Clave" in result.output


@pytest.mark.parametrize(
    "key", ["01-58-030-036-00006-00", "01580300360000600", "01-58-030-036-00006-00-01"]
)
def test_well_key_fields(key):
    result = CliRunner().invoke(mexico_cnh.app, ["validate-clave", key, "--verbose"])
    assert result.exit_code == 0, result.output
    assert "Well Type" in result.output and "Region" not in result.output
    assert "03600006" in result.output


def _status(path, monkeypatch):
    monkeypatch.setattr(mexico_cnh, "console", Console(width=140))
    result = CliRunner().invoke(
        mexico_cnh.app, ["status", "--verbose", "--data-path", str(path)]
    )
    assert result.exit_code == 0, result.output
    return " ".join(result.output.replace("│", " ").split())


def test_empty_file_is_reported_without_coverage(tmp_path, monkeypatch):
    folder = tmp_path / "open_data"
    folder.mkdir()
    (folder / "production.csv").touch()
    output = _status(tmp_path, monkeypatch)
    assert "Empty Files 1" in output and "No data files found" in output
    assert "Production 0 Not collected" in output
    assert "Data Available" not in output


def test_log_does_not_change_coverage_or_freshness(tmp_path, monkeypatch):
    for name, year in [("production.csv", 2023), ("wells.log", 2025)]:
        path = tmp_path / name
        path.write_text("oil\n1\n" if year == 2023 else "download failed")
        stamp = datetime(year, 11, 14).timestamp()
        os.utime(path, (stamp, stamp))
    output = _status(tmp_path, monkeypatch)
    assert "Data Files 1" in output and "Wells 0 Not collected" in output
    assert "Last Updated 2023-11-14" in output


def test_nested_data_source_and_type(tmp_path, monkeypatch):
    folder = tmp_path / "open_data" / "production" / "2025"
    folder.mkdir(parents=True)
    (folder / "01.csv").write_text("oil\n1\n")
    (tmp_path / "wells.csv").write_text("id\n1\n")
    output = _status(tmp_path, monkeypatch)
    assert "Production 1 Available" in output
    assert "Data Sources Datos Abiertos" in output and "Data Available" in output


def test_size_in_decimal_mb(tmp_path, monkeypatch):
    (tmp_path / "production.csv").write_bytes(b"1\n" * 500_000)
    assert "Data Size 1.00 MB" in _status(tmp_path, monkeypatch)


def test_config_matches_well_key_examples():
    import re
    from pathlib import Path

    import yaml

    path = Path(__file__).parents[3] / "config/mexico_cnh.yml"
    config = yaml.safe_load(path.read_text(encoding="utf-8"))["validation"][
        "clave_pozo"
    ]
    for key in ("01-58-030-036-00006-00", "01-58-030-03600006-00-01"):
        assert re.fullmatch(config["regex"], key)
        assert re.fullmatch(config["compact_regex"], key.replace("-", ""))
    assert not re.fullmatch(config["regex"], "01-01-01-00001")
