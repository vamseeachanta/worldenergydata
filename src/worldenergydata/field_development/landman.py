"""Build lifecycle and Explorer lease panels from the registry and BSEE extract.

Registry blocks and field partner shares describe the field as a whole. Only
BSEE records keyed by lease can supply individual blocks and owner interests.
"""

from __future__ import annotations

import json
from pathlib import Path

from worldenergydata.common.fields_registry import normalize_lease

PENDING_ATTRS = [
    "status",
    "effective_date",
    "expiration_date",
    "lease_type",
    "per_lease_block",
    "per_lease_working_interest",
    "operator_of_record_history",
]


def _index(path: Path) -> dict[str, dict]:
    rows = {}
    for row in json.loads(path.read_text(encoding="utf-8")):
        key = normalize_lease(row["lease_num"])
        if key in rows:
            raise ValueError(f"Duplicate lease {key} in {path.name}")
        rows[key] = row
    return rows


def load_lease_snapshot(directory: Path) -> tuple[dict[str, dict], str]:
    """Join the curated tables by lease, preserving each current assignment."""
    leases = _index(directory / "leases.json")
    panels = _index(directory / "panel_values.json")
    if leases.keys() != panels.keys():
        raise ValueError("BSEE lease and panel inventories differ")
    rows = {}
    for key, lease in leases.items():
        panel = panels[key]
        owners = panel["current_owners"]
        if (
            any(
                normalize_lease(o["LEASE_NUMBER"]) != key
                or o["ASGN_STATUS_CODE"] != "C"
                for o in owners
            )
            or [o["ASSIGNMENT_PCT"] for o in owners] != lease["gwi_pct"]
            or [o["ASGN_APRV_DATE"] for o in owners] != lease["approval_date"]
        ):
            raise ValueError(f"Inconsistent BSEE owner assignments for {key}")
        rows[key] = {
            "area_block": lease["area_block"],
            "status": lease["status"],
            "effective_date": lease["effective_date"],
            "expiration_date": panel["expiration_date"],
            "expected_expiration_date": panel["expected_expiration_date"],
            "operator": lease["operator"],
            "royalty_system": lease["royalty_system"],
            "working_interest": [
                {
                    "name": o["owner_name"],
                    **(
                        {"name_reason": o["owner_name_reason"]}
                        if not o["owner_name"]
                        else {}
                    ),
                    "group": o["OWNER_GROUP_CODE"],
                    "aliquot": o["OWNER_ALIQUOT_CD"],
                    "gwi_pct": o["ASSIGNMENT_PCT"],
                    "approval_date": o["ASGN_APRV_DATE"],
                }
                for o in owners
            ],
        }
    manifest = json.loads((directory / "source_manifest.json").read_text("utf-8"))
    retrieved = max(record["retrieved_at_utc"] for record in manifest["files"])
    return rows, retrieved[:10]


def pending_attributes(rows: list[dict]) -> list[str]:
    """Include a dimension if any lease lacks evidence for the panel cell."""
    if not rows:
        return list(PENDING_ATTRS)

    def present(row: dict, attr: str) -> bool:
        if attr == "expiration_date":
            return bool(row.get(attr) or row.get("expected_expiration_date"))
        if attr == "per_lease_working_interest":
            owners = row.get("working_interest")
            return (
                isinstance(owners, list)
                and bool(owners)
                and all(
                    isinstance(o, dict) and o.get("gwi_pct") is not None for o in owners
                )
            )
        return bool(row.get("area_block" if attr == "per_lease_block" else attr))

    return [attr for attr in PENDING_ATTRS if not all(present(r, attr) for r in rows)]


def build_landman(
    field_facts: dict,
    leases: list[str],
    blocks: list[str],
    lease_rows: dict,
    ingest_issue: int,
    block_note: str | None = None,
    bsee_rows: dict | None = None,
    bsee_retrieved: str | None = None,
) -> dict:
    """Keep registry order and identity even when either enrichment is absent."""
    rows = []
    for lease in leases:
        key = normalize_lease(lease)
        v = lease_rows.get(key, {})
        rows.append(
            {
                "lease_num": lease,
                "lease_name": v.get("lease_name"),
                "water_depth_ft": v.get("water_depth_ft"),
                "dev_system": v.get("dev_system"),
                **(bsee_rows or {}).get(key, {}),
            }
        )
    return {
        "leases": rows,
        "n_leases": len(rows),
        "blocks": list(blocks),
        "block_note": block_note,
        "operator": field_facts.get("operator"),
        "working_interest": field_facts.get("working_interest") or [],
        "pending": pending_attributes(rows),
        "ingest_issue": ingest_issue,
        "bsee_retrieved": bsee_retrieved,
    }
