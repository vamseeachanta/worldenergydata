"""Rules that compare fields of one rig or riser component (issue 2298).

``rig_findings`` and ``riser_weight_findings`` report rows whose own values
contradict each other. ``apply_corrections`` writes the sourced values of
``data/rig_spec_corrections.yml`` into the rig table.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

CORRECTIONS_PATH = (
    Path(__file__).resolve().parents[1] / "data" / "rig_spec_corrections.yml"
)

# Length / beam. In this table every correctly typed drillship is above 4.5 and
# every semisubmersible below 2, so 3 separates the two hull forms.
SHIP_SHAPE_MIN_RATIO = 3.0
# No floating drilling unit in the table is shorter or narrower than these.
MIN_FLOATER_LOA_M = 50.0
MIN_FLOATER_BEAM_M = 15.0
# Sources print 3,000 m as 9,843 ft or, rounded, 10,000 ft (1.6 % apart).
DEPTH_ROUNDING = 0.02
# Steel 7,850 kg/m3 in seawater 1,025 kg/m3 keeps 87 % of its weight in air.
STEEL_WEIGHT_IN_WATER_RATIO = 1 - 1025 / 7850
STEEL_RATIO_RANGE = (0.80, 0.90)

_HULL_FORMS = {"drillship": "drillship", "semi_submersible": "semi_sub"}


def rig_findings(rigs: pd.DataFrame) -> pd.DataFrame:
    """Rows that break a rule, as columns ``RIG_NAME``, ``rule`` and ``detail``."""
    # A column whose values are all missing arrives as object dtype; comparing
    # it with floats raises instead of leaving the rule unmet.
    loa, beam, rating, recorded = (
        pd.to_numeric(rigs[c], errors="raise")
        for c in ("LOA_M", "BEAM_M", "WATER_DEPTH_RATING_FT", "MAX_WATER_DEPTH_FT")
    )
    kind = rigs["RIG_TYPE"]
    ratio = loa / beam
    ship_shaped = ratio > SHIP_SHAPE_MIN_RATIO
    floater = kind.isin(list(_HULL_FORMS))
    size = loa.astype(str) + " x " + beam.astype(str) + " m"
    rules = {
        "type_disagrees_with_hull": (
            (kind.isin(["semi_submersible", "jack_up"]) & ship_shaped)
            | (kind.eq("drillship") & (ratio <= SHIP_SHAPE_MIN_RATIO)),
            kind.astype(str) + ", " + size,
        ),
        "hull_too_small": (
            floater & ((loa < MIN_FLOATER_LOA_M) | (beam < MIN_FLOATER_BEAM_M)),
            size,
        ),
        "rating_below_recorded_depth": (
            rating < recorded * (1 - DEPTH_ROUNDING),
            rating.astype(str) + " ft rated, " + recorded.astype(str) + " ft recorded",
        ),
        "hull_form_disagrees_with_type": (
            floater
            & rigs["HULL_FORM_TYPE"].notna()
            & rigs["HULL_FORM_TYPE"].ne(kind.map(_HULL_FORMS)),
            kind.astype(str) + ", " + rigs["HULL_FORM_TYPE"].astype(str),
        ),
    }
    found = [
        pd.DataFrame(
            {"RIG_NAME": rigs["RIG_NAME"][bad], "rule": rule, "detail": detail[bad]}
        )
        for rule, (bad, detail) in rules.items()
    ]
    return pd.concat(found).reset_index(drop=True)


def riser_weight_findings(components: pd.DataFrame) -> pd.DataFrame:
    """Components without buoyancy whose weight in water does not fit steel."""
    bare = components["BUOYANCY_COVERAGE_PCT"].fillna(0).eq(0)
    ratio = components["WEIGHT_WATER_KIPS"] / components["WEIGHT_AIR_KIPS"]
    bad = bare & ratio.notna() & ~ratio.between(*STEEL_RATIO_RANGE)
    return pd.DataFrame(
        {"COMPONENT_ID": components["COMPONENT_ID"][bad], "ratio": ratio[bad]}
    ).reset_index(drop=True)


def load_corrections(path: Path = CORRECTIONS_PATH) -> list[dict[str, Any]]:
    """Read the corrections; each needs a reason and, for a new value, a source."""
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    if document.get("schema_version") != 1:
        raise ValueError("Unsupported rig corrections schema version")
    date.fromisoformat(document["retrieved"])
    for entry in document["corrections"]:
        if not entry.get("rigs") or not entry.get("set") or not entry.get("reason"):
            raise ValueError(f"Incomplete rig correction: {entry}")
        new_value = any(value is not None for value in entry["set"].values())
        if new_value and not str(entry.get("source_url")).startswith("https://"):
            raise ValueError(f"{entry['rigs']}: a new value needs an https source")
    return document["corrections"]


def apply_corrections(
    rigs: pd.DataFrame, corrections: list[dict[str, Any]] | None = None
) -> pd.DataFrame:
    """Return the table with the corrections applied; applying twice is harmless.

    Raises ``ValueError`` if a named rig is absent or repeated, so a renamed row
    cannot drop its correction unnoticed.
    """
    fixed = rigs.copy()
    for entry in load_corrections() if corrections is None else corrections:
        for name in entry["rigs"]:
            rows = fixed.index[fixed["RIG_NAME"].eq(name)]
            if len(rows) != 1:
                raise ValueError(f"{name}: expected one row, found {len(rows)}")
            row = rows[0]
            for column, value in entry["set"].items():
                fixed.loc[row, column] = value
            form = _HULL_FORMS[fixed.loc[row, "RIG_TYPE"]]
            loa = fixed.loc[row, "LOA_M"]
            size = "generic" if pd.isna(loa) else f"{int(round(loa / 10) * 10)}m"
            fixed.loc[row, "HULL_FORM_TYPE"] = form
            fixed.loc[row, "HULL_LIBRARY_REF"] = f"{form}_{size}"
    return fixed
