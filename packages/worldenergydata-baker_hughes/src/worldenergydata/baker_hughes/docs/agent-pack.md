# Baker Hughes module knowledge pack

Summary: section 12 defines strict counts, depth validation and declared units
for #1334. Section 13 defines schema, exact-filter and report-completeness
detection for #1335, superseding the retained F7–F10/F13–F19 gaps in sections
10–12. Section 14 corrects context-dependent depth conversion and records
current numeric regression evidence, supplementing section 12's numeric
contract for F1–F6 and F11–F12. Section 11 retains the date completeness
contract. Section 15 adds count-token and integer-allocation resource budgets
for #1859 and retains row diagnostics when integer string conversion is refused.
Section 16 defines calendar-date and text-label rules and the limits of summary
row identity for #1863. Section 17 records the distribution check and decision for #1338.
Section 18 indexes every package test file for #1336 and states the limits
of the three section 4 regression examples.
Sections 1–10 remain historical evidence at the code revision below;
source qualification remains unestablished.

## Revision history

| Revision | Date | What changed and why |
| --- | --- | --- |
| 3 | 2026-10-19 | Added date completeness detection and tests so empty or missing dates cannot imply complete bounds. Earlier revision evidence remains below. |
| 4 | 2026-10-22 | Add count rejection, explicit depth units and detection tests; distinguish input validation from source qualification. |
| 5 | 2026-11-04 | Removed caller-dependent rounding from depth conversion and added value-preservation tests after a remaining arithmetic gap was reproduced. |
| 6 | 2026-11-04 | Added the representation-limit citation and exponent-bound derivation beside the guard; executable behavior and boundary tests are retained. |
| 7 | 2026-11-04 | Define workbook schemas and expose missing metadata and unmatched filters so incomplete ingestion cannot imply complete reporting. |
| 8 | 2026-11-13 | Bound count parsing and integer allocation while preserving exact in-budget counts; record synthetic resource-budget detection. |
| 9 | 2026-11-15 | Retained count and row diagnostics when integer string conversion is refused; added regressions for both signs and refreshed loader evidence. |
| 10 | 2026-12-18 | Defined calendar dates, text labels and retained summary rows so a date format or label type is never inferred (#1863). |
| 11 | 2026-12-21 | Verified which documents ship in the wheel and source archive (#1338). |
| 12 | 2026-12-22 | Rebuilt both archives, recorded that the implementation map also ships, and added build-free checks of the shipping rule (#1338). |
| 13 | 2026-12-25 | Indexed all package test files with a check that keeps the index equal to the files, and stated the limits of the three regression examples (#1336). |

| Header | Value |
| --- | --- |
| Module | baker_hughes |
| Repository | worldenergydata |
| Path | packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes |
| Pack revision | 13 |
| Pack date | 2026-12-25 |
| Code revision (historical sections 1–10) | b1394197a66f95d78615425b4e1ad4ff78bd9de2 |
| Analysis family | EC; data pipeline; AQG r0 Python calculations gate set |
| Quality role | Calculations quality manager; deputy: to be appointed |
| Status | DRAFT; second-provider clearance pending |

## 1. Purpose and scope

The public API exposes Excel pivot and summary loaders returning pandas DataFrames. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/__init__.py:L4-L12]
The report function produces a dictionary of record counts, date bounds and available dimensions; it does not write a report file. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/report.py:L11-L42]
The package loaders read supplied files rather than downloading or refreshing them; a separate collector downloads and reads rig-count workbooks without these loaders (section 9). [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L36-L72] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L75-L110] [packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet/collectors/baker_hughes_collector.py:L38-L74]
The distribution declares Alpha maturity; this is metadata rather than evidence of production readiness. [packages/worldenergydata-baker_hughes/pyproject.toml:L15-L23]

## 2. Inputs and outputs

| Input | Unit and range | Default | Source and evidence |
| --- | --- | --- | --- |
| Pivot path; sheet_name | Excel file; required mapped columns | Sheet `Pivot Table` | `pd.read_excel`; column mapping. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L20-L41] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L56-L64] |
| country; basin | Exact string comparison; optional | None; no filtering | No normalization is performed. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L66-L69] |
| Summary path; sheet_name | Excel file; historical: first column identifies state, other headers parse as dates; now the `State`/`state` column in any position (sections 13 and 16) | Sheet `Rigs by State` | No explicit header schema validation. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L75-L106] |
| Report df; source | DataFrame; arbitrary source label | Both required | Report source is copied verbatim. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/report.py:L11-L25] |

| Output | Unit and convention | Behavior and evidence |
| --- | --- | --- |
| Pivot columns | date; categorical dimensions; rig_count in counts | Twelve mapped column names; numeric count converted to integer. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L20-L33] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L59-L64] |
| well_depth_ft; water_depth_ft | Feet implied by output names; no conversion or datum validation | Numeric coercion only; source-unit qualification remains open. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L30-L31] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L63-L64] |
| Summary | state, date, rig_count in counts | Wide-to-long melt followed by integer coercion. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L94-L110] |
| Report | record_count in rows; date bounds as strings; categorical lists | Count is row count, not the sum of rig_count; lists are sorted, unique and non-null. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/report.py:L22-L40] |

No spatial frame, origin or phase transformation is implemented in the loaders; the depth columns are converted numerically without geometric processing. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L56-L72] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L92-L110]

## 3. Method and governing standards

| Method | Implementation | Reference and limitation |
| --- | --- | --- |
| Pivot ingestion | Read Excel, rename columns, parse dates, coerce counts/depths, filter, reset index | Implementation-defined transformation; no governing standard is cited by the function. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L36-L72] |
| Summary ingestion | Historical: treat first column as identifier (now the `State`/`state` column, section 13); melt all remaining columns; parse dates; coerce counts; reset index | Implementation-defined transformation; no independent reference is cited by the function. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L75-L110] |
| Ingestion report | len(df), min/max date, sorted unique dimensions | No engineering equation or standards-derived coefficient appears in the function. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/report.py:L11-L42] |

UNVERIFIED: Source workbook units, source revision and independent expected values have not been qualified; section 10 tracks this limitation as #1336.

## 4. Validated worked examples

Validated examples: 0; no independent expected-value reference is provided by the fixture assertions below. [tests/test_baker_hughes_loader.py:L55-L63] [tests/test_baker_hughes_loader.py:L104-L117]
Regression examples: 3; all results below are PASS in both baseline and documentation-tree runs against the header code revision. [tests/test_baker_hughes_loader.py:L55-L63] [tests/test_baker_hughes_loader.py:L104-L117] [tests/test_baker_hughes_loader.py:L123-L135]

