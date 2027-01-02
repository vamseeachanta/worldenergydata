"""BSEE investigated incidents and facility exposure by development type (issue 2660).

Join: an incident's area and block (``mv_acc_investigations.txt``) is matched to the BSEE
platform structures standing on that block on the incident date (``mv_platstruc_structures.txt``:
installed on or before the date, not removed before it). Each structure type code is read as a
``ConceptType`` and then as a dry or wet tree with the crosswalk of issue 776
(``recommendation._DRY_TREE``). An incident is typed only when every standing structure on its
block gives the same tree type.

Labels: ``dry``, ``wet``, ``other`` (structures stand there but their type, such as a mobile
production unit, is outside the crosswalk) and ``unknown`` (no block, no date, no structure
standing on the block, or standing structures of different tree types). Unknowns stay unknown.

Limits: the join is at block level. An incident on a drilling rig or vessel working on a block
with a platform takes the platform's type; a subsea development with no platform on the block is
``unknown``. The incident file holds investigated incidents only, not all reported incidents.
No rate or comparison between types is made here.
"""

from __future__ import annotations

import re
from datetime import date, datetime

import pandas as pd

from worldenergydata.common.validation import validate_date_format
from worldenergydata.field_development.enums import ConceptType
from worldenergydata.field_development.recommendation import _DRY_TREE

TREE_TYPES = ("dry", "wet", "other", "unknown")

# BSEE STRUC_TYPE_CODE -> issue 776 concept. Caissons and well protectors are bottom-founded
# fixed structures; MOPU (mobile production unit) has no concept and stays ``other``.
STRUCTURE_CONCEPT = {
    "FIXED": ConceptType.FIXED_JACKET,
    "CAIS": ConceptType.FIXED_JACKET,
    "WP": ConceptType.FIXED_JACKET,
    "CT": ConceptType.COMPLIANT_TOWER,
    "TLP": ConceptType.TLP,
    "MTLP": ConceptType.TLP,
    "SPAR": ConceptType.SPAR,
    "SEMI": ConceptType.SEMISUB_FPS,
    "FPSO": ConceptType.FPSO,
}

# BSEE platform field dictionary, including codes outside the tree crosswalk.
_STRUCTURE_CODES = set(STRUCTURE_CONCEPT) | {"MOPU", "SSANC", "SSMNF", "SSTMP", "UCOMP"}
# The field dictionary gives 01-JAN-1947 as the earliest install and removal date, but the
# published file holds an earlier install (WC 45 A, FIXED, 1/1/1942, removed 8/5/2013), so
# only the cutoff is held to 1947; row dates may be earlier.
_FIRST_INSTALL = date(1947, 1, 1)

_INCIDENT_COLUMNS = ("DATE_OCCURRED", "AREA_BLOCK")
_STRUCTURE_COLUMNS = (
    "AREA_CODE",
    "BLOCK_NUMBER",
    "STRUC_TYPE_CODE",
    "INSTALL_DATE",
    "REMOVAL_DATE",
)
_BLOCK = re.compile(r"^([A-Z]{2})[\s-]*(A(?=[\s-]*\d))?[\s-]*(\d{1,4})[A-Z]?$")


def _text(value) -> str:
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ""
    return " ".join(str(value).upper().split())


def block_key(area_block) -> str:
    """``"HI A474"`` -> ``"HI A474"``, ``"SS 069"`` -> ``"SS 69"``; ``""`` if not a block.

    The ``A`` of an east or south addition is kept, because ``HI A474`` and ``HI 474`` are
    different blocks. A trailing platform letter (``"EI 128A"``) is dropped.
    """
    m = _BLOCK.match(_text(area_block))
    if not m:
        return ""
    area, addition, number = m.groups()
    return f"{area} {addition or ''}{int(number)}"


def tree_type_of(structure_type_code) -> str:
    """``dry``/``wet`` through issue 776's crosswalk; ``other`` for a code outside it."""
    concept = STRUCTURE_CONCEPT.get(_text(structure_type_code))
    if concept is None:
        return "other"
    return "dry" if concept in _DRY_TREE else "wet"


def _require(frame: pd.DataFrame, columns, name: str) -> None:
    missing = [c for c in columns if c not in frame.columns]
    if missing:
        raise ValueError(f"{name} lacks column(s): {', '.join(missing)}")


def _dates(series: pd.Series) -> pd.Series:
    # Installation and removal are inclusive calendar dates, even for timed incidents.
    return pd.to_datetime(series, errors="coerce", format="mixed").dt.normalize()


