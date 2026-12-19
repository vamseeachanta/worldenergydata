# Subsea equipment tables

| File | Rows | Content | Fit for |
| --- | ---: | --- | --- |
| `curated/manifold_suppliers.csv` and `.parquet` | 10 | Subsea manifold suppliers, each with source links, collected 21 June 2026 | Market context |
| `curated/mooring_components.csv` | 0 | Header only: chain, rope and connector columns | Nothing yet |
| `curated/rigid_jumper_specs.csv` | 0 | Header only: rigid jumper pipe size and rating columns | Nothing yet |
| `unverified/mooring_components_UNVERIFIED.csv` | 12 | Rows moved out of the curated table, each with its reason | Not for use |
| `unverified/rigid_jumper_specs_UNVERIFIED.csv` | 4 | Rows moved out of the curated table, each with its reason | Not for use |

## Why the two component tables are empty (issue #2343)

Every row was checked on 19 December 2026. A row stays in a curated table only if
its source names a document with an address, page and retrieval date, and its
values pass a simple physical bound. No row met the first condition.

**Rigid jumpers (14 rows: 0 kept, 4 moved, 10 removed).** The bound is the
pressure at which the pipe wall yields, `2 x SMYS x wall / outside diameter`
(hoop force balance, the same relation as
`worldenergydata.bsee.pipeline_screening.estimate_wall`), with SMYS read from the
API 5L grade name (X-52 = 52,000 psi, X-60 = 60,000 psi, X-65 = 65,000 psi). A
rating at or above that pressure cannot be true for the stated pipe.

- Removed, rating at or above yield pressure: `RJ-08-NOV-10K`, `RJ-08-HYD-15K`,
  `RJ-10-CAM-5K`, `RJ-10-NOV-10K`, `RJ-10-HYD-15K`, `RJ-12-CAM-5K`,
  `RJ-12-NOV-10K`, `RJ-12-HYD-15K`, `RJ-08-CAM-10K`, `RJ-10-CAM-10K`
  (ratio of rating to yield pressure 1.03 to 1.54).
- Moved, below yield pressure but no checkable source: `RJ-06-CAM-5K`,
  `RJ-06-CAM-10K` (0.98 of yield pressure), `RJ-08-CAM-5K`, `RJ-06-NOV-5K`.

**Mooring components (14 rows: 0 kept, 12 moved, 2 removed).**

- Removed: the two anchors, `MC-AN-VLA-15` and `MC-AN-SEPLA-20`. `SIZE_MM` holds
  the anchor mass in kilograms (15,000 and 20,000), not a size, and `MBL_KN` is
  that mass times g/10 (14,710 and 19,620), a weight conversion, not a break load.
- Moved, no checkable source: 6 chains, 3 wire ropes, 2 polyester ropes and
  1 H-link connector. Chain break loads are not checked: no chain-grade break-load
  formula with its source is in this repository. The connector's weight is given
  per metre, which does not fit a single connector.

Removed rows are not kept anywhere in the tree; they are in git history before
this change. Nothing was replaced by an estimate.

## Who read the tables

- `src/worldenergydata/field_development/integrations.py` (`hardware_picks`) now
  finds no jumper or mooring pick and says so in its note.
- `src/worldenergydata/field_development/equipment_3d.py`
  (`build_jumper_from_catalog`) finds no catalog jumper; `build_jumper_solid`
  still builds from a spec you supply.
- `scripts/demo/_mooring_live.py` stops with "no chain components" until a
  sourced chain row is added.

No loader reads `unverified/` by default. To add a row back, cite a public
document with its address, page and retrieval date and keep the yield-pressure
test in `tests/unit/subsea/test_component_bounds.py` passing.

Units are in the column names: `_IN` inches, `_FT` feet, `_KIPS` thousand pounds,
`_PSI`, `_MM`, `_KN`, `_KG_PER_M`.

Loaders: `worldenergydata.subsea`.