| Case | Source; input | Expected; tolerance | Test node ID; offline result |
| --- | --- | --- | --- |
| Filter cardinality | Repository pivot fixture; no independent dataset revision asserted | 7 rows; tolerance 0 rows | `tests/test_baker_hughes_loader.py::TestPivotTableLoader::test_pivot_filters_by_country`; PASS. [tests/test_baker_hughes_loader.py:L55-L63] |
| Melt cardinality | Repository summary fixture; 6 identifiers by 3 dates | 18 rows; tolerance 0 rows | `tests/test_baker_hughes_loader.py::TestSummaryLoader::test_summary_row_count`; PASS. [tests/test_baker_hughes_loader.py:L104-L109] |
| Report structure | Repository pivot fixture | record_count equals input rows; 0 missing required keys | `tests/test_baker_hughes_loader.py::TestIngestionReport::test_generate_report_from_pivot`; PASS. [tests/test_baker_hughes_loader.py:L123-L135] |

## 5. QA gates

The following checks define the proposed evidence route under AQG r0, section 10, Python calculations; G5 also applies under section 9.

| Gate | Applicability | Check ID and executable route | Numeric pass criterion; unit |
| --- | --- | --- | --- |
| G0 | Applicable: input/output schema | C0: `load_pivot_table` output schema; `tests/test_baker_hughes_loader.py::TestPivotTableLoader::test_pivot_standardized_columns` | 12 expected columns, 0 extras; columns. [tests/test_baker_hughes_loader.py:L23-L41] |
| G0 | Applicable: date and count types | C1: `tests/test_baker_hughes_loader.py::TestPivotTableLoader::test_pivot_date_parsed` and `tests/test_baker_hughes_loader.py::TestPivotTableLoader::test_pivot_rig_count_is_numeric` | `load_pivot_table` output `date`/`rig_count`: 0 of 2 columns with the wrong dtype; count. These do not detect value corruption. [tests/test_baker_hughes_loader.py:L43-L53] |
| G1 | Applicable: Python imports and offline tests; no external program loading route | C2: `tests/unit/baker_hughes/test_smoke.py::test_public_api_exported` | `worldenergydata.baker_hughes` exports `load_pivot_table` and `load_summary`: 2 of 2 names resolvable, 0 missing; count. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/__init__.py:L10-L12] [tests/unit/baker_hughes/test_smoke.py:L12-L14] |
| G2 | Applicable: independent hand check of reshape cardinality | C3: `load_summary` output cardinality; calculate 6 times 3 = 18 rows; run `tests/test_baker_hughes_loader.py::TestSummaryLoader::test_summary_row_count` | Absolute difference 0 rows; this validates reshape cardinality only, not source counts. [tests/test_baker_hughes_loader.py:L104-L109] |
| G3 | NOT_APPLICABLE: no dynamic simulation is performed by either loader | No dynamics check | No dynamic outputs. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L36-L72] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L75-L110] |
| G4 | NOT_APPLICABLE: no mesh or hydrodynamic solver is used by either loader | No mesh check | No mesh outputs. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L36-L72] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L75-L110] |
| G5 | Applicable: ingestion report evidence | C4: `generate_report` output `record_count` and required keys; `tests/test_baker_hughes_loader.py::TestIngestionReport::test_generate_report_from_pivot` | record_count difference 0 rows; 0 missing asserted keys. `generate_workbook_evidence` gives a SHA-256 byte fingerprint with every qualification check `NOT_EVALUATED` [tests/unit/baker_hughes/test_workbook_evidence.py]; no signed QA appendix is tested. [tests/test_baker_hughes_loader.py:L123-L135] |

Five checks are defined: G0 = 2, G1 = 1, G2 = 1, G3 = 0, G4 = 0, G5 = 1; these are evidence checks, not a declaration of full gate clearance.
UNVERIFIED: Independent source-count accuracy and source-unit qualification remain open under G0/G2; #1336.
UNVERIFIED: The ingestion report does not establish signed QA evidence. `generate_workbook_evidence` fingerprints workbook bytes only; it is not bound to a loaded frame or a permitted revision; #1336.

## 6. Known failure modes and pitfalls

sweep: 19 found

The sweep groups distinct behaviors rather than matching lines; each depth-unit assumption and each dropped report dimension is counted separately. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L30-L31] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L59-L69] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L94-L106] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/report.py:L27-L40]

| ID | Symptom and cause at the code pin | Detection; disposition |
| --- | --- | --- |
| F1 | Invalid/missing pivot count becomes true zero through coerce/fillna. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L60-L62] | no detection check exists; C1 checks dtype only; #1334 |
| F2 | Fractional pivot count is cast to integer without an integrality check. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L60-L62] | no detection check exists; #1334 |
| F3 | Invalid well depth becomes missing through numeric coercion. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L63-L63] | no detection check exists; #1334 |
| F4 | Invalid water depth becomes missing through numeric coercion. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L64-L64] | no detection check exists; #1334 |
| F5 | Well depth is labelled feet without source-unit conversion/validation. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L30-L30] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L63-L63] | no detection check exists; #1334 |
| F6 | Water depth is labelled feet without source-unit conversion/validation. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L31-L31] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L64-L64] | no detection check exists; #1334 |
| F7 | Unmatched country filter silently returns no records. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L66-L67] | no detection check exists; the existing fixture checks do not cover empty filters; #1335 |
| F8 | Unmatched basin filter silently returns no records. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L68-L69] | no detection check exists; #1335 |
| F9 | First summary column is assumed to identify state without schema checks. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L94-L103] | no detection check exists; #1335 |
| F10 | Every other summary column is treated as a date column without selecting a date-header schema. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L95-L104] | no detection check exists; #1335 |
| F11 | Invalid/missing summary count becomes true zero. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L105-L107] | no detection check exists; #1334 |
| F12 | Fractional summary count is cast to integer without an integrality check. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L105-L107] | no detection check exists; #1334 |
| F13 | Empty input or absent date column omits date_range from the report without a completeness status. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/report.py:L27-L31] | no detection check exists; C4 covers populated pivot input only; #1335 |
| F14 | Missing basin values disappear from report dimension inventory. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/report.py:L33-L34] | no detection check exists; #1335 |
| F15 | Missing state values disappear from report dimension inventory. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/report.py:L36-L37] | no detection check exists; #1335 |
| F16 | Missing country values disappear from report dimension inventory. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/report.py:L39-L40] | no detection check exists; #1335 |
| F17 | Missing pivot source columns (`Country`, `County`, `StateProvince`, `BasinName`, `DrillFor`, `Location`, `Trajectory`, `WellType`) are ignored by rename when no corresponding filter accesses them; unmapped extra columns pass through. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L56-L57] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L66-L72] | no detection check exists; C0 checks only the unchanged fixture schema; #1335 |
| F18 | Absent `basin`, `state` or `country` columns omit `basins`, `states` or `countries` from `generate_report` without a completeness status, unlike the missing-value cases F14–F16. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/report.py:L33-L40] | no detection check exists; C4 covers populated pivot input only; #1335 |
| F19 | Missing pivot dates survive `pd.to_datetime` as `NaT`; `generate_report` ignores them in min/max, and all-missing dates produce `"NaT"` bounds without a completeness status. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L59-L59] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/report.py:L27-L31] | no detection check exists; C1 checks dtype only and C4 uses populated dates; #1335 |

