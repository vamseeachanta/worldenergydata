"""Offshore production by operator and by company, with unit guards.

``b/d`` counts liquids only. ``boe/d`` also includes gas. The helpers here add
figures only when they share a unit and a basis::

    from worldenergydata.offshore_value_chain import production
    table = production.load_operated()
    production.total(table[table["YEAR"] == 2025], "LIQUIDS_KBD")
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from pathlib import Path

import numpy as np
import pandas as pd

CURATED = (
    Path(__file__).resolve().parents[3] / "data/modules/offshore_value_chain/curated"
)
UNITS = {
    "LIQUIDS_KBD": "thousand b/d",
    "GAS_MMCFD": "million cubic feet/d",
    "GAS_KBOED": "thousand boe/d",
    "TOTAL_KBOED": "thousand boe/d",
}


def load_operated() -> pd.DataFrame:
    """Offshore volumes by operator: all output of the fields each one runs."""
    return pd.read_csv(CURATED / "offshore_production_by_operator.csv")


def load_company_reported() -> pd.DataFrame:
    """Each company's own share of production, as it reports it."""
    return pd.read_csv(CURATED / "company_reported_production.csv")


def load_world() -> pd.DataFrame:
    """Published world offshore totals; several publishers may cover one year."""
    return pd.read_csv(CURATED / "world_offshore_production.csv")


def add_volumes(volumes: Iterable[tuple[float, str]]) -> tuple[float, str]:
    """Add ``(value, unit)`` pairs; raise ``ValueError`` if the units differ."""
    pairs = list(volumes)
    for value, _ in pairs:
        # A missing or negative volume would lower the total unseen.
        if isinstance(value, (bool, np.bool_)) or not (
            math.isfinite(value) and value >= 0
        ):
            raise ValueError(f"Volume must be finite and nonnegative, got {value}")
    units = {unit for _, unit in pairs}
    if len(units) != 1:
        raise ValueError(f"Cannot add different units: {sorted(units)}")
    return sum(value for value, _ in pairs), units.pop()


def total(rows: pd.DataFrame, column: str) -> tuple[float, str]:
    """Sum one volume column for one year, and return it with its unit.

    Raises ``ValueError`` when the rows mix years or bases, when a region total
    or a company sub-total would be counted twice, or when a value is missing.
    """
    if column not in UNITS:
        raise ValueError(f"Not a volume column: {column}")
    if rows.empty or rows[column].isna().any():
        raise ValueError("A total needs a value in every row")
    for label in ("YEAR", "BASIS"):
        if rows[label].isna().any() or rows[label].nunique() > 1:
            raise ValueError(f"Cannot add rows with missing or different {label}")
    if "ROW_TYPE" in rows and (rows["ROW_TYPE"] == "region_total").any():
        raise ValueError("Drop the region total rows before adding operators")
    if "SCOPE" in rows and not rows["SCOPE"].isin(["total_company"]).all():
        raise ValueError("Company sub-totals overlap; add total_company rows only")
    for key in (["REGION", "OPERATOR", "YEAR"], ["COMPANY", "YEAR", "SCOPE"]):
        if set(key).issubset(rows.columns) and rows.duplicated(key).any():
            raise ValueError(f"Duplicate production rows for {key}")
    return add_volumes((value, UNITS[column]) for value in rows[column])
