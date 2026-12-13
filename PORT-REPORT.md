# FDAS reference pipeline port

All eight changes from `codex/wdb875-work` at `690fd2553217934cc21bd420071fe5cf431ec5d4` were applied to `port/saved-wdb875` at `42f15ddde26abad85c840bd8db3fe33748c3042a`. The calculation fix is present. Test execution remains unverified.

## Changes and conflict resolution

The four existing scripts in lean main matched the original file hashes in the patch. The other four paths were new. All eight paths passed `git apply --check`, and all eight resulting file hashes matched the saved patch. No hunks required manual resolution or were dropped.

| File | Change retained |
| --- | --- |
| `generate_financial_summary_V30.py` | Replaces the implicit 0.2 injector ratio with a required, finite, nonnegative deck value. Applicable pump triggers and caps also come from the deck. Checks monthly WTI coverage and the host CAPEX allocation window, uses separate MIRR rates, validates lookup joins, excludes D&C totals rows without well identity, and writes the summary headers, counts and diagnostics. |
| `build_multi_year_lease_matrix1.py` | Keeps WAR spreadsheet dispatch and infers headers on delimited WAR input. Uses the API and lease fields from headerless OGORA records, counts oil on product O rows, prevents archive member names from colliding, validates lookup joins and preserves unknown water through aggregation and workbook output. |
| `ogora_to_chronological.py` | Reads all text and CSV members and removes exact duplicates within each archive. Reads water from column 7, filters oil by product code, checks joins and marks missing water or price as `NOT_EVALUATED`. |
| `extract_drilling_completion_days.py` | Validates lookup joins and counts post-total-depth WAR rows with blank or absent remarks in a separate diagnostic. The existing activity-code interval calculation still supplies drilling and completion days. |
| `fdas_known_defects.html` | Records the scope of each correction, its regression evidence, historical test results and unresolved engineering assumptions. |
| `test_day_diagnostics.py` | Adds synthetic checks for blank remarks and ambiguous borehole lookups. |
| `test_financial_defects.py` | Adds checks for required count inputs, counts and costs, MIRR, WTI coverage, CAPEX allocation and workbook output. |
| `test_production_defects.py` | Adds the shared reference loader and tests for reader identity, archive handling, spreadsheet dispatch, joins and missing water. |

Lean main's pytest selectors and import mode remain in place. Neither `pyproject.toml` nor `uv.lock` changed. The assetutilities pin remains `v0.2.1`, so lock regeneration was unnecessary.

## Test command and results

The same command was run twice, first with the saved tests against the original lean-main scripts and then with all eight changes present.

```sh
uv run --frozen --extra dev pytest tests/unit/fdas/reference/test_day_diagnostics.py tests/unit/fdas/reference/test_financial_defects.py tests/unit/fdas/reference/test_production_defects.py --no-cov -p no:cacheprovider -q
```

Both attempts exited 2 before pytest started. The sandbox made the uv cache read-only, so uv could not create a temporary lock file. Neither attempt collected or executed any tests. The identical error occurred before and after the calculation changes. The patch passed the reverse application check, and `git diff --check` passed.

## Open verification

The [November 21 triage entry](docs/reports/2026-11-21-open-pr-triage.md) for [PR 1706](https://github.com/vamseeachanta/worldenergydata/pull/1706) records two CI collection errors at the saved head. Both the day and financial test modules import `test_production_defects` as a top-level module. CI reported `ModuleNotFoundError: test_production_defects`. The saved imports were retained per review. Unmodified lean main contains none of the three test modules, so those two collection errors belong to the saved tests. The local uv failure occurred earlier and did not reproduce or clear them.

Verification remains open until the three modules collect and run under the repository's configured import mode. Historical pass counts in the defect register apply only to the revisions cited there.
