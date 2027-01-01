"""Every incident importer rejects an ID already accepted in the same run.

The database cannot see a record until its batch commits, so an importer
whose ``is_duplicate`` only queried the database let a repeated ID into the
batch, and the unique constraint then failed the whole batch (found with the
MISLE receipt check, #153).
"""

from __future__ import annotations

import importlib
from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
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


@pytest.mark.parametrize("suffix", ["", ",   "], ids=["omitted", "whitespace"])
def test_blank_imo_references_count_fatalities_once(tmp_path, test_session, suffix):
    source = tmp_path / "imo.csv"
    row = "2025-04-01,Alpha,Collision,40,-60,3"
    source.write_text(
        "DATE,VESSEL_NAME,CASUALTY_TYPE,LATITUDE,LONGITUDE,FATALITIES,REFERENCE\n"
        f"{row},\n{row}{suffix}\n"
    )
    stats = IMOGISISImporter(source, test_session).import_data()
    fatalities = sum(row.fatalities for row in test_session.query(Incident))
    assert (stats["imported"], stats["duplicates"], fatalities) == (1, 1, 3)


def test_imo_replay_ignores_blank_columns_but_keeps_source_details(
    tmp_path, test_session
):
    source = tmp_path / "imo.csv"
    # A source field outside the standard mappings distinguishes the casualties.
    source.write_text(
        "DATE,VESSEL_NAME,FATALITIES,EVENT DETAIL\n"
        "2025-04-01,Alpha,3,Port\n"
        "2025-04-01,Alpha,3,Starboard\n"
    )
    assert IMOGISISImporter(source, test_session).import_data()["imported"] == 2
    source.write_text(
        "REFERENCE,EVENT DETAIL,FATALITIES,VESSEL_NAME,DATE,NOTES\n"
        ",Starboard,3,Alpha,2025-04-01,  \n"
        ",Port,3,Alpha,2025-04-01,\n"
    )
    stats = IMOGISISImporter(source, test_session).import_data()
    assert (stats["imported"], stats["duplicates"]) == (0, 2)
    assert sorted(row.fatalities for row in test_session.query(Incident)) == [3, 3]


@pytest.mark.parametrize(
    "value",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        np.int32(3),
        timedelta(days=1),
        np.timedelta64(1, "D"),
        datetime(2025, 4, 1),
        np.datetime64("2025-04-01"),
        1 + 2j,
        "bad\x00text",
    ],
)
def test_imo_rejects_invalid_csv_cells(tmp_path, test_session, value):
    importer = IMOGISISImporter(tmp_path / "imo.csv", test_session)
    for field in (
        "REFERENCE",
        "DATE",
        "FATALITIES",
        "DEATHS",
        "TIME",
        "POSITION",
        "EVENT DETAIL",
    ):
        assert importer.parse_record({"DATE": "2025-04-01", field: value}) is None


@pytest.mark.parametrize(
    "field, value",
    [
        ("FATALITIES", "three"),
        ("REFERENCE", "NaN"),
        (None, "unlabelled"),
    ],
)
def test_imo_rejects_malformed_fields(tmp_path, test_session, field, value):
    importer = IMOGISISImporter(tmp_path / "imo.csv", test_session)
    raw = {"DATE": "2025-04-01", "REFERENCE": "MAR1", field: value}
    assert importer.parse_record(raw) is None


@pytest.mark.parametrize("date", ["NaN", "12:30", "bad date"])
def test_invalid_imo_date_rolls_back_pending_casualties(tmp_path, test_session, date):
    source = tmp_path / "imo.csv"
    source.write_text(f"DATE,VESSEL_NAME\n2025-04-01,Alpha\n{date},Beta\n")
    with pytest.raises(ValueError, match="incident date"):
        IMOGISISImporter(source, test_session).import_data()
    assert test_session.query(Incident).count() == 0
    assert test_session.query(Vessel).count() == 0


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


