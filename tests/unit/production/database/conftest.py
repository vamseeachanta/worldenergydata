"""Shared fixtures for the production database tests."""

import pytest

from tests.helpers.sqlite_engine import UnsyncedSqlite
from worldenergydata.production.database import store


@pytest.fixture(autouse=True)
def _catalog_without_fsync(monkeypatch):
    """Each catalog creates its schema and commits every ingest; skip the disk wait."""
    monkeypatch.setattr(store, "sqlite3", UnsyncedSqlite())
