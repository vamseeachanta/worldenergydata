"""Build lease panels without pairing the registry's independent block and lease lists."""

from __future__ import annotations

import math

from worldenergydata.common.fields_registry import normalize_lease

# Registry-only callers have no verified per-lease attributes.
PENDING_ATTRS = [
    "status",
    "effective_date",
    "expiration_date",
    "lease_type",
    "per_lease_block",
    "per_lease_working_interest",
    "operator_of_record_history",
]


def pending_attributes(rows: list[dict]) -> list[str]:
    """Report any dimension missing on at least one registered lease."""

    def present(row, attr):
        if attr == "per_lease_working_interest":
            owners = row.get("current_owners")
            return (
                isinstance(owners, list)
                and owners
                and all(
                    isinstance(owner, dict) and owner.get("ASSIGNMENT_PCT") is not None
                    for owner in owners
                )
            )
        return row.get("area_block" if attr == "per_lease_block" else attr)

    return [
        attr
        for attr in PENDING_ATTRS
        if not rows or not all(present(row, attr) for row in rows)
    ]


def build_landman(
    field_facts: dict,
    leases: list[str],
    blocks: list[str],
    lease_rows: dict,
    ingest_issue: int,
    block_note: str | None = None,
    lease_panel: dict | None = None,
) -> dict:
    """Combine field facts with a verified BSEE panel and optional depth enrichment."""
    numbers = [normalize_lease(lease) for lease in leases]
    snapshot = {}
    if lease_panel is not None:
        snapshot = {row["lease_num"]: row for row in lease_panel["leases"]}
        if len(snapshot) != len(lease_panel["leases"]) or sorted(snapshot) != sorted(
            numbers
        ):
            raise ValueError("Panel leases do not match field registry")
    rows = []
    for lease, key in zip(leases, numbers):
        v = lease_rows.get(key, {})
        rows.append(
            {
                "lease_num": lease,
                **snapshot.get(key, {}),
                "lease_name": v.get("lease_name"),
                "water_depth_ft": v.get("water_depth_ft"),
                "dev_system": v.get("dev_system"),
            }
        )
    for row in rows:
        depth = row["water_depth_ft"]
        if depth is not None and not (math.isfinite(depth) and depth >= 0):
            raise ValueError(
                f"water_depth_ft for {row['lease_num']} must be finite and "
                f"nonnegative, got {depth}"
            )
    wi = field_facts.get("working_interest") or []
    shares = [partner["wi"] for partner in wi if partner.get("wi") is not None]
    for share in shares:
        if (
            isinstance(share, bool)
            or not isinstance(share, (int, float))
            or not math.isfinite(share)
            or not 0 <= share <= 100
        ):
            raise ValueError(
                f"working interest must be a percentage in [0, 100], got {share}"
            )
    # Allow one hundredth of a percentage point for rounded partner splits.
    if math.fsum(shares) > 100.01:
        raise ValueError("total working interest exceeds 100%")
    return {
        "leases": rows,
        "n_leases": len(rows),
        "blocks": list(blocks),
        "block_note": block_note,
        "operator": field_facts.get("operator"),
        "working_interest": wi,  # per-FIELD partner split (real)
        "pending": pending_attributes(rows),
        "provenance": lease_panel["provenance"] if lease_panel is not None else None,
        "ingest_issue": ingest_issue,
    }
