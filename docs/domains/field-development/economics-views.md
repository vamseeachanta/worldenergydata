# Two economics views, on purpose (#832)

The repository reports field economics in two ways. They answer different
questions and their numbers must not be compared.

| | Field benchmark | Country reference chains |
|---|---|---|
| Code | `production/unified/benchmark_report.py` with `cross_basin.fiscal_sensitivity` | `<country>/reference_chain.py` (Brazil, Canada, Norway, Spain, UK; Australia is a no-production placeholder) through the FieldEcon `CashflowEngine` |
| Label | `historical_post_tax_discounted_no_capex` (`meta.economics_label` in `reports/field_benchmark/_facts.json`) | `chain_plumbing_pre_tax` (`economics_label` in each chain's result) |
| Tax | Post-tax, simplified per-country fiscal approximations | Pre-tax |
| Discounting | Monthly at the fixed 10 % rate | Undiscounted totals |
| Period | Historical production only | Production the loader returns |
| Capex | Excluded | FieldEcon cost model |
| Purpose | Rank regions on a common historical cash-flow proxy | Prove the loader → FieldEcon chain for each country |

Decision (22 Dec 2026): keep both, labelled; do not re-point the benchmark at
the chains. The chains return different keys per country, and the benchmark
needs one common fiscal basis across regions. Neither view is an investment
NPV.

`tests/unit/economics/test_npv_mirr_parity.py` pins the shared finance
helpers (NPV, MIRR, IRR) to each other and to numpy-financial. It does not
exercise the inline monthly discounting in `cross_basin.fiscal_sensitivity`
or the chains' undiscounted sums.
`tests/unit/production/unified/test_economics_views.py` keeps the two labels
distinct and present.
