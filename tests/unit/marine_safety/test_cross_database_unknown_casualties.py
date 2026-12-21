"""Unknown casualty counts stay unknown through the cross-database query (#2450).

An incident whose source gives no casualty data must not read as "nobody was
hurt": its counts stay null, its severity is not derived, the query says how
many such incidents it returns, and it says how many records it left out.
"""

import csv
from pathlib import Path

import pandas as pd
import pytest

from worldenergydata.marine_safety.cross_database import (
    CrossDatabaseAnalyzer,
    CrossDatabaseQuery,
    _calc_severity,
    _normalize_imo,
    _normalize_maib,
    _normalize_tsb,
)
from worldenergydata.marine_safety.importers.maib_importer import MAIBImporter

FIXTURES = Path(__file__).parent.parent.parent / "fixtures" / "marine_safety"
MAIB_FIXTURE = FIXTURES / "maib_occurrences_sample.csv"

NORMALIZERS = [_normalize_maib, _normalize_imo, _normalize_tsb]


@pytest.mark.parametrize("normalize", NORMALIZERS)
@pytest.mark.parametrize("absent", [None, "", float("nan")])
def test_absent_counts_stay_unknown(normalize, absent):
    row = normalize(
        {"source_incident_id": "X1", "fatalities": absent, "injuries": absent}
    )
    assert row["fatalities"] is None
    assert row["injuries"] is None
    assert row["severity"] is None


@pytest.mark.parametrize("normalize", NORMALIZERS)
def test_missing_keys_stay_unknown(normalize):
    row = normalize({"source_incident_id": "X1"})
    assert (row["fatalities"], row["injuries"], row["severity"]) == (None, None, None)


@pytest.mark.parametrize("normalize", NORMALIZERS)
def test_known_zero_counts_are_moderate(normalize):
    row = normalize({"source_incident_id": "X1", "fatalities": 0, "injuries": 0})
    assert (row["fatalities"], row["injuries"], row["severity"]) == (0, 0, "moderate")


class TestSeverityFromPartialCounts:
    def test_known_fatality_is_fatal_whatever_the_injuries(self):
        assert _calc_severity(1, None) == "fatal"

    def test_zero_fatalities_unknown_injuries_is_unknown(self):
        assert _calc_severity(0, None) is None

    def test_unknown_fatalities_with_injuries_is_unknown(self):
        # Injuries alone cannot rule out a fatality.
        assert _calc_severity(None, 5) is None


class TestMaibImporter:
    def test_occurrence_without_persons_row_is_unknown(self, tmp_path):
        persons = tmp_path / "persons.csv"
        persons.write_text("Occurrence_Id;Injury_Type\nOCC-1;Fatal injury\n")
        importer = MAIBImporter(
            occurrences_file=MAIB_FIXTURE, persons_file=persons, session=None
        )
        importer._load_related_data()
        assert importer._count_casualties("OCC-1") == (1, 0)
        assert importer._count_casualties("OCC-NOT-LISTED") == (None, None)


def _maib_query(**extra):
    analyzer = CrossDatabaseAnalyzer(
        importer_config={"maib": {"occurrences_file": MAIB_FIXTURE, **extra}}
    )
    return analyzer.query(CrossDatabaseQuery(sources=["maib"]))


class TestQueryKeepsUnknownCounts:
    def test_without_persons_file_counts_are_null_not_zero(self):
        result = _maib_query()
        data = result.data
        assert pd.api.types.is_integer_dtype(data["fatalities"])
        assert data["fatalities"].isna().all()
        assert data["injuries"].isna().all()
        assert data["severity"].isna().all()
        assert result.casualties_unknown == {"maib": len(data)}
        assert data.attrs["casualties_unknown"] == {"maib": len(data)}

    def test_known_counts_are_kept_and_unknown_counted(self, tmp_path):
        first_id = next(csv.DictReader(MAIB_FIXTURE.open(), delimiter=";"))[
            "Occurrence_Id"
        ]
        persons = tmp_path / "persons.csv"
        persons.write_text(
            f"Occurrence_Id;Injury_Type\n{first_id};Fatal injury\n"
            f"{first_id};Serious injury\n"
        )
        result = _maib_query(persons_file=persons)
        data = result.data.set_index("incident_id")
        assert data.loc[first_id, "fatalities"] == 1
        assert data.loc[first_id, "injuries"] == 1
        assert data.loc[first_id, "severity"] == "fatal"
        others = data.drop(index=first_id)
        assert others["fatalities"].isna().all()
        assert result.casualties_unknown == {"maib": len(others)}
        # A sum covers the known counts only.
        assert int(result.data["fatalities"].sum()) == 1


class TestRecordsLeftOut:
    def test_complete_file_leaves_nothing_out(self):
        result = _maib_query()
        assert result.records_left_out == {
            "maib": {"not_parsed": 0, "no_identifier": 0, "invalid_count": 0}
        }

    def test_unparsed_rows_are_counted(self, tmp_path):
        lines = MAIB_FIXTURE.read_text().splitlines()
        header, first = lines[0], lines[1]
        blank_id = ";" + first.split(";", 1)[1]
        path = tmp_path / "occ.csv"
        path.write_text("\n".join([header, first, blank_id, blank_id]) + "\n")
        analyzer = CrossDatabaseAnalyzer(
            importer_config={"maib": {"occurrences_file": path}}
        )
        result = analyzer.query(CrossDatabaseQuery(sources=["maib"]))
        assert result.total_incidents == 1
        assert result.records_left_out["maib"] == {
            "not_parsed": 2,
            "no_identifier": 0,
            "invalid_count": 0,
        }
        assert result.data.attrs["records_left_out"] == result.records_left_out

    def test_records_without_identifier_are_counted(self, monkeypatch):
        original = MAIBImporter.parse_record

        def drop_one_id(self, raw):
            parsed = original(self, raw)
            if parsed and parsed["source_incident_id"] == "2020-001":
                parsed["source_incident_id"] = ""
            return parsed

        monkeypatch.setattr(MAIBImporter, "parse_record", drop_one_id)
        result = _maib_query()
        assert result.records_left_out["maib"] == {
            "not_parsed": 0,
            "no_identifier": 1,
            "invalid_count": 0,
        }


class TestSeverityAverage:
    def test_mean_leaves_out_unknown_and_says_how_many(self):
        analyzer = CrossDatabaseAnalyzer(allow_synthetic=True)
        data = pd.DataFrame(
            {
                "source": ["maib"] * 3,
                "incident_id": ["a", "b", "c"],
                "date": ["2020-01-01"] * 3,
                "incident_type": ["collision"] * 3,
                "vessel_type": ["cargo"] * 3,
                "region": ["north_sea"] * 3,
                "severity": ["fatal", "moderate", None],
            }
        )
        table = analyzer.correlations(data)["incident_type_severity"]
        row = table.set_index("incident_type").loc["collision"]
        assert row["mean_severity_score"] == pytest.approx(3.5)  # (5 + 2) / 2
        assert row["incidents"] == 3
        assert row["severity_unknown"] == 1
