# EIA weekly series snapshot

This is the bundled data of the `eia_weekly_series` MCP tool. The tool is described in `docs/modules/eia/WEEKLY_SERIES_MCP.md`.

| File | Holds |
|---|---|
| `eia_petroleum_weekly.csv` | 32695 rows `series,week_ending,value` from [PET.zip](https://www.eia.gov/opendata/bulk/PET.zip), released 2026-12-16T20:04:45-05:00 |
| `eia_gas_storage_weekly.csv` | 7080 rows from [NG.zip](https://www.eia.gov/opendata/bulk/NG.zip), released 2026-12-17T16:11:49-05:00 |
| `eia_weekly_series.json` | Sidecar: SHA-256 of each CSV and each bulk file, release dates, retrieval time, series names, units and coverage |

- Source: U.S. Energy Information Administration bulk files, downloaded 2026-12-19T06:24:44+00:00.
- Licence: US Government work, public domain ([EIA copyright and reuse policy](https://www.eia.gov/about/copyrights_reuse.php)).
- Written by `scripts/mcp/build_eia_weekly_snapshot.py`. Do not edit by hand: the tool checks each CSV against its SHA-256.