The following sweep commands cover every Python source file in the header package; results are reviewed against the complete functions rather than treated as confirmed defects solely from a match.

```sh
rg -n 'except|continue|return None|return \[\]|return \{\}|fillna|coerce|astype|int\(|float\(|1970|0\.05|_ft|empty|cache' packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes --glob '*.py'
rg -n '= 0(\.0)?\b|return|dropna|if |read_excel|to_datetime|columns' packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes --glob '*.py'
```

No exception swallowing, explicit record-skipping continue, return-None/error-empty-container path, epoch fallback, percentage fallback or cache writer appears in these complete functions. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L36-L110] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/report.py:L11-L42]
Historical ingestion references are #228 and #247; neither establishes detection coverage for the behaviors above (read-only issue inspection, 2026-10-17).

## 7. Lessons log

| Date | Record | Lesson | Evidence | Pack change | Shared-log entry |
| --- | --- | --- | --- | --- | --- |
| 2026-10-17 | Initial pack | Numeric dtype checks alone do not establish preservation of missing/invalid counts | Coercion precedes integer casting. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L60-L64] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L105-L107] | F1–F6 and F11–F12 recorded | Not assigned; #1334 |
| 2026-10-17 | Revision 1 review | Search outside the package for independent download paths and test missing/extra columns before claiming sweep completeness | Separate collector and permissive rename. [packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet/collectors/baker_hughes_collector.py:L38-L74] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L56-L57] | Collector/export map gap and F17–F19 recorded | Not assigned; #1335 |
| 2026-10-17 | Revision 2: issue references filed | Filed follow-ups provide durable tracking without establishing engineering qualification | #1334–#1338 | Replaced draft references and advanced the pack revision | Not assigned; #1336 |

## 8. Ownership

Proposed governance: calculations quality manager; deputy quality manager to be appointed; producing desk: data pipelines; unresolved classification and gate evidence will be referred to the quality manager, with cross-family decisions referred to the maintainers.
Draft references have been replaced with filed issue numbers; clearance of this revision will require a different provider.

## 9. Dependencies and implementation inventory

The member declares worldenergydata-core, pandas and openpyxl dependencies, with Python 3.10 or newer. [packages/worldenergydata-baker_hughes/pyproject.toml:L10-L10] [packages/worldenergydata-baker_hughes/pyproject.toml:L30-L34]
The public module re-exports the two loaders; reporting remains a separate module function. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/__init__.py:L10-L12] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/report.py:L11-L11]
The input datasets used by the tests are repository Excel fixtures; no source revision is asserted by the test definitions. [tests/test_baker_hughes_loader.py:L10-L10] [tests/test_baker_hughes_loader.py:L19-L19] [tests/test_baker_hughes_loader.py:L86-L86]

Implementation-map basis: `docs/registry/implementation-map.yaml` in digitalmodel, ref `origin/codex/implmap-work`, commit `3256bab95f84da3d9fadce8d5dcf8458d66d1eb4`, embedded data revision `270c8759c374b67a7f032953e7fcdb14e0224461`.
Inventory: 0 map families have implementation paths inside this package; counted families: 0; the required counted-family grep is NOT_APPLICABLE because the map has no in-package rows.

Repository-wide discovery uses `rg -n 'load_pivot_table|load_summary|def generate_report|RigCount|PublishDate|BakerHughesCollector|download_na_rig_count|download_international_rig_count' --glob '*.py' .`, including scripts; unrelated report-function name hits do not establish duplicate rig-count algorithms.
The in-package implementation inventory is `load_pivot_table`, `load_summary`, `generate_report`; all three methods are listed in section 3. [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L36-L42] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/loader.py:L75-L79] [packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/report.py:L11-L11]

### Local map revision 1, 21 December 2026 (#1337)

The [local map](implementation-map.json) records the code at
`f31aea3e886835600940527ad0b0e0b204e86ca9`. It supplements the historical
external registry above. The **3 package families** cover pivot ingestion,
summary reshaping and reporting, with one definition each. The **2 external
families** cover 4 definitions for fleet collection and export.
Both groups have **0 counted families** pending
review. Independent qualification remains open in #1336.

The two fleet methods call `pd.read_excel` directly. Neither calls a package
loader. A download or parse error logs a warning and returns an empty frame.
The export script's `_refresh` rejects empty frames and reports write errors.
`main` tries every source and exits with 1 if any fails. Old files can remain
after a failure. File presence alone cannot establish a successful refresh.

`tests/unit/baker_hughes/test_implementation_map.py` checks the definitions
and recounts each group. `tests/unit/vessel_fleet/test_enrich_from_government.py`
checks failed downloads, missing exports and the exit code when both rig
downloads fail but the platform export succeeds.

## 10. Coverage and open items

| Item | Coverage or limitation | Tracking |
| --- | --- | --- |
| Numeric qualification | F1–F6, F11–F12; missing, fractional, locale-separated and unit-mismatched inputs lack rejection tests | #1334 |
| Schema and completeness | F7–F10, F13–F19; empty-filter, missing/extra-column and missing-dimension/report cases lack detection checks | #1335 |
| Independent evidence | UNVERIFIED: Source workbook revision, depth units, independent counts and signed fingerprinted QA evidence are not established | #1336 |
| Map coverage | Section 9 records the separate loader, report and fleet paths in local map revision 1. | #1337 |
| Distribution boundary | Closed 2026-12-22: the pack and its implementation map ship in the wheel and source archive by decision; no module names them or locates files from its own directory, and importing the package opens neither. Section 17 gives the archive inventory and tests. [packages/worldenergydata-baker_hughes/pyproject.toml:L55-L56] | #1338 |
| Documentation discovery | Read the member README and all three package Python files; module-naming documentation found in 6 repository discovery documents, including 1 discovery file with identifying names; individual identifying paths are withheld | #1336 |
| Testing coverage | Read all 15 test definitions across the loader tests and smoke tests; 3 regression cases are listed in section 4. [tests/test_baker_hughes_loader.py:L13-L135] [tests/unit/baker_hughes/test_smoke.py:L8-L14] Section 18 now indexes every package test file and the limits of those 3 cases. | #1336 |
| Governance | Deputy role and QA evidence indexing still require maintainer action; draft references are filed | #1336 |

Documentation discovery readback:

