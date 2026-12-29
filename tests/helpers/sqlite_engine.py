"""SQLite connections for throwaway databases written by tests.

Each SQLite commit waits for an fsync (tens of milliseconds on a local disk).
``PRAGMA synchronous=OFF`` changes only that wait: transactions, rollback after
an error, locking and the stored rows and ids are the same. No test that uses
these helpers checks durability across a power loss.
"""

import sqlite3

from sqlalchemy import create_engine, event


def unsynced_sqlite_engine(url):
    """An engine whose connections do not wait for the disk on each commit.

    Creating a schema autocommits every table and index, and each commit waits
    for an fsync (tens of milliseconds). ``PRAGMA synchronous=OFF`` changes only
    that wait: the file written, its rows and their ids are the same. Use it for
    fixture databases, never for code under test that sets its own pragmas.
    """
    engine = create_engine(url)

    @event.listens_for(engine, "connect")
    def _no_fsync(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA synchronous=OFF")

    return engine


class UnsyncedSqlite:
    """The sqlite3 module, but new connections skip the fsync on each commit.

    Patch it over a module's own ``sqlite3`` name, for example
    ``monkeypatch.setattr(store, "sqlite3", UnsyncedSqlite())``; every other
    attribute (Row, IntegrityError, ...) is the real module's.
    """

    def __getattr__(self, name):
        return getattr(sqlite3, name)

    @staticmethod
    def connect(*args, **kwargs):
        db = sqlite3.connect(*args, **kwargs)
        db.execute("PRAGMA synchronous=OFF")
        return db
