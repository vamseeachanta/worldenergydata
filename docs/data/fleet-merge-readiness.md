# Curated fleet merge readiness assessment

**Do not replace the curated fleet with the Noble and Seadrill pages.**
All 48 names are already present. A page-only replacement would drop 2,276
other named rigs. The useful next step is to review the 17 missing Seadrill
designs against the stored technical sheets and resolve duplicate names
before a full rebuild.

## Noble and Seadrill dry run (2026-12-26)

[Issue #407](https://github.com/vamseeachanta/worldenergydata/issues/407)
recorded a May assessment of 2,211 curated rows, including 30 tagged
`contractor_fleet_page`. Its estimate of 24 new Noble and 17 new Seadrill
rows predates the vendor import and the BSEE WAR bridge. A vendor-only
rebuild produced just 48 rows in [PR #409](https://github.com/vamseeachanta/worldenergydata/pull/409).
See the [bridge plan](../plans/2026-05-15-issue-411-bsee-war-bridge.md).

The following counts are derived from the packaged inputs at `e44d6dab`
under `packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet/_data/`.
The CSV now has 2,329 rows, including 2,220 from `bsee_war`, 48 from
`contractor_fleet_page` and 61 from `rig_hulls`. The table counts nonempty
fields before fusion and in CSV rows matched by normalized vessel name.

| Input | Rows | Rig type | Design | Water depth rating | Source URL |
| --- | ---: | ---: | ---: | ---: | ---: |
| Noble page | 31 | 31 | 31 | 31 | 31 |
| Noble CSV matches | 31 | 31 | 31 | 31 | 31 |
| Seadrill page | 17 | 17 | 0 | 0 | 17 |
| Seadrill CSV matches | 17 | 17 | 0 | 17 | 17 |

The [Noble](https://www.noblecorp.com/our-fleet) and
[Seadrill](https://www.seadrill.com/fleet/) JSON captures are dated
2026-02-13 by their `timestamp` fields. Both have empty `vessels` arrays.
The [parsers](../../packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet/collectors/scrape_parser.py)
read `rawHtml` and `links`. Noble supplies design and depth on the page.
Its parser infers type from design or depth. Seadrill cards supply type,
availability, ownership and a technical-sheet link. They contain no design
or depth to recover by changing the regex. Those page values remain unknown.
See the [site validation](rig-fleet-website-validation.md).

**Planning implications for #127**

- Preserve Noble's sourced ratings. The page and CSV differ for GreatWhite
  and Patriot. The CSV agrees with the PDF values in
  `raw/spec_pdfs/noble/extracted_specs.yaml` (retrieved 2026-07-12).
- All 17 Seadrill names and sheet URLs match
  `raw/spec_pdf_dimensions/seadrill.parquet` one-to-one. All 17 PDF records
  have design and depth. Review the designs against
  `raw/spec_pdfs/seadrill/manifest.yaml` and `extracted_specs.yaml`
  (retrieved 2026-07-13) before filling the CSV gaps. Preserve field sources.
- Include the WAR and PDF parquets in a full rebuild. The raw-only comparison
  below loses 21 names. In a separate in-memory check, applying
  `apply_hull_tables` to the deduplicated drilling rows with the packaged
  `curated/rig_hulls.csv` and `rig_name_links.csv` restored all 21. Of 2,459
  resulting rows, four lacked a vessel name and 40 normalized names occurred
  more than once. Coverage therefore became `NOT_EVALUATED`. Reconcile
  those identities before publishing or rebuilding the legacy BSEE binary.

The scripts in `scripts/vessel_fleet/` perform separate writes.
`collect_from_scrape.py` parses both captures into `raw/spec_details/`.
`fuse_and_deduplicate.py` rebuilds from raw parquets and hull tables.
`build_expanded_rig_fleet.py` converts curated parquet for `RigFleetLoader`.
The dry run below requires none of these writes.

## Revision history

| Revision | Date | Change and reason |
| --- | --- | --- |
| Initial | 2026-10-19 | Add a reproducible coverage assessment before curated replacement. |
| Vendor dry run | 2026-12-26 | Compare parsed pages directly with the curated CSV. |

## Scope and method

The default command reads raw parquet sources recursively, applies the fleet
deduplicator, selects drilling records and compares them with the curated
CSV. The vendor option instead parses the two pages in memory and keeps any
cross-vendor duplicate names visible. Neither mode writes fleet data.

For baseline names B and candidate names C, retained names are B intersect C,
added names are C minus B, and removed names are B minus C. The definitions come
from [Discrete Mathematics: An Open Introduction, third edition (2019),
section 0.3, Sets](https://discrete.openmathbooks.org/dmoi3/sec_intro-sets.html).
The replacement criterion follows the coverage-loss disclosure in PR #409:
any known removed name blocks replacement; no loss tolerance is assumed.
The normalization is the existing `dedup/normalizer.py` implementation.

Missing or empty inputs, unnamed rows and duplicate normalized names give
`NOT_EVALUATED` unless a nonempty candidate already demonstrates named-record
loss. An empty candidate remains `NOT_EVALUATED` because there is no replacement
to assess. Field presence is independent: callers select the required fields;
nulls, blank strings and nonfinite numbers count as missing, while zero counts
as present. Missing cells block that selected presence check. Without selected
fields, presence is `NOT_EVALUATED`. These are data checks without engineering
coefficients or acceptance limits.

## Snapshot findings

All paths in this section are relative to
`packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet/_data/`.
Counts are enumerations of those committed inputs at the baseline revision,
`648d6de46081ad98a06504a25ec8a222acbd41b1`.

| Observation | Count | Evidence |
| --- | ---: | --- |
| Baseline rows | 2,268 | `curated/drilling_rigs.csv` |
| Baseline distinct nonempty normalized names | 2,263 | Same CSV; normalization described above |
| Baseline unnamed rows | 5 | Same CSV |
| Vendor-only rows | 48 | `raw/spec_details/*.parquet`; source counts 31 + 17 |
| Vendor-only retained baseline names | 48 | Intersection with baseline names |
| Vendor-only removed baseline names | 2,215 | Set difference; 2,263 minus 48 |
| Vendor-only missing design cells | 17 | `RIG_DESIGN` in vendor-only inputs |
| Vendor-only missing water-depth rating cells | 17 | `WATER_DEPTH_RATING_FT` in vendor-only inputs |
| Vendor-only missing source-link cells | 0 | `DATA_SOURCE_URL` in vendor-only inputs |
| All raw rows | 2,568 | All `raw/*/**/*.parquet` inputs |
| All-source deduplicated drilling rows | 2,398 | Existing deduplicator, then drilling-category selection |
| All-source distinct named drilling records | 2,394 | Same candidate; normalization described above |
| All-source retained baseline names | 2,263 | Intersection with baseline names |
| All-source added names | 131 | 2,394 minus 2,263 |
| All-source removed baseline names | 0 | Set difference |
| All-source unnamed drilling rows | 4 | Same candidate |
| All-source missing design cells | 2,177 | `RIG_DESIGN` in candidate |
| All-source missing water-depth rating cells | 2,073 | `WATER_DEPTH_RATING_FT` in candidate |
| All-source missing source-link cells | 2,172 | `DATA_SOURCE_URL` in candidate |

The vendor-only coverage and selected field-presence checks are `BLOCKED`.
All-source name coverage is `NOT_EVALUATED` because unnamed rows remain; the
selected field-presence check is `BLOCKED`. Missing fields across historical
records are a completeness observation, not a newly imposed engineering limit.
No physical identity, design suitability or estimate is established.

## Status on main (2026-12-20)

The curated CSV has changed since the baseline revision; the raw inputs have not.
Both comparisons under "Reproduce" were checked again at `e44d6dab`.

| Observation | At `648d6de` | At `e44d6dab` |
| --- | ---: | ---: |
| Baseline rows | 2,268 | 2,329 |
| Baseline distinct nonempty normalized names | 2,263 | 2,324 |
| Vendor-only removed baseline names | 2,215 | 2,276 |
| All-source retained baseline names | 2,263 | 2,303 |
| All-source added names | 131 | 91 |
| All-source removed baseline names | 0 | 21 |
| All-source name coverage | `NOT_EVALUATED` | `BLOCKED` |

The other rows of the table above (raw rows, candidate rows, unnamed rows and
missing-field counts) are unchanged. The CSV change that added the 21 names
without a raw source is older than the earliest commit in a shallow clone and
was not traced to a pull request.

## Reproduce

Run from the repository root with the package dependencies installed.
Use the packaged data directory explicitly. The May path
`data/modules/vessel_fleet` is still the default in some collection scripts.

```sh
export PYTHONPATH=packages/worldenergydata-vessel_fleet/src:src
fleet=packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet/_data
python -m worldenergydata.vessel_fleet.quality.merge_readiness \
  --data-dir "$fleet" --vendor-scrapes \
  --required-field RIG_TYPE --required-field RIG_DESIGN \
  --required-field WATER_DEPTH_RATING_FT --required-field DATA_SOURCE_URL
```

The JSON report lists parsed rows by file in `source_rows`. Under `vendors`,
`matched_names` counts distinct matches and `curated_rows` counts all matching
rows. `parsed_fields` and `curated_fields` count missing cells separately.
The overall statuses compare the combined pages with the entire CSV and
check presence on the parsed pages. Both captures must yield records.
Omit `--vendor-scrapes` to assess all raw parquets instead. The historical
tables used the same fields except `RIG_TYPE`.

Command exit codes are interface choices: `0` means the explicit coverage and
presence checks passed, `2` means blocked or unreadable input, and `3` means a
check was not evaluated. Engineering validity always stays `NOT_EVALUATED`.
A nonzero exit for the stored snapshot is an expected assessment result.

## Verification and limits

Synthetic tests enumerate name intersections and differences independently in
their docstrings. They cover equal-size replacements that lose a name, case and
spacing normalization, missing or empty inputs, unnamed rows, duplicate names,
null and nonfinite cells, sparse columns, zero values, nested sources, missing
baseline files, unreadable inputs, category selection and deduplication. A byte
comparison before and after command execution proves input files are unchanged
and no files are created by the command.

This assessment ends before hull estimation, schema validation and persistence.
It uses the curated CSV as the baseline and does not establish CSV/parquet
agreement, stable physical identity, field-value preservation, provenance,
freshness, units, source rights or engineering validity. Name matches alone
cannot prove that two records describe the same physical unit. The
[fusion script](../../scripts/vessel_fleet/fuse_and_deduplicate.py) applies a
separate guard after hull enrichment. It checks either `RIG_NAME` or
`VESSEL_NAME` for losses. It can pass with duplicate or unnamed rows.
