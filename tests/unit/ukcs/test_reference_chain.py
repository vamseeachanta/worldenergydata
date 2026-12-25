"""UKCS NSTA reference-chain tests (#717)."""

import math

import pandas as pd
import pytest

from worldenergydata.fieldecon.adapters.contract import FIELDECON_PRODUCTION_COLUMNS
from worldenergydata.production.unified.adapters.ukcs_adapter import UkcsAdapter
from worldenergydata.ukcs.production.field_production import UKCSFieldProductionLoader
from worldenergydata.ukcs.reference_chain import (
    build_uk_field_concept,
    run_ukcs_reference_chain,
)


class FixtureNstaLoader:
    def load_field_production(self, field_name):
        normalized = _normalized_nsta_frame()
        return normalized[normalized["field"] == field_name.upper().strip()].copy()

    def load_all_production(self):
        return _normalized_nsta_frame()


def _normalized_nsta_frame():
    raw = pd.DataFrame(
        [
            {
                "FIELDNAME": "FORTIES",
                "PERIODYR": 1975,
                "PERIODMNTH": 9,
                "OILPRODMAS": 1000.0,
                "AGASPROKSM": 25.0,
                "DGASPROKSM": 5.0,
                "WATPRODVOL": 100.0,
            },
            {
                "FIELDNAME": "FORTIES",
                "PERIODYR": 1975,
                "PERIODMNTH": 10,
                "OILPRODMAS": 1100.0,
                "AGASPROKSM": 28.0,
                "DGASPROKSM": 6.0,
                "WATPRODVOL": 120.0,
            },
        ]
    )
    return UKCSFieldProductionLoader().load(raw)


def _field_meta():
    return {
        "field_name": "FORTIES",
        "water_depth_m": 128.0,
        "source": "NSTA",
    }


@pytest.fixture
def chain_inputs():
    meta = _field_meta()
    return {
        "adapter": UkcsAdapter(loader=FixtureNstaLoader()),
        "field_meta": meta,
        "field_name": meta["field_name"],
        "start": "1975-09",
        "end": "1975-10",
        "drilling_timeline": {"drilling_monthly": {"1975-08": 2, "1975-09": 1.5}},
    }


def test_uk_field_meta_mapping_builds_sparse_concept():
    concept = build_uk_field_concept(_field_meta())

    assert concept.name == "Forties"
    assert concept.region == "uk"
    assert concept.water_depth_m == 128.0
    assert concept.data_source == "NSTA"


def test_sparse_uk_concept_screen_is_deterministic(chain_inputs):
    first = run_ukcs_reference_chain(**chain_inputs)
    second = run_ukcs_reference_chain(**chain_inputs)

    assert first["field_concept"] == build_uk_field_concept(_field_meta())
    assert [r.concept_type for r in first["ranked_concepts"]]
    assert [r.concept_type for r in first["ranked_concepts"]] == [
        r.concept_type for r in second["ranked_concepts"]
    ]


def test_reference_chain_returns_labeled_finite_pre_tax_metrics_and_zero_royalty(
    chain_inputs,
):
    result = run_ukcs_reference_chain(**chain_inputs, oil_price_usd_bbl=75.0)

    assert result["economics_label"] == "chain_plumbing_pre_tax"
    assert list(result["fieldecon_production"].columns) == list(FIELDECON_PRODUCTION_COLUMNS)
    assert result["pre_tax_metrics"]["months"] >= 2
    assert result["pre_tax_metrics"]["royalty_usd"] == pytest.approx(0.0)
    assert result["pre_tax_metrics"]["gross_revenue_usd"] > 0.0
    assert math.isfinite(result["pre_tax_metrics"]["gross_revenue_usd"])
    assert math.isfinite(result["pre_tax_metrics"]["net_cashflow_usd"])
    assert result["ranked_concepts"]