@pytest.mark.parametrize(
    "first, second",
    [
        ("3", "3.0"),
        ("3", "03"),
        ("3", "3 "),
        ("3", " 3e0"),
    ],
)
def test_equivalent_imo_fatality_spellings_count_once(
    tmp_path, test_session, first, second
):
    header = "DATE,VESSEL_NAME,CASUALTY_TYPE,LATITUDE,LONGITUDE,FATALITIES\n"
    source = tmp_path / "imo.csv"
    source.write_text(
        f"{header}2025-04-01,Alpha,Collision,40,-60,{first}\n"
        f"2025-04-01,Alpha,Collision,40,-60,{second}\n"
    )
    stats = IMOGISISImporter(source, test_session).import_data()
    fatalities = sum(row.fatalities for row in test_session.query(Incident))
    assert (stats["imported"], stats["duplicates"], fatalities) == (1, 1, 3)
    # A separate replay of the other spelling is also a duplicate.
    source.write_text(f"{header} 2025-04-01 ,Alpha,Collision,40.0,-60.00,{second}\n")
    replay = IMOGISISImporter(source, test_session).import_data()
    assert (replay["imported"], replay["duplicates"]) == (0, 1)
    assert test_session.query(Incident).count() == 1


def test_equivalent_imo_coordinates_and_zero_signs_count_once(tmp_path, test_session):
    source = tmp_path / "imo.csv"
    source.write_text(
        "DATE,LATITUDE,LONGITUDE,FATALITIES,INJURIES\n"
        "2025-04-01,0,-60.5,0,1\n"
        "2025-04-01,-0.0,-60.50000,-0,01\n"
    )
    stats = IMOGISISImporter(source, test_session).import_data()
    assert (stats["imported"], stats["duplicates"]) == (1, 1)


@pytest.mark.parametrize(
    "first, second",
    [
        ("90,-60", "90.00000006,-60"),  # rounds to 90.0000000, then clamped
        ("90,-60", "95,-60"),
        ("-90,-60", "-91,-60"),
        ("40,180", "40,181"),
        ("40,-180", "40,-180.5"),
    ],
)
def test_imo_coordinates_clamped_to_a_limit_count_once(
    tmp_path, test_session, first, second
):
    # The cleaner stores an out-of-range coordinate as the limit itself.
    header = "DATE,VESSEL_NAME,CASUALTY_TYPE,LATITUDE,LONGITUDE,FATALITIES\n"
    source = tmp_path / "imo.csv"
    source.write_text(
        f"{header}2025-04-01,Alpha,Collision,{first},3\n"
        f"2025-04-01,Alpha,Collision,{second},3\n"
    )
    stats = IMOGISISImporter(source, test_session).import_data()
    fatalities = sum(row.fatalities for row in test_session.query(Incident))
    assert (stats["imported"], stats["duplicates"], fatalities) == (1, 1, 3)
    # The partner in a separate import is a duplicate too.
    source.write_text(f"{header}2025-04-01,Alpha,Collision,{second},3\n")
    replay = IMOGISISImporter(source, test_session).import_data()
    assert (replay["imported"], replay["duplicates"]) == (0, 1)


@pytest.mark.parametrize(
    "second",
    [
        "2025-04-01,Alpha,Collision,40,-60,4,Port",  # different fatality count
        "2025-04-01,Alpha,Collision,40.5,-60,3,Port",  # different position
        "2025-04-01,Alpha,Collision,40,-60,3,port",  # unmapped detail, case
        "2025-04-01,Alpha,Collision,40,-60,3,03",  # unmapped text kept as text
    ],
)
def test_substantive_imo_differences_stay_distinct(tmp_path, test_session, second):
    source = tmp_path / "imo.csv"
    source.write_text(
        "DATE,VESSEL_NAME,CASUALTY_TYPE,LATITUDE,LONGITUDE,FATALITIES,EVENT DETAIL\n"
        f"2025-04-01,Alpha,Collision,40,-60,3,Port\n{second}\n"
    )
    stats = IMOGISISImporter(source, test_session).import_data()
    assert (stats["imported"], stats["duplicates"]) == (2, 0)


