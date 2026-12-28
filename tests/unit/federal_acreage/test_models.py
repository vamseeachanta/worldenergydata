import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from pydantic import ValidationError

from tests.unit.federal_acreage.fixture_paths import FIXTURE
from worldenergydata.federal_acreage.evidence import evaluate
from worldenergydata.federal_acreage.models import (
    RecordArea,
    SourcedValue,
    SourceRef,
    TractOfInterest,
)
from worldenergydata.federal_acreage.provider import FixtureRecordProvider


def test_tract_validation():
    provider = FixtureRecordProvider(FIXTURE)
    tract = provider.tract.model_dump()
    tract["gross_area_acres"] = 319
    with pytest.raises(ValidationError):
        TractOfInterest(**tract)
    tract["gross_area_acres"] = 320
    tract["aliquots"][0] = "BAD"
    with pytest.raises(ValidationError):
        TractOfInterest(**tract)


@pytest.mark.parametrize("status", ["unavailable", "ambiguous"])
def test_marker_states(status):
    marker = SourcedValue(
        value=None, status=status, source_id=None, note="Unknown geometry"
    )
    assert marker.model_dump()["value"] is None
    with pytest.raises(ValidationError):
        SourcedValue(value=40, status=status, source_id=None, note="Unknown geometry")
    with pytest.raises(ValidationError):
        SourcedValue(value=40, status="available", source_id=None, note=None)


def test_schema_shape_round_trip():
    provider = FixtureRecordProvider(FIXTURE)
    result = evaluate(provider.tract, *provider.records_for_tract(provider.tract))
    payload = json.loads(result.model_dump_json())
    assert payload["schema_version"] == "federal-acreage-result-v1"
    assert payload["screening_status"] == "evidence_partial"
    assert payload["title_chain_gap"]["status"] == "not_evaluated"
    expected = dict(
        gross_area_acres=320.0,
        federal_record_coverage_acres=280.0,
        leased_acres=200.0,
        expired_or_nonleased_acres=80.0,
        no_record_acres=40.0,
    )
    assert set(payload["acreage"]) == set(expected)
    for key, value in expected.items():
        derived = key == "no_record_acres"
        assert payload["acreage"][key] == dict(
            value=value,
            status="available",
            source_id=(
                "tract-input"
                if key == "gross_area_acres"
                else "derived-no-record" if derived else "fixture-mlrs-synthetic"
            ),
            note=(
                "derived: tract gross area minus federal-record coverage; "
                "not a federal-record value"
                if derived
                else None
            ),
        )
        assert isinstance(payload["acreage"][key]["value"], float)
    assert type(result).model_validate_json(result.model_dump_json()) == result


def test_reversed_lease_dates_rejected():
    from worldenergydata.federal_acreage.models import FederalLandRecord

    with pytest.raises(ValidationError, match="Expiration precedes effectiveness"):
        FederalLandRecord(
            record_serial="SYN-REVERSED",
            record_type="lease",
            record_status="expired",
            effective_date="2030-01-01",
            expiration_date="2024-01-01",
            area={"value": 40.0, "unit": "acres"},
            aliquots=["NE-NE"],
            source_id="fixture-mlrs-synthetic",
        )


@pytest.mark.parametrize(
    "field, value",
    [
        ("section", True),
        ("section", "1"),
        ("township", ""),
        ("state", "  "),
        ("principal_meridian", " "),
        ("range", ""),
    ],
)
def test_invalid_grid(field, value):
    tract = json.loads(FIXTURE.read_text())["tract"]
    with pytest.raises(ValidationError, match=field):
        TractOfInterest.model_validate(tract | {field: value})


@pytest.mark.parametrize(
    "stamp",
    [
        "20260101",
        20260101,
        "1767225600.0",
        "2026-01-01T12:00:00",
        "2026-01-01T00:00:00-05:60",
        "2026-01-01T00:00:00+24:00",
        "2026-01-01T00:00:00+01:00:30",
        "2026-01-01X00:00:00Z",
        datetime(2026, 1, 1, tzinfo=timezone.utc),
        np.int32(20260101),
    ],
)
def test_retrieval_requires_explicit_timezone(stamp):
    source = json.loads(FIXTURE.read_text())["sources"][0]
    with pytest.raises(ValidationError, match="retrieved_at"):
        SourceRef.model_validate(source | {"retrieved_at": stamp})


@pytest.mark.parametrize(
    "zone, minutes", [("Z", 0), ("z", 0), ("+00:59", 59), ("-23:59", -1439)]
)
def test_retrieval_preserves_valid_offset(zone, minutes):
    source = json.loads(FIXTURE.read_text())["sources"][0]
    stamp = "2026-01-01T00:00:00" + zone
    parsed = SourceRef.model_validate(source | {"retrieved_at": stamp})
    assert parsed.retrieved_at.utcoffset() == timedelta(minutes=minutes)


@pytest.mark.parametrize(
    "value",
    [
        True,
        False,
        np.bool_(True),
        np.bool_(False),
        np.ma.masked,
        float("nan"),
        None,
        timedelta(seconds=40),
        np.timedelta64(40, "ns"),
        datetime(2026, 1, 1),
        np.datetime64("2026-01-01", "ns"),
        complex(40, 1),
        np.complex128(40 + 1j),
        "invalid",
    ],
)
def test_invalid_area_and_retrieval_inputs(value):
    source = json.loads(FIXTURE.read_text())["sources"][0]
    with pytest.raises(ValidationError, match="retrieved_at"):
        SourceRef.model_validate(source | {"retrieved_at": value})
    with pytest.raises(ValidationError, match="value"):
        RecordArea(value=value, unit="hectares")


def test_record_area_accepts_integer_measurements():
    assert RecordArea(value=np.int32(40), unit="acres").value == 40
    assert RecordArea(value=0, unit="acres").value == 0
