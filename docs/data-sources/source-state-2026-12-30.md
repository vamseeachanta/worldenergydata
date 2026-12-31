# The 14 public sources: state on disk, 30 Dec 2026

> Superseded the same night by the reload into the permanent data folder. The current state is
> [`source-state.md`](source-state.md), measured by `scripts/audit/source_state.py`. This page is kept as the record
> of what was lost.

**Answer.** Measured on disk today, 3 of the 14 are loaded, 3 are raw only, 7 are a sample and 1 is planned. The dashboard says
8 are loaded. Its count comes from the record counts of the 18 Dec 2026 refresh, but that run wrote its loaded tables inside
a job checkout, which has since been deleted. Those tables were not found in the places searched;
one could not be searched, because the search timed out.

What each state means:
- **loaded**: the full table is on disk now.
- **raw only**: the publisher's files are in the data folder, but no loaded table is.
- **sample**: only a small table or an example is kept.
- **planned**: nothing is kept.

The checks were made in a clone at commit 8ac59e9f and in the data folder.

| Source | State on disk | What is there now (records) | Last refresh | 18 Dec run (records; not kept) |
|---|---|---|---|---|
| BSEE wells, leases, production | raw only | 28 GB of raw ZIP and BIN files in the data folder (second copy made 31 Dec), plus 67 small files in the repo | raw files 26 Nov; run 18 Dec | 2,043,054 |
| EIA energy statistics | sample | Weekly petroleum (2,307 rows) and gas storage (885 rows) | 21 Dec | 789,493 |
| Offshore safety (BSEE incidents) | raw only | 7.2 GB raw in the data folder, plus small tables in the repo (annual counts 200 rows, equipment failures 1,069 as of the 19 Dec file; #2979 cut it to 477 rows on 30 Dec) | run 18 Dec | 482,663 |
| Norway (Sodir) | sample | A 2-row example in `examples/` | run 18 Dec | 11,864 |
| United Kingdom (NSTA) | sample | A 12-row example in `examples/` | run 18 Dec | 2,782 |
| Waves and wind (NDBC, ERA5) | sample | First-set percentiles (56 rows) and manifest | 13 Dec; run 18 Dec | 48 |
| Wind farms and turbines (USWTDB) | loaded | USWTDB file with 77,839 turbines, plus 583 rows of curated tables | 18 Dec | 77,839 |
| Oil price | loaded | 800 monthly prices in the repo | 18 Dec | 800 |
| Ship accidents (MAIB, USCG, OSHA) | loaded | 9,042-row incident snapshot in the repo, plus 0.16 GB raw in the data folder | snapshot 21 Dec; metadata 15 May | not in run |
| Cost index (PPI) | sample | 678-row cost component series in the repo, curated by hand | 27 Dec | not in run |
| Installation vessels and rigs | sample | 163 construction vessels (`construction_vessels.csv`); 3,380 rows across the 8 curated CSVs | no date recorded | not in run |
| LNG terminals | sample | 227 terminals | 15 May | not in run |
| Texas RRC (with Oklahoma, Kansas, Colorado) | raw only | 5.3 GB raw, plus 0.5 GB for the three other states, in the data folder | raw files 1 Jul | not in run |
| Mexico, Brazil, Canada | planned | Only a 10-row Canadian sample file | none | not in run |

Sources for the counts: `data/freshness-scorecard.json` (report date 18 Dec), `data/modules/*/_metadata.json`, and row
counts of the files themselves (header line not counted). To make "loaded" true again, run the refresh with
`WORLDENERGYDATA_DATA_DIR` set to the absolute path of the data folder. The second-copy task then copies the loaded tables (see `storage-plan.md`).
