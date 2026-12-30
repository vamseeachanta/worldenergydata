# World field list of 2014

The 7 August 2014 snapshot covers 2,149 fields. After corrections, 1,735 have
a water depth and 414 have none. The field and facility records are historical.
The public-list matches and regulator comparison use later evidence.

| Table | Rows | What it holds |
|---|---:|---|
| [`world_fields_2014.csv`](world_fields_2014.csv) | 2,149 fields, 1,735 with a water depth, 83 nonblank country codes | Key, name, other names, country, block, water depth (m), fluid, status with its date, discovery year, first production year, host type, check against public lists |
| [`world_facilities_2014.csv`](world_facilities_2014.csv) | 836 facilities | Key, name, host type, operator, country, block, water depth (m), fluid, status with its dates |
| [`world_fields_2014_depth_check.csv`](world_fields_2014_depth_check.csv) | 241 fields | Water depth against the regulator's value (Sodir, BOEM) |

Schema: [`../schema.yaml`](../schema.yaml). Built by
`scripts/field_development/build_world_fields_2014.py`.

## Origin

AceEngineer compiled these rows from public web pages. Every row cites its
page on subseaiq.com in `SOURCE_URL`, with the snapshot date 2014-08-07 in
`SNAPSHOT_DATE` and the page's own data date in `STATUS_AS_OF`.

