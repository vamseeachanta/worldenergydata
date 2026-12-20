"""Input checks shared by the comprehensive report calculations.

A missing (NaN) amount compared false against every guard and was reported
as zero or carried silently into a ratio; a negative volume or cost changed
the per-unit figures. Results that are signed by nature stay signed.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import Any

# Results that are signed by nature: a loss, a negative NPV or IRR, a negative
# margin, return or netback. Matched by name so every variant (annual, total,
# royalty, per BOE, percentage) is covered.
SIGNED = re.compile(r"net_?income|npv|irr|ebitda|margin|roi|netback|profit", re.I)

# Documented sentinels of an undefined result: no unique IRR is NaN and no
# payback is +inf (NPVAnalysis.calculate_irr, ROIMetrics.payback_period_years).
UNDEFINED = {"irr": "nan", "payback_period_years": "inf", "payback_years": "inf"}


def _undefined(key: str, value: float) -> bool:
    kind = UNDEFINED.get(key)
    return (kind == "nan" and math.isnan(value)) or (kind == "inf" and value == math.inf)


def check_amounts(mapping: Mapping[str, Any], section: str) -> Mapping[str, Any]:
    """Return *mapping* after refusing a NaN, infinite or unsigned negative number."""
    for key, value in mapping.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if not math.isfinite(value):
            if _undefined(key, value):
                continue
            raise ValueError(f"{section}.{key} must be finite, got {value}")
        if value < 0 and not SIGNED.search(key):
            raise ValueError(f"{section}.{key} must not be negative, got {value}")
    return mapping
