"""Exercise the rendered status rows with on-disk JSON metadata."""

import datetime
import json

import pytest
from rich.console import Console
from typer.testing import CliRunner

from worldenergydata.cli import main
from worldenergydata.common import data_resolver


@pytest.fixture
def status_row(tmp_path, monkeypatch):
    class Clock(datetime.datetime):
        @classmethod
        def now(cls, tz):
            return cls(2026, 12, 26, 12, tzinfo=tz)

    monkeypatch.setattr(datetime, "datetime", Clock)
    monkeypatch.setattr(data_resolver, "get_data_root", lambda: tmp_path)
    monkeypatch.setattr(main, "console", Console(width=120, color_system=None))

    def run(metadata):
        valid = dict(
            last_refresh="2026-12-26T12:00:00Z",
            record_count=1000,
            file_count=0,
            total_size_bytes=0,
        )
        for name, data in [("first", metadata), ("second", valid)]:
            folder = tmp_path / "modules" / name
            folder.mkdir(parents=True)
            (folder / "_metadata.json").write_text(json.dumps(data))
        result = CliRunner().invoke(main.app, ["status"], catch_exceptions=False)
        assert result.exit_code == 0
        rows = [
            [cell.strip() for cell in line.strip("│").split("│")]
            for line in result.output.splitlines()
            if "first" in line or "second" in line
        ]
        assert rows[1] == ["second", "2026-12-26", "0", "1,000", "0", "0 B"]
        return rows[0][1:]

    return run


@pytest.mark.parametrize(
    "refresh",
    [
        "2026-12-27",
        "2026-02-29",
        "2026-12-27T12:00:00Z",
        1798286400,
        "1798286400",
        "2026-01-01T00:00:00+00:60",
        "2026-01-01T00:00:00",
    ],
)
def test_invalid_refresh(status_row, refresh):
    assert status_row({"last_refresh": refresh})[:2] == ["invalid", "-"]


def test_date_only_refresh_uses_utc_midnight(status_row):
    assert status_row({"last_refresh": "2026-05-15"})[:2] == ["2026-05-15", "225"]


def test_lowercase_utc_refresh(status_row):
    assert status_row({"last_refresh": "2026-12-26T12:00:00z"})[:2] == [
        "2026-12-26",
        "0",
    ]


@pytest.mark.parametrize("power, unit", enumerate(["KiB", "MiB", "GiB", "TiB"], 1))
def test_binary_size(status_row, power, unit):
    assert status_row({"total_size_bytes": 1024**power})[-1] == f"1.0 {unit}"


@pytest.mark.parametrize("count", ["100", True, -1, 1.5])
def test_invalid_counts(status_row, count):
    assert status_row({"record_count": count, "file_count": count})[2:4] == ["-", "-"]


@pytest.mark.parametrize(
    "metadata",
    [
        {},
        {"total_size_bytes": None},
        {"total_size_bytes": True},
        {"total_size_bytes": -1},
    ],
)
def test_unknown_size(status_row, metadata):
    assert status_row(metadata)[-1] == "-"


@pytest.mark.parametrize("metadata", [None, []])
def test_invalid_structure(status_row, metadata):
    assert status_row(metadata) == ["read error", "-", "-", "-", "-"]
