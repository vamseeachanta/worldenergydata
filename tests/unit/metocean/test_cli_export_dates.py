"""Metocean exports must never substitute real-time data for a date filter."""

from datetime import datetime
from unittest.mock import MagicMock

import pytest
from typer.testing import CliRunner

from worldenergydata.metocean import cli_export


@pytest.mark.parametrize("fmt", ["csv", "json"])
@pytest.mark.parametrize("source,station", [("ndbc", "41001"), ("coops", "8761724")])
@pytest.mark.parametrize(
    "options",
    [
        ["--start", "2024-02-29"],
        ["--end", "2024-02-29"],
        ["--start", "", "--end", ""],
        ["--start", "2024-03-01", "--end", "2024-02-29"],
        ["--start", "2023-02-29", "--end", "2024-02-29"],
        ["--start", "2024-02-29", "--end", "NaN"],
    ],
)
def test_export_date_filters(monkeypatch, tmp_path, fmt, source, station, options):
    factory = MagicMock()
    monkeypatch.setattr(cli_export, source.upper() + "Client", factory)
    client = factory.return_value.__enter__.return_value
    client.fetch_realtime.return_value.data = []
    client.fetch_historical.return_value.data = []
    output = tmp_path / f"data.{fmt}"
    args = [fmt, "--source", source, "--station", station, "-o", str(output)]
    runner = CliRunner()

    result = runner.invoke(cli_export.export_app, args + options)
    assert result.exit_code == 2, result.output
    assert "--start" in result.output and "--end" in result.output
    factory.assert_not_called()
    assert not output.exists()

    day = datetime(2024, 2, 29)
    pair = ["--start", "2024-02-29", "--end", "2024-02-29"]
    assert runner.invoke(cli_export.export_app, args + pair).exit_code == 0
    client.fetch_historical.assert_called_once_with(station, day, day)
    client.fetch_realtime.assert_not_called()
    assert runner.invoke(cli_export.export_app, args).exit_code == 0
    client.fetch_realtime.assert_called_once_with(station)


@pytest.mark.parametrize("fmt", ["csv", "json"])
@pytest.mark.parametrize(
    "flag,value", [("--station", "bad!"), ("--output", ""), ("--source", "open-meteo")]
)
def test_export_rejects_invalid_request(monkeypatch, tmp_path, fmt, flag, value):
    factory = MagicMock()
    monkeypatch.setattr(cli_export, "NDBCClient", factory)
    args = {"--station": "41001", "--output": str(tmp_path / fmt), "--source": "ndbc"}
    args[flag] = value
    command = [fmt, *(item for pair in args.items() for item in pair)]
    result = CliRunner().invoke(cli_export.export_app, command)
    assert result.exit_code == 2, result.output
    assert flag in result.output
    factory.assert_not_called()
