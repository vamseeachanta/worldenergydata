"""UKCS field-metadata -> FieldConcept normalizer (#717).

The current UK NSTA production slice has sparse metadata. The mapping therefore
populates only fields that are defensible from the approved fixture/source path:
name, UK basin-region key, optional water depth, and source label. The concept
screening output is a wiring proof, not a published UK field recommendation.

#795 adds the operator from the NSTA fields theme
(:mod:`worldenergydata.ukcs.field_metadata`). Field status and the raw dates
stay in that metadata record, outside ``FieldConcept``. When the field-level
depth is missing, the wells-theme median depth fills it.
"""

from __future__ import annotations

import math
from numbers import Real
from typing import Any, Dict, Optional

import numpy as np

from worldenergydata.fdas.adapters.field_concept_normalizer import (
    FieldMapEntry,
    FieldMetaMapping,
    number_from,
    to_field_concept,
)


def _title_name(value: Any) -> str:
    return str(value).strip().title()


def _clean_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


_UK_MAPPING = FieldMetaMapping(
    {
        "name": FieldMapEntry("field_name", _title_name),
        "operator": FieldMapEntry("operator", _clean_text),
        "region": FieldMapEntry("region"),
        "water_depth_m": FieldMapEntry("water_depth_m", number_from),
        "data_source": FieldMapEntry("source"),
    }
)


def ukcs_field_to_concept(field_meta: Dict[str, Any]):
    """Build a sparse UK ``FieldConcept`` from approved UKCS metadata."""
    meta = dict(field_meta)
    if "field_name" not in meta and "field" in meta:
        meta["field_name"] = meta["field"]
    meta["region"] = "uk"  # basin priors key on "uk", not production region "ukcs"
    meta.setdefault("source", "NSTA")
    return to_field_concept(meta, _UK_MAPPING)


def uk_field_meta_mapping() -> FieldMetaMapping:
    """Return the UKCS sparse FieldConcept mapping."""
    return _UK_MAPPING


def build_uk_field_concept(field_meta: Dict[str, Any]):
    """Alias for the #717 reference-chain terminology."""
    return ukcs_field_to_concept(field_meta)


def _link(name: Any, record: Dict[str, Any], what: str) -> None:
    from worldenergydata.ukcs.field_metadata import normalize_field_name

    linked = record.get("field_name")
    # Absent links must not compare equal (#1164): "" == "" is not a match.
    if not isinstance(linked, str) or not linked.strip():
        raise ValueError(f"{what} has no field name to link")
    if normalize_field_name(name) != normalize_field_name(linked):
        raise ValueError(f"{what} is for field {linked!r}, not {name!r}")


def ukcs_field_to_concept_with_metadata(
    field_meta: Dict[str, Any],
    fields_metadata: Optional[Dict[str, Any]],
    *,
    wells_depth: Optional[Dict[str, Any]] = None,
):
    """Build the UK ``FieldConcept`` with fields- and wells-theme metadata.

    ``fields_metadata`` is the record returned by
    :func:`worldenergydata.ukcs.field_metadata.read_fields_theme_metadata`;
    only its operator enters the concept. ``wells_depth`` is the record from
    :func:`worldenergydata.ukcs.field_metadata.read_wells_theme_water_depth`;
    its median depth is used only when ``field_meta`` has no finite water depth.
    Either may be ``None``; anything else that is not a ``dict`` raises
    ``TypeError``. A record for another field (trimmed, case-folded) raises
    ``ValueError``, as does a wells depth that is not ``None`` or a finite real
    number >= 0 in metres (bool, NumPy bool, NaN, text, complex, dates,
    ``datetime.timedelta``, ``np.timedelta64`` and masked values are refused;
    NumPy integers and floats are accepted).
    """
    for label, record in (
        ("fields_metadata", fields_metadata),
        ("wells_depth", wells_depth),
    ):
        if record is not None and not isinstance(record, dict):
            raise TypeError(f"{label} must be a record (dict) or None")
    meta = dict(field_meta)
    name = meta.get("field_name", meta.get("field"))
    if not isinstance(name, str) or not name.strip():
        raise ValueError("field_meta needs a non-blank field name to link metadata")
    if fields_metadata is not None:
        _link(name, fields_metadata, "fields-theme metadata")
        if fields_metadata.get("operator") is not None:
            meta["operator"] = fields_metadata["operator"]
    if wells_depth is not None:
        _link(name, wells_depth, "wells-theme depth")
        depth = number_from(meta.get("water_depth_m"))
        well_depth = wells_depth.get("water_depth_m")
        well_value = None
        if well_depth is not None:
            # np.timedelta64 subclasses np.signedinteger, so numbers.Real
            # accepts it and float() returns its raw count; refuse it with
            # bool. An int too large for a float (10**400) is refused too.
            if not isinstance(
                well_depth, (bool, np.bool_, np.timedelta64)
            ) and isinstance(well_depth, Real):
                try:
                    well_value = float(well_depth)
                except OverflowError:
                    well_value = None
            if well_value is None or not math.isfinite(well_value) or well_value < 0:
                raise ValueError(
                    f"wells_depth water_depth_m must be finite metres >= 0, "
                    f"not {well_depth!r}"
                )
        if depth is None or not math.isfinite(depth):
            meta["water_depth_m"] = well_value
    return ukcs_field_to_concept(meta)
