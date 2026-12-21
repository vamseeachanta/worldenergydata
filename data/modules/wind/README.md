# Wind data

| File | Content | Source | Vintage |
| --- | --- | --- | --- |
| `uswtdbCSV.zip` | 77,839 US turbines. Record in `uswtdb_source.json` | USGS US Wind Turbine Database | Release 9.1, 28 September 2026 |
| `irena_offshore_installed_cost_2010_2024.csv` | Offshore wind installed cost, 2024 USD per kW | IRENA | 2010 to 2024 |
| `offshore_wind_policy_events.csv` | 37 offshore wind policy events, each with source links | Government and trade press | November 2010 to December 2026 |
| `irena_offshore_installed_cost_2010_2025_usd2025.csv` | Offshore wind installed cost, 2025 USD per kW (2025 edition, restated; not the same column as the 2024 USD file) | IRENA | 2010 to 2025 |
| `offshore_wind_cost_basis_2024usd.csv`, `offshore_wind_cost_basis_inputs.json` | NREL, BVG and IRENA capital costs in 2024 USD/kW, with factors and unresolved scope items | NREL, BVG, IRENA, BLS, IRS | Read 20 December 2026 |
| `offshore_wind_limits_2026.csv` | Five Part 1D limits plus ports from Appendix B, with coverage and dates | WindEurope, Wood Mackenzie, GAO, Siemens Energy and others | 2026 |
| `us_wind_capacity_eia_vs_doe_2000_2026.csv` | 26 year-end US wind totals checked against DOE plus partial October 2026 | EIA, US Department of Energy and Berkeley Lab | 2000 to 2026 |
| `us_wind_capacity_gap_by_year.csv`, `us_wind_capacity_gap_projects.csv` | Why EIA is more than 1 % below the Department of Energy total in seven years, and the projects behind it | EIA, USGS and Berkeley Lab | Read 19 December 2026 |

Refresh the CSV with `python scripts/wind/refresh_uswtdb.py`; USGS publishes about
every three months. Column meanings and units are in the metadata file inside
`uswtdbCSV.zip`. For a map layer, build GeoJSON from the CSV with
`python scripts/wind/build_uswtdb_geojson.py <output.geojson>`; do not commit it. Columns and limits:
[docs/data/uswtdb.md](../../../docs/data/uswtdb.md).

Each new CSV has a JSON file of the same name with source addresses, retrieval date, licence or terms, row counts and SHA-256 of the files read.
Columns, method and limits: [docs/data/offshore_wind_cost_and_capacity_checks.md](../../../docs/data/offshore_wind_cost_and_capacity_checks.md).
[Article figures before and after conversion](../../../docs/data/offshore_wind_article_impact.md).
Rebuild the cost basis table with `python -m worldenergydata.wind.cost_basis data/modules/wind`.

Loaders: `worldenergydata.wind`.
