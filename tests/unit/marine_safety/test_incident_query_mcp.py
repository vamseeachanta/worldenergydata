"""Tests for the ``marine_incident_query`` MCP tool and its snapshot builder (#2382).

The sample CSVs under ``tests/fixtures/marine_safety/`` are invented test rows
in the MAIB and TSB file layouts, not source data. Snapshots built from them
carry a ``TEST FIXTURE`` label.
"""

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

import pytest

from worldenergydata.marine_safety.incident_query_mcp import (
    MAX_RECORDS,
    MCP_INPUT_SCHEMA,
    SNAPSHOT_COLUMNS,
    McpInputError,
    SnapshotUnavailableError,
    mcp_tool,
    rows_csv,
    sha256_text,
    sidecar_path,
)

ROOT = Path(__file__).resolve().parents[3]
SAMPLES = ROOT / "tests" / "fixtures" / "marine_safety"
MAIB_SAMPLE = SAMPLES / "maib_occurrences_sample.csv"
TSB_SAMPLE = SAMPLES / "tsb_occurrence_sample.csv"
PARITY = ROOT / "tests" / "fixtures" / "mcp" / "marine_incident_query.json"
LABEL = "TEST FIXTURE: invented rows in source file layouts, not source data"
TSB_HEADER = (
    "OccNo,OccDate,OccTypeDisplayEng,AccIncTypeDisplayEng,TotalDeaths,"
    "TotalMinorInjuries,TotalSeriousInjuries,TotalMissingIndividuals,Summary,"
    "ProvinceDisplayEng"
)


def _builder():
    path = ROOT / "scripts" / "mcp" / "build_marine_incident_snapshot.py"
    spec = importlib.util.spec_from_file_location("build_marine_snapshot", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BUILDER = _builder()


def _inputs(**files: Path) -> dict:
    return {
        source: dict(
            file=path, address=f"test fixture {path.name}", retrieved="2026-12-19"
        )
        for source, path in files.items()
    }


@pytest.fixture
def snapshot(tmp_path: Path) -> Path:
    csv_path, _ = BUILDER.build_snapshot(
        _inputs(maib=MAIB_SAMPLE, tsb=TSB_SAMPLE), tmp_path, label=LABEL
    )
    return csv_path


def _write_tsb(path: Path, rows: list[str]) -> Path:
    path.write_text(TSB_HEADER + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return path


# --------------------------------------------------------------------- importers


def test_tsb_event_type_comes_from_the_event_field_not_the_class():
    """'Accident' is an occurrence class; it used to turn every row into a collision."""
    from worldenergydata.marine_safety.importers.tsb_importer import TSBImporter

    importer = TSBImporter(occurrence_file=TSB_SAMPLE, session=None)
    types = {
        parsed["source_incident_id"]: parsed["incident_type"]
        for parsed in map(importer.parse_record, importer.read_source())
    }
    assert types == {
        "M2020-001": "grounding",
        "M2020-002": "collision",
        "M2020-003": "flooding",
        "M2021-001": "fire",
        "M2021-002": "capsizing",
        "M2022-001": "grounding",
        "M2022-002": "collision",
    }


def test_maib_short_rows_are_parsed_not_dropped():
    from worldenergydata.marine_safety.importers.maib_importer import MAIBImporter

    importer = MAIBImporter(occurrences_file=MAIB_SAMPLE, session=None)
    raw = list(importer.read_source())
    parsed = [importer.parse_record(row) for row in raw]
    assert len(raw) == 7
    assert all(p is not None for p in parsed)


# ----------------------------------------------------------------------- builder


def test_builder_writes_live_snapshot_with_sources(snapshot: Path):
    meta = json.loads(sidecar_path(snapshot).read_text(encoding="utf-8"))
    assert meta["data_kind"] == "live"
    assert meta["label"] == LABEL
    assert meta["csv_sha256"] == sha256_text(snapshot.read_text(encoding="utf-8"))
    tsb = meta["sources"]["tsb"]
    assert tsb["licence"] == "Open Government Licence - Canada"
    assert (tsb["records_read"], tsb["records_not_parsed"], tsb["records_held"]) == (
        7,
        0,
        7,
    )
    assert (tsb["first_year"], tsb["last_year"]) == (2020, 2022)
    assert len(tsb["raw_files"][0]["sha256"]) == 64
    assert meta["sources"]["maib"]["records_held"] == 7
    with snapshot.open(encoding="utf-8") as handle:
        assert tuple(csv.DictReader(handle).fieldnames) == SNAPSHOT_COLUMNS


def test_builder_refuses_unparsed_rows_unless_accepted(tmp_path: Path):
    path = _write_tsb(
        tmp_path / "occ.csv",
        [
            "M1,2021-01-02 00:00:00.0000000,Accident,Fire,0,0,0,0,a,NOVA SCOTIA (NS)",
            "M1,2021-01-03 00:00:00.0000000,Accident,Fire,0,0,0,0,b,NOVA SCOTIA (NS)",
        ],
    )
    with pytest.raises(RuntimeError, match="1 of 2 rows were not parsed"):
        BUILDER.build_snapshot(_inputs(tsb=path), tmp_path / "a")
    csv_path, meta_path = BUILDER.build_snapshot(
        _inputs(tsb=path), tmp_path / "b", accept_unparsed=True
    )
    held = json.loads(meta_path.read_text(encoding="utf-8"))["sources"]["tsb"]
    assert held["records_not_parsed"] == 1
    out = mcp_tool(
        {"source": "tsb", "start_year": 2021, "end_year": 2021}, snapshot_path=csv_path
    )
    assert any("not parsed: 1" in note for note in out["notes"])


def test_builder_refuses_missing_address_and_bad_date(tmp_path: Path):
    bad = _inputs(tsb=TSB_SAMPLE)
    bad["tsb"]["address"] = " "
    with pytest.raises(ValueError, match="address"):
        BUILDER.build_snapshot(bad, tmp_path)
    bad = _inputs(tsb=TSB_SAMPLE)
    bad["tsb"]["retrieved"] = "19 Dec 2026"
    with pytest.raises(ValueError):
        BUILDER.build_snapshot(bad, tmp_path)


def _maib_edited(path: Path, old: str, new: str) -> dict:
    text = MAIB_SAMPLE.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")
    return _inputs(maib=path)


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("Main_Event_L1", "Main_Event", "no column .*Main_Event_L1"),
        ("Main_Event_L2", "Event_2", "no column .*Main_Event_L2"),
        ("Main_Event_L3", "Event_3", "no column .*Main_Event_L3"),
        ("Occurrence_Severity", "Severity", "no column .*Occurrence_Severity"),
        ("Occurrences_Reported_To", "Reported_To", "no column .*Reported_To"),
        ("Grounding / Stranding", "Ran Aground", "unmapped Main_Event_L1 .*Ran Agr"),
        ("2020-01-01;2023-12-31", ";", "isoformat"),
    ],
)
def test_builder_refuses_a_maib_file_that_changed_shape(
    tmp_path: Path, old: str, new: str, message: str
):
    inputs = _maib_edited(tmp_path / "occurrences.csv", old, new)
    with pytest.raises((RuntimeError, ValueError), match=message):
        BUILDER.build_snapshot(inputs, tmp_path / "out")


