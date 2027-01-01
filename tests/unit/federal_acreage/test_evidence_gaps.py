"""Independent hand calculations on the existing synthetic PLSS fixture.

BLM Manual of Surveying Instructions (2009), paragraph 3-32, defines nominal
quarter-quarter subdivisions; the pilot fixes each cell at 40 acres.
Expected acreage below is cell count times 40, never evaluator-derived.
"""

import pytest

from tests.unit.federal_acreage.fixture_paths import FIXTURE
from worldenergydata.federal_acreage.evidence import _stale_status, evaluate
from worldenergydata.federal_acreage.models import FederalLandRecord
from worldenergydata.federal_acreage.provider import FixtureRecordProvider
from worldenergydata.federal_acreage.report import render_html, write_outputs


def inputs():
    provider = FixtureRecordProvider(FIXTURE)
    _, sources = provider.records_for_tract(provider.tract)
    return provider.tract, sources


def lease(serial, aliquots, **changes):
    data = dict(
        record_serial=serial,
        record_type="lease",
        record_status="active",
        aliquots=aliquots,
        area={"value": 40, "unit": "acres"},
        source_id="fixture-mlrs-synthetic",
    )
    return FederalLandRecord(**(data | changes))


@pytest.mark.parametrize("geometry", [None, []])
def test_unlocated_lease_does_not_establish_lease_split(geometry):
    """One located cell gives 40 covered acres; an unlocated lease may overlap.

    Eight tract cells total 320 acres; 320 - 40 = 280 acres lack located
    records. Neither a complete leased union nor a nonleased union is known.
    """
    tract, sources = inputs()
    records = [lease("LOCATED", ["NE-NE"]), lease("UNLOCATED", geometry)]
    result = evaluate(tract, records, sources)
    assert result.acreage.federal_record_coverage_acres.value == 40
    assert result.acreage.no_record_acres.value == 280
    for item in (
        result.acreage.leased_acres,
        result.acreage.expired_or_nonleased_acres,
    ):
        assert item.status == "ambiguous"
        assert item.value is None
        assert item.note
    assert "missing_geometry" in {e.kind for e in result.exceptions}
    assert result.screening_status == "evidence_partial"


def test_parcel_record_does_not_establish_nonleased_acreage():
    """A 40-acre public parcel establishes coverage, not absence of a lease."""
    tract, sources = inputs()
    result = evaluate(
        tract, [lease("PARCEL", ["NE-NE"], record_type="parcel")], sources
    )
    assert result.acreage.federal_record_coverage_acres.value == 40
    assert result.acreage.leased_acres.status == "ambiguous"
    assert result.acreage.expired_or_nonleased_acres.status == "ambiguous"
    assert "lease_status_not_established" in {e.kind for e in result.exceptions}
    assert result.screening_status == "evidence_partial"


def test_conflicting_lease_status_counts_coverage_once():
    """Active and expired claims on the same cell: union=40; split unknown."""
    tract, sources = inputs()
    records = [
        lease("ACTIVE", ["NE-NE"]),
        lease("EXPIRED", ["NE-NE"], record_status="expired"),
    ]
    result = evaluate(tract, records, sources)
    assert result.acreage.federal_record_coverage_acres.value == 40
    assert result.acreage.leased_acres.status == "ambiguous"
    assert result.acreage.expired_or_nonleased_acres.status == "ambiguous"
    assert next(e for e in result.exceptions if e.kind == "overlap").acres == 40


def test_hectare_definition_independently_calculated():
    """NIST HB44 (2026), Appendix C, Units of Area: 1 acre=0.40468564224 ha.

    Exactly 0.40468564224 ha / 0.40468564224 ha per acre = 1 acre.
    Geometry is deliberately missing so this tests conversion alone.
    """
    tract, sources = inputs()
    result = evaluate(
        tract,
        [lease("METRIC", None, area={"value": 0.40468564224, "unit": "hectares"})],
        sources,
    )
    assert result.records[0].area_acres.value == pytest.approx(1)


def test_gap_outputs_preserve_markers_and_escape_input(tmp_path):
    """Unknown is null in JSON and visible in HTML; no title inference."""
    import json

    tract, sources = inputs()
    tract.label = '<script>alert("fixture")</script>'
    result = evaluate(
        tract, [lease("PARCEL", ["NE-NE"], record_type="parcel")], sources
    )
    outputs = write_outputs(result, tmp_path, "gaps")
    payload = json.loads(outputs["result_json"].read_text())
    html = outputs["report_html"].read_text()
    assert payload == result.model_dump(mode="json")
    assert payload["acreage"]["leased_acres"]["value"] is None
    assert "ambiguous" in html
    assert "&lt;script&gt;" in html
    assert "<script>" not in html
    assert result.title_chain_gap.statement in html
    assert html == render_html(result)


@pytest.mark.parametrize("area, ambiguous", [(40.5, False), (40.6, True)])
def test_pilot_tolerance_boundary(area, ambiguous):
    """README pilot policy: one cell=40 acres; 40.5-40=0.5 is permitted.

    40.6-40=0.6 exceeds the fixture-only 0.5-acre discrepancy threshold.
    This is not a cadastral acceptance limit.
    """
    tract, sources = inputs()
    result = evaluate(
        tract,
        [lease("BOUNDARY", ["NE-NE"], area={"value": area, "unit": "acres"})],
        sources,
    )
    assert (result.acreage.leased_acres.status == "ambiguous") == ambiguous
    assert result.acreage.federal_record_coverage_acres.value == 40


