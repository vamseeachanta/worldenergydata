"""Exercise the marine safety commands against a real incident database."""

import csv
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest
from typer.testing import CliRunner

from worldenergydata.cli.commands.marine_safety import app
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
