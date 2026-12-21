"""PRO-142 rule 1: fiscal_sensitivity discounts monthly rows at (1 + r) ** (1/12) - 1.

Hand calculation (synthetic rows, region "australia": royalty 0, tax 0.58):
    13 monthly rows 2020-01 .. 2021-01; oil 0 bbl except 1,100 bbl in row t = 12.
    Price 1 USD/bbl: revenue 1,100; royalty 0; pre-tax 1,100; tax 0.58 * 1,100 = 638;
    post-tax 462 USD at t = 12.
    Yearly 10 %, monthly equivalent (1.10) ** (1/12) - 1; factor at t = 12 is 1.10:
    NPV = 462 / 1.10 = 420 USD.
    Main used the nominal 0.10 / 12 a month: (1 + 0.10/12) ** 12 = 1.104 713,
    NPV = 462 / 1.104 713 = 418.21, rounded 418 USD.
"""

from __future__ import annotations

import pandas as pd

from worldenergydata.production.unified.cross_basin import fiscal_sensitivity
from worldenergydata.production.unified.query import ProductionQuery, ProductionResult


def test_fiscal_sensitivity_discounts_at_monthly_equivalent():
    rows = []
    for t in range(13):
        rows.append(
            {
                "region": "australia",
                "field_name": "Synthetic",
                "year": 2020 + (t // 12),
                "month": t % 12 + 1,
                "oil_bbl": 1_100.0 if t == 12 else 0.0,
                "gas_mcf": 0.0,
                "water_bbl": 0.0,
                "condensate_bbl": 0.0,
                "source": "synthetic",
            }
        )
    result = ProductionResult(
        query=ProductionQuery(regions=["australia"]),
        data=pd.DataFrame(rows),
        summary=pd.DataFrame(),
        sources_used=["synthetic"],
        coverage_gaps=[],
    )
    frame = fiscal_sensitivity(result, oil_price_usd=1.0)
    assert frame.loc[0, "operator_npv_usd"] == 420.0
