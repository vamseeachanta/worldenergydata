"""Cited draft, displacement and water-depth rating for named floating rigs.

One row per value: hull, field, value, the value as the owner printed it, the
source address, the SHA-256 of the document read, the date it was read and the
section of the sheet. The rows come from the owner specification sheets whose
extractions are committed under ``_data/raw/spec_pdfs/<owner>/``
(``extracted_specs.yaml`` with its ``manifest.yaml``). Nothing is estimated:
a field the sheet does not state has no row.

Fields
------
``operating_draft_m``
    Only where the sheet labels the draft as the operating draft. A draft that
    the extraction marks as a load-line draft is not an operating draft.
``draft_condition_not_stated_m``
    A draft whose loading condition the sheet does not state. Kept so the gap is
    visible; it is not to be used as an operating draft.
``displacement_t``
    As stated on the sheet. Most sheets do not state the loading condition;
    where one does (for example a drilling condition), ``NOTE`` gives it.
``water_depth_rating_ft``
    The rated water depth. Qualifiers printed next to it (designed against
    outfitted, moored against DP) are kept in ``NOTE``.

Where two sources give different values for one hull and field, both rows are
kept and ``USED`` marks the one a consumer should take (rule in ``_choose``).
The tensioner capacity of the riser interface is not on these sheets; see
``docs/data/floating-rig-cited-specs.md``.

    from worldenergydata.vessel_fleet import cited_specs
    table = cited_specs.build()
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import yaml

from .rig_hulls import rig_key

_DATA = Path(__file__).resolve().parent / "_data"
SPEC_ROOT = _DATA / "raw" / "spec_pdfs"
CURATED = _DATA / "curated"
OUTPUT = CURATED / "floating_rig_cited_specs.csv"

FLOATING = ("drillship", "semi_submersible")
FIELDS = (
    "operating_draft_m",
    "draft_condition_not_stated_m",
    "displacement_t",
    "water_depth_rating_ft",
)
COLUMNS = [
    "HULL_NAME",
    "SHEET_NAME",
    "RIG_TYPE",
    "IMO_NUMBER",
    "FIELD",
    "VALUE",
    "UNIT",
    "VALUE_AS_PRINTED",
    "UNIT_AS_PRINTED",
    "CONVERSION",
    "SOURCE_OWNER",
    "SOURCE_URL",
    "SOURCE_SHA256",
    "DATE_READ",
    "LOCATOR",
    "EXTRACTION",
    "USED",
    "NOTE",
]
FT_TO_M = 0.3048

# Section of the sheet each owner's extraction reads, from the extraction headers.
_LOCATOR = {
    "transocean": "RigSpecs sheet, 'Ratings & Dimensions' section",
    "noble": "Rig summary sheet, 'Ratings & Dimensions' section",
    "valaris": "Rig specification sheet, sidebar 'Ratings & Dimensions'",
    "seadrill": "Rig specification sheet, 'Ratings & Dimensions' section",
    "stena": "Technical specification sheet, 'Ratings & Dimensions' section",
    "saipem": "Rig specification sheet, main particulars",
    "vantage": "Short specification sheet, hull particulars table",
    "cosl": "Technical brief, main particulars table",
    "odfjell": "Per-rig web page, technical specification list",
}
# Draft in metres: printed on the sheet, or converted from feet by the extraction.
_METRIC_DRAFT = {
    "transocean": "printed metric equivalent",
    "stena": "printed metric (metric-first sheet)",
}


def _comments(text: str) -> dict[tuple[str, str], str]:
    """Inline ``# ...`` comments per (vessel, key); YAML loading drops them."""
    out: dict[tuple[str, str], str] = {}
    vessel = ""
    for line in text.splitlines():
        head = re.match(r"^  (\S[^:]*):\s*$", line)
        if head:
            vessel = head.group(1).strip().strip("'\"")
            continue
        item = re.match(r"^\s{6}([A-Z_]+):\s*[^#]*#\s*(.+)$", line)
        if item and vessel:
            out[(vessel, item.group(1))] = item.group(2).strip()
    return out


def _source(owner: str, entry: dict, manifest: dict) -> tuple[str, str, str]:
    """(url, sha256, date read) for one vessel entry."""
    files = manifest.get("files") or {}
    pdf = entry.get("pdf")
    record = files.get(pdf, {}) if pdf else {}
    url = record.get("url") or entry.get("url") or ""
    sha = record.get("sha256", "")
    read = str(entry.get("retrieved") or manifest.get("retrieved") or "")
    return url, sha, read


