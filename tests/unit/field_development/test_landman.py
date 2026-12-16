"""Unit tests for the landman lease-panel builder (issue #951)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from worldenergydata.field_development.landman import (
    PENDING_ATTRS,
    build_landman,
    load_lease_snapshot,
)

SNAPSHOT = Path(__file__).resolve().parents[3] / "data/modules/bsee/leases"

FACTS = {
    "operator": "Chevron",
    "working_interest": [
        {"name": "Chevron", "wi": 51, "operator": True},
        {"name": "Equinor", "wi": 24.5, "operator": False},
        {"name": "Suncor", "wi": 24.5, "operator": False},
    ],
}
LEASE_ROWS = {
    "G17015": {"lease_name": "Jack", "water_depth_ft": 7000, "dev_system": "subsea20"},
}


def test_build_landman_rows_and_fieldlevel():
    lm = build_landman(
        FACTS,
        ["G17015", "G17016", "G18745"],
        ["WR678", "WR758", "WR759"],
        LEASE_ROWS,
        959,
        "Walker Ridge 678",
    )
    assert lm["n_leases"] == 3
    # Field-level blocks list (NOT per-lease), operator + partner WI are real.
    assert lm["blocks"] == ["WR678", "WR758", "WR759"]
    assert lm["operator"] == "Chevron"
    assert lm["working_interest"][0]["name"] == "Chevron"
    assert lm["ingest_issue"] == 959


def test_no_per_lease_block_from_registry_alone():
    # False-precision guard (#951 r1 f4): leases and blocks are unpaired parallel
    # lists. Without BSEE there is no reliable pairing.
    lm = build_landman(
        FACTS, ["G17015", "G17016"], ["WR678", "WR758", "WR759"], {}, 959
    )
    for row in lm["leases"]:
        assert "area_block" not in row
    assert PENDING_ATTRS and "per_lease_block" in lm["pending"]


def test_join_and_placeholders():
    lm = build_landman(FACTS, ["G17015", "G17016"], ["WR678"], LEASE_ROWS, 959)
    matched = lm["leases"][0]
    assert matched["lease_num"] == "G17015"
    assert matched["water_depth_ft"] == 7000 and matched["dev_system"] == "subsea20"
    # Unmatched lease: real fields null, still listed (never dropped).
    unmatched = lm["leases"][1]
    assert unmatched["lease_num"] == "G17016"
    assert unmatched["water_depth_ft"] is None
    # Workbook-only rows cannot supply BSEE attributes.
    for attr in (
        "status",
        "effective_date",
        "expiration_date",
        "per_lease_working_interest",
    ):
        assert attr in lm["pending"]


def test_lease_normalization():
    rows = {
        "G25806": {"lease_name": "Buckskin", "water_depth_ft": 6800, "dev_system": "x"}
    }
    lm = build_landman(FACTS, ["OCS-G 25806"], ["KC872"], rows, 959)
    assert lm["leases"][0]["water_depth_ft"] == 6800


def test_public_snapshot_joins_variants_without_workbook_and_preserves_field_split():
    rows, retrieved = load_lease_snapshot(SNAPSHOT)
    panel = build_landman(
        FACTS,
        ["OCS-G 16942", "G99999"],
        ["AA101"],
        {},
        959,
        bsee_rows=rows,
        bsee_retrieved=retrieved,
    )
    matched, missing = panel["leases"]
    assert matched["lease_num"] == "OCS-G 16942"
    assert matched["area_block"] == "WR029"
    assert matched["water_depth_ft"] is None
    assert matched["expiration_date"] is None
    assert matched["expected_expiration_date"] == "2006-08-31"
    assert matched["working_interest"][0]["gwi_pct"] == 27.5
    assert panel["working_interest"] == FACTS["working_interest"]
    assert "area_block" not in missing and "working_interest" not in missing
    assert panel["pending"] == PENDING_ATTRS


def test_owner_mismatch_rejected_even_if_lease_order_changes(tmp_path):
    for name in ("leases.json", "source_manifest.json"):
        (tmp_path / name).write_bytes((SNAPSHOT / name).read_bytes())
    panels = json.loads((SNAPSHOT / "panel_values.json").read_text())
    panels.reverse()
    path = tmp_path / "panel_values.json"
    path.write_text(json.dumps(panels))
    assert load_lease_snapshot(tmp_path) == load_lease_snapshot(SNAPSHOT)
    panels[0]["current_owners"][0]["ASSIGNMENT_PCT"] = 0
    path.write_text(json.dumps(panels))
    with pytest.raises(ValueError, match="Inconsistent BSEE owner"):
        load_lease_snapshot(tmp_path)
