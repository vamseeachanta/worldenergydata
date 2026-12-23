# BSEE data dictionary: `current/`

Every column in each file under `current/`, as the files were on 18 December 2026.
Dates are month first. Units follow BSEE's field definitions; the files do not
state them.

**Read [what is wrong with these files](README.md#what-is-wrong-with-current) first.**
Other folders carry their own schema file.

Ten 100-row samples were deleted on 20 December 2026 because their rows joined
values from different wells (#2342): the three tables under `completions/`, the
two under `geology/`, `operations/cut_casings.csv`,
`operations/well_activity_open_hole.csv`, `operations/well_activity_remarks.csv`,
`production/production.csv` and `wells/well_tubulars.csv`. BSEE's column
definitions for them are on <https://www.data.bsee.gov>.

## `infrastructure/all_bsee_blocks.csv`

100 rows.

| Column | Meaning | Unit | Blank rows |
| --- | --- | --- | ---: |
| `BOTM_FLD_NAME_CD` | Field code at the bottom of the hole |  | 0 |

## `operations/ST_BP_and_tree_height.csv`

100 rows.

| Column | Meaning | Unit | Blank rows |
| --- | --- | --- | ---: |
| `SN_EOR` | Key of the end-of-operations report |  | 0 |
| `API_WELL_NUMBER` | 12-digit API well number |  | 0 |
| `WELL_NM_ST_SFIX` | Sidetrack number |  | 0 |
| `WELL_NM_BP_SFIX` | Bypass number |  | 0 |
| `SUBSEA_TREE_HEIGHT_AML` | Subsea tree height above the mudline | ft | 93 |

## `operations/well_activity_bop_tests.csv`

100 rows.

| Column | Meaning | Unit | Blank rows |
| --- | --- | --- | ---: |
| `BOP_TEST_DATE` | Date of the blowout preventer test |  | 47 |
| `RAM_TST_PRSS` | Ram test pressure | psi | 47 |
| `ANNULAR_TST_PRSS` | Annular test pressure | psi | 47 |
| `BUS_ASC_NAME` | Company name |  | 0 |
| `API_WELL_NUMBER` | 12-digit API well number |  | 0 |

## `operations/well_activity_summary.csv`

100 rows.

| Column | Meaning | Unit | Blank rows |
| --- | --- | --- | ---: |
| `WAR_START_DT` | Start of the report week |  | 0 |
| `WAR_END_DT` | End of the report week |  | 0 |
| `RIG_NAME` | Rig name |  | 8 |
| `API_WELL_NUMBER` | 12-digit API well number |  | 0 |
| `WELL_NAME` | Well name |  | 0 |
| `WELL_ACTIVITY_CD` | Activity code |  | 1 |
| `DRILLING_MD` | Measured depth at the report date | ft | 8 |
| `DRILL_FLUID_WGT` | Drilling fluid weight | lb/gal | 2 |

## `wells/well_data.csv`

57,533 rows, one per well number, rebuilt on 19 December 2026 from BSEE's borehole file (see `wells/well_data.manifest.json`). Columns are in BSEE's order.

| Column | Meaning | Unit | Blank rows |
| --- | --- | --- | ---: |
| `API_WELL_NUMBER` | 12-digit API well number |  | 0 |
| `WELL_NAME` | Well name |  | 0 |
| `WELL_NAME_SUFFIX` | Sidetrack and bypass code, for example ST00BP00 |  | 0 |
| `BOTM_LEASE_NUMBER` | Lease at the bottom of the hole |  | 0 |
| `BOTM_AREA_CODE` | Area code at the bottom of the hole |  | 0 |
| `BOTM_BLOCK_NUMBER` | Block number at the bottom of the hole |  | 0 |
| `COMPANY_NAME` | Operator |  | 0 |
| `WELL_SPUD_DATE` | Date drilling began |  | 1,062 |
| `BH_TOTAL_MD` | Total measured depth; `*****` in some rows | ft | 338 |
| `WELL_BORE_TVD` | True vertical depth; `*****` in some rows | ft | 346 |
| `WELL_TD_SS` | BSEE column, not described in the borehole file |  | 0 |
| `RKB_ELEVATION` | BSEE column, not described in the borehole file |  | 353 |
| `WELL_BP_ST_KICKOFF_MD` | Measured depth where a sidetrack or bypass starts | ft | 39,757 |
| `TOTAL_DEPTH_DATE` | Date total depth was reached |  | 1,123 |
| `BOREHOLE_STAT_DT` | Date of the status |  | 566 |
| `WELL_TYPE_CODE` | BSEE column, not described in the borehole file |  | 0 |
| `BOREHOLE_STAT_CD` | Borehole status code, for example PA = permanently abandoned |  | 0 |
| `CASING_CUT_CODE` | Casing cut code |  | 3,512 |
| `WATER_DEPTH` | Water depth | ft | 239 |
| `UNDWTR_COMP_STUB` | Underwater completion stub, Y or N |  | 1 |
| `SURF_LEASE_NUMBER` | Lease at the surface location |  | 0 |
| `SURF_LATITUDE` | Surface latitude | degrees | 2 |
| `SURF_LONGITUDE` | Surface longitude | degrees | 2 |
| `BOTM_LATITUDE` | Bottom-hole latitude; `*****` in some rows | degrees | 384 |
| `BOTM_LONGITUDE` | Bottom-hole longitude; `*****` in some rows | degrees | 384 |
| `REGION_CODE` | BSEE region: G Gulf of Mexico, P Pacific, A Atlantic, Y Alaska |  | 0 |

## `wells/well_directional_surveys.csv`

100 rows of two wells, committed as plain CSV since #2342 (it was a Git LFS pointer).

| Column | Meaning | Unit | Blank rows |
| --- | --- | --- | ---: |
| `API_WELL_NUMBER` | 12-digit API well number |  | 0 |
| `INCL_ANG_DEG_VAL` | Inclination, whole degrees | degrees | 0 |
| `INCL_ANG_MIN_VAL` | Inclination, minutes | arcminutes | 0 |
| `SURVEY_POINT_MD` | Station measured depth | ft | 0 |
| `WELL_N_S_CODE` | Direction quadrant, N or S |  | 0 |
| `DIR_DEG_VAL` | Direction within the quadrant, whole degrees | degrees | 0 |
| `DIR_MINS_VAL` | Direction within the quadrant, minutes | arcminutes | 0 |
| `WELL_E_W_CODE` | Direction quadrant, E or W |  | 0 |
| `SURVEY_POINT_TVD` | Station true vertical depth | ft | 0 |
| `DELTA_X` | Longitude offset of the station from the well's surface location (not from the previous station) | degrees | 0 |
| `DELTA_Y` | Latitude offset of the station from the well's surface location (not from the previous station) | degrees | 0 |
| `SURF_LONGITUDE` | Station longitude, despite the name: the well's surface longitude plus `DELTA_X` | degrees | 0 |
| `SURF_LATITUDE` | Station latitude, despite the name: the well's surface latitude plus `DELTA_Y` | degrees | 0 |

BSEE's survey point layout (https://www.data.bsee.gov/Main/HtmlPage.aspx?page=dirSurvPoints)
measures both deltas from the well's surface location. For well 177000002801 at MD 9,161 ft:
-93.59336565 + (-0.00435) = -93.59771565, printed as `SURF_LONGITUDE` -93.597716.

