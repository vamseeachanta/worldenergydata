"""NSTA fields-theme metadata reader tests (#795).

Every feature collection below is synthetic: the operator names, statuses and
dates are invented to exercise the reader and are not NSTA values.
"""

import hashlib
import json
from datetime import datetime, time, timedelta

import numpy as np
import pytest

from worldenergydata.ukcs.field_concept import (
    build_uk_field_concept,
    ukcs_field_to_concept_with_metadata,
)
from worldenergydata.ukcs.field_metadata import (
    FIELD_ATTRIBUTES,
    fdp_consent_published,
    read_fields_theme_metadata,
)

URL = "https://example.invalid/nsta/fields/0/query"
RETRIEVED = "2026-12-19T19:30:00+00:00"


def _feature(object_id, name, **attrs):
    attributes = {"OBJECTID": object_id, "FIELDNAME": name}
    attributes.update(attrs)
    return {"attributes": attributes}


def _bytes(*features):
    return json.dumps({"features": list(features)}).encode("utf-8")


def _read(raw, field="FORTIES"):
    return read_fields_theme_metadata(
        raw, field, source_url=URL, retrieved_at=RETRIEVED
    )


ENRICHED = _bytes(
    _feature(
        1,
        "FORTIES",
        CURR_OPER="Synthetic Operator Ltd",
        STATUS="PRODUCING",
        PROD_DATE="1975-09",
        DISC_DATE=1970,
    ),
    _feature(2, "BRENT", CURR_OPER="Other Synthetic Co", STATUS="CESSATION"),
)


def test_enriched_snapshot_returns_metadata_with_provenance():
    meta = _read(ENRICHED)

    assert meta["matched"] is True
    assert meta["operator"] == "Synthetic Operator Ltd"
    assert meta["field_status"] == "PRODUCING"
    assert meta["production_start_raw"] == "1975-09"
    # A raw date value stays raw: no calendar year or event is inferred.
    assert meta["discovery_date_raw"] == 1970
    assert meta["coverage"] == {
        "populated": [
            "operator",
            "field_status",
            "production_start_raw",
            "discovery_date_raw",
        ],
        "missing": [],
        "populated_count": 4,
        "total": 4,
    }
    source = meta["source"]
    assert source["url"] == URL
    assert source["retrieved_at"] == RETRIEVED
    assert source["sha256"] == hashlib.sha256(ENRICHED).hexdigest()
    assert source["object_ids"] == [1]
    assert source["raw_bytes"] == len(ENRICHED)
    assert meta["fdp_consent"] == "NOT_EVALUATED"
    assert meta["recommendation_ready"] is False
    assert meta["label"] == "metadata_screening_only"


def test_sparse_snapshot_keeps_missing_attributes_null():
    raw = _bytes(_feature(7, "FORTIES", CURR_OPER="  ", STATUS=None))
    meta = _read(raw)

    assert meta["matched"] is True
    for key in FIELD_ATTRIBUTES.values():
        assert meta[key] is None
    assert meta["coverage"]["populated_count"] == 0
    assert meta["coverage"]["missing"] == list(FIELD_ATTRIBUTES.values())
    assert meta["recommendation_ready"] is False


def test_name_match_trims_and_casefolds_without_fuzzy_matching():
    raw = _bytes(
        _feature(1, "  forties ", CURR_OPER="Synthetic Operator Ltd"),
        _feature(2, "FORTIES EAST", CURR_OPER="Wrong Co"),
    )
    meta = _read(raw, field="Forties")
    assert meta["operator"] == "Synthetic Operator Ltd"
    assert meta["source"]["object_ids"] == [1]


def test_no_match_returns_empty_metadata_not_an_error():
    meta = _read(ENRICHED, field="NOT A FIELD")
    assert meta["matched"] is False
    assert meta["operator"] is None
    assert meta["coverage"]["populated_count"] == 0
    assert meta["source"]["object_ids"] == []
    assert meta["source"]["sha256"] == hashlib.sha256(ENRICHED).hexdigest()