def test_drilling_cost_includes_months_before_first_oil(chain_inputs):
    result = run_ukcs_reference_chain(**chain_inputs, oil_price_usd_bbl=75.0)
    basis = result["cashflow_basis"]
    assert basis["assumed_first_oil"] == "1975-09"
    assert basis["cashflow_window"] == {
        "first_period": "1975-08",
        "last_period": "1975-10",
        "row_count": 3,
    }
    # FieldEcon dry defaults are 0.6 million USD per day and 8 USD/bbl opex.
    drilling = (2 + 1.5) * 600_000
    assert basis["applied_costs_usd"]["drilling_capex"] == pytest.approx(drilling)
    barrels = result["fieldecon_production"]["MONTHLY_OIL_BBL"].sum()
    # PRO-106: dry fixed OPEX of 10 million USD/year over the producing months.
    producing = (result["fieldecon_production"]["MONTHLY_OIL_BBL"] > 0).sum()
    fixed = producing * 10.0e6 / 12.0
    assert basis["applied_costs_usd"]["fixed_opex"] == pytest.approx(fixed)
    assert result["pre_tax_metrics"]["net_cashflow_usd"] == pytest.approx(
        barrels * (75 - 8) - drilling - fixed
    )


@pytest.mark.parametrize(
    "timeline",
    [
        None,
        {},
        {"drilling_monthly": {}},
        {"drilling_monthly": {"1975-08": 0}},
        {"drilling_monthly": {"1975-08": 2, "1975-09": -1}},
        {"drilling_monthly": {"1975-08": float("nan")}},
        {"drilling_monthly": {"1975-08": True}},
        {"drilling_monthly": {"1975-8": 1}},
        {"drilling_monthly": {"1975-13": 1}},
    ],
)
def test_reference_chain_requires_drilling_activity(chain_inputs, timeline):
    chain_inputs["drilling_timeline"] = timeline
    with pytest.raises(ValueError, match="drilling"):
        run_ukcs_reference_chain(**chain_inputs)


def test_reference_chain_rejects_empty_production(chain_inputs):
    chain_inputs.update(start="1976-01", end="1976-12")
    with pytest.raises(ValueError, match="No production observations"):
        run_ukcs_reference_chain(**chain_inputs)


def _synthetic_fields_metadata():
    """Fields-theme record from an invented snapshot (#795); not NSTA values."""
    from worldenergydata.ukcs.field_metadata import read_fields_theme_metadata

    raw = (
        b'{"features": [{"attributes": {"OBJECTID": 11, "FIELDNAME": "FORTIES",'
        b' "CURR_OPER": "Synthetic Operator Ltd", "STATUS": "PRODUCING"}}]}'
    )
    return read_fields_theme_metadata(
        raw,
        "FORTIES",
        source_url="https://example.invalid/nsta/fields/0/query",
        retrieved_at="2026-12-19T19:30:00+00:00",
    )


def test_sparse_chain_has_no_field_metadata(chain_inputs):
    result = run_ukcs_reference_chain(**chain_inputs)
    assert result["field_metadata"] is None
    assert result["field_concept"].operator is None


def test_enriched_chain_keeps_region_economics_and_ranking(chain_inputs):
    sparse = run_ukcs_reference_chain(**chain_inputs)
    first = run_ukcs_reference_chain(
        **chain_inputs, fields_metadata=_synthetic_fields_metadata()
    )
    second = run_ukcs_reference_chain(
        **chain_inputs, fields_metadata=_synthetic_fields_metadata()
    )

    concept = first["field_concept"]
    assert concept.operator == "Synthetic Operator Ltd"
    assert concept.region == "uk"
    assert concept.water_depth_m == 128.0
    assert concept.data_source == "NSTA"
    assert first["economics_label"] == "chain_plumbing_pre_tax"
    assert first["pre_tax_metrics"] == sparse["pre_tax_metrics"]
    assert set(first["unified_production"]["region"]) == {"ukcs"}

    meta = first["field_metadata"]
    assert meta["label"] == "metadata_screening_only"
    assert meta["field_status"] == "PRODUCING"
    assert meta["recommendation_ready"] is False
    assert meta["source"]["object_ids"] == [11]
    assert meta == second["field_metadata"]
    assert [r.concept_type for r in first["ranked_concepts"]] == [
        r.concept_type for r in second["ranked_concepts"]
    ]
    assert [r.concept_type for r in first["ranked_concepts"]] == [
        r.concept_type for r in sparse["ranked_concepts"]
    ]
