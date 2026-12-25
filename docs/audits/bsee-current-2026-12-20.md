# BSEE `current/` tables after the well table rebuild (PRO-132, #2342)

`data/modules/bsee/current/wells/well_data.csv` was rebuilt from BSEE's borehole
file by #2386: 57,533 rows, one per well number. This audit checks main
(105813f) against each step of #2342 and its comments. Nothing was downloaded;
the rebuilt well table is the reference for every check.

## Status of each table

A row "describes one well" when its well number is in `well_data.csv`, its well
name or name suffix agrees, and its depths and dates fit that well. The checks
are in `tests/unit/data_quality/test_bsee_current_one_well_per_row.py`; the
counts for the deleted tables come from the same comparisons run once on main.

| Table | Rows | Finding on main | Action |
|---|---:|---|---|
| `production/production.csv` | 100 | 98 rows dated before the well's spud date; no volumes | deleted |
| `operations/cut_casings.csv` | 100 | 96 casing cuts dated before spud | deleted |
| `operations/well_activity_open_hole.csv` | 100 | 64 logs before spud or below the well's total MD | deleted |
| `operations/well_activity_remarks.csv` | 100 | 15 activity reports after the well's permanent abandonment | deleted |
| `wells/well_tubulars.csv` | 100 | 13 casings set below the well's total MD | deleted |
| `completions/completion_perforations.csv` | 100 | 13 perforations below total MD | deleted |
| `completions/completion_summary.csv` | 100 | 100 completion area/blocks differ from the well's bottom-hole area/block | deleted |
| `completions/completion_properties.csv` | 100 | 97 completions more than 10 km from the bottom hole (median 172 km) | deleted |
| `geology/geology_markers.csv` | 100 | 47 markers below total MD | deleted |
| `geology/hydrocarbon_bearing_interval.csv` | 100 | 19 intervals below total MD | deleted |
| `data/modules/fieldecon/enhanced/wells/well_data_enhanced.csv` | 57,281 | copy of the old well table; 57,181 rows without a well number | deleted |
| `wells/well_data.csv` | 57,533 | rebuilt by #2386; one row per well number | kept |
| `operations/well_activity_summary.csv` | 100 | names agree for 100 rows; earliest activity 1 day before spud | kept, tested |
| `operations/well_activity_bop_tests.csv` | 100 | earliest test 1 day before spud | kept, tested |
| `operations/ST_BP_and_tree_height.csv` | 100 | sidetrack and bypass suffixes agree for 100 rows | kept, tested |
| `infrastructure/all_bsee_blocks.csv` | 100 | field codes, 22 distinct; no well number | kept; not a well table |
| `wells/well_directional_surveys.csv` | 3 lines | Git LFS pointer, not data | kept; needs a download |

Table 1. Tables under `bsee/current/` and the FieldEcon copy, with the action taken.

The ten samples carried the same 100 well numbers in the same order. Their well
names agree with BSEE for 82 of 100 rows, so a name check alone does not expose
them; the depth, date and location comparisons do.

## Readers

- **Catalogs.** `data/catalog.yaml`, `data/catalog/data-catalog.yml`, the BSEE and
  FieldEcon `schema.yaml` and `_metadata.json` no longer list the deleted files; totals
  are reduced by 11 datasets and 4,710,394 bytes.
- **Dashboard.** `load_production_data` reads `production/production.csv`. The
  sample had no volume columns, so the loader already refused it; it now reports
  the file as not found, with the same configuration message.
- **`notebooks/quickstart_bsee.py`.** The production section read the sample; it
  now states that the repository holds no production volumes.
- **FieldEcon copy.** No package code read it. `scripts/fieldecon/fieldecon_enhance_bsee_data.py`
  wrote it and imports a module path that no longer exists.
- Legacy migration scripts under `scripts/bsee/migration/` and
  `scripts/bsee_migration/` name the old files in path maps; they do not read them.

## Downloads needed

Real rows for the ten deleted tables require BSEE's well files (completions,
geology, casing, activity remarks, open-hole logs, tubulars and the OGOR
production files). `wells/well_directional_surveys.csv` requires the real file
from this repository's Git LFS storage (7,931 bytes, digest in the ingest
manifest), plus the `.gitattributes` line given in #2342; its strict xfail stays.

Update, 22 December 2026: the real survey file is committed (digest `e61de048...`
matches), with the `.gitattributes` line. The strict xfail is removed and
`tests/unit/data_quality/test_bsee_current_one_well_per_row.py` checks that each
well's first station sits at its surface location and no station is deeper than
its total MD.

## Notebooks and report on the rebuilt table

All three run on the rebuilt table. Numbers that changed between the old table
(57,281 rows, at 53843f7, before #2386) and the rebuilt one:

`notebooks/quickstart_bsee.py`:

- wells loaded 57,281 -> 57,533; columns 19 -> 26;
- rows with a water depth 100 -> 57,294; parsed spud dates 100 -> 56,471;
- water-depth classes (0-500, 500-1,000, 1,000-5,000, 5,000-15,000 ft):
  25/3/44/28 -> 49,811/1,644/4,322/1,433. The markdown said deepwater wells
  dominate; it now gives these counts and the 1,134 of 1,754 wells spudded since
  2015 in more than 1,000 ft;
- top operator by well count: GOM Shelf LLC (22) -> Apache Corporation (3,014).

`notebooks/lease_npv_walkthrough.py` (already adapted by #2386):

- BSEE wells loaded 57,281 -> 57,533;
- DEV_SYSTEM counts: unknown 57,181, subsea15 57, dry 25, subsea20 18 ->
  dry 49,894, subsea15 6,437, subsea20 963, unknown 239;
- target well: field ST228, W & T Offshore, 8,710 ft water, spud 10/7/1999,
  8,616 ft MD -> lease G10496, Murphy Exploration & Production, 10,141 ft water,
  spud 8/2/2008, 14,315 ft MD;
- the development system stays subsea20, so the NPV, MIRR and payback lines are
  unchanged;
- the BSEE citation date read 2026-03-15; it now reads the manifest's retrieval
  date, 2026-12-19.

`scripts/decommissioning/build_pa_liability_wave.py`
(`reports/decommissioning/pa_liability_wave.csv` and `.html`, rebuilt):

| Quantity | Old table | Rebuilt table |
|---|---:|---:|
| Boreholes | 57,281 | 57,533 |
| Forward P&A population (TA + COM) | 8,161 | 7,219 |
| Temporarily abandoned (TA) | 3,288 | 3,019 |
| Completed/open (COM) | 4,873 | 4,200 |
| Permanently plugged (PA) | 30,400 | 31,359 |
| Latent liability floor at $8M/well | $65.3B | $57.8B |
| Liability range (base to shelf) | $65.3B to $72.6B | $57.8B to $64.2B |
| TA liability at base | $26.3B | $24.2B |
| Rows with a water depth | 100 | 57,294 |
| Deepwater reference depth and per-well cost | 1,209 m, $26.1M | 1,034 m, $23.5M |

Table 2. Decommissioning report figures before and after the rebuild.

Per-decade counts are in the committed CSV. The script took the deepwater
reference as the median of every row with a depth; over the rebuilt table that
median is 45 m, a shelf depth. It now takes the median of rows at 1,000 ft or
more, the BOEM deepwater threshold. The text no longer says that only 100 rows
carry a depth; the report still prices every well at the GoM base, and per-well
depth pricing is not applied.
