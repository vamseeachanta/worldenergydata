"""Compare three revisions of one project. Run from a checkout with JSON on stdin
using python -m worldenergydata.cost.phase_cost. See tests/unit/cost/test_phase_cost.py
for a synthetic example. Callers supply comparable scopes and public source URLs.
"""

import json
import math
import sys
from numbers import Integral

from . import escalation_mcp as ppi
from .scope_check import load_scope_json
from .scope_crosscheck import _number
from .timeseries.evidence_pack import safe_url

ROUND = {"published_usd", "money_year", "source", "items"}
LABELS = ("phase", "activity", "asset")
ITEM = {*LABELS, "count", "unit_usd", "money_year", "source"}


def compare_project_costs(rounds: list[dict]) -> dict:
    """Take three ordered ROUND dictionaries, each with a nonempty list of ITEMs.

    Use unique printable phase/activity/asset labels per combination, positive
    integer counts, HTTP(S) sources, integer money years within held PPI coverage
    and finite unit and published USD amounts in [0, 1e12]. NumPy scalars work.
    Each unit price keeps its own year. Subtotals, built minus published gaps
    and changes use the enclosing round's dollars. Inflation reprices the prior
    total using the public PPI blend. Real growth is the remaining change.
    """
    if not isinstance(rounds, list) or len(rounds) != 3:
        raise ValueError("expected three project rounds")
    results, indices = [], {}
    for row in rounds:
        if not isinstance(row, dict) or row.keys() != ROUND:
            raise ValueError(f"expected round fields {sorted(ROUND)}")
        items = row["items"]
        if not isinstance(items, list) or not items:
            raise ValueError("expected nonempty items")
        # Restate all inputs through the same reference year, once per index year.
        records = []
        for i, entry in enumerate([row, *items]):
            if i and (not isinstance(entry, dict) or entry.keys() != ITEM):
                raise ValueError(f"expected item fields {sorted(ITEM)}")
            source = entry["source"]
            if not isinstance(source, str) or not safe_url(source):
                raise ValueError("expected a source URL")
            key = "unit_usd" if i else "published_usd"
            payload = dict(
                amount_usd=entry[key],
                base_year=entry["money_year"],
                target_year=ppi.REFERENCE_YEAR,
            )
            price, year, _ = ppi._check_payload(payload, *ppi.HELD_COVERAGE)
            if year not in indices:
                indices[year] = ppi.mcp_tool(dict(payload, amount_usd=1))
            records.append({**entry, key: price, "money_year": year})

        result, *lines = records
        anchor = indices[result["money_year"]]["factor"]
        activities, seen = {}, set()
        for record in lines:
            labels = tuple(record[k] for k in LABELS)
            if not all(
                isinstance(s, str) and s.isprintable() and s == s.strip() and s
                for s in labels
            ):
                raise ValueError("invalid phase, activity or asset")
            if labels in seen:
                raise ValueError("duplicate phase, activity and asset")
            seen.add(labels)
            phase, activity, _ = labels
            count = _number(record["count"], "count", integer=True)
            if not isinstance(count, Integral) or count < 1:
                raise ValueError("positive integer count required")
            factor = indices[record["money_year"]]["factor"] / anchor
            subtotal = record["unit_usd"] * count * factor
            if not math.isfinite(subtotal):
                raise ValueError("nonfinite subtotal")
            activities.setdefault(phase, {}).setdefault(activity, []).append(subtotal)
            record.update(count=count, subtotal_usd=subtotal)
            record["subtotal_money_year"] = result["money_year"]
        totals = {
            p: {a: math.fsum(v) for a, v in group.items()}
            for p, group in activities.items()
        }
        phases = {p: math.fsum(v.values()) for p, v in totals.items()}
        built = math.fsum(phases.values())
        published = result["published_usd"]
        gap = 0.0 if math.isclose(built, published, rel_tol=1e-9) else built - published
        result.update(items=lines, activity_usd=totals, phase_usd=phases)
        result.update(built_usd=built, gap_usd=gap, change=None)
        if results:
            prior = results[-1]
            ratio = indices[prior["money_year"]]["factor"] / anchor
            result["change"] = {}
            for key in ("built_usd", "published_usd"):
                adjusted = prior[key] * ratio
                result["change"][key] = dict(
                    inflation_usd=adjusted - prior[key],
                    real_growth_usd=result[key] - adjusted,
                )
        results.append(result)
    return dict(rounds=results, indices=indices)


if __name__ == "__main__":
    report = compare_project_costs(load_scope_json(sys.stdin.read()))
    print(json.dumps(report, allow_nan=False))
