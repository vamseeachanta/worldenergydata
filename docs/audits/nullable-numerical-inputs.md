# Nullable numerical inputs

A missing assumption could pass FDAS validation. On the default four-system
table, replacing one required value for `subsea15` with `pd.NA` left
`valid=True` for each of the five required parameters with both `Float64`
and `Int64` columns. A comparison such as `(column < 0).any()` skips the
missing comparison. Two required columns had no value check at all.

## Boundaries inspected for #1873

| Entry point | Reduction and treatment of missing inputs |
| --- | --- |
| FDAS `AssumptionsManager.validate` | Checks all required columns as NumPy floats with missing values represented by NaN. Reports the parameter and affected development systems. The three existing nonnegative checks and missing-system warnings remain in place. |
| FDAS `adapters.contract.to_fdas_production` | Checks pandas year and month for missing values before reducing the month range. Absent volumes remain missing. Unreadable supplied volumes raise. |
| FDAS `core.financial.validate_cashflow_stream` | Converts to NumPy floats before summarizing. Counts non-finite entries and retains NaN in the statistics. |
| Mexico CNH `SenerProductionAdapter.fdas_inputs` | Checks completeness and signs after conversion to a NumPy float array. |
| BSEE `SanctionedProjectDataset.validate_schema` | Tests cost and depth columns for missing values before accepting their ranges. |
| Metocean `JointProbabilityModel.fit` | Rejects missing Hs and Tp before the pandas finite and positive reductions. |
| Cost `calibration.capex_estimator.conformal_radius` | Tests the NumPy float array of residuals for non-finite and negative values. |
| BSEE `financial.validators.validate_production_data` and `validate_drilling_data` | Count missing production volumes and day counts that are not numbers; a blank day count stays allowed as unknown. Infinite volumes and day counts are refused, and so are tables the oil analysis cannot use: no rows, a missing month or no oil column (`OIL_BBL` or `MON_O_PROD_VOL`); validate-only applies the same checks. `FinancialAnalyzer.run_analysis` now stops on a failed check, calculates through the cash-flow calculator's own interface and fails when no development is evaluated. Since 23 Dec 2026 production is read from `*production*.csv` or `.xlsx` files in the input directory, and workbook text such as `n/a` stays text so validation refuses it. Before 22 Dec 2026 a real run stopped in loading, before validation: the analyzer passed dates the production loader does not take and called a drilling loader that does not exist. Until 23 Dec 2026 the production loader also called an `APIData` method that does not exist. With the input supplied directly, it tested the returned `(is_valid, errors)` tuple, which is always true, called the calculator with argument names it does not take, so every development failed, and then ended in an error at a missing `validate_results`. |

The regression cases in `tests/unit/fdas/core/test_config.py` supply a
complete column first, then change a single cell and check the diagnostic.
They exercise the public validator. Optional assumptions and lookup fallback
behavior are outside this check.
