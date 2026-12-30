# ABOUTME: Unit tests for BSEEIncInvImporter (incident investigation raw data importer)
# ABOUTME: Tests normalize_row, parse_date, map_accident_type, map_severity

"""
Tests for worldenergydata.hse.importers.bsee_incinv_importer

Tests the incident investigation file importer which reads
mv_acc_investigations.txt and maps to HSEIncident-compatible dicts.
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

project_root = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(project_root / "src"))

from worldenergydata.hse.importers.bsee_incinv_importer import (
    ACCIDENT_SEVERITY_MAP,
    ACCIDENT_TYPE_MAP,
    BSEEIncInvImporter,
)


@pytest.fixture
def importer(tmp_path):
    """Create importer with a temp data directory."""
    return BSEEIncInvImporter(data_dir=str(tmp_path))


class TestParseDate:
    """Tests for _parse_date method."""

    def test_parse_mdy_format(self, importer):
        """Should parse M/D/YYYY format."""
        result = importer._parse_date("12/19/2009", None)
        assert result == datetime(2009, 12, 19)

    def test_parse_mdy_with_military_time(self, importer):
        """Should parse date with military time."""
        result = importer._parse_date("12/19/2009", "8:05")
        assert result == datetime(2009, 12, 19, 8, 5)

    def test_parse_iso_format(self, importer):
        """Should parse YYYY-MM-DD format."""
        result = importer._parse_date("2009-12-19", None)
        assert result == datetime(2009, 12, 19)

    def test_parse_none_date(self, importer):
        """Should return None for None input."""
        assert importer._parse_date(None, None) is None

    def test_parse_nan_date(self, importer):
        """Should return None for 'nan' string."""
        assert importer._parse_date("nan", None) is None

    def test_parse_invalid_date(self, importer):
        """Should return None for unparseable date."""
        assert importer._parse_date("not-a-date", None) is None

    def test_parse_nan_time_ignored(self, importer):
        """Should parse date but ignore 'nan' time."""
        result = importer._parse_date("12/19/2009", "nan")
        assert result == datetime(2009, 12, 19)

    def test_parse_invalid_time_keeps_date(self, importer):
        """Should keep date even if time parsing fails."""
        result = importer._parse_date("12/19/2009", "invalid")
        assert result == datetime(2009, 12, 19)


class TestMapAccidentType:
    """Tests for _map_accident_type method."""

    def test_pollution_maps_to_spill(self, importer):
        """Pollution should map to 'spill'."""
        assert importer._map_accident_type("pollution") == "spill"

    @pytest.mark.parametrize(
        "label",
        [
            "fire",
            "blowout",
            "major fire and explosion",
            "falling object",
            "unlisted",
            "No injury",
            "RW/JTX",
        ],
    )
    def test_event_alone_does_not_establish_type(self, importer, label):
        assert importer._map_accident_type(label) == "unknown"

    def test_equipment_failure_requires_explicit_evidence(self, importer):
        assert importer._map_accident_type("- Equipment Failure") == "equipment_failure"
        assert importer._map_accident_type("- Crane") == "unknown"

    def test_component_failure_requires_affirmative_evidence(self, importer):
        for label in (
            "- Crane - Dropped Object",
            "- Crane Boom",
            "- Structural Damage",
            "- Failure to bleed gas",
            "- Failed Communication",
            "- Crane operator failed to stop",
            "- Crane failure drill",
            "- Operator on crane broke wrist",
            "- No evidence of drawworks failure",
            "- Not a crane failure",
            "- Fire without hydraulic pump seal failure",
            "- Non-crane failure",
        ):
            assert importer._map_accident_type(label) == "unknown"
        assert (
            importer._map_accident_type("- No injury - Hydraulic pump seal failure")
            == "equipment_failure"
        )

    def test_component_failure_preserves_injury_and_spill_priority(self, importer):
        for event in (
            "- Top Drive Quill Shaft Failure",
            "- Motor on shale shaker failed",
            "- Slip Joint Packer failure",
            "- Pressure Regulator Failure",
            "- Wellhead failure",
            "- Mooring Failure",
            "- Failure of ball valve",
            "- Master manual valve failure",
            "- Eline failure - corrosion",
        ):
            assert importer._map_accident_type(event) == "equipment_failure"
            assert importer._map_accident_type(event + " - Pollution") == "spill"
            assert importer._map_accident_type("- Gas Release " + event) == "spill"
            injury = event + " - Spill - RW/JT (1-3 days)"
            assert importer._map_accident_type(injury) == "injury"
            assert importer._map_severity(injury) == "recordable"

    def test_spill_among_other_events(self, importer):
        assert importer._map_accident_type("- Fire - Spill") == "spill"

    def test_fatality_maps_to_injury(self, importer):
        """Fatality should map to 'injury'."""
        assert importer._map_accident_type("fatality") == "injury"

    def test_injury_maps_to_injury(self, importer):
        """Injury should map to 'injury'."""
        assert importer._map_accident_type("injury") == "injury"

    def test_h2s_release_maps_to_spill(self, importer):
        """H2S release should map to 'spill'."""
        assert importer._map_accident_type("h2s release") == "spill"

    def test_release_requires_explicit_evidence(self, importer):
        for label in (
            "- H2S detected excess of 20 ppm",
            "- No gas release",
            "- Fire without release of H2S",
            "- No evidence of underwater gas release",
            "- Gas releases",
        ):
            assert importer._map_accident_type(label) == "unknown"
        assert (
            importer._map_accident_type("- No injury - Underwater gas release")
            == "spill"
        )

    def test_release_and_crane_failure_respect_injury_precedence(self, importer):
        events = "- Crane Failure - Shutdown from Gas Release"
        assert importer._map_accident_type(events) == "spill"
        assert (
            importer._map_accident_type(events + " - Required Evacuation") == "injury"
        )
        assert importer._map_accident_type("- LTA " + events) == "injury"
        assert importer._map_severity("- LTA " + events) == "lost_time"

    def test_all_mapped_types_are_valid(self, importer):
        """All mapped values should be valid HSEIncident incident_type enums."""
        valid = {"injury", "spill", "equipment_failure", "violation"}
        for mapped in ACCIDENT_TYPE_MAP.values():
            assert mapped in valid


class TestMapSeverity:
    """Tests for _map_severity method."""

    def test_fatality_severity(self, importer):
        """Fatality should map to 'fatality' severity."""
        assert importer._map_severity("fatality") == "fatality"

    @pytest.mark.parametrize(
        "label",
        [
            "blowout",
            "gas release",
            "completely_unknown",
            "fire",
            "explosion",
            "collision",
            "loss of well control",
            "crane",
            "falling object",
            "h2s release",
            "structural damage",
            "capsize",
            "helicopter",
            "injury",
            "No injury",
            "Other Injury",
            "RW/JTX",
            "Spill",
        ],
    )
    def test_no_reported_severity(self, importer, label):
        assert importer._map_severity(label) == "unknown"

    @pytest.mark.parametrize(
        "label,expected",
        [
            ("- Crane - RW/JT (1-3 days)", "recordable"),
            ("- rw/jt (>3 days) - Other Lifting Device", "recordable"),
            ("- Pollution - RW/JT", "recordable"),
            ("- RW/JT - LTA - Crane", "lost_time"),
            ("- Spill - RW/JT - LTA - Fatality", "fatality"),
        ],
    )
    def test_restricted_work_precedence(self, importer, label, expected):
        assert importer._map_accident_type(label) == "injury"
        assert importer._map_severity(label) == expected

    @pytest.mark.parametrize(
        "label,expected",
        [
            ("- FATALITY-USCG jurisdiction", "fatality"),
            (
                "- RW/JT (1-3 days) - Required Evacuation - Required evacuation-LTA>3days",
                "lost_time",
            ),
            ("- LTA (1-3) days-Fatality", "fatality"),
            ("- RW/JT–LTA (>3 days)", "lost_time"),
            ("- Required Evacuation", "unknown"),
            ("- Required Evacuation - Injury to person", "unknown"),
            ("- Required Evacuation - Crane", "unknown"),
        ],
    )
    def test_reported_injury_categories(self, importer, label, expected):
        assert importer._map_accident_type(label) == "injury"
        assert importer._map_severity(label) == expected

    def test_only_personnel_evacuation_implies_injury(self, importer):
        assert importer._map_accident_type("- Platform Evacuation") == "unknown"
        assert importer._map_accident_type("- Required Evacuation") == "injury"
        assert importer._map_severity("- Required Evacuation") == "unknown"

    @pytest.mark.parametrize("label", ["- Non-fatality", "No-injury"])
    def test_negated_hyphenated_word_is_not_a_category(self, importer, label):
        assert importer._map_accident_type(label) == "unknown"
        assert importer._map_severity(label) == "unknown"

    def test_all_mapped_severities_are_valid(self, importer):
        """All mapped severity values should be valid enum values."""
        valid = {"fatality", "lost_time", "recordable", "near_miss", "minor"}
        for mapped in ACCIDENT_SEVERITY_MAP.values():
            assert mapped in valid


class TestNormalizeRow:
    """Tests for _normalize_row method."""

    def test_normalize_pollution_row(self, importer):
        """Should normalize a pollution incident row."""
        row = pd.Series(
            {
                "DATE_OCCURRED": "12/19/2009",
                "MILITARY_TIME": "8:05",
                "LEASE_NUMBER": "G15610",
                "AREA_BLOCK": "GC 782",
                "ACCIDENT_TYPE": "- Pollution ",
                "PANEL_DISTRICT": "DISTRICT",
                "STATUS": "Complete",
            }
        )
        result = importer._normalize_row(row, 0)
        assert result is not None
        assert result["bsee_incident_id"] == "INCINV-20091219-G15610-0"
        assert result["incident_type"] == "spill"
        assert result["severity"] == "unknown"
        assert result["investigation_status"] == "Complete"

    def test_normalize_fatality_row(self, importer):
        """Should normalize a fatality incident row."""
        row = pd.Series(
            {
                "DATE_OCCURRED": "3/15/2020",
                "MILITARY_TIME": "14:30",
                "LEASE_NUMBER": "G99999",
                "AREA_BLOCK": "MC 100",
                "ACCIDENT_TYPE": "- Fatality ",
                "PANEL_DISTRICT": "DISTRICT",
                "STATUS": "Complete",
            }
        )
        result = importer._normalize_row(row, 5)
        assert result is not None
        assert result["incident_type"] == "injury"
        assert result["severity"] == "fatality"
        assert result["bsee_incident_id"] == "INCINV-20200315-G99999-5"

    def test_normalize_row_with_bad_date_returns_none(self, importer):
        """Should return None for row with unparseable date."""
        row = pd.Series(
            {
                "DATE_OCCURRED": "invalid",
                "MILITARY_TIME": "",
                "LEASE_NUMBER": "G15610",
                "AREA_BLOCK": "GC 782",
                "ACCIDENT_TYPE": "- Pollution ",
                "PANEL_DISTRICT": "DISTRICT",
                "STATUS": "Complete",
            }
        )
        result = importer._normalize_row(row, 0)
        assert result is None

    def test_normalize_row_with_missing_fields(self, importer):
        """Should handle missing optional fields gracefully."""
        row = pd.Series(
            {
                "DATE_OCCURRED": "12/19/2009",
                "MILITARY_TIME": "",
                "LEASE_NUMBER": "",
                "AREA_BLOCK": "",
                "ACCIDENT_TYPE": "- Fire ",
                "PANEL_DISTRICT": "",
                "STATUS": "",
            }
        )
        result = importer._normalize_row(row, 0)
        assert result is not None
        assert result["lease_number"] is None
        assert result["block_number"] is None


class TestLoadFromFile:
    """Tests for load method with actual file data."""

    def test_load_from_small_fixture(self, tmp_path):
        """Should load and normalize a small fixture file."""
        # Create fixture file
        incinv_dir = tmp_path / "IncInvRawData"
        incinv_dir.mkdir()
        fixture_file = incinv_dir / "mv_acc_investigations.txt"
        fixture_file.write_text(
            '"DATE_OCCURRED","MILITARY_TIME","LEASE_NUMBER","AREA_BLOCK",'
            '"ACCIDENT_TYPE","PANEL_DISTRICT","STATUS"\n'
            '12/19/2009,"8:05","G15610","GC 782","- Pollution ","DISTRICT","Complete"\n'
            '10/16/2013,"8:30","G15610","GC 782","- Fatality ","DISTRICT","Complete"\n'
            '3/1/2020,"10:00","G20000","MC 100","- Fire ","DISTRICT","In Progress"\n'
        )

        importer = BSEEIncInvImporter(data_dir=str(tmp_path))
        records = importer.load()

        assert len(records) == 3
        assert records[0]["incident_type"] == "spill"
        assert records[1]["incident_type"] == "injury"
        assert records[1]["severity"] == "fatality"
        assert records[2]["incident_type"] == "unknown"

    def test_load_file_not_found_raises(self, tmp_path):
        """Should raise FileNotFoundError for missing data file."""
        importer = BSEEIncInvImporter(data_dir=str(tmp_path))
        with pytest.raises(FileNotFoundError):
            importer.load()


def test_accident_mappers_reject_invalid_labels(importer):
    for classify in (importer._map_accident_type, importer._map_severity):
        for bad in (
            "",
            " - ",
            "NaN",
            "– NaN",
            "– False",
            "NaT",
            "N/A",
            "2024-01-15T12:00:00Z",
            "- None",
            "Fire\nRW/JT",
            "123",
            "LTA\x00",
            None,
            True,
            np.bool_(True),
            np.ma.masked,
            float("nan"),
            np.int32(1),
            timedelta(days=1),
            np.timedelta64(1, "ns"),
            datetime(2024, 1, 15),
            np.datetime64("2024-01-15"),
            1j,
        ):
            with pytest.raises((TypeError, ValueError)):
                classify(bad)
