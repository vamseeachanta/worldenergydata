"""Identity checks that failed on main (PRO-97, worldenergydata #2502)."""

from datetime import datetime

import pandas as pd
import pytest

from worldenergydata.fieldecon.analysis.cashflow import CashflowEngine
from worldenergydata.fieldecon.core.config import AssumptionsManager


def test_host_capex_total_is_in_usd():
    # legacy-v1 subsea15 deck: HOST_CAPEX_MM = 300, spread over 24 months before
    # first oil. The cashflow rows must add up to 300 x 1e6 = 3.0e8 USD; main
    # added the million-USD figures unconverted and summed to 300.
    assumptions = AssumptionsManager()
    engine = CashflowEngine(assumptions, dev_system="subsea15")
    months = [f"2025-{m:02d}" for m in range(1, 13)] + [
        f"2026-{m:02d}" for m in range(1, 13)
    ]
    production = pd.DataFrame(
        {"YEAR_MONTH": months, "MONTHLY_OIL_BBL": [300_000.0] * 24}
    )
    drilling = {"drilling_monthly": {"2024-06": 30.0}}
    prices = {month: 75.0 for month in months}
    rows = engine.generate_monthly_cashflow(
        production, drilling, prices, datetime(2025, 1, 1)
    )
    total = sum(row.host_capex_usd for row in rows)
    expected = assumptions.get("subsea15", "HOST_CAPEX_MM") * 1_000_000
    assert expected == pytest.approx(3.0e8)
    assert total == pytest.approx(expected)
