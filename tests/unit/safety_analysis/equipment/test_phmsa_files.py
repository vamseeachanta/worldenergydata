"""PHMSA incident files of the four pipeline systems.

Every record is synthetic and nothing is fetched. The headers use the agency's
column names; gas distribution and LNG files have no ON_OFF_SHORE column.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import os
import zipfile

import openpyxl
import pytest

from worldenergydata.safety_analysis.equipment import SourceFile, build_table
from worldenergydata.safety_analysis.equipment.__main__ import load_sources, main
from worldenergydata.safety_analysis.equipment.classify import (
    classify_records,
    phmsa_cause_is_known,
    phmsa_item,
)
from worldenergydata.safety_analysis.equipment.phmsa_files import (
    LAYOUT_AGENCY,
    LAYOUT_CURATED,
    PHMSA_SYSTEMS,
    PhmsaFileError,
    find_sources,
    read_file,
    sha256_of,
)
from worldenergydata.safety_analysis.equipment.table import (
    phmsa_systems,
    read_csv,
    summarise,
    write_csv,
    write_summary,
)
from worldenergydata.safety_analysis.equipment.taxonomy import (
    BASIS_NONE,
    ITEMS_INVOLVED,
    NOT_STATED,
)

URL = "https://example.org/flagged.zip"
HL, GT, GD, LNG = PHMSA_SYSTEMS
FILES = {
    HL: "hl2010toPresent",
    GT: "gtggungs2010toPresent",
    GD: "gd2010toPresent",
    LNG: "lng2011toPresent",
}
OFFSHORE = "OFFSHORE PIPELINE, INCLUDING RISER AND RISER BEND"


def record(source_id: str, number: str, when: object, **over: object) -> dict:
    """A complete synthetic record: every column the system's field map names."""
    system = PHMSA_SYSTEMS[source_id]
    rec = {name: None for name in system.required + system.expected}
    rec.update(
        REPORT_NUMBER=number,
        LOCAL_DATETIME=when,
        CAUSE="CORROSION FAILURE",
        CAUSE_DETAILS="EXTERNAL CORROSION",
        IGNITE_IND="NO",
        EXPLODE_IND="NO",
    )
    rec.update(over)
    return rec


def records() -> dict[str, list[dict]]:
    day = dt.datetime
    return {
        HL: [
            record(
                HL,
                "20200001",
                day(2020, 1, 5, 7, 30),
                ON_OFF_SHORE="OFFSHORE",
                SYSTEM_PART_INVOLVED=OFFSHORE,
                ITEM_INVOLVED="PIPE",
                OFF_AREA_ACCIDENT_TYPE="SPLASH ZONE OF RISER",
            ),
            record(
                HL,
                "20200002",
                day(2021, 2, 6),
                ON_OFF_SHORE="OFFSHORE",
                SYSTEM_PART_INVOLVED=OFFSHORE,
                ITEM_INVOLVED="PIPE",
                OFF_AREA_ACCIDENT_TYPE="BELOW WATER, PIPE ON OR ABOVE SEABED",
                CAUSE=None,
                CAUSE_DETAILS=None,
            ),
        ],
        GT: [
            record(
                GT,
                "20210001",
                day(2021, 3, 7),
                ON_OFF_SHORE="ONSHORE",
                ONSHORE_STATE_ABBREVIATION="TX",
                ITEM_INVOLVED="WELD/FUSION, INCLUDING HEAT-AFFECTED ZONE",
                CAUSE="MATERIAL FAILURE OF PIPE OR WELD",
                CAUSE_DETAILS="ENVIRONMENTAL CRACKING-RELATED",
                UNINTENTIONAL_RELEASE=1250.5,
                IGNITE_IND="YES",
                FATAL=1.0,
            )
        ],
        GD: [
            record(
                GD,
                "20220001",
                day(2022, 4, 8),
                LOCATION_STATE_ABBREVIATION="OH",
                SYSTEM_PART_INVOLVED="SERVICE RISER",
                CAUSE="EXCAVATION DAMAGE",
                CAUSE_DETAILS="EXCAVATION DAMAGE BY THIRD PARTY",
                UNINTENTIONAL_RELEASE=10,
                INJURE=2,
            )
        ],
        LNG: [
            record(
                LNG,
                "20230001",
                day(2023, 5, 9),
                FACILITY_STATE="LA",
                ITEM_INVOLVED="OTHER",
                CAUSE="INCORRECT OPERATION",
                CAUSE_DETAILS="OTHER INCORRECT OPERATION",
            )
        ],
    }


