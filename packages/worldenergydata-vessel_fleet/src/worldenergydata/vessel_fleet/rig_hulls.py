"""One hull per rig, with its owner, status and IMO number.

BSEE records the same rig under several names. Two sourced tables sort that out:

- ``_data/curated/rig_hulls.csv``: one row per hull.
- ``_data/curated/rig_name_links.csv``: one row per name in ``drilling_rigs``,
  pointing to a hull or giving the reason there is none.

``apply_hulls`` writes the result onto the drilling-rig table::

    from worldenergydata.vessel_fleet import rig_hulls
    rigs = rig_hulls.apply_hulls(rigs)
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import numpy as np
import pandas as pd

from worldenergydata.common.result_display import is_missing

CURATED = Path(__file__).resolve().parent / "_data" / "curated"
STATUSES = frozenset(
    {
        "contracted",
        "active_fleet",
        "available",
        "stacked",
        "held_for_sale",
        "sold",
        "left_fleet",
        "retired",
        "unknown",
    }
)
_REASON = "REASON_UNRESOLVED"


def rig_key(name: Any) -> str:
    """Match key that ignores case, spacing and punctuation."""
    return re.sub(r"[^A-Z0-9]", "", name.upper()) if isinstance(name, str) else ""


def imo_is_valid(number: Any) -> bool:
    """True for seven ASCII digits, the first not 0, whose last digit matches
    the IMO check digit.

    ``\\d`` alone would accept any Unicode decimal digit (fullwidth,
    Arabic-Indic), so only ASCII digits are accepted. "0000000" passes the
    check digit (sum 0, check 0), and so does "0907478" (sum 108, check 8), but
    both are refused, as assumed: no allocated IMO ship number starts with 0.
    IMO resolution A.1117(30) gives only "IMO" plus seven digits allocated
    by IHS M&T (now S&P Global), and names no range.

    Accepted input: any object; only a ``str`` can return ``True``.
    """
    if not isinstance(number, str) or not re.fullmatch(r"[1-9][0-9]{6}", number):
        return False
    total = sum(int(digit) * weight for digit, weight in zip(number, range(7, 1, -1)))
    return total % 10 == int(number[6])


def _require_sources(frame: pd.DataFrame, columns: tuple[str, ...], label: str) -> None:
    for column in columns:
        for url in frame[column][frame[column] != ""]:
            parts = urlparse(url)
            if parts.scheme != "https" or not parts.netloc:
                raise ValueError(f"{label}: {column} must be https, got {url!r}")
    for day in frame["ACCESS_DATE"]:
        date.fromisoformat(day)


def validate(hulls: pd.DataFrame, links: pd.DataFrame) -> None:
    """Raise ``ValueError`` on a repeated hull, IMO number or name, or a bad link."""
    keys = hulls["HULL_NAME"].map(rig_key)
    if keys.duplicated().any() or (keys == "").any():
        raise ValueError("Missing or repeated hull name")
    numbers = hulls["IMO_NUMBER"][hulls["IMO_NUMBER"] != ""]
    if numbers.duplicated().any():
        raise ValueError("One IMO number is given to two hulls")
    if not numbers.map(imo_is_valid).all():
        raise ValueError("IMO number fails its check digit")
    if ((hulls["IMO_NUMBER"] != "") != (hulls["IMO_SOURCE_URL"] != "")).any():
        raise ValueError("IMO number and its source must be given together")
    if not set(hulls["RIG_STATUS"]) <= STATUSES:
        raise ValueError("Unknown rig status")
    if (hulls["OWNER"] == "").any() or (hulls["SOURCE_URL"] == "").any():
        raise ValueError("Every hull needs an owner and a source")
    names = links["RIG_NAME"].map(rig_key)
    if names.duplicated().any() or (names == "").any():
        raise ValueError("Missing or repeated rig name")
    linked = links["HULL_NAME"] != ""
    if not set(links.loc[linked, "HULL_NAME"]) <= set(hulls["HULL_NAME"]):
        raise ValueError("A rig name points to a hull that is not listed")
    if (linked == (links[_REASON] != "")).any():
        raise ValueError("Give each rig name either a hull or a reason")
    _require_sources(hulls, ("SOURCE_URL", "IMO_SOURCE_URL"), "rig_hulls")
    _require_sources(links, ("SOURCE_URL",), "rig_name_links")


def _read(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")


@lru_cache(maxsize=4)
def _tables(curated: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    hulls = _read(curated / "rig_hulls.csv")
    links = _read(curated / "rig_name_links.csv")
    validate(hulls, links)
    return hulls, links


def load_hulls(curated: Path = CURATED) -> pd.DataFrame:
    """One validated row per hull; blank means no sourced value."""
    return _tables(Path(curated))[0].copy()


def load_name_links(curated: Path = CURATED) -> pd.DataFrame:
    """One validated row per rig name, with a hull or a reason."""
    return _tables(Path(curated))[1].copy()


def aliases() -> dict[str, list[str]]:
    """Every linked rig name, grouped by hull."""
    links = load_name_links()
    linked = links[links["HULL_NAME"] != ""]
    return linked.groupby("HULL_NAME")["RIG_NAME"].apply(list).to_dict()


def apply_hulls(fleet: pd.DataFrame, curated: Path = CURATED) -> pd.DataFrame:
    """Copy of ``fleet`` with hull, owner, status and IMO number filled in.

    Names without a hull keep the values they had. Each row is matched on
    ``RIG_NAME`` and, where that holds no name, on ``VESSEL_NAME``: spec-sheet
    raw rows carry only ``VESSEL_NAME``, so in a frame mixed with BSEE rows
    their ``RIG_NAME`` is missing (after-merge read of #2722).

    Accepted input: ``fleet`` is a ``pandas.DataFrame`` with a ``RIG_NAME``
    or a ``VESSEL_NAME`` column, or both. Each name cell is a ``str`` or
    missing (``None``, float NaN, ``pd.NA``). Text with no letter or digit
    ("", "-", the placeholders BSEE uses) counts as no name, as in
    ``rig_key``. Any other cell (booleans, NumPy booleans and integers,
    ``np.timedelta64``, dates, times, ``NaT``, complex numbers, masked
    entries, bytes) raises ``TypeError``. A frame without either column
    raises ``ValueError``.
    """
    if not isinstance(fleet, pd.DataFrame):
        raise TypeError(f"fleet must be a pandas DataFrame, got {type(fleet).__name__}")
    columns = [column for column in ("RIG_NAME", "VESSEL_NAME") if column in fleet]
    if not columns:
        raise ValueError("fleet needs a RIG_NAME or VESSEL_NAME column")
    for column in columns:
        for value in fleet[column]:
            # is_missing also passes NaT; a date or time is not a name.
            if isinstance(value, str) or (
                is_missing(value)
                and not isinstance(
                    value, (date, timedelta, np.datetime64, np.timedelta64)
                )
            ):
                continue
            raise TypeError(f"{column} must be text or missing, got {value!r}")
    hulls, links = _tables(Path(curated))
    facts = hulls.set_index("HULL_NAME")
    hull_of = {rig_key(name): name for name in hulls["HULL_NAME"]}
    for name, hull in zip(links["RIG_NAME"], links["HULL_NAME"]):
        if hull:
            hull_of[rig_key(name)] = hull
    result = fleet.copy()
    # A fallback vessel key need not be in the rig column's categories.
    keys = result[columns[0]].map(rig_key).astype(object)
    if len(columns) == 2:
        keys = keys.where(keys != "", result["VESSEL_NAME"].map(rig_key))
    matched = keys.map(lambda key: hull_of.get(key) if key else None)
    result["HULL_NAME"] = matched.astype(object).where(matched.notna(), None)
    for column in ("OWNER", "RIG_STATUS", "IMO_NUMBER"):
        new = matched.map(facts[column])
        old = result[column] if column in result else pd.Series(None, result.index)
        use = new.notna() & (new != "")
        values = new.where(use, old).astype(object)
        result[column] = values.where(values.notna(), None)
    return result


def add_missing_hulls(fleet: pd.DataFrame, curated: Path = CURATED) -> pd.DataFrame:
    """Append one row for each listed hull that ``fleet`` does not carry yet."""
    hulls = _tables(Path(curated))[0]
    absent = hulls[~hulls["HULL_NAME"].isin(set(fleet["HULL_NAME"].dropna()))]
    if absent.empty:
        return fleet
    rows = pd.DataFrame(
        {
            "RIG_NAME": absent["HULL_NAME"],
            "VESSEL_NAME": absent["HULL_NAME"],
            "VESSEL_CATEGORY": "drilling_rig",
            "RIG_TYPE": absent["RIG_TYPE"],
            "DATA_SOURCE": "rig_hulls",
            "DATA_SOURCE_URL": absent["SOURCE_URL"],
            "IS_OFFSHORE": True,
        }
    )
    records = fleet.to_dict("records") + rows.to_dict("records")
    grown = pd.DataFrame(records, columns=fleet.columns)
    for column, kind in fleet.dtypes.items():
        grown[column] = grown[column].astype(kind)
    return apply_hulls(grown, curated)