- Capability-readiness prose identifies the loader and an inventory gap. [docs/reports/2026-04-26-worldenergydata-capability-readiness-matrix.md:L80-L80]
- Capability-readiness YAML records the module and test file. [docs/reports/2026-04-26-worldenergydata-capability-readiness-matrix.yaml:L694-L697]
- The completeness scorecard includes the module in a grouped row. [docs/reports/2026-04-26-worldenergydata-data-completeness-scorecard.md:L77-L77]
- The inventory-audit plan lists the module in its discovered tree. [docs/plans/2026-05-04-issue-349-capability-inventory-audit.md:L21-L21]
- The package-split ADR lists it among isolated packages. [docs/adr/0001-domain-package-split.md:L47-L47]

These discovery claims will not replace source qualification or current test evidence; #1336.

## 11. Date completeness contract (issue #1335, slice 1)

`generate_report` adds `completeness.date_range` with `status`, `reason` and
`missing_count`. This is a date-only assessment, independent of the source
label. It establishes neither schema completeness nor source accuracy.
The contract is implementation-defined for #1335 (2026-10-19), F13 and F19;
no engineering equation, coefficient or tolerance is used. Counts are direct
row enumeration. Test docstrings independently enumerate synthetic inputs;
they do not qualify a source workbook.

| Input condition, in precedence order | Status | Reason | Missing count | Bounds |
| --- | --- | --- | --- | --- |
| No rows | incomplete | `empty_input` | Count if date column exists; otherwise null | Omitted |
| Rows but no date column | incomplete | `missing_date_column` | null (unknown) | Omitted |
| All dates missing | incomplete | `all_dates_missing` | Number of rows | Omitted |
| Some dates missing | incomplete | `missing_dates` | Number of missing dates | Observed dates only |
| Nonempty input with no missing dates | complete | null | No missing dates | Observed minimum and maximum |

Dates must already be parsed, as returned by the loaders. No dates are filled
or inferred. Available bounds remain calendar-date strings, and existing
record counts and dimension inventories are preserved. All-missing input now
omits `date_range` instead of publishing `"NaT"` strings. Consumers must read
the status before treating partially observed bounds as complete. No overall
report completeness flag is provided because dimension checks remain open.

Detection tests are in `tests/unit/baker_hughes/test_report.py`:

| Case | Detection test or retained limitation |
| --- | --- |
| F7 | Retained: unmatched country filter returns empty data; the report detects empty input but cannot identify the filter cause. |
| F8 | Retained: unmatched basin filter returns empty data; filter-specific diagnostics remain open. |
| F9 | Retained: summary identifier column schema remains unchecked. |
| F10 | Retained: summary date-header selection remains unchecked. |
| F13 | `test_empty_input_reports_incomplete_dates` and `test_missing_date_column_reports_unknown_missing_count`. |
| F14 | Retained: null basin values still disappear from dimension inventory. |
| F15 | Retained: null state values still disappear from dimension inventory. |
| F16 | Retained: null country values still disappear from dimension inventory. |
| F17 | Retained: pivot missing/extra column detection remains open. |
| F18 | Retained: absent dimension columns still omit their inventories. |
| F19 | `test_partial_missing_dates_flag_observed_bounds` and `test_all_missing_dates_omit_bounds`. |

`test_complete_dates_preserve_report_fields` checks complete dates, existing
fields, source-label independence, input preservation and scalar serialization.
Expected values use reversed calendar dates to establish min/max independently;
partial and all-missing cases count the explicitly listed missing entries.
The new file has ten parametrized cases. Together with the existing loader
and package smoke tests, 25 cases pass. Later slices of #1335 address the
retained schema, filter and dimension checks above; #1334 and #1336 retain
numeric and independent source-qualification gaps.


## 12. Numeric ingestion contract (issue #1334)

The loaders reject an entire workbook with `ValueError` on an invalid count
or a present invalid depth. The error names the output field and row index;
there is no repaired partial result, zero imputation or integer truncation.
Summary row indices refer to the melted table. Validation precedes pivot
filters, so filtering cannot hide corrupt cells.

Counts must be finite, nonnegative whole numbers. Blank, missing, invalid,
fractional and grouped values are rejected; no locale is inferred.
Decimal and scientific notation without grouping are supported.
Decimal parsing avoids a float round trip for textual whole counts. These
are input-domain rules from #1334, not engineering acceptance thresholds.

Empty depth cells remain missing; other cells must be finite nonnegative
numbers representable as finite floats without underflow to zero. `WellDepth` and `WaterDepth` require caller `depth_unit="ft"` or
`depth_unit="m"`. Alternatively `WellDepth_ft`, `WellDepth_m`, `WaterDepth_ft`
and `WaterDepth_m` declare units per field. Each field requires exactly one
source column. A declaration conflicting with a suffix is rejected. An
unlabelled external workbook now requires caller action, including fixtures
whose source units have not independently been qualified.

Outputs retain `well_depth_ft` and `water_depth_ft`, always in international
feet after validation and conversion. The equation is
`depth_ft = depth_m / 0.3048` for metre inputs; feet inputs are unchanged.
Source: [NIST SP 811 (2008), Appendix B.6](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication811e2008.pdf),
the 1959 agreement defines the international foot as exactly 0.3048 m.
Survey feet and other units are unsupported. No datum conversion is performed.

Successful DataFrames expose `attrs["numeric_validation"]`: the count rejection
policy and, for pivots, source units, output unit and missing-depth policy.
The ordinary ingestion report is unchanged; rejection is communicated by the
exception and accepted-input metadata stays on the returned DataFrame.

Tests below are in `tests/unit/baker_hughes/test_numeric_contract.py`.
Parametrized nodes independently exercise both loaders or depth fields.

| Gap | Detection test node | Current disposition |
| --- | --- | --- |
| F1 | `tests/unit/baker_hughes/test_numeric_contract.py::test_rejects_bad_counts` | Pivot missing/invalid/locale inputs rejected, including literal NA. |
| F2 | `tests/unit/baker_hughes/test_numeric_contract.py::test_rejects_bad_counts`; `tests/unit/baker_hughes/test_numeric_contract.py::test_preserves_whole_counts` | Fractions rejected; exact whole values preserved, including a large textual integer. |
| F3 | `tests/unit/baker_hughes/test_numeric_contract.py::test_invalid_depth_rejected` | Present invalid well depth rejected; blank remains missing in the conversion test. |
| F4 | `tests/unit/baker_hughes/test_numeric_contract.py::test_invalid_depth_rejected` | Present invalid water depth rejected; blank remains missing in the conversion test. |
| F5 | `tests/unit/baker_hughes/test_numeric_contract.py::test_ambiguous_depth_requires_declaration`; `tests/unit/baker_hughes/test_numeric_contract.py::test_header_declaration_mismatch_rejected`; `tests/unit/baker_hughes/test_numeric_contract.py::test_declared_metres_converted_to_labelled_feet` | Well source unit required or read from suffix; mismatch rejected; metres converted to feet. |
| F6 | `tests/unit/baker_hughes/test_numeric_contract.py::test_header_declaration_mismatch_rejected`; `tests/unit/baker_hughes/test_numeric_contract.py::test_detects_units_per_header` | Water source unit independently validated; mixed labelled units converted per field. |
| F11 | `tests/unit/baker_hughes/test_numeric_contract.py::test_rejects_bad_counts` | Summary missing/invalid/locale inputs rejected. |
| F12 | `tests/unit/baker_hughes/test_numeric_contract.py::test_rejects_bad_counts`; `tests/unit/baker_hughes/test_numeric_contract.py::test_preserves_whole_counts` | Summary fractions rejected and whole values preserved. |

