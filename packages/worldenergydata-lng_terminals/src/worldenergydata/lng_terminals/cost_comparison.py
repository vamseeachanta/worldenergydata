"""Compare the curated terminal list with the two cost inventories offline.

Run with python -m worldenergydata.lng_terminals.cost_comparison from the
repository root. Emit CSV on stdout so the installed package stays read-only.
"""

import csv
import sys
from decimal import Decimal
from pathlib import Path

from .config import DATA_DIR

CURATED = DATA_DIR / "curated"
UNKNOWN = "not established"

# Other seed identifiers for the same facility. Never sum these rows.
COST_PLANT_ALIASES = {
    "ras_laffan_lng_qat": "qatar_lng_ras_laffan_ex_qatargas_and_ras",
    "kribi_flng_cmr": "cameroon_flng_hilli_episeyo_kribi",
}

# Singapore is an import terminal absent from the cost plant inventory.
PLANT_ALIASES = {
    **COST_PLANT_ALIASES,
    "singapore_lng_slng_sgp": "singapore_lng_sgp",
}

# These IDs identify a different slice of the site or a larger project.
OTHER_SCOPE = {
    "sabine_pass_t1_4",
    "sabine_pass_t5",
    "sabine_pass_t6",
    "corpus_christi_stage1",
    "corpus_christi_stage3",
    "nigeria_lng_t7",
    "tangguh_t3",
    "pluto_t2_scarborough",
    "plaquemines_p1",
    "plaquemines_p2",
    "lng_canada_p2",
    "southern_energy",
    "yamal_lng",
    "eca_lng_p1",
}


def _read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _agreement(left, right):
    return "agrees" if left == right else "disagrees"


def _comparison(table, key, cost_capacity, cost_status, scope, seed=None):
    row = seed or {}
    comparable = scope in ("same facility", "alias")
    capacity = row.get("capacity_mtpa") or UNKNOWN
    status = row.get("status") or UNKNOWN
    delta = capacity_result = status_result = UNKNOWN
    if comparable and capacity != UNKNOWN and cost_capacity:
        difference = Decimal(capacity) - Decimal(cost_capacity)
        delta = format(difference.normalize(), "f")
        capacity_result = _agreement(difference, 0)
    if comparable and status != UNKNOWN and cost_status:
        normalized = "operational" if cost_status == "operating" else cost_status
        status_result = _agreement(status, normalized)
    return {
        "terminal_id": row.get("terminal_id", UNKNOWN),
        "cost_table": table,
        "cost_id": key,
        "scope": scope,
        "seed_mtpa": capacity,
        "cost_mtpa": cost_capacity or UNKNOWN,
        "seed_minus_cost_mtpa": delta,
        "capacity_agreement": capacity_result,
        "old_status": row.get("old_status", UNKNOWN),
        "seed_status": status,
        "cost_status": cost_status or UNKNOWN,
        "status_agreement": status_result,
    }


def compare(cost: Path):
    """Yield one comparison per link, then any unlinked cost rows."""
    seed = _read(CURATED / "terminals_seed.csv")
    history = {
        r["terminal_id"]: r["old_status"]
        for r in _read(CURATED / "terminal_review.csv")
    }
    for table, filename, id_field, capacity_field in (
        ("plants", "lng_operating_plants.csv", "PLANT_ID", "OPERATING_MTPA"),
        (
            "projects",
            "megaprojects_lng_export_terminals.csv",
            "LNG_PROJECT_ID",
            "CAPACITY_MTPA",
        ),
    ):
        inventory = {r[id_field]: r for r in _read(cost / filename)}
        linked = set()
        for terminal in seed:
            tid = terminal["terminal_id"]
            if table == "plants":
                keys = [COST_PLANT_ALIASES[tid]] if tid in COST_PLANT_ALIASES else []
                if tid in inventory:
                    keys.append(tid)
            else:
                keys = filter(None, terminal["cost_project_ids"].split(";"))
            for key in keys:
                target = inventory[key]
                scope = "same facility"
                if terminal["verification_status"] == "unverified":
                    scope = UNKNOWN
                elif table == "plants" and key != tid:
                    scope = "alias"
                elif table == "projects" and key in OTHER_SCOPE:
                    scope = "different scope"
                yield _comparison(
                    table,
                    key,
                    target[capacity_field],
                    target["STATUS"],
                    scope,
                    dict(terminal, old_status=history[tid]),
                )
                linked.add(key)
        for key, target in inventory.items():
            if key not in linked:
                yield _comparison(
                    table, key, target[capacity_field], target["STATUS"], "cost only"
                )


if __name__ == "__main__":
    rows = list(compare(Path("data/modules/cost/curated")))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
