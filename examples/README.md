# WorldEnergyData Examples

## Safety Classification

| File | Safety Class | Notes |
|------|-------------|-------|
| `decline_npv.py` | `bounded-safe` | Synthetic decline and NPV calculations; no data, network, or credentials required |
| `fieldecon_complete_workflow.py` | `fixture-only` | Pure financial calculations, no data or network |
| `validation_examples.py` | `fixture-only` | Validation logic only, no external I/O |
| `metocean/endpoint_station_day.py` | `fixture-only` | Replays bundled station-day responses offline; `--live` makes outbound requests and requires `--user-agent` and `--timeout` |
| `marine_safety_cause_visualization_demo.py` | `data-required` | Requires local marine safety DB |
| `llm_classification_demo.py` | `unsafe-unbounded` | Downloads ~1.6 GB BART model; set `WORLDENERGYDATA_RUN_LLM_EXAMPLES=1` |
| `marine_safety/generate_cause_report.py` | `data-required` | Requires local marine safety DB |
| `marine_safety/llm_detection_example.py` | `unsafe-unbounded` | Downloads large LLM model; set `WORLDENERGYDATA_RUN_LLM_EXAMPLES=1` |
| `marine_safety/batch_llm_processing.py` | `unsafe-unbounded` | Downloads large LLM model; set `WORLDENERGYDATA_RUN_LLM_EXAMPLES=1` |
| `bsee/intervention_hse_patterns.py` | `bounded-safe` | Synthetic intervention and incident rows; JSON to stdout |
| `bsee/war_rig_days.py` | `bounded-safe` | Synthetic WAR inputs; interval-union rig days |
| `bsee_compliance_charts.py` | `bounded-safe` | Synthetic compliance inputs; writes charts to the output folder given |
| `cost/normalize_annual_disclosures.py` | `bounded-safe` | Synthetic disclosures; needs the cost package dependencies |
| `explorer_visualization_demo.py` | `bounded-safe` | Synthetic API replay; writes only to the directory given |
| `fieldecon/country_wells.py` | `bounded-safe` | Synthetic DataVic-shaped well and drilling CAPEX |
| `hse/reporting_incidence_rates.py` | `bounded-safe` | Synthetic counts and exposure hours |
| `international_sources.py` | `bounded-safe` | Synthetic Colombia ANH monthly values; the source URL is cited, not fetched |
| `mexico_cnh/production_chain.py` | `bounded-safe` | Synthetic SENER-layout workbook written to `--output-dir` |
| `offshore_hse_review.py` | `bounded-safe` | Synthetic HSE intake; writes to `--output-dir` outside the repository |
| `production_database.py` | `bounded-safe` | Synthetic volumes; SQLite database written to `--output-dir` |
| `scheduler/output_dir_example.py` | `bounded-safe` | Two literal rows; CSV written to the destination given |
| `terrain_dem_download.py` | `bounded-safe` | Stubbed transport, no network; writes a receipt to the output directory given |
| `texas_rrc/operator_registry.py` | `bounded-safe` | Synthetic operator registry |
| `typed_common.py` | `bounded-safe` | Synthetic records; typed results and logging |
| `ukcs/production_components.py` | `bounded-safe` | Synthetic monthly condensate volumes |
| `eu_tail_source_assessment.py` | `fixture-only` | Reads `docs/data/eu-tail-source-assessment.json`; `--output-html` writes a note |
| `landman/recorder_coverage.py` | `fixture-only` | Reads the packaged recorder catalog; no title documents fetched |
| `vessel_fleet/intervention_inventory.py` | `fixture-only` | Reads the bundled `intervention_inventory.yml`; no output files |
| `vessel_fleet/modu_source_example.py` | `fixture-only` | Reads the packaged MODU record; optional `--source-file` checks retained page bytes |
| `brazil_anp/list_saved_production_resources.py` | `data-required` | Reads an ANP index HTML page the user saved; no network |
| `report-evals/evalkit.py` | `network-required` | Shared eval helpers (standard library); its fetch helper makes HTTPS requests for an eval |
| `report-evals/issue-002-gom-well-permits/eval.py` | `network-required` | Downloads about 4 MB from data.bsee.gov and a CSV from aceengineer.com; `--data-dir` uses saved BSEE files |

### Article and report build folders

Each folder below builds one article or report revision and has its own `README.md`, which gives
the inputs and the run commands. The class is taken from that README; scripts in a folder share it.
Test files in a folder run the folder's offline checks.

