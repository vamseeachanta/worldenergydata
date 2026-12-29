# ABOUTME: Match a field to its facility decommissioning liability figure.
# ABOUTME: Side-effect-free; drives the decommissioning risk badge on the posters (#949).
"""
worldenergydata.field_development.decommission_risk
===================================================

Surface the per-facility decommissioning liability already modeled in
``reports/decommissioning/regional_liability.csv`` as a per-field underwriting
signal, by matching a curated facility name.

HONESTY (per the #949 review):
  * This badge covers **facility removal** only. The separate
    ``well_plugging`` module prices boreholes on registered bottom leases.
  * The source CSV flags "FPSO base low-confidence": an FPSO/FPU facility
    carries a flat placeholder cost, so its estimate is ``confidence="low"``;
    a depth-differentiated host (e.g. Big Foot's Mini-TLP) is ``"modeled"``.
"""

from __future__ import annotations

import math

from worldenergydata.decommissioning.facility_liability import classify_asset_type

BASIS = "facility removal (not well P&A)"


def classify_decommissioning(
    facility_name: str | None, rows: list[dict]
) -> dict | None:
    """Return a decommissioning badge dict for ``facility_name``, or ``None``.

    ``rows`` are the parsed ``regional_liability.csv`` records (dicts with
    ``facility_name``, ``cost_musd``, ``host_type``). Matching is exact on the
    curated facility name and requires a unique match.
    """
    if not facility_name:
        return None
    matches = [r for r in rows if r.get("facility_name") == facility_name]
    if len(matches) != 1:
        return None
    match = matches[0]
    host = match.get("host_type")
    asset = classify_asset_type(host) if isinstance(host, str) else None
    if asset is None:
        return None
    low = asset == "fpso"
    raw_cost = match.get("cost_musd")
    if isinstance(raw_cost, bool):
        return None
    try:
        cost = float(raw_cost)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(cost) or cost < 0:
        return None
    cost = round(cost, 1)
    return {
        "cost_musd": cost,
        "host_type": host,
        "confidence": "low" if low else "modeled",
        "basis": BASIS,
        "label": f"Decommission ~${cost:g}M" + (" (FPSO base)" if low else ""),
    }
