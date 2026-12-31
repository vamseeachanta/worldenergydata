# Deckhand tool candidates in worldenergydata (30 Dec 2026)

## Answer

Main holds about **45 single-question answers** (inputs in, a number or table out) that no live Deckhand tool,
open pull request or open issue in aceengineer-website covers. **12 now have issues** there (#912 to #923),
and those 12 could ship in the next release cycle. Of these, six are ready now: their engine, tests and data are in place.
The other six each need a small data extract. Five of the twelve already have an `mcp_tool` wrapper and a golden fixture in this repo.
Roughly 10 more need a licence check, a data refresh or a small wrapper. Another 15 need engine work, and the rest are not suited.

Checked against aceengineer-website `main` on 30 Dec 2026: 105 live tools in `docs/mcp/tools/`, 155 open PRs and 108 open issues.
Tests named below passed on this tree (`pytest`, 371 passed, 6 skipped). Other test counts are `def test_` counts.

## Issued (best first)

| Issue | Tool | Engine | Tests | Data and size | Source, licence | Data age | Grade |
|---|---|---|---|---|---|---|---|
| website #912 | `metocean_weibull_hs` | `metocean.ndbc_analysis.mcp_tool` | `tests/unit/metocean/mcp/test_weibull_hs_mcp.py` (8) | none (caller samples) | method only (scipy, BSD) | n/a | ready now |
| website #913 | `safety_incidence_rate` | `hse.incidence_rate.incidence_rate`, `hse.peer_quartiles` | `tests/unit/hse/test_incidence_rate.py` (16), `test_peer_quartiles.py` (9) | none | BLS method page | 2025-03-10 revision | ready now |
| website #914 | `pipe_corrosion_b31g` | `pipeline_safety.workflow._failure_pressure_b31g`, `assess_ffs` | `tests/unit/pipeline_safety/test_workflow.py` (58) | none | ORNL/TM-2019/1192 | 2019 | ready now (original B31G only; modified branch needs work) |
| website #915 | `mooring_chain_mbl` | `data/modules/subsea/curated/mooring_components.csv` (formulas) | `tests/unit/subsea/test_mooring_chain_table.py` (6) | 142 KB table or the formulas | IACS UR W22 Rev.6 | read 2026-12-19 | ready now |
| website #916 | `offshore_incident_statistics` (counts only) | `hse.incident_statistics` tables | `tests/unit/hse/test_incident_statistics.py` (20) | about 85 KB | BSEE (US federal); UK HSE (OGL v3.0) | FY2007 to CY2025, retrieved 2026-12-18 | ready now |
| website #917 | `bsee_well_status` | `bsee.borehole_status.mcp_tool` | `tests/unit/bsee/data/test_borehole_well_status.py` (14) | BSEE 5010 file, 4 MB zipped | BSEE, US Government work | fixture 2026-10-11 | needs an extract |
| website #918 | `bsee_field_reserves` | `bsee.fieldreserves_loader.mcp_tool` | `tests/unit/bsee/test_fieldreserves_mcp.py` (13) | BOEM 2024 Hist.zip, 13.7 MB | BOEM, US Government work | 2024 vintage; fixture synthetic | needs an extract |
| website #919 | `bsee_decommissioning_estimate` | `abex_observations.csv`, `decommissioning.abex` | `tests/unit/cost/test_abex.py` (13) | 608 KB, Gulf cut about 250 KB | BSEE, US Government work | retrieved 2026-12-14, stale after 45 days | needs an extract |
| website #920 | `marine_incident_query` | `marine_safety.incident_query_mcp.mcp_tool` | `tests/unit/marine_safety/test_incident_query_mcp.py` (29) | MAIB snapshot 743 KB, 120 KB gzipped | MAIB, OGL v3.0 | 2020-01 to 2026-05-14, retrieved 2026-12-19 | needs an extract |
| website #921 | `offshore_operator_production` | `offshore_value_chain.production` | `tests/unit/offshore_value_chain/test_production.py` (12) | 223 KB | BSEE; ANP and Sodir (licences not recorded here) | 2019 to 2025, accessed 2026-12-18 | ready now (confirm ANP and NLOD terms) |
| website #922 | `oil_price_history` | `lower_tertiary.wti_prices` | `tests/unit/lower_tertiary/test_wti_prices.py` (36) | 25 KB | EIA, US Government work | to 2026-11, retrieved 2026-10-12 | ready now |
| website #923 | `eia_weekly_series` | `eia.weekly_series.mcp_tool` | `tests/unit/eia/test_weekly_series.py` (14) | per-series cut of PET.zip and NG.zip | EIA, US Government work | needs a weekly refresh | needs an extract |

## Not issued yet

| Candidate | Engine | Who would ask | Grade and what holds it back |
|---|---|---|---|
| `wells_to_hold_plateau` | `economics.field_valuation.decline_offset_programme` (21 tests) | planning engineer: "how many wells a year keep the hub at 80 kb/d?" | ready now; next batch |
| `batch_drilling_economics` | `drilling.batch_economics.BatchDrillingEconomics` (28 tests) | drilling manager: "how many wells before batch drilling pays?" | ready now; method cited to an internal note, cite the published learning curve first |
| `rate_type_curve_match` | `bsee.analysis.type_curves` Fetkovich and Blasingame (21 tests) | reservoir engineer | ready now; needs a non-linear fit in the website function |
| `us_production_taxes` | `eia_us.analysis.us_fiscal` (29 tests) | onshore analyst | ready now; rates have no effective date; check against #820 |
| `cost_growth_split` | `cost.phase_cost.compare_project_costs` (4 tests) | cost engineer | ready now; golden cases synthetic only |
| `corporate_tax_with_nol` | `fiscal.income_tax` (US income tax module) (23 tests) | tax analyst | ready now; may fold into #819 |
| `intervention_asset_selector` | `bsee.analysis.intervention.serviceability_matrix` (13 tests) | intervention planner | ready now; the rules are ours, not a public source |
| `drilling_rig_shortlist` | `vessel_fleet.selection.filter_rigs` (16 tests) | well planner | ready now; contractor sheets, licence not stated |
| `offshore_wind_foundation_lookup` | `wind.offshore_foundations` (17 tests) | monopile engineer | ready now; no licence set for the compiled table |
| `offshore_wind_installed_cost` | `wind.cost_basis` (23 tests) | developer | ready now; IRENA attribution; some rows' licences not stated |
| `international_field_lookup` | `international_sources.fields` (9 tests) | business developer | ready now; GEM CC BY 4.0 attribution |
| `wave_spectrum` (JONSWAP) | `metocean.statistics.wave_spectra` (19 tests) | naval architect | port the formula; library licence not recorded |
| `gulf_well_uptime` | `bsee.analysis.gulf_uptime` (23 tests) | operations manager | needs an extract; tables marked provisional |
| `offshore_equipment_failure_record` | `safety_analysis.equipment` (46 tests) | risk engineer | needs an extract (381 KB); thin classes |
| `gom_platform_operating_cost`, `offshore_day_rate_history`, `eia_us_well_cost_history` | `cost.timeseries` | cost estimator | needs an extract; old series or unstated licences |
| `fpso_fleet_lookup`, `offshore_company_revenue_rank` | `offshore_value_chain` | business developer | licence not stated |
| `frontier_discovery_lookup`, `us_wind_capacity_check`, `crude_tonnes_to_barrels`, `gas_price_to_usd_per_mcf` | various | analysts | narrow or stale; refresh first |
| `us_wind_turbine_summary`, `australia_sttm_gas_price`, `eiti_country_production` | `wind.uswtdb`, `australia.sttm_prices`, `west_africa.eiti` | analysts | needs an extract; licence not recorded |
| `lng_terminal_lookup` | `lng_terminals.query` (32 tests) | LNG analyst | needs work: query reads the uncited table; drop capex (after the review of large project costs) |
| `flow_assurance_screen`, `mpd_pressure_window_screen`, `bore_type_recommendation`, `drilling_risk_register` | field_development, drilling | concept and well engineers | needs work: thresholds have no source |
| UK, Norway, Brazil and Nigeria fiscal calculators | `ukcs`, `sodir`, `brazil_anp`, `west_africa` | economists | needs work: constants illustrative or out of date |
| `heavy_lift_crane_screen`, `rig_dayrate_band`, `intervention_vessel_inventory`, `environmental_contour_hs_tp`, `rig_count_trailing_mean` | vessel_fleet, metocean, baker_hughes | installation and cost engineers | needs work: thin, stale or licence not checked |
| Megaproject, sanctioned-register, outturn and LNG reference-class tools; field success; incident costs | `cost`, `analysis.field_success`, `hse` | investors | after the reviews (worldenergydata #2980, #2995, #2981) |

Not suited: the decommissioning parametric model and regulations (uncited placeholder factors), metocean extrapolation
(fixed made-up baseline), hull estimator (unsourced averages), and loaders, dashboards and report builders.

## Continual improvement

- Write the `mcp_tool` wrapper and its `tests/fixtures/mcp/` golden file here before a website issue is opened; that turned five candidates into "ready now".
- Record the licence and retrieval date of every curated table in its sidecar, so that licence is no longer the main blocker.
- Build each website snapshot with a script under `scripts/mcp/` and a refresh job, so that no tool goes stale without notice.