def _rows_for(
    owner: str, name: str, entry: dict, base: dict, notes: dict
) -> list[dict]:
    specs = entry.get("specs") or {}
    rows: list[dict] = []

    def add(field, value, unit, printed, printed_unit, conversion, note=""):
        rows.append(
            {
                **base,
                "FIELD": field,
                "VALUE": value,
                "UNIT": unit,
                "VALUE_AS_PRINTED": printed,
                "UNIT_AS_PRINTED": printed_unit,
                "CONVERSION": conversion,
                "NOTE": note,
            }
        )

    load_line = "RAW_DRAFT_LOAD_LINE_FT" in specs
    operating_ft = specs.get("RAW_DRAFT_OPERATING_FT")
    draft_m = specs.get("DRAFT_M")
    draft_note = notes.get((name, "DRAFT_M"), "")
    if (
        operating_ft is None
        and draft_m is not None
        and "operating" in draft_note.lower()
    ):
        # Manual transcriptions label the operating draft in the inline comment.
        add(
            "operating_draft_m",
            float(draft_m),
            "m",
            draft_m,
            "m",
            _METRIC_DRAFT.get(owner, "as extracted"),
            draft_note,
        )
    elif operating_ft is not None and not load_line:
        metric = _METRIC_DRAFT.get(owner)
        note = notes.get((name, "RAW_DRAFT_OPERATING_FT"), "")
        if (
            draft_m is not None
            and abs(float(draft_m) - float(operating_ft) * FT_TO_M) <= 0.1
        ):
            add(
                "operating_draft_m",
                float(draft_m),
                "m",
                operating_ft,
                "ft",
                metric or "converted from feet by the extraction (1 decimal)",
                note,
            )
        else:
            add(
                "operating_draft_m",
                round(float(operating_ft) * FT_TO_M, 2),
                "m",
                operating_ft,
                "ft",
                "converted from feet here (x 0.3048)",
                note,
            )
            if draft_m is not None and metric:
                # The same sheet prints a metric figure that does not match its feet figure.
                add(
                    "operating_draft_m",
                    float(draft_m),
                    "m",
                    draft_m,
                    "m",
                    metric,
                    f"Same sheet prints {operating_ft} ft = {float(operating_ft) * FT_TO_M:.2f} m.",
                )
    elif draft_m is not None:
        note = (
            "Load-line draft, not an operating draft."
            if load_line
            else ("The sheet does not state the loading condition of this draft.")
        )
        add(
            "draft_condition_not_stated_m",
            float(draft_m),
            "m",
            draft_m,
            "m",
            _METRIC_DRAFT.get(owner, "as extracted"),
            "; ".join(filter(None, [note, draft_note])),
        )
    if specs.get("DISPLACEMENT_TONNES") is not None:
        note = notes.get((name, "DISPLACEMENT_TONNES"), "")
        add(
            "displacement_t",
            float(specs["DISPLACEMENT_TONNES"]),
            "t",
            specs["DISPLACEMENT_TONNES"],
            "t",
            "as extracted",
            note or "Loading condition not stated on the sheet.",
        )
    if specs.get("WATER_DEPTH_RATING_FT") is not None:
        note = notes.get((name, "WATER_DEPTH_RATING_FT"), "")
        metres = re.search(r"([\d][\d,.]*)\s*m\b", note)
        if metres or owner == "odfjell":
            add(
                "water_depth_rating_ft",
                float(specs["WATER_DEPTH_RATING_FT"]),
                "ft",
                metres.group(1) if metres else "",
                "m",
                "converted from metres by the extraction",
                note
                or "The page states metres; the metre figure was not kept by the extraction.",
            )
        else:
            add(
                "water_depth_rating_ft",
                float(specs["WATER_DEPTH_RATING_FT"]),
                "ft",
                specs["WATER_DEPTH_RATING_FT"],
                "ft",
                "as printed",
                note,
            )
            outfitted = re.search(r"([\d][\d,]*)\s*ft outfitted", note)
            if outfitted:
                # The sheet prints a designed and an outfitted rating; both are kept.
                add(
                    "water_depth_rating_ft",
                    float(outfitted.group(1).replace(",", "")),
                    "ft",
                    outfitted.group(1),
                    "ft",
                    "as printed",
                    "outfitted rating (rig as equipped)",
                )
    return rows


def _choose(table: pd.DataFrame) -> pd.Series:
    """Mark at most one row per hull and field as used.

    1. All rows agree: the first is used.
    2. One sheet prints a feet and a metric operating draft that differ by
       0.15 m or less (the metric figure rounded to the metre): the sheet's own
       metric figure is used, so no conversion made here enters the study.
       If one sheet prints a designed and an outfitted water-depth rating,
       the outfitted rating (the rig as equipped) is used.
    3. Different sheets disagree: the most recently read sheet is used; on a
       tie, the sheet of the owner named in ``rig_hulls.csv``.
    4. Otherwise none is used and the hull is left blank for that field.
    """
    used = pd.Series(False, index=table.index)
    for _, group in table.groupby(["HULL_NAME", "FIELD"], sort=False):
        values = group["VALUE"].astype(float)
        if values.nunique() == 1:
            used[group.index[0]] = True
            continue
        if group["SOURCE_URL"].nunique() == 1:
            outfitted = group[group["NOTE"].str.startswith("outfitted")]
            if len(outfitted) == 1:
                used[outfitted.index[0]] = True
            elif values.max() - values.min() <= 0.15:
                printed_metric = group[group["UNIT_AS_PRINTED"] == "m"]
                if len(printed_metric) == 1:
                    used[printed_metric.index[0]] = True
            continue
        latest = group[group["DATE_READ"] == group["DATE_READ"].max()]
        if latest["VALUE"].nunique() == 1:
            used[latest.index[0]] = True
            continue
        owned = latest[latest["OWNER_MATCH"]]
        if len(owned) and owned["VALUE"].nunique() == 1:
            used[owned.index[0]] = True
    return used


