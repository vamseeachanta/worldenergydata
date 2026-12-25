"""Brazil ANP reference-chain runner (#718)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

import pandas as pd

from worldenergydata.brazil_anp.field_concept import build_brazil_field_concept
from worldenergydata.fieldecon.adapters.contract import to_fieldecon_production
from worldenergydata.fieldecon.adapters.field_concept_normalizer import (
    dev_system_from_water_depth_m,
)
from worldenergydata.fieldecon.analysis.cashflow import CashflowEngine
from worldenergydata.fieldecon.core.config import AssumptionsManager
from worldenergydata.field_development.recommendation import recommend
from worldenergydata.production.unified.query import ProductionQuery


def run_brazil_reference_chain(
    *,
    adapter,
    field_meta: Dict[str, Any],
    field_name: str,
    start: Optional[str] = None,
    end: Optional[str] = None,
    oil_price_usd_bbl: float = 75.0,
) -> Dict[str, Any]:
    """Run one Brazil field through production, concept, and FieldEcon plumbing.

    Raises:
        ValueError: production is empty for the requested field and period.
    """
    unified = adapter.fetch(
        ProductionQuery(
            regions=["brazil"],
            fields=[field_name],
            start=start,
            end=end,
        )
    )
    fieldecon_production = to_fieldecon_production(unified)
    first_oil = _first_oil_date(fieldecon_production)
    field_concept = build_brazil_field_concept(field_meta)
    ranked_concepts = recommend(field_concept)

    price_deck = {
        str(year_month): oil_price_usd_bbl
        for year_month in fieldecon_production.get("YEAR_MONTH", pd.Series(dtype="object"))
    }
    dev_system = dev_system_from_water_depth_m(field_concept.water_depth_m)
    if dev_system == "unknown":
        dev_system = "subsea15"

    engine = CashflowEngine(
        AssumptionsManager(),
        dev_system=dev_system,
    )
    cashflows = engine.generate_monthly_cashflow(
        fieldecon_production,
        {"drilling_monthly": {}},
        price_deck,
        first_oil,
    )

    return {
        "field_name": field_name,
        "unified_production": unified,
        "fieldecon_production": fieldecon_production,
        "field_concept": field_concept,
        "ranked_concepts": ranked_concepts,
        "economics_label": "chain_plumbing_pre_tax",
        # PRO-106: cost lines the engine could not compute.
        "cost_notes": list(engine.cost_notes),
        "pre_tax_metrics": _pre_tax_metrics(cashflows, fieldecon_production),
    }


def _first_oil_date(fieldecon_production: pd.DataFrame) -> datetime:
    if fieldecon_production.empty:
        raise ValueError("production is empty; cannot determine first-oil date")
    first_period = str(fieldecon_production["YEAR_MONTH"].min())
    return datetime.strptime(first_period, "%Y-%m")


def _pre_tax_metrics(cashflows, fieldecon_production: pd.DataFrame) -> Dict[str, float]:
    return {
        "months": len(fieldecon_production),
        "cashflow_months": len(cashflows),
        "gross_revenue_usd": float(sum(cf.oil_revenue_usd for cf in cashflows)),
        "net_cashflow_usd": float(sum(cf.net_cashflow_usd for cf in cashflows)),
    }
