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

import pandas as pd

from worldenergydata.common.validation.rules import CommonRules, RequiredRule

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
    """Sum finite nonnegative real volumes with one nonblank unit name."""
    pairs = list(volumes)
    required = RequiredRule("unit")
    nonnegative = CommonRules.positive_number("volume")
    for value, unit in pairs:
        if not isinstance(unit, str) or not required.validate(unit).is_valid:
            raise ValueError("Volume units must be nonblank text")
        if (
            pd.api.types.infer_dtype([value], skipna=False)
            not in ("integer", "floating")
            or not math.isfinite(value)
            or not nonnegative.validate(value).is_valid
        ):
            raise ValueError(f"Volume must be finite and nonnegative, got {value}")
    units = {unit for _, unit in pairs}
    if len(units) != 1:
        raise ValueError(f"Cannot add different units: {sorted(units)}")
    return math.fsum(value for value, _ in pairs), units.pop()


def total(rows: pd.DataFrame, column: str) -> tuple[float, str]:
    """Sum one volume column for one year, and return it with its unit.

    Supply a nonempty table of finite nonnegative real volumes in a
    named UNITS column, one integer YEAR and one nonblank BASIS. Company
    rows require a COMPANY name and explicit total_company SCOPE. Operator
    and company keys must be distinct. Region totals cannot be added.
    """
    if not isinstance(column, str) or column not in UNITS:
        raise ValueError(f"Not a volume column: {column}")
    if not isinstance(rows, pd.DataFrame) or rows.empty or not rows.columns.is_unique:
        raise ValueError("A total needs a nonempty DataFrame with unique columns")
    for label in ("YEAR", "BASIS", column):
        if label not in rows or rows[label].isna().any():
            raise ValueError(f"A total needs {label} in every row")
    if (
        pd.api.types.infer_dtype(rows["YEAR"], skipna=False) != "integer"
        or rows["YEAR"].nunique() != 1
    ):
        raise ValueError("A total needs one integer YEAR")
    for label in ("BASIS", "COMPANY", "REGION", "OPERATOR"):
        required = RequiredRule(label)
        if label in rows and not all(
            isinstance(value, str) and required.validate(value).is_valid
            for value in rows[label]
        ):
            raise ValueError(f"A total needs nonblank {label} names")
    if rows["BASIS"].nunique() != 1:
        raise ValueError("Cannot add rows with different BASIS")
    if "ROW_TYPE" in rows and (rows["ROW_TYPE"] == "region_total").any():
        raise ValueError("Drop the region total rows before adding operators")
    if (
        "COMPANY" in rows
        or "SCOPE" in rows
        or rows["BASIS"].iloc[0] in ("company_share", "equity")
    ):
        if "SCOPE" not in rows or not rows["SCOPE"].isin(["total_company"]).all():
            raise ValueError(
                "Company rows require SCOPE total_company to avoid overlap"
            )
        if "COMPANY" not in rows:
            raise ValueError("Company rows require COMPANY to detect duplicates")
    for key in (["REGION", "OPERATOR", "YEAR"], ["COMPANY", "YEAR", "SCOPE"]):
        if set(key).issubset(rows.columns) and rows.duplicated(key).any():
            raise ValueError(f"Duplicate production rows for {key}")
    try:
        return add_volumes((value, UNITS[column]) for value in rows[column])
    except ValueError as error:
        raise ValueError(f"{column}: {error}") from error
