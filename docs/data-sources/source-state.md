# The 14 public sources: state on disk, 2026-12-31

**Answer.** The 2026-12-31 inventory reports 9 loaded, 1 raw only, 3 sample, 1 planned.

External figures and loaded states carry over from the 31 Dec snapshot. The data directory was unavailable for rechecking the manifests and table totals. Treat those results as unverified. Repository counts were checked against the tracked files.

The freshness register reads `source-state.json` from this directory. Folders marked `$WORLDENERGYDATA_DATA_DIR` are in the data directory. `repo:` marks files in this repository.

| Source | State | Records | Date | Folder | 18 Dec run (records) | Change |
|---|---|---:|---|---|---:|---:|
| BSEE platform and deepwater structures, pipeline permits and locations, qualified fields | loaded | 2,043,460 | 2026-12-31 | $WORLDENERGYDATA_DATA_DIR/modules/bsee/loaded | 2,043,054 | +0.02 % |
| EIA energy statistics | loaded | 790,603 | 2026-12-31 | $WORLDENERGYDATA_DATA_DIR/modules/eia/loaded | 789,493 | +0.14 % |
| Offshore safety (BSEE incidents) | loaded | 482,777 | 2026-12-31 | $WORLDENERGYDATA_DATA_DIR/modules/hse/loaded | 482,663 | +0.02 % |
| Norway (Sodir) | loaded | 11,867 | 2026-12-31 | $WORLDENERGYDATA_DATA_DIR/modules/sodir/loaded | 11,864 | +0.03 % |
| United Kingdom (NSTA) | loaded | 2,782 | 2026-12-31 | $WORLDENERGYDATA_DATA_DIR/modules/ukcs/loaded | 2,782 | +0.00 % |
| Open-Meteo forecasts (NDBC percentile sample) | loaded | 48 | 2026-12-31 | $WORLDENERGYDATA_DATA_DIR/modules/metocean/loaded | 48 | +0.00 % |
| Wind farms and turbines (USWTDB) | loaded | 77,839 | 2026-12-18 | repo:data/modules/wind/uswtdbCSV.zip | 77,839 |  |
| Oil prices (monthly and annual) | loaded | 800 | 2026-12-18 | repo:data/modules/oil_price/us_crude_oil_first_purchase_price.csv | 800 |  |
| Ship accidents (marine incident snapshot) | loaded | 9,042 | 2026-12-19 | repo:data/modules/marine_safety/mcp/marine_incident_snapshot.csv |  |  |
| Cost component series | sample | 678 | 2026-12-26 | repo:data/modules/cost/curated/cost_component_timeseries.csv |  |  |
| Installation vessels and rigs | sample | 163 | 2026-12-18 | repo:packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet/_data/curated/construction_vessels.csv |  |  |
| LNG terminals | sample | 227 | 2026-12-30 | repo:packages/worldenergydata-lng_terminals/src/worldenergydata/lng_terminals/_data/curated/terminals_seed.csv |  |  |
| Texas RRC (with Oklahoma, Kansas, Colorado) | raw only |  | 2026-07-04 | $WORLDENERGYDATA_DATA_DIR/modules/texas_rrc, $WORLDENERGYDATA_DATA_DIR/modules/oklahoma_occ, $WORLDENERGYDATA_DATA_DIR/modules/kansas_kgs, $WORLDENERGYDATA_DATA_DIR/modules/colorado_ecmc |  |  |
| Mexico, Brazil, Canada | planned | 0 |  |  |  |  |

Dates are UTC. Refresh dates come from the success manifest, raw dates from the newest file and repository dates from the last commit.

## Continual improvement

Retain the manifest and per-table row counts with each inventory so that later reviews can check refresh completeness.
