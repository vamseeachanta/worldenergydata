"""Synthetic contract tests; no data feed or financial calculation is required."""

from copy import deepcopy

import pytest

from worldenergydata.common.fields_registry import load_fields
from worldenergydata.field_development.landman import PENDING_ATTRS, build_landman


def lens_availability(*args, **kwargs):
    from worldenergydata.field_development.lens_availability import lens_availability

    return lens_availability(*args, **kwargs)


@pytest.fixture
def registry(tmp_path):
    path = tmp_path / "fields.yml"
    path.write_text(
        "fields:\n"
        "  - canonical_id: offshore_sample\n"
        "    display_name: Offshore sample\n"
        "    region: offshore\n"
        "  - canonical_id: onshore_sample\n"
        "    display_name: Onshore sample\n"
        "    region: onshore\n",
        encoding="utf-8",
    )
    return load_fields(path)


def payload():
    return {
        "id": "offshore_sample",
        "performance": {
            "economics_status": "surfaced",
            "economics_basis": "life_to_date_pretax_npv_at_10pct",
            "npv_mm": -20.0,
            "breakeven_wti": 50.0,
            "sens_mm_per_dollar": 2.0,
        },
        "risk": {
            "hpht": {
                "severity": "within",
                "basis": "reservoir",
                "pressure_psi": 10000,
                "equip_rating_psi": 20000,
                "exceedance_pct": -50,
            },
            "decommissioning_status": "withheld_pending_redistribution_review",
            "decommissioning": {"cost_musd": 80.0},
        },
        "landman": build_landman({}, ["G00001"], ["AA001"], {}, 950),
    }


def project(registry, value):
    return lens_availability("offshore_sample", value, registry=registry)


def test_identity_fails_closed(registry):
    with pytest.raises(ValueError, match="canonical"):
        lens_availability("unknown", payload(), registry=registry)
    for bad in ({}, {"id": "onshore_sample"}, {"id": "Offshore sample"}):
        with pytest.raises(ValueError, match="identity"):
            project(registry, bad)


@pytest.mark.parametrize("field_id", ["offshore_sample", "onshore_sample"])
def test_absent_payload_preserves_registry_identity_and_region(registry, field_id):
    result = lens_availability(field_id, None, registry=registry)
    assert list(result) == ["economics", "underwriting", "landman"]
    for record in result.values():
        assert record["canonical_id"] == field_id
        assert record["region"] == registry.by_id(field_id).region
        assert record["status"] == "unavailable"
        assert record["reason"] == "absent_payload"
        assert record["missing_dimensions"]
        assert record["source_contract"]
    parts = result["underwriting"]["subpanels"]
    assert set(parts) == {"hpht", "decommissioning", "well_plugging"}
    for name, panel in parts.items():
        assert panel == {
            "status": "unavailable",
            "reason": "absent_payload",
            "missing_dimensions": [name],
        }


def test_independent_lenses_are_immutable_and_copy_no_results(registry):
    value = payload()
    before = deepcopy(value)
    result = project(registry, value)
    assert [r["status"] for r in result.values()] == ["available", "partial", "partial"]
    parts = result["underwriting"]["subpanels"]
    assert parts["hpht"]["status"] == "available"
    assert parts["decommissioning"]["status"] == "withheld"
    assert result["landman"]["missing_dimensions"] == PENDING_ATTRS
    assert "npv_mm" not in repr(result) and "cost_musd" not in repr(result)
    assert value == before and result == project(registry, value)
    result["landman"]["missing_dimensions"].clear()
    assert value == before and PENDING_ATTRS


@pytest.mark.parametrize(
    "status, expected",
    [
        ("withheld", "withheld"),
        ("withheld_pending_redistribution_review", "withheld"),
        ("early_life", "withheld"),
        ("future", "unavailable"),
        (None, "unavailable"),
    ],
)
@pytest.mark.parametrize("populated", [False, True])
def test_economics_status_precedes_null_or_stale_numbers(
    registry, status, expected, populated
):
    value = payload()
    value["performance"]["economics_status"] = status
    if not populated:
        for key in ("npv_mm", "breakeven_wti", "sens_mm_per_dollar"):
            value["performance"][key] = None
    record = project(registry, value)["economics"]
    assert record["status"] == expected
    assert record["reason"] == "source_status"


