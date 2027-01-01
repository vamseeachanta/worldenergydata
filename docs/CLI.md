# WorldEnergyData CLI Reference

Complete command-line interface documentation for WorldEnergyData.

## Installation

```bash
# Using UV (recommended)
uv sync
uv run worldenergydata --help

# Into an environment you manage (uv reads the in-repo packages; plain pip cannot)
uv pip install -e .
worldenergydata --help
```

## Global Commands

### `worldenergydata`

Main entry point for all commands.

```bash
worldenergydata --help              # Show help
worldenergydata --verbose           # Enable verbose output
worldenergydata version             # Show version
worldenergydata info                # List available modules
worldenergydata status              # Show system status
```

---

## BSEE Module

BSEE (Bureau of Safety and Environmental Enforcement) data operations.

```bash
worldenergydata bsee --help
```

### `bsee analyze`

Analyze BSEE wells and drilling timelines.

```bash
# Options
--block, -b TEXT      Block number (e.g., 759)
--field, -f TEXT      Field name (e.g., "Jack", "Thunder Horse")
--lease, -l TEXT      Lease number (e.g., OCS-G-12345)
--api, -a TEXT        API number (10 or 12 digit)
--output, -o PATH     Output directory [default: ./reports]
--verbose, -v         Enable verbose output

# Examples
worldenergydata bsee analyze --block 759
worldenergydata bsee analyze --field "Jack" --verbose
worldenergydata bsee analyze --api 608114001200
worldenergydata bsee analyze --field "Thunder Horse" --output ./analysis
```

This command reports drilling events. It does not request production dates,
so the timeline CSV and HTML chart omit the currently producing well count.
Use `bsee data --type production` with a well, block or lease selector to
count matching production records.

Each analysis looks up the selected wells in a fresh working directory.
A missing well CSV makes the command exit 1, even if the output directory
has a copy from an earlier run. The command copies results to the output
directory only after analysis succeeds. A failed lookup leaves earlier
reports in place.

### `bsee report`

Generate comprehensive BSEE reports.

```bash
# Options
--type, -t [block|field|lease|well]   Report type [default: field]
--id, -i TEXT                         Entity identifier (required)
--format, -f [excel|json|html|pdf]    Output format [default: excel]
--output, -o PATH                     Output directory [default: ./reports]
--oil-price FLOAT                     Oil price per barrel [default: 75.00]
--gas-price FLOAT                     Gas price per MCF [default: 3.50]
--discount-rate, -r FLOAT             Discount rate [default: 0.10]
--verbose, -v                         Enable verbose output

# Examples
worldenergydata bsee report --type block --id 759 --format excel
worldenergydata bsee report --type field --id "Jack" --oil-price 80
worldenergydata bsee report --type lease --id OCS-G-12345 --format pdf
worldenergydata bsee report --type well --id 608114001200 --discount-rate 0.08
```

### `bsee data`

Retrieve BSEE data for a specific entity.

```bash
# Options
--api, -a TEXT        API number (10 or 12 digit)
--block, -b TEXT      Block number
--lease, -l TEXT      Lease number
--type, -t [well|production|block|lease|all]  Data type [default: well]
--output, -o PATH     Output file path (optional)
--verbose, -v         Enable verbose output

# Examples
worldenergydata bsee data --api 608114001200
worldenergydata bsee data --block 759 --type production
worldenergydata bsee data --lease OCS-G-12345 --output data.json
```