def test_identical_duplicates_keep_every_object_id():
    raw = _bytes(
        _feature(5, "FORTIES", CURR_OPER="Synthetic Operator Ltd"),
        _feature(3, "Forties", CURR_OPER="Synthetic Operator Ltd"),
    )
    meta = _read(raw)
    assert meta["operator"] == "Synthetic Operator Ltd"
    assert meta["source"]["object_ids"] == [3, 5]


def test_conflicting_matches_are_refused():
    raw = _bytes(
        _feature(1, "FORTIES", CURR_OPER="Synthetic Operator Ltd"),
        _feature(2, "FORTIES", CURR_OPER="Another Synthetic Co"),
    )
    with pytest.raises(ValueError, match="conflicting"):
        _read(raw)


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"[]",
        b"{}",
        b'{"features": {}}',
        b'{"features": [1]}',
        b'{"features": [{}]}',
        b'{"features": [{"attributes": {"OBJECTID": 1}}]}',
        b'{"features": [{"attributes": {"OBJECTID": 1, "FIELDNAME": 4}}]}',
        b'{"features": [{"attributes": {"OBJECTID": true, "FIELDNAME": "A"}}]}',
        b'{"features": [{"attributes": {"OBJECTID": "1", "FIELDNAME": "A"}}]}',
        b'{"features": [{"attributes": {"OBJECTID": 1, "FIELDNAME": "A", '
        b'"STATUS": [1]}}]}',
        b'{"features": [{"attributes": {"OBJECTID": 1, "FIELDNAME": "A", '
        b'"STATUS": 1.5}}]}',
        b"\xff\xfe",
    ],
)
def test_malformed_input_is_refused(raw):
    with pytest.raises(ValueError):
        _read(raw, field="A")


def test_duplicate_json_keys_are_refused():
    raw = (
        b'{"features": [{"attributes": {"OBJECTID": 1, "FIELDNAME": "FORTIES",'
        b' "CURR_OPER": "A", "CURR_OPER": "B"}}]}'
    )
    with pytest.raises(ValueError, match="duplicate"):
        _read(raw)


@pytest.mark.parametrize("constant", [b"NaN", b"Infinity", b"-Infinity"])
def test_nonfinite_json_constants_are_refused(constant):
    raw = (
        b'{"features": [{"attributes": {"OBJECTID": 1, "FIELDNAME": "FORTIES",'
        b' "PROD_DATE": ' + constant + b"}}]}"
    )
    with pytest.raises(ValueError, match="non-finite"):
        _read(raw)


def test_escaped_text_is_decoded_and_hash_covers_supplied_bytes():
    raw = (
        b'{"features": [{"attributes": {"OBJECTID": 1, "FIELDNAME": "FORTIES",'
        b' "CURR_OPER": "Synth\\u00e9tic \\"Op\\" Ltd"}}]}'
    )
    meta = _read(raw)
    assert meta["operator"] == 'Synthétic "Op" Ltd'
    # Re-serialising the same content gives other bytes and another digest.
    assert meta["source"]["sha256"] == hashlib.sha256(raw).hexdigest()
    assert (
        meta["source"]["sha256"]
        != hashlib.sha256(
            json.dumps(json.loads(raw), ensure_ascii=False).encode()
        ).hexdigest()
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"source_url": ""},
        {"source_url": "   "},
        {"retrieved_at": ""},
        {"retrieved_at": "yesterday"},
        {"retrieved_at": "2026-12-19"},
    ],
)
def test_provenance_inputs_are_required(kwargs):
    args = {"source_url": URL, "retrieved_at": RETRIEVED, **kwargs}
    with pytest.raises(ValueError):
        read_fields_theme_metadata(ENRICHED, "FORTIES", **args)


