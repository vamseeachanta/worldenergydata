"""Spain CORES reference-chain runner (#763)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

import pandas as pd

from worldenergydata.fieldecon.adapters.contract import to_fieldecon_production
from worldenergydata.fieldecon.adapters.field_concept_normalizer import (
    dev_system_from_water_depth_m,
)
from worldenergydata.fieldecon.analysis.cashflow import CashflowEngine
from worldenergydata.fieldecon.core.config import AssumptionsManager
from worldenergydata.field_development.recommendation import recommend
from worldenergydata.production.unified.query import ProductionQuery
from worldenergydata.spain.field_concept import build_spain_field_concept


def run_spain_reference_chain(
    *,
    adapter,
    field_meta: Dict[str, Any],
    field_name: str,
    start: Optional[str] = None,
    end: Optional[str] = None,
    oil_price_usd_bbl: float = 75.0,
    gas_prices: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Run one field with optional YYYY-MM gas prices in USD/Mcf.

    Gas volume already uses the loader's GWh-to-Mcf conversion. Supplying a
    deck enables gas revenue; omission retains oil-only pre-tax plumbing.

    Raises:
        ValueError: production is empty for the requested field and period.
    """
    unified = adapter.fetch(
        ProductionQuery(
            regions=["spain"],
            fields=[field_name],
            start=start,
            end=end,
        )
    )
    fieldecon_production = to_fieldecon_production(unified)
    first_oil = _first_oil_date(fieldecon_production)
    field_concept = build_spain_field_concept(field_meta)
    ranked_concepts = recommend(field_concept)

    price_deck = {
        str(year_month): oil_price_usd_bbl
        for year_month in fieldecon_production.get("YEAR_MONTH", pd.Series(dtype="object"))
    }
    dev_system = _spain_dev_system(field_meta, field_concept.water_depth_m)
    engine = CashflowEngine(
        AssumptionsManager(),
        dev_system=dev_system,
    )
    cashflows = engine.generate_monthly_cashflow(
        fieldecon_production,
        {"drilling_monthly": {}},
        price_deck,
        first_oil,
        gas_prices=gas_prices,
    )

    onshore_flag = _is_onshore(field_meta)
    return {
        "field_name": field_name,
        "unified_production": unified,
        "fieldecon_production": fieldecon_production,
        "field_concept": field_concept,
        "ranked_concepts": ranked_concepts,
        "concept_screening_label": "wiring_only_onshore_sparse_metadata",
        "economics_label": "chain_plumbing_pre_tax",
        # PRO-106: cost lines the engine could not compute.
        "cost_notes": list(engine.cost_notes),
        "dev_system": dev_system,
        "pre_tax_metrics": _pre_tax_metrics(
            cashflows, onshore_flag, gas_priced=gas_prices is not None
        ),
    }


def _spain_dev_system(field_meta: Dict[str, Any], water_depth_m: Any) -> str:
    if _is_onshore(field_meta):
        return "dry"
    dev_system = dev_system_from_water_depth_m(water_depth_m)
    if dev_system == "unknown":
        return "dry"
    return dev_system


def _is_onshore(field_meta: Dict[str, Any]) -> bool:
    env = str(
        field_meta.get("environment") or field_meta.get("environment_type") or ""
    ).lower()
    return env in {"onshore", "land", "terra"}


def _first_oil_date(fieldecon_production: pd.DataFrame) -> datetime:
    if fieldecon_production.empty:
        raise ValueError("production is empty; cannot determine first-oil date")
    first_period = str(fieldecon_production["YEAR_MONTH"].min())
    return datetime.strptime(first_period, "%Y-%m")


def _pre_tax_metrics(
    cashflows, onshore_model_mismatch: bool, *, gas_priced: bool
) -> Dict[str, Any]:
    """Sum existing engine revenue lines; unpriced gas has no established value.

    Basis: docs/domains/field-development/gas-revenue.md, Monthly gas revenue.
    No new price, volume conversion, or fiscal assumption is introduced.
    """
    return {
        "months": len(cashflows),
        "oil_revenue_usd": float(sum(cf.oil_revenue_usd for cf in cashflows)),
        "gas_revenue_usd": (
            float(sum(cf.gas_revenue_usd for cf in cashflows)) if gas_priced else None
        ),
        "gross_revenue_usd": float(sum(cf.total_revenue_usd for cf in cashflows)),
        "royalty_usd": float(sum(cf.royalty_usd for cf in cashflows)),
        "host_capex_usd": float(sum(cf.host_capex_usd for cf in cashflows)),
        "net_cashflow_usd": float(sum(cf.net_cashflow_usd for cf in cashflows)),
        "onshore_model_mismatch": onshore_model_mismatch,
    }
