# Unused inputs · 20 December 2026

**All 12 registry workflows accepted a misspelled key without a message, and 20 of the 548 command-line options were never read by their command.**
PRO-103 (#2506) corrects the workflows and commands that affect money, volumes, dates and filters. The method follows digitalmodel #5415.

## Method

- `scripts/audits/unused_inputs.py`, adapted from digitalmodel's script of the same name, handles the workflows. Top-level keys of the fdas, production_forecast, cost and offline sodir files are now checked in the engine, on the file as read, before configuration and command-line options are merged.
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

| Surface | Rows | Used | Fixed (PRO-103) | Refused on main | Open |
|---|---:|---:|---:|---:|---:|
| Workflows (12) | 116 | 29 | 19 | 3 | 65 |
| Commands (111) | 548 | 417 | 20 | 111 | 0 |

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

The shared helpers are `worldenergydata.common.config_keys.refuse_unknown_keys` and `worldenergydata.common.cli_options.refuse_unused_options`. `tests/unit/audit/test_unused_inputs_pro103.py` has 19 tests, of which 18 cover a correction. 15 were run against main with the source changes stashed, and all failed there. Three were not run on main: the two review cases (`Cashflow`, `cash-flow`) and `db migrate --target-version`, which on main migrates a database.

## Open

- **Misspelled keys still accepted (40 rows):** `bsee-production-summary`, `bsee-well-comparison`, `pipeline-safety-ffs`, `marine-safety-stats`, `texas-rrc-production-summary`, `federal-acreage-evidence` (outside `tract`) and `ukcs-reference-report`. Also the `meta` and `file_management` sections everywhere. Each router has to declare the keys it reads, as the four corrected routers now do.
- **`file_management.flag`:** a changed value stops with a `KeyError` that does not name the key, in all 12 workflows. The bsee `data.*_data` paths stop with `FileNotFoundError` or `TypeError`.
- **An added key changed the written result (7 rows, bsee, ukcs):** these routers copy a whole section into an output. Each needs a reading of the router before it is corrected or marked harmless.
- **bsee results vary between runs.** A rerun gave "changed the result" for the top-level, `meta` and `file_management` keys of both bsee workflows, where the first run gave "accepted silently". The two baseline runs agreed both times. The bsee rows therefore cannot tell "no effect" from a run-to-run difference until that output is made reproducible.