def test_builder_refuses_an_unmapped_maib_ship_type(tmp_path: Path):
    vessels = tmp_path / "vessels.csv"
    header = "Occurrence_Id;Ship_Craft_Type_L1;Ship_Craft_Type_L2;Ship_Craft_Type_L3"
    inputs = _inputs(maib=MAIB_SAMPLE)
    inputs["maib"]["vessels"] = vessels
    vessels.write_text(f"{header}\n2020-001;Airship;;\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="unmapped Ship_Craft_Type_L1 .*Airship"):
        BUILDER.build_snapshot(inputs, tmp_path / "out")
    vessels.write_text(
        f"{header}\n2020-001;Cargo ship;Liquid Cargo;Oil tanker\n", encoding="utf-8"
    )
    csv_path, _ = BUILDER.build_snapshot(inputs, tmp_path / "out")
    out = mcp_tool(
        {"source": "maib", "start_year": 2020, "end_year": 2023}
        | {"vessel_type": "tanker"},
        snapshot_path=csv_path,
    )
    assert [r["source_id"] for r in out["records"]] == ["2020-001"]


def test_maib_occurrences_before_the_reporting_period_are_left_out(tmp_path: Path):
    inputs = _maib_edited(
        tmp_path / "o.csv", "2020-01-01;2023-12-31", "2021-01-01;2023-12-31"
    )
    csv_path, meta_path = BUILDER.build_snapshot(inputs, tmp_path / "out")
    held = json.loads(meta_path.read_text(encoding="utf-8"))["sources"]["maib"]
    assert (held["records_before_period"], held["records_held"]) == (3, 4)
    assert held["first_year"] == 2021


def test_maib_region_filter_is_refused(snapshot: Path):
    """MAIB gives a coastal state; UK waters are more than the North Sea."""
    payload = {"source": "maib", "start_year": 2020, "end_year": 2023}
    with pytest.raises(McpInputError) as excinfo:
        mcp_tool({**payload, "region": "north_sea"}, snapshot_path=snapshot)
    assert excinfo.value.field == "region"
    out = mcp_tool(payload, snapshot_path=snapshot)
    assert {record["region"] for record in out["records"]} == {None}


# ------------------------------------------------------------- held MAIB snapshot


def test_held_snapshot_matches_maib_totals():
    """The tool gives the totals counted directly from MAIB's own event codes.

    Raw file sha256 029b2b65..., retrieved 19 Dec 2026, occurrences dated from
    1 Jan 2020, counted by Main_Event_L1 and Main_Event_L2 without the importer.
    """
    out = mcp_tool({"source": "maib", "start_year": 2020, "end_year": 2026})
    assert out["total"] == 9042
    assert [row["count"] for row in out["count_by_year"]] == [
        1215,
        1499,
        1256,
        1592,
        1515,
        1508,
        457,
    ]
    by_type: dict[str, int] = {}
    for row in out["count_by_year_and_type"]:
        by_type[row["incident_type"]] = (
            by_type.get(row["incident_type"], 0) + row["count"]
        )
    assert by_type == {
        "personnel_injury": 2470,  # Accident to person(s)
        "collision": 548 + 675,  # Collision; Contact
        "grounding": 913,
        "fire": 438 + 4,  # Fire; Fire / Explosion without a level 2
        "explosion": 40,
        "flooding": 310,
        "capsizing": 164,
        "structural": 11,  # Hull Failure
        # Damage / Loss Of Equipment; loss of propulsion, direction, electrical
        "machinery_failure": 2040 + 1014 + 179 + 124,
        # Loss Of Containment; Loss Of Control without a level 2; Heavy Weather
        # Damage; Non-accidental Event; Missing; no event
        "other": 99 + 2 + 5 + 3 + 1 + 2,
    }
    assert out["source"]["raw_files"][0]["sha256"].startswith("029b2b65")
    assert any("2026-05-14" in note for note in out["notes"])


# -------------------------------------------------------------------------- tool


def test_counts_per_year_and_type(snapshot: Path):
    out = mcp_tool(
        {"source": "tsb", "start_year": 2020, "end_year": 2022}, snapshot_path=snapshot
    )
    assert out["total"] == 7
    assert out["count_by_year"] == [
        {"year": 2020, "count": 3},
        {"year": 2021, "count": 2},
        {"year": 2022, "count": 2},
    ]
    assert {"year": 2022, "incident_type": "grounding", "count": 1} in out[
        "count_by_year_and_type"
    ]
    assert sum(r["count"] for r in out["count_by_year_and_type"]) == out["total"]
    assert [r["source_id"] for r in out["records"]][:2] == ["M2022-002", "M2022-001"]
    assert out["data_kind"] == "live"
    source = out["source"]
    assert source["attribution"].startswith("Contains information licensed under")
    assert source["retrieval_date"] == "2026-12-19"
    assert source["snapshot_label"] == LABEL


def test_filters_combine(snapshot: Path):
    out = mcp_tool(
        {
            "source": "tsb",
            "start_year": 2020,
            "end_year": 2022,
            "incident_type": "collision",
            "region": "atlantic",
        },
        snapshot_path=snapshot,
    )
    assert [r["source_id"] for r in out["records"]] == ["M2022-002"]
    assert out["count_by_year"][0] == {"year": 2020, "count": 0}


def test_maib_records_carry_ogl_attribution(snapshot: Path):
    out = mcp_tool(
        {"source": "maib", "start_year": 2020, "end_year": 2020}, snapshot_path=snapshot
    )
    assert out["source"]["licence"] == "Open Government Licence v3.0"
    assert "Open Government Licence v3.0" in out["source"]["attribution"]
    assert all(r["source_address"] == out["source"]["address"] for r in out["records"])


def test_records_capped_at_fifty(tmp_path: Path):
    rows = [
        f"M{i:03d},2021-{1 + i % 12:02d}-{1 + i % 28:02d} 00:00:00.0000000,"
        "Accident,Fire,0,0,0,0,x,NOVA SCOTIA (NS)"
        for i in range(60)
    ]
    csv_path, _ = BUILDER.build_snapshot(
        _inputs(tsb=_write_tsb(tmp_path / "o.csv", rows)), tmp_path
    )
    out = mcp_tool(
        {"source": "tsb", "start_year": 2021, "end_year": 2021}, snapshot_path=csv_path
    )
    assert out["total"] == 60
    assert len(out["records"]) == MAX_RECORDS
    assert out["records_truncated"] is True


@pytest.mark.parametrize(
    ("payload", "field", "text"),
    [
        (
            {"source": "tsb", "start_year": 2019, "end_year": 2022},
            "start_year",
            "2020-2022",
        ),
        (
            {"source": "tsb", "start_year": 2020, "end_year": 2023},
            "end_year",
            "2020-2022",
        ),
        ({"source": "tsb", "start_year": 2022, "end_year": 2020}, "end_year", "before"),
        (
            {"source": "ntsb", "start_year": 2020, "end_year": 2022},
            "source",
            "not held",
        ),
        ({"source": "imo", "start_year": 2020, "end_year": 2022}, "source", "one of"),
        (
            {"source": "tsb", "start_year": True, "end_year": 2022},
            "start_year",
            "integer",
        ),
        (
            {"source": "tsb", "start_year": 2020.0, "end_year": 2022},
            "start_year",
            "integer",
        ),
        ({"source": "tsb", "start_year": 2020}, "end_year", "missing"),
        (
            {
                "source": "tsb",
                "start_year": 2020,
                "end_year": 2022,
                "vessel_type": "yacht",
            },
            "vessel_type",
            "one of",
        ),
        (
            {"source": "tsb", "start_year": 2020, "end_year": 2022, "limit": 5},
            "limit",
            "unknown",
        ),
    ],
)
def test_refusals_name_the_field(snapshot: Path, payload: dict, field: str, text: str):
    with pytest.raises(McpInputError) as excinfo:
        mcp_tool(payload, snapshot_path=snapshot)
    assert excinfo.value.field == field
    assert text in str(excinfo.value)


def test_missing_snapshot_is_refused_with_builder_named(tmp_path: Path):
    with pytest.raises(
        SnapshotUnavailableError, match="build_marine_incident_snapshot"
    ):
        mcp_tool(
            {"source": "tsb", "start_year": 2020, "end_year": 2022},
            snapshot_path=tmp_path / "none.csv",
        )


def test_tampered_snapshot_is_refused(snapshot: Path):
    snapshot.write_text(
        snapshot.read_text(encoding="utf-8")
        + "tsb,X,2021-01-01,2021,fire,other,atlantic\n",
        encoding="utf-8",
    )
    with pytest.raises(SnapshotUnavailableError, match="sha256"):
        mcp_tool(
            {"source": "tsb", "start_year": 2020, "end_year": 2022},
            snapshot_path=snapshot,
        )


def test_synthetic_records_never_reach_a_result(snapshot: Path):
    """A snapshot holding a built-in synthetic id is refused even with a valid sha."""
    rows = list(csv.DictReader(snapshot.open(encoding="utf-8")))
    rows.append(
        dict(
            source="maib",
            incident_id="MAIB-2015-001",
            date="2020-03-12",
            year="2020",
            incident_type="collision",
            vessel_type="tanker",
            region="north_sea",
        )
    )
    text = rows_csv(rows)
    snapshot.write_text(text, encoding="utf-8")
    meta_path = sidecar_path(snapshot)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["csv_sha256"] = sha256_text(text)
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(SnapshotUnavailableError, match="synthetic"):
        mcp_tool(
            {"source": "maib", "start_year": 2020, "end_year": 2020},
            snapshot_path=snapshot,
        )


def test_non_live_sidecar_is_refused(snapshot: Path):
    meta_path = sidecar_path(snapshot)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["data_kind"] = "synthetic"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(SnapshotUnavailableError, match="live"):
        mcp_tool(
            {"source": "tsb", "start_year": 2020, "end_year": 2022},
            snapshot_path=snapshot,
        )


def test_schema_states_units_and_matches_code_lists():
    props = MCP_INPUT_SCHEMA["properties"]
    assert MCP_INPUT_SCHEMA["additionalProperties"] is False
    assert props["source"]["enum"] == ["maib", "ntsb", "uscg", "tsb"]
    for field in ("start_year", "end_year"):
        assert "(yr)" in props[field]["description"]


def test_parity_fixture_matches_tool(snapshot: Path):
    fixture = json.loads(PARITY.read_text(encoding="utf-8"))
    assert fixture["tool"] == "marine_incident_query"
    out = mcp_tool(dict(fixture["input"]), snapshot_path=snapshot)
    assert json.loads(json.dumps(out)) == fixture["expected_output"]


# ------------------------------------------------------------------ vessel types


def test_vessel_filter_refused_without_vessel_file(snapshot: Path):
    """No linked vessel file: every row is 'other', so the filter is refused."""
    payload = {"source": "tsb", "start_year": 2020, "end_year": 2022}
    with pytest.raises(McpInputError) as excinfo:
        mcp_tool({**payload, "vessel_type": "fishing"}, snapshot_path=snapshot)
    assert excinfo.value.field == "vessel_type"
    assert "not classified" in str(excinfo.value)
    out = mcp_tool(payload, snapshot_path=snapshot)
    assert any("vessel types are not classified" in note for note in out["notes"])


def test_vessel_file_is_forwarded_and_recorded(tmp_path: Path):
    vessels = tmp_path / "vessel.csv"
    vessels.write_text(
        "OccNo,VesselTypeDisplayEng\nM2020-001,Fishing\nM2020-002,Tanker\n",
        encoding="utf-8",
    )
    inputs = _inputs(tsb=TSB_SAMPLE)
    inputs["tsb"]["vessels"] = vessels
    csv_path, meta_path = BUILDER.build_snapshot(inputs, tmp_path / "out")
    held = json.loads(meta_path.read_text(encoding="utf-8"))["sources"]["tsb"]
    assert held["vessel_types_classified"] is True
    assert [f["role"] for f in held["raw_files"]] == ["occurrences", "vessels"]
    out = mcp_tool(
        {
            "source": "tsb",
            "start_year": 2020,
            "end_year": 2022,
            "vessel_type": "fishing",
        },
        snapshot_path=csv_path,
    )
    assert [r["source_id"] for r in out["records"]] == ["M2020-001"]
    assert not any("not classified" in note for note in out["notes"])


def test_missing_vessel_file_is_refused(tmp_path: Path):
    inputs = _inputs(tsb=TSB_SAMPLE)
    inputs["tsb"]["vessels"] = tmp_path / "absent.csv"
    with pytest.raises(ValueError, match="vessel file"):
        BUILDER.build_snapshot(inputs, tmp_path / "out")


@pytest.mark.parametrize("source", ["maib", "tsb"])
def test_detached_incident_records_keep_the_source_attribution(snapshot, source):
    query = {"source": source, "start_year": 2020, "end_year": 2022}
    result = mcp_tool(query, snapshot_path=snapshot)
    assert result["records"]
    for row in result["records"]:
        assert row["attribution"] == result["source"]["attribution"]
        assert row["licence"] == result["source"]["licence"]


@pytest.mark.parametrize("field", ["attribution", "licence"])
def test_missing_or_wrong_licence_information_refuses_snapshot(snapshot, field):
    path = sidecar_path(snapshot)
    meta = json.loads(path.read_bytes())
    meta["sources"]["maib"][field] = meta["sources"]["tsb"][field]
    path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(SnapshotUnavailableError, match=field):
        mcp_tool(
            {"source": "maib", "start_year": 2020, "end_year": 2022},
            snapshot_path=snapshot,
        )


@pytest.mark.parametrize(
    "field, value",
    [
        ("address", "  "),
        ("retrieval_date", "2026-02-30"),
        ("first_year", 2019),
        ("last_year", 2023),
        ("records_held", None),
        ("records_held", 7.5),
    ],
)
def test_source_metadata_must_match_held_records(snapshot, field, value):
    path = sidecar_path(snapshot)
    meta = json.loads(path.read_text(encoding="utf-8"))
    meta["sources"]["tsb"][field] = value
    path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(SnapshotUnavailableError, match=field):
        mcp_tool(
            {"source": "tsb", "start_year": 2020, "end_year": 2022},
            snapshot_path=snapshot,
        )


def test_invalid_incident_date_is_refused_even_with_matching_year(snapshot):
    with snapshot.open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    rows[0]["date"] = rows[0]["year"] + "-02-31"
    text = rows_csv(rows)
    snapshot.write_bytes(text.encode("utf-8"))
    path = sidecar_path(snapshot)
    meta = json.loads(path.read_bytes())
    meta["csv_sha256"] = sha256_text(text)
    path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(SnapshotUnavailableError, match="date"):
        mcp_tool(
            {"source": "maib", "start_year": 2020, "end_year": 2022},
            snapshot_path=snapshot,
        )


@pytest.mark.parametrize("sources", [None, [], {}])
def test_snapshot_requires_a_source_inventory(snapshot, sources):
    path = sidecar_path(snapshot)
    meta = json.loads(path.read_bytes())
    meta["sources"] = sources
    path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(SnapshotUnavailableError, match="sources"):
        mcp_tool(
            {"source": "maib", "start_year": 2020, "end_year": 2022},
            snapshot_path=snapshot,
        )
