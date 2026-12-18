# Offshore value chain: company figures

Sourced 2025 figures for the six roles in the offshore oil and gas supply chain:
operators, drilling contractors, well services, subsea, floating production and
support vessels. See the
[coverage review](../../../docs/data-coverage/offshore-value-chain-2026-12.md)
for what the repository holds in each role and what is missing.

| File | One row is |
| --- | --- |
| `curated/company_metrics.csv` | One figure for one company and one period, with its source |
| `curated/sbm_offshore_fleet.csv` | One floating unit in SBM Offshore's 2025 annual report |

- `BASIS` says what the figure covers. Do not rank companies across different
  bases: total-company revenue, a segment and a product line are not comparable.
- `boe` includes gas. `b/d` is liquids only.
- For units under construction, `FIRST_PRODUCTION_YEAR` is the planned year.
- Figures are copied, not estimated. A company without a sourced figure has no row.