`test_unsupported_unit_rejected`, `test_duplicate_depth_representation_rejected`
`test_invalid_count_is_checked_before_filter`,
`test_undeclared_separators_rejected` and
`test_unrepresentable_or_grouped_depth_rejected` cover contract boundaries.
Fixture tests now explicitly declare feet, preserving their original schema
and expected counts; this declaration is not external source qualification.

UNVERIFIED: A caller declaration or header suffix can be factually wrong.
Source workbook revision, independent source counts, physical depth units,
datum and signed fingerprinted evidence remain unqualified under #1336.
Schema, filter diagnostics and dimension completeness gaps remain as stated
in section 11. No claim of engineering qualification follows from these tests.


The shared worked example is `docs/examples/tabular-input-validation.md`,
with inputs in `tests/fixtures/tabular_validation/` and executable nodes in
`tests/unit/test_tabular_validation_example.py`. Its hand check derives
`3.048 m / (0.3048 m/ft) = 10 ft` from NIST SP 811 (2008), Appendix B.6;
component checks independently evaluate sign, finiteness and literal text.
The example does not qualify external data or engineering capacity.

Current offline results on the uncommitted tree (2026-10-22): 88 module
cases passed; 31 shared-example cases also passed in the same combined
invocation. The combined total is 236 passing cases. The downstream
CAD test module retains its existing import skip because CadQuery is absent;
no CAD result is claimed. Ruff passed on changed Python files. These current
results supplement rather than rewrite historical result tables.

## 13. Schema and report completeness contract

This section supersedes the schema, filter and dimension limitations retained
in sections 10–12 for #1335.
The rules describe supported input layouts and direct enumeration of supplied
records. They are implementation contracts, not engineering acceptance limits.

Pivot inputs require `PublishDate`, `RigCount` and exactly one representation
of each depth field as defined in section 12. The optional source columns are
`Country`, `StateProvince`, `County`, `BasinName`, `DrillFor`, `Location`,
`Trajectory` and `WellType`. Absent optional columns remain absent and are
listed, using their source names, in `DataFrame.attrs["schema_validation"]`:
`status: incomplete`, `missing_columns: [...]`, `extra_columns: []`.
A full schema has `status: complete` and both lists empty. Missing required
columns or unexpected columns raise `ValueError`; extra columns cannot silently
pass through or overwrite normalized output names. Depth-presence checks and
numeric rejection remain as defined in section 12.

Country and basin filters retain exact case and whitespace comparisons.
An absent filter dimension or no matching records raises `ValueError` naming
the filter. Combined filters apply in country/basin order. Schema and numeric
validation precede filtering, so filters cannot hide invalid input cells.
A valid empty pivot without a filter remains empty and reports incomplete;
an explicit filter on that input raises a no-match error.

Summary inputs require exactly one `State` or `state` column in any position.
Every other column must identify a unique calendar date. Supported headers are
strict `YYYY-MM-DD` strings, explicit month-first `M/D/YYYY` strings, or naive
midnight Excel date/datetime cells. Month-first headers preserve the existing
repository fixture layout; no day-first or locale inference is performed.
Mixed supported header formats are parsed independently. Numeric Excel serial
headers, invalid dates, timezone-bearing text, non-midnight datetimes, unknown
identifier names, extra metadata columns, duplicate calendar dates and no date
columns raise descriptive `ValueError`. Nothing is silently excluded before
melting. Valid empty tables retain their standardized columns and schema metadata.
Accepted summaries have complete schema metadata with empty missing/extra lists.

Reports retain `source`, `record_count`, observed bounds and available dimension
inventories. `completeness.date_range` keeps the precedence and reasons defined
in section 11. Nonempty dates must already have a pandas datetime dtype;
unparsed values raise `ValueError` rather than producing bounds or an attribute
error. Partial date bounds remain explicitly incomplete. Missing/all-missing
dates never yield the string `"NaT"` as a bound.

`completeness.dimensions` contains `basins`, `states` and `countries`, each with
`status`, `reason` and `missing_count`. Inventories list sorted distinct observed
values. Null, empty and whitespace-only cells count as missing and are excluded
from the inventory; literal `NA` remains an observed value in both loaders.

| Dimension condition | Status | Reason | Missing count | Inventory |
| --- | --- | --- | --- | --- |
| Absent basin/country, `source == "summary"` | not_applicable | `not_in_summary_schema` | null | Omitted |
| Other absent dimension | incomplete | `missing_dimension_column` | null (unknown) | Omitted |
| Present column, no rows | incomplete | `empty_input` | 0 | Empty list |
| All values missing | incomplete | `all_values_missing` | Number of rows | Empty list |
| Some values missing | incomplete | `missing_values` | Number missing | Observed values only |
| Nonempty column, no missing values | complete | null | 0 | Observed values |

Table 13-1. Dimension completeness for supplied report records; absence takes precedence over row count.

The public `source` argument selects dimension applicability: only the exact
label `summary` permits absent basin/country columns. Every other label expects
all three dimensions. Present columns are checked for every label.
`completeness.schema` copies loader schema metadata when available, including
after a successful filter. Without metadata it states `status: not_evaluated`
and `reason: loader_metadata_unavailable`; a report does not reconstruct a
workbook schema from a bare DataFrame.

`completeness.status` is incomplete when date coverage, any applicable dimension
or available loader schema metadata is incomplete; otherwise it is complete
for those supplied fields. The adjacent schema entry can still be not_evaluated.
Neither status establishes source correctness, freshness, geographic coverage,
source-workbook compatibility or engineering qualification. DataFrame attrs
may be lost in downstream transformations; schema provenance then remains
explicitly not_evaluated. The report is a snapshot and does not mutate its input.

Detection nodes below use complete repository test paths. Parametrized
basin/state/country cases independently enumerate the missing values.

