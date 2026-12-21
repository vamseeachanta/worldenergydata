#!/usr/bin/env python3
# ABOUTME: Builds the curated mooring chain table from the published class formulas (#2343).
# ABOUTME: Break load, proof load and stud-link mass by grade, link type and diameter.

"""Build ``data/modules/subsea/curated/mooring_components.csv`` from IACS UR W22.

Source: IACS Unified Requirement W22, Offshore Mooring Chain, Rev.6 (June 2016),
clause 3.2.7.1, Table 5 "Formulas for proof and break test loads, weight and
length over 5 links", page 18 of 33. IACS lists Rev.6 as the current revision
(checked 19 December 2026). With the nominal diameter ``d`` in mm::

    load [kN]               = c x d^2 x (44 - 0.08 d)
    stud-link mass [kg/m]   = 0.0219 x d^2

Table 5 gives no mass formula for studless chain: "Weight calculations for each
design are to be submitted." Studless rows therefore have no mass.

Every value is calculated from the formula. None is a manufacturer rating.

Usage::

    python scripts/build_mooring_chain_table.py [--check]
"""

from __future__ import annotations

import argparse
import csv
import io
from pathlib import Path

OUT = (
    Path(__file__).resolve().parents[1]
    / "data/modules/subsea/curated/mooring_components.csv"
)

SOURCE_URL = (
    "https://iacs.s3.af-south-1.amazonaws.com/wp-content/uploads/2022/05/"
    "18142104/ur-w22rev6.pdf"
)
SOURCE = (
    "IACS UR W22 Rev.6 (June 2016), clause 3.2.7.1, Table 5, page 18 of 33; "
    f"{SOURCE_URL}; retrieved 2026-12-19"
)

# UR W22 Rev.6 Table 5. The break coefficient is the same for both link types.
BREAK = {"R3": 0.0223, "R3S": 0.0249, "R4": 0.0274, "R4S": 0.0304, "R5": 0.0320}
PROOF = {
    "stud-link": {
        "R3": 0.0148,
        "R3S": 0.0180,
        "R4": 0.0216,
        "R4S": 0.0240,
        "R5": 0.0251,
    },
    "studless": {
        "R3": 0.0148,
        "R3S": 0.0174,
        "R4": 0.0192,
        "R4S": 0.0213,
        "R5": 0.0223,
    },
}
STUD_LINK_MASS = 0.0219

# Nominal diameters: the list in Lloyd's Register materials rules (July 2022)
# Table 10.3.6, plus 76 and 84 mm. Table 5 is not extrapolated: 222 mm is the
# largest diameter in the W22 tolerance list (3.2.9.2).
DIAMETERS_MM = sorted({*range(50, 211, 5), 222, 76, 84})

TYPE_CODE = {"studless": "SL", "stud-link": "ST"}
COLUMNS = [
    "COMPONENT_ID",
    "COMPONENT_TYPE",
    "MANUFACTURER",
    "SIZE_MM",
    "MBL_KN",
    "WEIGHT_KG_PER_M",
    "MATERIAL",
    "GRADE",
    "DATA_SOURCE",
    "NOTES",
    "LINK_TYPE",
    "PROOF_LOAD_KN",
    "MBL_FORMULA",
    "PROOF_FORMULA",
    "WEIGHT_FORMULA",
]
CALCULATED = "Calculated from the class formula; not a manufacturer rating."
NO_MASS = " No mass: W22 asks for a weight calculation for each studless design."


def load_kn(coefficient: float, d_mm: float) -> float:
    """Test load in kN, ``c d^2 (44 - 0.08 d)`` with d in mm (W22 Table 5)."""
    return coefficient * d_mm**2 * (44 - 0.08 * d_mm)


def stud_link_mass_kg_per_m(d_mm: float) -> float:
    """Stud-link chain mass in kg/m, ``0.0219 d^2`` with d in mm (W22 Table 5)."""
    return STUD_LINK_MASS * d_mm**2


def _load_text(coefficient: float) -> str:
    return f"{coefficient:.4f}*d^2*(44-0.08*d)"


def build_rows() -> list[dict]:
    rows = []
    for link, proof in PROOF.items():
        stud = link == "stud-link"
        for grade, c_break in BREAK.items():
            for d in DIAMETERS_MM:
                rows.append(
                    {
                        "COMPONENT_ID": f"MC-CH-{grade}-{TYPE_CODE[link]}-{d}",
                        "COMPONENT_TYPE": "chain",
                        "MANUFACTURER": "",
                        "SIZE_MM": d,
                        "MBL_KN": round(load_kn(c_break, d)),
                        "WEIGHT_KG_PER_M": (
                            f"{stud_link_mass_kg_per_m(d):.1f}" if stud else ""
                        ),
                        "MATERIAL": "steel",
                        "GRADE": grade,
                        "DATA_SOURCE": SOURCE,
                        "NOTES": CALCULATED + ("" if stud else NO_MASS),
                        "LINK_TYPE": link,
                        "PROOF_LOAD_KN": round(load_kn(proof[grade], d)),
                        "MBL_FORMULA": _load_text(c_break),
                        "PROOF_FORMULA": _load_text(proof[grade]),
                        "WEIGHT_FORMULA": f"{STUD_LINK_MASS}*d^2" if stud else "",
                    }
                )
    return rows


def render() -> str:
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(build_rows())
    return stream.getvalue()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the mooring chain table")
    parser.add_argument(
        "--check", action="store_true", help="Fail if the held table differs"
    )
    args = parser.parse_args(argv)
    text = render()
    if args.check:
        same = OUT.read_text(encoding="utf-8") == text
        print("chain table is current" if same else "chain table differs; rebuild it")
        return 0 if same else 1
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {len(build_rows())} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
