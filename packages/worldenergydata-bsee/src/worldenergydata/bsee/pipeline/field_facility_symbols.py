"""Inline SVG symbols for the structure types on the facility drill-down level.

Families group BSEE's published Structure Type Code values ("Field Values for
Platform Structures", https://www.data.bsee.gov/Main/HtmlPage.aspx?page=platformStructuresFields).
The symbols are schematic display aids. They carry no dimensions, geometry or
design particulars of any facility.
"""

from __future__ import annotations

from typing import Any

STRUCTURE_FAMILIES: dict[str, str] = {
    "CAIS": "fixed",
    "CT": "fixed",
    "FIXED": "fixed",
    "WP": "fixed",
    "FPSO": "floating",
    "MOPU": "floating",
    "MTLP": "floating",
    "SEMI": "floating",
    "SPAR": "floating",
    "TLP": "floating",
    "SSANC": "subsea",
    "SSMNF": "subsea",
    "SSTMP": "subsea",
    "UCOMP": "subsea",
}

_LABELS = {
    "fixed": "Bottom-founded structure",
    "floating": "Floating structure",
    "subsea": "Subsea structure",
    "unmapped": "Structure type not in the published code list",
}

_DRAWINGS = {
    "fixed": '<path d="M2 21H22M8 21L10 7M16 21L14 7M7 7H17M9 14H15"/>',
    "floating": '<path d="M2 12H22M5 12L7 16H17L19 12M9 12V6H15V12"/>',
    "subsea": '<path d="M2 21H22M7 21V15H17V21M12 15V11"/>',
    "unmapped": '<circle cx="12" cy="12" r="9" stroke-dasharray="3 2"/>',
}


def structure_family(structure_type: Any) -> str:
    """Return ``fixed``, ``floating``, ``subsea`` or ``unmapped``.

    Accepted domain: a text cell holding one published code; surrounding space
    and letter case are ignored. Every other value (missing, NaN, ``pd.NA``,
    masked, booleans, numbers, dates, durations or text that is not one of the
    published codes) is not classified and returns ``unmapped``.
    """
    if not isinstance(structure_type, str):
        return "unmapped"
    return STRUCTURE_FAMILIES.get(structure_type.strip().upper(), "unmapped")


def structure_symbol(structure_type: Any) -> str:
    """Return a 24 px inline SVG for the family of ``structure_type``."""
    family = structure_family(structure_type)
    label = _LABELS[family]
    return (
        f'<svg class="facility-symbol" data-family="{family}" role="img" '
        f'aria-label="{label}" width="24" height="24" viewBox="0 0 24 24" '
        'fill="none" stroke="currentColor" stroke-width="1.5">'
        f"<title>{label}</title>{_DRAWINGS[family]}</svg>"
    )
