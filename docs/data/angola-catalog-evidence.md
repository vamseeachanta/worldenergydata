# Angola catalog evidence reader

The optional offshore catalog extension exposes dated research alongside legacy
catalog attributes. Exact-ID evidence views retain scope, source URLs, date
bounds and uncertainty. They do not establish current engineering suitability.

## Revision history

| Revision | Date | What changed and why |
| --- | --- | --- |
| Initial | 2026-10-19 | Added reader usage and a synthetic example to explain scope and publication gates. |

## Contract and method

The [catalog integration interface](../../data/modules/offshore_assets/README.md#catalog-integration-interface)
and the [artifact contract](../../data/modules/offshore_assets/schema.yaml)
define the method. The issue's final dispositions (2026) require exact evidence
identities, separate field/development/phase scopes, and preservation of upper
date bounds. No engineering equation or empirical coefficient is introduced.

Read a persisted bundle before projecting evidence:

```python
from worldenergydata.field_development.catalog_integration import (
    CatalogEvidence,
    read_bundle,
)

bundle = read_bundle(export_directory, public_only=True)
reader = CatalogEvidence(bundle)
view = reader.entity(entity_id)
record = reader.record(record_id)
```

`read_bundle` checks artifact hashes, foreign keys, decisions and dependency
closure. Use `public_only=True` for public consumption. `CatalogEvidence` takes
an already validated bundle; it is a query layer, not an authorization gate.
An in-memory draft can also be queried locally after building it.

- `entity` returns the registry row, direct record groups, source records,
  incident relationships, crosswalk candidates and accepted legacy groups.
  It includes the pinned legacy catalog digest. Unknown identifiers raise
  `KeyError`; returned objects are detached copies.
- Records retain their `link_status`, original observation and multiplicity.
  Candidate subject links remain candidates. Supporting evidence for a
  supplemental scope retains its original subject and scope.
- `record` looks up a single exact record ID, including inherited-cost parent
  references. An inherited record never becomes an independent cost observation.
- Same-name fields, phases and developments remain separate. Relationship
  evidence does not allocate costs, depths or milestones across scopes.
  Only accepted `same_entity` crosswalk groups contribute legacy attributes.
- The writer and reader rebuild the registry from the exported observations.
  Each milestone link must retain its subject and match the unique field,
  development, phase or well of that type and name. A match requires the
  exact entity ID and `candidate` status. Wells and phases without an original
  match receive supplemental IDs. Unmatched fields and developments and other
  scopes such as `wellhead` require a null ID and `unresolved` status.
- Phase and well milestones use the parent ID first, then the development,
  then the project. A missing parent leaves the other evidence unchanged.
  For the same type and name, the builder, writer and reader reject conflicting
  known parents, including those on registered wells and phases. A development
  or project name matches a parent ID only when the field observations map
  that name to a unique development ID. An ID of `K1` and a development named
  `K1` may identify different developments.
- For each phase or well, the registered subject supplies the parent form
  (ID, development name or project name). If the subject is supplemental or
  has no assigned parent, the first milestone with an assigned parent supplies
  that form. A different form depends on the unique development observation
  that proves the match. Both `development` and `development_system` count.
  For example, if a supplemental phase first uses a development name and then
  uses the same project name, deferring that development withholds the second
  milestone. Otherwise eligible subjects and milestones using the original
  form or no parent remain publishable.
- Parent values must be text or null. Missing keys, nulls, blank values and
  `Unassigned` with surrounding whitespace count as missing. An unassigned
  development creates no membership. An unassigned project cost keeps its
  original subject and remains unresolved.
- The writer and reader check each field link against the original field ID.
  For each exported registry ID they check the type, primary name, evidence
  record ID and source reference against the observations. They rebuild
  supported `part_of` and `phase_of` memberships from that independent registry.
  A development can have field memberships without any direct observations.
  If a development is withheld, eligible fields keep its name without a
  membership. In a partial export, only exact development names in the
  registry can establish supplemental identities from field memberships.
  For example, withholding `Mafumeira Sul` leaves a separate `Mafumeira-Sul`
  publishable even though the names produce the same slug.
- Each bound of a date range can be a year, half-year (`YYYY-H1` or `YYYY-H2`),
  month or calendar day, with ASCII digits. For ordering, the first day of
  the starting period must be on or before the last day of the ending period.
  The original text, such as `2016-10/2017`, retains both precisions.
  An unknown date is null or empty.

The [atlas adapter](../../scripts/field_atlas/catalog_extension.py) adds optional
`research_evidence` to extension field entries. Nonfield entries appear under
`meta.catalog_extension.nonfield_entities`, outside the `fields` collection.
Each carries its entity type, readiness and exact-ID evidence view. Source
records retain their URLs and source vintages; absent vintages remain unknown.
Country badges, legacy-only entries and non-Angola entries retain their existing
semantics. Catalog row counts remain distinct from registered identity counts.

The evidence tables remain authoritative in the bundle. The views are consumer
projections, not a second curated observation or source dataset.

## Worked example: inputs

Run the authored synthetic example with a new output directory outside the
repository. Existing destinations are refused:

```bash
uv run --no-project python scripts/field_development/example_catalog_evidence.py \
  --output "$TMPDIR/catalog-example"
```

The example writes its inputs, pinned manifest, validated draft bundle,
`field-evidence.json` and `answer.json`. The source URL uses the reserved
example domain and is not research evidence. No source retrieval is required.

| Input | Supplied scope and values |
| --- | --- |
| Example field | Field belonging to Example development; block and water depth unknown |
| Example phase | Separate phase belonging to Example development |
| Milestone | Field milestone bounded by the synthetic calendar date `2004-01-01`; precision `upper_bound_day` |
| Legacy catalog | A single Example field row; its same-name candidate remains pending |
| Costs and inherited costs | Empty input tables; no cost is assumed |

## Worked example: method and answer

The method hashes and validates the supplied inputs, builds typed registry
identities, writes and rereads the draft, then queries the field by its exact
namespaced ID. The development identity comes from the explicitly supplied
development membership. No match is promoted to accepted.

Independent hand count: one field plus one phase plus one development gives
three registry identities. Only the field enters the field collection; the
other two are nonfields. One field observation plus one field milestone gives
two direct record groups. The unreviewed legacy candidate gives zero accepted
groups. The original upper date bound remains a bound.

```json
{
  "state": "local_draft_not_for_publication",
  "registered_fields": 1,
  "registered_nonfields": 2,
  "accepted_legacy_groups": 0,
  "field_record_groups": 2,
  "milestone_precision": "upper_bound_day",
  "source_urls": ["https://example.org/catalog-evidence"]
}
```

The [example regression](../../tests/modules/field_development/test_catalog_evidence_example.py)
checks this independently enumerated answer, rejects public consumption and
refuses reuse of an existing output directory. The
[reader regressions](../../tests/modules/field_development/test_catalog_evidence.py)
also cover separate development costs, inherited references, duplicate record
multiplicity, accepted legacy groups and deferred records.

## Publication limits and remaining work

The research snapshot and signed release decisions are not supplied by this
example. It cannot establish Angola completeness or approve factual exports.
Public rows require the maintainer-reviewed eligibility matrix and source
release evidence described in the contract. Accepted equivalence additionally
requires a candidate-bound identity decision. Missing decisions remain
unresolved; all-deferred export remains an error.

Actual research publication and independent review remain prerequisites before
using a released extension. The legacy catalog is not rewritten by this reader.
