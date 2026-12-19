"""Old against new API12 NPV on one lease with public production (issue #367).

Lease G20351 (Julia field), BSEE OGOR-A oil volumes by month, read from the
tracked extract in ``data/economics/julia_life_to_date/raw`` (source addresses,
digests and retrieval times in ``sources.json`` there). Price, CAPEX, OPEX and
discount rate are scenario assumptions, the same for both paths; the NPV is a
comparison value, not an estimate for the lease.

The two results differ by design:

* old: discounts every *month* at the full *annual* rate, half a period late,
  ``-CAPEX + sum(CF_k / (1 + r)^(k + 1/2))``;
* new: discounts month k at the monthly equivalent of the annual rate,
  ``-CAPEX + sum(CF_k / (1 + r)^(k / 12))``.

The old calculator is loaded from ``_archive/``; nothing in the packages uses it.
"""

from __future__ import annotations

import csv
import importlib.util
from collections import defaultdict
from pathlib import Path

import pandas as pd
import pytest

from worldenergydata.bsee.analysis.production_api12 import ProductionAPI12Analysis

ROOT = Path(__file__).resolve().parents[4]
OGORA_DIR = ROOT / "data" / "economics" / "julia_life_to_date" / "raw"
LEGACY = ROOT / "_archive" / "bsee" / "analysis" / "legacy" / "api12_economics.py"

LEASE = "G20351"
FIRST_MONTH, LAST_MONTH = "201701", "202512"  # nine complete calendar years

# Scenario assumptions, identical for both paths.
PRICE = 75.0  # USD/bbl, flat
OPEX = 18.0  # USD/bbl
CAPEX = 1.0e9  # USD, at t = 0


def _lease_oil_by_month() -> dict[str, float]:
    """Sum OGOR-A oil (column 6, bbl) over the lease's completions, by month."""
    oil: dict[str, float] = defaultdict(float)
    for path in sorted(OGORA_DIR.glob("ogora*.csv")):
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.reader(handle):
                if row[0] == LEASE and FIRST_MONTH <= row[2] <= LAST_MONTH:
                    oil[row[2]] += float(row[5] or 0)
    return dict(sorted(oil.items()))


@pytest.fixture(scope="module")
def oil():
    return _lease_oil_by_month()


@pytest.fixture(scope="module")
def revenue(oil):
    return pd.DataFrame(
        {
            "Month": list(oil),
            "Monthly Oil Production": list(oil.values()),
            "Revenue (USD)": [volume * PRICE for volume in oil.values()],
        }
    )


@pytest.fixture(scope="module")
def legacy_calculator():
    spec = importlib.util.spec_from_file_location("_legacy_api12_economics", LEGACY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.NPVCalculator()


def _cfg(tmp_path, rate):
    return {
        "meta": {"label": "comparison"},
        "Analysis": {"result_folder": str(tmp_path)},
        "economics": {
            "cost": {"discount_rate_annual": rate, "CAPEX": CAPEX, "OPEX": OPEX}
        },
    }


def _closed_form(oil, exponent, rate):
    """-CAPEX plus the discounted margin, written out without either library."""
    return -CAPEX + sum(
        volume * (PRICE - OPEX) / (1.0 + rate) ** exponent(k)
        for k, volume in enumerate(oil.values(), start=1)
    )


def test_lease_extract_is_complete(oil):
    """108 months without a gap, or the month index k would be wrong."""
    expected = [f"{y}{m:02d}" for y in range(2017, 2026) for m in range(1, 13)]
    assert list(oil) == expected
    assert sum(oil.values()) > 0


def test_paths_agree_without_discounting(oil, revenue, legacy_calculator, tmp_path):
    """At a zero rate timing drops out: both give the undiscounted margin."""
    cfg = _cfg(tmp_path, 0.0)
    expected = sum(oil.values()) * (PRICE - OPEX) - CAPEX
    old = legacy_calculator.perform_npv_calculation(cfg, revenue)
    new = ProductionAPI12Analysis().calculate_npv(cfg, revenue)
    assert old == pytest.approx(expected, rel=1e-9)
    assert new == pytest.approx(expected, rel=1e-9)


@pytest.mark.parametrize("rate", [0.08, 0.10, 0.12])
def test_difference_is_the_discount_timing(
    oil, revenue, legacy_calculator, tmp_path, rate
):
    """Each path matches its own closed form, so timing is the whole difference."""
    cfg = _cfg(tmp_path, rate)
    old = legacy_calculator.perform_npv_calculation(cfg, revenue)
    new = ProductionAPI12Analysis().calculate_npv(cfg, revenue)
    assert old == pytest.approx(_closed_form(oil, lambda k: k + 0.5, rate), rel=1e-9)
    assert new == pytest.approx(_closed_form(oil, lambda k: k / 12, rate), rel=1e-9)
    # The old path discounts a month as if it were a year, so it is lower.
    assert old < new


def test_old_result_follows_from_the_new_path(
    revenue, legacy_calculator, tmp_path
):
    """Old = new with period="annual", less the old half-period factor."""
    rate = 0.10
    cfg = _cfg(tmp_path, rate)
    old = legacy_calculator.perform_npv_calculation(cfg, revenue)
    annual = ProductionAPI12Analysis().calculate_npv(cfg, revenue, period="annual")
    assert old + CAPEX == pytest.approx((annual + CAPEX) / (1 + rate) ** 0.5, rel=1e-9)
