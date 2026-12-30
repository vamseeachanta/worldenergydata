# Marine Safety Incidents Module

`worldenergydata.marine_safety` reads marine casualty records from public safety-authority files,
normalises them to one incident table, and answers queries and statistics over them.
The original review of 20 Dec 2026 is recorded in
[`docs/readme-check.md`](docs/readme-check.md). Position, time and unit conventions per source are in
[`docs/source-formats.md`](docs/source-formats.md).

## What the module does

| Part | Code | State on 20 Dec 2026 |
|---|---|---|
| Query API | `api.py` (`IncidentsQuery`), `cross_database.py` (`CrossDatabaseAnalyzer`) | Reads MAIB, IMO GISIS and TSB files named in `importer_config`; refuses to answer without them unless `allow_synthetic=True` |
| MCP tool `marine_incident_query` | `incident_query_mcp.py` (`mcp_tool`) | Reads the held snapshot `data/modules/marine_safety/mcp/marine_incident_snapshot.csv`; MAIB only so far (#2382) |
| Importers | `importers/` | Read downloaded files and write SQLAlchemy models. See the CLI limitations below |
| Scrapers | `scrapers/` | NTSB, ATSB and USCG scrapers; no scraper for BSEE or IMO |
| Database | `database/models.py`, `database/db_manager.py`, `cli_db.py` | SQLAlchemy models (PostgreSQL types, also built on SQLite in the tests); `db init` writes a SQLite file |
| Analysis | `analysis/` | Cause analysis, cross-source correlation and deduplication, hatch-incident studies, an optional LLM classifier |
| CLI | `cli.py` (Click) | Commands listed below |

With `allow_synthetic=True`, queries can fill missing sources from `SYNTHETIC_INCIDENTS` in
`_cross_database_data.py`. Check `df.attrs["data_kind"]` after filtering. It is `"synthetic"` for
sample rows alone, `"mixed"` for both sample and live rows, and `"live"` for live rows alone.

The demonstration CSVs in `data/modules/marine_safety/synthetic/` are separate (#2344).
`db seed` calls `refuse_synthetic` in `synthetic.py` to reject them.

## Install

The module is a member of the worldenergydata uv workspace (Python 3.10 or later):

```bash
uv sync --all-extras
```

Runtime data is resolved from `data/modules/marine_safety/` at the workspace root, or from
`WED_DATA_ROOT`; it is not shipped in the wheel.

## Python API

```python
from pathlib import Path
from worldenergydata.marine_safety.api import IncidentsQuery

iq = IncidentsQuery(importer_config={
    "maib": {"occurrences_file": Path("occurrences.csv"), "vessels_file": Path("vessels.csv")},
    "tsb": {"occurrence_file": Path("occurrence.csv")},
})
df = iq.query(source="maib", start_year=2021, end_year=2023, incident_type="collision")
trends = iq.trends(df)
top = iq.top_types(df, n=5)
```

`importer_config` accepts the keys `maib` (`occurrences_file`, optional `vessels_file`,
`persons_file`), `imo` (`source_path`) and `tsb` (`occurrence_file`, optional `vessels_file`,
`injuries_file`). By default, a query for an unconfigured source raises `DataSourceNotConfiguredError`.

The MCP tool takes JSON and returns JSON:

```python
from worldenergydata.marine_safety.incident_query_mcp import mcp_tool

result = mcp_tool({"source": "maib", "start_year": 2021, "end_year": 2023})
```

It refuses a source or a year the snapshot does not hold. The snapshot is rebuilt by
`scripts/mcp/build_marine_incident_snapshot.py` from source files downloaded by hand.

## Command line

The commands below belong to the Click group `worldenergydata.marine_safety.cli:cli`. No console script
named `marine-safety` is installed; run the group as a module:

```bash
python -m worldenergydata.marine_safety.cli --help
```

In the examples, `marine-safety` stands for `python -m worldenergydata.marine_safety.cli`.
`tests/unit/marine_safety/test_readme_cli.py` parses every `marine-safety` line in this file against
the Click group, so an example that names a missing command or option fails the tests.

The installed `worldenergydata marine-safety` command is a separate Typer application
(`src/worldenergydata/cli/commands/marine_safety.py`) with `stats`, `export`, `analyze`, `info`, `scrape`
and `db`, and its own options. It does not offer `import`, `refresh` or `correlate`.

### Import a downloaded file

The following commands import downloaded files into the database selected by `--db-url`
(defaults to the configured database). Only NTSB, IMO and ATSB support `--preview N` with a
positive N to show up to N parsed records without writing. MAIB, TSB, NOAA and Boating
accept the option but fail when asked to preview. The NTSB example uses an in-memory SQLite session.

```bash
marine-safety import maib --occurrences-file occurrences.csv --vessels-file vessels.csv
marine-safety import tsb --occurrence-file occurrence.csv --limit 100
marine-safety import ntsb ntsb_export.csv --preview 5 --db-url sqlite:///:memory:
marine-safety import imo gisis_export.csv --strict-imo
marine-safety import atsb atsb_export.json --allow-duplicates
marine-safety import noaa incidents.csv
marine-safety import boating --accidents-file Accidents.csv --deaths-file Deaths.csv
```

| Command | Input | Duplicate check |
|---|---|---|
| `import maib` | MAIB occurrences CSV, optional vessels and persons CSV | Base rule: source agency plus source incident id |
| `import tsb` | TSB occurrence CSV, optional vessel and injuries CSV | Base rule |
| `import ntsb`, `import imo`, `import atsb` | One file argument; `--skip-duplicates` (default) or `--allow-duplicates` | Base rule |
| `import noaa` | One file argument | Base rule |
| `import boating` | USCG BARD accidents CSV, optional vessels, deaths and injuries CSV | Base rule |

`import emsa` is informational. Even with a file argument it only displays access instructions.
It reads no records and performs no duplicate check.

```bash
marine-safety import emsa --info
```

`import uscg` and `import bsee` take a file argument but print "not yet implemented" and write nothing.
`importers/misle_importer.py` exists but the command does not call it.

### Scrape

```bash
marine-safety scrape ntsb --start-year 2020 --end-year 2023 --output ntsb.json
marine-safety scrape atsb --start-year 2020 --verbose
marine-safety scrape uscg --start-year 2022 --dry-run
```

`scrape atsb` accepts `--include-pdfs` but does not enable PDF downloads.
`scrape bsee` and `scrape imo` print "not yet implemented". `scrape emsa` prints how to request EMCIP
access; it does not download anything.

### Refresh

```bash
marine-safety refresh ntsb --since 2023-01-01 --keep-files
marine-safety refresh atsb --dry-run
marine-safety refresh all --sources ntsb --sources atsb --skip-manual
marine-safety refresh maib
```

`refresh ntsb` and `refresh atsb` scrape and then import. `refresh tsb`, `maib`, `noaa`, `boating` and
`imo` print the download page for a manual download; they do not fetch data.

### Correlate records across sources

`correlate link` takes two references in the form `source:record_number`, as printed by
`correlate find-matches`.

```bash
marine-safety correlate find-matches --source ntsb --min-confidence 0.8 --date-tolerance 2
marine-safety correlate link ntsb:RECORD_A imo:RECORD_B --match-type manual
marine-safety correlate stats --verbose
```

### Statistics, export and database

```bash
marine-safety stats --by-source --by-year
marine-safety stats --source maib --verbose
marine-safety export csv --output incidents.csv
marine-safety export json --output maib_2022.json --source maib --start-date 2022-01-01 --end-date 2022-12-31
marine-safety db init
marine-safety db init --force --db-url sqlite:///marine.db
marine-safety db migrate --check
marine-safety db seed --data-dir seed_csv
marine-safety info
```

**Back up the database before using `--clear-existing`.** After confirmation, `db seed` commits
the deletion of existing incidents before parsing the CSVs. A failed replacement can leave the
incidents table empty.

`export` writes CSV or JSON only. `db init`, `db migrate`, `db seed` and `export` work on a SQLite
file: `--db-url` is read as a file path after removing a `sqlite:///` prefix, so a PostgreSQL URL is
not supported by these commands.

## Configuration

`config.py` reads environment variables with these prefixes (pydantic-settings, also from `.env`):

| Prefix | Class | Fields |
|---|---|---|
| `MARINE_SAFETY_DB_` | `DatabaseConfig` | `HOST`, `PORT`, `DATABASE`, `USERNAME`, `PASSWORD`, `SCHEMA`, `POOL_SIZE`, `MAX_OVERFLOW`, `POOL_TIMEOUT`, `ECHO` |
| `MARINE_SAFETY_SCRAPER_` | `ScraperConfig` | `USER_AGENT`, `REQUEST_TIMEOUT`, `MAX_RETRIES`, `RETRY_DELAY`, `RATE_LIMIT_DELAY`, `CONCURRENT_REQUESTS`, `RESPECT_ROBOTS_TXT`, `BSEE_ENABLED`, `USCG_ENABLED`, `NTSB_ENABLED`, `MAIB_ENABLED` |
| `MARINE_SAFETY_STORAGE_` | `StorageConfig` | `BASE_PATH`, `DOCUMENTS_PATH`, `CACHE_PATH`, `MAX_FILE_SIZE` |
| `MARINE_SAFETY_LOG_` | `LoggingConfig` | `LEVEL`, `FORMAT`, `FILE_PATH`, `MAX_BYTES`, `BACKUP_COUNT`, `CONSOLE_OUTPUT` |
| `MARINE_SAFETY_` | `MarineSafetyConfig` | `DEBUG`, `ENVIRONMENT` |

`StorageConfig` creates missing directories for `BASE_PATH`, `DOCUMENTS_PATH` and `CACHE_PATH`.
`DatabaseManager` reads the database pool settings.

The module leaves `RESPECT_ROBOTS_TXT`, `CONCURRENT_REQUESTS`, the four `*_ENABLED` switches,
`MAX_BYTES`, `BACKUP_COUNT`, `CONSOLE_OUTPUT` and `MAX_FILE_SIZE` unused.

## Database

`database/models.py` defines ten tables: `companies`, `vessels`, `locations`, `incidents`,
`incident_causes`, `incident_documents`, `scrape_logs`, `incident_links`, `personnel` and
`investigations`. `incidents` carries the unique key `(source_agency, source_incident_id)`.
`DatabaseManager` (`database/db_manager.py`) gives synchronous and asynchronous sessions.
The models declare no full-text or geospatial index.

## Sources

| Source | Importer | Scraper | Landing page named in the code |
|---|---|---|---|
| UK MAIB | `maib_importer.py` | none | `https://www.gov.uk/government/organisations/marine-accident-investigation-branch`; the snapshot uses `https://maps.dft.gov.uk/maib-data-portal/csv-files/occurrences.csv` |
| TSB Canada | `tsb_importer.py` | none | `https://www.tsb.gc.ca/eng/stats/marine/index.html` |
| NTSB (US) | `ntsb_importer.py` | `ntsb_scraper.py` | `https://data.ntsb.gov/carol-main-public` |
| ATSB (Australia) | `atsb_importer.py` | `atsb_scraper.py` | `https://www.atsb.gov.au` |
| IMO GISIS | `imo_importer.py` | none | `https://gisis.imo.org/Public/MCI/Default.aspx` |
| NOAA IncidentNews | `noaa_importer.py` | none | `https://incidentnews.noaa.gov/` |
| USCG BARD | `boating_importer.py` | none | `https://uscgboating.org/statistics/accident_statistics.php` |
| USCG MISLE | `misle_importer.py` (not called by the CLI) | `uscg_scraper.py` | `https://www.dco.uscg.mil` |
| BSEE | none (`import bsee` is a stub) | none | none |
| EMSA EMCIP | `emsa_importer.py` | none (access by request) | `https://portal.emsa.europa.eu/emcip-public` |

Coverage years, record counts and update frequencies of the sources are not established here; the MAIB
snapshot sidecar records the years and record count it holds. Licences are recorded per source in the
snapshot sidecar when a source is added to it.

## Tests

```bash
uv run pytest tests/unit/marine_safety -q
```

Marine safety tests also sit in `tests/marine_safety/`, `tests/modules/marine_safety/` and
`tests/marine/`; fixtures are in `tests/fixtures/marine_safety/`. The repository fast check
(`bash scripts/ci/fast_check.sh`) runs the tests the PR gate selects for the changed files.
