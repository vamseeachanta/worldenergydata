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
| `curated/offshore_production_by_operator.csv` | One operator, region and year: US Gulf, Brazil and Norway, 2019 to 2025 |
| `curated/company_reported_production.csv` | One company, year and scope, as the company reports it |
| `curated/world_offshore_production.csv` | One published world offshore total |
| `curated/world_offshore_search_log.csv` | One publisher checked for a world offshore series |

- `BASIS` says what the figure covers. Do not rank companies across different
  bases: total-company revenue, a segment and a product line are not comparable.
- `boe` includes gas. `b/d` is liquids only.
- For units under construction, `FIRST_PRODUCTION_YEAR` is the planned year.
- Figures are copied, not estimated. A company without a sourced figure has no row.

## Production

Two production tables measure different things. Do not add or rank them together.

- **By operator** counts all the output of the fields a company runs, from
  regulators: BSEE, ANP and Sodir. Operators add up to the published regional
  total within 0.1%.
- **Company reported** counts only the company's own share, worldwide and mostly
  including onshore. `SCOPE` marks the few offshore parts companies publish.

Columns ending in `KBD` are thousand barrels of liquids a day. `KBOED` adds gas as
oil equivalent. `production.add_volumes` and `production.total` raise an error
rather than mix them.

Limits:

- US Gulf operators are the legal entities BSEE lists, so one group can appear
  several times: Shell, Talos and Chevron (which also owns Union Oil and Hess) do.
- ANP stopped publishing well files in bulk after 2023. For 2024 and 2025 each
  Brazilian field keeps its December 2023 operator.
- A Norwegian field counts for the whole year under its operator on 31 December.
- Gas is gross in the US Gulf and Brazil, and sales gas in Norway.
- BP includes its Rosneft share in 2019 and 2020, and excludes it after that.

**World total.** No agency was found to publish a current yearly offshore series. The
[2026 Statistical Review][ei26] has none. EIA and IEA each gave about 27 million
b/d of oil, for 2015 and 2016. For 2024, Rystad Energy says 28.4 and Clarksons
Research says 25.2. All four are estimates. The search log lists
what was checked and what could not be opened.

These tables publish public regulator and company totals by name. The
[operator aggregation policy](../bsee/operator-aggregation-denylist.md) is a
review aid for public safety reports and does not restrict them.

[ei26]: https://assets.kpmg.com/content/dam/kpmgsites/au/pdf/2026/statistical-review-of-world-energy.pdf
