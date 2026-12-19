"""
ABOUTME: Campus return with other operators' stated price and contract length, beside the base case.
ABOUTME: Builds the cases from the curated tables; the cash-flow model is in digitalmodel.

Each case takes the base inputs (``ai_campus_economics_inputs.csv``) and changes only:

* the revenue rate, to a price in ``ai_compute_contracts.csv``;
* the equipment life, to the contract length. The equipment earns for the contract and is
  then replaced, because no operator states a price after the contract ends.

Each is run with both stored capital sets: ``base`` (USD 15 + 30 million per MW, November
2025) and ``late_2026`` (USD 20 + 40 million per MW, November 2026). Neither CoreWeave nor
Nebius states a capital cost per MW, so no case uses an operator's own.

With digitalmodel importable (``src`` of a checkout on ``PYTHONPATH``)::

    python -m worldenergydata.cost.ai_campus_operator_cases --write

writes ``ai_campus_operator_cases.csv``.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

from worldenergydata.cost import ai_campus_economics as ace
from worldenergydata.cost import megaprojects as mp

__all__ = ["RESULT_COLUMNS", "cases", "load_results", "run"]

CONTRACTS_CSV = "ai_compute_contracts.csv"
RESULTS_CSV = "ai_campus_operator_cases.csv"
RESULT_COLUMNS = (
    "CASE_ID",
    "OPERATOR",
    "CONTRACT_ID",
    "PRICE_MM_PER_MW_YEAR",
    "PRICE_MEANING",
    "TERM_YEARS",
    "TERM_MEANING",
    "CAPITAL_SET",
    "FACILITY_MM_PER_MW",
    "IT_MM_PER_MW",
    "IRR_PCT",
    "NPV_8_USD_BN",
    "NPV_10_USD_BN",
    "NPV_12_USD_BN",
    "BREAKEVEN_10_MM_PER_MW_YEAR",
)
#: case prefix, contract row, price column, term column, what the price is, what the term is
STATED = (
    ("coreweave_low_4y", "coreweave_long_contracts_2026q3", "LOW", "MIN", "low end of the stated range", "stated"),
    ("coreweave_low_5y", "coreweave_long_contracts_2026q3", "LOW", "MAX", "low end of the stated range", "stated"),
    ("coreweave_high_4y", "coreweave_long_contracts_2026q3", "HIGH", "MIN", "high end of the stated range", "stated"),
    ("coreweave_high_5y", "coreweave_long_contracts_2026q3", "HIGH", "MAX", "high end of the stated range", "stated"),
    ("nebius_q2_5y", "nebius_contracts_2026q2", "LOW", "MAX", "floor (more than)", "longest; deals run up to 5 years"),
    ("nebius_q3_5y", "nebius_contracts_2026q3", "LOW", "MAX", "floor (more than)", "longest; deals run up to 5 years"),
)  # fmt: skip


def cases(root: Path | None = None) -> list[dict[str, object]]:
    """Inputs of every case: the two present IREN cases, then each stated price and term."""
    x = ace.values(root)
    path = mp.curated_dir(root) / CONTRACTS_CSV
    with path.open(newline="", encoding="utf-8") as handle:
        contracts = {r["CONTRACT_ID"]: r for r in csv.DictReader(handle)}
    capital = {
        "base": (x["facility_rate_mm_per_mw"], x["it_rate_mm_per_mw"]),
        "late_2026": (x["facility_rate_2026_mm_per_mw"], x["it_rate_2026_mm_per_mw"]),
    }
    present = (
        ("present_base", x["revenue_mm_per_mw_year"], "derived from a signed contract", "base"),
        ("present_late_2026", x["revenue_2026_mm_per_mw_year"], "stated", "late_2026"),
    )  # fmt: skip
    rows = [
        (name, "IREN", "", price, meaning, x["it_life_years"], "stated", money)
        for name, price, meaning, money in present
    ]
    for prefix, contract, price_end, term_end, meaning, term_meaning in STATED:
        row = contracts[contract]
        price = row[f"PRICE_MM_PER_MW_YEAR_{price_end}"]
        term = row[f"TERM_YEARS_{term_end}"]
        if not price or not term:
            raise ValueError(f"{contract}: no stated price or contract length")
        for money in capital:
            rows.append(
                (f"{prefix}_{money}", row["OPERATOR"], contract, float(price), meaning,
                 float(term), term_meaning, money)
            )  # fmt: skip
    return [dict(zip(RESULT_COLUMNS, (*row, *capital[row[-1]]))) for row in rows]


def run(root: Path | None = None) -> list[dict[str, object]]:
    """Every case through ``digitalmodel.power.datacenter.campus_economics``."""
    from dataclasses import replace

    from digitalmodel.power.datacenter import campus_economics as ce

    base = ce.base_case(ce.load_inputs(mp.curated_dir(root) / ace.INPUTS_CSV))
    out = []
    for case in cases(root):
        c = replace(
            base,
            facility_rate_mm_per_mw=case["FACILITY_MM_PER_MW"],
            it_rate_mm_per_mw=case["IT_MM_PER_MW"],
            revenue_mm_per_mw_year=case["PRICE_MM_PER_MW_YEAR"],
            it_life_years=int(case["TERM_YEARS"]),
        )
        flows = ce.cash_flows(c).net
        result = {
            "IRR_PCT": round(100 * ce.irr(flows), 1),
            "BREAKEVEN_10_MM_PER_MW_YEAR": round(ce.breakeven_revenue(c, 0.10), 2),
        }
        for rate in (8, 10, 12):
            result[f"NPV_{rate}_USD_BN"] = round(ce.npv(flows, rate / 100) / 1e3, 1)
        numbers = (
            "PRICE_MM_PER_MW_YEAR",
            "TERM_YEARS",
            "FACILITY_MM_PER_MW",
            "IT_MM_PER_MW",
        )
        out.append({**case, **{k: f"{case[k]:g}" for k in numbers}, **result})
    return out


def load_results(root: Path | None = None) -> list[dict[str, str]]:
    """Stored results, checked against the cases the curated tables give today."""
    path = mp.curated_dir(root) / RESULTS_CSV
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != RESULT_COLUMNS:
            raise ValueError(f"{path.name}: header does not match schema")
        rows = list(reader)
    want = cases(root)
    if [r["CASE_ID"] for r in rows] != [c["CASE_ID"] for c in want]:
        raise ValueError(f"{path.name}: cases differ from the curated tables; rebuild")
    for row, case in zip(rows, want):
        for key, value in case.items():
            same = (
                row[key] == value
                if isinstance(value, str)
                else float(row[key]) == value
            )
            if not same:
                raise ValueError(
                    f"{row['CASE_ID']}: {key} differs from the curated tables; rebuild"
                )
    return rows


def main(argv: list[str]) -> int:
    if argv == ["--write"]:
        path = mp.curated_dir() / RESULTS_CSV
        rows = run()
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, RESULT_COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    print(f"{len(load_results())} cases: valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