@pytest.mark.parametrize("label", ["../escape", "/escape", "nested/file"])
def test_report_label_cannot_escape_destination(tmp_path, label):
    """An output label cannot write beyond the caller-selected directory."""
    tract, sources = inputs()
    result = evaluate(tract, [], sources)
    with pytest.raises(ValueError, match="filename slug"):
        write_outputs(result, tmp_path, label)
    assert list(tmp_path.iterdir()) == []


def test_nonconcurrent_leases_at_common_data_date():
    from datetime import datetime, timezone

    tract, sources = inputs()
    tract.aliquots = ["NE-NE", "NW-NE"]
    tract.gross_area_acres = 80
    january = datetime(2026, 1, 1, tzinfo=timezone.utc)
    sources[0].retrieved_at = january
    sources.append(
        sources[0].model_copy(
            update={"source_id": "later", "retrieved_at": january.replace(month=7)}
        )
    )
    records = [
        lease("EARLY", ["NE-NE"], expiration_date="2026-03-01"),
        lease("LATE", ["NW-NE"], source_id="later", effective_date="2026-06-01"),
    ]
    result = evaluate(tract, records, sources)
    assert result.data_as_of == january
    assert result.acreage.federal_record_coverage_acres.value == 80
    assert result.acreage.leased_acres.status == "ambiguous"
    assert result.acreage.expired_or_nonleased_acres.status == "ambiguous"
    assert [(e.kind, e.record_serials) for e in result.exceptions] == [
        ("stale_status", ["LATE"])
    ]


def test_expired_before_effective_date():
    tract, sources = inputs()
    record = lease(
        "FUTURE", ["NE-NE"], record_status="expired", effective_date="2027-01-01"
    )
    result = evaluate(tract, [record], sources)
    assert result.acreage.expired_or_nonleased_acres.status == "ambiguous"
    assert result.acreage.leased_acres.status == "ambiguous"
    assert result.exceptions[0].kind == "stale_status"


def test_status_requires_a_record_and_a_calendar_date():
    from datetime import date, datetime, timedelta

    import numpy as np

    record = lease("ACTIVE", ["NE-NE"], effective_date="2026-01-01")
    day = date(2026, 1, 1)
    assert not _stale_status(record, day)
    undated = lease("UNDATED", ["NE-NE"])
    for invalid in (
        True,
        np.bool_(False),
        np.ma.masked,
        float("nan"),
        None,
        np.int32(1),
        timedelta(days=1),
        np.timedelta64(1, "D"),
        datetime(2026, 1, 1),
        np.datetime64("2026-01-01"),
        1j,
        "bad date",
    ):
        with pytest.raises(ValueError):
            _stale_status(undated, invalid)
        with pytest.raises(ValueError):
            _stale_status(invalid, day)


def test_hectares_just_outside_pilot_tolerance():
    # Sixteen cells total 640 acres. The lower allowed limit is
    # 639.5 * 0.40468564224 = 258.79646821248 hectares.
    tract, sources = inputs()
    quarters = ("NE", "NW", "SE", "SW")
    cells = [f"{a}-{b}" for a in quarters for b in quarters]
    record = lease("METRIC", cells, area={"value": 258.79646821, "unit": "hectares"})
    result = evaluate(tract, [record], sources)
    assert result.records[0].area_acres.status == "ambiguous"
    assert result.acreage.leased_acres.status == "ambiguous"
    assert result.exceptions[0].kind == "unit_ambiguous"


@pytest.mark.parametrize("ids", [("a", "b"), ("b", "a")])
def test_same_instant_sources_use_earliest_calendar_date(ids):
    """Both stamps are 2026-01-02T00:00Z; source B's stated date is 1 January.

    The earliest stated retrieval date is 2026-01-01, so a lease effective on
    2026-01-02 is not yet active: 2 cells x 40 = 80 acres covered, split
    ambiguous, whichever identifier sorts first.
    """
    from datetime import datetime, timedelta, timezone

    tract, sources = inputs()
    tract.aliquots = ["NE-NE", "NW-NE"]
    tract.gross_area_acres = 80
    first, second = ids
    utc_stamp = datetime(2026, 1, 2, tzinfo=timezone.utc)
    mountain = utc_stamp.astimezone(timezone(timedelta(hours=-7)))
    base = sources[0]
    sources = [
        base.model_copy(update={"source_id": first, "retrieved_at": utc_stamp}),
        base.model_copy(update={"source_id": second, "retrieved_at": mountain}),
    ]
    records = [
        lease(
            "NEW",
            ["NE-NE"],
            source_id=first,
            effective_date="2026-01-02",
            expiration_date="2029-01-01",
        ),
        lease(
            "OLD",
            ["NW-NE"],
            source_id=second,
            effective_date="2019-06-01",
            expiration_date="2029-01-01",
        ),
    ]
    result = evaluate(tract, records, sources)
    assert result.data_as_of == utc_stamp
    assert result.data_as_of.utcoffset() == timedelta(hours=-7)
    assert result.acreage.federal_record_coverage_acres.value == 80
    assert result.acreage.leased_acres.status == "ambiguous"
    assert result.acreage.expired_or_nonleased_acres.status == "ambiguous"
    assert [(e.kind, e.record_serials) for e in result.exceptions] == [
        ("stale_status", ["NEW"])
    ]
    assert result.screening_status == "evidence_partial"
