"""Input checks shared by the comprehensive report calculations.

A missing (NaN) amount compared false against every guard and was reported
as zero or carried silently into a ratio; a negative volume or cost changed
the per-unit figures. Results that are signed by nature stay signed.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

SIGNED = frozenset(
    {
        "net_income",
        "npv",
        "irr",
        "ebitda",
        "operating_margin",
        "profit_margin",
        "annual_roi",
        "roi",
        "full_netback_per_boe",
        "operating_netback_per_boe",
        "full_netback_pct",
        "operating_netback_pct",
    }
)


def check_amounts(
    mapping: Mapping[str, Any], section: str, signed: frozenset[str] = SIGNED
) -> Mapping[str, Any]:
    """Return *mapping* after refusing a NaN, infinite or unsigned negative number."""
    for key, value in mapping.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if not math.isfinite(value):
            raise ValueError(f"{section}.{key} must be finite, got {value}")
        if value < 0 and key not in signed:
            raise ValueError(f"{section}.{key} must not be negative, got {value}")
    return mapping
