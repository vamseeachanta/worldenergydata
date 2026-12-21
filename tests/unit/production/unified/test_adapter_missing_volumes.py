"""Absent oil and gas stay unknown; a reported zero stays zero."""

import pandas as pd
import pytest

from worldenergydata.production.unified.adapters.canada_adapter import CanadaAdapter
from worldenergydata.production.unified.adapters.spain_cores_adapter import (
    SpainCoresAdapter,
)
from worldenergydata.production.unified.cross_basin import fiscal_sensitivity
from worldenergydata.production.unified.query import ProductionQuery, ProductionResult


class Loader:
    def __init__(self, frame):
        self.frame = frame

    def load_all_production(self):
        return self.frame


def _frame(**volumes):
    return pd.DataFrame(
        {"field_name": "F", "year": 2024, "month": [1, 2, 3], **volumes}
    )


@pytest.mark.parametrize("adapter", [CanadaAdapter, SpainCoresAdapter])
def test_missing_oil_and_gas_are_unknown(adapter):
    loader = Loader(_frame(oil_bbl=[100.0, None, 0.0]))
    out = adapter(loader=loader).fetch(ProductionQuery(regions=[adapter.region]))
    assert out["oil_bbl"].isna().tolist() == [False, True, False]
    assert out["oil_bbl"].iloc[2] == 0.0
    assert out["gas_mcf"].isna().all()  # the source has no gas column


@pytest.mark.parametrize("adapter", [CanadaAdapter, SpainCoresAdapter])
def test_unknown_month_does_not_void_the_revenue(adapter):
    query = ProductionQuery(regions=[adapter.region])
    loader = Loader(_frame(oil_bbl=[100.0, None, 50.0]))
    data = adapter(loader=loader).fetch(query)
    result = ProductionResult(
        query=query,
        data=data,
        summary=pd.DataFrame(),
        sources_used=[],
        coverage_gaps=[],
    )
    row = fiscal_sensitivity(result, oil_price_usd=10.0).iloc[0]
    assert row["total_revenue_usd"] == 1500.0  # (100 + 50) bbl x 10 USD/bbl
    assert row["operator_npv_usd"] > 0
