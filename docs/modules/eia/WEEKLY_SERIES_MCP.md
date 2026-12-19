# `eia_weekly_series` MCP tool

The tool returns one EIA weekly series between two week-ending dates, oldest week first, from a snapshot
bundled in this repo. Use it for U.S. crude and product stocks, refinery runs, imports and natural gas working storage.
It makes no network call. The snapshot is the EIA bulk files of 2026-12-16 (petroleum) and
2026-12-17 (natural gas), downloaded on 2026-12-19.

- Code: `packages/worldenergydata-eia/src/worldenergydata/eia/weekly_mcp.py` (`mcp_tool`, `MCP_INPUT_SCHEMA`)
- Function underneath: `worldenergydata.eia.bulk.weekly_feed_records`
- Snapshot: `data/modules/eia_weekly/` (one CSV per feed and the sidecar `eia_weekly_series.json`)
- Snapshot script: `scripts/mcp/build_eia_weekly_snapshot.py`
- Parity fixture: `tests/fixtures/mcp/eia_weekly_series.json`; tests: `tests/unit/eia/test_weekly_mcp.py`

## Input

| Field | Meaning |
|---|---|
| `feed` | `petroleum_weekly` or `gas_storage_weekly` |
| `series` | A series id from the list below, belonging to that feed |
| `start_date`, `end_date` | ISO dates `YYYY-MM-DD`, inclusive, `start_date` not after `end_date` |

The tool refuses input outside the list or outside the snapshot coverage of the series. The error names the field,
and for dates it gives the covered range. Dates are never clipped to the coverage.

## Output

`rows` (each `week_ending` and `value`), `unit`, `series_name`, `coverage`, `release_date` (the EIA manifest
`last_updated` of the bulk file), `snapshot_age_days` (days since download) and `source`. `source` holds the bulk-file
address, its SHA-256, the retrieval date, the snapshot SHA-256 and the licence.
EIA leaves some values blank or withholds them. Those come back as `null` and are not filled.
EIA revises recent weeks, so a later release can differ from the snapshot.

## Documented series

Names and units below are copied from the bulk file. None were typed by hand.

| Series | Feed | EIA name | Unit | First week |
|---|---|---|---|---|
| `WCESTUS1` | petroleum_weekly | U.S. Ending Stocks excluding SPR of Crude Oil | Thousand Barrels | 1982-08-20 |
| `WCRSTUS1` | petroleum_weekly | U.S. Ending Stocks of Crude Oil | Thousand Barrels | 1982-08-20 |
| `WCSSTUS1` | petroleum_weekly | U.S. Ending Stocks of Crude Oil in SPR | Thousand Barrels | 1982-08-20 |
| `WTESTUS1` | petroleum_weekly | U.S. Ending Stocks excluding SPR of Crude Oil and Petroleum Products | Thousand Barrels | 1990-01-05 |
| `WTTSTUS1` | petroleum_weekly | U.S. Ending Stocks of Crude Oil and Petroleum Products | Thousand Barrels | 1990-01-05 |
| `WGTSTUS1` | petroleum_weekly | U.S. Ending Stocks of Total Gasoline | Thousand Barrels | 1990-01-05 |
| `WDISTUS1` | petroleum_weekly | U.S. Ending Stocks of Distillate Fuel Oil | Thousand Barrels | 1982-08-20 |
| `WKJSTUS1` | petroleum_weekly | U.S. Ending Stocks of Kerosene-Type Jet Fuel | Thousand Barrels | 1982-08-20 |
| `WCRFPUS2` | petroleum_weekly | U.S. Field Production of Crude Oil | Thousand Barrels per Day | 1983-01-07 |
| `WCRRIUS2` | petroleum_weekly | U.S. Refiner Net Input of Crude Oil | Thousand Barrels per Day | 1982-08-20 |
| `WGIRIUS2` | petroleum_weekly | U.S. Gross Inputs into Refineries | Thousand Barrels per Day | 1990-01-05 |
| `WCRIMUS2` | petroleum_weekly | U.S. Imports of Crude Oil | Thousand Barrels per Day | 1990-01-05 |
| `WCRNTUS2` | petroleum_weekly | U.S. Net Imports of Crude Oil | Thousand Barrels per Day | 2001-11-09 |
| `WTTIMUS2` | petroleum_weekly | U.S. Imports of Crude Oil and Petroleum Products | Thousand Barrels per Day | 1991-02-08 |
| `WTTNTUS2` | petroleum_weekly | U.S. Net Imports of Crude Oil and Petroleum Products | Thousand Barrels per Day | 1991-02-08 |
| `WGFUPUS2` | petroleum_weekly | U.S. Product Supplied of Finished Motor Gasoline | Thousand Barrels per Day | 1991-02-08 |
| `NW2_EPG0_SWO_R48_BCF` | gas_storage_weekly | Weekly Lower 48 States Natural Gas Working Underground Storage | Billion Cubic Feet | 2010-01-01 |
| `NW2_EPG0_SWO_R31_BCF` | gas_storage_weekly | Weekly East Region Natural Gas Working Underground Storage | Billion Cubic Feet | 2010-01-01 |
| `NW2_EPG0_SWO_R32_BCF` | gas_storage_weekly | Weekly Midwest Region Natural Gas Working Underground Storage | Billion Cubic Feet | 2010-01-01 |
| `NW2_EPG0_SWO_R33_BCF` | gas_storage_weekly | Weekly South Central Region Natural Gas Working Underground Storage | Billion Cubic Feet | 2010-01-01 |
| `NW2_EPG0_SSO_R33_BCF` | gas_storage_weekly | Weekly Salt Region Natural Gas Working Underground Storage | Billion Cubic Feet | 2010-01-01 |
| `NW2_EPG0_SNO_R33_BCF` | gas_storage_weekly | Weekly Nonsalt Region Natural Gas Working Underground Storage | Billion Cubic Feet | 2010-01-01 |
| `NW2_EPG0_SWO_R34_BCF` | gas_storage_weekly | Weekly Mountain Region Natural Gas Working Underground Storage | Billion Cubic Feet | 2010-01-01 |
| `NW2_EPG0_SWO_R35_BCF` | gas_storage_weekly | Weekly Pacific Region Natural Gas Working Underground Storage | Billion Cubic Feet | 2010-01-01 |

## Source and licence

- [EIA bulk download facility](https://www.eia.gov/opendata/bulkfiles.php): [PET.zip](https://www.eia.gov/opendata/bulk/PET.zip) (category
  "Weekly Supply Estimates") and [NG.zip](https://www.eia.gov/opendata/bulk/NG.zip) (category
  "Weekly Working Gas in Underground Storage"). Release dates come from the [manifest](https://www.eia.gov/opendata/bulk/manifest.txt). No API key is needed.
- EIA content is a US Government work in the public domain. See the [EIA copyright and reuse policy](https://www.eia.gov/about/copyrights_reuse.php).

## Refresh

```bash
curl -o RAW/PET.zip https://www.eia.gov/opendata/bulk/PET.zip
curl -o RAW/NG.zip https://www.eia.gov/opendata/bulk/NG.zip
curl -o RAW/manifest.txt https://www.eia.gov/opendata/bulk/manifest.txt
uv run python scripts/mcp/build_eia_weekly_snapshot.py --raw-dir RAW \
    --retrieved-at <UTC download time, ISO 8601> --fixture tests/fixtures/mcp/eia_weekly_series.json
```

Keep `RAW` outside the checkout. Each CSV must stay under the 1000 KB pre-commit limit. Petroleum is about 860 KB in December 2026.
The website side (`mcp-server/tools/` in aceengineer-website) is a separate step.