`--type production` reports `production_data_count` across the selected wells.
It uses `bin/historical_production_yearly` under the BSEE data directory when
that directory contains binaries. Otherwise it reads local OGOR-A binaries in
`bin/production_raw`, excluding the lease table `mv_productiondata.bin`.
The [BSEE production catalog](https://www.data.bsee.gov/Main/Production.aspx)
distinguishes well and lease data. Matching treats text and numeric APIs alike.
Exact duplicate records count once. Conflicting records, ambiguous legacy
identifiers or invalid well tables fail the query. Other query types omit
production.

Use decimal digits for `--block`. An integral block stored as `759.0` matches
`759` even if another well has no block number.

### `bsee refresh`

Refresh BSEE data from source.

```bash
# Options
--type, -t [well|production|all]  Common refresh types [default: all]
--force, -f           Force refresh even if data is current
--verbose, -v         Enable verbose output

# Examples
worldenergydata bsee refresh --type well
worldenergydata bsee refresh --type production --force
worldenergydata bsee refresh --type all --verbose
```

A `well` or `production` refresh exits 1 if it writes no binary.
Block and lease refreshes are unsupported and exit 2.

For local production refresh, place ZIPs in `zip/production_raw` under the
BSEE data directory. Every record in an annual `ogoraYYYYdelimit.zip` must
belong to the year in the filename. The rolling `ogoradelimit.zip` can span
years.

Before replacing any binary, the command checks the incoming archives and
the well binaries that will remain in the query cache. It excludes the old
versions being replaced and the lease table. A year mismatch or conflicting
values for the same production key fail the batch and leave the previous
cache intact. Exact copies within an archive are stored once. Queries count
exact copies across files once, including after a partial refresh.

Older binaries can store blank first-production dates, unit agreements and
allocation suffixes as NaN. The reader treats those as empty fields.
It keeps text identifiers distinct, including completions `4` and `004`.
An older converter could store either one as the integer `4`. If a numeric
key and a text key could identify the same record, local refresh exits 1
before replacing any file. Queries also reject an ambiguous overlap.
Put all affected ZIPs in the local production archive directory and refresh
them together to recover the original spellings.

The [BSEE OGOR-A field definitions](https://www.data.bsee.gov/Main/HtmlPage.aspx?page=ogorA)
list 19 fields, including a 12-position well API and six positions for the
production year and month. For delimited files, the local and registry readers
assume comma separation and `YYYYMM` month encoding. They require a 12-digit
API. The first row is data unless it contains the ordered column names.
A header alone fails.
The reader preserves identifier text, including leading zeros. It requires
finite numbers for days on production and the oil, gas, water and injection
volumes. It also converts numeric text in existing well binaries when reading
them. Blank or malformed measures fail validation.

The lower-tertiary timeline and economics scripts read both named binaries
and older binaries whose column labels hold the first record. To rebuild
older yearly binaries for production queries, run
`worldenergydata bsee refresh --dir historical_production_yearly --force`
from a repository checkout. If a historical archive has blank days on
production or a blank injection volume, validation fails and the previous
binary stays in place.

### `bsee stats`

Display BSEE data statistics.

```bash
# Options
--verbose, -v         Show detailed statistics

# Examples
worldenergydata bsee stats
worldenergydata bsee stats --verbose
```

Only files under `<data root>/modules/bsee` are counted, in decimal MB
(1 MB = 1,000,000 bytes). A `WED_DATA_ROOT` that is not a directory is an
error (exit 1), never a fallback to another data directory.

### `bsee lease-history`

Ownership and assignment timeline of an offshore lease, or of every lease on a
block, from the BOEM raw lease files. Every row names the raw file and record
it came from. See [modules/bsee/lease-history.md](modules/bsee/lease-history.md).

```bash
# Arguments
TARGET                Area code (with BLOCK) or lease number
BLOCK                 Block number when TARGET is an area code

# Options
--source, -s PATH     Folder with the four BOEM archives or extracted members
                      (default: latest run under <data root>/modules/bsee/boem_lease_raw)
--fetch               Download and validate the BOEM archives first (network)
--output, -o PATH     Write the full timeline to .csv or .json

# Examples
worldenergydata bsee lease-history MC 252
worldenergydata bsee lease-history G28148 -o g28148.csv
worldenergydata bsee lease-history WR 53 --source tests/fixtures/bsee/boem_raw
```

---

## Marine Safety Module

Marine safety incident data management.

```bash
worldenergydata marine-safety --help
```

### `marine-safety scrape`

Scrape incident data from various sources.

#### `marine-safety scrape uscg`

Scrape USCG MISLE database.

```bash
# Options
--start-year INTEGER      Starting year
--end-year INTEGER        Ending year
--output, -o PATH         Output file path
--checkpoint-dir PATH     Directory for checkpoint files
--no-resume               Do not resume from checkpoint
--verbose, -v             Enable verbose output

# Examples
worldenergydata marine-safety scrape uscg --start-year 2020 --end-year 2023
worldenergydata marine-safety scrape uscg --output uscg_data.json --verbose
worldenergydata marine-safety scrape uscg --checkpoint-dir ./checkpoints
```

#### `marine-safety scrape ntsb`

Scrape NTSB marine accident database.

```bash
# Options
--start-year INTEGER      Starting year
--end-year INTEGER        Ending year
--output, -o PATH         Output file path
--verbose, -v             Enable verbose output

# Examples
worldenergydata marine-safety scrape ntsb --start-year 2020 --end-year 2023
```

#### `marine-safety scrape maib`

Scrape UK MAIB (Marine Accident Investigation Branch).

```bash
# Options
--start-year INTEGER      Starting year
--end-year INTEGER        Ending year
--output, -o PATH         Output file path
--verbose, -v             Enable verbose output

# Examples
worldenergydata marine-safety scrape maib --start-year 2020
```

### `marine-safety db`

Database management operations.

#### `marine-safety db init`

Initialize database schema.

```bash
# Options
--force, -f               Force recreation of existing database
--db-url TEXT             Database connection URL
--dev-mode                Use SQLite schema for development
--dry-run                 Preview the SQLite path without changing any files
--verbose, -v             Enable verbose output

# Examples
worldenergydata marine-safety db init
worldenergydata marine-safety db init --force
worldenergydata marine-safety db init --force --dry-run
worldenergydata marine-safety db init --dev-mode --db-url sqlite:///marine_safety.db
```

#### `marine-safety db migrate`

Migrate an existing database to the current schema. The command rejects a
specific target version.

```bash
# Options
--dry-run                 Show migration plan without executing

# Examples
worldenergydata marine-safety db migrate
worldenergydata marine-safety db migrate --dry-run
```

### `marine-safety stats`

Display incident statistics.

```bash
# Options
--source, -s [all|uscg|ntsb|bsee|maib|tsb]  Data source [default: all]
--verbose, -v             Show detailed statistics

# Examples
worldenergydata marine-safety stats
worldenergydata marine-safety stats --source uscg
worldenergydata marine-safety stats --verbose
```

### `marine-safety export`

Export incidents from an existing database, newest first. Supply dates as
`YYYY-MM-DD` in chronological order. Both bounds include the whole calendar
day as recorded, including timestamps. Omit either bound to leave it open.

The command replaces the output even when no incidents match. An empty CSV
contains the column headers and an empty JSON file contains `[]`. The output
must point to a different file from the incident database.

```bash
# Arguments
FORMAT                    Export format (csv, json)

# Options
--output, -o PATH         Output file path (required)
--source, -s [all|uscg|ntsb|bsee|maib|tsb]  Data source [default: all]
--start-date TEXT         First calendar day to include (YYYY-MM-DD)
--end-date TEXT           Last calendar day to include (YYYY-MM-DD)
--limit INTEGER           Positive maximum number of matching incidents
--verbose, -v             Enable verbose output

# Examples
worldenergydata marine-safety export csv --output incidents.csv
worldenergydata marine-safety export json --output incidents.json --source uscg
worldenergydata marine-safety export json -o incidents.json --start-date 2024-02-29 --end-date 2024-02-29
```

### `marine-safety analyze`

Analyze incident patterns and trends.

```bash
# Options
--type, -t TEXT           Incident type to analyze
--region, -r TEXT         Region to analyze (e.g., "GOM", "Atlantic")
--output, -o PATH         Output directory

# Examples
worldenergydata marine-safety analyze --type collision
worldenergydata marine-safety analyze --region GOM --output ./analysis
```

### `marine-safety info`

Display module information.

```bash
worldenergydata marine-safety info
```

---

## FDAS Module

Field Development Analysis System.

```bash
worldenergydata fdas --help
```

### `fdas calculate-npv`

Calculate Net Present Value.

```bash
# Options
--cashflows, -c TEXT      Cashflows as JSON array (required)
--discount-rate, -r FLOAT Annual discount rate [default: 0.10]
--period, -p [monthly|annual]  Cashflow period [default: monthly]

# Examples
worldenergydata fdas calculate-npv --cashflows "[-1000,100,200,300,400,500]"
worldenergydata fdas calculate-npv --cashflows "[-1000,100,200,300]" --discount-rate 0.08
worldenergydata fdas calculate-npv --cashflows "[-5000,1000,1500,2000]" --period annual
```

### `fdas calculate-mirr`

Calculate Modified Internal Rate of Return.

```bash
# Options
--cashflows, -c TEXT          Cashflows as JSON array (required)
--discount-rate, -r FLOAT     Annual discount rate [default: 0.10]
--reinvestment-rate FLOAT     Annual reinvestment rate

# Examples
worldenergydata fdas calculate-mirr --cashflows "[-1000,100,200,300,400,500]"
worldenergydata fdas calculate-mirr --cashflows "[-5000,1000,1500,2000]" --discount-rate 0.12
```

### `fdas calculate-irr`

Calculate Internal Rate of Return.

```bash
# Options
--cashflows, -c TEXT      Cashflows as JSON array (required)
--period, -p [monthly|annual]  Cashflow period [default: monthly]

# Examples
worldenergydata fdas calculate-irr --cashflows "[-1000,100,200,300,400,500]"
worldenergydata fdas calculate-irr --cashflows "[-5000,2000,2000,2000]" --period annual
```

### `fdas calculate-all`

Calculate all financial metrics.

```bash
# Options
--cashflows, -c TEXT      Cashflows as JSON array (required)
--discount-rate, -r FLOAT Annual discount rate [default: 0.10]
--period, -p [monthly|annual]  Cashflow period [default: monthly]

# Examples
worldenergydata fdas calculate-all --cashflows "[-1000,100,200,300,400,500]"
worldenergydata fdas calculate-all --cashflows "[-5000,1000,1500,2000]" --discount-rate 0.12
```

### `fdas analyze`

Perform comprehensive field development analysis.

```bash
# Options
--field, -f TEXT          Field name (e.g., "Thunder Horse")
--lease, -l TEXT          Lease number
--dev-system, -d TEXT     Development system type [default: subsea15]
--discount-rate, -r FLOAT Annual discount rate [default: 0.10]
--oil-price FLOAT         Oil price per barrel [default: 75.00]
--gas-price FLOAT         Gas price per MCF [default: 3.50]
--royalty-rate FLOAT      Royalty rate [default: 0.188]
--output, -o PATH         Output file path
--verbose, -v             Enable verbose output

# Examples
worldenergydata fdas analyze --field "Thunder Horse" --discount-rate 0.10
worldenergydata fdas analyze --lease OCS-G-12345 --oil-price 80
worldenergydata fdas analyze --field "Jack" --dev-system subsea20 --verbose
```

### `fdas classify`

Classify development system by water depth.

```bash
# Arguments
WATER_DEPTH               Water depth in feet (required)

# Examples
worldenergydata fdas classify 500    # shelf
worldenergydata fdas classify 5000   # deepwater
worldenergydata fdas classify 10000  # ultra_deepwater
```

### `fdas info`

Display module information.

```bash
worldenergydata fdas info
```

---

## Dashboard Module (`worldenergydata dashboard`)

Interactive well/field production dashboards.

| Command | Safety | Description |
|---------|--------|-------------|
| `worldenergydata dashboard --help` | `bounded-safe` | Show available commands |
| `worldenergydata dashboard serve` | `server-starting` | Launch local web server |

```bash
# Safety: bounded-safe — no data or network required
worldenergydata dashboard --help

# Safety: server-starting — starts a local HTTP server
worldenergydata dashboard serve --port 8050
```

---

## EIA Module (`worldenergydata eia`)

U.S. Energy Information Administration data feed.

| Command | Safety | Description |
|---------|--------|-------------|
| `worldenergydata eia --help` | `bounded-safe` | Show available commands |
| `worldenergydata eia fetch` | `credential-required` | Fetch EIA data (requires API key) |

```bash
# Safety: bounded-safe
worldenergydata eia --help

# Safety: credential-required — requires EIA_API_KEY env var
worldenergydata eia fetch
```

---

## Lower Tertiary Module (`worldenergydata lower-tertiary`)

Gulf of Mexico Lower Tertiary field economics and production forecasting.

| Command | Safety | Description |
|---------|--------|-------------|
| `worldenergydata lower-tertiary --help` | `bounded-safe` | Show available commands |
| `worldenergydata lower-tertiary analyze` | `fixture-only` | Run portfolio economics |
| `worldenergydata lower-tertiary report` | `fixture-only` | Generate HTML report |

```bash
# Safety: bounded-safe
worldenergydata lower-tertiary --help

# Safety: fixture-only — uses bundled YAML configs, no live data
worldenergydata lower-tertiary analyze
worldenergydata lower-tertiary report --output reports/lt_portfolio.html
```

---

## Forecast Module (`worldenergydata forecast`)

Production decline curve analysis and forecasting.

| Command | Safety | Description |
|---------|--------|-------------|
| `worldenergydata forecast --help` | `bounded-safe` | Show available commands |
| `worldenergydata forecast run` | `data-required` | Run decline forecast |

```bash
# Safety: bounded-safe
worldenergydata forecast --help

# Safety: data-required — requires local BSEE dataset
worldenergydata forecast run --field "Thunder Horse"
```

---

## SODIR Module (`worldenergydata sodir`)

Norwegian Continental Shelf data from the Norwegian Offshore Directorate.

| Command | Safety | Description |
|---------|--------|-------------|
| `worldenergydata sodir --help` | `bounded-safe` | Show available commands |
| `worldenergydata sodir fetch` | `network-required` | Download NCS data |

```bash
# Safety: bounded-safe
worldenergydata sodir --help

# Safety: network-required
worldenergydata sodir fetch --dataset wellbore
```

---

## Metocean Module (`worldenergydata metocean`)

Marine environmental and metocean data (NDBC, NOAA CO-OPS, Open-Meteo).

| Command | Safety | Description |
|---------|--------|-------------|
| `worldenergydata metocean --help` | `bounded-safe` | Show available commands |
| `worldenergydata metocean fetch` | `network-required` | Fetch metocean observations |

```bash
# Safety: bounded-safe
worldenergydata metocean --help

# Safety: network-required
worldenergydata metocean fetch --station 42001
```

---

## NDBC Module (`worldenergydata ndbc`)

NOAA National Data Buoy Center buoy data.

| Command | Safety | Description |
|---------|--------|-------------|
| `worldenergydata ndbc --help` | `bounded-safe` | Show available commands |
| `worldenergydata ndbc fetch` | `network-required` | Fetch buoy observations |

```bash
# Safety: bounded-safe
worldenergydata ndbc --help

# Safety: network-required
worldenergydata ndbc fetch --buoy 42001
```

---

## Texas RRC Module (`worldenergydata texas-rrc`)

Texas Railroad Commission production and permit data.

| Command | Safety | Description |
|---------|--------|-------------|
| `worldenergydata texas-rrc --help` | `bounded-safe` | Show available commands |
| `worldenergydata texas-rrc collect --types production` | `network-required` | Download bulk production without district or date filters |
| `worldenergydata texas-rrc analyze` | `data-required` | Summarize one local production CSV by district in a new JSON report |

```bash
# Safety: bounded-safe
worldenergydata texas-rrc --help

# Safety: network-required
worldenergydata texas-rrc collect --types production

# Safety: data-required
worldenergydata texas-rrc analyze --data-path ./data/texas_rrc --district 08 -o ./reports/texas_rrc
```

Analysis expects one UTF-8 `*production*.csv` with unique normalized headers,
a district column (`district` or `district_name`) and a recognized production
volume column such as `Oil (BBL)` or `Gas (MCF)`. Rows must match the header
width. Explicitly blank volumes retain the processor's zero convention.
Omit `--district` to include unclassified production under JSON `null`.

---

## Canada Module (`worldenergydata canada`)

Alberta, BC, and Saskatchewan well and production data.

| Command | Safety | Description |
|---------|--------|-------------|
| `worldenergydata canada --help` | `bounded-safe` | Show available commands |
| `worldenergydata canada fetch` | `network-required` | Download provincial data |

```bash
# Safety: bounded-safe
worldenergydata canada --help

# Safety: network-required
worldenergydata canada fetch --province alberta
```

---

## Mexico CNH Module (`worldenergydata mexico-cnh`)

Mexico National Hydrocarbons Commission data.

| Command | Safety | Description |
|---------|--------|-------------|
| `worldenergydata mexico-cnh --help` | `bounded-safe` | Show available commands |
| `worldenergydata mexico-cnh fetch` | `network-required` | Download CNH data |

```bash
# Safety: bounded-safe
worldenergydata mexico-cnh --help

# Safety: network-required
worldenergydata mexico-cnh fetch
```

---

## Landman Module (`worldenergydata landman`)

U.S. mineral ownership, lease records, and BLM claims.

| Command | Safety | Description |
|---------|--------|-------------|
| `worldenergydata landman --help` | `bounded-safe` | Show available commands |
| `worldenergydata landman search` | `data-required` | Live searches are unavailable. Use `--provider fixture` to search synthetic ownership or lease records offline. |
| `worldenergydata landman status` | `bounded-safe` | Show provider availability and cache size in decimal MB. An explicit `--data-path` must name an existing, readable directory. Blank paths and directory listing errors exit 2 without reporting a size. The default cache may be absent. |
| `worldenergydata landman county-info` | `fixture-only` | Show a county clerk's contact and search details |

```bash
# Safety: bounded-safe
worldenergydata landman --help

# Safety: bounded-safe
worldenergydata landman status

# Safety: fixture-only
worldenergydata landman search -s TX -c MIDLAND -p fixture --type leases --township T-1-S

# Safety: fixture-only — uses bundled reference data
worldenergydata landman county-info --county "Midland" --state TX
```

Omit `--data-path` to check the default cache at `./data/landman`. To scan the
current directory explicitly, use `--data-path .`. An empty shell variable
passed as `--data-path "$LANDMAN_DIR"` is rejected.

With `--provider fixture`, use `--type leases` for leases. Both `--type ownership`
and the default `--type all` search ownership. Omit the location filters for a
county search. The fixture accepts a section number or a description such as
`--section "12, Block 42, T-1-S"`. Township and
range accept one to three digits followed by N or S and E or W, respectively.
On separate township and range options, prefixes and hyphens are optional.
Leading zeros do not affect matching. For example, `--township " 1S "`,
`--township T-01-S` and `--section "012, Block 042, T-1-S"` all find the
same Midland lease. All supplied components must match. The assembled legal
description, including the `Section ` prefix and separators, may contain up to
1,000 characters. An explicit `--owner` or `--lessee` must be a valid name
(2 to 200 characters, at least two letters) for every `--type`; `--owner ""`
is refused, not treated as omitted.

Use `--format json --output results.json` to save a search. A valid search
with no matches saves an empty result. Invalid fixture filters and provider
errors leave the previous file intact. The command replaces a regular file
only after writing the complete JSON and preserves its permission bits.
A read-only export is refused (exit 1) and keeps its bytes.
It writes directly to streams and symbolic links. CSV is unsupported.

---

## LNG Terminals Module (`worldenergydata lng-terminals`)

Global LNG terminal locations and capacities.

| Command | Safety | Description |
|---------|--------|-------------|
| `worldenergydata lng-terminals --help` | `bounded-safe` | Show available commands |
| `worldenergydata lng-terminals list` | `fixture-only` | List all terminals |

```bash
# Safety: bounded-safe
worldenergydata lng-terminals --help

# Safety: fixture-only — uses bundled reference data
worldenergydata lng-terminals list --region global
```

---

## Safety Analysis Module (`worldenergydata safety-analysis`)

Cross-source safety observation classification and risk scoring.

| Command | Safety | Description |
|---------|--------|-------------|
| `worldenergydata safety-analysis --help` | `bounded-safe` | Show available commands |
| `worldenergydata safety-analysis classify` | `data-required` | Classify incidents |
| `worldenergydata safety-analysis score` | `data-required` | Compute risk scores |

```bash
# Safety: bounded-safe
worldenergydata safety-analysis --help

# Safety: data-required
worldenergydata safety-analysis classify --source hse
worldenergydata safety-analysis score --output reports/risk_scores.csv
```

---

## Configuration

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `WORLDENERGYDATA_LOG_LEVEL` | Log level (DEBUG, INFO, WARNING, ERROR) | INFO |
| `WORLDENERGYDATA_DATA_DIR` | Permanent data folder. Required by the scheduler's `start` and `run-job`, which stop when it is not set, is a relative path, starts with `~`, has leading or trailing whitespace, or lies inside a Git checkout. `cost_reference_refresh` still writes `data/modules/cost` in the checkout | none (must be set to an absolute path for a refresh) |
| `WORLDENERGYDATA_DB_URL` | Database connection URL | sqlite:///data.db |

### Configuration Files

Configuration can be provided via YAML:

```yaml
# config.yaml
data_sources:
  bsee:
    enabled: true
    fields: [Anchor, Julia, Jack, St. Malo]

analysis:
  npv:
    discount_rate: 0.10
    price_deck: oil_gas_prices.csv
```

---

## Exit Codes

| Code | Description |
|------|-------------|
| 0 | Success |
| 1 | General error |
| 2 | Invalid arguments |

## Output Formats

Most commands support multiple output formats:

- **excel**: Microsoft Excel workbook (.xlsx)
- **json**: JSON format
- **html**: Interactive HTML report
- **pdf**: PDF document
- **csv**: Comma-separated values
- **parquet**: Apache Parquet format

## See Also

- [README.md](../README.md) - Project overview
- [MIGRATION_GUIDE.md](MIGRATION_GUIDE.md) - Migration from old structure
- [src/worldenergydata/README.md](../src/worldenergydata/README.md) - Package structure

## Continual improvement

Keep CLI examples under test as command names and supported formats evolve.
