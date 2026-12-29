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
