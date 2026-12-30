"""Exercise the marine safety commands against a real incident database."""

import csv
import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
import typer
from click.testing import CliRunner as ClickRunner
from typer.testing import CliRunner

from worldenergydata.cli.commands.marine_safety import (
    DataSource,
    ExportFormat,
    app,
    export,
)
from worldenergydata.marine_safety import cli_db


@pytest.fixture(autouse=True)
def local_db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "marine_safety.db"
    monkeypatch.setattr(cli_db, "_default_db_path", lambda: path)
    return path


@pytest.fixture
def incidents(local_db):
    with closing(sqlite3.connect(local_db)) as conn:
        cli_db._create_schema(conn)
        conn.executemany(
            "INSERT INTO incidents (source_agency, source_incident_id, incident_date) "
            "VALUES (?, ?, ?)",
            [
                ("USCG", "1", "2024-01-01"),
                ("MAIB", "2", "2024-02-29"),
                ("USCG", "3", "2024-03-01"),
            ],
        )
        conn.commit()
    return local_db


def invoke(*args):
    return CliRunner().invoke(app, list(args))


def test_force_dry_run_preserves_database(incidents):
    before = incidents.read_bytes()
    assert invoke("db", "init", "--force", "--dry-run").exit_code == 0
    assert incidents.read_bytes() == before


def test_dry_run_creates_nothing():
    assert (
        invoke("db", "init", "--db-url", "sqlite:///new/data.db", "--dry-run").exit_code
        == 0
    )
    assert not Path("new").exists()


@pytest.mark.parametrize(
    "name", ["marine_safety.db", "alias.csv", "new/../marine_safety.db"]
)
def test_export_rejects_database(incidents, name):
    target = Path(name)
    if name == "alias.csv":
        target.hardlink_to(incidents)
    assert invoke("export", "csv", "-o", str(target)).exit_code != 0
    with closing(sqlite3.connect(incidents)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM incidents").fetchone() == (3,)


@pytest.mark.parametrize("fmt", ["csv", "json"])
def test_empty_export_replaces_previous_rows(incidents, fmt):
    path = Path("results")
    args = ("export", fmt, "-o", str(path))
    assert invoke(*args).exit_code == 0
    assert "2024-03-01" in path.read_text()
    assert invoke(*args, "--source", "ntsb").exit_code == 0
    if fmt == "csv":
        with path.open() as stream:
            reader = csv.DictReader(stream)
            assert "incident_date" in reader.fieldnames
            assert list(reader) == []
    else:
        assert json.loads(path.read_text()) == []


@pytest.mark.parametrize("fmt", ["csv", "json"])
def test_export_includes_entire_end_day_from_seed(fmt):
    assert invoke("db", "init").exit_code == 0
    Path("uscg.csv").write_text(
        "incident_id,date,description\n"
        "1,2024-02-29T00:00:00,Midnight\n"
        "2,2024-02-29T12:30:00,Midday\n"
        "3,2024-02-29T23:59:59.999999,Last instant\n"
        "4,2024-03-01T00:00:00,Following midnight\n"
    )
    seed = ClickRunner().invoke(cli_db.db, ["seed", "--data-dir", "."])
    assert seed.exit_code == 0, seed.output
    path = Path(f"incidents.{fmt}")
    args = ("export", fmt, "-o", str(path))
    assert invoke(*args).exit_code == 0
    assert "2024-03-01T00:00:00" in path.read_text()

    result = invoke(*args, "--start-date", "2024-02-29", "--end-date", "2024-02-29")
    assert result.exit_code == 0, result.output
    with path.open() as stream:
        rows = list(csv.DictReader(stream)) if fmt == "csv" else json.load(stream)
    assert [row["incident_date"] for row in rows] == [
        "2024-02-29T23:59:59.999999",
        "2024-02-29T12:30:00",
        "2024-02-29T00:00:00",
    ]
    assert "Records: 3" in result.output


def test_export_accepts_numpy_integer_limit(incidents):
    path = Path("out.json")
    export(ExportFormat.json, path, DataSource.all, None, None, np.int32(1), False)
    assert [row["incident_date"] for row in json.loads(path.read_text())] == [
        "2024-03-01"
    ]


@pytest.mark.parametrize(
    "field",
    ["export_format", "output", "source", "start_date", "end_date", "limit", "verbose"],
)
def test_export_rejects_invalid_callback_inputs_before_writing(incidents, field):
    path = Path("out.json")
    path.write_text("previous report")
    options = dict(
        export_format=ExportFormat.json,
        output=path,
        source=DataSource.all,
        start_date=None,
        end_date=None,
        limit=None,
        verbose=False,
    )
    invalid = [
        np.bool_(True),
        np.ma.masked,
        np.nan,
        timedelta(days=1),
        np.timedelta64(1, "D"),
        datetime(2024, 2, 29),
        np.datetime64("2024-02-29"),
        1j,
        "invalid",
    ]
    if field != "verbose":
        invalid.append(True)
    if field not in {"start_date", "end_date", "limit"}:
        invalid.append(None)
    for value in invalid:
        with pytest.raises(typer.BadParameter):
            export(**{**options, field: value})
        assert path.read_text() == "previous report"


def test_export_needs_database():
    assert invoke("export", "csv", "-o", "out.csv").exit_code != 0
    assert not Path("out.csv").exists()


@pytest.mark.parametrize("fmt", ["excel", "parquet"])
def test_unsupported_format_preserves_output(incidents, fmt):
    path = Path("report")
    path.write_text("old")
    assert invoke("export", fmt, "-o", str(path)).exit_code != 0
    assert path.read_text() == "old"


@pytest.mark.parametrize(
    "options",
    [
        ["--limit", "0"],
        ["--limit", "-1"],
        ["--end-date", "2024-2-29"],
        ["--end-date", "NaN"],
        ["--start-date", "2024-02-30"],
        ["--start-date", "2024-03-01", "--end-date", "2024-02-29"],
    ],
)
def test_invalid_export_filters(incidents, options):
    assert invoke("export", "csv", "-o", "out.csv", *options).exit_code != 0
    assert not Path("out.csv").exists()


@pytest.mark.parametrize(
    "options,dates",
    [
        (["--source", "uscg"], ["2024-03-01", "2024-01-01"]),
        (["--limit", "1"], ["2024-03-01"]),
        (["--start-date", "2024-02-29", "--end-date", "2024-02-29"], ["2024-02-29"]),
    ],
)
def test_export_filters(incidents, options, dates):
    assert invoke("export", "json", "-o", "out.json", *options).exit_code == 0
    assert [
        r["incident_date"] for r in json.loads(Path("out.json").read_text())
    ] == dates


@pytest.mark.parametrize(
    "command,damaged", [("init", True), ("migrate", True), ("migrate", False)]
)
def test_database_failure(local_db, command, damaged):
    if damaged:
        local_db.write_bytes(b"damaged database")
    result = invoke("db", command)
    assert result.exit_code == 1
    assert "successfully" not in result.output


def test_missing_uscg_scraper(monkeypatch):
    monkeypatch.setitem(
        sys.modules, "worldenergydata.marine_safety.scrapers.uscg_scraper", None
    )
    result = invoke("scrape", "uscg", "--start-year", "2020", "--end-year", "2023")
    assert result.exit_code == 1
    assert "Could not import" in result.output
    assert "scraping completed" not in result.output