@pytest.mark.parametrize("value", ["inf", "-inf", "1e400", "nan", "NaN"])
def test_imo_rejects_non_finite_counts_and_coordinates(tmp_path, test_session, value):
    importer = IMOGISISImporter(tmp_path / "imo.csv", test_session)
    for field in ("FATALITIES", "INJURIES", "MISSING", "LATITUDE", "LONGITUDE"):
        assert importer.parse_record({"DATE": "2025-04-01", field: value}) is None


def _import_fatalities(source, session, text):
    source.write_text(text)
    stats = IMOGISISImporter(source, session).import_data()
    total = sum(row.fatalities for row in session.query(Incident))
    return stats["imported"], stats["duplicates"], total


@pytest.mark.parametrize(
    "first, second",
    [
        ('"40,-60"', '"40.0, -60.00"'),
        ('"40 00 N, 060 00 W"', '"40,-60"'),
        ('"40 00 N, 060 00 W"', '"40.0000000; -60"'),
    ],
)
def test_equivalent_imo_positions_count_once(tmp_path, test_session, first, second):
    header = "DATE,VESSEL_NAME,CASUALTY_TYPE,FATALITIES,POSITION\n"
    row = "2025-04-01,Alpha,Collision,3,"
    source = tmp_path / "imo.csv"
    text = f"{header}{row}{first}\n{row}{second}\n"
    assert _import_fatalities(source, test_session, text) == (1, 1, 3)
    # A separate replay of either spelling is a duplicate too.
    for spelling in (first, second):
        text = f"{header}{row}{spelling}\n"
        assert _import_fatalities(source, test_session, text) == (0, 1, 3)


def test_imo_position_matches_separate_coordinate_columns(tmp_path, test_session):
    source = tmp_path / "imo.csv"
    text = 'DATE,VESSEL_NAME,FATALITIES,POSITION\n2025-04-01,Alpha,3,"40,-60"\n'
    assert _import_fatalities(source, test_session, text) == (1, 0, 3)
    text = "DATE,VESSEL_NAME,FATALITIES,LATITUDE,LONGITUDE\n2025-04-01,Alpha,3,40,-60\n"
    assert _import_fatalities(source, test_session, text) == (0, 1, 3)


@pytest.mark.parametrize(
    "second",
    ['"40.5,-60"', '"40,-60.5"', '"40 30 N, 060 00 W"', '"40 00 S, 060 00 W"'],
)
def test_different_imo_positions_stay_distinct(tmp_path, test_session, second):
    header = "DATE,VESSEL_NAME,FATALITIES,POSITION\n"
    source = tmp_path / "imo.csv"
    text = f'{header}2025-04-01,Alpha,3,"40,-60"\n2025-04-01,Alpha,3,{second}\n'
    assert _import_fatalities(source, test_session, text) == (2, 0, 6)


@pytest.mark.parametrize(
    "old, new",
    [
        ("FATALITIES", "DEATHS"),
        ("DATE", "INCIDENT_DATE"),
        ("LATITUDE", "LAT"),
        ("VESSEL_NAME", "SHIP_NAME"),
    ],
)
def test_imo_replay_with_an_equivalent_alias_counts_once(
    tmp_path, test_session, old, new
):
    header = "DATE,VESSEL_NAME,LATITUDE,LONGITUDE,FATALITIES"
    source = tmp_path / "imo.csv"
    text = f"{header}\n2025-04-01,Alpha,40,-60,3\n"
    assert _import_fatalities(source, test_session, text) == (1, 0, 3)
    text = f"{header.replace(old, new)}\n2025-04-01,Alpha,40,-60,3\n"
    assert _import_fatalities(source, test_session, text) == (0, 1, 3)


