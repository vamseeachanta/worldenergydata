"""PRO-106 regressions: one test per correction, each failing on main.

Inputs are synthetic. Expected values are hand calculations stated beside
each assertion; FieldEcon defaults come from ``fieldecon.core.config``.
"""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from worldenergydata.common.constants import MCF_TO_BOE

# ---------------------------------------------------------------------------
# 1. Barrels of oil equivalent: two named bases
# ---------------------------------------------------------------------------


def test_boe_bases_are_named_in_units():
    from worldenergydata.common import units

    assert units.MCF_PER_BOE_REPORTING == 6.0
    assert units.EnergyUnits.MCF_TO_BOE_REPORTING == pytest.approx(1 / 6)
    assert units.MCF_TO_BOE_ENERGY == MCF_TO_BOE  # 1036 * 1000 / 5.8e6
    assert "6 Mcf/boe" in units.BOE_BASIS_REPORTING
    assert "heat content" in units.BOE_BASIS_ENERGY


def test_cross_basin_eur_states_its_basis_and_keeps_its_value():
    from worldenergydata.production.unified.cross_basin import compare_cumulative_eur
    from worldenergydata.production.unified.query import (
        ProductionQuery,
        ProductionResult,
    )

    data = pd.DataFrame(
        [
            {
                "region": "gom",
                "field_name": "Synthetic",
                "year": 2020,
                "month": 1,
                "oil_bbl": 100.0,
                "gas_mcf": 600.0,
            }
        ]
    )
    result = ProductionResult(
        query=ProductionQuery(regions=["gom"]),
        data=data,
        summary=pd.DataFrame(),
        sources_used=["synthetic"],
        coverage_gaps=[],
    )
    eur = compare_cumulative_eur(result)
    assert eur["eur_boe"].iloc[0] == 200.0  # 100 + 600 / 6, unchanged
    assert eur.attrs["boe_basis"] == "reporting convention, 6 Mcf/boe"


def test_bsee_chunk_boe_uses_mcf_not_thousandths():
    from worldenergydata.bsee.data.processors.high_performance import (
        OptimizedProcessor,
    )

    chunk = pd.DataFrame({"OIL_VOLUME": [0.0, 10.0], "GAS_VOLUME": [6000.0, 0.0]})
    out = OptimizedProcessor().process_production_chunk(chunk)
    # 6,000 Mcf / 6 = 1,000 boe; the former / 6000 gave 1 boe.
    assert out["BOE_TOTAL"].tolist() == [1000.0, 10.0]
    assert out.attrs["boe_basis"] == "reporting convention, 6 Mcf/boe"


# ---------------------------------------------------------------------------
# 2. fieldecon: fixed operating cost and facilities
# ---------------------------------------------------------------------------


def _fieldecon_rows(timeline):
    from worldenergydata.fieldecon.analysis.cashflow import CashflowEngine
    from worldenergydata.fieldecon.core.config import AssumptionsManager

    production = pd.DataFrame(
        {
            "YEAR_MONTH": ["2025-01", "2025-02", "2025-03"],
            "MONTHLY_OIL_BBL": [1000.0, 0.0, 500.0],
        }
    )
    engine = CashflowEngine(AssumptionsManager(), "subsea15")
    rows = engine.generate_monthly_cashflow(
        production,
        timeline,
        dict.fromkeys(["2025-01", "2025-02", "2025-03"], 70.0),
        datetime(2025, 1, 1),
    )
    return engine, {row.year_month: row for row in rows}


def test_fieldecon_fixed_opex_is_charged_over_the_producing_period():
    engine, rows = _fieldecon_rows({"drilling_monthly": {"2025-01": 1.0}})
    # subsea15 FIXED_OPEX_MM_PER_YEAR = 25: 25e6 / 12 per month, including
    # the shut-in month between the first and last producing months.
    for month in ("2025-01", "2025-02", "2025-03"):
        assert rows[month].fixed_opex_usd == pytest.approx(25.0e6 / 12.0)
    assert rows["2024-12"].fixed_opex_usd == 0.0  # host CAPEX month, pre-oil


def test_fieldecon_fixed_opex_covers_a_month_missing_from_production_rows():
    from worldenergydata.fieldecon.analysis.cashflow import CashflowEngine
    from worldenergydata.fieldecon.core.config import AssumptionsManager

    rows = CashflowEngine(AssumptionsManager(), "subsea15").generate_monthly_cashflow(
        pd.DataFrame(
            {"YEAR_MONTH": ["2025-01", "2025-03"], "MONTHLY_OIL_BBL": [1.0, 1.0]}
        ),
        {"drilling_monthly": {"2025-01": 1.0}},
        {"2025-01": 70.0, "2025-03": 70.0},
        datetime(2025, 1, 1),
    )
    by_month = {row.year_month: row for row in rows}
    # Codex review: February has no production row and no CAPEX, but the
    # field is in its producing period, so it carries 25e6 / 12 too.
    assert by_month["2025-02"].fixed_opex_usd == pytest.approx(25.0e6 / 12.0)
    total = sum(r.fixed_opex_usd for r in rows)
    assert total == pytest.approx(3 * 25.0e6 / 12.0)


