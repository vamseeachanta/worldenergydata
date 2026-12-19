# Cited draft, displacement and water-depth rating for named floating rigs

Table: `packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet/_data/curated/floating_rig_cited_specs.csv`
Builder: `scripts/vessel_fleet/build_floating_rig_cited_specs.py` (`--check` compares the committed CSV with a fresh build)
Code: `worldenergydata.vessel_fleet.cited_specs`. Requested by digitalmodel issue #4872, rows 2, 3 and 7.

## What it holds

One row per value for 106 named floating rigs (71 drillships, 35 semisubmersibles).
The values come from the owners' own specification sheets. Each row gives the address,
the SHA-256 of the document, the date it was read and the section of the sheet.

| Field | Hulls with a used value |
|---|---|
| `operating_draft_m` | 78 |
| `displacement_t` | 71 |
| `water_depth_rating_ft` | 99 |
| `draft_condition_not_stated_m` (not an operating draft) | 6 |

| Owner sheets | Hulls | Date read |
|---|---|---|
| Transocean RigSpecs | 27 | 2026-07-12 |
| Noble rig summaries | 25 | 2026-07-12 |
| Valaris rig specifications | 14 | 2026-07-12 |
| Seadrill rig specifications | 16 | 2026-07-13 |
| Odfjell Drilling rig pages | 8 | 2026-07-13 |
| Stena Drilling technical specification sheets | 6 | 2026-07-13 |
| Saipem rig sheets | 4 | 2026-07-13 |
| COSL Drilling Europe technical briefs | 4 | 2026-07-13 |
| Vantage Drilling short specifications | 2 | 2026-07-13 |

The date read is the retrieval date in each owner's `manifest.yaml` under
`_data/raw/spec_pdfs/`. The sheets were not read again for this table. The owner
hosts cannot be reached from the session that built it. The extraction did not record
page numbers, so `LOCATOR` names the section of the sheet. The sheets are one or two pages.

## Licence and reuse

No owner sheet states a licence, and no extraction manifest records one. The table holds
factual specification values with their citations. It does not hold the sheets, which are
kept outside this repository and are not redistributed. Permission to redistribute the sheets
has not been established. A consumer should cite the owner sheet named in `SOURCE_URL`
for each value.

## Rules

- **Operating draft.** A draft is an operating draft only when the sheet labels it so.
  A draft that the extraction marks as a load-line draft goes to `draft_condition_not_stated_m`,
  and so does a draft with no stated condition.
- **Units.** `VALUE_AS_PRINTED` and `UNIT_AS_PRINTED` give the figure as the sheet prints it.
  `CONVERSION` says whether the sheet printed the metric figure, the extraction converted it,
  or this builder converted it (feet × 0.3048). A metre figure that the extraction did not
  keep is left blank, and the note says so.
- **Displacement.** Most sheets do not state the loading condition. Where a sheet does state it,
  `NOTE` gives it (for example, a COSL drilling condition with its transit figure).
- **Water-depth rating.** Printed qualifiers are kept in `NOTE`. Examples: Scarabeo 8, 600 m moored,
  a lower bound because the DP rating is not legible; Tungsten Explorer, 12,000 ft designed and 11,000 ft outfitted. Both rows are kept.
- **Sources that differ.** All rows are kept, and `USED` marks the row a consumer takes:
  1. If the rows agree, the first row is used.
  2. If one sheet prints a feet figure and a metric figure that differ by 0.15 m or less,
     the sheet's own metric figure is used. This applies to Deepwater Conqueror, Deepwater
     Invictus, and Dhirubhai Deepwater KG1 and KG2: 39.0 ft printed beside 12.0 m.
     If a sheet prints a designed rating and an outfitted rating, the outfitted rating is used,
     because it describes the rig as equipped. This applies to Tungsten Explorer: 11,000 ft is used.
  3. If different sheets disagree, the most recently read sheet is used. On a tie, the
     current owner's sheet is used.
  4. Otherwise no row is used and the field is left blank. Two hulls are left blank this way:
     Transocean Barents (75.0 ft printed beside 24.0 m) and Deepwater Orion (38.0 ft beside 12.0 m).

`drilling_rigs.csv` holds estimated values for some of these hulls with no source address.
Examples: Deepwater Poseidon, Proteus and Thalassa at 105,000 t, where the sheets give 104,000 t.
This table does not take those estimates.

## Joining to the study

A sheet issued under a former name is filed under its current hull through
`rig_name_links.csv`; `SHEET_NAME` keeps the name printed on the sheet. Noble GreatWhite is
filed under Noble Claus Bachmann this way. A BSEE rig name links to a hull through `rig_name_links.csv` (`RIG_NAME` → `HULL_NAME`).
`cited_specs.used_values()` gives one row per hull, with one column per field. The digitalmodel
riser fleet study copies `drilling_rigs.csv`. It picks these values up only once its refresh
reads this table, or once the values are written into `drilling_rigs.csv`. Neither is done here.

## Not established

- **Tensioner capacity.** No extracted sheet carries the riser tensioner rating, unit count or
  stroke, so this table has no row for any of them. Nothing here says whether a rating is per
  unit or for the whole system.
- **Riser interface link.** Linking `rig_riser_interface.wed_rig_name` (digitalmodel) to a named rig
  needs that tensioner data, so it is not done here.
- **Rigs without a public sheet.** Most of the 257 study rigs with no water-depth rating are older
  BSEE names. They have no owner sheet in this repository, and their fields stay blank.
