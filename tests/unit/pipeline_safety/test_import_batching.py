"""The PHMSA import batches its SQL and stores what a row-by-row import stores."""

import pandas as pd
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from worldenergydata.pipeline_safety.database.models import Base, PipelineIncident
from worldenergydata.pipeline_safety.importers import phmsa_importer as imp

ROWS = 240
CHUNK = 100
STORED = [
    column
    for column in PipelineIncident.__table__.columns.keys()
    if column not in ("created_at", "updated_at")
]


def synthetic_frame() -> pd.DataFrame:
    """240 rows: 235 distinct reports, 3 repeats, 1 bad count, 1 without operator."""
    frame = pd.DataFrame(
        {
            "REPORT_NUMBER": range(1, ROWS + 1),
            "NAME": [f"operator {n % 7}" for n in range(ROWS)],
            "OPERATOR_ID": range(1000, 1000 + ROWS),
            "LOCAL_DATETIME": pd.date_range("2012-01-01", periods=ROWS, freq="D"),
            "PIPE_DIAMETER": [None if n % 5 == 0 else n / 4 for n in range(ROWS)],
            "IGNITE_IND": ["YES" if n % 2 else None for n in range(ROWS)],
            **{
                column: pd.Series([n % 3 for n in range(ROWS)], dtype=object)
                for column in (*imp.FATALITY_COLUMNS, *imp.INJURY_COLUMNS)
            },
        }
    )
    frame.loc[20, "REPORT_NUMBER"] = 11  # repeat inside the first chunk
    frame.loc[150, "REPORT_NUMBER"] = 12  # repeat of a row in an earlier chunk
    frame.loc[230, "REPORT_NUMBER"] = 1  # repeat across two chunks
    frame.loc[30, "NUM_EMP_FATALITIES"] = 1.5
    frame.loc[31, "NAME"] = None
    return frame


@pytest.fixture
def database(monkeypatch, tmp_path):
    """An empty database, the statements sent to it and an import function."""
    filename = "synthetic.xlsx"
    (tmp_path / filename).touch()
    monkeypatch.setattr(
        imp, "FILE_MANIFEST", [(filename, "sheet", "gas_transmission", "2010_present")]
    )
    monkeypatch.setattr(imp, "IMPORT_CHUNK_ROWS", CHUNK)
    monkeypatch.setattr(pd, "read_excel", lambda *args, **kwargs: synthetic_frame())
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    statements = []

    @event.listens_for(engine, "before_cursor_execute")
    def record(conn, cursor, statement, parameters, context, executemany):
        statements.append((statement.split()[0], executemany))

    with Session(engine) as session:
        yield (
            session,
            statements,
            lambda: imp.PHMSAImporter(session, str(tmp_path)).import_data(),
        )
    engine.dispose()


def stored_rows(session):
    query = session.query(*(getattr(PipelineIncident, name) for name in STORED))
    return [tuple(row) for row in query.order_by(PipelineIncident.id)]


def row_by_row(tmp_path):
    """Reference: look up, add and flush one record at a time."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        importer = imp.PHMSAImporter(session, str(tmp_path))
        for _, row in synthetic_frame().iterrows():
            try:
                data = importer._normalize_row(row, "gas_transmission", "2010_present")
            except ValueError:
                continue
            known = session.query(PipelineIncident).filter_by(
                report_number=data["report_number"]
            )
            if importer._validate(data) and known.first() is None:
                session.add(
                    PipelineIncident(**{k: data[k] for k in STORED if k != "id"})
                )
                session.flush()
        return stored_rows(session)


def test_batched_import_stores_the_row_by_row_result(database, tmp_path):
    session, _, run = database
    stats = run()
    # 240 rows - 3 repeats - 1 fractional count - 1 missing operator = 235.
    assert (stats["imported_count"], stats["skipped_count"]) == (235, 3)
    assert (stats["error_count"], stats["total_records"]) == (2, ROWS)
    rows = stored_rows(session)
    assert len(rows) == 235
    assert rows == row_by_row(tmp_path)
    assert all(created for (created,) in session.query(PipelineIncident.created_at))


def test_statements_scale_with_chunks_not_rows(database):
    _, statements, run = database
    run()
    # 240 rows in chunks of 100 give 3 chunks: one lookup and one insert each.
    assert statements == [("SELECT", False), ("INSERT", True)] * 3


def test_second_import_adds_nothing(database):
    session, statements, run = database
    run()
    before = stored_rows(session)
    statements.clear()
    stats = run()
    assert (stats["imported_count"], stats["skipped_count"]) == (0, 238)
    assert [name for name, _ in statements] == ["SELECT"] * 3
    assert stored_rows(session) == before


def test_chunk_fits_the_sqlite_parameter_limit():
    assert 0 < imp.IMPORT_CHUNK_ROWS <= 999


def test_failed_chunk_keeps_the_chunks_before_it(database, monkeypatch):
    session, _, run = database
    persist = imp.PHMSAImporter._persist_batch
    calls = []

    def fail_second(self, batch):
        calls.append(len(batch))
        if len(calls) == 2:
            raise RuntimeError("database lost")
        persist(self, batch)

    monkeypatch.setattr(imp.PHMSAImporter, "_persist_batch", fail_second)
    with pytest.raises(RuntimeError, match="database lost"):
        run()
    session.rollback()
    # First chunk: 100 rows - 1 repeat - 2 rejected = 97.
    assert session.query(PipelineIncident).count() == 97
