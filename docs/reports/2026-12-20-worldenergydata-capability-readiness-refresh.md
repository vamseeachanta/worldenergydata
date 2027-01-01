# worldenergydata capability readiness: refresh of 20 Dec 2026

- **Issue:** [#349](https://github.com/vamseeachanta/worldenergydata/issues/349)
- **Supersedes for present readiness:** [the April matrix](2026-04-26-worldenergydata-capability-readiness-matrix.md), which stays as the historical record
- **Companion data:** [`2026-12-20-worldenergydata-capability-readiness-refresh.yaml`](2026-12-20-worldenergydata-capability-readiness-refresh.yaml)
- **Tree checked:** `main` at `be564d89117db70d6047790ff39785406731118f`

## 1. Answer

The repository holds **65 module names** across the source tree, `MODULE_INDEX.md`, `module-manifest.yaml`
and `data/catalog.yaml`. The whole suite collects without error: **39,350 tests, 0 collection errors**
(Python 3.12, all extras). The agent-facing index is the weak point:

| Lane | Modules |
|---|---:|
| implementation-ready | 21 |
| planning-needed | 6 |
| data-missing | 2 |
| docs-stale | 36 |
| blocked/test-infra-risk | 0 |
| **Total** | **65** |

*Lane counts over every module name found; the rules are in section 2.*

- **29 source packages with tests are not in `MODULE_INDEX.md`.** Several are large: `marine` (2,405 tests
  collected), `cost` (2,233), `drilling` (1,853), `field_development` (1,638). An agent that reads only the
  index does not see them.
- **The docs-stale lane includes 28 unindexed packages and 8 names without packages.**
  Four rows of the index's scheduler table (`boem_lease`,
  `cost_reference`, `hse_sources`, `spain_cores`) name refresh jobs; two manifest rows (`frontier_basins`,
  `safety_analysis_infra`) name a subpackage and a different package; two catalog entries (`oil_price`,
  `pipeline`) hold data with no package of that name. Each owner is named in the docs-stale table.
- **The April test-infrastructure risk is closed.** `tests/conftest.py` imports
  `worldenergydata.testing.performance`, and the full collection succeeds, so the `testing` package resolves.
- **Six indexed data modules lack both a command-line family and an enabled scheduler job.**
  These are `eia_us`, `pipeline_safety`, `subsea`, `vessel_fleet`, `vessel_hull_models` and
  `well_production_dashboard`. The last two had a `cli.py` file but no entry in
  `src/worldenergydata/cli/registry.py` at the time of the refresh.
- **Two catalog modules hold no datasets:** `hse` and `wind`.

This report changes one line of documentation, the module count at the head of `MODULE_INDEX.md`
(it said 27; the tables list 28). Every other stale claim is listed in section 4 with a proposed edit and
left for its own change, as the issue asks.

## 2. Method

1. `python scripts/audit/check_capability_inventory.py --project-root . --json-output <file>`: the
   presence-only collector from #2035. It reads `README.md`, `MODULE_INDEX.md`, `module-manifest.yaml`,
   `data/catalog.yaml`, `config/scheduler/scheduler_config.yml`, `src/worldenergydata/`,
   `packages/*/src/worldenergydata/`, `tests/` and `docs/`. The SHA-256 of each input is in the YAML.
2. `uv sync --frozen --all-extras --python 3.12`, then `pytest --collect-only -q tests`: 39,350 tests,
   0 errors, 160 s. A sync with only `--extra dev` leaves out `jsonschema` and fails one module
   (`tests/unit/fdas/test_cashflow_mcp.py`); CI installs all extras, so that is not a defect.
3. Command-line families are read from `COMMAND_FAMILIES` in `src/worldenergydata/cli/registry.py` (21
   families). Scheduler jobs and their `enabled` flags are read from `scheduler_config.yml` (12 jobs, 11
   enabled). The owner of each job was read from the job file's import.
4. Each module takes the first lane whose rule it meets:

| Order | Rule | Lane |
|---:|---|---|
| 1 | No source directory of that name | docs-stale |
| 2 | Source, but no collected test matches the module path (`testing` excepted: it is test helpers) | blocked/test-infra-risk |
| 3 | `data/catalog.yaml` lists the module with an empty `datasets:` list | data-missing |
| 4 | Not in `MODULE_INDEX.md` | docs-stale |
| 5 | Shared infrastructure (`common`, `validation`, `testing`, `reporting`, `scheduler`, `analysis`, `production`) | implementation-ready |
| 6 | No command-line family and no enabled scheduler job | planning-needed |
| 7 | Otherwise | implementation-ready |

