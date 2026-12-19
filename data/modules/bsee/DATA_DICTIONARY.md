# BSEE data dictionary: `current/`

Every column in each file under `current/`, as the files were on 18 December 2026.
Dates are month first. Units follow BSEE's field definitions; the files do not
state them.

**Read [what is wrong with these files](README.md#what-is-wrong-with-current) first.**
Other folders carry their own schema file.

## `completions/completion_perforations.csv`

100 rows.

| Column | Meaning | Unit | Blank rows |
| --- | --- | --- | ---: |
| `API_WELL_NUMBER` | 12-digit API well number |  | 0 |
| `WELL_NAME` | Well name |  | 0 |
| `PERF_TOP_MD` | Top of perforations, measured depth | ft | 0 |
| `PERF_BOTM_TVD` | Base of perforations, true vertical depth | ft | 0 |
| `PERF_TOP_TVD` | Top of perforations, true vertical depth | ft | 0 |
| `PERF_BASE_MD` | Base of perforations, measured depth | ft | 0 |

## `completions/completion_properties.csv`

100 rows.

| Column | Meaning | Unit | Blank rows |
| --- | --- | --- | ---: |
| `API_WELL_NUMBER` | 12-digit API well number |  | 0 |
| `COMP_LATITUDE` | Completion latitude | degrees | 0 |
| `COMP_LONGITUDE` | Completion longitude | degrees | 0 |
| `COMP_RSVR_NAME` | Reservoir name |  | 0 |
| `COMP_INTERVAL_NAME` | Interval name |  | 0 |

## `completions/completion_summary.csv`

100 rows.

| Column | Meaning | Unit | Blank rows |
| --- | --- | --- | ---: |
| `API_WELL_NUMBER` | 12-digit API well number |  | 0 |
| `WELL_NAME` | Well name |  | 0 |
| `INTERVAL` | Completion interval |  | 0 |
| `COMP_AREA_CODE` | Area code |  | 0 |
| `COMP_BLOCK_NUMBER` | Block number |  | 0 |
| `COMP_STATUS_CD` | Completion status code |  | 0 |
| `VALUE` | Code value |  | 82 |
| `VALUE_DESC` | Meaning of the code |  | 82 |

## `geology/geology_markers.csv`

100 rows.

| Column | Meaning | Unit | Blank rows |
| --- | --- | --- | ---: |
| `API_WELL_NUMBER` | 12-digit API well number |  | 0 |
| `WELL_NAME` | Well name |  | 0 |
| `GEO_MARKER_NAME` | Geologic marker |  | 0 |
| `TOP_MD` | Top, measured depth | ft | 0 |

## `geology/hydrocarbon_bearing_interval.csv`

100 rows.

| Column | Meaning | Unit | Blank rows |
| --- | --- | --- | ---: |
| `API_WELL_NUMBER` | 12-digit API well number |  | 0 |
| `WELL_NAME` | Well name |  | 0 |
| `SN_HC_BEARING_INTVL` | Record key |  | 0 |
| `SN_EOR_FK` | Key of the end-of-operations report |  | 0 |
| `INTERVAL_NAME` | Interval name |  | 0 |
| `TOP_MD` | Top, measured depth | ft | 0 |
| `BOTTOM_MD` | Base, measured depth | ft | 0 |
| `HYDROCARBON_TYPE_CD` | Hydrocarbon code, for example O = oil, G = gas |  | 0 |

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

## `operations/cut_casings.csv`

100 rows.

| Column | Meaning | Unit | Blank rows |
| --- | --- | --- | ---: |
| `API_WELL_NUMBER` | 12-digit API well number |  | 0 |
| `WELL_NAME` | Well name |  | 0 |
| `CASING_SIZE` | Casing outside diameter | in | 0 |
| `CASING_CUT_DATE` | Date of the cut |  | 0 |
| `CASING_CUT_METHOD_CD` | Cut method code |  | 0 |
| `CASING_CUT_DEPTH` | Depth of the cut from the mudline | ft | 0 |
| `CASING_CUT_MDL_IND` | Position relative to the mudline, for example BELOW |  | 0 |

## `operations/well_activity_bop_tests.csv`

100 rows.

| Column | Meaning | Unit | Blank rows |
| --- | --- | --- | ---: |
| `BOP_TEST_DATE` | Date of the blowout preventer test |  | 47 |
| `RAM_TST_PRSS` | Ram test pressure | psi | 47 |
| `ANNULAR_TST_PRSS` | Annular test pressure | psi | 47 |
| `BUS_ASC_NAME` | Company name |  | 0 |
| `API_WELL_NUMBER` | 12-digit API well number |  | 0 |

## `operations/well_activity_open_hole.csv`

100 rows.

| Column | Meaning | Unit | Blank rows |
| --- | --- | --- | ---: |
| `API_WELL_NUMBER` | 12-digit API well number |  | 0 |
| `WELL_NAME` | Well name |  | 0 |
| `BUS_ASC_NAME` | Company name |  | 0 |
| `OPERATIONS_COMPLETED_DATE` | Date logging finished |  | 0 |
| `TOOL_LOGGING_METHOD_NAME` | Logging method |  | 0 |
| `LOG_INTV_TOP_MD` | Top of logged interval, measured depth | ft | 0 |
| `LOG_INTV_BOTM_MD` | Base of logged interval, measured depth | ft | 0 |
| `LOG_TOOL_TYPE_CODE` | Logging tool code |  | 0 |

## `operations/well_activity_remarks.csv`

100 rows.

| Column | Meaning | Unit | Blank rows |
| --- | --- | --- | ---: |
| `API_WELL_NUMBER` | 12-digit API well number |  | 0 |
| `WELL_NAME` | Well name |  | 0 |
| `WAR_START_DT` | Start of the report week |  | 0 |
| `SN_WAR` | Key of the well activity report |  | 0 |
| `TEXT_REMARK` | Operations remarks |  | 1 |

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

## `production/production.csv`

100 rows.

| Column | Meaning | Unit | Blank rows |
| --- | --- | --- | ---: |
| `API_WELL_NUMBER` | 12-digit API well number |  | 0 |
| `PRODUCTION_DATE` | Production month end |  | 0 |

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

Committed as a Git LFS pointer. The real file has 100 rows and these columns.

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
| `DELTA_X` | Longitude change from the previous station | degrees | 0 |
| `DELTA_Y` | Latitude change from the previous station | degrees | 0 |
| `SURF_LONGITUDE` | Surface longitude | degrees | 0 |
| `SURF_LATITUDE` | Surface latitude | degrees | 0 |

## `wells/well_tubulars.csv`

100 rows.

| Column | Meaning | Unit | Blank rows |
| --- | --- | --- | ---: |
| `API_WELL_NUMBER` | 12-digit API well number |  | 0 |
| `WELL_NAME` | Well name |  | 0 |
| `WAR_START_DT` | Start of the report week |  | 0 |
| `WAR_END_DT` | End of the report week |  | 0 |
| `CSNG_INTV_TYPE_CD` | Interval type code, for example C = casing, L = liner |  | 0 |
| `CSNG_HOLE_SIZE` | Hole size | in | 0 |
| `CASING_SIZE` | Casing outside diameter | in | 0 |
| `CASING_WEIGHT` | Casing weight | lb/ft | 0 |
| `CASING_GRADE` | Steel grade |  | 0 |
| `CSNG_LINER_TEST_PRSS` | Casing or liner test pressure | psi | 9 |
| `CSNG_SHOE_TEST_PRSS` | Shoe test, as equivalent mud weight | lb/gal | 20 |
| `CSNG_CEMENT_VOL` | Cement volume; the file does not state a unit |  | 3 |
| `SN_WAR_CSNG_INTV` | Record key |  | 0 |
| `CSNG_SETTING_BOTM_MD` | Base of casing, measured depth | ft | 0 |
| `CSNG_SETTING_TOP_MD` | Top of casing, measured depth | ft | 0 |
