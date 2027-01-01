# worldenergydata-vessel_fleet

`vessel_fleet` domain of the **worldenergydata** namespace, carved out as a uv
workspace member (ADR 0001 Phase 2 — domain-package split, batch 4, #529).

Importable transparently as `worldenergydata.vessel_fleet` once the workspace
is installed (`uv sync --all-extras`). Depends on `worldenergydata-core` for
the shared `worldenergydata.common` layer.

See [drilling riser CSV validation](docs/drilling-riser-csv.md) for the input
contract, rejection behavior and a worked example of correcting malformed data.

## Data relocation (option (i) — data travels with the package)

The curated dataset (construction vessels, drilling rigs, riser components;
~0.7 MB) ships INSIDE this member at `worldenergydata/vessel_fleet/_data/` and
is resolved package-relative by the loaders and `FleetRouter`. This makes the
domain self-contained — no repo-root or external data mount is required — and
the data ships in the built wheel.

## Corrections to the rig table

`data/rig_spec_corrections.yml` records the reason and source for each rig correction.
For Pacific Bora, `FLEXJOINT_ANGLE_RATING_DEG` is the maximum deflection from
centre of the lower flex joint in the [2016 rig specification](https://www.sec.gov/Archives/edgar/data/937136/000110465917013824/a16-23818_1ex10d1.htm)
(attachment A1, E.3.3 and E.5.3). It describes the listed hardware only.
The sheet does not establish a current operating limit. Blank ratings are unknown.

After any rebuild of `drilling_rigs`, run `python scripts/vessel_fleet/apply_rig_corrections.py`. It also
lists rows that still contradict themselves: a type that does not fit the hull, a hull too small to float a
rig, or a depth rating below the recorded depth. One row is left: `NOBLE PHOENIX` is typed
semisubmersible with ship-shaped dimensions, and no source was found for either.

## Draft conditions

### Plan-lite

- Source labels: populate the load-line field only when the specification
  explicitly labels that condition. Keep operating and transit drafts distinct;
  an unqualified draft does not establish a load-line or operating condition.
- Compatibility: retain the legacy raw key for existing consumers, preserve
  every original extracted value and metadata item, and keep the existing
  one-decimal metre rounding. A separately stated operating draft takes
  precedence over the load-line compatibility alias.
- Validation: check source-label parsing, schema serialization and ingestion
  with the focused parser and source-PDF tests. Use manifest digests to verify
  public PDF fixtures and parsed-YAML comparison to restrict extraction changes
  to additive load-line fields. Existing curated datasets are not regenerated.

### Field behavior and provenance

`RAW_DRAFT_LOAD_LINE_FT` identifies a draft labelled as load line in
the source specification, subject to the transcription limitation below.
The parser, packaged extractions and spec-ingestion
script preserve this field. For these values, `RAW_DRAFT_OPERATING_FT` remains
as a deprecated compatibility alias. Other layouts still use the legacy key
for explicitly stated operating drafts; an older unqualified draft also retains
that key. Its name alone does not establish the draft condition.

`DRAFT_M` retains the existing source-condition value rounded to one decimal.
For a load-line record it describes load-line draft, not operating draft. A
separately stated operating draft takes precedence for `DRAFT_M` and the legacy
operating key. Transit drafts remain under `RAW_DRAFT_TRANSIT_FT`.

When ingestion receives `DRAFT_M`, it replaces `RAW_DRAFT_LOAD_LINE_FT` with
the supplied value or `None` if the key is absent, in both raw output and
curated updates. Alias matching applies only to curated updates. A curated
update supplying neither draft field preserves the existing pair.

During source-priority fusion, the winning non-`None` `DRAFT_M` and its
`RAW_DRAFT_LOAD_LINE_FT` come from the same record, including a missing or
explicitly `None` condition. Later equal-priority drafts win; a record without
a draft cannot relabel the winning pair.

The two `image_transcription` records carrying the added load-line field are
classified provisionally by analogy with sister records. Their individual
source-page labels have not been independently verified; `--reparse` skips
image transcriptions. Their classification requires source-page confirmation
before engineering use and is not covered by the text-parser regression.

The committed load-line example contains a draft of 21.9 ft, rounded to
6.7 m. Its public specification URL and document digest are recorded in the
[source manifest](src/worldenergydata/vessel_fleet/_data/raw/spec_pdfs/borr/manifest.yaml).
The regression tests select that extraction by its manifest digest and check
its preservation through schema serialization and ingestion; the value does
not establish draft in an operating condition.

`SpecPdfCollector(name="...", owner="...", cache_dir=DEFAULT_SPEC_CACHE_DIR)`
keeps each downloaded spec PDF under
`data/modules/vessel_fleet/.local/spec_cache/` (ignored by git; the path is
relative to the working directory, so run from the repository root), named by
the SHA-256 of its URL. An entry is reused while it is at most 30 days old
(`SPEC_CACHE_TTL_DAYS`, 2,592,000 s, equality included) and downloaded again
once it is older. Empty or failed downloads are not cached, raise, and are
logged and skipped by `collect_from_urls`. Without `cache_dir` every call
downloads, as before.

## Liftboats and public incidents

[The liftboat database](LIFTBOATS.md) adds sourced technical observations,
an explicit crosswalk of historical seed names, and public NTSB/BSEE incident
records. `LiftboatLoader` is available from `worldenergydata.vessel_fleet`.
Unreported values remain blank; source URLs, terms, retrieval timestamps and
document digests are recorded in the packaged manifest. USCG report access and
identity gaps are documented alongside the data.

## Riser classes, bundles and buoyancy OD ratio

The additive riser fields address [the riser catalog issue](https://github.com/vamseeachanta/worldenergydata/issues/1138).
`RiserJointSchema.RISER_CLASS` and `RiserJointEntry.riser_class` accept
`drilling`, `lift` (including mining/hydraulic lift), or `production`. Missing
class values default to `drilling`. Existing CSV rows and component identifiers
are unchanged. `COMPONENT_TYPE=riser_joint` describes the joint independently
of its class; a lift record does not require a BOP or kill/choke lines.

`OD_IN`, `ID_IN` and `WALL_THICKNESS_IN` remain main-tube dimensions.
Optional `AUXILIARY_LINES` is a JSON array in CSV, or a list in the schema,
with one object per strapped line. Each object requires `function`, `od_in`
and `wall_thickness_in`; the latter dimensions are inches, finite and positive.
A hollow circular line requires `2 * wall_thickness_in < od_in`, from
`ID = OD - 2 * wall`. This is a geometric identity, not a code limit.
Empty cells mean no auxiliary lines are recorded, rather than proof that none
are installed. Geometry, functions, operating depth, internal medium and erosion
duty require source records; no mining equipment data is inferred from drilling
equipment. No new qualified lift or production records are supplied here.

`DrillingRiserLoader.get_riser_joint_entries(riser_class=None)` validates and
returns typed joint entries, optionally filtered by class. Existing tabular
methods retain their original columns and behavior. Signed submerged weight
is retained: negative values represent net uplift.

### Worked example: catalog OD ratio

Inputs below come from the packaged `drilling_riser_components.csv`, component
`RJ-21-75-BUOY`: main OD = 21 inches, buoyancy OD = 49 inches, and coverage
= 100 percent. The definition in the linked issue is
`buoyancy_od_ratio = buoyancy_od_in / od_in`; both diameters use the same unit.
Independent hand calculation: `49 / 21 = 7 / 3`. Displayed to one decimal,
the answer is **2.3**. The model retains full calculation precision.

```python
from worldenergydata.vessel_fleet import DrillingRiserLoader

joints = DrillingRiserLoader().get_riser_joint_entries("drilling")
joint = next(row for row in joints if row.component_id == "RJ-21-75-BUOY")
print(f"{joint.buoyancy_od_ratio:.1f}")  # 2.3
```

The loader regression checks every buoyed joint against hand calculations from
the committed rows: `49/21`, `44/18.75 = 176/75`, and `55/24`.
The observed minimum is `55/24` and maximum is `176/75`, across the five buoyed
rows in this revision. That range describes this catalog, not an industry band
or an acceptance limit. Missing, nonfinite or nonpositive diameters/coverage,
and bare joints, return `None` rather than a numerical assessment.

The ratio uses the main-tube OD even for a bundle. It does not establish a bare
bundle envelope, connection envelope, minimum handling clearance, depth rating,
foam qualification, tension capacity or erosion allowance. Those assessments
are **NOT_EVALUATED**; they require layout, equipment geometry, operating loads,
material data and governing criteria supplied by the consumer.

### Grade vocabulary and source limits

`GRADE` preserves source text. The catalog mixes X-80 line-pipe designations
with G105/S135 drill-pipe designations. They are not interchangeable material
specifications. The [API 2025 Publications Catalog](https://www.api.org/-/media/files/publications/2025-catalog/2025_pubs%20catalog.pdf),
Tubular Goods entries, identifies API Spec 5L, *Line Pipe*, 46th edition (2018),
and API Spec 5DP, *Drill Pipe*, 2nd edition (2020). The public catalog supports
the specification distinction; it supplies no material qualification for these
records. No yield strength, allowable stress or grade conversion is assigned.
Consumers require the applicable specification edition and material certificate
before engineering use. The packaged data is the basis of the ratio example,
not independent certification of the original catalog dimensions.

## Rig owners after mergers

Spec sheets name the owner on the day they were read. Closed deals since then
are in `data/rig_ownership_events.yml`, one sourced event per deal, and
`ownership.apply_ownership` applies them. `selection.load_spec_fleet()` returns
today's owner in `OWNER` and the spec-sheet contractor in `SPEC_SHEET_OWNER`.

To record a deal, add an event and run
`python scripts/vessel_fleet/apply_rig_ownership.py`, then
`python scripts/vessel_fleet/build_rig_selector.py`.

## One hull per rig

BSEE lists the same rig under several names. `DIAMOND OCEAN BLACKHAWK` and
`Noble BlackHawk` are one drillship. Two tables in `_data/curated/` sort this out:

| File | One row is |
| --- | --- |
| `rig_hulls.csv` | One hull: type, IMO number, owner, status, and a source for each |
| `rig_name_links.csv` | One name in `drilling_rigs`: its hull, or the reason it has none |

`rig_hulls.apply_hulls` copies owner, status, IMO number and `HULL_NAME` onto
`drilling_rigs`. The ownership script above runs it too, and adds a row for any
listed hull the table lacks.

- Every rig reported to BSEE since 2015 has a hull or a stated reason. Older
  names are linked only when they match a listed hull.
- `RIG_STATUS` is the status in the cited source on `STATUS_DATE`. `contracted`
  means a firm contract now or ahead. `active_fleet` means the owner lists the
  rig without saying more. `left_fleet` means the rig is gone from the owner's
  list and no sale was sourced.
- For `sold`, `retired` and `left_fleet`, `OWNER` is the last sourced owner.
- `OWNER_BASIS` says how the owner is known. `name_on_regulator_record` is the
  weakest: the owner is inferred from the rig name.
- IMO numbers come from the DNV register, the US Coast Guard or VesselFinder.
  A blank means none was found.
- `RIG_TYPE` in `rig_hulls.csv` follows the owner. BSEE types in
  `drilling_rigs` are unchanged and sometimes wrong: it calls some drillships
  jackups.
- `OPERATOR` in `drilling_rigs` is still empty.