*Lane rules, applied in order.*

**Limits of this evidence.** It is presence and collection only. A test file counts for a module when its
path contains the module name as a segment (the collector's rule), so counts for short names such as
`analysis`, `pipeline` and `modules` are upper bounds. "implementation-ready" means the code, tests and a
run surface exist; it does not mean the module's results are validated. Data freshness is #350's
subject and scheduler behaviour #351's; neither is scored here. No download was made.

## 3. Readiness matrix

### implementation-ready (21)

| Module | Source | Index | Manifest | Catalog | CLI | Scheduler | Tests collected | Why this lane |
|---|---|---|---|---|---|---|---:|---|
| `analysis` | `src/worldenergydata/analysis` | yes | no | absent | - | - | 4,309 | shared infrastructure with collected tests |
| `brazil_anp` | `packages/worldenergydata-brazil_anp/src/worldenergydata/brazil_anp` | yes | yes | absent | - | `brazil_anp_refresh` | 291 | indexed, tests collected, CLI family or enabled scheduler job |
| `bsee` | `packages/worldenergydata-bsee/src/worldenergydata/bsee` | yes | yes | nonempty | `bsee` | `bsee_refresh`, `boem_lease_refresh` | 6,567 | indexed, tests collected, CLI family or enabled scheduler job |
| `canada` | `packages/worldenergydata-canada/src/worldenergydata/canada` | yes | yes | absent | `canada` | - | 673 | indexed, tests collected, CLI family or enabled scheduler job |
| `common` | `packages/worldenergydata-core/src/worldenergydata/common` | yes | yes | absent | - | - | 980 | shared infrastructure with collected tests |
| `fdas` | `packages/worldenergydata-fdas/src/worldenergydata/fdas` | yes | yes | nonempty | `fdas` | - | 1,047 | indexed, tests collected, CLI family or enabled scheduler job |
| `landman` | `packages/worldenergydata-landman/src/worldenergydata/landman` | yes | yes | absent | `landman` | - | 635 | indexed, tests collected, CLI family or enabled scheduler job |
| `lng_terminals` | `packages/worldenergydata-lng_terminals/src/worldenergydata/lng_terminals` | yes | yes | nonempty | `lng-terminals` | `lng_terminals_refresh` (off) | 489 | indexed, tests collected, CLI family or enabled scheduler job |
| `lower_tertiary` | `packages/worldenergydata-bsee/src/worldenergydata/lower_tertiary` | yes | yes | absent | `lower-tertiary` | - | 1,311 | indexed, tests collected, CLI family or enabled scheduler job |
| `marine_safety` | `packages/worldenergydata-marine_safety/src/worldenergydata/marine_safety` | yes | yes | nonempty | `marine-safety` | - | 2,382 | indexed, tests collected, CLI family or enabled scheduler job |
| `metocean` | `packages/worldenergydata-metocean/src/worldenergydata/metocean` | yes | yes | absent | `metocean`, `ndbc` | `metocean_refresh` | 1,452 | indexed, tests collected, CLI family or enabled scheduler job |
| `mexico_cnh` | `packages/worldenergydata-mexico_cnh/src/worldenergydata/mexico_cnh` | yes | yes | absent | `mexico-cnh` | - | 258 | indexed, tests collected, CLI family or enabled scheduler job |
| `production` | `packages/worldenergydata-production/src/worldenergydata/production` | yes | yes | absent | `forecast` | - | 1,745 | shared infrastructure with collected tests |
| `reporting` | `packages/worldenergydata-reporting/src/worldenergydata/reporting` | yes | yes | absent | - | - | 383 | shared infrastructure with collected tests |
| `safety_analysis` | `packages/worldenergydata-safety_analysis/src/worldenergydata/safety_analysis` | yes | yes | absent | `safety-analysis` | - | 1,134 | indexed, tests collected, CLI family or enabled scheduler job |
| `scheduler` | `packages/worldenergydata-scheduler/src/worldenergydata/scheduler` | yes | yes | absent | - | - | 522 | shared infrastructure with collected tests |
| `sodir` | `packages/worldenergydata-sodir/src/worldenergydata/sodir` | yes | yes | absent | `sodir` | `sodir_refresh` | 1,400 | indexed, tests collected, CLI family or enabled scheduler job |
| `testing` | `src/worldenergydata/testing` | yes | yes | absent | - | - | 0 | shared test helpers with no tests of their own; tests/conftest.py imports worldenergydata.testing.performance and the whole suite collects without error |
| `texas_rrc` | `packages/worldenergydata-texas_rrc/src/worldenergydata/texas_rrc` | yes | yes | absent | `texas-rrc` | - | 983 | indexed, tests collected, CLI family or enabled scheduler job |
| `ukcs` | `packages/worldenergydata-ukcs/src/worldenergydata/ukcs` | yes | yes | absent | - | `ukcs_refresh` | 320 | indexed, tests collected, CLI family or enabled scheduler job |
| `validation` | `src/worldenergydata/validation` | yes | yes | absent | - | - | 1,057 | shared infrastructure with collected tests |

*Lane implementation-ready: 21 rows, from the companion YAML.*

### planning-needed (6)

| Module | Source | Index | Manifest | Catalog | CLI | Scheduler | Tests collected | Why this lane |
|---|---|---|---|---|---|---|---:|---|
| `eia_us` | `packages/worldenergydata-eia_us/src/worldenergydata/eia_us` | yes | yes | absent | - | - | 414 | indexed, tests collected, no CLI family and no enabled scheduler job |
| `pipeline_safety` | `packages/worldenergydata-pipeline_safety/src/worldenergydata/pipeline_safety` | yes | yes | nonempty | - | - | 466 | indexed, tests collected, no CLI family and no enabled scheduler job |
| `subsea` | `packages/worldenergydata-subsea/src/worldenergydata/subsea` | yes | yes | nonempty | - | - | 178 | indexed, tests collected, no CLI family and no enabled scheduler job |
| `vessel_fleet` | `packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet` | yes | yes | nonempty | - | - | 2,384 | indexed, tests collected, no CLI family and no enabled scheduler job |
| `vessel_hull_models` | `packages/worldenergydata-vessel_hull_models/src/worldenergydata/vessel_hull_models` | yes | yes | nonempty | - | - | 184 | indexed, tests collected, no CLI family and no enabled scheduler job |
| `well_production_dashboard` | `packages/worldenergydata-bsee/src/worldenergydata/well_production_dashboard` | yes | yes | absent | - | - | 320 | indexed, tests collected, no CLI family and no enabled scheduler job |

*Lane planning-needed: 6 rows, from the companion YAML.*

### data-missing (2)

| Module | Source | Index | Manifest | Catalog | CLI | Scheduler | Tests collected | Why this lane |
|---|---|---|---|---|---|---|---:|---|
| `hse` | `packages/worldenergydata-bsee/src/worldenergydata/hse` | yes | yes | empty | `hse` | `hse_refresh`, `hse_sources_refresh` | 2,119 | data/catalog.yaml lists the module with no datasets |
| `wind` | `src/worldenergydata/wind` | no | no | empty | - | - | 158 | data/catalog.yaml lists the module with no datasets |

*Lane data-missing: 2 rows, from the companion YAML.*

### docs-stale (36)

| Module | Source | Index | Manifest | Catalog | CLI | Scheduler | Tests collected | Why this lane |
|---|---|---|---|---|---|---|---:|---|
| `australia` | `packages/worldenergydata-australia/src/worldenergydata/australia` | no | no | absent | - | - | 172 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `baker_hughes` | `packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes` | no | no | absent | - | - | 385 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `boem_lease` | none | yes | no | absent | - | - | 63 | name is listed but is not a package: scheduler job boem_lease_refresh; code in packages/worldenergydata-bsee (worldenergydata.bsee.boem_lease_fetch) |
| `citations` | `packages/worldenergydata-core/src/worldenergydata/citations` | no | no | absent | - | - | 145 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `cli` | `src/worldenergydata/cli` | no | no | absent | - | - | 426 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `cost` | `packages/worldenergydata-cost/src/worldenergydata/cost` | no | yes | absent | `cost-check`, `cost-crosscheck`, `cost-estimate` | `cost_reference_refresh` | 2,233 | source and tests present, not in MODULE_INDEX.md |
| `cost_reference` | none | yes | no | absent | - | - | 4 | name is listed but is not a package: scheduler job cost_reference_refresh; code in packages/worldenergydata-cost (worldenergydata.cost.monthly_refresh) |
| `dashboard` | `packages/worldenergydata-dashboard/src/worldenergydata/dashboard` | no | no | absent | `dashboard` | - | 469 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `decommissioning` | `packages/worldenergydata-decommissioning/src/worldenergydata/decommissioning` | no | no | absent | - | - | 223 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `drilling` | `packages/worldenergydata-drilling/src/worldenergydata/drilling` | no | no | absent | - | - | 1,853 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `drilling_pressure_management` | `packages/worldenergydata-drilling_pressure_management/src/worldenergydata/drilling_pressure_management` | no | no | absent | - | - | 88 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `economics` | `packages/worldenergydata-economics/src/worldenergydata/economics` | no | no | absent | - | - | 319 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `eia` | `packages/worldenergydata-eia/src/worldenergydata/eia` | no | no | absent | `eia` | `eia_us_refresh` | 603 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `energy_mix` | `src/worldenergydata/energy_mix` | no | no | absent | - | - | 116 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `esg_carbon` | `src/worldenergydata/esg_carbon` | no | no | absent | - | - | 24 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `federal_acreage` | `src/worldenergydata/federal_acreage` | no | no | absent | - | - | 57 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `field_development` | `src/worldenergydata/field_development` | no | no | absent | - | - | 1,638 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `frontier_basins` | none | no | yes | absent | - | - | 0 | name is listed but is not a package: manifest row; code is the subpackage worldenergydata.canada.emerging_basins |
| `hse_sources` | none | yes | no | absent | - | - | 4 | name is listed but is not a package: scheduler job hse_sources_refresh; code in the hse package (worldenergydata.hse.monthly_refresh) |
| `international_sources` | `src/worldenergydata/international_sources` | no | no | absent | - | - | 139 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `kansas_kgs` | `packages/worldenergydata-kansas_kgs/src/worldenergydata/kansas_kgs` | no | no | absent | `kansas-kgs` | - | 109 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `marine` | `packages/worldenergydata-marine/src/worldenergydata/marine` | no | no | absent | - | - | 2,405 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `modules` | `src/worldenergydata/modules` | no | no | absent | - | - | 2,067 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `offshore_value_chain` | `src/worldenergydata/offshore_value_chain` | no | no | absent | - | - | 52 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `oil_price` | none | no | no | nonempty | - | - | 8 | name is listed but is not a package: data/catalog.yaml entry only; refreshed by scripts/eia/refresh_prices.py |
| `pipeline` | none | no | no | nonempty | - | - | 1,062 | name is listed but is not a package: data/catalog.yaml entry only (caller-input template and thickness-loss data) |
| `reservoir` | `packages/worldenergydata-reservoir/src/worldenergydata/reservoir` | no | no | absent | - | - | 113 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `safety_analysis_infra` | none | no | yes | absent | - | - | 0 | name is listed but is not a package: manifest row for the package worldenergydata.analysis (listed in the index as analysis) |
| `semiconductor` | `src/worldenergydata/semiconductor` | no | no | absent | - | - | 72 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `spain` | `packages/worldenergydata-spain/src/worldenergydata/spain` | no | no | absent | - | `spain_cores_refresh` | 184 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `spain_cores` | none | yes | no | absent | - | - | 24 | name is listed but is not a package: scheduler job spain_cores_refresh; code in packages/worldenergydata-spain (worldenergydata.spain.production) |
| `underwriting` | `src/worldenergydata/underwriting` | no | no | absent | - | - | 117 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `well_bore_design` | `packages/worldenergydata-well_bore_design/src/worldenergydata/well_bore_design` | no | no | absent | - | - | 151 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `well_planning` | `packages/worldenergydata-well_planning/src/worldenergydata/well_planning` | no | no | absent | - | - | 139 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `west_africa` | `packages/worldenergydata-west_africa/src/worldenergydata/west_africa` | no | no | absent | - | - | 241 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |
| `workflow_api` | `src/worldenergydata/workflow_api` | no | no | absent | - | - | 59 | source and tests present, not in MODULE_INDEX.md or module-manifest.yaml |

*Lane docs-stale: 36 rows, from the companion YAML.*

## 4. Stale or overbroad claims and proposed corrections

| Surface | Claim | Evidence | Proposed correction |
|---|---|---|---|
| `MODULE_INDEX.md` head | "Total modules indexed: 27" | The tables list 28 | **Corrected in this change** to 28, with a link here |
| `MODULE_INDEX.md`, all tables | The index is the module list | 29 source packages with tests are absent (28 docs-stale and `wind` data-missing) | Add each package to a table, or to an "experimental / internal" section with a one-line purpose |
| `MODULE_INDEX.md` scheduler table | `boem_lease`, `cost_reference`, `hse_sources`, `spain_cores` as modules | They are job names; owners are `bsee`, `cost`, `hse`, `spain` | Add a "Job" column and name the owning module in the module column |
| `MODULE_INDEX.md` scheduler table | `lng_terminals` is wired into the scheduler | `lng_terminals_refresh` has `enabled: false` (#458) | Move `lng_terminals` to "config present, job disabled" |
| `module-manifest.yaml` | `lng_terminals.in_scheduler: true` | Same disabled job | Set to `false` until #458 lands, or add an `enabled` field the drift test can read |
| `MODULE_INDEX.md`, `module-manifest.yaml` (`safety_analysis_infra`) | `analysis` is an empty placeholder migrated to `lower_tertiary` | `src/worldenergydata/analysis/` holds `onshore_join_readiness.py`, `us_onshore_readiness.py`, `small_operator_screen/`, `underpressured_screen/`, `dashboard/` | Describe the onshore readiness and screening code; rename the manifest row to `analysis` |
| `module-manifest.yaml` | `frontier_basins` row | Code is `worldenergydata.canada.emerging_basins`; no tests match the name | Keep the row but say it is a `canada` subpackage, or move it under `canada` |
| `MODULE_INDEX.md` "Not yet scheduled" | `canada`, `marine_safety`, `pipeline_safety` | Still true; `texas_rrc` and `mexico_cnh` remain config-only | No change |
| `data/catalog.yaml` | `hse` and `wind` modules | `datasets: []` | Add `status: stub`, or list the data the refresh jobs write |
| `data/catalog.yaml` | `oil_price`, `pipeline` modules | No package of either name | Record the owning package (`eia` price refresh script; pipeline reference data) in each entry |
| `MODULE_INDEX.md` | `well_production_dashboard` under its own package | Code lives in `packages/worldenergydata-bsee/` | Name the distribution package in the row |

*Stale claims found on `main` at `be564d8`, each with its evidence.*

## 5. April follow-up items: status on 20 Dec 2026

| April item | Status now |
|---|---|
| 1. Index reconciliation parent issue | Open: 29 packages unindexed, 8 names without packages. Filed as a follow-up (section 6) |
| 2. Manifest scheduler flags | `texas_rrc`, `mexico_cnh` fixed (`in_scheduler: false`). `lng_terminals` drifted the other way: the job is now disabled |
| 3. Off-manifest package classification | Open: part of the follow-up in item 1 |
| 4. Command-line coverage | `hse` and `lower_tertiary` now have families. Still none: `brazil_anp`, `ukcs`, `eia_us`, `pipeline_safety`, `subsea`, `vessel_fleet`, `vessel_hull_models`, `well_production_dashboard` |
| 5. `eia` against `eia_us` | `eia` owns the `eia` command family and `eia_us_refresh` but lacks an index row. `eia_us` has neither run surface |
| 6. `testing` import contract | Closed: full collection succeeds |
| 7. Catalog stub flags | `oil_price` and `pipeline_safety` now hold data; `hse` and `wind` are still empty |
| 8. README rewrite | Not scored here; the README is being rewritten under a separate clean-up run |

*April section 6 items against the present tree.*

## 6. Follow-up issues

| Issue | Covers |
|---|---|
| [#2491](https://github.com/vamseeachanta/worldenergydata/issues/2491) | Index reconciliation: the 29 unindexed packages, the 8 names without packages, the `lng_terminals` scheduler flag, the empty `hse` and `wind` catalog entries (April items 1, 2, 3, 7) |
| [#2492](https://github.com/vamseeachanta/worldenergydata/issues/2492) | Command-line coverage for eight indexed modules and the `eia` / `eia_us` decision (April items 4, 5) |

*Follow-up issues opened from this refresh. Duplicates were searched for first; none was open.*

## 7. Regenerating this matrix

```bash
uv sync --frozen --all-extras --python 3.12 &&
python scripts/audit/check_capability_inventory.py --project-root . --json-output .tmp/inventory.json &&
uv run pytest --collect-only -q tests > .tmp/collect.txt &&
python scripts/audit/build_readiness_matrix.py --inventory .tmp/inventory.json \
    --collection .tmp/collect.txt --date <yyyy-mm-dd> --output docs/reports/<date>-...-refresh.yaml
```

`scripts/audit/build_readiness_matrix.py` applies the rules of section 2. It refuses a collection listing
that reports an error or has no `tests collected` summary line, so a partly failed collection gives no lanes; its tests are in
`tests/unit/audit/test_build_readiness_matrix.py`. A later run with the same rules gives comparable lane counts.