def type_incidents(incidents: pd.DataFrame, structures: pd.DataFrame) -> pd.DataFrame:
    """Return ``incidents`` with ``block_key``, ``tree_type``, ``basis`` and ``n_structures``.

    ``basis`` names why the label was given: ``structures`` (typed), ``mixed``, ``no_structure``,
    ``no_block`` or ``no_date``. A structure with no install date is not counted as standing.
    """
    _require(incidents, _INCIDENT_COLUMNS, "incidents")
    _require(structures, _STRUCTURE_COLUMNS, "structures")
    st = pd.DataFrame(
        {
            "key": [
                block_key(f"{_text(a)} {_text(b)}")
                for a, b in zip(structures["AREA_CODE"], structures["BLOCK_NUMBER"])
            ],
            "tree": [tree_type_of(c) for c in structures["STRUC_TYPE_CODE"]],
            "start": _dates(structures["INSTALL_DATE"]),
            "end": _dates(structures["REMOVAL_DATE"]),
        }
    )
    by_block = {k: g for k, g in st[st["key"] != ""].groupby("key")}

    out = incidents.copy()
    keys = [block_key(v) for v in incidents["AREA_BLOCK"]]
    dates = _dates(incidents["DATE_OCCURRED"])
    labels, bases, counts = [], [], []
    for key, day in zip(keys, dates):
        if not key:
            labels.append("unknown"), bases.append("no_block"), counts.append(0)
            continue
        if pd.isna(day):
            labels.append("unknown"), bases.append("no_date"), counts.append(0)
            continue
        g = by_block.get(key)
        standing = (
            g[(g["start"] <= day) & (g["end"].isna() | (g["end"] >= day))]
            if g is not None
            else st.iloc[0:0]
        )
        kinds = set(standing["tree"])
        counts.append(int(len(standing)))
        if not kinds:
            labels.append("unknown"), bases.append("no_structure")
        elif len(kinds) > 1:
            labels.append("unknown"), bases.append("mixed")
        else:
            labels.append(kinds.pop()), bases.append("structures")
    out["block_key"] = keys
    out["tree_type"] = labels
    out["basis"] = bases
    out["n_structures"] = counts
    return out


def coverage_by_year(typed: pd.DataFrame) -> pd.DataFrame:
    """Counts by year and tree type, with the combined dry and wet share.

    Rows with no usable date are reported under year ``"unknown"``. ``typed_share`` is the
    share labelled ``dry`` or ``wet`` (the typed share the issue asks for).
    """
    years = _dates(typed["DATE_OCCURRED"]).dt.year
    year = years.map(lambda y: "unknown" if pd.isna(y) else str(int(y)))
    table = (
        pd.crosstab(year, typed["tree_type"])
        .reindex(columns=list(TREE_TYPES), fill_value=0)
        .astype(int)
    )
    table.index.name = "year"
    total = table.sum(axis=1)
    table["incidents"] = total
    table["typed_share"] = ((table["dry"] + table["wet"]) / total).round(4)
    return table.reset_index()


def facility_years_by_type(structures: pd.DataFrame, through: str) -> pd.DataFrame:
    """Sum standing days from January 1 through the supplied date, inclusive.

    Supply one row per structure with a BSEE STRUC_TYPE_CODE and text
    INSTALL_DATE and REMOVAL_DATE. All dates are M/D/YYYY text no later than
    today; through must also be on or after 1/1/1947, while install and
    removal dates may be earlier (the file holds a 1942 install). Preserve
    blank fields as empty strings.
    Blank installation dates count only toward missing_install across the
    input. Blank removals assume the structure stands through the cutoff.

    Each facility-year uses the full calendar year's length, even for a
    partial year. The ISO through date identifies the cutoff in each row.
    Exposure measures standing structures, including idle ones.
    """
    columns = ["STRUC_TYPE_CODE", "INSTALL_DATE", "REMOVAL_DATE"]
    if not isinstance(structures, pd.DataFrame) or not structures.columns.is_unique:
        raise ValueError("structures must be a DataFrame with unique columns")
    _require(structures, columns, "structures")
    fmt = "%m/%d/%Y"
    if not isinstance(through, str) or not validate_date_format(through, fmt)[0]:
        raise ValueError("through must be an M/D/YYYY date")
    cutoff = datetime.strptime(through, fmt).date()
    today = date.today()
    if not _FIRST_INSTALL <= cutoff <= today:
        raise ValueError("through outside the BSEE date range")
    first = date(cutoff.year, 1, 1)
    year_days = (date(cutoff.year, 12, 31) - first).days + 1
    days = dict.fromkeys(("dry", "wet", "other"), 0)
    missing = dict.fromkeys(days, 0)
    rows = structures[columns].itertuples(index=False, name=None)
    for code, install, removal in rows:
        if not isinstance(code, str) or code.strip().upper() not in _STRUCTURE_CODES:
            raise ValueError("invalid STRUC_TYPE_CODE")
        kind = tree_type_of(code)
        dates = []
        for column, value in zip(columns[1:], (install, removal)):
            if not isinstance(value, str):
                raise ValueError(f"{column} must be text")
            if not value.strip():
                dates.append(None)
                continue
            try:
                day = datetime.strptime(value.strip(), fmt).date()
            except ValueError as exc:
                raise ValueError(f"invalid {column}") from exc
            if day > today:
                raise ValueError(f"{column} is after today")
            dates.append(day)
        start, end = dates
        if start is None:
            missing[kind] += 1
            continue
        if end is not None and end < start:
            raise ValueError("REMOVAL_DATE precedes INSTALL_DATE")
        overlap = min(end or cutoff, cutoff) - max(start, first)
        days[kind] += max(0, overlap.days + 1)

    return pd.DataFrame(
        {
            "year": cutoff.year,
            "through": cutoff.isoformat(),
            "tree_type": list(days),
            "facility_days": list(days.values()),
            "facility_years": [n / year_days for n in days.values()],
            "missing_install": list(missing.values()),
        }
    )
