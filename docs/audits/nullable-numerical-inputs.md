# Nullable numerical inputs

A missing assumption could pass FieldEcon validation. On the default four-system
table, replacing one required value for `subsea15` with `pd.NA` left
`valid=True` for each of the five required parameters with both `Float64`
and `Int64` columns. A comparison such as `(column < 0).any()` skips the
missing comparison. Two required columns had no value check at all.

## Boundaries inspected for #1873

| Entry point | Reduction and treatment of missing inputs |
| --- | --- |
| FieldEcon `AssumptionsManager.validate` | Checks all required columns as NumPy floats with missing values represented by NaN. Reports the parameter and affected development systems. The three existing nonnegative checks and missing-system warnings remain in place. |
| FieldEcon `adapters.contract.to_fieldecon_production` | Checks pandas year and month for missing values before reducing the month range. Absent volumes remain missing. Unreadable supplied volumes raise. |
| FieldEcon `core.financial.validate_cashflow_stream` | Converts to NumPy floats before summarizing. Counts non-finite entries and retains NaN in the statistics. |
| Mexico CNH `SenerProductionAdapter.fieldecon_inputs` | Checks completeness and signs after conversion to a NumPy float array. |
| BSEE `SanctionedProjectDataset.validate_schema` | Tests cost and depth columns for missing values before accepting their ranges. |
| Metocean `JointProbabilityModel.fit` | Rejects missing Hs and Tp before the pandas finite and positive reductions. |
| BSEE financial `validate_production_data` and `FinancialAnalyzer.run_analysis` | Counts missing values in each numeric volume column and reports them with the negative check. The run unpacks the `(is_valid, errors)` result before testing it; before this, a tuple was always truthy and no failed check stopped the run. |
| Cost `calibration.capex_estimator.conformal_radius` | Tests the NumPy float array of residuals for non-finite and negative values. |

The regression cases in `tests/unit/fieldecon/core/test_config.py` supply a
complete column first, then change a single cell and check the diagnostic.
They exercise the public validator. Optional assumptions and lookup fallback
behavior are outside this check.
