"""Floating production and storage units, and the fleet counts they must match.

A company's fleet list can include units it does not own. ``FLEET`` is the
company whose list the unit came from; ``OWNER`` is filled only when the source
says that company, or a named buyer, owns the unit or a share of it::

    from worldenergydata.offshore_value_chain import fpso_fleet
    fleet = fpso_fleet.load_fleet()
    fleet[fleet["OWNERSHIP"].isin(["owned", "part_owned"])]
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pandas as pd

CURATED = (
    Path(__file__).resolve().parents[3] / "data/modules/offshore_value_chain/curated"
)
SELECTORS = {
    "UNITS_FLEET": "FLEET",
    "UNITS_TYPE": "UNIT_TYPE",
    "UNITS_STATUS": "STATUS",
    "UNITS_OWNERSHIP": "OWNERSHIP",
    "UNITS_COUNTRY": "COUNTRY",
}


def load_fleet() -> pd.DataFrame:
    """One row per unit."""
    return pd.read_csv(CURATED / "fpso_fleet.csv", encoding="utf-8")


def load_counts() -> pd.DataFrame:
    """Published fleet counts, with the units each one covers."""
    return pd.read_csv(CURATED / "fpso_fleet_counts.csv", encoding="utf-8")


def select_units(fleet: pd.DataFrame, count: Mapping[str, object]) -> pd.DataFrame:
    """Units covered by one row of the counts table.

    Each ``UNITS_`` cell lists the accepted values, split by ``|``; a blank cell
    accepts any. Raises ``ValueError`` if every cell is blank, which marks a
    count that does not apply to the units listed here.
    """
    chosen = {
        column: str(count[selector]).split("|")
        for selector, column in SELECTORS.items()
        if pd.notna(count[selector]) and str(count[selector]).strip()
    }
    if not chosen:
        raise ValueError("This count does not apply to the units in the table")
    for column, values in chosen.items():
        fleet = fleet[fleet[column].isin(values)]
    return fleet
