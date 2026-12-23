"""UKCS field-metadata -> FieldConcept normalizer (#717).

The current UK NSTA production slice has sparse metadata. The mapping therefore
populates only fields that are defensible from the approved fixture/source path:
name, UK basin-region key, optional water depth, and source label. The concept
screening output is a wiring proof, not a published UK field recommendation.

#795 adds the operator from the NSTA fields theme
(:mod:`worldenergydata.ukcs.field_metadata`). Field status and the raw dates
stay in that metadata record, outside ``FieldConcept``.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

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


def ukcs_field_to_concept_with_metadata(
    field_meta: Dict[str, Any], fields_metadata: Dict[str, Any]
):
    """Build the UK ``FieldConcept`` with the operator from fields-theme metadata.

    ``fields_metadata`` is the record returned by
    :func:`worldenergydata.ukcs.field_metadata.read_fields_theme_metadata`.
    It must name the same field (trimmed, case-folded); otherwise
    ``ValueError``. Only the operator enters the concept.
    """
    from worldenergydata.ukcs.field_metadata import normalize_field_name

    meta = dict(field_meta)
    name = meta.get("field_name", meta.get("field"))
    linked = fields_metadata.get("field_name")
    # Absent links must not compare equal (#1164): "" == "" is not a match.
    if not isinstance(name, str) or not name.strip():
        raise ValueError("field_meta needs a non-blank field name to link metadata")
    if not isinstance(linked, str) or not linked.strip():
        raise ValueError("fields-theme metadata has no field name to link")
    if normalize_field_name(name) != normalize_field_name(
        str(fields_metadata.get("field_name", ""))
    ):
        raise ValueError(
            f"fields-theme metadata is for field {fields_metadata.get('field_name')!r}, "
            f"not {name!r}"
        )
    if fields_metadata.get("operator") is not None:
        meta["operator"] = fields_metadata["operator"]
    return ukcs_field_to_concept(meta)