@pytest.mark.parametrize(
    "dimension", ["economics_basis", "npv_mm", "breakeven_wti", "sens_mm_per_dollar"]
)
@pytest.mark.parametrize("bad", [None, "unknown", True, float("nan"), float("inf")])
def test_incomplete_economics_is_unavailable(registry, dimension, bad):
    value = payload()
    value["performance"][dimension] = bad
    record = project(registry, value)["economics"]
    assert record["status"] == "unavailable"
    assert dimension in record["missing_dimensions"]


@pytest.mark.parametrize("npv", [-20.0, 0.0, 20.0])
def test_finite_signed_economics_remains_available(registry, npv):
    value = payload()
    value["performance"]["npv_mm"] = npv
    assert project(registry, value)["economics"]["status"] == "available"


@pytest.mark.parametrize("badge", [None, {}, {"severity": "future"}])
def test_absent_or_unknown_hpht_is_never_low_risk(registry, badge):
    value = payload()
    value["risk"]["hpht"] = badge
    record = project(registry, value)["underwriting"]
    assert record["subpanels"]["hpht"]["status"] == "unavailable"
    assert record["subpanels"]["decommissioning"]["status"] == "withheld"


def test_class_only_hpht_retains_partial_state(registry):
    value = payload()
    value["risk"]["hpht"] = {
        "severity": "class-only",
        "basis": "subsea_system",
        "class": "HPHT",
    }
    assert (
        project(registry, value)["underwriting"]["subpanels"]["hpht"]["status"]
        == "partial"
    )


@pytest.mark.parametrize(
    "field, bad",
    [("equip_rating_psi", 0), ("equip_rating_psi", -1), ("pressure_psi", -1)],
)
def test_impossible_hpht_comparison(registry, field, bad):
    value = payload()
    badge = value["risk"]["hpht"]
    badge.update(pressure_psi=25000, severity="over-rating", exceedance_pct=25)
    badge[field] = bad
    hpht = project(registry, value)["underwriting"]["subpanels"]["hpht"]
    assert hpht["status"] == "unavailable"
    assert hpht["missing_dimensions"] == [field]


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), "", True])
def test_invalid_ownership_keeps_lease_partial(registry, bad):
    value = payload()
    lease = value["landman"]["leases"][0]
    lease.update(
        status="active",
        effective_date="2020-01-01",
        expiration_date="2030-01-01",
        lease_type="oil",
        area_block="AA001",
        operator_of_record_history=["A"],
        current_owners=[{"ASSIGNMENT_PCT": 100.0}],
    )
    assert project(registry, value)["landman"]["status"] == "available"
    lease["current_owners"][0]["ASSIGNMENT_PCT"] = bad
    panel = project(registry, value)["landman"]
    assert panel["status"] == "partial"
    assert panel["missing_dimensions"] == ["per_lease_working_interest"]


@pytest.mark.parametrize("classification", [True, False, "", "   ", "\t", None, 1])
def test_class_only_hpht_requires_nonblank_string_or_pressure(registry, classification):
    value = payload()
    value["risk"]["hpht"] = {
        "severity": "class-only",
        "basis": "reservoir",
        "class": classification,
    }
    record = project(registry, value)["underwriting"]["subpanels"]["hpht"]
    assert record["status"] == "unavailable"
    value["risk"]["hpht"]["pressure_psi"] = 10000
    assert (
        project(registry, value)["underwriting"]["subpanels"]["hpht"]["status"]
        == "partial"
    )


@pytest.mark.parametrize("status", ["future", None])
def test_unknown_decommissioning_status_is_unavailable(registry, status):
    value = payload()
    value["risk"]["decommissioning_status"] = status
    assert (
        project(registry, value)["underwriting"]["subpanels"]["decommissioning"][
            "status"
        ]
        == "unavailable"
    )


def test_legacy_decommissioning_without_status_retains_source_contract(registry):
    value = payload()
    value["risk"].pop("decommissioning_status")
    value["risk"]["decommissioning"].update(
        basis="facility removal (not well P&A)", confidence="low"
    )
    assert project(registry, value)["underwriting"]["status"] == "available"


