"""Negative casualty counts are refused; failed batches and duplicates are visible (#2445)."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from worldenergydata.marine_safety.cross_database import (
    CrossDatabaseAnalyzer,
    CrossDatabaseQuery,
    _normalize_imo,
    _normalize_maib,
    _normalize_tsb,
)
from worldenergydata.marine_safety.importers.base_importer import (
    BaseImporter,
    BatchCommitError,
)
from worldenergydata.marine_safety.importers.maib_importer import MAIBImporter

FIXTURES = Path(__file__).parent.parent.parent / "fixtures" / "marine_safety"
MAIB_FIXTURE = FIXTURES / "maib_occurrences_sample.csv"


@pytest.mark.parametrize("normalize", [_normalize_maib, _normalize_imo, _normalize_tsb])
@pytest.mark.parametrize(
    "counts", [{"fatalities": -2, "injuries": 0}, {"fatalities": 0, "injuries": -3}]
)
def test_negative_count_is_refused_for_each_source(normalize, counts):
    with pytest.raises(ValueError, match="negative casualty count"):
        normalize({"source_incident_id": "X1", **counts})


@pytest.mark.parametrize("normalize", [_normalize_maib, _normalize_imo, _normalize_tsb])
def test_positive_counts_still_pass(normalize):
    row = normalize({"source_incident_id": "X1", "fatalities": 0, "injuries": 2})
    assert (row["fatalities"], row["injuries"], row["severity"]) == (0, 2, "serious")


def test_query_leaves_out_and_counts_a_negative_record(monkeypatch):
    original = MAIBImporter.parse_record

    def negative_one(self, raw):
        parsed = original(self, raw)
        if parsed and parsed["source_incident_id"] == "2020-001":
            parsed["fatalities"] = -2
        return parsed

    monkeypatch.setattr(MAIBImporter, "parse_record", negative_one)
    analyzer = CrossDatabaseAnalyzer(
        importer_config={"maib": {"occurrences_file": MAIB_FIXTURE}}
    )
    result = analyzer.query(CrossDatabaseQuery(sources=["maib"]))
    assert "2020-001" not in set(result.data["incident_id"])
    assert result.records_left_out["maib"]["invalid_count"] == 1
    assert (result.data["fatalities"].dropna() >= 0).all()


# --- BaseImporter -----------------------------------------------------------


class _Record(SimpleNamespace):
    pass


class _ListImporter(BaseImporter):
    def __init__(self, records, session, batch_size=2):
        super().__init__(Path("in-memory"), session, batch_size=batch_size)
        self._records = records

    def read_source(self):
        yield from self._records

    def parse_record(self, raw_record):
        return raw_record

    def map_to_model(self, parsed_record):
        return _Record(**parsed_record)


class _Session:
    def __init__(self, fail_on_commit=None):
        self.committed = []
        self._pending = []
        self.commits = 0
        self.rollbacks = 0
        self.fail_on_commit = fail_on_commit

    def add_all(self, batch):
        self._pending = list(batch)

    def commit(self):
        self.commits += 1
        if self.commits == self.fail_on_commit:
            raise RuntimeError("unique constraint uq_source_incident")
        self.committed.extend(self._pending)
        self._pending = []

    def rollback(self):
        self.rollbacks += 1
        self._pending = []


def _records(*ids):
    return [{"source_agency": "MAIB_UK", "source_incident_id": i} for i in ids]


def test_failed_batch_raises_with_stats():
    session = _Session(fail_on_commit=2)
    importer = _ListImporter(_records("a", "b", "c", "d"), session)
    with pytest.raises(BatchCommitError) as err:
        importer.import_data()
    assert err.value.stats["imported"] == 2
    assert err.value.stats["errors"] == 2
    assert err.value.stats["failed_batches"] == 1
    assert session.rollbacks >= 1
    assert [r.source_incident_id for r in session.committed] == ["a", "b"]


def test_clean_import_reports_no_failed_batch():
    session = _Session()
    stats = _ListImporter(_records("a", "b", "c"), session).import_data()
    assert stats["imported"] == 3
    assert stats["failed_batches"] == 0


def test_duplicate_within_one_run_is_detected():
    session = _Session()
    stats = _ListImporter(_records("a", "b", "a", "c"), session).import_data()
    assert stats["duplicates"] == 1
    assert stats["imported"] == 3


def test_duplicate_check_can_be_turned_off():
    session = _Session()
    stats = _ListImporter(_records("a", "a"), session).import_data(
        skip_duplicates=False
    )
    assert stats["duplicates"] == 0
    assert stats["imported"] == 2


def test_record_without_key_is_not_called_a_duplicate():
    session = _Session()
    records = [{"source_agency": "MAIB_UK", "source_incident_id": ""}] * 2
    stats = _ListImporter(records, session).import_data()
    assert stats["duplicates"] == 0


class _QueryableSession(_Session):
    """Session whose query finds an incident already stored."""

    def __init__(self, stored_id):
        super().__init__()
        self.stored_id = stored_id

    def query(self, model):
        outer = self

        class _Q:
            def filter(self, *conditions):
                self.conditions = conditions
                return self

            def first(self):
                return outer.stored_id if outer._match else None

        return _Q()


def test_stored_incident_is_a_duplicate():
    from worldenergydata.marine_safety.database.models import Incident

    class Session(_QueryableSession):
        _match = True

    importer = _ListImporter([], Session("a"))
    incident = Incident(source_agency="MAIB_UK", source_incident_id="a")
    assert importer.is_duplicate(incident) is True

    class NoMatch(_QueryableSession):
        _match = False

    importer = _ListImporter([], NoMatch("a"))
    assert importer.is_duplicate(incident) is False
