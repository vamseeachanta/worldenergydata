"""NSTA wells-theme water-depth reader tests (#795).

Every feature collection below is synthetic: the well numbers and depths are
invented to exercise the reader and are not NSTA values.
"""

import json

import numpy as np
import pytest

from worldenergydata.ukcs.field_concept import ukcs_field_to_concept_with_metadata
from worldenergydata.ukcs.field_metadata import read_wells_theme_water_depth

URL = "https://example.invalid/nsta/wells/0/query"
RETRIEVED = "2026-12-24T12:00:00+00:00"


def _well(object_id, origin, field="FORTIES", depth=100.0, **extra):
    attrs = {"OBJECTID": object_id, "WELLORIGIN": origin, "TARGETFLD": field}
    attrs["WATDEP_M"] = depth
    attrs.update(extra)
    return {"attributes": attrs}


def _bytes(*features, **doc):
    return json.dumps({"features": list(features), **doc}).encode()


def _read(raw, field="Forties"):
    return read_wells_theme_water_depth(
        raw, field, source_url=URL, retrieved_at=RETRIEVED
    )


SNAPSHOT = _bytes(
    _well(1, "21/10- 1", depth=100.0),
    _well(2, "21/10- 1", depth=100.0),  # sidetrack: same top hole, counted once
    _well(3, "21/10- 2", depth=110.0),
    _well(4, "21/10- 3", depth=130.0),
    _well(5, "21/10- 4", depth=None),  # no depth recorded
    _well(6, "3/04- 1", field="BRENT", depth=140.0),
    _well(7, "9/99- 1", field=None, depth=90.0),  # no target field
)


def test_median_over_top_holes_not_wellbores():
    rec = _read(SNAPSHOT)
    # Top holes 100, 110, 130 -> median 110 (wellbores 100, 100, 110, 130 -> 105).
    assert rec["water_depth_m"] == 110.0
    assert rec["matched"] is True
    assert rec["method"] == "median_of_top_holes"
    assert rec["top_hole_count"] == 3
    assert rec["wellbores_without_depth"] == 1
    assert rec["source"]["object_ids"] == [1, 2, 3, 4, 5]
    assert len(rec["source"]["sha256"]) == 64
    assert rec["recommendation_ready"] is False


def test_even_count_median_and_no_match():
    raw = _bytes(_well(1, "A", depth=100), _well(2, "B", depth=120))
    assert _read(raw)["water_depth_m"] == 110.0
    none = _read(raw, "NINIAN")
    assert none["matched"] is False and none["water_depth_m"] is None


@pytest.mark.parametrize(
    "bad",
    [-1.0, "100", True, [1], {"m": 1}],
)
def test_bad_depth_values_are_refused(bad):
    with pytest.raises(ValueError, match="WATDEP_M"):
        _read(_bytes(_well(1, "A", depth=bad)))


def test_nonfinite_and_truncated_snapshots_are_refused():
    with pytest.raises(ValueError, match="non-finite"):
        _read(b'{"features": [{"attributes": {"OBJECTID": 1, "WATDEP_M": NaN}}]}')
    with pytest.raises(ValueError, match="truncated"):
        _read(_bytes(_well(1, "A"), exceededTransferLimit=True))


def test_top_hole_with_two_depths_is_refused():
    raw = _bytes(_well(1, "A", depth=100.0), _well(2, "A", depth=101.0))
    with pytest.raises(ValueError, match="conflicting"):
        _read(raw)


@pytest.mark.parametrize(
    "attrs",
    [
        {"OBJECTID": True, "WELLORIGIN": "A", "TARGETFLD": "FORTIES"},
        {"OBJECTID": 1, "WELLORIGIN": " ", "TARGETFLD": "FORTIES"},
        {"OBJECTID": 1, "WELLORIGIN": "A", "TARGETFLD": 5},
    ],
)
def test_malformed_features_are_refused(attrs):
    with pytest.raises(ValueError):
        _read(json.dumps({"features": [{"attributes": attrs}]}).encode())


@pytest.mark.parametrize("name", [None, "", True, np.int32(3), b"FORTIES"])
def test_bad_field_name_is_refused(name):
    with pytest.raises(ValueError, match="field_name"):
        _read(SNAPSHOT, name)


def test_wells_depth_fills_only_an_absent_field_depth():
    rec = _read(SNAPSHOT)
    filled = ukcs_field_to_concept_with_metadata(
        {"field_name": "FORTIES"}, None, wells_depth=rec
    )
    assert filled.water_depth_m == 110.0
    nan_depth = ukcs_field_to_concept_with_metadata(
        {"field_name": "FORTIES", "water_depth_m": float("nan")}, None, wells_depth=rec
    )
    assert nan_depth.water_depth_m == 110.0
    kept = ukcs_field_to_concept_with_metadata(
        {"field_name": "FORTIES", "water_depth_m": 128.0}, None, wells_depth=rec
    )
    assert kept.water_depth_m == 128.0
    with pytest.raises(ValueError, match="field"):
        ukcs_field_to_concept_with_metadata(
            {"field_name": "BRENT"}, None, wells_depth=rec
        )