def build(spec_root: Path = SPEC_ROOT, curated: Path = CURATED) -> pd.DataFrame:
    """Build the cited table from the committed extractions."""
    hulls = pd.read_csv(curated / "rig_hulls.csv", dtype=str, keep_default_na=False)
    by_key = {
        rig_key(h): row for h, row in zip(hulls["HULL_NAME"], hulls.to_dict("records"))
    }
    # A sheet may use a former name; the sourced name links resolve it to its hull.
    links_file = curated / "rig_name_links.csv"
    if links_file.exists():
        links = pd.read_csv(links_file, dtype=str, keep_default_na=False)
        for rig_name, hull_name in zip(links["RIG_NAME"], links["HULL_NAME"]):
            if hull_name and rig_key(hull_name) in by_key:
                by_key.setdefault(rig_key(rig_name), by_key[rig_key(hull_name)])
    rows: list[dict] = []
    for spec_file in sorted(spec_root.glob("*/extracted_specs.yaml")):
        owner = spec_file.parent.name
        text = spec_file.read_text(encoding="utf-8")
        specs = yaml.safe_load(text) or {}
        manifest_file = spec_file.with_name("manifest.yaml")
        manifest = (
            yaml.safe_load(manifest_file.read_text(encoding="utf-8"))
            if manifest_file.exists()
            else {}
        )
        manifest = manifest or {}
        if not manifest.get("retrieved"):
            manifest["retrieved"] = specs.get("retrieved")
        notes = _comments(text)
        for name, entry in (specs.get("vessels") or {}).items():
            if entry.get("rig_type") not in FLOATING:
                continue
            url, sha, read = _source(owner, entry, manifest)
            hull = by_key.get(rig_key(name), {})
            base = {
                "HULL_NAME": hull.get("HULL_NAME", name),
                "SHEET_NAME": name,
                "RIG_TYPE": entry["rig_type"],
                "IMO_NUMBER": hull.get("IMO_NUMBER", ""),
                "SOURCE_OWNER": owner,
                "SOURCE_URL": url,
                "SOURCE_SHA256": sha,
                "DATE_READ": read,
                "LOCATOR": _LOCATOR.get(owner, "specification sheet"),
                "EXTRACTION": entry.get("extraction", ""),
                "OWNER_MATCH": rig_key(hull.get("OWNER", "")).startswith(
                    rig_key(owner)[:5]
                ),
            }
            rows.extend(_rows_for(owner, name, entry, base, notes))
    table = pd.DataFrame(rows)
    table["USED"] = _choose(table)
    order = {field: i for i, field in enumerate(FIELDS)}
    table = table.assign(_f=table["FIELD"].map(order)).sort_values(
        ["HULL_NAME", "_f", "SOURCE_OWNER"], kind="stable"
    )
    return table[COLUMNS].reset_index(drop=True)


def validate(table: pd.DataFrame) -> None:
    """Raise ``ValueError`` when a row lacks its citation or a field is unknown."""
    if not set(table["FIELD"]) <= set(FIELDS):
        raise ValueError("Unknown field")
    for column in ("SOURCE_URL", "DATE_READ", "LOCATOR"):
        if (table[column].astype(str).str.strip() == "").any():
            raise ValueError(f"Row without {column}")
    if not table["SOURCE_URL"].str.startswith("https://").all():
        raise ValueError("Source address must be https")
    pd.to_datetime(table["DATE_READ"], format="%Y-%m-%d")
    used = table[table["USED"]].groupby(["HULL_NAME", "FIELD"]).size()
    if (used > 1).any():
        raise ValueError("More than one value used for one hull and field")


def load() -> pd.DataFrame:
    """Read the committed table."""
    table = pd.read_csv(
        OUTPUT, dtype={"IMO_NUMBER": str, "SOURCE_SHA256": str}, keep_default_na=False
    )
    table["USED"] = table["USED"].astype(str).str.lower() == "true"
    return table


def used_values(table: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per hull, one column per field, from the rows marked used."""
    table = load() if table is None else table
    chosen = table[table["USED"]]
    return chosen.pivot(
        index="HULL_NAME", columns="FIELD", values="VALUE"
    ).reset_index()