def workbook(rows: list[dict]) -> bytes:
    """An agency-style workbook: an index sheet first, then the data sheet."""
    book = openpyxl.Workbook()
    book.active.title = "index"
    book.active.append(["Field", "Description"])
    sheet = book.create_sheet("data")
    sheet.append(list(rows[0]))
    for row in rows:
        sheet.append(list(row.values()))
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()


def text(rows: list[dict], encoding: str = "cp1252") -> bytes:
    def cell(value: object) -> str:
        if isinstance(value, dt.datetime):
            return value.strftime("%m/%d/%Y %H:%M")
        return "" if value is None else str(value)

    lines = ["\t".join(rows[0])]
    lines += ["\t".join(cell(v) for v in row.values()) for row in rows]
    return ("\r\n".join(lines) + "\r\n").encode(encoding)


@pytest.fixture
def folder(tmp_path):
    """The manual folder after one browser download: all systems in one ZIP."""
    manual = tmp_path / "manual"
    manual.mkdir()
    with zipfile.ZipFile(manual / "flagged.zip", "w") as archive:
        for source_id, rows in records().items():
            archive.writestr(f"{FILES[source_id]}.xlsx", workbook(rows))
        archive.writestr("hl2002to2009.xlsx", b"earlier form, never opened")
        archive.writestr("hl2010toPresentFormFields.pdf", b"%PDF")
    return manual


def sources_from(folder, tmp_path) -> list[SourceFile]:
    entries, _ = find_sources(folder, url=URL, retrieved_utc="2026-01-31T10:00:00Z")
    listing = tmp_path / "sources.json"
    listing.write_text(json.dumps(entries))
    return load_sources(listing)


# --- all four systems ----------------------------------------------------------
def test_four_systems_reach_the_table_with_counts_and_dates(folder, tmp_path):
    rows, stats = build_table(sources_from(folder, tmp_path))
    out = tmp_path / "summary.json"
    write_summary(rows, stats, out)
    systems = {s["source_id"]: s for s in json.loads(out.read_text())["phmsa_systems"]}
    assert {k: v["records"] for k, v in systems.items()} == {
        HL: 2,
        GT: 1,
        GD: 1,
        LNG: 1,
    }
    assert systems[HL]["first_date"] == "2020-01-05"
    assert systems[HL]["last_date"] == "2021-02-06"
    assert all(s["read"] and s["source_of_record"] for s in systems.values())
    assert systems[HL]["cause_blank"] == 1 and systems[HL]["offshore_risers"] == 1
    assert {r.equipment_class for r in rows} == {"pipeline"}


def test_provenance_is_kept_per_source(folder, tmp_path):
    _, stats = build_table(sources_from(folder, tmp_path))
    digest = sha256_of(folder / "flagged.zip")
    for s in stats:
        assert (s.url, s.sha256) == (URL, digest)
        assert s.retrieved_utc == "2026-01-31T10:00:00+00:00"
        assert s.retrieved_basis == "stated" and s.missing_columns == []


def test_each_mechanism_traces_to_the_coded_cause(folder, tmp_path):
    rows, _ = build_table(sources_from(folder, tmp_path))
    by_id = {r.source_record_id: r for r in rows}
    assert by_id["20210001"].mechanism == "environmental_cracking"
    assert by_id["20210001"].mechanism_source_text == (
        "MATERIAL FAILURE OF PIPE OR WELD / ENVIRONMENTAL CRACKING-RELATED"
    )
    assert by_id["20220001"].mechanism == "outside_force"
    assert by_id["20230001"].mechanism == "incorrect_operation"
    blank = by_id["20200002"]
    assert (blank.mechanism, blank.mechanism_basis) == (NOT_STATED, BASIS_NONE)
    assert all(r.mechanism_source_text for r in rows if r.mechanism != NOT_STATED)


def test_location_subclass_and_consequences(folder, tmp_path):
    rows, _ = build_table(sources_from(folder, tmp_path))
    by_id = {r.source_record_id: r for r in rows}
    assert by_id["20200001"].equipment_subclass == "offshore"
    assert by_id["20210001"].equipment_subclass == "onshore"
    # No ON_OFF_SHORE column in these two files, so nothing is claimed.
    assert by_id["20220001"].equipment_subclass == NOT_STATED
    assert by_id["20230001"].equipment_subclass == NOT_STATED
    assert [by_id[i].location for i in ("20210001", "20220001", "20230001")] == [
        "TX",
        "OH",
        "LA",
    ]
    assert by_id["20210001"].fatality and not by_id["20210001"].injury
    assert by_id["20220001"].injury and not by_id["20220001"].fatality


