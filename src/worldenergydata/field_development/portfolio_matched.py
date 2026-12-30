# ABOUTME: Build the BSEE-matched FDP portfolio — engine recommendation vs as-built.
# ABOUTME: Issue #567 — correct satellite labels and score blind recommendations.
"""
worldenergydata.field_development.portfolio_matched
===================================================

Assembles the **BSEE-matched** field portfolio: the SubseaIQ fields that
crosswalk to a real BSEE block (``subseaiq_bsee_block_crosswalk.csv``, the rows
flagged ``matched``). As in calibration, the host registry only corrects the
as-built label for geographically matched satellites. The engine ranks concepts
using available water depth, fluid and region. Observed host relationships
would reveal the outcome if used to infer distance or spare capacity.

The top-1 match rate reported by ``scripts/field_development/build_fdp_portfolio_matched.py``
includes only fields with a known as-built concept and a name-and-block join.
Calibration additionally requires finite water depth.
"""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from worldenergydata.field_development.catalog_validation_common import require
from worldenergydata.field_development.data_availability import require_available_source
from worldenergydata.field_development.enums import ConceptType
from worldenergydata.field_development.host_enrichment import (
    _norm,
    correct_satellite_labels,
)
from worldenergydata.field_development.models import FieldConcept
from worldenergydata.field_development.recommendation import recommend
from worldenergydata.field_development.site_environment import _has_text
from worldenergydata.field_development.subseaiq import (
    bsee_block_key,
    iter_field_blocks,
    region_from_block,
)
from worldenergydata.private_data import offshore_assets_dir


@dataclass(frozen=True)
class CrosswalkMatch:
    """One matched SubseaIQ→BSEE crosswalk row (``matched`` == 1)."""

    og_field_name: str
    block: str
    bsee_block_code: str
    host_concept: Optional[ConceptType]  # as-built concept, or None if unrecorded
    operator: Optional[str]


@dataclass
class PortfolioRow:
    """A matched field with its corrected label, source row and engine pick."""

    concept: FieldConcept  # ``concept_type`` is the as-built actual
    match: CrosswalkMatch
    recommended: Optional[ConceptType]
    # Evidence that is missing, so the row is listed but not scored.
    missing: tuple[str, ...] = ()

    @property
    def actual(self) -> Optional[ConceptType]:
        return self.concept.concept_type

    @property
    def is_scored(self) -> bool:
        """True when the row has ground truth and its catalog inputs joined."""
        return self.actual is not None and not self.missing

    @property
    def is_match(self) -> Optional[bool]:
        """True/False top-1 match, or None when the row cannot be scored."""
        if not self.is_scored:
            return None
        return self.recommended == self.actual


def _curated_crosswalk_path(csv_path: Optional[Path] = None) -> Path:
    if csv_path is not None:
        return require_available_source(csv_path)
    return offshore_assets_dir() / "curated" / "subseaiq_bsee_block_crosswalk.csv"


def _concept(value: str) -> Optional[ConceptType]:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return ConceptType(value)
    except ValueError:
        return None


def load_matched_crosswalk(csv_path: Optional[Path] = None) -> list[CrosswalkMatch]:
    """Load the crosswalk rows flagged ``matched`` as :class:`CrosswalkMatch`."""
    path = _curated_crosswalk_path(csv_path)
    out: list[CrosswalkMatch] = []
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if (row.get("matched") or "").strip() != "1":
                continue
            name = (row.get("og_field_name") or "").strip()
            if not name:
                continue
            out.append(
                CrosswalkMatch(
                    og_field_name=name,
                    block=(row.get("block") or "").strip(),
                    bsee_block_code=(row.get("bsee_block_code") or "").strip(),
                    host_concept=_concept(row.get("host_concept", "")),
                    operator=((row.get("operator") or "").strip() or None),
                )
            )
    return out


def to_concept_from_crosswalk(
    match: CrosswalkMatch, base: Optional[FieldConcept] = None
) -> FieldConcept:
    """Map a crosswalk row (+ optional SubseaIQ ``fields.csv`` base) to a concept.

    ``concept_type`` is set to the crosswalk ``host_concept`` — the **as-built**
    concept the engine will be scored against. ``base`` supplies the join-derived
    inputs (water depth, region, fluid) parsed by the SubseaIQ loader; pass None
    when no fields.csv record exists for the name.
    """
    return FieldConcept(
        name=match.og_field_name,
        operator=match.operator,
        region=base.region if base else None,
        water_depth_m=base.water_depth_m if base else None,
        fluid_type=base.fluid_type if base else None,
        concept_type=match.host_concept,
        data_source="SubseaIQ + BSEE block crosswalk (matched portfolio)",
    )


