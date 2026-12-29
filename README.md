# worldenergydata

worldenergydata is a Python library and CLI for public energy data. It collects, cleans and analyses data from BSEE, EIA, SODIR, UKCS, Texas RRC, IMO GISIS, maritime safety authorities and other public sources, and adds field economics (NPV, IRR, MIRR), decline-curve forecasts and safety analysis on top.

Published analyses, each with a one-page PDF: <https://vamseeachanta.github.io/worldenergydata/capabilities/>

## Objective

Public energy data (BSEE, EIA, NOAA, USGS) as clean tables the tools query, every value with its source and retrieval date.

- Serves: More useful MCP tools
- Measure: Datasets behind a live tool; days since refresh.
- Ecosystem objective: watch real-world work, help with the Deckhand MCP, reach people, do the work, offer paid support, and improve every cycle.
- Seamless rule: each repository states what it hands to the next layer and one measure. Work that moves neither this repository's measure nor an ecosystem objective's measure waits.

## Quick start

Needs Python 3.10 or later and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/vamseeachanta/worldenergydata.git
cd worldenergydata
uv sync --frozen
uv run worldenergydata --help
```

These commands need no data and no network:

```bash
uv run worldenergydata info
uv run worldenergydata fdas calculate-npv --cashflows "[-1000,100,200,300]" --discount-rate 0.10
uv run worldenergydata fdas calculate-all --cashflows "[-5000,1000,1500,2000]"
uv run worldenergydata fdas classify 5000
```

## Data

Bulk data is not stored in git. BSEE analysis needs about 300 MB of local files under `data/modules/bsee/bin/`.

| Command | What it does |
|---|---|
| `python -m scripts.refresh_sources --dry` | Lists overdue public sources in order of use |
| `python -m scripts.refresh_sources` | [Checks and refreshes overdue sources](docs/data/refresh-public-sources.md) and logs the changes |
| `python scripts/audit/data_freshness_scorecard.py --read` | Prints the scorecard with ages evaluated now |
| `make data-dry` | Lists the BOEM/BSEE archives needed and the binaries to write |
| `make data` | Fills missing, empty and Git LFS placeholder binaries |
| `uv run worldenergydata bsee refresh` | Same refresh from the CLI |
| `uv run worldenergydata bsee refresh --force --write-digests baseline.json` | Refreshes all registered archives, backs up existing data and saves SHA-256 digests |
| `uv run worldenergydata bsee refresh --verify baseline.json` | Checks every registered binary offline and prints a JSON report |
| `uv run scripts/refresh_bsee_ogor_recent.py` | Refreshes recent OGOR-A production only |

Add `--dir war` to both baseline and verification commands to limit them to one directory.
Use a new baseline file outside the cache and keep a trusted copy. Only newly written
registered binaries get digests. Verification exits 1 if any selected binary differs,
is missing or lacks a digest. A match establishes byte equality only.
See the [cache audit guide](docs/data/bsee-registry-cache-audit.md),
[local data setup](docs/data/LOCAL_DATA_PATTERN.md) and [data freshness register](docs/data-freshness-register.md).

## CLI

Every module is a sub-command: `worldenergydata <module> <command>`. Run `worldenergydata <module> --help` for its commands.

| Module | Source or purpose | Needs |
|---|---|---|
| `bsee` | US offshore wells, production, infrastructure and documents | Local BSEE data |
| `fdas` | Field development economics: NPV, IRR, MIRR, water-depth class | Nothing |
| `forecast` | Arps decline-curve fit, EUR and production forecast | A CSV of month and rate |
| `lower-tertiary` | Portfolio analyses of 10 Gulf Lower Tertiary fields | Local BSEE data |
| `hse`, `safety-analysis` | BSEE incident queries and safety analysis | Local data |
| `marine-safety` | USCG, NTSB, MAIB and TSB incident scraping and statistics | Network |
| `eia` | EIA API v2 weekly petroleum and gas feed (`eia sync`) | `EIA_API_KEY` |
| `sodir` | Norwegian Offshore Directorate fields and wells | Network |
| `metocean`, `ndbc` | Buoy, tide and marine weather data; scatter tables, Weibull fits, wave roses | Network |
| `texas-rrc`, `kansas-kgs`, `canada`, `mexico-cnh` | Onshore and regional well data | Network |
| `landman` | Mineral ownership and lease records | Network |
| `lng-terminals` | Global LNG terminal dataset | Network |
| `cost-check` | Comparable-based scope cost ranges as JSON | A scope file |
| `cost-crosscheck` | Scope quantities and quotes against unit-rate, register and OPEX ranges, with source rows | A scope file |
| `dashboard` | Plotly Dash BSEE/FDAS dashboard | Local BSEE data |
| `status`, `info`, `version` | Data freshness, module list, version | Nothing |

Examples that need local BSEE data:

```bash
uv run worldenergydata bsee analyze --field "Jack"
uv run worldenergydata bsee report --type block --id 759 --format excel
```

Full reference: [docs/CLI.md](docs/CLI.md). Module list and data readiness: [MODULE_INDEX.md](MODULE_INDEX.md).

## Layout

| Path | What it holds |
|---|---|
| `packages/worldenergydata-<domain>/` | One installable package per domain (bsee, eia, sodir, ukcs, cost, marine_safety, ...) |
| `src/worldenergydata/` | Shared code, the CLI (`cli/`) and cross-domain analysis |
| `config/` | Source and field configuration |
| `data/` | Tracked small datasets; bulk data stays outside git |
| `scripts/` | Ingest, refresh and report-build scripts |
| `reports/` | Frozen report outputs published to the website |
| `docs/` | Data-source notes, module docs and the CLI reference |
| `tests/` | Unit, integration and contract tests |

## Architecture

Solid arrows are implemented relationships. Dashed arrows are documented inputs or configured intent; they do not prove that a refresh ran or that data is current.
Details and the report inventory: [docs/modules/repository-architecture.md](docs/modules/repository-architecture.md).

```mermaid
flowchart TB
  public_sources["BSEE; IMO GISIS; Texas RRC; other public sources"]
  scheduler["Configured scheduler: eight implemented adapters; LNG stub"]
  manual["Manual and on-demand acquisition; other automation not established"]
  bulk["Bulk data outside git: WED_DATA_ROOT override; no bulk LFS"]
  bsee["BSEE and HSE: ingestion, validation, analysis"]
  marine["Marine safety: importers, normalization, analysis"]
  regional["Regional and environmental packages: acquisition and processing"]
  field_dev["Field development: catalogs, concepts, schematics"]
  reports["Frozen reports and analysis tables"]
  pages["Pages builder and deployment workflow"]
  hub["Canonical capabilities website: redirect target"]
  hf["Hugging Face: explicitly invoked export scripts and pilot configuration"]
  subgraph capabilities["Surviving capability work specifications; provenance below"]
    economics["Economics: field dimension, seven builder fields"]
    portfolio["Economics portfolio"]
    benchmark["Well benchmark"]
    completion["Drilling and completion"]
    well_path["Well paths"]
    fd_showcase["Field-development showcase"]
    fd_playbook["Interactive playbook"]
    fd_portfolio["Development portfolio"]
    fd_bsee_matched["BSEE-matched development"]
    ms_exec["Marine safety executive summary"]
    ms_fatality["Fatality analysis"]
    ms_foundering["Foundering analysis"]
    ms_hatch["Hatch analysis"]
    imo["IMO GISIS analysis"]
    mooring["Mooring incident-grounded screen"]
  end
  public_sources -.-> scheduler
  public_sources -.-> manual
  scheduler -.-> bulk
  manual -.-> bulk
  bulk -.-> bsee
  bulk -.-> marine
  bulk -.-> regional
  bsee --> reports
  marine --> reports
  field_dev --> reports
  bsee -.-> economics
  economics -.-> portfolio
  bsee -.-> benchmark
  bsee -.-> completion
  bsee -.-> well_path
  bsee -.-> mooring
  marine -.-> ms_exec
  marine -.-> ms_fatality
  marine -.-> ms_foundering
  marine -.-> ms_hatch
  manual -.-> imo
  manual -.-> field_dev
  field_dev -.-> fd_showcase
  field_dev -.-> fd_playbook
  field_dev -.-> fd_portfolio
  field_dev -.-> fd_bsee_matched
  reports --> pages
  reports -.-> hf
  pages --> hub