def test_raw_input_must_be_bytes():
    with pytest.raises(TypeError):
        read_fields_theme_metadata(
            ENRICHED.decode(), "FORTIES", source_url=URL, retrieved_at=RETRIEVED
        )


def test_operator_enters_concept_through_the_uk_mapping():
    sparse = {"field_name": "FORTIES", "water_depth_m": 128.0, "source": "NSTA"}
    concept = ukcs_field_to_concept_with_metadata(sparse, _read(ENRICHED))

    assert concept.operator == "Synthetic Operator Ltd"
    assert concept.region == "uk"
    assert concept.water_depth_m == 128.0
    assert concept.data_source == "NSTA"
    # Sparse callers are unchanged.
    assert build_uk_field_concept(sparse).operator is None


def test_metadata_for_another_field_is_refused():
    sparse = {"field_name": "BRENT", "source": "NSTA"}
    with pytest.raises(ValueError, match="field"):
        ukcs_field_to_concept_with_metadata(sparse, _read(ENRICHED))


def test_truncated_arcgis_page_is_refused():
    raw = json.dumps(
        {
            "exceededTransferLimit": True,
            "features": [_feature(1, "FORTIES", CURR_OPER="Synthetic Operator Ltd")],
        }
    ).encode()
    with pytest.raises(ValueError, match="truncated"):
        _read(raw)


@pytest.mark.parametrize(
    ("meta", "fields_meta"),
    [
        ({"field_name": ""}, {"field_name": "", "operator": "X"}),
        ({"field_name": "  "}, {"operator": "X"}),
        ({"field_name": "Brae"}, {"field_name": None, "operator": "X"}),
        ({}, {"operator": "X"}),
    ],
)
def test_absent_field_links_do_not_compare_equal(meta, fields_meta):
    """Blank or missing names on either side raise before any join (#1164)."""
    from worldenergydata.ukcs.field_concept import (
        ukcs_field_to_concept_with_metadata,
    )

    with pytest.raises(ValueError, match="field name"):
        ukcs_field_to_concept_with_metadata(meta, fields_meta)


# Current licensees and equity (CURRLIC/EQUITY, CURRLIC2/EQUITY2 ... 20).
# Slot 1 has no suffix in the layer schema. The values are synthetic.


def test_licensees_keep_raw_equity_text_in_slot_order():
    raw = _bytes(
        _feature(
            1,
            "FORTIES",
            CURRLIC="Synthetic Licensee A",
            EQUITY="60.5",
            CURRLIC2="Synthetic Licensee B",
            EQUITY2="39.50",
            CURRLIC20="Synthetic Licensee Z",
            EQUITY20=" 0 ",
        )
    )
    meta = _read(raw)

    # Raw text only: no number is parsed and no total is formed.
    assert meta["licensees"] == [
        {"slot": 1, "licensee": "Synthetic Licensee A", "equity_raw": "60.5"},
        {"slot": 2, "licensee": "Synthetic Licensee B", "equity_raw": "39.50"},
        {"slot": 20, "licensee": "Synthetic Licensee Z", "equity_raw": "0"},
    ]
    assert "equity_total" not in meta
    # The four existing attributes keep their coverage count.
    assert meta["coverage"]["total"] == 4


def test_unpaired_licensee_or_equity_is_kept_with_a_null_partner():
    raw = _bytes(
        _feature(1, "FORTIES", CURRLIC="Synthetic Licensee A", EQUITY="  "),
        _feature(2, "BRENT", EQUITY7="12.5"),
    )
    assert _read(raw)["licensees"] == [
        {"slot": 1, "licensee": "Synthetic Licensee A", "equity_raw": None},
    ]
    assert _read(raw, "BRENT")["licensees"] == [
        {"slot": 7, "licensee": None, "equity_raw": "12.5"},
    ]


def test_no_match_and_sparse_records_have_no_licensees():
    raw = _bytes(_feature(1, "FORTIES", STATUS="PRODUCING"))
    assert _read(raw)["licensees"] == []
    assert _read(raw, "NOWHERE")["licensees"] == []