def probe_of(concept: FieldConcept) -> FieldConcept:
    """Return a copy with the answer stripped (``concept_type``/``operator``).

    Mirrors ``calibration.backtest_fields``: the engine must score the inputs
    blind, never the as-built concept.
    """
    return concept.model_copy(update={"concept_type": None, "operator": None})


def top_recommendation(concept: FieldConcept) -> Optional[ConceptType]:
    """Engine's top-1 pick for a field, run on the blind probe copy."""
    picks = recommend(probe_of(concept), top_n=1)
    return picks[0].concept_type if picks else None


def _missing_evidence(match: CrosswalkMatch, key, found: bool) -> tuple[str, ...]:
    if key is None:
        return ("crosswalk block is blank or not a BSEE block",)
    if not found:
        return ("no catalog record with this field name at this block",)
    return ()


def build_portfolio(
    crosswalk_path: Optional[Path] = None, fields_path: Optional[Path] = None
) -> list[PortfolioRow]:
    """Build the matched-field portfolio rows from the curated data.

    Each path is a Path or nonblank string without NUL characters.
    None selects the catalog. Join measurements by case-insensitive name
    and normalized block. A failed join is listed without a recommendation
    and excluded from the score.

    Only names unique across both sources under the registry's normalization
    qualify for label correction. A known BSEE code refines US to the Gulf.
    If the catalog lacks a block, require agreement between the crosswalk
    block and code for that refinement. Never import measurements by name.
    """
    for path in (crosswalk_path, fields_path):
        require(
            path is None
            or (
                isinstance(path, (str, Path))
                and _has_text(str(path))
                and "\x00" not in str(path)
            ),
            "expected a nonblank CSV path",
        )
    matches = load_matched_crosswalk(crosswalk_path)
    catalog = defaultdict(list)
    catalog_names: Counter = Counter()
    unblocked_regions = {}
    for block, field in iter_field_blocks(fields_path):
        catalog_names[_norm(field.name)] += 1
        key = bsee_block_key(block)
        if key is not None:
            catalog[field.name.casefold(), key].append(field)
        elif not block:
            unblocked_regions[field.name.casefold()] = field.region

    names = Counter(_norm(m.og_field_name) for m in matches)
    unique_names = {
        name for name, count in names.items() if count == 1 and catalog_names[name] == 1
    }
    concepts = []
    missing = []
    for match in matches:
        code = bsee_block_key(match.bsee_block_code)
        key = code or bsee_block_key(match.block)
        candidates = catalog.get((match.og_field_name.casefold(), key), [])
        if len(candidates) > 1:
            raise ValueError("ambiguous field name and block in catalog")
        concept = to_concept_from_crosswalk(
            match, candidates[0] if candidates else None
        )
        if candidates:
            concept.region = region_from_block(concept.region, match.bsee_block_code)
        elif (
            _norm(match.og_field_name) in unique_names
            and code is not None
            and code == bsee_block_key(match.block)
        ):
            # Crosswalk evidence can establish a Gulf label independently of
            # the measurement join. A conflicting catalog block never qualifies.
            country = unblocked_regions.get(match.og_field_name.casefold())
            if region_from_block(country, match.bsee_block_code) == "Gulf of Mexico":
                concept.region = "Gulf of Mexico"
        concepts.append(concept)
        missing.append(_missing_evidence(match, key, bool(candidates)))

    corrected = correct_satellite_labels(concepts)
    rows = []
    for m, c, actual, gaps in zip(matches, concepts, corrected, missing):
        rows.append(
            PortfolioRow(
                concept=actual if _norm(c.name) in unique_names else c,
                match=m,
                recommended=None if gaps else top_recommendation(c),
                missing=gaps,
            )
        )
    return rows


def summarize(rows: list[PortfolioRow]) -> dict:
    """Per-field {name, block, actual, recommended, match} + aggregate top-1 rate.

    The match rate's denominator is only the scored fields: a known as-built
    concept and a joined catalog record. Rows without ground truth or with a
    failed join are still listed, with their missing evidence, but not scored.
    """
    per_field: list[dict] = []
    n_actual = 0
    n_scored = 0
    n_matched = 0
    for r in rows:
        actual = r.actual.value if r.actual else None
        recommended = r.recommended.value if r.recommended else None
        is_match = r.is_match
        if actual is not None:
            n_actual += 1
        if r.is_scored:
            n_scored += 1
            if is_match:
                n_matched += 1
        per_field.append(
            {
                "name": r.match.og_field_name,
                "block": r.match.bsee_block_code,
                "actual": actual,
                "recommended": recommended,
                "match": is_match,
                "missing": list(r.missing),
            }
        )
    return {
        "fields": per_field,
        "n_total": len(rows),
        "n_with_actual": n_actual,
        "n_scored": n_scored,
        "n_unscored": len(rows) - n_scored,
        "n_matched": n_matched,
        "top1_match_rate": (n_matched / n_scored) if n_scored else 0.0,
    }
