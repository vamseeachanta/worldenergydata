"""Offline tests from the BSEE 5010 fixture through the underwriting payload."""

import json
import re
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from worldenergydata.bsee.borehole_status import (
    STATUS_MEANINGS,
    aggregate_status,
    load_boreholes,
)
from worldenergydata.common.fields_registry import FieldsRegistry, load_fields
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
    depths = {"G16942": 1000, "G31751": 2000}
    observations = [
        {
            "ASSET_OR_LEASE": "G16942",
            "ASSET_CLASS": "well",
            "SCOPE": "installed",
            "PERCENTILE": "P50",
            "CURRENCY": "USD",
            "UNIT": "lease total",
            "ESTIMATE_USD_MM": "21.5",
            "ASSET_COUNT": "3",
            "SOURCE_TITLE": "Synthetic BSEE source",
            "SOURCE_URL": "https://example.org/costs",
            "ACCESSED_DATE": "2026-01-01",
        }
    ]
    return summary.pop("attributed"), summary, registry, depths, observations


def test_only_ta_and_com_get_the_bottom_lease_depth_cost():
    badges = well_plugging_by_field(*snapshot())
    badge = badges["big_foot"]
    # Synthetic depths: 1000 ft * 0.3048 * $0.015M/m + $8M = $12.572M.
    assert badge["ta_count"] == badge["com_count"] == 1
    assert badge["cost_musd"] == 25.1
    assert badge["source_date"] == "2026-01-02"
    assert badges["anchor"]["cost_musd"] == 17.1
    assert badges["buckskin"]["cost_musd"] == 0  # PA only
    assert "julia" not in badges  # No attributed records
    assert "uncited screening assumption" in badge["basis"]
    assert "no stated price year" in badge["basis"]
    assert "unregistered field leases are not counted" in badge["basis"]
    assert "2025" not in badge["basis"]
    assert badge["bsee_p50_musd"] == 21.5
    assert badge["bsee_well_count"] == 3
    assert "Synthetic BSEE source" in badge["bsee_basis"]
    assert "2026-01-01" in badge["bsee_basis"]
    assert "https://example.org/costs" in badge["bsee_basis"]
    assert badges["anchor"]["bsee_p50_musd"] is None


def test_each_bottom_lease_is_priced_independently_within_one_field():
    rows, summary, registry, depths, observations = snapshot()
    registry = FieldsRegistry(
        [
            (
                replace(field, leases=(*field.leases, "G00002"))
                if field.canonical_id == rows[0]["field_id"]
                else field
            )
            for field in registry.fields
        ]
    )
    summary["fields"][0]["registered_leases"].append("G00002")
    rows[0]["bottom_lease"] = "G00002"
    depths["G00002"] = 3000
    badges = well_plugging_by_field(rows, summary, registry, depths, observations)
    # $12.572M at 1000 ft + $21.716M at 3000 ft; surface lease is ignored.
    assert badges[rows[0]["field_id"]]["cost_musd"] == 34.3


@pytest.mark.parametrize("depth", [None, True, 0, -1, float("nan"), float("inf")])
def test_priced_boreholes_require_a_finite_positive_lease_depth(depth):
    rows, summary, registry, depths, observations = snapshot()
    depths[rows[0]["bottom_lease"]] = depth
    with pytest.raises(ValueError, match="lease depth"):
        well_plugging_by_field(rows, summary, registry, depths, observations)


@pytest.mark.parametrize("status, key", [("DSI", "dsi_count"), ("DRL", "drl_count")])
def test_suspended_and_drilling_boreholes_are_counted_but_not_priced(status, key):
    badge = well_plugging_by_field(*snapshot(status))["big_foot"]
    assert badge[key] == 1
    assert badge["cost_musd"] == 12.6
    assert "DSI and DRL are not plugged, not priced" in badge["basis"]


@pytest.mark.parametrize("status", ["", "NEW"])
def test_incomplete_status_evidence_suppresses_only_affected_field(status):
    badges = well_plugging_by_field(*snapshot(status))
    assert "big_foot" not in badges
    assert badges["anchor"]["com_count"] == 1


@pytest.mark.parametrize("lease", ["", "G00001", "G31751"])
def test_missing_or_conflicting_bottom_lease_cannot_use_surface(lease):
    rows, summary, registry, depths, observations = snapshot()
    rows[0]["bottom_lease"] = lease
    with pytest.raises(ValueError, match="bottom lease"):
        well_plugging_by_field(rows, summary, registry, depths, observations)


def test_duplicate_api_or_inconsistent_snapshot_cannot_change_exposure():
    rows, summary, registry, depths, observations = snapshot()
    with pytest.raises(ValueError, match="Duplicate API12"):
        well_plugging_by_field(rows + rows[:1], summary, registry, depths, observations)
    with pytest.raises(ValueError, match="Incomplete"):
        well_plugging_by_field(rows[:-1], summary, registry, depths, observations)
    rows[0]["status_code"] = "PA"
    with pytest.raises(ValueError, match="status counts"):
        well_plugging_by_field(rows, summary, registry, depths, observations)


