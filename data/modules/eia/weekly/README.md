# EIA weekly petroleum and gas storage series

31 weekly series from the open bulk files of the US Energy Information Administration
(EIA), for the `eia_weekly_series` tool. One row per week, one column per EIA series id.

| File | Content | Weeks | Period | Unit |
| --- | --- | ---: | --- | --- |
| `petroleum_weekly.csv` | 23 US petroleum series: stocks, refinery runs, production, trade, product supplied | 2,307 | 20 Aug 1982 to 11 Dec 2026 | thousand barrels; thousand barrels per day; percent (`WPULEUS3`) |
| `gas_storage_weekly.csv` | 8 working gas in underground storage series: Lower 48, five regions, salt and nonsalt | 885 | 1 Jan 2010 to 11 Dec 2026 | Bcf |

- **Source and dates:** `_metadata.json` gives each address, EIA release date, retrieval time and SHA-256.
- **Licence:** US Government public domain. Name EIA as the source, with the publication date.
- **Names and units:** `SERIES` in `worldenergydata.eia.weekly_series` lists every series.
- **Blank cells:** EIA lists no value for that week. Most are weeks before a series began.
- **Revisions:** values are as published on the release date. EIA may revise earlier weeks.

Refresh (no API key): `python scripts/eia/build_weekly_snapshot.py --raw-dir DIR`. The build stops
and keeps the old files if a series is missing, renamed, in another unit or has ended.

## Tool

`mcp_tool({"feed", "series", "start_date", "end_date"}, snapshot=load_snapshot(folder))` returns the
rows oldest first, with the unit, the release date and the age of the snapshot in days. A request for an
unknown series, or for dates outside the weeks held, is refused with the field name. The longest range
is 530 weeks. Weeks with no published value are listed in `weeks_without_value`.
