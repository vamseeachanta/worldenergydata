# ABOUTME: Seeds the curated cost-basis CSVs from researched, individually-cited records.
# ABOUTME: Issue #844 — sourced observations carry a citation and a verbatim quote.
"""
seed_cost_timeseries
====================

Writes ``data/modules/cost/curated/cost_component_timeseries.csv`` and
``sanctioned_projects.csv`` from the imported research records, then appends the
FRED reference series (CPI / PPI / Brent / WTI) pulled live.
On reruns, keep hand-curated records and add only missing seed entries.
Within a series and source, a unique quote and page identify a seed even
after a rate or segment correction. A quote and rate also survive a page
edit. For remaining rows, within the same normalized segment, match a unique
seed that agrees on two of rate, quote and page. A shared quote alone never
matches (one table row can quote several quarterly rates), and a shared rate
alone never matches (two fixtures can share a rate).
Currency and figure type do not split a series here.
Only real prices distinguish basis years. Unsourced rows never replace seeds.
Only fetched FRED series-years replace existing observations.

WHY THE RECORDS LIVE IN CODE
----------------------------
They are literals here — not typed straight into the CSV — so that every figure
passes through ``CostObservation``'s validator before it can reach the dataset.
A record missing a quote, a URL or an access date cannot be committed: the seed
fails. This mirrors ``cost/data_collection/public_dataset.py``, which holds the
existing sanction dataset the same way.

FIGURE TYPE IS LORE, NOT DECORATION
-----------------------------------
The single most important interpretation rule in this dataset:

* ``fleet_average`` — a contractor's "Estimated Average Contract Dayrate"
  (Transocean) or "Average Day Rates" (Valaris). These are **backlog-weighted
  averages of rigs already under contract**. They lag the market badly and are
  **survivorship-biased upward**, because stacked rigs are excluded and expensive
  legacy contracts persist for years. Transocean's ultra-deepwater average still
  read ~$484k in Q1-2016 while new fixtures were being signed at a fraction of it.
* ``single_fixture`` — an actual contract award. This is the market-clearing price.
* ``market_average`` — a third-party average of *awards* (Rigzone, Esgian).

**Fleet averages and fixtures must never be plotted on the same line.** They are
different series that answer different questions, and conflating them would
manufacture a cost history that never happened. The ``figure_type`` column is what
lets a downstream consumer keep them apart.

DELIBERATELY EXCLUDED
---------------------
* IHS Petrodata's 2013 jackup figures (487, 599) — those are **index values, not
  dollars**. Sourced and real, but mixing them into a $/day series would corrupt it.
* A "$130,000 average for 2000" midpoint — the source states a *band* ($120k–$140k
  across mid-2000 to mid-2004). The midpoint is a derivation, not a printed figure,
  so the band endpoints are recorded and the midpoint is not.
* offshoreindustry.co.uk day-rate tracker — reads as thin AI-generated SEO content
  with no verifiable primary attribution. Its numbers happened to be plausible;
  that is not a reason to trust them.
"""

from __future__ import annotations

import math
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

from pandas.api.types import is_float, is_integer

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from worldenergydata.common.fields_registry import normalize_name  # noqa: E402
from worldenergydata.cost.timeseries.dataset import (  # noqa: E402
    SANCTIONED_CSV,
    TIMESERIES_CSV,
    curated_dir,
    read_sanctioned_csv,
    read_timeseries_csv,
    write_sanctioned_csv,
    write_timeseries_csv,
)
from worldenergydata.cost.timeseries.eia_lease_operating_costs import (  # noqa: E402
    build_eia_platform_opex_observations,
)
from worldenergydata.cost.timeseries.eia_well_costs import (  # noqa: E402
    build_eia_well_cost_observations,
)
from worldenergydata.cost.timeseries.records import (  # noqa: E402
    RIG_DAY_RATES,
    SANCTIONED_PROJECTS,
    SURF_LUMPSUM_AWARDS,
    UCCI_ANCHORS,
    VESSEL_DAY_RATES,
)
from worldenergydata.cost.timeseries.reference_series import (  # noqa: E402
    build_reference_observations,
)
from worldenergydata.cost.timeseries.schema import (  # noqa: E402
    CostObservation,
    PriceBasis,
    Provenance,
)

