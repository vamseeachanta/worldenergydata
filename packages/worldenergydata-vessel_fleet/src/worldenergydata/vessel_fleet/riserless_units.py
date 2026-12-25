"""Named riserless light well-intervention (RLWI) units (#591).

Lists every distinct hull that the dedicated-intervention seed
(``intervention_vessels_seed.yml``) or the vendor roster
(``intervention_osv_roster.yml``) places in the ``rlwi_monohull`` asset class,
using :func:`fleet_catalog.classify_asset_class`. Rows join on IMO number when
one is given, otherwise on :func:`identity_resolver.canonicalize_name`.

The two files sometimes give a hull different ``vessel_type`` values. Such a
hull is still listed, with each source's raw value and ``conflict=True``, so a
reader can settle the type from its source; this module never picks one.
"""

from __future__ import annotations

import numbers
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Optional

import numpy as np
import yaml

from worldenergydata.vessel_fleet.fleet_catalog import classify_asset_class
from worldenergydata.vessel_fleet.identity_resolver import canonicalize_name
from worldenergydata.vessel_fleet.rig_hulls import imo_is_valid

_DATA_DIR = Path(__file__).resolve().parent / "data"
_SEED_PATH = _DATA_DIR / "intervention_vessels_seed.yml"
_ROSTER_PATH = _DATA_DIR / "intervention_osv_roster.yml"


def _load(path: Path) -> list[Any]:
    return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("vessels") or []


def _imo(value: Any, name: str) -> Optional[str]:
    """Return a check-digit-valid 7-digit IMO string, ``None`` when absent."""
    if value is None:
        return None
    # np.timedelta64 subclasses np.signedinteger, so refuse it by name.
    if isinstance(value, numbers.Integral) and not isinstance(
        value, (bool, np.timedelta64)
    ):
        text = str(int(value))
    elif isinstance(value, str):
        text = value.strip()
    else:
        text = ""
    if not imo_is_valid(text):
        raise ValueError(f"{name}: IMO {value!r} is not a valid IMO number")
    return text


def _rows(rows: Any, source: str) -> list[Mapping[str, Any]]:
    if not isinstance(rows, list) or not all(isinstance(r, Mapping) for r in rows):
        raise TypeError(f"{source} must be a list of mappings")
    return rows


def named_rlwi_units(
    seed: Optional[list[Mapping[str, Any]]] = None,
    roster: Optional[list[Mapping[str, Any]]] = None,
) -> list[dict[str, Any]]:
    """Return the distinct named RLWI hulls across the seed and the roster.

    Args:
        seed: Seed rows (``name``, ``imo``, ``vessel_type``). Defaults to the
            packaged seed file.
        roster: Roster rows (``vessel_name``, ``imo``, ``vessel_type``).
            Defaults to the packaged roster file.

    Accepted input: each argument a list of mappings. ``name`` / ``vessel_name``
    must be a non-blank string. ``imo`` may be absent or ``None``, else a Python
    or NumPy integer, or a string, that passes the IMO check digit. ``vessel_type``
    may be absent or ``None``, else a string. Anything else (booleans, NaN,
    floats, complex, dates, masked values) raises ``ValueError``; a non-list or
    a non-mapping row raises ``TypeError``.

    Returns:
        One dict per hull, sorted by IMO (hulls without one last, by name):
        ``name`` (the seed's name when the seed lists it), ``imo`` (string or
        ``None``), ``vessel_types`` (source -> raw ``vessel_type``) and
        ``conflict`` (``True`` when the sources give different types).
    """
    sources = (
        ("seed", "name", _load(_SEED_PATH) if seed is None else seed),
        ("roster", "vessel_name", _load(_ROSTER_PATH) if roster is None else roster),
    )
    hulls: dict[str, dict[str, Any]] = {}
    for source, name_key, rows in sources:
        for row in _rows(rows, source):
            name = row.get(name_key)
            if not isinstance(name, str) or not name.strip():
                raise ValueError(f"{source}: vessel name {name!r} must be text")
            vessel_type = row.get("vessel_type")
            if vessel_type is not None and not isinstance(vessel_type, str):
                raise ValueError(
                    f"{source} {name}: vessel_type {vessel_type!r} must be text"
                )
            imo = _imo(row.get("imo"), f"{source} {name}")
            key = imo or f"name:{canonicalize_name(name)}"
            cls = classify_asset_class(vessel_type=vessel_type, name=name)
            hull = hulls.setdefault(
                key,
                {"name": name.strip(), "imo": imo, "vessel_types": {}, "rlwi": False},
            )
            hull["vessel_types"][source] = vessel_type
            hull["rlwi"] = hull["rlwi"] or cls == "rlwi_monohull"

    units = []
    for hull in hulls.values():
        if not hull.pop("rlwi"):
            continue
        hull["conflict"] = len(set(hull["vessel_types"].values())) > 1
        units.append(hull)
    return sorted(units, key=lambda u: (u["imo"] is None, u["imo"] or "", u["name"]))
