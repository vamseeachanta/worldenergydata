# The 14 public sources: state on disk, 30 Dec 2026

**Answer.** The 30 Dec inventory reported 3 loaded, 3 raw only, 7 samples and 1 planned across 14 sources.
The [31 Dec inventory](source-state.md) supersedes this record.

The 18 Dec scorecard (`data/freshness-scorecard.json`) gives eight sources both a record count and a refresh date.
The earlier search reportedly found no surviving loaded tables from that run. One search timed out.
The original checkout location, external file sizes, search results and any second copy remain unverified.
No dashboard evidence was available.

The four inventory states mean the following.

- **Loaded** means the designated table was present.
- **Raw only** means the source files were present without a loaded table.
- **Sample** means only a small table or example was available.
- **Planned** means the group lacked usable coverage.

The original inventory used repository commit `8ac59e9f` and the external data folder.

| Source | State on disk | What is there now (records) | Last refresh | 18 Dec run (records; not kept) |
|---|---|---|---|---|
| BSEE structures, pipeline permits and locations, qualified fields | raw only | 28 GB of raw ZIP and BIN files in the data folder, plus 67 small files in the repo | raw files 26 Nov; run 18 Dec | 2,043,054 |
| EIA energy statistics | sample | Weekly petroleum (2,307 rows) and gas storage (885 rows) | retrieved 19 Dec | 789,493 |
| Offshore safety (BSEE incidents) | raw only | 7.2 GB raw in the data folder, plus small tables in the repo (annual counts 200 rows, equipment failures 1,069 in the 19 Dec file, reduced to 477 by #2979 on 31 Dec UTC) | run 18 Dec | 482,663 |
| Norway (Sodir) | sample | A 2-row example in `examples/` | run 18 Dec | 11,864 |
| United Kingdom (NSTA) | sample | A 12-row example in `examples/` | run 18 Dec | 2,782 |
| NDBC archive | sample | 56 percentile rows from `ndbc_archive`. The later reload uses Open-Meteo forecasts | file 23 Nov; run 18 Dec | 48 |
| Wind farms and turbines (USWTDB) | loaded | USWTDB file with 77,839 turbines, plus 583 rows of curated tables | 18 Dec | 77,839 |
| Oil price | loaded | 800 observations across 633 monthly and 167 annual prices | 18 Dec | 800 |
| Ship accidents (MAIB) | loaded | 9,042-row incident snapshot in the repo, plus 0.16 GB raw in the data folder | snapshot 19 Dec; metadata 15 May | not in run |
| Cost component series | sample | 678 observations, including 145 across five `index_ppi_*` series | 26 Dec | not in run |
| Installation vessels and rigs | sample | 163 construction vessels (`construction_vessels.csv`), 3,380 rows across the 8 curated CSVs | metadata 15 May | not in run |
| LNG terminals | sample | 227 terminals | metadata 15 May | not in run |
| Texas RRC (with Oklahoma, Kansas, Colorado) | raw only | About 5.8 GB of raw files across the four states | raw files 4 Jul | not in run |
| Mexico, Brazil, Canada | planned | Only a 10-row Canadian sample file | none | not in run |

## Evidence and dates

All dates use UTC. The EIA retrieval date comes from `retrieved_at_utc` in
`data/modules/eia/weekly/_metadata.json`. Run dates come from the scorecard's `last_refresh`.
Metadata dates use `generated_at` in each module's `_metadata.json`, including the vessel and LNG packages.
Raw dates use the newest file modification time recorded in `source-state.json`.
The cost, incident snapshot and wave file dates use the last Git commit for each file.
Commit `fa60b28df` changed the equipment table at 05:52:34 UTC on 31 Dec.

Repository counts exclude headers. The BSEE label describes the five outputs configured by the scheduler
for the reload. It makes no claim about the contents of the earlier raw archives.

## Continual improvement

Retain a dated search record and checksum results with future inventories.