def test_imo_shadowed_alias_stays_a_substantive_field(tmp_path, test_session):
    # DEATHS wins as fatalities; a differing FATALITIES cell is still kept.
    source = tmp_path / "imo.csv"
    text = "DATE,VESSEL_NAME,DEATHS\n2025-04-01,Alpha,3\n"
    assert _import_fatalities(source, test_session, text) == (1, 0, 3)
    text = "DATE,VESSEL_NAME,FATALITIES,DEATHS\n2025-04-01,Alpha,4,3\n"
    assert _import_fatalities(source, test_session, text) == (1, 0, 6)


def test_imo_unmapped_header_named_like_a_field_stays_distinct(tmp_path, test_session):
    # A raw header spelled as a canonical name is not that field.
    importer = IMOGISISImporter(tmp_path / "imo.csv", test_session)
    plain = importer.parse_record({"DATE": "2025-04-01", "FATALITIES": "3"})
    odd = importer.parse_record({"DATE": "2025-04-01", "fatalities": "3"})
    assert plain["source_incident_id"] != odd["source_incident_id"]


@pytest.mark.parametrize(
    "columns, first, equivalent, different",
    [
        ("TIME", "2025-04-01 12:30", "2025-04-01 12:30:00", "2025-04-01 12:31"),
        ("TIME", "12:30", "12:30:00", "12:31"),
        (
            "POSITION,LATITUDE,LONGITUDE",
            '"40,-60",40,-60',
            '"40.0, -60.00",40,-60',
            '"41,-60",40,-60',
        ),
        (
            "POSITION,LATITUDE,LONGITUDE",
            '"41,-60",40,-60',
            '"41 00 N, 060 00 W",40,-60',
            '"41,-61",40,-60',
        ),
        ("POSITION,LONGITUDE", '"40,-60",-60', '"40.0,-60.00",-60.0', '"40,-60",-61'),
        ("FATALITIES,DEATHS", "3,3", "3.0,3", "4,3"),
        ("INJURIES,INJURED", "4,3", "04.0,3", "5,3"),
    ],
    ids=[
        "timestamp",
        "clock",
        "position",
        "conflicting-position",
        "longitude-only",
        "count",
        "conflicting-count",
    ],
)
def test_imo_equivalent_sources_count_once(
    tmp_path, test_session, columns, first, equivalent, different
):
    source = tmp_path / "imo.csv"
    header = f"DATE,VESSEL_NAME,{columns}\n"
    row = "2025-04-01,Alpha,"
    if "FATALITIES" not in columns:
        header = f"DATE,VESSEL_NAME,FATALITIES,{columns}\n"
        row += "3,"
    text = f"{header}{row}{first}\n{row}{equivalent}\n"
    assert _import_fatalities(source, test_session, text) == (1, 1, 3)
    replay = f"{header}{row}{equivalent}\n"
    assert _import_fatalities(source, test_session, replay) == (0, 1, 3)
    distinct = f"{header}{row}{different}\n"
    assert _import_fatalities(source, test_session, distinct) == (1, 0, 6)


def test_imo_redundant_columns_match_omitted_columns(tmp_path, test_session):
    source = tmp_path / "imo.csv"
    text = "DATE,DEATHS,LATITUDE,LONGITUDE\n2025-04-01,3,40,-60\n"
    assert _import_fatalities(source, test_session, text) == (1, 0, 3)
    header = "DATE,DEATHS,LATITUDE,LONGITUDE,FATALITIES,POSITION\n"
    row = "2025-04-01,3,40,-60,03,"
    replay = f'{header}{row}"40,-60"\n'
    assert _import_fatalities(source, test_session, replay) == (0, 1, 3)
    details = f"{header}{row}Harbour\n{row}Offshore\n"
    assert _import_fatalities(source, test_session, details) == (2, 0, 9)