| Case | Detection test or retained limitation |
| --- | --- |
| F7 | `tests/unit/baker_hughes/test_schema_contract.py::test_unmatched_exact_filters_are_errors`; `tests/unit/baker_hughes/test_schema_contract.py::test_filter_on_absent_dimension_is_error`; `tests/unit/baker_hughes/test_schema_contract.py::test_filter_on_empty_pivot_is_no_match`; `tests/unit/baker_hughes/test_schema_contract.py::test_filter_whitespace_is_exact` |
| F8 | `tests/unit/baker_hughes/test_schema_contract.py::test_unmatched_exact_filters_are_errors` (basin and combined-filter parameters); `tests/unit/baker_hughes/test_schema_contract.py::test_filter_on_absent_dimension_is_error` |
| F9 | `tests/unit/baker_hughes/test_schema_contract.py::test_summary_selects_state_by_name_not_position`; `tests/unit/baker_hughes/test_schema_contract.py::test_summary_rejects_unknown_identifier`; `tests/unit/baker_hughes/test_schema_contract.py::test_summary_rejects_ambiguous_identifier` |
| F10 | `tests/unit/baker_hughes/test_schema_contract.py::test_summary_rejects_non_date_headers`; `tests/unit/baker_hughes/test_schema_contract.py::test_summary_extra_column_cannot_be_silently_dropped`; `tests/unit/baker_hughes/test_schema_contract.py::test_summary_requires_date_columns`; `tests/unit/baker_hughes/test_schema_contract.py::test_summary_rejects_duplicate_calendar_dates`; `tests/unit/baker_hughes/test_schema_contract.py::test_summary_month_first_headers_are_explicit` |
| F13 | `tests/unit/baker_hughes/test_report.py::test_empty_input_reports_incomplete_dates`; `tests/unit/baker_hughes/test_report.py::test_missing_date_column_reports_unknown_missing_count`; `tests/unit/baker_hughes/test_schema_contract.py::test_empty_workbooks_keep_schema_and_report_incomplete` |
| F14 | `tests/unit/baker_hughes/test_dimension_contract.py::test_null_dimension_values_are_counted` (basin); `tests/unit/baker_hughes/test_schema_contract.py::test_blank_excel_dimensions_are_incomplete` (BasinName) |
| F15 | `tests/unit/baker_hughes/test_dimension_contract.py::test_null_dimension_values_are_counted` (state); `tests/unit/baker_hughes/test_schema_contract.py::test_blank_excel_dimensions_are_incomplete` (StateProvince) |
| F16 | `tests/unit/baker_hughes/test_dimension_contract.py::test_null_dimension_values_are_counted` (country); `tests/unit/baker_hughes/test_schema_contract.py::test_blank_excel_dimensions_are_incomplete` (Country) |
| F17 | `tests/unit/baker_hughes/test_schema_contract.py::test_missing_optional_pivot_column_is_reported`; `tests/unit/baker_hughes/test_schema_contract.py::test_pivot_missing_required_column_is_schema_error`; `tests/unit/baker_hughes/test_schema_contract.py::test_extra_pivot_columns_are_rejected`; `tests/unit/baker_hughes/test_schema_contract.py::test_filtered_pivot_retains_schema_diagnostics` |
| F18 | `tests/unit/baker_hughes/test_dimension_contract.py::test_absent_dimension_has_unknown_missing_count`; `tests/unit/baker_hughes/test_dimension_contract.py::test_summary_absent_pivot_dimensions_are_not_applicable`; `tests/unit/baker_hughes/test_dimension_contract.py::test_summary_still_requires_state_dimension` |
| F19 | `tests/unit/baker_hughes/test_report.py::test_partial_missing_dates_flag_observed_bounds`; `tests/unit/baker_hughes/test_report.py::test_all_missing_dates_omit_bounds`; `tests/unit/baker_hughes/test_schema_contract.py::test_missing_pivot_dates_reach_report_without_nat_bounds`; `tests/unit/baker_hughes/test_dimension_contract.py::test_unparsed_dates_raise_descriptive_error` |

Table 13-2. Detection coverage for F7–F10 and F13–F19.

The existing exact-dictionary report test gains only additive completeness
expectations. Counts, inventories and date-bound assertions remain in place.
The tests use synthetic inputs and the existing repository fixtures. Ingestion
of the current public workbook is untested and may raise for a changed or
unsupported header layout. No additional aliases or schema-version negotiation
are provided. Source revision, independently checked values and engineering
qualification remain open under #1336.

## 14. Depth arithmetic correction and current numeric evidence

F20: the earlier metre conversion used the caller's active Decimal context.
Reduced precision or altered rounding changed accepted depths; enabled rounding
traps or restricted exponents rejected otherwise valid values. Even at the
default precision, rounding to Decimal before float could lose the distinction
above a binary rounding midpoint. The new regression tests reproduce these
defects independently of the source-unit checks in F5 and F6.

Metre conversion now uses the exact rational parsed decimal and international-foot ratio
from section 12, followed by one float rounding. Numeric cells are parsed from
`str(read_back_value)`; the conversion does not recover precision lost before
Excel readback. No Decimal arithmetic context
is used for that conversion. Nonzero metre inputs are checked by their adjusted
decimal exponent before constructing ratios: only decades -325 through 308 can
produce finite nonzero binary64 feet. These loose representation bounds are
not physical depth limits. The existing overflow and underflow checks still
reject boundary values that cannot produce a finite nonzero float. Signed zero
is retained in both units. This guard limits compact extreme-exponent depth
inputs; section 15 separately bounds count parsing and integer allocation.
No whole-workbook resource budget is established.

The guard comments cite the November 2005 *Numerical Computation Guide*,
sections 2.1.1 (rounding) and 2.2.3 (double format), Tables 2-4 and 2-5,
and derive the excluded decimal decades from the zero-rounding midpoint
and an outer overflow bound. Decade 308 remains deliberately loose; final
float validation still decides acceptance. This documents the existing
preflight without changing executable behavior or its boundary tests.

Both well and water depths, explicit declarations and suffixed headers, feet and
metres are exercised under altered precision, rounding, exponent limits and
traps. The tests also check that caller settings and flags remain unchanged.
The modified-default-context case in the current thread is an invariance
guard; the new-thread case detects inheritance from modified defaults.
Exact-ratio rounding, long mantissas and float boundaries have separate checks.

All nodes below are in `tests/unit/baker_hughes/test_numeric_contract.py`.

