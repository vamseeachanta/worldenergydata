# BSEE data

US offshore well, lease and production data from the Bureau of Safety and
Environmental Enforcement (BSEE) and the Bureau of Ocean Energy Management
(BOEM).

`current/wells/well_data.csv` was rebuilt on 19 December 2026 and is sound. The
ten samples in `current/` that joined values from different wells on one row
were deleted on 20 December 2026. See [what is wrong](#what-is-wrong-with-current).

## What is here

| Folder | Content | Use it for |
| --- | --- | --- |
| `borehole_status/` | Borehole status for selected leases, with source digests. See its [README](borehole_status/README.md) | Analysis |
| [Gulf uptime](gulf_uptime/README.md) | Producing days and uptime by water depth, tree and first observed production period | Analysis |
| `leases/` | Lease terms, owners and operators, with source digests. See its [README](leases/README.md) | Analysis |
| `atlas/2023/`, `atlas/2024/` | BOEM sands atlas: plays and chronozones | Analysis |
| `fieldreserves/` | Manifest and layout of the BOEM field reserves tables | Reference |
| `jackup_liftboat_activity/` | 38,492 weekly activity records for jackups and liftboats, 1997 to 2025. See `data_card.html` | Analysis |
| `paleowells/` | Wells with Lower Tertiary paleontology picks. See its [README](paleowells/README.md) | Analysis, after removing duplicates |
| `directional_survey_validation/` | One well's survey stations, used to check the well-path code | Tests |
| `series_basis/`, `borehole/`, `war/`, `rig_fleet/`, `directional_survey/` | Manifests only: digests and row counts of files kept outside git | Provenance |
| `current/wells/well_data.csv` | All 57,533 boreholes, one row per well number, as published by BSEE. Manifest: `well_data.manifest.json` | Analysis |
| `current/operations/` | Samples of 100 rows from BSEE's well activity files: weekly activity summary, BOP tests, sidetrack and bypass suffixes. Each row describes one well | Column names, file layout and tests |
| `current/infrastructure/all_bsee_blocks.csv` | 100 field codes, 22 distinct | Not for analysis |

Column names and units: [DATA_DICTIONARY.md](DATA_DICTIONARY.md).

## What is wrong with `current/`

Checked on 18 December 2026 against BSEE's `BoreholeRawData.zip` of the same day.

- **Ten tables carried the same 100 well numbers in the same order**, whatever
  they described: production, tubulars, completions, geology and others. A row
  did not describe one well; for example 98 of the 100 production rows were
  dated before their well's spud date. They were deleted on 20 December 2026
  (#2342, PRO-132); real rows need a download from BSEE. The audit is in
  `docs/audits/bsee-current-2026-12-20.md`. The three tables left under
  `operations/` are checked row by row against `well_data.csv` by
  `tests/unit/data_quality/test_bsee_current_one_well_per_row.py`.
- **`wells/well_data.csv` is rebuilt.** It holds the 57,533 rows and 26 columns of
  `mv_boreholes_all.txt` in BSEE's `BoreholeRawData.zip`, one row per well number,
  copied as published. The address, retrieval time and digests are in
  `wells/well_data.manifest.json`; rebuild it with
  `python scripts/bsee/rebuild_well_data.py`. BSEE writes `*****` in
  `BH_TOTAL_MD` and `WELL_BORE_TVD` where a depth does not fit its field; read it
  as missing. The file has no field name; `BOTM_FLD_NAME_CD` of the old table is
  gone. `REGION_CODE` is G (Gulf of Mexico), P (Pacific), A (Atlantic) or Y (Alaska).
- **`infrastructure/all_bsee_blocks.csv`** has field codes, not blocks, and 78 of
  its 100 rows are repeats.

`wells/well_directional_surveys.csv` holds 100 survey stations of two wells (77 and
23 stations). It was a Git LFS pointer until #2342 committed the real file (SHA-256
`e61de048...`, as in the ingest manifest). Its columns are in `DATA_DICTIONARY.md`.

## Get full data

```bash
python scripts/refresh_bsee_all.py
```

Sources: <https://www.data.bsee.gov> and <https://www.data.boem.gov>. US government
data, public domain. BSEE rebuilds the well files every day.

## Continual improvement

Track how often well, lease and production records still match after each
BSEE refresh. Keep dated source digests so revisions can be traced.