The [owner's decision of 30 December 2026](https://github.com/vamseeachanta/worldenergydata/issues/2954#issuecomment-8206602962)
allows publication of the abstracted 2014 field list. It supersedes the original
exclusion in issue #2954. It does not separately name the facility table.
The publication basis recorded for both tables is the owner's statement of
rights in the abstracted facts. No third-party licence is claimed.

Only facts are kept. Descriptive text, capacity notes, development cost,
pictures and person names are left out. The host table, rigs, jackups,
country centroids, coverage summary and crosswalks stay withheld.

The original pages and the archive example for project 720 could not be
verified. Treat the page addresses as historical identifiers. The compiled
inputs, full candidate links and original regulator downloads are unavailable
for independent reconstruction. The corrections below use the published rows.

Join on `SOURCE_PROJECT_ID`. Five facilities have no matching field project.
OGP-0204 and OGP-0206 share project 1591, OGP-0423 has project 382, and
OGP-0806 and OGP-0807 share project 1322. They supply no field enrichment.

## Corrections to the transcription

The builder applies these decisions by snapshot key. Sources were checked
on 30 December 2026.

| Key | Decision and evidence |
|---|---|
| OGF-0574 Diamond | Reject MC445. [BOEM](https://www.boem.gov/sites/default/files/boem-newsroom/Press-Releases/2009/press0505.pdf) places this discovery at Lloyd Ridge 370 in 9,975 ft of water (3,040.38 m). Keep the historical 3,042 m and leave the regulator ID blank. |
| OGF-2031 Verdande | Reject later project, field and discovery links. The [PL484 report](https://factpages.sodir.no/pbl/licence_status_reports/4921632_Relinquishment_report_PL_484.pdf#page=6) identifies dry well 6608/10-16 in 2014. [Discovery 28975188](https://factpages.sodir.no/en/discovery/PageView/All/28975188) dates to 2017 and well 6608/10-17 S. |
| OGF-0531 Dahoma | [Tullow](https://www.tullowoil.com/media/press-releases/dahoma-1-exploration-well-results/) reports 1,564 m of water and 4,390 m total drilled depth. Replace 4,390 with 1,564 m. |
| OGF-1485 Oki East | [ERHC](https://www.sec.gov/Archives/edgar/data/799235/000114036110001461/ex99_1.htm) reports 6,800 ft of water (2,072.64 m) and 12,600 ft total (3,840.48 m). Replace 3,840 with 2,072.64 m. |
| OGF-0058 Alvheim | Withhold the original 410 m. [Sodir](https://factpages.sodir.no/en/field/pageview/all/2845712) gives a range of 120–130 m. Leave the scalar blank and omit the comparison. |
| OGF-0022 and OGP-0006 Aje | Change Niger (NE) to Nigeria (NG) for [OML 113](https://www.panoroenergy.com/wp-content/uploads/2023/12/Information-Memorandum-Panoro-Energy-ASA.pdf#page=32). The original discovery year 1996 remains uncertain because Panoro reports 1997. |
| OGF-0943 Huna | Change US to Brazil (BR) for [BM-C-42](https://journal.jogmec.go.jp/content/300521100.pdf#page=5). |
| OGF-0502 Crawford | Change discovery year 2007 to 1975. The [UK Department of Energy register](https://escoe-website.s3.amazonaws.com/wp-content/uploads/2023/03/02112231/Development-of-the-Oil-Gas-Resources-of-the-UK-1984.pdf#page=55) dates discovery on P.209 to April 1975. |

## Check against public lists

Fields were matched by name within a country, and by BOEM block in the US,
against the Sodir field and discovery lists, the BOEM field list, and the
worldenergydata world projects table (retrieved 29 December 2026).

| `CONFIRMATION` | Fields | Meaning |
|---|---:|---|
| `confirmed` | 280 | Matched to at least one public list |
| `later_phase_only` | 7 | Linked only to a later phase of a project; the field row covers the whole field |
| `doubtful` | 137 | A candidate was found but not accepted |
| `not_confirmed` | 1,725 | No candidate |
| **All** | **2,149** | |

Sodir covers Norway and BOEM the US Gulf only, so most fields elsewhere could
match only the world projects table. Not confirmed means not checked by a
public list. It does not mean wrong.

## Quality measure: water depth against the regulator

For 241 confirmed fields both the 2014 table and a regulator give a depth.

| Regulator | Fields | Within 5 % | Share |
|---|---:|---:|---:|
| Sodir (Norway) | 141 | 116 | 82.3 % |
| BOEM (US Gulf) | 100 | 87 | 87.0 % |
| **All** | **241** | **203** | **84.2 %** |

The median absolute published difference is 1.0 %. A match confirms identity
only. Verify the depth independently before using it in engineering work.
The comparison divides catalogue minus regulator depth by regulator depth.
The 5 % boundary is inclusive and uses the unrounded regulator measurement.
Blank, nonpositive, malformed and nonfinite depths are excluded.

How the regulator's depth is read (`REGULATOR_BASIS`):

- **Sodir field**: the median positive `fclWaterDepth` of the field's
  [fixed facilities](https://factpages.sodir.no/en/facility/TableView/Fixed)
  (`fclBelongsToKind` = FIELD). This is our method, the one the Norway field
  table uses. 80 fields.
- **Sodir discovery**, where no field depth exists: `wlbWaterDepth` of the
  [discovery wellbore](https://factpages.sodir.no/en/wellbore/attributes).
  61 fields.
- **BOEM**: `WDEP` in the
  [BSEE 2024 Atlas](https://www.data.bsee.gov/Main/GandG.aspx) sands table.
  The recorded WDEP definition (assumed here) is average water depth
  across the field's wells in feet. Converted at 0.3048 m/ft. 100 fields.

Sodir data: Norwegian open government data, as the source registry
(`data/catalog/source-registry.yml`) records it. BSEE: US federal data; the
download page states no reuse licence. All three regulator
files are recorded as retrieved on 30 December 2026.

## Loading

`worldenergydata.field_development.subseaiq.load_subseaiq_fields()` reads
`world_fields_2014.csv` with no setting; `enrich_facilities=True` adds the
host type and operator from `world_facilities_2014.csv`. Setting
`WORLDENERGYDATA_OFFSHORE_ASSETS_DIR` or `WORLDENERGYDATA_PRIVATE_DATA_DIR`
selects a private catalog instead, as before.

The default BSEE crosswalk selects 318 US Gulf rows by recognized block
area or lease. Three lack a parsed numeric key (High Island A5, Louisiana
State 340 and Mississippi 431). An explicit `US_GOM_FLAG` takes precedence.
Set `gom_only=False` to retain all geographic regions.

## Continual improvement

Verify uncertain depths against independent well records and retain dated
regulator inputs with checksums for reproducible comparisons.
