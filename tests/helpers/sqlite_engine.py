"""SQLAlchemy engines for throwaway SQLite files built by test fixtures."""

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