| Folder | Safety Class | Files |
|--------|-------------|-------|
| `bsee/completions_by_depth/` | `data-required` | `appendix_evidence.py` (reads the committed `output/` tables and `bsee/issue2_public_data_r12/data/map-summary.csv`), `comp_charts.py`, `comp_yearly.py`, `count_completions.py`, `plot_charts.py` |
| `bsee/exploration_leasing/` | `data-required` | `bore_basis.py`, `bound_check.py`, `derive.py`, `lease_analysis.py`, `lease_basis.py`, `lease_charts.py`, `lease_panels.py`, `lease_trends.py`, `lease_yearly.py`, `oil_basis.py`, `retained_yearly.py`, `source_inputs.py` |
| `bsee/hse_defence_layers/` | `data-required` | `article.py`, `build.py` (13 BSEE incident workbooks and the report PDFs, passed by path) |
| `bsee/hse_incident_review/` | `data-required` | `article.py`, `build.py`, `r21/build_r21.py`, `r21/charts.py`, `r21/fig2.py`, `r21/tables.py`, `r21/test_r21.py`, `r22/build_r22.py`, `r22/charts.py`, `r22/fig2_split.py`, `r22/test_r22.py` |
| `bsee/interventions_by_depth/` | `data-required` | `build_article.py`, `build_cost_basis.py`, `charts_r8.py`, `charts_r8_common.py`, `charts_r8_units_cost.py`, `charts_r8_yearly.py`, `count_interventions.py`, `download_data.py` (`network-required`), `estimate_costs.py`, `plot_charts.py`, `plot_life_cycle.py`, `report_text.py`, `test_charts_r8.py`, `test_charts_r8_layout.py`, `test_charts_r8_units_cost.py`, `test_charts_r8_yearly.py`, `verify_cost_sources.py`, `verify_outputs.py`, `well_life_cycle.py`, `write_results_note.py` |
| `bsee/issue2_public_data_r8/` | `network-required` | `build_r8.py`, `tests/test_build_r8.py` (`--offline` uses the cached files and receipts) |
| `bsee/issue2_public_data_r9/` | `network-required` | `build_r9.py`, `tests/test_build_r9.py` (`--offline` uses the cached files and receipts) |
| `bsee/issue2_public_data_r10/` | `network-required` | `build_r10.py`, `tests/test_build_r10.py` (downloads two pinned page assets when absent from `cache/`; `--offline` needs both) |
| `bsee/issue2_public_data_r11/` | `network-required` | `build_r11.py`, `derive_r11.py` (`data-required`: BSEE borehole ZIP), `tests/test_build_r11.py` |
| `bsee/issue2_public_data_r12/` | `network-required` | `build_r12.py`, `derive_r12.py` (`data-required`: BSEE borehole ZIP), `tests/test_build_r12.py` |
| `bsee/issue2_public_data_r15/` | `data-required` | `compare_r15.py`, `derive_r15.py`, `permits.py`, `tests/input_fixtures.py`, `tests/test_comparison.py`, `tests/test_derive_r15.py`, `tests/test_inputs.py`, `tests/test_permits.py`, `tests/test_producer_guards.py` |
| `bsee/plug_abandonment_article/` | `fixture-only` | `days_charts.py`, `tests/test_days_charts.py` (parked; reads the committed `data/`) |
| `bsee/plug_abandonment_by_depth/` | `data-required` | `charts.py`, `derive.py`, `eor.py` |
| `bsee/production_by_depth/` | `data-required` | `derive.py`, `figures.py`, `production.py`, `well_sources.py` |
| `bsee/rawdata_fact_check/` | `network-required` | `count_rawdata.py` (downloads two BSEE raw files; saved copies in `bsee-raw/` are used instead) |

## Safety Classes

| Class | Meaning |
|-------|---------|
| `bounded-safe` | No data, network, or credentials required |
| `fixture-only` | Uses bundled static fixtures or config only |
| `data-required` | Requires local dataset (run `make data` first) |
| `credential-required` | Requires API key or credentials |
| `network-required` | Makes outbound network requests |
| `server-starting` | Starts a local HTTP/web server |
| `unsafe-unbounded` | Downloads large artifacts or has no size bound |

## Running LLM Examples

LLM examples are gated behind an environment variable to prevent accidental
large model downloads:

```bash
WORLDENERGYDATA_RUN_LLM_EXAMPLES=1 python examples/llm_classification_demo.py
WORLDENERGYDATA_RUN_LLM_EXAMPLES=1 python examples/marine_safety/llm_detection_example.py
WORLDENERGYDATA_RUN_LLM_EXAMPLES=1 python examples/marine_safety/batch_llm_processing.py
```

Without the variable set, these scripts print a skip message and exit 0.

## Quick Start

```bash
# Safe — no prerequisites
uv run python examples/fieldecon_complete_workflow.py
uv run python examples/validation_examples.py

# Requires local data (run `make data` first)
uv run python examples/marine_safety/generate_cause_report.py
uv run python examples/marine_safety_cause_visualization_demo.py
```
