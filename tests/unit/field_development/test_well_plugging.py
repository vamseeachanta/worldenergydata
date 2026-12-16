"""Offline tests from the BSEE 5010 fixture through the underwriting payload."""

import json
from pathlib import Path

import pytest

from worldenergydata.bsee.borehole_status import aggregate_status, load_boreholes
from worldenergydata.common.fields_registry import load_fields
from worldenergydata.field_development.well_plugging import well_plugging_by_field

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "tests/fixtures/bsee/borehole_status"


def snapshot(status="TA"):
    registry = load_fields(FIXTURES / "registry.yml")
    with (FIXTURES / "5010_sample.txt").open(encoding="utf-8") as stream:
        rows = load_boreholes(stream)
    # Different API12s on the same API10 count independently. The surface
    # lease belongs to another field and must not get the second borehole.
    rows.append(
        {
            **rows[0],
            "API Well Number": "608124005901",
            "Bottom Lease Number": "OCS-G 16942",
            "Surface Lease Number": "G31751",
            "Status Code": status,
        }
    )
    summary = aggregate_status(rows, registry)
    summary["source_retrieved_at_utc"] = "2026-01-02T12:00:00+00:00"
    return summary.pop("attributed"), summary, registry


def test_only_ta_and_com_get_the_gom_base_cost():
    badges = well_plugging_by_field(*snapshot())
    badge = badges["big_foot"]
    # One TA, one COM and one ST. The model's GoM base is $8M per API12.
    assert badge["ta_count"] == badge["com_count"] == 1
    assert badge["per_borehole_musd"] == 8
    assert badge["cost_musd"] == 16
    assert badge["source_date"] == "2026-01-02"
    assert badges["anchor"]["cost_musd"] == 8
    assert badges["buckskin"]["cost_musd"] == 0  # PA only
    assert "julia" not in badges  # No attributed records


@pytest.mark.parametrize("status", ["", "NEW"])
def test_incomplete_status_evidence_suppresses_only_affected_field(status):
    badges = well_plugging_by_field(*snapshot(status))
    assert "big_foot" not in badges
    assert badges["anchor"]["com_count"] == 1


@pytest.mark.parametrize("lease", ["", "G00001", "G31751"])
def test_missing_or_conflicting_bottom_lease_cannot_use_surface(lease):
    rows, summary, registry = snapshot()
    rows[0]["bottom_lease"] = lease
    with pytest.raises(ValueError, match="bottom lease"):
        well_plugging_by_field(rows, summary, registry)


def test_duplicate_api_or_inconsistent_snapshot_cannot_change_exposure():
    rows, summary, registry = snapshot()
    with pytest.raises(ValueError, match="Duplicate API12"):
        well_plugging_by_field(rows + rows[:1], summary, registry)
    with pytest.raises(ValueError, match="Incomplete"):
        well_plugging_by_field(rows[:-1], summary, registry)
    rows[0]["status_code"] = "PA"
    with pytest.raises(ValueError, match="status counts"):
        well_plugging_by_field(rows, summary, registry)


def test_changed_registry_coverage_requires_a_new_extract():
    rows, summary, registry = snapshot()
    summary["fields"][0]["registered_leases"].append("G00001")
    with pytest.raises(ValueError, match="changed leases"):
        well_plugging_by_field(rows, summary, registry)


def test_saved_badges_match_current_registry_and_bsee_extract():
    from scripts.lower_tertiary import build_lifecycle_posters as builder

    saved = json.loads((builder.HERE / "_explorer.json").read_text(encoding="utf-8"))
    facts = json.loads(builder.FACTS.read_text(encoding="utf-8"))
    badges = builder._well_plugging()
    assert set(badges) == {
        field.canonical_id
        for field in load_fields().fields
        if "lower tertiary" in field.play.lower()
    }
    for fact in facts:
        field_id = fact["id"]
        expected = builder.facts_to_field(fact)["risk"]["well_plugging"]
        assert expected == badges[field_id]
        assert saved["fields"][field_id]["risk"]["well_plugging"] == expected
    assert badges["jack_st_malo"]["ta_count"] == 4
    assert badges["jack_st_malo"]["com_count"] == 23
    assert badges["jack_st_malo"]["cost_musd"] == 216
    assert badges["tiber"]["cost_musd"] == 0
