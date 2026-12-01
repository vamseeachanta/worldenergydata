"""BSEE structure type codes, as used in the live Platform Structures file.

``STRUC_TYPE_CODE`` in ``mv_platstruc_structures.txt`` takes ten values. The
counts below were measured on the file published 2026-11-29 (7,091 rows):
FIXED 3,796; CAIS 2,584; WP 642; SEMI 21; SPAR 19; TLP 14; MTLP 5; MOPU 5;
CT 3; FPSO 2. BSEE publishes no value list for the column, so the labels
follow BOEM report usage. The three CT rows are compliant towers, not
caissons; caissons are CAIS.

``host_type`` is the matching value of the field architecture taxonomy.
"""

from __future__ import annotations

BSEE_STRUCTURE_TYPES: dict[str, dict[str, str]] = {
    "FIXED": {"label": "Fixed Platform", "host_type": "fixed_jacket"},
    "CAIS": {"label": "Caisson", "host_type": "minimal_structure"},
    "WP": {"label": "Well Protector", "host_type": "minimal_structure"},
    "CT": {"label": "Compliant Tower", "host_type": "compliant_tower"},
    "TLP": {"label": "Tension Leg Platform", "host_type": "tlp"},
    "MTLP": {"label": "Mini Tension Leg Platform", "host_type": "tlp"},
    "SPAR": {"label": "Spar", "host_type": "spar"},
    "SEMI": {"label": "Semisubmersible", "host_type": "semisub_fps"},
    "FPSO": {"label": "FPSO", "host_type": "fpso"},
    "MOPU": {"label": "Mobile Offshore Production Unit", "host_type": "jackup_mopu"},
}

# Code to plain label, for the dataclass models.
STRUCTURE_TYPE_LABELS: dict[str, str] = {
    code: entry["label"] for code, entry in BSEE_STRUCTURE_TYPES.items()
}

# Structure types that can receive and process production for a field.
HOST_CODES = frozenset({"FIXED", "CT", "TLP", "MTLP", "SPAR", "SEMI", "FPSO", "MOPU"})


def structure_type_label(code: str | None) -> str:
    """Return the plain label for a ``STRUC_TYPE_CODE`` (``Unknown`` if not listed)."""
    return STRUCTURE_TYPE_LABELS.get((code or "").strip().upper(), "Unknown")


def host_type(code: str | None) -> str:
    """Return the taxonomy host type for a ``STRUC_TYPE_CODE`` (``unknown`` if not listed)."""
    entry = BSEE_STRUCTURE_TYPES.get((code or "").strip().upper())
    return entry["host_type"] if entry else "unknown"
