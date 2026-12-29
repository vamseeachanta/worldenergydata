"""Import OSHA CSVs into a real SQLite file: duplicates, errors and chunks."""

from datetime import datetime

import pytest
from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

from tests.helpers.sqlite_engine import unsynced_sqlite_engine
from worldenergydata.hse.database.models import Base, HSEIncident
from worldenergydata.hse.importers import osha_importer
from worldenergydata.hse.importers.osha_importer import OSHAImporter

INSPECTIONS = """ACTIVITY_NR,OPEN_DATE,ESTAB_NAME,INSP_TYPE,SITE_CITY,SITE_STATE
1,2020-01-02,First,A,Houston,TX
2,2020-01-02,Second,B,,
1,2021-05-06,Repeat of 1,A,Houston,TX
,2020-01-02,No number,A,,
3,not a date,Bad date,A,,
4,2020-01-03,,H,,LA
2,2020-01-04,Repeat of 2,B,,
"""
INJURIES = """SUMMARY_NR,REL_INSP_NR,AGE,SEX,EVENT_DATE,DEGREE_OF_INJ
10,7,40,M,2019-03-04,1
11,7,40,M,2019-03-04,2
12,,41,F,2019-03-04,2
"""


@pytest.fixture
def database(tmp_path):
    engine = unsynced_sqlite_engine(f"sqlite:///{(tmp_path / 'hse.db').as_posix()}")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def data_dir(tmp_path):
    folder = tmp_path / "osha"
    folder.mkdir()
    (folder / "osha_inspection.csv").write_text(INSPECTIONS, encoding="latin-1")
    (folder / "osha_accident_injury.csv").write_text(INJURIES, encoding="latin-1")
    return folder


def _import(database, data_dir):
    with sessionmaker(bind=database)() as session:
        stats = OSHAImporter(session, str(data_dir)).import_data()
        rows = session.query(HSEIncident).order_by(HSEIncident.id).all()
        return stats, [(r.bsee_incident_id, r.incident_date, r.operator) for r in rows]


@pytest.mark.parametrize("chunk_rows", [1, 2, 50_000])
@pytest.mark.parametrize("batch", [1, 900])
def test_first_record_wins_within_and_across_chunks(
    database, data_dir, monkeypatch, chunk_rows, batch
):
    monkeypatch.setattr(osha_importer, "CHUNK_ROWS", chunk_rows)
    monkeypatch.setattr(osha_importer, "ID_QUERY_BATCH", batch)
    stats, rows = _import(database, data_dir)
    assert stats == {
        "imported_count": 5,
        "skipped_count": 3,
        "error_count": 2,
        "total_records": 10,
    }
    injury = "OSHA Accident Report"
    assert rows == [
        ("OSHA-INSP-1", datetime(2020, 1, 2), "First"),
        ("OSHA-INSP-2", datetime(2020, 1, 2), "Second"),
        ("OSHA-INSP-4", datetime(2020, 1, 3), "Unknown Establishment"),
        ("OSHA-INJ-7-40-M", datetime(2019, 3, 4), injury),
        ("OSHA-INJ-12-41-F", datetime(2019, 3, 4), injury),
    ]


def test_second_import_adds_nothing(database, data_dir):
    _, before = _import(database, data_dir)
    stats, after = _import(database, data_dir)
    assert after == before
    assert (stats["imported_count"], stats["skipped_count"]) == (0, 8)


def test_duplicates_are_looked_up_per_chunk_not_per_row(database, tmp_path):
    folder = tmp_path / "many"
    folder.mkdir()
    lines = ["ACTIVITY_NR,OPEN_DATE"] + [f"{n},2020-01-02" for n in range(500)]
    (folder / "osha_inspection.csv").write_text("\n".join(lines), encoding="latin-1")
    selects = []

    @event.listens_for(database, "before_cursor_execute")
    def count(conn, cursor, statement, *args):
        if statement.lstrip().upper().startswith("SELECT"):
            selects.append(statement)

    with sessionmaker(bind=database)() as session:
        stats = OSHAImporter(session, str(folder)).import_data()
    assert stats["imported_count"] == 500
    assert len(selects) == 1
