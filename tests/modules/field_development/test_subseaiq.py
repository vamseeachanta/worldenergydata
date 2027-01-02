"""Parser and crosswalk contracts use independently constructed synthetic rows."""

import datetime as dt
from datetime import datetime, timedelta

import numpy as np
import pytest

from worldenergydata.field_development import (
    ConceptType,
    FieldConcept,
    FluidType,
    bsee_block_key,
    build_bsee_crosswalk,
    crosswalk_summary,
    load_subseaiq_fields,
)
from worldenergydata.field_development.subseaiq import HOST_TYPE_MAP, key_to_code
from worldenergydata.private_data import PrivateDataMissing


@pytest.mark.parametrize(
    "text,key",
    [
        ("Green Canyon 123", ("GC", 123)),
        ("MC26", ("MC", 26)),
        ("GC 123", ("GC", 123)),
        ("Mississippi Canyon 108, 109", ("MC", 108)),
        ("Green Canyon 254/298", ("GC", 254)),
        ("Green Canyon 254 & 298", ("GC", 254)),
        ("Mississippi Canyon 108-109", ("MC", 108)),
        ("Green Canyon 254/298.5", ("GC", 254)),
        ("Green Canyon 254 &", ("GC", 254)),
        ("Green Canyon 823 / Green Canyon 867", ("GC", 823)),
        ("Mississippi Canyon 519 (Well #1), 563", ("MC", 519)),
        ("Mississippi Canyon 519 (Well #2)", ("MC", 519)),
        ("Garden Banks 344 East", ("GB", 344)),
        ("Garden Banks 344 West", ("GB", 344)),
        ("Galveston Area 277L", None),
        ("Green Canyon 254A", None),
        ("Green Canyon 0254", ("GC", 254)),
        ("WD030", ("WD", 30)),
        ("East Breaks 602", ("EB", 602)),
        ("Main Pass Block 123", ("MP", 123)),
        ("Corpus Christi 744", ("CC", 744)),
        ("Mustang Island 744", ("MU", 744)),
        ("Sabine Pass 17", None),
        ("Sabine Pass LA 17", ("SA", 17)),
        ("Sabine Pass Texas 17", ("SX", 17)),
        ("Green Canyon 254.5", None),
        ("Galveston Area 255", ("GA", 255)),
        ("Alaminos Canyon 903?", None),
        ("Green Canyon 254/298?", None),
        ("Garden Banks 344 East?", None),
        ("Mississippi Canyon 108, 109?", ("MC", 108)),
        ("green canyon 254a", None),
        ("GC 123 East", None),
        (np.array("AC903"), None),
        ("ß903", None),
        ("Green Canyon 65\uff12", None),  # full-width two: not GC65 (GC652)
        ("Green Canyon 65\u0662", None),  # Arabic-Indic two
        ("Green Canyon 65\u00b2", None),  # superscript two
        ("Green Canyon 254\u00e9", None),  # non-ASCII letter
        ("Green Canyon 254\u0301", None),  # combining mark
        ("Green Canyon 65\u200b2", None),  # zero-width space
        ("Green Canyon 65\u00ad2", None),  # soft hyphen
        ("Green Canyon 65\u200e2", None),  # left-to-right mark
        ("Green Canyon 65\uff0e5", None),  # full-width decimal point
        ("Green Canyon 65\uff1f", None),  # full-width question mark
        ("Green Canyon 65 East\uff1f", None),
        ("GC65\uff12", None),
        ("Green Canyon 65 \u2013 East", ("GC", 65)),  # separator, then text
        pytest.param("AC" + "9" * 5000, None, id="oversized-number"),
        ("PL 218 - 6706/12", None),
        ("", None),
    ],
)
def test_public_area_code_parser(text, key):
    assert bsee_block_key(text) == key