def test_fieldecon_facilities_capex_uses_wells_or_is_reported_missing():
    engine, rows = _fieldecon_rows(
        {"drilling_monthly": {"2025-01": 1.0}, "completions_monthly": {"2024-11": 2}}
    )
    # subsea15 SURF_PER_WELL_MM = 8: 2 wells x 8 million USD.
    assert rows["2024-11"].facilities_capex_usd == pytest.approx(16.0e6)
    assert engine.cost_notes == []

    engine, rows = _fieldecon_rows({"drilling_monthly": {"2025-01": 1.0}})
    assert sum(r.facilities_capex_usd for r in rows.values()) == 0.0
    assert len(engine.cost_notes) == 1
    assert "facilities CAPEX not included" in engine.cost_notes[0]


def test_fieldecon_convenience_frame_carries_the_cost_notes():
    from worldenergydata.fieldecon.analysis.cashflow import generate_monthly_cashflow
    from worldenergydata.fieldecon.core.config import AssumptionsManager

    frame = generate_monthly_cashflow(
        pd.DataFrame({"YEAR_MONTH": ["2025-01"], "MONTHLY_OIL_BBL": [100.0]}),
        AssumptionsManager(),
        "subsea15",
        drilling_timeline={"drilling_monthly": {"2025-01": 1.0}},
        wti_prices={"2025-01": 70.0},
        first_oil_date=datetime(2025, 1, 1),
    )
    assert "facilities CAPEX not included" in frame.attrs["cost_notes"][0]


# ---------------------------------------------------------------------------
# 3. Cumulative above EUR, Brazil bands, IRR above 100 %, bsee NPV
# ---------------------------------------------------------------------------


def test_arps_simulation_cumulative_does_not_exceed_eur():
    from worldenergydata.production.forecast.decline import ArpsDeclineCurve

    result = ArpsDeclineCurve().simulate(
        qi=1000.0, Di=0.1, b=0.0, model="exponential", economic_limit=500.0, months=120
    )
    # EUR = (1000 - 500) / 0.1 = 5,000 bbl. Months 1-6 are above the limit:
    # 1000 * sum(exp(-0.1 t), t = 1..6) = 4,289.9 bbl. Main gave 9,508.
    assert result.eur_bbl == pytest.approx(5000.0)
    expected = 1000.0 * np.exp(-0.1 * np.arange(1, 7)).sum()
    assert result.forecast_df["cumulative_bbl"].iloc[-1] == pytest.approx(expected)
    assert result.forecast_df["cumulative_bbl"].iloc[-1] <= result.eur_bbl


def test_brazil_royalty_has_no_cliff_at_a_band_edge():
    from worldenergydata.brazil_anp.analysis.field_economics import (
        calculate_royalties_concession,
    )

    below = calculate_royalties_concession(1_000_000.0, 5_000.0)
    above = calculate_royalties_concession(1_000_000.0, 5_001.0)
    # One extra barrel/day at 7.5 % moves the blended rate by 5e-6;
    # main moved it from 5 % to 7.5 % (25,000 on 1 million).
    assert above - below == pytest.approx(1_000_000.0 * 0.025 / 5_001.0)
    assert above - below < 10.0


def test_fieldecon_npv_accepts_an_internal_rate_above_100_percent():
    from worldenergydata.fieldecon.core.financial import calculate_irr, calculate_npv

    cashflows = np.array([-100.0, 250.0])
    _, annual = calculate_irr(cashflows, period="annual")
    assert annual == pytest.approx(1.5)  # 250 / 100 - 1
    assert calculate_npv(cashflows, annual, period="annual") == pytest.approx(
        0.0, abs=1e-9
    )


def test_bsee_economic_metrics_npv_returns_a_value():
    from worldenergydata.bsee.reports.comprehensive.models import EconomicMetrics

    metrics = EconomicMetrics(net_income=100.0, discount_rate=0.10, years_from_start=2)
    # 100 / 1.1 + 100 / 1.1**2 = 173.553719...
    assert metrics.calculate_npv() == pytest.approx(100 / 1.1 + 100 / 1.21)


# ---------------------------------------------------------------------------
# 4. Norwegian tax rate against the recorded source
# ---------------------------------------------------------------------------


def test_norway_effective_tax_matches_the_recorded_marginal_rate():
    from worldenergydata.fieldecon.fiscal import get_fiscal_terms
    from worldenergydata.sodir.npv_norway import (
        NorwayNPVCalculator,
        NorwegianFinancialParameters,
    )

    taxes = NorwayNPVCalculator(NorwegianFinancialParameters()).calculate_taxes(1000.0)
    deck = get_fiscal_terms("norway")
    # norway.yml: 22 % CIT + 56 % special tax = 78 % marginal. Main gave 65.68 %.
    assert taxes["effective_rate"] == pytest.approx(deck.income_tax["marginal_rate"])
    assert taxes["total_tax"] == pytest.approx(780.0)
