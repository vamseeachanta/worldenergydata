"""Every incident importer rejects an ID already accepted in the same run.

The database cannot see a record until its batch commits, so an importer
whose ``is_duplicate`` only queried the database let a repeated ID into the
batch, and the unique constraint then failed the whole batch (found with the
MISLE receipt check, #153).
"""

from __future__ import annotations

import importlib
from types import SimpleNamespace

import pytest

from worldenergydata.marine_safety.database.models import Incident, Location, Vessel
from worldenergydata.marine_safety.importers.atsb_importer import ATSBImporter
from worldenergydata.marine_safety.importers.base_importer import BatchCommitError
from worldenergydata.marine_safety.importers.imo_importer import IMOGISISImporter
from worldenergydata.marine_safety.importers.misle_importer import MISLEImporter
from worldenergydata.marine_safety.importers.noaa_importer import NOAAImporter
from worldenergydata.marine_safety.importers.ntsb_importer import NTSBImporter

IMPORTERS = [
    ("misle_importer", "MISLEImporter", "USCG"),
    ("noaa_importer", "NOAAImporter", "NOAA"),
    ("imo_importer", "IMOGISISImporter", "IMO"),
    ("ntsb_importer", "NTSBImporter", "NTSB"),
    ("atsb_importer", "ATSBImporter", "ATSB"),
    ("emsa_importer", "EMSAImporter", "EMSA"),
]


class _EmptyQuery:
    def filter(self, *args):
        return self

    def first(self):
        return None


@pytest.mark.parametrize("module, cls_name, agency", IMPORTERS)
def test_repeated_id_in_one_run_is_a_duplicate(module, cls_name, agency):
    mod = importlib.import_module(f"worldenergydata.marine_safety.importers.{module}")
    importer = object.__new__(getattr(mod, cls_name))
    importer.session = SimpleNamespace(query=lambda *a: _EmptyQuery())
    importer._seen_keys = set()
    record = SimpleNamespace(source_agency=agency, source_incident_id="X-1")

    assert importer.is_duplicate(record) is False  # empty database, first sight
    importer._seen_keys.add((agency, "X-1"))
    assert importer.is_duplicate(record) is True


def test_distinct_imo_casualties_without_references(tmp_path, test_session):
    source = tmp_path / "imo.csv"
    source.write_text(
        "DATE,CASUALTY_TYPE,LATITUDE,LONGITUDE,FATALITIES\n"
        "2025-04-01,Grounding,10,20,0\n"
        "2025-04-01,Collision,40,-60,3\n"
    )
    importer = IMOGISISImporter(source, test_session)
    stats = importer.import_data()
    assert stats["imported"] == 2
    assert stats["duplicates"] == 0
    assert sorted(row.fatalities for row in test_session.query(Incident)) == [0, 3]
    assert IMOGISISImporter(source, test_session).import_data()["duplicates"] == 2


def test_retry_after_commit_failure(tmp_path, test_session, monkeypatch):
    source = tmp_path / "misle.csv"
    source.write_text(
        "CASE_NUMBER,DATE,LATITUDE,LONGITUDE\n"
        "101,2025-04-01,10,20\n"
        "102,2025-04-01,11,21\n"
    )
    importer = MISLEImporter(source, test_session)

    def fail_commit():
        raise RuntimeError("transient failure")

    with monkeypatch.context() as patch:
        patch.setattr(test_session, "commit", fail_commit)
        with pytest.raises(BatchCommitError):
            importer.import_data()
    assert test_session.query(Incident).count() == 0
    stats = importer.import_data()
    assert stats["imported"] == 2
    assert stats["duplicates"] == stats["errors"] == stats["failed_batches"] == 0
    assert {row.source_incident_id for row in test_session.query(Incident)} == {
        "101",
        "102",
    }
    assert test_session.query(Location).count() == 2


@pytest.mark.parametrize(
    "importer,header",
    [
        (ATSBImporter, "ATSB_ID,DATE,VESSEL_NAME,LATITUDE,LONGITUDE"),
        (IMOGISISImporter, "REFERENCE,DATE,VESSEL_NAME,LATITUDE,LONGITUDE"),
        (NTSBImporter, "NTSB_ID,DATE,VESSEL_NAME,LATITUDE,LONGITUDE"),
        (NOAAImporter, "id,open_date,location,lat,lon"),
    ],
)
def test_duplicate_creates_no_related_rows(importer, header, tmp_path, test_session):
    source = tmp_path / "incidents.csv"
    source.write_text(
        f"{header}\nMAR1,2025-04-01,Alpha,10,20\nMAR1,2025-04-01,Beta,11,21\n"
    )
    stats = importer(source, test_session).import_data()
    assert stats["duplicates"] == stats["imported"] == 1
    assert stats["errors"] == 0
    incident = test_session.query(Incident).one()
    assert test_session.query(Location).one().location_id == incident.location_id
    if importer is not NOAAImporter:
        assert test_session.query(Vessel).one().vessel_name == "Alpha"
    replay = importer(source, test_session).import_data()
    assert replay["duplicates"] == 2
    assert replay["errors"] == 0
    assert test_session.query(Location).count() == 1


def test_legacy_imo_key_requires_reconciliation(tmp_path, test_session):
    source = tmp_path / "imo.csv"
    source.write_text("REFERENCE,DATE,FATALITIES\nIMO-20250401-UNKNOWN,2025-04-01,0\n")
    IMOGISISImporter(source, test_session).import_data()
    source.write_text("DATE,FATALITIES\n2025-04-01,3\n")
    with pytest.raises(ValueError, match="ambiguous.*IMO-20250401-UNKNOWN"):
        IMOGISISImporter(source, test_session).import_data()
    assert test_session.query(Incident).one().fatalities == 0