@pytest.mark.parametrize(
    "argument", ["csv_path", "facilities_csv", "enrich_facilities"]
)
def test_invalid_catalog_arguments_are_refused_before_loading(argument, sources):
    for invalid in (
        np.bool_(True),
        np.int32(1),
        np.ma.masked,
        np.nan,
        np.timedelta64(1, "ns"),
        np.datetime64("2020-01-01"),
        timedelta(days=1),
        datetime(2020, 1, 1),
        1j,
        "  ",
        "bad\x00path",
        None if argument == "enrich_facilities" else False,
    ):
        args = {"csv_path": sources[0], "facilities_csv": sources[1], argument: invalid}
        with pytest.raises(ValueError, match="CSV path|enrich_facilities"):
            load_subseaiq_fields(**args)


def test_key_to_code_roundtrip():
    assert key_to_code(("GC", 123)) == "GC123"


@pytest.fixture
def sources(tmp_path):
    fields = tmp_path / "fields.csv"
    fields.write_text(
        "FIELD_ID,FIELD_NAME,COUNTRY,BLOCK,RESERVE_TYPE,WATER_DEPTH_M,US_GOM_FLAG\n"
        "1,Synthetic Alpha,US,GC123,Oil,123,Y\n"
        "2,Synthetic Beta,US,MC456,Gas,456,Y\n"
        "3,Synthetic Gamma,Norway,Unmapped region,Gas,,\n"
        "4,,US,GC123,Oil,10,Y\n"
    )
    facilities = tmp_path / "facilities.csv"
    facilities.write_text(
        "FACILITY_ID,HOST_TYPE,OPERATOR\n"
        "1,SPAR,Synthetic operator\n"
        "1,Subsea Tieback,Synthetic operator\n"
        "2,TLP,Synthetic operator\n"
    )
    return fields, facilities


def test_explicit_input_loads_typed_concepts(sources):
    fields = load_subseaiq_fields(sources[0])
    assert len(fields) == 3
    assert all(isinstance(f, FieldConcept) for f in fields)
    assert fields[0].name == "Synthetic Alpha"
    assert fields[0].water_depth_m == 123
    assert fields[0].fluid_type == FluidType.OIL
    assert fields[2].water_depth_m is None
    assert all(f.concept_type is None for f in fields)


def test_explicit_facility_enrichment_retains_tieback_priority(sources):
    fields = load_subseaiq_fields(
        sources[0], enrich_facilities=True, facilities_csv=sources[1]
    )
    assert fields[0].concept_type == ConceptType.SUBSEA_TIEBACK
    assert fields[1].concept_type == ConceptType.TLP
    assert fields[0].operator == "Synthetic operator"


def test_enrichment_cannot_fall_back_to_withheld_facilities(
    sources, missing_private_data
):
    with pytest.raises(PrivateDataMissing):
        load_subseaiq_fields(sources[0], enrich_facilities=True)


def test_host_type_map_values_are_concept_types():
    assert all(isinstance(v, ConceptType) for v in HOST_TYPE_MAP.values())


def test_crosswalk_matches_explicit_synthetic_codes(sources):
    rows = build_bsee_crosswalk(["GC0123"], csv_path=sources[0])
    assert len(rows) == 2
    assert rows[0].matched and not rows[1].matched
    assert rows[0].bsee_block_key == "GC123"
    assert crosswalk_summary(rows) == {"total": 2, "matched": 1, "unparsed": 0}


def test_crosswalk_retains_unparsed_external_rows(sources):
    rows = build_bsee_crosswalk([], csv_path=sources[0], gom_only=False)
    assert len(rows) == 3
    assert rows[-1].match_type == "unparsed"
    assert not any(r.matched for r in rows)


def test_only_gulf_blocks_can_match(tmp_path):
    fields = tmp_path / "fields.csv"
    fields.write_text(
        "FIELD_NAME,COUNTRY,BLOCK,US_GOM_FLAG\n"
        "Licence,Norway,PL 023,N\n"
        "Field,US,South Pelto 23,Y\n"
    )
    licence, field = build_bsee_crosswalk(["PL023"], fields, gom_only=False)
    assert not licence.matched and licence.bsee_block_key is None
    assert field.matched and field.bsee_block_key == "PL23"