def test_changed_registry_coverage_requires_a_new_extract():
    rows, summary, registry, depths, observations = snapshot()
    summary["fields"][0]["registered_leases"].append("G00001")
    with pytest.raises(ValueError, match="changed leases"):
        well_plugging_by_field(rows, summary, registry, depths, observations)


def test_saved_badges_match_current_registry_and_bsee_extract():
    from scripts.lower_tertiary import build_lifecycle_posters as builder

    saved = json.loads((builder.HERE / "_explorer.json").read_text(encoding="utf-8"))
    facts = json.loads(builder.FACTS.read_text(encoding="utf-8"))
    badges = builder._well_plugging()
    directory = ROOT / "data/modules/bsee/borehole_status"
    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    rows = json.loads((directory / "attributed.json").read_text(encoding="utf-8"))
    assert len(rows) == summary["joined_boreholes"] == 268
    poster_ids = {fact["id"] for fact in facts}
    assert set(badges) == {
        item["field_id"]
        for item in summary["fields"]
        if item["field_id"] in poster_ids
        and item["borehole_count"]
        and not set(item["status_counts"]) - set(STATUS_MEANINGS)
    }
    for fact in facts:
        field_id = fact["id"]
        expected = builder.facts_to_field(fact)["risk"]["well_plugging"]
        assert expected == badges[field_id]
        assert saved["fields"][field_id]["risk"]["well_plugging"] == expected
        html = (builder.HERE / f"{field_id}_lifecycle.html").read_text(encoding="utf-8")
        payload = json.loads(re.search(r"const FIELD = (\{.*?\n\});", html, re.S)[1])
        assert payload["risk"]["well_plugging"] == expected
    assert badges["jack_st_malo"]["ta_count"] == 3
    assert badges["jack_st_malo"]["com_count"] == 24
    assert badges["jack_st_malo"]["cost_musd"] == 1080.9
    assert badges["big_foot"]["cost_musd"] == 285.6
    assert badges["stones"]["cost_musd"] == 412.4
    assert badges["tiber"]["cost_musd"] == 0
    assert sum(b["ta_count"] + b["com_count"] for b in badges.values()) == 64
    assert sum(b["cost_musd"] for b in badges.values()) == pytest.approx(2510.0)
    assert sum(b["dsi_count"] for b in badges.values()) == 20
    assert sum(b["drl_count"] for b in badges.values()) == 2
    assert sum(b["bsee_well_count"] for b in badges.values()) == 85
    assert sum(b["bsee_p50_musd"] or 0 for b in badges.values()) == pytest.approx(
        2451.7
    )


def test_missing_snapshot_stops_the_poster_build(tmp_path, monkeypatch):
    from scripts.lower_tertiary import build_lifecycle_posters as builder

    builder._well_plugging.cache_clear()
    monkeypatch.setattr(builder, "_SRC", tmp_path / "src")
    try:
        with pytest.raises(FileNotFoundError, match="borehole_status"):
            builder._well_plugging()
    finally:
        builder._well_plugging.cache_clear()


@pytest.mark.parametrize(
    "column, value",
    [
        ("ESTIMATE_USD_MM", False),
        ("ESTIMATE_USD_MM", True),
        ("ASSET_COUNT", True),
        ("ASSET_COUNT", 1.9),
        ("ASSET_COUNT", -0.5),
    ],
)
def test_invalid_bsee_lease_totals_are_rejected(column, value):
    inputs = snapshot()
    inputs[-1][0][column] = value
    with pytest.raises(ValueError, match="BSEE P50"):
        well_plugging_by_field(*inputs)


@pytest.mark.parametrize("column", ["ESTIMATE_USD_MM", "ASSET_COUNT"])
def test_lease_inputs_require_numbers_or_decimal_csv_text(column):
    inputs = snapshot()
    row = inputs[-1][0]
    for invalid in (
        np.bool_(True),
        np.timedelta64(1, "ns"),
        np.datetime64("2024-01-01"),
        np.ma.masked,
        float("nan"),
        None,
        timedelta(days=1),
        datetime(2024, 1, 1),
        1j,
        np.complex128(1j),
        "1_0",
        "bad",
    ):
        row[column] = invalid
        with pytest.raises((ValueError, TypeError)):
            well_plugging_by_field(*inputs)
    row[column] = np.int32(3)
    badge = well_plugging_by_field(*inputs)["big_foot"]
    assert badge["bsee_well_count"] == 3
    assert badge["bsee_p50_musd"] == (3.0 if column == "ESTIMATE_USD_MM" else 21.5)
    del row[column]
    with pytest.raises(KeyError, match=column):
        well_plugging_by_field(*inputs)


def test_numpy_integer_depth_is_in_feet_but_numpy_time_is_invalid():
    inputs = snapshot()
    depths = inputs[3]
    depths["G16942"] = np.int32(1000)
    assert well_plugging_by_field(*inputs)["big_foot"]["cost_musd"] == 25.1
    for invalid in (
        np.bool_(True),
        np.timedelta64(1000, "ns"),
        np.ma.masked,
        1j,
        "1000",
    ):
        depths["G16942"] = invalid
        with pytest.raises(ValueError, match="depth"):
            well_plugging_by_field(*inputs)
