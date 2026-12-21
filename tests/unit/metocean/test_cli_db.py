"""`metocean db init` must reach the database functions it names."""

import pytest
from typer.testing import CliRunner

from worldenergydata.metocean import cli_db
from worldenergydata.metocean.exceptions import DatabaseError


@pytest.fixture
def calls(monkeypatch):
    made = []
    monkeypatch.setattr(cli_db, "drop_tables", lambda: made.append("drop"))
    monkeypatch.setattr(cli_db, "init_database", lambda: made.append("init"))
    return made


def _init(*options, answer=None):
    return CliRunner().invoke(cli_db.db_app, ["init", *options], input=answer)


def test_init_creates_and_drops_nothing(calls):
    result = _init()
    assert result.exit_code == 0, result.output
    assert calls == ["init"]


def test_force_drops_first_once_confirmed(calls):
    result = _init("--force", answer="y\n")
    assert result.exit_code == 0, result.output
    assert calls == ["drop", "init"]


def test_force_without_confirmation_changes_nothing(calls):
    assert _init("--force", answer="n\n").exit_code == 1
    assert calls == []


def test_failed_drop_stops_the_command(calls, monkeypatch):
    def fail():
        raise DatabaseError(message="no connection", error_code="X")

    monkeypatch.setattr(cli_db, "drop_tables", fail)
    assert _init("--force", answer="y\n").exit_code == 1
    assert calls == []