| Gap | Detection test node | Current disposition |
| --- | --- | --- |
| F1 | `tests/unit/baker_hughes/test_numeric_contract.py::test_rejects_bad_counts` | Pivot missing, invalid and locale-separated counts remain rejected. |
| F2 | `tests/unit/baker_hughes/test_numeric_contract.py::test_preserves_whole_counts`; `tests/unit/baker_hughes/test_numeric_contract.py::test_count_contract_with_restrictive_decimal_context` | Whole pivot counts stay exact; fractions remain rejected under restrictive contexts. |
| F3 | `tests/unit/baker_hughes/test_numeric_contract.py::test_invalid_depth_rejected` | Invalid well depths remain rejected; valid-conversion detection is recorded under F20. |
| F4 | `tests/unit/baker_hughes/test_numeric_contract.py::test_invalid_depth_rejected` | Invalid water depths remain rejected; valid-conversion detection is recorded under F20. |
| F5 | `tests/unit/baker_hughes/test_numeric_contract.py::test_ambiguous_depth_requires_declaration`; `tests/unit/baker_hughes/test_numeric_contract.py::test_header_declaration_mismatch_rejected` | Undeclared and conflicting well-depth units remain rejected. |
| F6 | `tests/unit/baker_hughes/test_numeric_contract.py::test_header_declaration_mismatch_rejected`; `tests/unit/baker_hughes/test_numeric_contract.py::test_detects_units_per_header` | Water-depth declarations and mixed-unit headers remain independently checked. |
| F11 | `tests/unit/baker_hughes/test_numeric_contract.py::test_rejects_bad_counts` | Summary missing, invalid and locale-separated counts remain rejected. |
| F12 | `tests/unit/baker_hughes/test_numeric_contract.py::test_preserves_whole_counts`; `tests/unit/baker_hughes/test_numeric_contract.py::test_count_contract_with_restrictive_decimal_context` | Whole summary counts stay exact; fractions remain rejected under restrictive contexts. |
| F20 | `tests/unit/baker_hughes/test_numeric_contract.py::test_depth_conversion_is_independent_of_decimal_context`; `tests/unit/baker_hughes/test_numeric_contract.py::test_depth_conversion_does_not_inherit_default_context`; `tests/unit/baker_hughes/test_numeric_contract.py::test_depth_conversion_rounds_exact_ratio_once` | Context-dependent arithmetic and intermediate Decimal rounding are removed. |

`test_metres_at_float_range_boundaries`,
`test_metres_outside_float_range_rejected` and `test_zero_depth_sign_is_preserved`
check representation boundaries and zero preservation. The pre-change focused
suite contains 131 passing cases in `tests/test_baker_hughes_loader.py` and
`tests/unit/baker_hughes/`. The extended suite contains 182 cases; all pass
after the correction (2026-11-04, uncommitted tree). Before the correction, the altered metre contexts,
new-thread default context and near-midpoint case fail on the main loader.

UNVERIFIED: source workbook revision, independently verified physical depth
units, datum, independent counts and signed QA evidence remain open under
#1336. Unit declarations and synthetic regression tests do not qualify external
data. Section 13 supersedes the retained schema, filter and report gaps for
F7–F10 and F13–F19; this numeric correction addresses depth arithmetic only.

`test_compact_extreme_exponents_rejected_before_ratio_allocation` checks the
preflight before an allocation sentinel can be reached.
`test_numeric_metres_use_read_back_decimal_value` checks a numeric Excel cell.

Revision-5 arithmetic evidence (SHA-256 of `loader.py`):
`0cb734e83711866c3849c483ac166a1b4bb10400c82046b4b7c59695cdfb6c60`. The header code pin applies only to historical sections 1–10.

Revision-6 documentation evidence (SHA-256 of `loader.py`):
`df6f6a7d6fe4f3d906bb4dcb4198507cac65631aa9ab2a60e9078e754bc5e33c`.

## 15. Count parsing resource budget (issue #1859)

Both loaders apply count-only software representation budgets before integer
allocation. `_MAX_COUNT_TOKEN_CHARS` permits at most 4,096 stripped token
characters, checked before Decimal parsing. `_MAX_COUNT_INTEGER_DIGITS` permits
at most 4,096 expanded integer decimal digits: nonzero counts with
`adjusted() + 1 > 4096` are rejected before integrality checking and `int`.
Zero and signed zero bypass only the expanded-digit check; their tokens remain
subject to the character budget. Resource errors identify `rig_count`, the row
index and explicit rejection, without expanding or echoing the rejected value.
If the interpreter refuses integer string conversion, the same token-budget
error retains the count and row diagnostic before Decimal parsing. Regression
tests impose a 4,300-digit interpreter limit on positive and negative
5,001-digit Python integers and restore the original limit afterwards.

These limits bound representation work; they do not define a physical rig-count
maximum. Within the budgets, finite nonnegative whole counts remain exact,
including scientific notation and `9007199254740993`. Counts above `2**64 - 1`
retain Python integers in an object-dtype Series; ordinary counts retain pandas
numeric dtype inference. Caller Decimal settings and flags are unchanged. The
shared decimal-token parser and depth conversion are unchanged.

| Detection test node | Criterion |
| --- | --- |
| `tests/unit/baker_hughes/test_count_resource_budget.py::test_rejects_expanded_count_before_integer_allocation` | Both real XLSX routes reject compact extreme exponents and 4,097 expanded digits before an allocation sentinel. |
| `tests/unit/baker_hughes/test_count_resource_budget.py::test_public_loaders_preserve_counts_within_budgets` | Both routes preserve exact boundary values, long mantissas, scientific notation, stripped tokens and extreme-exponent zero. |
| `tests/unit/baker_hughes/test_count_resource_budget.py::test_unsigned_storage_boundary_keeps_exact_values` | Values at and above the unsigned 64-bit storage boundary retain exact integers. |
| `tests/unit/baker_hughes/test_count_resource_budget.py::test_overlong_token_is_rejected_before_decimal_parsing`; `tests/unit/baker_hughes/test_count_resource_budget.py::test_public_loaders_reject_overlong_count_token` | 4,097-character tokens, including zero, are rejected before Decimal parsing and through both XLSX routes. |
| `tests/unit/baker_hughes/test_count_resource_budget.py::test_unprintable_integer_retains_row_diagnostic` | Positive and negative integers refused by the interpreter retain the exact count-token resource rejection and source row before Decimal parsing. |
| `tests/unit/baker_hughes/test_count_resource_budget.py::test_budget_boundaries_preserve_decimal_context_and_series_identity`; `tests/unit/baker_hughes/test_count_resource_budget.py::test_existing_invalid_count_diagnostics_are_retained`; `tests/unit/baker_hughes/test_count_resource_budget.py::test_count_token_limit_does_not_change_depth_parsing` | Context, Series identity, existing invalid-count diagnostics and shared depth parsing remain unchanged. |

Table 15-1. Synthetic count resource-budget detection criteria.

Whole-workbook size, worksheet cardinality and general depth-token resource
budgets remain unestablished. Synthetic regressions do not qualify source
workbooks; source revision, independent counts, physical depth units, datum and
signed QA evidence remain UNVERIFIED under #1336.

Revision-8 count-budget evidence (SHA-256 of `loader.py`):
`58320c57e0450143e9cede309e27224214db365aac1277ef403b2f4cbe563dfd`.

Revision-9 diagnostic evidence (SHA-256 of `loader.py`):
`0cfee35d3bc04ae1c10193a7b3b40476d583caecf93431b00caefa4b95bd4a3b`.
The domain suite passes all 318 cases in `tests/test_baker_hughes_loader.py`
and `tests/unit/baker_hughes/`, compared with 316 at the preceding revision.
The two added cases fail before the diagnostic change and pass afterwards.

## 16. Calendar dates, labels and row identity (issue #1863)