```

worldenergydata is the asset half of a pair. It records what was built and how it performed, from public sources. Its companion, [digitalmodel](https://vamseeachanta.github.io/digitalmodel/capabilities/), does the engineering analysis (mooring, riser, fitness-for-service, structural). The two meet on the field life-cycle timeline: <https://vamseeachanta.github.io/worldenergydata/lifecycle/>.

## Development

```bash
uv sync --frozen --extra dev
uv run pre-commit install
```

Do not set `core.hooksPath`; it stops Git from running the installed hooks.
The secret scan uses the repo's `.gitleaks.toml`.

A pull request runs lint, the secret scan and the tests of the modules it touches, on Python 3.12. To run the same tests locally:

```bash
git diff --name-only origin/main...HEAD | python3 scripts/ci/select_test_targets.py --files-from -
WED_FAST_GATE=1 uv run pytest --no-cov -p no:cacheprovider <xdist_targets printed above>
```

The full suite runs every night on main.

To contribute: branch from `main`, write the test first, run the check above, and open a pull request.

## Licence and sources

MIT licence; see [LICENSE](LICENSE).

The data comes from public bodies, including BSEE, EIA, the US Coast Guard, NTSB, the UK MAIB, TSB Canada and the Norwegian Offshore Directorate. Check the source terms before you reuse it, and check values against the source before you rely on them.