@pytest.mark.parametrize(
    "raw,expected",
    [("150,5", 150.5), ("1,234.5", 1234.5), ("NaN", None), ("inf", None)],
)
def test_depth_conventions(tmp_path, raw, expected):
    fields = tmp_path / "fields.csv"
    fields.write_text(f'FIELD_NAME,WATER_DEPTH_M\nField,"{raw}"\n')
    assert load_subseaiq_fields(fields)[0].water_depth_m == expected


def test_ambiguous_depth_is_refused(tmp_path):
    fields = tmp_path / "fields.csv"
    fields.write_text('FIELD_NAME,WATER_DEPTH_M\nField,"1,234"\n')
    with pytest.raises(ValueError, match="WATER_DEPTH_M"):
        load_subseaiq_fields(fields)


def test_external_sources_are_preserved_or_unknown(tmp_path):
    fields = tmp_path / "fields.csv"
    fields.write_text("FIELD_NAME,DATA_SOURCE\nA,Synthetic survey 2025\nB,\n")
    a, b = load_subseaiq_fields(fields)
    assert a.data_source == "Synthetic survey 2025"
    assert b.data_source is None


def test_crosswalk_keys_first_block_of_annotated_gulf_rows(tmp_path):
    fields = tmp_path / "fields.csv"
    fields.write_text(
        "FIELD_NAME,COUNTRY,BLOCK,US_GOM_FLAG\n"
        "Synthetic Pair,US,Green Canyon 823 / Green Canyon 867,Y\n"
        'Synthetic Well,US,"Mississippi Canyon 519 (Well #1), 563",Y\n'
        "Synthetic Half,US,Garden Banks 344 West,Y\n"
        "Synthetic Tract,US,Galveston Area 277L,Y\n"
    )
    rows = build_bsee_crosswalk({"GC823", "MC519", "GB344", "GA277"}, fields)
    assert [(r.bsee_block_key, r.matched, r.match_type) for r in rows] == [
        ("GC823", True, "block"),
        ("MC519", True, "block"),
        ("GB344", True, "block"),
        (None, False, "unparsed"),
    ]


@pytest.mark.parametrize(
    "suffix", ["\uff12", "\u0662", "\u200b2", "\u00ad2", "\u200e2", "\uff0e5", "\uff1f"]
)
def test_crosswalk_refuses_ambiguous_block_suffix(tmp_path, suffix):
    fields = tmp_path / "fields.csv"
    fields.write_text(
        "FIELD_NAME,COUNTRY,BLOCK,US_GOM_FLAG\n"
        f"Example,US,Green Canyon 65{suffix},Y\n",
        encoding="utf-8",
    )
    (row,) = build_bsee_crosswalk(["GC65", "GC652"], fields)
    assert (row.bsee_block_key, row.matched, row.match_type) == (
        None,
        False,
        "unparsed",
    )


def test_field_blocks_keep_depth_and_source_fixes(tmp_path):
    from worldenergydata.field_development.subseaiq import iter_field_blocks

    fields = tmp_path / "fields.csv"
    fields.write_text(
        "FIELD_NAME,BLOCK,WATER_DEPTH_M,DATA_SOURCE\n"
        'A,Green Canyon 823,"150,5",Synthetic survey 2025\n'
        "B,MC26,inf,\n"
    )
    (block_a, a), (block_b, b) = iter_field_blocks(fields)
    assert (block_a, a.water_depth_m, a.data_source) == (
        "Green Canyon 823",
        150.5,
        "Synthetic survey 2025",
    )
    assert (block_b, b.water_depth_m, b.data_source) == ("MC26", None, None)


@pytest.mark.parametrize(
    "value",
    [
        True,
        np.bool_(True),
        np.int32(254),
        np.timedelta64(254),
        np.ma.masked,
        float("nan"),
        None,
        254,
        1 + 2j,
        b"GC254",
        dt.timedelta(days=254),
        dt.datetime(2020, 1, 1),
        "Green Canyon 254e3",
        "Green Canyon -254",
        "Green Canyon",
    ],
)
def test_non_block_values_are_unparsed(value):
    assert bsee_block_key(value) is None
