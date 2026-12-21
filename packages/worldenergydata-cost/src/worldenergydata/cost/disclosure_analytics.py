# ABOUTME: Derived annual disclosure analytics views (issue #338).
# ABOUTME: Project revision view, operator capex series, and gated cost-benchmark hook.

"""Derived annual disclosure analytics.

This module takes raw annual-disclosure records and emits *derived* views:

  - :func:`load_project_cost_revision_view` — per-project annual capex with YoY deltas.
  - :func:`load_operator_annual_capex_view` — per-operator annual capex with YoY deltas.
  - :func:`build_cost_disclosure_benchmark` — thin cost-side consumer hook that only
    compares rows already flagged same-basis/comparable under #336 outputs.

Design invariants (per issue #338 plan):

  * Raw-vs-derived separation. The raw input list is never mutated; each derived
    row carries its own copy of provenance metadata.
  * Scope separation. Project-scope rows never leak into the operator view, and
    vice versa.
  * YoY math is only emitted when a prior-year row exists within the same group;
    no forward-fill or interpolation.
  * Comparability policy is owned by #336. This module only accepts rows whose
    ``comparability_status`` is exactly :data:`COMPARABILITY_COMPARABLE`, and
    refuses all other inputs for the benchmark hook (including ``None``).
  * No lower-tertiary consumption. Lower-tertiary field/project mapping is
    deferred to a separate contract issue.

The :class:`DisclosureRecord` shape defined here is a minimal local contract so
#338 can ship ahead of the #334 raw foundation. Once #334 lands, this module can
depend on the canonical type without changing its public API.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any, Iterable, Mapping, Optional

from worldenergydata.cost.data_collection.disclosure_revision_contract import (
    DisclosureRevisionMetadata,
    disclosure_revision_depths,
)

__all__ = [
    "DisclosureRecord",
    "load_current_effective_disclosure_rows",
    "load_disclosure_revision_history",
    "ProjectRevisionRow",
    "VersionedProjectRevisionRow",
    "VersionedOperatorCapexRow",
    "OperatorCapexRow",
    "DisclosureBenchmarkResult",
    "load_project_cost_revision_view",
    "load_operator_annual_capex_view",
    "build_cost_disclosure_benchmark",
    "COMPARABILITY_COMPARABLE",
    "SCOPE_PROJECT",
    "SCOPE_OPERATOR",
]


SCOPE_PROJECT = "project"
SCOPE_OPERATOR = "operator"

COMPARABILITY_COMPARABLE = "comparable"


@dataclass(frozen=True)
class DisclosureRecord:
    """Raw annual-disclosure row consumed by the derived views.

    This is a local contract for #338; once #334's canonical foundation lands,
    this module can accept that type interchangeably.
    """

    operator: str
    fiscal_year: int
    reported_capex_usd_mm: float
    scope: str
    project_name: Optional[str] = None
    provenance: Mapping[str, Any] = field(default_factory=dict)
    comparability_status: Optional[str] = None
    comparability_basis: Optional[str] = None
    currency: Optional[str] = None
    revision: Optional[DisclosureRevisionMetadata] = None


@dataclass
class ProjectRevisionRow:
    """Derived per-project annual capex + YoY revision."""

    operator: str
    project_name: str
    fiscal_year: int
    reported_capex_usd_mm: float
    yoy_delta_usd_mm: Optional[float]
    yoy_delta_pct: Optional[float]
    provenance: dict
    comparability_status: Optional[str]


@dataclass
class OperatorCapexRow:
    """Derived per-operator annual capex + YoY delta."""

    operator: str
    fiscal_year: int
    reported_capex_usd_mm: float
    yoy_delta_usd_mm: Optional[float]
    yoy_delta_pct: Optional[float]
    provenance: dict
    comparability_status: Optional[str]


@dataclass
class VersionedProjectRevisionRow(ProjectRevisionRow):
    """Selected project revision; legacy rows retain their serialized shape."""

    revision: DisclosureRevisionMetadata


@dataclass
class VersionedOperatorCapexRow(OperatorCapexRow):
    """Selected operator revision with its auditable version identity."""

    revision: DisclosureRevisionMetadata


@dataclass(frozen=True)
class DisclosureBenchmarkResult:
    """Outcome of the gated cost-vs-disclosure comparison."""

    operator: str
    project_name: str
    fiscal_year: int
    disclosed_capex_usd_mm: float
    predicted_capex_usd_mm: float
    absolute_delta_usd_mm: float
    pct_delta: Optional[float]
    comparability_status: str


def _annual_identity(row: DisclosureRecord) -> tuple[str, int, str, Optional[str]]:
    """Match annual view grouping; optional labels do not split operator totals."""
    project = None if row.scope == SCOPE_OPERATOR else row.project_name
    return row.operator, row.fiscal_year, row.scope, project


def _revision_groups(
    records: list[DisclosureRecord],
) -> tuple[dict[str, list[DisclosureRecord]], dict[str, int]]:
    groups: dict[str, list[DisclosureRecord]] = {}
    revisions = []
    for row in records:
        if row.revision is not None:
            revisions.append(row.revision)
            groups.setdefault(row.revision.logical_disclosure_key, []).append(row)
    depths = disclosure_revision_depths(revisions)
    for rows in groups.values():
        identities = {_annual_identity(r) for r in rows}
        if len(identities) != 1:
            raise ValueError("logical disclosure key cannot span annual scope groups")
    owners: dict[tuple, str] = {}
    for key, family in groups.items():
        first = family[0]
        identity = _annual_identity(first)
        if identity in owners:
            raise ValueError("multiple logical keys for one annual capex group")
        owners[identity] = key
    for row in records:
        identity = _annual_identity(row)
        if row.revision is None and identity in owners:
            raise ValueError("annual group mixes versioned and unversioned disclosures")
    return groups, depths


def _revision_order(row: DisclosureRecord, depths: Mapping[str, int]) -> tuple:
    """Order audit history with parents before descendants."""
    revision = row.revision
    assert revision is not None
    return (
        depths[revision.version_id],
        revision.effective_date or date.min,
        revision.publication_date or date.min,
        revision.version_id,
    )


def _current_revision_order(row: DisclosureRecord, depths: Mapping[str, int]) -> tuple:
    revision = row.revision
    assert revision is not None
    return (
        revision.effective_date or date.min,
        revision.publication_date or date.min,
        depths[revision.version_id],
        revision.version_id,
    )


def load_current_effective_disclosure_rows(
    records: Iterable[DisclosureRecord],
) -> list[DisclosureRecord]:
    """Select one current row per logical key; keep unversioned rows unchanged.

    Only leaf versions (not superseded by any supplied version) are eligible.
    Prefer latest explicit effective date, then publication date, then greatest
    chain depth, then greatest lexical version ID. Missing dates sort before
    supplied dates; publication dates are never substituted for effective dates.
    A later-published restatement with no effective date, or an earlier one,
    therefore ranks below an earlier-published amendment with a later
    effective date.
    Complete lineages are required. Selection is independent of input order for
    versioned rows. Plain rows retain their original relative order.

    A restatement leaf with a later effective date outranks an older, deeper
    amendment branch.
    Superseded parents are excluded even when they have later dates than their
    descendants. All branches remain available through the history API.

    This selector has no as-of cutoff: a supplied future effective date still
    participates. Consumers needing historical evidence use the history API.
    Versioned annual groups cannot mix logical keys or unversioned rows: attach
    metadata to every original in a family before adopting revision selection.
    Annual identity uses operator/year for operator scope and
    operator/project/year for project scope.
    """
    rows = list(records)
    groups, depths = _revision_groups(rows)
    selected = [r for r in rows if r.revision is None]
    for key in sorted(groups):
        family = groups[key]
        superseded = {row.revision.supersedes_version_id for row in family}
        leaves = (row for row in family if row.revision.version_id not in superseded)
        selected.append(
            max(leaves, key=lambda row: _current_revision_order(row, depths))
        )
    return [
        replace(row, provenance=_copy_provenance(row.provenance)) for row in selected
    ]


def load_disclosure_revision_history(
    records: Iterable[DisclosureRecord],
) -> list[DisclosureRecord]:
    """Return every version, ordered by logical key, depth and dates.

    Parents precede descendants; competing branches remain in the audit trail.
    Unversioned rows precede versioned families in input order. Returned rows
    copy provenance so callers cannot mutate the raw evidence through a view.
    Do not feed history directly into annual YoY arithmetic: annual views first
    select current-effective revisions, including revised prior-year values.
    """
    rows = list(records)
    groups, depths = _revision_groups(rows)
    history = [r for r in rows if r.revision is None]
    for key in sorted(groups):
        history.extend(
            sorted(groups[key], key=lambda row: _revision_order(row, depths))
        )
    return [
        replace(row, provenance=_copy_provenance(row.provenance)) for row in history
    ]


def _copy_provenance(src: Mapping[str, Any]) -> dict:
    return deepcopy(dict(src))


def _single_year_amounts(rows: Iterable[DisclosureRecord]) -> dict[int, float]:
    """Map fiscal year to amount, leaving out years that hold several rows."""
    by_year: dict[int, list[float]] = {}
    for row in rows:
        by_year.setdefault(row.fiscal_year, []).append(row.reported_capex_usd_mm)
    return {year: values[0] for year, values in by_year.items() if len(values) == 1}


def _yoy(
    amounts: Mapping[int, float], fiscal_year: int
) -> tuple[Optional[float], Optional[float]]:
    """Change from the fiscal year immediately before, or None if undefined.

    A gap year or a year with several rows has no single one-year change.
    """
    current = amounts.get(fiscal_year)
    prior = amounts.get(fiscal_year - 1)
    if current is None or prior is None:
        return None, None
    delta = current - prior
    pct = delta / prior if prior != 0 else None
    return delta, pct


def load_project_cost_revision_view(
    records: Iterable[DisclosureRecord],
) -> list[ProjectRevisionRow]:
    """Build the project annual cost revision view.

    Groups by ``(operator, project_name)``, sorts by ``fiscal_year``, and emits
    a derived row per current-effective row with YoY delta and YoY percent when the same
    group has exactly one row for the fiscal year immediately before.

    Operator-scope rows and rows missing ``project_name`` are excluded before
    revision validation. Eligible project rows require complete lineages.
    """
    project_rows = load_current_effective_disclosure_rows(
        r for r in records if r.scope == SCOPE_PROJECT and r.project_name
    )
    groups: dict[tuple[str, str], list[DisclosureRecord]] = {}
    for r in project_rows:
        groups.setdefault((r.operator, r.project_name), []).append(r)

    result: list[ProjectRevisionRow] = []
    for rows in groups.values():
        rows_sorted = sorted(rows, key=lambda x: x.fiscal_year)
        amounts = _single_year_amounts(rows_sorted)
        for r in rows_sorted:
            delta, pct = _yoy(amounts, r.fiscal_year)
            row_type = (
                VersionedProjectRevisionRow
                if r.revision is not None
                else ProjectRevisionRow
            )
            result.append(
                row_type(
                    operator=r.operator,
                    project_name=r.project_name,
                    fiscal_year=r.fiscal_year,
                    reported_capex_usd_mm=r.reported_capex_usd_mm,
                    yoy_delta_usd_mm=delta,
                    yoy_delta_pct=pct,
                    provenance=_copy_provenance(r.provenance),
                    comparability_status=r.comparability_status,
                    **({"revision": r.revision} if r.revision is not None else {}),
                )
            )
    return result


def load_operator_annual_capex_view(
    records: Iterable[DisclosureRecord],
) -> list[OperatorCapexRow]:
    """Build the operator annual capex view.

    Groups by ``operator``, sorts by ``fiscal_year``, and emits a derived row
    per current-effective row with YoY deltas computed within-group only.
    Revised prior-year amounts become the comparison basis; the chosen revision
    metadata annotates each derived row, and history retains original evidence.

    Project-scope rows are excluded before revision validation. Eligible
    operator rows require complete lineages.
    """
    operator_rows = load_current_effective_disclosure_rows(
        r for r in records if r.scope == SCOPE_OPERATOR
    )
    groups: dict[str, list[DisclosureRecord]] = {}
    for r in operator_rows:
        groups.setdefault(r.operator, []).append(r)

    result: list[OperatorCapexRow] = []
    for rows in groups.values():
        rows_sorted = sorted(rows, key=lambda x: x.fiscal_year)
        amounts = _single_year_amounts(rows_sorted)
        for r in rows_sorted:
            delta, pct = _yoy(amounts, r.fiscal_year)
            row_type = (
                VersionedOperatorCapexRow
                if r.revision is not None
                else OperatorCapexRow
            )
            result.append(
                row_type(
                    operator=r.operator,
                    fiscal_year=r.fiscal_year,
                    reported_capex_usd_mm=r.reported_capex_usd_mm,
                    yoy_delta_usd_mm=delta,
                    yoy_delta_pct=pct,
                    provenance=_copy_provenance(r.provenance),
                    comparability_status=r.comparability_status,
                    **({"revision": r.revision} if r.revision is not None else {}),
                )
            )
    return result


def build_cost_disclosure_benchmark(
    project_revision_view: Iterable[ProjectRevisionRow],
    predictor_cost_usd_mm: float,
    *,
    operator: str,
    project_name: str,
    fiscal_year: Optional[int] = None,
) -> Optional[DisclosureBenchmarkResult]:
    """Compare a predictor output against the latest comparable disclosed capex.

    Parameters
    ----------
    project_revision_view
        Output of :func:`load_project_cost_revision_view`.
    predictor_cost_usd_mm
        Cost point estimate from an upstream predictor (e.g. ``CostPredictor``).
        This function does not call the predictor — it only accepts its scalar
        output, keeping the hook thin and non-intrusive on predictor semantics.
    operator, project_name
        Scope filter for the comparison.
    fiscal_year
        Optional — if provided, compare against the exact fiscal year rather
        than the latest available.

    Returns
    -------
    DisclosureBenchmarkResult | None
        ``None`` if no row matches the scope *or* no matching row has been
        flagged :data:`COMPARABILITY_COMPARABLE` under #336's outputs. Refusing
        rather than inferring keeps comparability policy owned by #336.
        ``pct_delta`` is ``None`` when the disclosed amount is zero.

    Raises
    ------
    ValueError
        If several comparable rows share the fiscal year to compare against.
    """
    candidates = [
        r
        for r in project_revision_view
        if r.operator == operator
        and r.project_name == project_name
        and r.comparability_status == COMPARABILITY_COMPARABLE
    ]
    if fiscal_year is not None:
        candidates = [r for r in candidates if r.fiscal_year == fiscal_year]
    if not candidates:
        return None

    latest = max(candidates, key=lambda r: r.fiscal_year)
    if sum(r.fiscal_year == latest.fiscal_year for r in candidates) > 1:
        raise ValueError(
            f"Several comparable disclosures for fiscal year {latest.fiscal_year}; "
            "resolve the source before comparing"
        )
    abs_delta = predictor_cost_usd_mm - latest.reported_capex_usd_mm
    pct_delta = (
        abs_delta / latest.reported_capex_usd_mm
        if latest.reported_capex_usd_mm
        else None
    )
    return DisclosureBenchmarkResult(
        operator=operator,
        project_name=project_name,
        fiscal_year=latest.fiscal_year,
        disclosed_capex_usd_mm=latest.reported_capex_usd_mm,
        predicted_capex_usd_mm=predictor_cost_usd_mm,
        absolute_delta_usd_mm=abs_delta,
        pct_delta=pct_delta,
        comparability_status=latest.comparability_status,
    )
