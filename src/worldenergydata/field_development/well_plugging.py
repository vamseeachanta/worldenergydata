"""Gross well-plugging exposure on registered Lower Tertiary bottom leases."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from math import isfinite
from numbers import Real

from worldenergydata.bsee.analysis.annual_duration_summary import _not_number
from worldenergydata.bsee.borehole_status import STATUS_MEANINGS
from worldenergydata.common.fields_registry import FieldsRegistry, normalize_lease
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


def _bsee_comparison(leases: tuple[str, ...], observations: list[dict]) -> dict:
    """Select installed-well P50 observation rows for registered lease IDs.

    USD lease totals and whole well counts must be finite and nonnegative.
    Accept real numeric scalars (including NumPy), decimals and CSV decimal
    text, with digits only for text counts. Exclude flags and time scalars.
    """
    selected = {}
    for row in observations:
        lease = normalize_lease(row["ASSET_OR_LEASE"])
        if lease not in leases or (
            row["ASSET_CLASS"],
            row["SCOPE"],
            row["PERCENTILE"],
        ) != ("well", "installed", "P50"):
            continue
        if lease in selected:
            raise ValueError(f"Duplicate BSEE P50 lease estimate: {lease}")
        if row["CURRENCY"] != "USD" or row["UNIT"] != "lease total":
            raise ValueError(f"Unexpected BSEE P50 units: {lease}")
        estimate, count = row["ESTIMATE_USD_MM"], row["ASSET_COUNT"]
        if isinstance(estimate, str) and re.fullmatch(
            r"[0-9]+(?:\.[0-9]+)?", estimate.strip()
        ):
            estimate = float(estimate)
        if isinstance(count, str) and count.strip().isdecimal():
            count = int(count)
        if (
            any(
                _not_number(value)
                or not isinstance(value, (Real, Decimal))
                or not isfinite(value)
                or value < 0
                for value in (estimate, count)
            )
            or count % 1
        ):
            raise ValueError(f"Invalid BSEE P50 lease estimate: {lease}")
        selected[lease] = (float(estimate), int(count), row)
    if not selected:
        return {
            "bsee_p50_musd": None,
            "bsee_well_count": 0,
            "bsee_basis": "No BSEE installed-well P50 entry on registered leases.",
        }
    sources = sorted(
        {
            f"{row['SOURCE_TITLE']} ({row['SOURCE_URL']}); retrieved {row['ACCESSED_DATE']}"
            for _, _, row in selected.values()
        }
    )
    return {
        "bsee_p50_musd": round(sum(cost for cost, _, _ in selected.values()), 1),
        "bsee_well_count": sum(count for _, count, _ in selected.values()),
        "bsee_basis": (
            f"BSEE P50 installed wells on {len(selected)}/{len(leases)} registered "
            "leases; lease totals include deterministic cost. Different well "
            "population from the TA/COM screening estimate; price basis undisclosed. "
            + " · ".join(sources)
        ),
    }


def well_plugging_by_field(
    boreholes: list[dict],
    summary: dict,
    registry: FieldsRegistry,
    lease_depths_ft: dict[str, float],
    bsee_observations: list[dict],
    *,
    field_ids: set[str] | None = None,
) -> dict[str, dict]:
    """Price the TA and COM API12s in the public BSEE 5010 snapshot.

    Supply the attributed rows, matching summary and registry, lease depths
    in feet, BSEE observation rows and an optional set of field IDs. Priced
    depths must be positive finite real scalars, excluding flags and times.

    Compare the actual lease sets because unrelated registry edits can change
    its digest. Changed lease coverage requires a new extract since the
    curated rows omit unmatched leases.
    """
    counts = _status_counts(boreholes, registry)
    if len(boreholes) != summary["joined_boreholes"]:
        raise ValueError("Incomplete borehole snapshot")

    estimator = DecommissioningCostEstimator()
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
        if field_ids is not None and field_id not in field_ids:
            continue
        ta, com = statuses["TA"], statuses["COM"]
        priced_leases = Counter(
            normalize_lease(row["bottom_lease"])
            for row in boreholes
            if row["field_id"] == field_id and row["status_code"] in {"TA", "COM"}
        )
        cost = 0.0
        for lease, count in priced_leases.items():
            depth = lease_depths_ft.get(lease)
            if (
                _not_number(depth)
                or not isinstance(depth, Real)
                or not isfinite(depth)
                or depth <= 0
            ):
                raise ValueError(f"Missing or invalid bottom lease depth: {lease}")
            cost += (
                count
                * estimator.estimate(
                    "well_p_and_a", water_depth_m=float(depth) * 0.3048, region="gom"
                ).estimated_cost_musd
            )
        cost = round(cost, 1)
        badges[field_id] = {
            "ta_count": ta,
            "com_count": com,
            "cost_musd": cost,
            "dsi_count": statuses["DSI"],
            "drl_count": statuses["DRL"],
            "source_date": date.isoformat(),
            "label": f"Well P&A · ${cost:g}M screening",
            "basis": (
                f"BSEE 5010 ({date}) · API12 boreholes on registered bottom leases. "
                "Each TA or COM borehole uses the GoM well_p_and_a model at its "
                "bottom-lease water depth (feet converted to metres). The base "
                "and depth rate are an uncited screening assumption with no stated "
                "price year. DSI and DRL are not plugged, not priced. Coverage is "
                "limited to registry leases; wells on unregistered field leases "
                "are not counted. This gross estimate excludes facility removal "
                "and assigns no liability to individual operators."
            ),
            **_bsee_comparison(field.leases, bsee_observations),
        }
    if counts:
        raise ValueError("Borehole fields missing from snapshot summary")
    return badges