@pytest.mark.parametrize(
    "field, value",
    [
        ("TIME", "NaN"),
        ("TIME", "25:61"),
        ("FATALITIES", "three"),
        ("FATALITIES", "1e400"),
    ],
)
def test_imo_invalid_time_or_shadowed_count_is_rejected(
    tmp_path, test_session, field, value
):
    importer = IMOGISISImporter(tmp_path / "imo.csv", test_session)
    assert (
        importer.parse_record({"DATE": "2025-04-01", "DEATHS": "3", field: value})
        is None
    )


@pytest.mark.parametrize(
    "column, matching, conflicting",
    [("LATITUDE", "40", "41"), ("LONGITUDE", "-60", "-61")],
)
def test_imo_partial_coordinate_replay(
    tmp_path, test_session, column, matching, conflicting
):
    source = tmp_path / "imo.csv"
    header = f"DATE,VESSEL_NAME,FATALITIES,POSITION,{column}\n"
    row = '2025-04-01,Alpha,3,"40,-60"'
    # Import the partial row first so a duplicate cannot hide a missing coordinate.
    text = f"{header}{row},{matching}\n{row},\n"
    assert _import_fatalities(source, test_session, text) == (1, 1, 3)
    location = test_session.query(Location).one()
    assert (location.latitude, location.longitude) == (40, -60)
    for value in ("", matching):
        replay = f"{header}{row},{value}\n"
        assert _import_fatalities(source, test_session, replay) == (0, 1, 3)

    distinct = f"{header}{row},{conflicting}\n"
    assert _import_fatalities(source, test_session, distinct) == (1, 0, 6)
    # Don't manufacture a pair from disagreeing sources.
    conflict = (
        test_session.query(Location)
        .filter(Location.location_id != location.location_id)
        .one()
    )
    expected = (41, None) if column == "LATITUDE" else (None, -61)
    assert (conflict.latitude, conflict.longitude) == expected


@pytest.mark.parametrize(
    "old, new, winner, first, different",
    [
        (
            "TIME_OF_OCCURRENCE",
            "TIME OF OCCURRENCE",
            "TIME",
            "12:30,12:31",
            "12:29,12:31",
        ),
        (
            "DATE_OF_OCCURRENCE",
            "DATE OF OCCURRENCE",
            "DATE",
            "2025-04-02,2025-04-01",
            "2025-04-03,2025-04-01",
        ),
        ("LONGITUDE", "LON", "LONG", "-60,-61", "-62,-61"),
    ],
)
def test_imo_conflicting_alias_replay(
    tmp_path, test_session, old, new, winner, first, different
):
    source = tmp_path / "imo.csv"
    header, row = "VESSEL_NAME,FATALITIES,", "Alpha,3,"
    if winner != "DATE":
        header += "DATE,"
        row += "2025-04-01,"
    original = f"{header}{old},{winner}\n{row}{first}\n"
    assert _import_fatalities(source, test_session, original) == (1, 0, 3)
    replay = f"{header}{new},{winner}\n{row}{first}\n"
    assert _import_fatalities(source, test_session, replay) == (0, 1, 3)
    distinct = f"{header}{new},{winner}\n{row}{different}\n"
    assert _import_fatalities(source, test_session, distinct) == (1, 0, 6)


def test_imo_multiple_conflicts_keep_distinct_values_and_unmapped_fields(
    tmp_path, test_session
):
    importer = IMOGISISImporter(tmp_path / "imo.csv", test_session)
    row = {"DATE": "2025-04-01", "LONGITUDE": "-60", "LON": "-61", "LONG": "-62"}
    key = importer.parse_record(row)["source_incident_id"]
    swapped = dict(row, LONGITUDE="-61", LON="-60")
    assert importer.parse_record(swapped)["source_incident_id"] == key
    for changed in (
        dict(row, LONGITUDE="-63"),
        dict(row, LON="-63"),
        dict(row, LONG="-61", LON="-62"),
        dict(row, longitude="-60"),
    ):
        assert importer.parse_record(changed)["source_incident_id"] != key