def test_gas_release_is_recorded_only_from_a_reported_volume(folder, tmp_path):
    rows, _ = build_table(sources_from(folder, tmp_path))
    by_id = {r.source_record_id: r for r in rows}
    assert by_id["20210001"].failure_modes == "fire;loss_of_containment"
    assert by_id["20230001"].failure_modes == "not_classified"
    assert by_id["20200002"].failure_modes == "loss_of_containment"
    assert by_id["20200001"].pollution and not by_id["20210001"].pollution


# --- item involved ----------------------------------------------------------------
@pytest.mark.parametrize(
    "source_id,fields,expected",
    [
        (HL, {"ITEM_INVOLVED": "PIPE"}, "pipe"),
        (HL, {"ITEM_INVOLVED": "VALVE"}, "valve"),
        (GT, {"ITEM_INVOLVED": "WELD, INCLUDING HEAT-AFFECTED ZONE"}, "weld"),
        (HL, {"ITEM_INVOLVED": "PUMP"}, "other"),
        (HL, {}, NOT_STATED),
        # The offshore pipeline category covers line pipe too: not a riser by itself.
        (HL, {"SYSTEM_PART_INVOLVED": OFFSHORE, "ITEM_INVOLVED": "PIPE"}, "pipe"),
        (HL, {"SYSTEM_PART_INVOLVED": OFFSHORE}, NOT_STATED),
        (
            GT,
            {
                "ITEM_INVOLVED": "PIPE",
                "OFF_AREA_ACCIDENT_TYPE": "PORTION OF RISER OUTSIDE OF SPLASH ZONE",
            },
            "riser",
        ),
        (GD, {"SYSTEM_PART_INVOLVED": "SERVICE RISER"}, "service_riser"),
        (GD, {"SYSTEM_PART_INVOLVED": "MAIN"}, "other"),
    ],
)
def test_item_involved(source_id, fields, expected):
    assert phmsa_item(fields, source_id)[0] == expected
    assert expected in ITEMS_INVOLVED


def test_item_is_written_counted_and_read_back(folder, tmp_path):
    rows, _ = build_table(sources_from(folder, tmp_path))
    write_csv(rows, tmp_path / "t.csv")
    assert read_csv(tmp_path / "t.csv") == rows
    assert summarise(rows)["by_item_involved"] == {
        "other": 1,
        "pipe": 1,
        "riser": 1,
        "service_riser": 1,
        "weld": 1,
    }
    riser = next(r for r in rows if r.item_involved == "riser")
    assert riser.item_source_text == f"{OFFSHORE} / PIPE / SPLASH ZONE OF RISER"


# --- file layouts -------------------------------------------------------------------
@pytest.mark.parametrize("encoding", ["cp1252", "utf-8-sig"])
def test_tab_separated_text_reads_like_the_workbook(tmp_path, encoding):
    rows = records()[HL]
    rows[0]["ITEM_INVOLVED"] = "PIPE \u2013 BODY"
    path = tmp_path / "hl2010toPresent.txt"
    path.write_bytes(text(rows, encoding))
    got, layout, missing = read_file(path, HL)
    assert (layout, missing, len(got)) == (LAYOUT_AGENCY, [], 2)
    assert got[0]["ITEM_INVOLVED"] == "PIPE \u2013 BODY"
    (first, _) = classify_records(HL, got)
    assert first.date == "2020-01-05"


def test_missing_required_column_is_refused(tmp_path):
    rows = records()[GT]
    del rows[0]["FATAL"]
    path = tmp_path / "gtggungs2010toPresent.xlsx"
    path.write_bytes(workbook(rows))
    with pytest.raises(PhmsaFileError, match=r"lacks required column\(s\): FATAL"):
        read_file(path, GT)


def test_missing_expected_column_is_reported_not_hidden(tmp_path):
    rows = records()[GT]
    del rows[0]["UNINTENTIONAL_RELEASE"]
    path = tmp_path / "gtggungs2010toPresent.xlsx"
    path.write_bytes(workbook(rows))
    _, stats = build_table([SourceFile(GT, path, URL, "2026-01-31")])
    assert stats[0].missing_columns == ["UNINTENTIONAL_RELEASE"]


def test_repeated_column_is_refused(tmp_path):
    path = tmp_path / "lng2011toPresent.txt"
    path.write_text("REPORT_NUMBER\tLOCAL_DATETIME\tCAUSE\tCAUSE\n1\t1/2/2020\ta\tb\n")
    with pytest.raises(PhmsaFileError, match="repeated column name"):
        read_file(path, LNG)


def test_workbook_without_a_data_sheet_is_refused(tmp_path):
    path = tmp_path / "hl2010toPresent.xlsx"
    path.write_bytes(workbook([{"Field": "x"}]))
    with pytest.raises(PhmsaFileError, match="no sheet has the columns"):
        read_file(path, HL)