ACCESSED = date(2026, 7, 14)


def _observation_key(row: CostObservation) -> tuple:
    """Group cost observations by series and source, before matching segments.

    Currency and figure type stay out of the key: a curator may reclassify
    them on a held row, and its quote or value still finds its seed.

    Accept CostObservation records with integer years from 1970 through 2040
    and finite real values, including NumPy scalars. Only TODO values and
    optional fields may be blank. Real prices always require a basis year.
    """
    if not isinstance(row, CostObservation):
        raise TypeError("expected a CostObservation")
    # model_copy(update=...) bypasses validation. Check scalar types before
    # float conversion can turn a NumPy boolean or complex into a rate.
    if row.value is not None and (
        not (is_integer(row.value) or is_float(row.value))
        or not math.isfinite(row.value)
    ):
        raise ValueError(
            f"{row.component} value for {row.year} must be finite and real"
        )
    fields = dict(row)
    for name in ("year", "basis_year"):
        if is_integer(fields[name]):
            fields[name] = int(fields[name])
    row = CostObservation.model_validate(fields, strict=True)
    return (
        row.component,
        row.year,
        row.region,
        row.band,
        row.unit,
        row.price_basis,
        row.basis_year if row.price_basis is PriceBasis.REAL else None,
        row.source_url,
    )


def main() -> int:
    """Reseed from validated cost records and CSVs with the required headers.

    Takes no arguments. Validate held, research and reference observations
    with _observation_key before writing. Segment labels are optional text.
    Compare them without case or punctuation and keep the original spelling.
    Empty files and a wholly blank segment column are accepted.
    """
    curated = curated_dir(PROJECT_ROOT)

    research_rows = (
        list(RIG_DAY_RATES)
        + list(VESSEL_DAY_RATES)
        + list(SURF_LUMPSUM_AWARDS)
        + list(UCCI_ANCHORS)
        + build_eia_well_cost_observations()
        + build_eia_platform_opex_observations()
    )
    print(f"research rows (hand-sourced, each with a quote): {len(research_rows)}")

    print("fetching reference series from FRED ...")
    reference_rows = build_reference_observations(
        accessed_date=ACCESSED, start_year=1998
    )
    print(f"reference rows (CPI/PPI/Brent/WTI): {len(reference_rows)}")

    series_path = curated / TIMESERIES_CSV
    existing = read_timeseries_csv(series_path) if series_path.exists() else []
    replaced = set()
    for row in reference_rows:
        _observation_key(row)
        replaced.add((row.component, row.source_url, row.year))
    missing = defaultdict(list)
    for row in research_rows:
        missing[_observation_key(row)].append(row)

    held = []
    pending = []
    for row in existing:
        key = _observation_key(row)
        if (row.component, row.source_url, row.year) in replaced:
            continue
        held.append(row)
        group = missing.get(key)
        if row.provenance is not Provenance.SOURCED or not group:
            continue
        # Resolve citations before a rate-only match can take their seed.
        cited = [
            r
            for r in group
            if r.quoted_text == row.quoted_text
            and (r.page_reference == row.page_reference or r.value == row.value)
        ]
        if len(cited) == 1:
            group.remove(cited[0])
        else:
            pending.append((row, group))

    for row, group in pending:
        segment = normalize_name(row.segment or "")
        matches = [
            r
            for r in group
            if normalize_name(r.segment or "") == segment
            # Two of rate, quote and page must agree. A shared rate alone
            # cannot tell a corrected row from another fixture at that rate.
            and (r.value == row.value)
            + (r.quoted_text == row.quoted_text)
            + (r.page_reference == row.page_reference)
            >= 2
        ]
        if len(matches) == 1:
            group.remove(matches[0])
    research_rows = held + [r for group in missing.values() for r in group]

    project_path = curated / SANCTIONED_CSV
    projects = read_sanctioned_csv(project_path) if project_path.exists() else []
    names = {p.project for p in projects}
    additions = [p for p in SANCTIONED_PROJECTS if p.project not in names]

    n = write_timeseries_csv(research_rows + reference_rows, series_path)
    print(f"wrote {n:,} rows -> {curated / TIMESERIES_CSV}")

    if additions:
        m = write_sanctioned_csv(projects + additions, project_path)
        print(f"wrote {m:,} projects -> {project_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
