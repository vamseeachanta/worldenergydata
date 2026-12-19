# BSEE data

US offshore well, lease and production data from the Bureau of Safety and
Environmental Enforcement (BSEE) and the Bureau of Ocean Energy Management
(BOEM).

**Do not use `current/` for analysis.** Eleven of its tables join values from
different wells on one row. See [what is wrong](#what-is-wrong-with-current).

## What is here

| Folder | Content | Use it for |
| --- | --- | --- |
| `borehole_status/` | Borehole status for selected leases, with source digests. See its [README](borehole_status/README.md) | Analysis |
| `leases/` | Lease terms, owners and operators, with source digests. See its [README](leases/README.md) | Analysis |
| `atlas/2023/`, `atlas/2024/` | BOEM sands atlas: plays and chronozones | Analysis |
| `fieldreserves/` | Manifest and layout of the BOEM field reserves tables | Reference |
| `jackup_liftboat_activity/` | 38,492 weekly activity records for jackups and liftboats, 1997 to 2025. See `data_card.html` | Analysis |
| `paleowells/` | Wells with Lower Tertiary paleontology picks. See its [README](paleowells/README.md) | Analysis, after removing duplicates |
| `directional_survey_validation/` | One well's survey stations, used to check the well-path code | Tests |
| `series_basis/`, `borehole/`, `war/`, `rig_fleet/`, `directional_survey/` | Manifests only: digests and row counts of files kept outside git | Provenance |
| `current/` | Samples of 100 rows, and a borehole table without well numbers | Column names and file layout only |

Column names and units: [DATA_DICTIONARY.md](DATA_DICTIONARY.md).

## What is wrong with `current/`

Checked on 18 December 2026 against BSEE's `BoreholeRawData.zip` of the same day.

- **Eleven tables carry the same 100 well numbers in the same order**, whatever
  they describe: production, tubulars, completions, perforations, geology and
  others. The well number comes from one list and most other columns from
  another. A row does not describe one well.
- **`wells/well_data.csv`** has 57,281 rows, and 57,181 of them have no well
  number, name, water depth, surface latitude or spud date. In the 100 rows that
  do, dates, depths, longitude and bottom-hole position belong to other wells:
  none of the 100 matches BSEE.
- The other columns of `well_data.csv` (`WELL_BORE_TVD`, `BOREHOLE_STAT_CD`,
  `BOREHOLE_STAT_DT`, `SURF_LONGITUDE` and the bottom-hole position) come from
  real boreholes. Counts by status or year are usable. Anything per well is not.
- **`production/production.csv`** has no volumes, only well numbers and dates.
- **`infrastructure/all_bsee_blocks.csv`** has field codes, not blocks, and 78 of
  its 100 rows are repeats.

`wells/well_directional_surveys.csv` is a Git LFS pointer, not data, so a plain read
fails. The real file has 100 survey stations of two wells and is sound. Its columns
are in `DATA_DICTIONARY.md`.

## Get full data

```bash
python scripts/refresh_bsee_all.py
```

Sources: <https://www.data.bsee.gov> and <https://www.data.boem.gov>. US government
data, public domain. BSEE rebuilds the well files every day.
