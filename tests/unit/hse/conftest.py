"""Shared fixtures for the HSE unit tests."""

import pytest

from worldenergydata.hse.importers.offshore_importer import OffshoreImporter


@pytest.fixture(autouse=True)
def _offshore_collection_without_fsync(monkeypatch):
    """Skip the disk flush on each commit to a throwaway test collection.

    Every OffshoreImporter write commits, and each commit waits for an fsync
    (about 50 ms on a local disk); a 50-event collection spent 2.5 s there.
    ``PRAGMA synchronous=OFF`` changes only whether SQLite waits for the disk:
    transactions, rollback, locking and the stored rows are the same, and no
    test here checks durability across a power loss.
    """
    connect = OffshoreImporter.connect

    def connect_without_fsync(self):
        db = connect(self)
        if not self.read_only:
            db.execute("PRAGMA synchronous=OFF")
        return db

    monkeypatch.setattr(OffshoreImporter, "connect", connect_without_fsync)
