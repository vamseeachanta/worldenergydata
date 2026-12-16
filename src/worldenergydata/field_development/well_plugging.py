"""Gross well-plugging exposure on registered Lower Tertiary bottom leases."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime

from worldenergydata.bsee.borehole_status import STATUS_MEANINGS
from worldenergydata.common.fields_registry import FieldsRegistry
from worldenergydata.decommissioning.cost_model import DecommissioningCostEstimator


def _status_counts(
    boreholes: list[dict], registry: FieldsRegistry
) -> dict[str, Counter[str]]:
    """Recheck the snapshot join, using only the bottom lease of each API12."""
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    seen = set()
    for row in boreholes:
        api = row["api12"]
        if not isinstance(api, str) or not re.fullmatch(r"[0-9]{12}", api):
            raise ValueError("Invalid API12 in borehole snapshot")
        if api in seen:
            raise ValueError(f"Duplicate API12 in borehole snapshot: {api}")
        seen.add(api)
        field_id = registry.by_lease(row["bottom_lease"])
        if not field_id or field_id != row["field_id"] or row["reason"]:
            raise ValueError(f"Unverified bottom lease for API12 {api}")
        counts[field_id][row["status_code"] or "MISSING"] += 1

    return counts


def well_plugging_by_field(
    boreholes: list[dict], summary: dict, registry: FieldsRegistry
) -> dict[str, dict]:
    """Price the TA and COM API12s in the public BSEE 5010 snapshot.

    Compare the actual lease sets because unrelated registry edits can change
    its digest. Changed lease coverage requires a new extract since the
    curated rows omit unmatched leases.
    """
    counts = _status_counts(boreholes, registry)
    if len(boreholes) != summary["joined_boreholes"]:
        raise ValueError("Incomplete borehole snapshot")

    # Same GoM base as build_pa_liability_wave.py. The attributed extract
    # carries no per-borehole water depth, so omit the model's depth term.
    base = DecommissioningCostEstimator().estimate(
        "well_p_and_a", water_depth_m=0, region="gom"
    )
    unit = base.estimated_cost_musd
    date = datetime.fromisoformat(summary["source_retrieved_at_utc"]).date()
    badges = {}
    for item in summary["fields"]:
        field_id = item["field_id"]
        field = registry.by_id(field_id)
        if field is None or set(field.leases) != set(item["registered_leases"]):
            raise ValueError(
                f"Refresh borehole snapshot for changed leases: {field_id}"
            )
        statuses = counts.pop(field_id, Counter())
        if (
            dict(statuses) != item["status_counts"]
            or statuses.total() != item["borehole_count"]
        ):
            raise ValueError(f"Inconsistent borehole status counts for {field_id}")
        # A field with only PA records has a measured zero. Missing evidence
        # or an unrecognized status cannot establish a zero exposure.
        if not statuses or statuses.keys() - STATUS_MEANINGS.keys():
            continue
        ta, com = statuses["TA"], statuses["COM"]
        cost = round((ta + com) * unit, 1)
        badges[field_id] = {
            "ta_count": ta,
            "com_count": com,
            "cost_musd": cost,
            "per_borehole_musd": unit,
            "source_date": date.isoformat(),
            "label": f"Well P&A · ${cost:g}M base",
            "basis": (
                f"BSEE 5010 ({date}) · API12 boreholes on registered bottom leases. "
                f"The {base.year} GoM model applies ${unit:g}M per TA or COM borehole. "
                "This gross estimate excludes depth adjustments and facility "
                "removal. It assigns no liability to individual operators."
            ),
        }
    if counts:
        raise ValueError("Borehole fields missing from snapshot summary")
    return badges