The pivot loader, summary loader and report accept `YYYY-MM-DD`, month-first
`M/D/YYYY`, and date or midnight datetime cells without a timezone. Each cell is
read alone, so row order cannot change its meaning. Blank pivot dates stay missing.
Day-first text, numbers, times, timezones, partial dates and other text raise
`ValueError` with the field and row, also when a filter would remove that row.

Dimension cells are text or blank and are kept as written, including `NA`. Other
types raise `ValueError` before filtering or sorting; codes are not converted.

A summary state is a supplied label, not a unique key. Repeated, blank and
total-like labels stay in source order. Duplicates, totals and overlaps are not
detected, and `complete` statuses do not imply uniqueness or independent counts.

Detection tests are in `tests/unit/baker_hughes/test_interpretation_contract.py`;
all workbooks there are synthetic. Source-workbook qualification stays open in #1336.

## 17. Distributed documentation (#1338)

Keep the draft pack with the loaders so readers can check the input rules
and their limits for the version they use. On 2026-12-21, a build of member
0.1.0 in a temporary directory with Python 3.12 and setuptools 82.0.0 produced
the following Markdown inventory. Paths omit the source archive's versioned
top directory.

| Archive | Markdown files |
| --- | --- |
| Wheel | `worldenergydata/baker_hughes/docs/agent-pack.md` |
| Source | `README.md` and `src/worldenergydata/baker_hughes/docs/agent-pack.md` |

The wheel also carries the README text in its metadata. Neither archive
contains the repository's `docs/date-parser-inventory.md`. The existing
package rules already implement this policy.

`tests/unit/baker_hughes/test_packaging.py::test_distributed_documentation`
builds both archives, checks the Markdown inventory and compares the shipped
pack bytes with the source. This check leaves the independent workbook
review in #1336 open.

On 2026-12-22 the member was rebuilt with `uv build` 0.13.10 (isolated
setuptools 84.2.1) from a copy in a temporary directory. The results match
the table above.

| Archive | File | Entries | Package documents |
| --- | --- | --- | --- |
| Wheel | `worldenergydata_baker_hughes-0.1.0-py3-none-any.whl` | 10: 4 Python modules, 2 documents, 4 `dist-info` files | `docs/agent-pack.md`, `docs/implementation-map.json` |
| Source | `worldenergydata_baker_hughes-0.1.0.tar.gz` | 15 files: the same 6 package files, `README.md`, `pyproject.toml`, `setup.cfg`, `PKG-INFO` and 5 `egg-info` files | the same 2 documents |

The implementation map (#1337) ships through the `**/*.json` rule. It was
missing from the Markdown-only table above.

Decision: the pack and the map are developer documents. No module of the
member names either one or builds a path from its own installed location,
and importing every module opens neither; loader calls are not exercised. They still ship, so anyone with an
installed version can read the input rules and limits for that version.
Because they sit inside the package, they also match its exact code. The
member's top-level `docs/` folder never ships.

The archive test now also checks that the wheel carries the map
byte-for-byte, and that no `docs/` path is in the source archive. It is
marked slow and runs in the nightly run and the PR gate. Three fast tests
run without a build in every default run.
`test_package_data_ships_exactly_the_pack_documents` reads the
package-data rules from `pyproject.toml` and requires them to select exactly
the pack and the map. If the `**/*.md` rule is dropped, it fails.
`test_no_module_names_the_pack_or_locates_its_own_files` scans every
module, nested ones included, for either document name and for `__file__`,
`importlib.resources`, `pkgutil` or `pkg_resources`, the ways a module can
reach files shipped inside it. `test_importing_every_module_opens_no_pack_document`
imports and reloads every module with `open` recorded and fails if any path
under `docs/` is opened. If either fails, the documents have become runtime
data and this decision must be revisited.

## 18. Test evidence index (#1336)

This index covers the loader test file and every `test_*.py` file in
`tests/unit/baker_hughes/`: 116 test definitions in 13 files. A parametrised
test counts once. Tests of other modules that import this package are outside
the index. Every input below is a repository fixture or a workbook built in
the test. None of them is an independently derived source value, so this index
does not qualify the source workbook. `test_evidence_index.py` fails when a
file is added or removed, or a count changes, without updating this table.

| Test file | Test definitions | What it detects |
| --- | --- | --- |
| `tests/test_baker_hughes_loader.py` | 13 | Loader output columns, types, filters and report keys on the two fixtures |
| `tests/unit/baker_hughes/test_analysis.py` | 15 | Date totals, trailing means and refused windows, counts and dates |
| `tests/unit/baker_hughes/test_count_resource_budget.py` | 9 | Count-token and integer-allocation budgets (#1859) |
| `tests/unit/baker_hughes/test_dimension_contract.py` | 7 | Missing and absent report dimensions (#1335) |
| `tests/unit/baker_hughes/test_evidence_index.py` | 2 | This index against the test files |
| `tests/unit/baker_hughes/test_implementation_map.py` | 1 | The implementation map against the code (#1337) |
| `tests/unit/baker_hughes/test_interpretation_contract.py` | 10 | Calendar dates, text labels and retained rows (#1863) |
| `tests/unit/baker_hughes/test_numeric_contract.py` | 21 | Count rejection, depth values and declared units (#1334) |
| `tests/unit/baker_hughes/test_packaging.py` | 4 | Documents shipped in the wheel and source archive (#1338) |
| `tests/unit/baker_hughes/test_report.py` | 5 | Date completeness in the report (#1335) |
| `tests/unit/baker_hughes/test_schema_contract.py` | 22 | Workbook schema drift and unmatched filters (#1335) |
| `tests/unit/baker_hughes/test_smoke.py` | 2 | Package import and public loader names |
| `tests/unit/baker_hughes/test_workbook_evidence.py` | 5 | Workbook byte fingerprint with qualification `NOT_EVALUATED` |

Limits of the three section 4 regression examples:

| Example | What it shows | What it does not show |
| --- | --- | --- |
| `tests/test_baker_hughes_loader.py::TestPivotTableLoader::test_pivot_filters_by_country` | The pivot fixture's 8 rows include 1 Canada row, so the country filter keeps 7, all United States | The 7 comes from the fixture, not an independent count. The test does not check which rows are kept or any count value |
| `tests/test_baker_hughes_loader.py::TestSummaryLoader::test_summary_row_count` | 6 states times 3 dates melt to 18 rows | The test checks the shape only. It does not check that each state and date pair appears once, or any count value |
| `tests/test_baker_hughes_loader.py::TestIngestionReport::test_generate_report_from_pivot` | The report names its source, has the date range, basin and state keys, and its `record_count` equals the frame's length | `record_count` is compared with the same frame, so it cannot find a loader error. The values under each key are not checked |

The source workbook revision, its units, independently derived counts, the
deputy quality role and the route for signed QA records still wait on the
maintainer under #1336.