def test_records_that_differ_only_in_equity_are_refused():
    raw = _bytes(
        _feature(1, "FORTIES", CURRLIC="Synthetic Licensee A", EQUITY="60"),
        _feature(2, "FORTIES", CURRLIC="Synthetic Licensee A", EQUITY="61"),
    )
    with pytest.raises(ValueError, match="conflicting"):
        _read(raw)


@pytest.mark.parametrize(
    "attrs",
    [
        {"EQUITY": 60.5},
        {"EQUITY2": 60},
        {"EQUITY": True},
        {"EQUITY20": ["60"]},
        {"CURRLIC": {"name": "x"}},
        {"CURRLIC3": False},
    ],
)
def test_non_text_licensee_or_equity_is_refused(attrs):
    with pytest.raises(ValueError, match="unsupported value type"):
        _read(_bytes(_feature(1, "FORTIES", **attrs)))


def test_equity_retains_raw_partial_pairs_and_slot_numbers():
    raw = _bytes(
        _feature(
            1,
            "FORTIES",
            CURRLIC="A",
            EQUITY="33.00%",
            CURRLIC3=" B ",
            EQUITY3=" ",
            EQUITY20="0",
        )
    )
    assert _read(raw)["equity"] == [
        {"slot": 1, "licensee": "A", "equity_raw": "33.00%"},
        {"slot": 3, "licensee": "B", "equity_raw": None},
        {"slot": 20, "licensee": None, "equity_raw": "0"},
    ]
    assert _read(ENRICHED)["equity"] == []


@pytest.mark.parametrize("key", ["CURRLIC", "EQUITY20", "FIELDTYPE"])
def test_enrichment_conflicts_and_invalid_types_are_refused(key):
    a = _feature(1, "FORTIES", **{key: "A"})
    with pytest.raises(ValueError, match="conflicting"):
        _read(_bytes(a, _feature(2, "Forties", **{key: "B"})))
    with pytest.raises(ValueError, match=key):
        _read(_bytes(_feature(1, "FORTIES", **{key: True})))


@pytest.mark.parametrize(
    "code,fluid",
    [("GAS", "gas"), ("COND", "condensate"), ("OIL", "oil"), ("OTHER", None)],
)
def test_field_type_is_mapped_conservatively(code, fluid):
    meta = _read(_bytes(_feature(1, "FORTIES", FIELDTYPE=code, PROD_DATE="2001-01")))
    concept = ukcs_field_to_concept_with_metadata({"field": "Forties"}, meta)
    assert concept.fluid_type == fluid
    assert concept.year_first_oil is None
    assert concept.year_fid is None
    assert meta["fdp_consent"] == "NOT_EVALUATED"


def test_consent_workbook_keeps_missing_cells_dates_and_sheet_offsets():
    from io import BytesIO

    import pandas as pd

    from worldenergydata.ukcs.field_metadata import read_fdp_consents

    book = BytesIO()
    pd.DataFrame({"Field": ["A", "B"], "Date": [datetime(2001, 3, 4), None]}).to_excel(
        book, index=False, sheet_name="FDP", startrow=2, engine="openpyxl"
    )
    raw = book.getvalue()
    args = dict(
        source_url=URL,
        retrieved_at=RETRIEVED,
        sheet="FDP",
        field_column="Field",
        date_column="Date",
        header_row=3,
    )
    a = read_fdp_consents(raw, "A", **args)
    assert a["dates"] == ["2001-03-04"]
    assert a["source"]["rows"] == [4]
    assert a["source"]["sha256"] == hashlib.sha256(raw).hexdigest()
    assert read_fdp_consents(raw, "B", **args)["dates"] == [None]
    assert read_fdp_consents(raw, "C", **args)["matched"] is False
    with pytest.raises(ValueError, match="headings"):
        read_fdp_consents(raw, "A", **{**args, "header_row": 1})


