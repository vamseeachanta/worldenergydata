# World field list of 2014

**Every value in these tables is of 2014** (snapshot 7 August 2014). None is
current, and none is a regulator's value.

| Table | Rows | What it holds |
|---|---:|---|
| [`world_fields_2014.csv`](world_fields_2014.csv) | 2,149 fields, 1,736 with a water depth, 84 countries | Key, name, other names, country, block, water depth (m), fluid, status with its date, discovery year, first production year, host type, check against public lists |
| [`world_facilities_2014.csv`](world_facilities_2014.csv) | 836 facilities | Key, name, host type, operator, country, block, water depth (m), fluid, status with its dates |
| [`world_fields_2014_depth_check.csv`](world_fields_2014_depth_check.csv) | 244 fields | Water depth against the regulator's value (Sodir, BOEM) |

Schema: [`../schema.yaml`](../schema.yaml). Built by
`scripts/field_development/build_world_fields_2014.py`.

## Origin

AceEngineer compiled these rows from public web pages. Every row cites its
page on subseaiq.com in `SOURCE_URL`, with the snapshot date 2014-08-07 in
`SNAPSHOT_DATE` and the page's own data date in `STATUS_AS_OF`.

The basis for publication is the owner's statement of 30 December 2026: "We
have abstracted the data. We have full rights. This has been obtained from
public websites over time." No licence from the website or anyone else is
claimed.

Only facts are kept. Descriptive text, capacity notes, development cost,
pictures and person names are left out. The host table, rigs, jackups,
country centroids, coverage summary and crosswalks stay withheld.

subseaiq.com did not answer on 30 December 2026, so the cited addresses do not
open today. Many pages are kept by the Internet Archive, for example
[project 720 as of 3 September 2014](http://web.archive.org/web/20140903011705/http://www.subseaiq.com/data/Project.aspx?project_id=720).
The project id in `SOURCE_PROJECT_ID` joins fields to facilities.

## Check against public lists

Fields were matched by name within a country, and by BOEM block in the US,
against the Sodir field and discovery lists, the BOEM field list, and the
worldenergydata world projects table (retrieved 29 December 2026).

| `CONFIRMATION` | Fields | Meaning |
|---|---:|---|
| `confirmed` | 282 | Matched to at least one public list |
| `later_phase_only` | 7 | Linked only to a later phase of a project; the field row covers the whole field |
| `doubtful` | 135 | A candidate was found but not accepted |
| `not_confirmed` | 1,725 | No candidate |
| **All** | **2,149** | |

Sodir covers Norway and BOEM the US Gulf only, so most fields elsewhere could
match only the world projects table. Not confirmed means not checked by a
public list. It does not mean wrong.

## Quality measure: water depth against the regulator

For 244 confirmed fields both the 2014 table and a regulator give a depth.

| Regulator | Fields | Within 5 % | Share |
|---|---:|---:|---:|
| Sodir (Norway) | 143 | 117 | 81.8 % |
| BOEM (US Gulf) | 101 | 87 | 86.1 % |
| **All** | **244** | **204** | **83.6 %** |

The median absolute difference is 1.05 %. The largest differences point to a
wrong 2014 depth or a wrong name match; they are listed, not corrected.

How the regulator's depth is read (`REGULATOR_BASIS`):

- **Sodir field**: the median positive `fclWaterDepth` of the field's
  [fixed facilities](https://factpages.sodir.no/en/facility/TableView/Fixed)
  (`fclBelongsToKind` = FIELD). This is our method, the one the Norway field
  table uses. 82 fields.
- **Sodir discovery**, where no field depth exists: `wlbWaterDepth` of the
  [discovery wellbore](https://factpages.sodir.no/en/wellbore/TableView/Exploration/All).
  61 fields.
- **BOEM**: `WDEP` in the
  [BSEE 2024 Atlas](https://www.data.bsee.gov/Main/GandG.aspx) sands table.
  BSEE's data fields sheet defines it as "the average water depth for all wells
  drilled in that field", in feet. Converted at 0.3048 m/ft. 101 fields.

Sodir data: Norwegian open government data, as the source registry
(`data/catalog/source-registry.yml`) records it. BSEE: US federal data; the
download page states no reuse licence. All three regulator
files were retrieved on 30 December 2026.

## Loading

`worldenergydata.field_development.subseaiq.load_subseaiq_fields()` reads
`world_fields_2014.csv` with no setting; `enrich_facilities=True` adds the
host type and operator from `world_facilities_2014.csv`. Setting
`WORLDENERGYDATA_OFFSHORE_ASSETS_DIR` or `WORLDENERGYDATA_PRIVATE_DATA_DIR`
selects a private catalog instead, as before.