def test_well_plugging_is_independent_of_withheld_facility_removal(registry):
    value = payload()
    risk = value["risk"]
    risk["hpht"] = None
    badge = {"ta_count": 0, "com_count": 0, "cost_musd": 0, "basis": "GoM base"}
    risk["well_plugging"] = badge
    record = project(registry, value)["underwriting"]
    assert record["status"] == "partial"
    assert record["subpanels"]["well_plugging"]["status"] == "available"
    assert record["subpanels"]["decommissioning"]["status"] == "withheld"
    for incomplete in (None, dict(badge, com_count=False), dict(badge, cost_musd=None)):
        risk["well_plugging"] = incomplete
        parts = project(registry, value)["underwriting"]["subpanels"]
        assert parts["well_plugging"]["status"] == "unavailable"


@pytest.mark.parametrize("leases", [[], [{}], [{"lease_num": None}]])
def test_no_lease_identifiers_is_unavailable(registry, leases):
    value = payload()
    value["landman"]["leases"] = leases
    assert project(registry, value)["landman"]["status"] == "unavailable"


@pytest.mark.parametrize(
    "status", ["withheld", "withheld_pending_redistribution_review"]
)
def test_whole_payload_withholding_precedes_stale_panels(registry, status):
    value = payload()
    value["status"] = status
    result = project(registry, value)
    assert all(r["status"] == "withheld" for r in result.values())
    parts = result["underwriting"]["subpanels"]
    assert set(parts) == {"hpht", "decommissioning", "well_plugging"}
    for name, panel in parts.items():
        assert panel == {
            "status": "withheld",
            "reason": "source_status",
            "missing_dimensions": [name],
        }


@pytest.mark.parametrize("status", ["unavailable", "future", None, "", True, [], {}])
def test_unsupported_whole_payload_status_blocks_stale_panels(registry, status):
    value = payload()
    value["status"] = status
    result = project(registry, value)
    assert all(record["status"] == "unavailable" for record in result.values())
    assert all(record["reason"] == "source_status" for record in result.values())
    for panel in result["underwriting"]["subpanels"].values():
        assert panel["status"] == "unavailable"
        assert panel["reason"] == "source_status"


@pytest.mark.parametrize(
    "status",
    [
        "producing",
        "execution",
        "sanctioned",
        "appraisal",
        "select",
        "explore",
        "abandoned",
    ],
)
def test_supported_whole_payload_status_preserves_panel_evaluation(registry, status):
    value = payload()
    expected = project(registry, value)
    value["status"] = status
    assert project(registry, value) == expected


@pytest.mark.parametrize("panel", [None, {}, []])
def test_empty_or_malformed_panels_are_explicitly_unavailable(registry, panel):
    value = {
        "id": "offshore_sample",
        "performance": panel,
        "risk": panel,
        "landman": panel,
    }
    records = project(registry, value)
    assert all(record["status"] == "unavailable" for record in records.values())
    assert all(
        record["reason"] and record["missing_dimensions"] for record in records.values()
    )


@pytest.mark.parametrize(
    "dimension", ["basis", "pressure_psi", "equip_rating_psi", "exceedance_pct"]
)
def test_incomplete_hpht_never_claims_comparable_evidence(registry, dimension):
    value = payload()
    value["risk"]["hpht"].pop(dimension)
    assert (
        project(registry, value)["underwriting"]["subpanels"]["hpht"]["status"]
        == "unavailable"
    )


@pytest.mark.parametrize("dimension", ["basis", "confidence", "cost_musd"])
def test_incomplete_legacy_decommissioning_is_unavailable(registry, dimension):
    value = payload()
    value["risk"].pop("decommissioning_status")
    value["risk"]["decommissioning"] = {
        "basis": "facility removal (not well P&A)",
        "confidence": "modeled",
        "cost_musd": 80.0,
    }
    value["risk"]["decommissioning"].pop(dimension)
    assert (
        project(registry, value)["underwriting"]["subpanels"]["decommissioning"][
            "status"
        ]
        == "unavailable"
    )
