# Marine safety README: claims checked against the code

Record for [#2445](https://github.com/vamseeachanta/worldenergydata/issues/2445), item "The README
claims match the code". The 1,736-line `README.md` on `main` at `0c3fe17` was checked against the
package code on 20 Dec 2026 and replaced by a shorter page that states only what the code does.

## Method

- **CLI examples.** Each `marine-safety` line in a bash block was parsed by Click against
  `worldenergydata.marine_safety.cli:cli` without running it. 20 of 64 examples were refused.
  `tests/unit/marine_safety/test_readme_cli.py` now repeats this parse for the new README.
  A missing example file is accepted.
- **Other claims.** Each feature, configuration and schema claim was searched for in the package
  source. A claim with no code behind it was removed or restated.

## CLI claims refused by the parser

| Old example | What the code has |
|---|---|
| `import ntsb/imo/atsb/tsb/maib/noaa/boating --start-year ... --end-year ...` (8 lines) | No year options; each importer takes a file argument or `--*-file` options |
| `import ntsb`, `import imo --verbose` with no file | A `FILE` argument is required |
| `import uscg/bsee/emsa --file PATH` (3 lines) | The file is a positional argument |
| `refresh ntsb/all --start-year ... --end-year ...` (2 lines) | `--since DATE` |
| `export excel ...`, `export parquet ...` (3 lines) | `export` writes `csv` or `json` only |
| `db migrate --target-version 5` | `--check` and `--dry-run` only |
| `db seed --sample-size N` (2 lines) | `--data-dir` and `--clear-existing` |

## Other claims removed or restated

| Old claim | Finding in the code |
|---|---|
| A `marine-safety` command, "also accessible as `wed marine-safety`" | No console script `marine-safety` is installed. The Click group runs as `python -m worldenergydata.marine_safety.cli`. `worldenergydata marine-safety` is a separate Typer app without `import`, `refresh` or `correlate`. |
| `import uscg`, `import bsee` import a downloaded file | Both print "not yet implemented" and write nothing |
| `scrape bsee` scrapes BSEE incidents | Prints "BSEE scraper not yet implemented" |
| `import imo/tsb/maib/noaa/boating` are "automatic" | Every importer reads a file downloaded by hand; `refresh tsb/maib/noaa/boating/imo` only print a download page |
| `db init --db-url postgresql://...` | `cli_db.py` strips a `sqlite:///` prefix and opens the rest as a SQLite file path |
| Python 3.9 or later | `requires-python = ">=3.10"` |
| Data from 10 authorities; "290,000+ incidents", per-source record counts, year ranges and update frequencies | No source in the code; not established. The MAIB snapshot sidecar records what it holds |
| Normalised design with 13 tables | `database/models.py` defines 10 tables |
| Full-text search and geospatial indexing; `geoalchemy2` dependency | No full-text or geospatial index or type in the models; `geoalchemy2` is not a dependency |
| Respects robots.txt; concurrent request management | `respect_robots_txt` and `concurrent_requests` are declared in `config.py` and read nowhere |
| Structured logging with rotation | `max_bytes` and `backup_count` are read nowhere; no rotating handler |
| Per-source enable switches (`*_ENABLED`) | Read nowhere |
| Python API example with `MarineSafetyConfig` imported from the package root, `DBManager(url)`, `USCGScraper`, `bulk_insert_incidents`, `query_incidents`, `export_to_csv` | None of these names or methods exists in that form; replaced by `IncidentsQuery` and `mcp_tool`, which exist |
| Interactive confirmations, rich progress, quality-scoring system, root-cause and hotspot analysis described as complete features | Removed as unverified marketing text; the page names the analysis modules that exist |
| Clone URL `github.com/yourusername/worldenergydata`, `pip install -e ".[marine-safety]"` | Placeholder URL; no such extra. The page uses `uv sync --all-extras` |
| CI workflow `.github/workflows/marine-safety-tests.yml`; Black, mypy and pre-commit steps for this module | No such workflow file |
| MIT licence badge and section | Removed from the module page; the repository `LICENSE` (MIT) covers the module |

## Kept

Environment variable prefixes and field names, which match `config.py`; the landing-page addresses
that the code itself names (`cli_refresh.py`, the scrapers, the snapshot sidecar); the importer
options, taken from the Click help.

## Not done here

- The package docstring in `__init__.py` named modules that do not exist (`maib_scraper.py`,
  `trend_analyzer.py`, `processors/normalizer.py`); its module list was corrected in the same change.
  Its CLI lines use the Typer app, whose `db init --dev-mode` exists, and were left as they are.
- Wiring `import uscg` to `misle_importer.py` and adding a `marine-safety` console script are code
  changes, not README corrections, and are left for their own issues.
