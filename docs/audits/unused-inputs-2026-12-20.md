# Unused inputs · 20 December 2026

**All 12 registry workflows accepted a misspelled key without a message, and 20 of the 548 command-line options were never read by their command.**
PRO-103 (#2506) corrects the workflows and commands that affect money, volumes, dates and filters. PRO-116 makes the other seven workflows, and the `meta`, `file_management` and `default` sections of all twelve, refuse an unknown key, and replaces the `file_management.flag` `KeyError` with a message. The method follows digitalmodel #5415.

## Method

- `scripts/audits/unused_inputs.py`, adapted from digitalmodel's script of the same name, handles the workflows. Top-level keys of all twelve workflow files, and their `meta`, `file_management` and `default` sections, are now checked in the engine on the file as read, before configuration and command-line options are merged. Each router checks the sections it reads. The bsee, sodir and texas_rrc checks apply to the offline (`data.source: csv`) files only.
  - It runs each row of `docs/registry/workflows.yaml` the way `tests/workflows/test_durable_workflows.py` does: it copies the example folder and its fixtures, then runs `engine(inputfile=...)`.
  - It adds `zz_misspelled_key` at the top level and in each section, and it changes each numeric or Boolean leaf in turn.
  - It compares what the engine derives: new configuration leaves and written files.
  - The list is [unused-inputs-2026-12-20.csv](unused-inputs-2026-12-20.csv). Its `effect` column is from main at 4eeb0a6, before the corrections.
- `scripts/audits/cli_unused_options.py` handles the command line. It loads every command family and lists each option that the command function never reads. It also invokes each command with `--zz-misspelled-option`.
  - The list is [unused-cli-options-2026-12-20.csv](unused-cli-options-2026-12-20.csv).

```bash
uv run python scripts/audits/unused_inputs.py --workers 4 --output /tmp/unused-inputs.csv
uv run python scripts/audits/cli_unused_options.py > /tmp/unused-cli-options.csv
```

## Findings

| Surface | Rows | Used | Fixed (PRO-103) | Fixed (PRO-116) | Refused on main | Open |
|---|---:|---:|---:|---:|---:|---:|
| Workflows (12) | 116 | 29 | 19 | 59 | 3 | 6 |
| Commands (111) | 548 | 417 | 20 | 0 | 111 | 0 |

All 111 commands refuse a misspelled option: Click exits with code 2. The `well_production_dashboard` family allows extra arguments, but it still refused the misspelled option in this test.

**Corrected:**
- **fdas** (`fdas-field-npv`, `fdas-npv-sensitivity`): an unknown key at the top level or in `analysis`, `cashflow` or `sensitivity` is refused with the allowed names. Before, `cashflow.discount_rat` left the NPV at the 0.10 default, and a misspelled `cashflow` section did the same for the sensitivity matrix. `field` and `meta` are labels copied to the output and stay open.
- **production_forecast** (`production-forecast-arps`): `cases[].forecast_months` set the length of a forecast table that was then discarded. The table is now written as `<label>_forecast.csv`. Unknown keys at the top level, in `analysis` and in each case are refused.
- **cost** (`cost-disclosure-benchmark`): unknown keys are refused. `analysis.flag: false` wrote the report anyway; it is now refused, because the report is the workflow's only step.
- **sodir offline** (`sodir-field-summary`): unknown keys are refused. `analysis.enabled: false` wrote the summary anyway; it is now refused.
- **Commands:**
  - `marine-safety analyze` (`--type`, `--region`, `--output`), `scrape maib` and `scrape ntsb` (`--start-year`, `--end-year`, `--output`, `--verbose`) are placeholders. They now refuse each option by name, and they no longer print "completed".
  - `marine-safety db migrate --target-version` is refused, because migrations always run to the current version.
  - `metocean fetch ndbc`, `coops` and `open-meteo` refuse `--params` and `--datum`, which their clients do not use.
  - `vessel-hull-models list --type` is refused, because hull files carry no vessel type.
  - `metocean export netcdf` printed a note and exited 0 without writing `--output`. It now exits 1 and says that nothing was written.

**Corrected in PRO-116:**
- **Misspelled keys (40 rows):** an unknown key is refused with its name and the allowed names, including capitalised and hyphenated keys (`Report`, `data-source`).
  - `bsee-production-summary` and `bsee-well-comparison` (offline csv): the top level, `meta` (`basename`, `label`, `mode`), `data`, each `data.groups` entry and `analysis`.
  - `pipeline-safety-ffs`: the top level, `data` and `analysis` (`type`, `flag`, `method`). On main, `analysis.metod` fell back to the modified B31G method.
  - `marine-safety-stats`: the top level, `data` and `analysis`.
  - `texas-rrc-production-summary` (offline csv): the top level, `data` and `analysis`. On main, `data_type` fell back to the production default. The section check runs in the engine before `TexasRRC.router`.
  - `federal-acreage-evidence`: the top level and `data`. On main, a misspelled `tract` fell back to the fixture's own tract. `tract` was already validated.
  - `ukcs-reference-report`: the top level, `data` and `report`.
  - All twelve workflows: `meta` (`basename`, `label`), `file_management` (`flag`, `output_directory`) and `default` (`log_level`, `config.overwrite.output`). fdas `field` (`name`, `development_system`) is checked as well.
- **An added key changed the written result (7 rows):** each was an echo, not a calculation effect. The bsee `data` and `analysis`, pipeline_safety `analysis` and marine_safety `analysis` sections are copied whole into the saved configuration (`results/input_*.yml`); the written CSV, JSON and XLSX files were unchanged. The ukcs `report` section is written into the facts as `input_echo`; with an added key, the facts differed only in `input_echo` and `generated_at`. Refusal removes the echo.
- **`file_management.flag: true` (12 rows):** assetutilities then lists the files of `file_management.input_directory` into `file_management.input_files`. The example inputs have no `input_directory` or `filename`, so the listing stopped with `KeyError: 'input_directory'`. No worldenergydata router reads the list, so the flag is refused before the listing, in both the file and the embedded (`run_workflow`) paths, with a message that names `file_management.flag`.

`tests/unit/audit/test_unused_inputs_pro116.py` has 24 tests, one per correction. All 24 failed on main at 0c3fe171 (a `git archive` extract placed first on `PYTHONPATH`): 21 raised nothing and 3 raised `KeyError: 'input_directory'`.

The shared helpers are `worldenergydata.common.config_keys.refuse_unknown_keys` and `worldenergydata.common.cli_options.refuse_unused_options`. `tests/unit/audit/test_unused_inputs_pro103.py` has 19 tests, of which 18 cover a correction. 15 were run against main with the source changes stashed, and all failed there. Three were not run on main: the two review cases (`Cashflow`, `cash-flow`) and `db migrate --target-version`, which on main migrates a database.

## Open

- **bsee results vary between runs.** A rerun gave "changed the result" for the top-level, `meta` and `file_management` keys of both bsee workflows, where the first run gave "accepted silently". The two baseline runs agreed both times. The bsee rows therefore cannot tell "no effect" from a run-to-run difference until that output is made reproducible.

## Closed on 21 December 2026 (third part)

`tests/unit/audit/test_unused_inputs_2506_part3.py`; each correction test failed on `4bbce421`.

- **bsee `data.*_data` switches (6 rows):** `well_data: true` and `block_data: true` without the BSEE binary data now stop with `FileNotFoundError` that names `data.well_data` or `data.block_data` and the refresh script. `production_data: false` with the csv `production` analysis is refused by name (it stopped with `TypeError: 'NoneType' object is not iterable`). `lease_data: true` runs: the example groups have `bottom_lease: null`.
- **`analysis.flag: false`** in pipeline_safety and marine_safety is refused, as in cost: the analysis is the only step, and `false` still wrote every output. `true` or no flag runs it.
- **bsee `data.groups[].label`** is read: it names the group in the duplicate-row message of `get_production_from_csv`. No change.
- **Embedded runs:** a caller's `file_management.output_directory` (in `params` or an inline `cfg`) is named in the envelope warnings, because the results come back in the envelope and the temporary root is removed. Runs that do not set it get no warning.
- **Found, not fixed:** 8 of the 12 registry workflows fail in embedded mode on main (`fdas-field-npv`, `pipeline-safety-ffs`, `production-forecast-arps`, `marine-safety-stats`, `federal-acreage-evidence`, `ukcs-reference-report`: input file not found under the temporary root; `sodir-field-summary`: no field data; `texas-rrc-production-summary`: `KeyError 'district'`). `_absolutize_input_paths` only rewrites bsee group files.

## Pinned rows from #2509 (PRO-116)

PRO-116 item 4 (#2506) rechecks the rows that #2509 listed for the desk and did not change. Each row was rechecked against main at 0c3fe171. No pull request after #2509 changed any of these statements. Six of the documents last changed in 5fbea225, where the clone's history starts. The marine_safety pack last changed in 32f4bfbe (#2481), which removed one unrelated citation line. The drilling pack last changed in 12ff83de (#2434), which already declares the replaced nodes.

Each agent-pack carries its own `Code revision` pin and a review record made at that pin. A statement that was true at the pin and is false on main is stale, not wrong. A pack is corrected by a new pack revision: a revision-history row, a refreshed `Code revision` and a fresh citation check (G5 or C5). `tests/unit/drilling/test_pack_evidence.py` shows the drilling form of that mechanism. No test compares these pack rows with a digest. The documents are left unchanged here.

| Document | Statement | Code on main | Verdict | Evidence | What would change it |
|---|---|---|---|---|---|
| `lng_terminals/docs/agent-pack.md:350` and C09 probe (`:117`) | "100 mcm/d gives 26.8 MTPA"; C09 PASS | `GIECollector._parse_capacity` returns `None` (logs NOT_EVALUATED) when there is no declared unit or conversion basis. The probe stops with `TypeError: unsupported operand type(s) for -: 'NoneType' and 'float'` | Code right | `gie_collector.py:200-228`, from 731aefd9 ("require explicit capacity units and conversion basis"). The C09 block from the pack, run on main, raises at its capacity assertion. The pack pin 285d65c4 precedes 731aefd9 | A pack revision whose C09 passes `maxCapacityUnit` and a `capacity_basis` with a cited tonnes-per-mcm factor, or states the probe as not evaluated |
| `cost/docs/agent-pack.md:116` (C12 hand probe) | "C12 returns 1 one-year delta instead of 0 … across a two-year gap" | `_yoy` returns `(None, None)` unless the year immediately before has exactly one row | Code right | `disclosure_analytics.py:277-291`, from ea2b26ab (#2308). `tests/unit/cost/test_disclosure_analytics.py::TestOneYearChange::test_change_needs_one_row_in_the_year_before` passes. The same pack already states the fix at `:137`, `:155` and `:166`, so `:116` is a dated BASE/AFTER record | A pack revision that marks the `:116` probe as historical or reruns it |
| same, `:116` (zero denominator) | "fractional delta 0.0, although that ratio is undefined" | The benchmark comparison gives `pct_delta=None` for a zero disclosed amount | Code right | `TestBenchmarkEdgeCases::test_zero_disclosed_amount_has_no_percentage` passes (`absolute_delta_usd_mm == 50.0`, `pct_delta is None`) | Same as the row above |
| `marine_safety/docs/agent-pack.md:115` (R4) | partial import gives `data_freshness=live`. The node is `TestGracefulFallback::test_partial_fallback_single_bad_source` | A good MAIB file plus a bad TSB path gives `mixed`, and TSB is named as synthetic. The node is now `TestGracefulFallbackOptIn::test_partial_fallback_single_bad_source` | Code right | `tests/unit/marine_safety/test_cross_database_live.py:275`, `:307-317` passes. The pack's own `:218` says "Fixed on main: the label is `live`, `mixed` or `synthetic`" | A pack revision that moves R4 to the renamed node and to `mixed` |
| `docs/data-sources/bsee/analysis/rig_days/rig_days_summary.md:18` | `{"COM": 87, "DRL": 151, "PND": 49, "TA": 21}` | The committed WAR rows give COM 91 and TA 17. DRL 151, PND 49 and the total of 308 agree | Code right for the committed rows. The 87/21 split cannot be reproduced from the repository | Hand count in `tests/unit/bsee/analysis/test_ratified_day_basis_comparison.py:21-35`: COM 13 × 7 = 91, TA 7 + 7 + 3 = 17. `test_war_rig_days.py:134-144` passes. One WAR week straddles the COM to TA code change | A day-level record that dates the COM to TA change inside that week. The line is a correspondence note and the published comparator that `ratified_day_basis_comparison.py:249-263` reads, so it stays verbatim |
| production `agent-pack.md:83`, `:84`, `:120`, `:270` | cites `docs/registry/workflows.yaml:L130-L149`, `L137-L149`, `L130-L151` | `production-forecast-arps` starts at L153 on main | Document right at its pin | `git show 13f3b70a:docs/registry/workflows.yaml` puts `- id: production-forecast-arps` at L130. 13f3b70a is the pack's `Code revision` | A pack revision that refreshes the pin and the ranges |
| texas_rrc `agent-pack.md:82`, `:141` (and `:110`) | cites `docs/registry/workflows.yaml:L210-L242` (`L217-L232`) | `texas-rrc-production-summary` starts at L233 on main | Document right at its pin | `git show 81e159ef:docs/registry/workflows.yaml` puts the entry at L210. 81e159ef is the pack's `Code revision`. The same pack's BOE text (`:59`) is now also stale after PRO-116 item 3 | A pack revision that refreshes the pin, the ranges and the gas-to-BOE paragraph |
| drilling `agent-pack.md:290-292` | three `TestBreakEven` nodes PASS | The three nodes no longer exist in `tests/drilling/test_batch_economics.py:138` | Document right | The pack says at `:26`: "Three `TestBreakEven` tests reported below were replaced in #1345". `tests/unit/drilling/test_pack_evidence.py:18-24` exempts them as `REPLACED_TESTS` | Nothing needed. Removing the rows would need a revision 9 entry |
| `docs/reports/2026-04-26-worldenergydata-capability-readiness-matrix.md:143`, `:220-221` | `pipeline` 43 rows of API 5L reference data. `subsea` 14 + 14 rows | `data/catalog.yaml:2489` now describes `pipeline` as a caller-input template and thickness-loss data. `subsea` is an indexed package with 178 tests | Document right as a dated record | The file states at `:9-11` that it is a historical audit. `docs/reports/2026-12-20-worldenergydata-capability-readiness-refresh.md:4` supersedes it for present readiness, and its `:110`, `:111` and `:156` give the current entries. About 35 agent-packs cite the April file as of its date | Nothing needed. A pack that cites it for present readiness should cite the 20 December refresh |

*Verdicts from rerunning each statement on main 0c3fe171. "Document right at its pin" means the citation resolves at the pack's recorded `Code revision`.*

## Metocean export date filters

The command audit marked both date options as read. Changing one at a time with
synthetic clients exposed a silent fallback for both NDBC and CO-OPS.

| Command | Ignored when supplied alone | Previous result | Current result |
|---|---|---|---|
| `metocean export csv` | `--start` or `--end` | Real-time observations | Refuses the request and names both options |
| `metocean export json` | `--start` or `--end` | Real-time observations | Refuses the request and names both options |

Omit both dates for real-time data. Supply both as `YYYY-MM-DD` for a historical
request. The client receives midnight at each bound. Equal dates are allowed.
Both commands check the source, station ID, output path and dates before fetching.
