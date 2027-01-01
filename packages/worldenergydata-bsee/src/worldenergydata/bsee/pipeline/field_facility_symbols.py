"""Inline SVG symbols for the structure types on the facility drill-down level.

Families group BSEE's published Structure Type Code values ("Field Values for
Platform Structures", https://www.data.bsee.gov/Main/HtmlPage.aspx?page=platformStructuresFields).
MOPU ("Mobile Production Unit") has its own family: BSEE's decommissioning
study, TAP 738 (ICF, 2015), section 3.4, p. 3-5, describes the common MOPU as a
jack-up whose legs stand on the seabed, though floating units are sometimes
called MOPUs too. The symbols are schematic display aids. They carry no dimensions, geometry or
design particulars of any facility.
"""

from __future__ import annotations

from typing import Any

STRUCTURE_FAMILIES: dict[str, str] = {
    "CAIS": "fixed",
    "CT": "fixed",
    "FIXED": "fixed",
    "WP": "fixed",
    "MOPU": "mobile",
    "FPSO": "floating",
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
    "mobile": "Mobile production unit (jack-up or floating)",
    "subsea": "Subsea structure",
    "unmapped": "Structure type not in the published code list",
}

_DRAWINGS = {
    "fixed": '<path d="M2 21H22M8 21L10 7M16 21L14 7M7 7H17M9 14H15"/>',
    "floating": '<path d="M2 12H22M5 12L7 16H17L19 12M9 12V6H15V12"/>',
    "mobile": '<path d="M2 21H22M6 21V3M18 21V3M4 9H20V13H4Z"/>',
    "subsea": '<path d="M2 21H22M7 21V15H17V21M12 15V11"/>',
    "unmapped": '<circle cx="12" cy="12" r="9" stroke-dasharray="3 2"/>',
}


PLATFORM_STRUCTURE = "platform_structure"


def structure_family(structure_type: Any, asset_type: Any = PLATFORM_STRUCTURE) -> str:
    """Return ``fixed``, ``floating``, ``mobile``, ``subsea`` or ``unmapped``.

    Accepted domain: ``structure_type`` is an ASCII text cell holding one
    published code (surrounding space and letter case are ignored), and
    ``asset_type`` is the text ``platform_structure``, the only row kind whose
    ``structure_type`` holds a Structure Type Code (FMP measurement and
    commingling rows put other BSEE codes in that column). Anything else for
    either input (missing, NaN, ``pd.NA``, masked, booleans, numbers, dates,
    durations, complex values, non-ASCII or other text) is refused: the row is
    not classified and ``unmapped`` is returned. ``isinstance(value, str)`` is
    the gate, so ``np.timedelta64`` and ``np.bool_`` never pass it.
    """
    if not isinstance(asset_type, str) or asset_type != PLATFORM_STRUCTURE:
        return "unmapped"
    if not isinstance(structure_type, str) or not structure_type.isascii():
        return "unmapped"
    return STRUCTURE_FAMILIES.get(structure_type.strip().upper(), "unmapped")


def structure_symbol(structure_type: Any, asset_type: Any = PLATFORM_STRUCTURE) -> str:
    """Return a 24 px inline SVG for the family of ``structure_type``."""
    family = structure_family(structure_type, asset_type)
    label = _LABELS[family]
    return (
        f'<svg class="facility-symbol" data-family="{family}" role="img" '
        f'aria-label="{label}" width="24" height="24" viewBox="0 0 24 24" '
        'fill="none" stroke="currentColor" stroke-width="1.5">'
        f"<title>{label}</title>{_DRAWINGS[family]}</svg>"
    )