def _consent_book(values):
    from io import BytesIO

    import pandas as pd

    book = BytesIO()
    pd.DataFrame({"Field": ["Forties"] * len(values), "Consent": values}).to_excel(
        book, index=False, sheet_name="FDP", engine="openpyxl"
    )
    return book.getvalue()


def _consents(values, field="Forties"):
    from worldenergydata.ukcs.field_metadata import read_fdp_consents

    return read_fdp_consents(
        _consent_book(values),
        field,
        source_url=URL,
        retrieved_at=RETRIEVED,
        sheet="FDP",
        field_column="Field",
        date_column="Consent",
    )


@pytest.mark.parametrize("text", ["N/A", "TBC", "11:23", "04/03/2001", "2001"])
def test_undated_consent_text_is_kept_but_not_published(text):
    consents = _consents([text])
    assert consents["dates"] == [None]
    assert consents["raw_values"] == [text]
    meta = read_fields_theme_metadata(
        _bytes(_feature(1, "FORTIES")),
        "Forties",
        source_url=URL,
        retrieved_at=RETRIEVED,
        fdp_consents=consents,
    )
    assert meta["fdp_consent"] == "UNKNOWN"


@pytest.mark.parametrize("text", ["2001-02-30", "2001-13", "2001-00-10"])
def test_iso_shaped_but_impossible_consent_date_is_refused(text):
    with pytest.raises(ValueError, match="invalid FDP consent date at row 2"):
        _consents([text])


def test_iso_text_dates_are_published_and_raw_text_kept():
    consents = _consents([" 2001-03-04 ", "1999-04", "TBC"])
    assert consents["dates"] == ["2001-03-04", "1999-04", None]
    assert consents["raw_values"] == ["2001-03-04", "1999-04", "TBC"]
    meta = read_fields_theme_metadata(
        _bytes(_feature(1, "FORTIES")),
        "Forties",
        source_url=URL,
        retrieved_at=RETRIEVED,
        fdp_consents=consents,
    )
    assert meta["fdp_consent"] == "PUBLISHED"


@pytest.mark.parametrize(
    "dates",
    [
        ["N/A"],
        ["11:23"],
        [True],
        [float("nan")],
        [20010304],
        "2001-03-04",
        None,
        [np.int32(2001)],
        [np.bool_(True)],
        [np.timedelta64(1, "D")],
        [np.datetime64("2001-03-04")],
        [np.ma.masked],
        [datetime(2001, 3, 4)],
        [timedelta(days=1)],
        [1 + 2j],
        [b"2001-03-04"],
    ],
)
def test_hand_built_consent_evidence_without_dates_is_refused(dates):
    consents = {"field_name": "Forties", "dates": dates}
    kwargs = dict(source_url=URL, retrieved_at=RETRIEVED, fdp_consents=consents)
    raw = _bytes(_feature(1, "FORTIES"))
    if dates in (["N/A"], ["11:23"]):
        assert read_fields_theme_metadata(raw, "Forties", **kwargs)["fdp_consent"] == (
            "UNKNOWN"
        )
    else:
        with pytest.raises(ValueError, match="FDP consent"):
            read_fields_theme_metadata(raw, "Forties", **kwargs)


@pytest.mark.parametrize("cell", [20010304, np.int32(2001), 1.5])
def test_native_number_consent_cells_are_refused(cell):
    with pytest.raises(ValueError, match="invalid FDP consent date at row 2"):
        _consents([cell])


def test_blank_consent_cells_keep_consent_unknown():
    consents = _consents(["", "  "])
    assert consents["dates"] == [None, None]
    assert consents["raw_values"] == [None, None]
    assert fdp_consent_published(consents) is False


def test_native_time_only_consent_cell_is_not_published():
    consents = _consents([time(11, 23)])
    assert consents["dates"] == [None]
    assert fdp_consent_published(consents) is False