def test_curated_export_is_read_but_is_not_the_source_of_record(tmp_path):
    path = tmp_path / "database.csv"
    path.write_text(
        "Report Number,Accident Date/Time,Cause Category,Cause Subcategory\n"
        "20100001,1/5/2010 7:30 AM,CORROSION,EXTERNAL\n"
    )
    rows, stats = build_table([SourceFile(HL, path, URL, "2026-01-31")])
    assert stats[0].layout == LAYOUT_CURATED and len(rows) == 1
    systems = {s["source_id"]: s for s in phmsa_systems(rows, stats)}
    assert systems[HL]["read"] and not systems[HL]["source_of_record"]
    assert not systems[GT]["read"] and systems[GT]["records"] == 0


def test_unknown_cause_category_and_bad_dates_are_listed(tmp_path):
    rows = records()[LNG] * 2
    rows = [dict(r) for r in rows]
    rows[0]["CAUSE"] = "NEW AGENCY TERM"
    rows[1]["REPORT_NUMBER"] = "20230002"
    rows[1]["LOCAL_DATETIME"] = "not a date"
    path = tmp_path / "lng2011toPresent.xlsx"
    path.write_bytes(workbook(rows))
    _, stats = build_table([SourceFile(LNG, path, URL, "2026-01-31")])
    assert stats[0].unmapped_causes == ["NEW AGENCY TERM"]
    assert stats[0].records_without_date == 1
    assert phmsa_cause_is_known("") and phmsa_cause_is_known("OTHER INCIDENT CAUSE")


# --- manual folder --------------------------------------------------------------------
def test_earlier_forms_are_listed_as_skipped(folder):
    _, skipped = find_sources(folder)
    assert skipped == ["flagged.zip!hl2002to2009.xlsx"]


def test_folder_must_hold_every_system_exactly_once(folder):
    (folder / "hl2010toPresent.txt").write_bytes(text(records()[HL]))
    with pytest.raises(PhmsaFileError, match=f"more than one file for: {HL}"):
        find_sources(folder)
    (folder / "flagged.zip").unlink()
    with pytest.raises(PhmsaFileError, match=f"no file in the folder for: {GT}"):
        find_sources(folder)


def test_retrieval_time_falls_back_to_the_file_time_and_says_so(folder):
    stamp = dt.datetime(2026, 1, 30, 23, 30, tzinfo=dt.timezone.utc).timestamp()
    os.utime(folder / "flagged.zip", (stamp, stamp))
    entries, _ = find_sources(folder)
    assert {e["retrieved_utc"] for e in entries} == {"2026-01-30T23:30:00+00:00"}
    assert {e["retrieved_basis"] for e in entries} == {"file_modified_time"}
    with pytest.raises(PhmsaFileError, match="needs a UTC offset"):
        find_sources(folder, retrieved_utc="2026-01-30T23:30:00")


def test_changed_file_is_refused(folder, tmp_path):
    sources = sources_from(folder, tmp_path)
    with zipfile.ZipFile(folder / "flagged.zip", "a") as archive:
        archive.writestr("note.txt", "changed after listing")
    with pytest.raises(ValueError, match="does not match its recorded SHA-256"):
        build_table(sources)


def test_cli_lists_the_folder_and_builds_the_table(folder, tmp_path, capsys):
    listing, out = tmp_path / "in" / "sources.json", tmp_path / "out"
    assert main(["phmsa-sources", "--folder", str(folder), "--out", str(listing)]) == 0
    assert "skipped" in capsys.readouterr().err
    assert main(["build", "--sources", str(listing), "--out-dir", str(out)]) == 0
    summary = json.loads((out / "equipment-failure-summary.json").read_text())
    assert summary["by_class"]["pipeline"]["records"] == 5
    (folder / "flagged.zip").unlink()
    assert main(["phmsa-sources", "--folder", str(folder), "--out", str(listing)]) == 2


def test_no_operator_or_facility_name_reaches_the_table(folder, tmp_path):
    rows = records()[LNG]
    rows[0].update(NAME="SYNTHETIC OPERATOR", FACILITY_NAME="SYNTHETIC PLANT")
    path = tmp_path / "lng2011toPresent.xlsx"
    path.write_bytes(workbook(rows))
    table, stats = build_table([SourceFile(LNG, path, URL, "2026-01-31")])
    write_csv(table, tmp_path / "t.csv")
    write_summary(table, stats, tmp_path / "s.json")
    written = (tmp_path / "t.csv").read_text() + (tmp_path / "s.json").read_text()
    assert "SYNTHETIC" not in written
