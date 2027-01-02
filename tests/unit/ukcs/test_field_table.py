"""UK field table from an NSTA fields-theme snapshot (#2953).

The features are synthetic: names and values exercise the builder and are
not NSTA values.
"""

import hashlib
import json

import pytest

from worldenergydata.ukcs.field_table import build_fields_table

URL = "https://example.invalid/nsta/fields/0/query"
RETRIEVED = "2027-01-02T05:00:00+00:00"


def _feature(object_id, name, **attrs):
    return {"attributes": {"OBJECTID": object_id, "FIELDNAME": name, **attrs}}


def _raw(*features, **doc):
    return json.dumps({"features": list(features), **doc}).encode("utf-8")


def _rows(*features):
    return build_fields_table(_raw(*features), source_url=URL, retrieved_at=RETRIEVED)[
        "rows"
    ]


def _one(**attrs):
    return _rows(_feature(1, "ALPHA", **attrs))[0]


def test_row_reads_every_column_with_units():
    raw = _raw(
        _feature(
            7,
            " ALPHA ",
            FIELDTYPE="OIL",
            STATUS="PRODUCING",
            DISC_DATE="1975/04",
            PROD_DATE=" 2009/08",
            DEPTH_M="73.76",
        )
    )
    table = build_fields_table(raw, source_url=URL, retrieved_at=RETRIEVED)
    assert table["rows"] == [
        {
            "field_name": "ALPHA",
            "object_id": 7,
            "field_type": "OIL",
            "status": "PRODUCING",
            "discovery_year": 1975,
            "first_production_year": 2009,
            "first_production_month": 8,
            "water_depth_m": 73.76,
        }
    ]
    assert table["source"]["sha256"] == hashlib.sha256(raw).hexdigest()
    assert table["source"]["raw_bytes"] == len(raw)


def test_blank_stays_blank():
    row = _one(PROD_DATE=" ", DEPTH_M=None, DISC_DATE="1984")
    assert row["first_production_year"] is None
    assert row["first_production_month"] is None
    assert row["water_depth_m"] is None
    assert row["discovery_year"] == 1984
    assert _one()["status"] is None  # a wholly missing attribute


def test_rows_keep_snapshot_order_first_and_last():
    rows = _rows(_feature(3, "C"), _feature(1, "A"), _feature(2, "B"))
    assert [r["field_name"] for r in rows] == ["C", "A", "B"]
    assert _rows() == []


def test_duplicate_field_after_case_folding_is_refused():
    with pytest.raises(ValueError, match="duplicate field 'alpha'"):
        _rows(_feature(1, "ALPHA"), _feature(2, "alpha "))


@pytest.mark.parametrize(
    "depth, expected", [("0", 0.0), ("9.3", 9.3), ("1800", 1800.0)]
)
def test_depth_edges(depth, expected):
    assert _one(DEPTH_M=depth)["water_depth_m"] == expected


@pytest.mark.parametrize(
    "depth", ["nan", "inf", "-5", "1e3", "7,5", "73.", "", 73.76, True, ["1"]]
)
def test_malformed_depth_is_refused(depth):
    if depth == "":
        assert _one(DEPTH_M=depth)["water_depth_m"] is None
        return
    with pytest.raises(ValueError):
        _one(DEPTH_M=depth)


def test_depth_beyond_float_range_is_refused():
    with pytest.raises(ValueError, match="not finite"):
        _one(DEPTH_M="9" * 400)


@pytest.mark.parametrize(
    "date, year, month",
    [("1900/01", 1900, 1), ("2027/12", 2027, 12), ("2027", 2027, None)],
)
def test_date_edges(date, year, month):
    row = _one(PROD_DATE=date)
    assert (row["first_production_year"], row["first_production_month"]) == (
        year,
        month,
    )


@pytest.mark.parametrize(
    "date",
    [
        "1899/12",
        "2028/01",
        "2009/00",
        "2009/13",
        "2009-08",
        "09/2009",
        "2009/8",
        "２００９/08",
        2009,
        True,
        {"y": 2009},
    ],
)
def test_malformed_date_is_refused(date):
    with pytest.raises(ValueError):
        _one(PROD_DATE=date)
    with pytest.raises(ValueError):
        _one(DISC_DATE=date)


@pytest.mark.parametrize("key, value", [("FIELDTYPE", 1), ("STATUS", False)])
def test_non_text_attribute_is_refused(key, value):
    with pytest.raises(ValueError, match=key):
        _one(**{key: value})


@pytest.mark.parametrize(
    "feature",
    [
        {"attributes": {"OBJECTID": 1, "FIELDNAME": " "}},
        {"attributes": {"OBJECTID": 1, "FIELDNAME": None}},
        {"attributes": {"OBJECTID": True, "FIELDNAME": "A"}},
        {"attributes": {"OBJECTID": 1.0, "FIELDNAME": "A"}},
        {"attributes": []},
    ],
)
def test_bad_key_is_refused(feature):
    with pytest.raises(ValueError):
        _rows(feature)


def test_truncated_or_malformed_snapshot_is_refused():
    with pytest.raises(ValueError, match="truncated"):
        build_fields_table(
            _raw(_feature(1, "A"), exceededTransferLimit=True),
            source_url=URL,
            retrieved_at=RETRIEVED,
        )
    for raw in (b'{"features": [], "a": NaN}', b'{"rows": []}', b"\xff"):
        with pytest.raises(ValueError):
            build_fields_table(raw, source_url=URL, retrieved_at=RETRIEVED)
    with pytest.raises(TypeError):
        build_fields_table("{}", source_url=URL, retrieved_at=RETRIEVED)


@pytest.mark.parametrize("retrieved", ["", "2027-01-02", "yesterday", None])
def test_provenance_is_required(retrieved):
    with pytest.raises(ValueError):
        build_fields_table(_raw(), source_url=URL, retrieved_at=retrieved)
