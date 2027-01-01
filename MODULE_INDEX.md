# worldenergydata Module Index

Generated 2026-02-20 from `module-manifest.yaml` (WRK-252); edited by hand since.
Modules in the tables below: **57** source packages (28 from the earlier index plus 29 added on 20 Dec 2026, #2491).
`module-manifest.yaml` has 30 rows and covers the main data modules; every manifest row is in this index.
`tests/unit/cli/test_capability_drift.py` fails when a source package is missing here, when a name here is not a
package, or when the scheduler table differs from `config/scheduler/scheduler_config.yml`.
Background: the [readiness refresh of 20 Dec 2026](docs/reports/2026-12-20-worldenergydata-capability-readiness-refresh.md) (#349).

---

## Production Data Modules (9 regional sources)

| Module | Region | Key Data Types | Status |
|--------|--------|---------------|--------|
| `bsee` | Gulf of Mexico, USA | wellbore, production, casing, drilling, completions, paleowells | stable |
| `sodir` | Norwegian Continental Shelf | wellbore, production, fields, discoveries, surveys, blocks | stable |
| `ukcs` | UK Continental Shelf, North Sea | production, wells, completions, field economics | stable |
| `brazil_anp` | Brazil (pre-salt, Santos, Campos) | production, wells, fiscal regimes | stable |
| `mexico_cnh` | Mexico / GOM Mexican Waters | production, wells, fields, blocks, contracts | stable |
| `canada` | Alberta, BC, Saskatchewan, Manitoba | wellbore, production, permits | stable |
| `texas_rrc` | Texas, USA | production, wellbore, drilling permits | stable |
| `eia_us` | United States, Alaska | production, drilling productivity, basin analysis | stable |
| `lower_tertiary` | Gulf of Mexico | field economics, NPV, production forecast | stable |

## Safety and Regulatory Modules

| Module | Region | Key Data Types | Status |
|--------|--------|---------------|--------|
| `hse` | Gulf of Mexico, USA | HSE incidents, injuries, spills, violations, penalties | stable |
| `pipeline_safety` | United States | pipeline incidents, gas distribution/transmission, hazardous liquid | stable |
| `marine_safety` | Global (USCG, MAIB, NTSB, TSB) | marine incidents, casualties, investigations, trends | stable |
| `safety_analysis` | Global | safety observations, incident classification, risk scores | stable |

## Economics and Financial Modules

| Module | Region | Key Data Types | Status |
|--------|--------|---------------|--------|
| `fdas` | Gulf of Mexico | NPV, MIRR, IRR, cashflow, development systems | stable |

## Environment and Metocean Modules

| Module | Region | Key Data Types | Status |
|--------|--------|---------------|--------|
| `metocean` | Global, Gulf of Mexico | wave, wind, current, tidal, temperature, forecasts | stable |

## Infrastructure and Asset Modules

| Module | Region | Key Data Types | Status |
|--------|--------|---------------|--------|
| `lng_terminals` | Global | terminal locations, capacities, infrastructure | beta |
| `subsea` | Global | manifold suppliers (key players), mooring components, rigid jumper specs | stable |
| `vessel_fleet` | Global | construction vessels, drilling risers, BOP equipment | stable |
| `vessel_hull_models` | Global | hull geometry (OBJ), rig hulls | stable |
| `well_production_dashboard` | Gulf of Mexico | interactive dashboards, well metrics, field aggregation (code ships in the `worldenergydata-bsee` distribution) | stable |
| `landman` | United States | county references, [synthetic county records](packages/worldenergydata-landman/src/worldenergydata/landman/fixtures/county_records_v1.json), live record search unavailable | stable |

## Infrastructure Modules (shared utilities)

| Module | Purpose | Key Exports |
|--------|---------|-------------|
| `production` | Unified cross-regional production query | `UnifiedProductionClient`, `ProductionQuery` |
| `common` | Shared utilities — logging, settings, exceptions, units | `get_logger`, `Settings`, `EnergyUnits`, `ValidationError` |
| `validation` | Data validation framework | `DataValidator`, `ValidationSchema`, `ValidationRules` |
| `scheduler` | Automated data refresh orchestrator (WRK-076) | `DataScheduler`, `SchedulerConfig` |
| `reporting` | Report generation templates and utilities | HTML/Excel/JSON templates |
| `analysis` | US onshore join and readiness checks, small-operator and underpressured screens, a compatibility wrapper for well detail views (`lower_tertiary` moved out, WRK-096) | `onshore_join_readiness`, `us_onshore_readiness`, `small_operator_screen`, `underpressured_screen` |
| `testing` | Shared test utilities and fixtures | cleanup, data, performance helpers |

## Modules added to the index on 20 Dec 2026 (#2491)

The purpose of each row is taken from the package's own docstring and file list. The status of these
packages has not been assessed, so no status column is given; the readiness refresh of 20 Dec 2026
records their test counts and command-line families. `Distribution` is the folder under `packages/`
(`src` means `src/worldenergydata/`).

### Regional and source data

| Module | Purpose | Distribution |
|--------|---------|--------------|
| `australia` | Australia (DataVic, NOPTA) field-development screening: monthly production, field concepts and AEMO Gas Bulletin Board facility flows (#721) | `worldenergydata-australia` |
| `spain` | Spain CORES production loaders and field-concept normaliser (#763); owns `spain_cores_refresh` | `worldenergydata-spain` |
| `west_africa` | Nigeria NUPRC production PDFs and EITI payment and production data | `worldenergydata-west_africa` |
| `kansas_kgs` | Kansas Geological Survey well, pressure and observation ingestion; `kansas-kgs` command | `worldenergydata-kansas_kgs` |
| `international_sources` | Regulator metadata discovery (Argentina, Colombia, Italy) and bounded pages of Colombian monthly production observations in native units. These are not qualified inputs for the economics module | `src` |
| `eia` | EIA API v2 client for weekly petroleum and gas feeds, bulk and monthly energy series; `eia` command. Its relation to `eia_us` is under Command-Line Families | `worldenergydata-eia` |
| `baker_hughes` | Baker Hughes weekly rig counts from the Excel downloads | `worldenergydata-baker_hughes` |
| `federal_acreage` | Fixture-first federal lease-position and acreage evidence | `src` |

### Wells, drilling and reservoir

| Module | Purpose | Distribution |
|--------|---------|--------------|
| `drilling` | Batch drilling models, undiscounted campaign cost comparison and BSEE campaign detection (WRK-219) | `worldenergydata-drilling` |
| `drilling_pressure_management` | Managed pressure drilling systems, configurations and fleet capability | `worldenergydata-drilling_pressure_management` |
| `well_bore_design` | Well bore design data models, hydraulics calculator and decision framework | `worldenergydata-well_bore_design` |
| `well_planning` | Well planning risk classification in three authority tiers, with a risk registry and calibrator | `worldenergydata-well_planning` |
| `reservoir` | Probabilistic oil volumetrics with PRMS-style exceedance values (not a reserves classification) | `worldenergydata-reservoir` |

### Cost, economics and field development

| Module | Purpose | Distribution |
|--------|---------|--------------|
| `cost` | Cost basis time series, sanctioned-project calibration, escalation and concept estimates; `cost-check`, `cost-crosscheck`, `cost-estimate` commands; owns `cost_reference_refresh` | `worldenergydata-cost` |
| `economics` | Field development economics: discounted cash flow, NPV, MIRR and carbon cost sensitivity | `worldenergydata-economics` |
| `decommissioning` | Decommissioning cost model, regulations, late-life field identification and facility liability | `worldenergydata-decommissioning` |
| `field_development` | Offshore field-development playbook: the `FieldConcept` contract, analogs, basin and bathymetry inputs (epic #567) | `src` |
| `offshore_value_chain` | Sourced company financials, FPSO fleet, support vessel and production tables | `src` |
| `underwriting` | Landman diligence reports from public evidence; ownership is never inferred | `src` |

### Energy transition and other sectors

| Module | Purpose | Distribution |
|--------|---------|--------------|
| `energy_mix` | Country and year energy-mix tables (IRENA) with source provenance | `src` |
| `wind` | Offline wind turbine readers (USWTDB), offshore wind cost basis and capacity charts | `src` |
| `esg_carbon` | Evaluations of candidate ESG data sources (IEA methane) | `src` |
| `semiconductor` | Offline semiconductor CAD and FEM research and portfolio planning utilities | `src` |

### Marine

| Module | Purpose | Distribution |
|--------|---------|--------------|
| `marine` | GIS and spatial analysis for the vessel fleet | `worldenergydata-marine` |

### Shared, internal and compatibility

| Module | Purpose | Distribution |
|--------|---------|--------------|
| `cli` | The `worldenergydata` command line: entry point and command-family registry | `src` |
| `citations` | Immutable citation sidecars and fail-closed wiki metadata checks | `worldenergydata-core` |
| `dashboard` | Plotly Dash application for BSEE and FDAS data; `dashboard` command | `worldenergydata-dashboard` |
| `workflow_api` | Deterministic workflow API returning the assetutilities result envelope | `src` |
| `modules` | Compatibility shim for the old `worldenergydata.modules.<name>` imports; emits a deprecation warning | `src` |

### Names that are data modules, not packages

These names appear in `module-manifest.yaml` or `data/catalog.yaml` as data folders under `data/modules/`.
They have no package of their own and are left out of the tables above on purpose.

| Name | Where it is listed | Owning code |
|------|--------------------|-------------|
| `frontier_basins` | manifest row, `data/modules/frontier_basins/` | `worldenergydata.canada.emerging_basins` |
| `oil_price` | `data/catalog.yaml` | `scripts/eia/refresh_prices.py` |
| `pipeline` | `data/catalog.yaml` | caller-input template and thickness-loss data |

---

## Command-Line Families

A module is reached from `worldenergydata <family>` or only from Python. The
families are `COMMAND_FAMILIES` in `src/worldenergydata/cli/registry.py` (#2492).

| Module | Command line |
|--------|--------------|
| `vessel_hull_models` | `vessel-hull-models`: validate, visualize, list, stats, compare |
| `well_production_dashboard` | `well-dashboard`: run, analyze, export, field (its own Click group; every argument is passed to it) |
| `pipeline_safety` | library-only: no command code in the package; Python API (`worldenergydata.pipeline_safety`); no scheduler job |
| `subsea` | library-only: no command code; reference data (suppliers, mooring, jumpers) through the Python API |
| `vessel_fleet` | library-only: no command code; fleet data through the Python API |
| `brazil_anp` | library-only: no command code; refreshed by `brazil_anp_refresh`, read through the Python API and `UnifiedProductionClient` |
| `ukcs` | library-only: no command code; refreshed by `ukcs_refresh`, read through the Python API and `UnifiedProductionClient` |
| `eia_us` | library-only: no command code; analytics on EIA data (see `eia` and `eia_us` below) |

### `eia` and `eia_us`

- `eia` (`worldenergydata-eia`) is the EIA data access layer: the API v2 client, open bulk files, weekly and monthly series and incremental ingestion. It owns the `eia` command family.
- `eia_us` (`worldenergydata-eia_us`) is US production analytics on EIA data: state and basin series, drilling productivity, Alaska examples, shale decline and fiscal models. It has no command family.
- The `eia_us_refresh` job is named after `eia_us`, but it fetches through `worldenergydata.eia.bulk.EIABulkClient` and writes `data/modules/eia`.
- Which one is canonical, and whether the job is renamed, is an owner decision (#2492). Nothing is renamed here.

## Agent Quick Reference

### Query available regions
```python
from worldenergydata.production import UnifiedProductionClient
client = UnifiedProductionClient()
result = client.query(ProductionQuery(regions=["ncs", "gom", "brazil", "ukcs"]))
```

### Fetch BSEE Gulf of Mexico data
```python
from worldenergydata.bsee import bsee, BSEEData, BlockRouter
# Route by block number
cfg = {"data": {"block": "759"}}
result_cfg = bsee.router(cfg)
```

### Fetch Norwegian shelf data
```python
from worldenergydata.sodir import Sodir
s = Sodir()
```

### Fetch UK shelf data
```python
from worldenergydata.ukcs import ...
```

### Fetch EIA US production data
```python
from worldenergydata.eia_us import ...
```

### Fetch Brazil ANP data
```python
from worldenergydata.brazil_anp import ...
```

### Fetch Mexico CNH data
```python
from worldenergydata.mexico_cnh import MexicoCNH
cnh = MexicoCNH()
```

### Fetch Canada AER/BCER data
```python
from worldenergydata.canada import AERClient, BCERClient, UWIParser
parser = UWIParser()
uwi = parser.parse("100.16-09-010-09W4.00")
```

### Fetch metocean / environmental data
```python
from worldenergydata.metocean import NDBCClient, COOPSClient, OpenMeteoClient
client = NDBCClient()
```

### Run HSE / safety analysis
```python
from worldenergydata.hse import BSEEIncidentsImporter, DataQualityValidator
from worldenergydata.safety_analysis import SafetyDataLoader, RiskScorer
```

### Run field economics
```python
from worldenergydata.fdas import calculate_npv, calculate_all_metrics
results = calculate_all_metrics(cashflows, discount_rate=0.10)
```

### Get shared logger / config
```python
from worldenergydata.common import get_logger, get_settings
logger = get_logger(__name__)
settings = get_settings()
```

---

## Scheduler Status

Jobs in `config/scheduler/scheduler_config.yml` (the authority), with the module whose code each job runs:

| Module | Scheduler Job | Enabled |
|--------|--------------|---------|
| `bsee` | `bsee_refresh` | yes |
| `bsee` | `boem_lease_refresh` | yes |
| `hse` | `hse_refresh` | yes |
| `hse` | `hse_sources_refresh` | yes |
| `sodir` | `sodir_refresh` | yes |
| `eia` | `eia_us_refresh` | yes |
| `metocean` | `metocean_refresh` | yes |
| `brazil_anp` | `brazil_anp_refresh` | yes |
| `cost` | `cost_reference_refresh` | yes |
| `ukcs` | `ukcs_refresh` | yes |
| `lng_terminals` | `lng_terminals_refresh` | no |
| `spain` | `spain_cores_refresh` | yes |

`lng_terminals_refresh` is disabled until a real upstream refresh writes data (#458).

Config-only, no active scheduler job (config present but not wired):
`texas_rrc` (config/texas_rrc.yml), `mexico_cnh` (config/mexico_cnh.yml)

Not yet scheduled:
`canada`, `marine_safety`, `pipeline_safety`
