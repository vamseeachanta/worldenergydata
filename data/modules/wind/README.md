# Wind data

| File | Content | Source | Vintage |
| --- | --- | --- | --- |
| `uswtdbCSV.zip` | 77,839 US turbines. Record in `uswtdb_source.json` | USGS US Wind Turbine Database | Release 9.1, 28 September 2026 |
| `uswtdbGeoJSON.zip`, `uswtdbSHP.zip` | The same database as map layers. **Old: do not mix with the CSV** | USGS | Release 3.2, October 2020 |
| `uswtdb_v3_2_20201014_codebook.xlsx` | Column meanings and units | USGS | Release 3.2 |
| `irena_offshore_installed_cost_2010_2024.csv` | Offshore wind installed cost, 2024 USD per kW | IRENA | 2010 to 2024 |
| `offshore_wind_policy_events.csv` | 33 offshore wind policy events, each with source links | Government and trade press | November 2010 to December 2026 |

Refresh the CSV with `python scripts/wind/refresh_uswtdb.py`; USGS publishes about
every three months. Columns and limits:
[docs/data/uswtdb.md](../../../docs/data/uswtdb.md).

Loaders: `worldenergydata.wind`.
