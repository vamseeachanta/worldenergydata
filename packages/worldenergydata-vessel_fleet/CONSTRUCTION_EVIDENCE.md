# Sourced construction-vessel evidence

`_data/curated/construction_evidence.json` is a linked evidence table keyed by
the exact `VESSEL_NAME` in `construction_vessels.csv`. Every roster row has a
disposition. It does not replace the historical CSV or its paired Parquet file.
Those legacy engineering values are not used by the evidence lookup.

Identity fields (`imo`, `current_name`, `owner`, `operator`, `status`) contain
either `null` or a fact with a source ID, locator and quotation key. `aka` records
only documented former names; it is not a complete rename history. A source
records its URL, publisher, retrieval and re-fetch timestamps, byte digests and
short verbatim identity quotations. Fleet associations are qualified separately
from verified legal operating entities. A fleet listing does not imply active
status. `partial` means some identity fields are supported; `unresolved` means
none is accepted. Candidate names never become accepted identities by proximity
or spelling alone. Records with no matching named hull model use `hull_model:
"none"`; the inventory review is recorded in the bundle. Generic meshes are not
assigned to named vessels.

The third identity field, `owner`, means the registered title holder from a
vessel register; a designer's ownership label does not establish that fact.

Coverage at 2026-12-25: 163 roster rows, 0 resolved, 35 partial and 128 unresolved.
The unresolved rows comprise 28 researched-unresolved and 100 not researched.
Four rows have sourced IMO numbers, two vessels have sourced lay tension, and
five vessels have crane ratings (20 ratings). Six previously unresolved rows
now have exact published fleet names. Q5000 and Q7000 have their names and the
data sheets' owner label, "Helix Energy Solutions Group, Inc.", as printed on
the 12 Sep 2024 and 11 Oct 2023 sheets (page 3); the sheets print no IMO number.
Helix Energy Solutions Group, Inc. was renamed Hornbeck Offshore Services, Inc.
on 1 September 2026, when its merger with Hornbeck completed (Form 8-K,
Explanatory Note,
https://www.sec.gov/Archives/edgar/data/866829/000119312526383687/d117247d8k.htm),
so the label is the vessels' pre-merger fleet association. TAKLIFT 4, TAKLIFT 6
and TAKLIFT 7 have their names and the publisher, Royal Boskalis Westminster
N.V., from the Boskalis equipment sheets dated May 2017, June 2013 and May 2017;
the sheets print no IMO number or owner field, and the Boskalis offshore-vessels
page retrieved on 25 Dec 2026 does not name them, so current fleet membership
is not established. This is partial coverage of the roster.

Every unresolved row has `searched` and `candidates` lists. Each search attempt
records its URL, date, locator and outcome. An empty search list means
`limitation: "not researched"`; a nonempty list means
`limitation: "researched, unresolved"`. Where no candidate is supported,
`candidate_summary` states `not researched` when no search is recorded.
A researched row without candidates states `no candidate found in` followed
by the attempted sources. Failed retrievals do not establish that an asset is
absent from a listing. Historical names and similar spellings remain candidates
unless the identity bridge is established.

`construction_crane_ratings.csv` exports printed capacity/radius points and
intervals, with metric-tonne and metre units in the headers. Each row retains
the vessel, hoist, configuration, source URL, retrieval timestamp and locator.
`value_quote` preserves the printed value string. The vessel's `crane_evidence`
names omitted hoists or modes where the export is only part of a printed table.
`point` has equal minimum/maximum radii; `interval` retains both printed bounds;
`up_to` has an unknown lower bound, not zero. Ratings are per identified crane,
not automatically tandem capacities. No plot is digitised or interpolated.
The table is not a complete operational load chart: source age, current crane
configuration, stability and operating limits require confirmation before use.
Missing ratings and identities remain explicit data gaps.

The companion `construction_evidence_manifest.json` carries record counts,
units and SHA-256 digests. `load_evidence()` validates the bundle, reads both
outputs back and verifies their agreement. Raw publisher files are not
redistributed because redistribution permission was not established; source
sizes and original/re-fetch digests remain in the evidence bundle. Public
availability alone is not permission to republish a brochure.

```python
from worldenergydata.vessel_fleet.construction_evidence import (
    find_pipelay, load_evidence,
)

evidence = load_evidence()
shortlist = find_pipelay("s-lay", 1050, bundle=evidence)
names = [row["vessel_name"] for row in shortlist]
# PIONEERING SPIRIT and SOLITAIRE, using only sourced method/tension pairs.
```

The query returns screening candidates, including their identity limitations
and matched-capability provenance. It does not establish present availability
or engineering suitability. Distinct methods retain distinct tension ratings.
Missing capacities never qualify and nonfinite/negative thresholds are rejected.
Each lay rating retains `value_quote` and `rating_basis`. Holding capacity,
S-lay tension capacity and dynamic maximum tension are distinct publisher bases;
the numeric screening threshold does not make them interchangeable. The current
bundle has no reverified dynamic maximum tension values: inaccessible evidence
was removed rather than retained as a current sourced result.

The hull inventory reference resolves within the `worldenergydata` repository at
`data/modules/vessel_hull_models/INVENTORY.md`; its LF-normalized digest is
recorded and tested. The inventory is not included in the installable package.

After an edit to the hull inventory, re-pin its digest through the builder with
`--hull-inventory data/modules/vessel_hull_models/INVENTORY.md`.

Reviewed evidence can be ingested offline with
`python -m worldenergydata.vessel_fleet.construction_evidence <bundle.json> <output-directory>`.
Ingest validates roster coverage and provenance before writing the JSON, crane
CSV and manifest, then reads the outputs back. It makes no network or solver call.
Tests are in `tests/unit/vessel_fleet/test_construction_evidence.py`.

## Evidence-qualified lookups

`find_by_imo(imo, bundle=evidence)` returns a detached accepted record or `None`.
The input follows the existing seven-ASCII-digit evidence contract. Candidate
identifiers and the historical roster's identifiers cannot resolve an identity.
This is an evidence lookup; it does not verify the checksum or query a registry.
The returned record keeps its identity disposition, limitations, provenance and
hull disposition. `none` remains an unconfirmed hull link.

`screen_crane(vessel_name, crane=..., mode=..., radius_m=...,
minimum_capacity_t=..., bundle=evidence)` requires exact roster, hoist and
configuration labels. It returns the detached record, selected configuration,
requested radius and capacity, matched ratings, and their source metadata.
Publisher intervals and points follow the printed tables in the
[equipment folder](https://www.heerema.com/hubfs/HMC%20Equipment%20Folder_20211108.pdf?hsLang=en)
(2021, Main Hoist Capacity table):

- A printed point covers only its exact radius.
- A bounded interval covers `radius_min_m <= radius_m <= radius_max_m`.
- `up_to` retains an unknown lower bound and is excluded at every radius,
  including its printed endpoint. This conservative query policy requires a
  separate printed point or bounded interval to screen that endpoint.
- No interpolation, extrapolation, tandem sum or configuration substitution occurs.

The comparison `capacity_t >= minimum_capacity_t` returns `MATCH`; a smaller
printed capacity returns `BELOW_CAPACITY`. Missing coverage or contradictory
capacities returns `NOT_EVALUATED`, with a reason and no accepted capacity.
An absent exact hoist/configuration selection is reported as no printed rating
for that selection, rather than a radius-coverage gap. For a selected `up_to`
rating at or below its printed endpoint, the reason names the unknown lower
bound and endpoint exclusion; above it, the radius-coverage gap is reported.
Overlapping ratings with the same capacity keep all matching provenance.
These are screening results, not engineering acceptance or current crane limits.
The caller supplies the demand; no engineering coefficient or limit is assumed.

`find_pipelay(..., rating_basis=...)` optionally restricts results to an exact
published basis label. Read the label from the evidence record; no synonyms,
case folding or equivalence between holding and lay tension are inferred.
Omitting the filter preserves the existing unqualified lookup, which can compare
different published bases. Every result retains `matched_capability` and its
basis for review. Missing ratings never qualify.

The offline lookup tests are in
`tests/unit/vessel_fleet/test_construction_lookup.py`. Synthetic capability inputs
are marked as test fixtures; their expected results follow the independent
comparison calculations in the fixture and test docstrings. No vessel facts or
source documents are added by these query extensions.
