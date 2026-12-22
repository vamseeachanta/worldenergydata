Four issues from the [21 December sweep](https://github.com/vamseeachanta/worldenergydata/pull/2560) are finished locally.

FINISHED #922 | Marketing directory exemptions fell from 1 to 0. The dark-page test accepts brand accents and rejects navy drift. The 3 withdrawn pages remain offline.

FINISHED #1337 | [Map revision 1](packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/docs/implementation-map.json) adds 3 package families with 3 definitions and 2 external families with 4 definitions. The reviewed count stays at 0. If both rig downloads fail, the script exits with 1 even when the platform export succeeds.

FINISHED #1680 | [Workbook checks](data/modules/hse/incident_statistics/incident-quality.json) found 0 row defects across 7,488 records in 12 workbooks. The 5 with event keys use them. The other 7 retain exact repeats because distinct identity is not established. The 2019 workbook remains unavailable.

FINISHED #1682 | The [manifest](data/modules/hse/incident_statistics/manifest.json) adds 8 CSV and JSON files including the quality pair. Chart rows cover 160 incident-type counts, 20 injury counts and 20 fatality counts. The 10 fourth-quarter 2017 values are flagged. All 200 totals, 108 recounts and 46 differences are unchanged.

Module and smoke tests passed 4,862 cases with 20 skipped. [Previous sweep](docs/audits/issue-sweep-161-240-2026-12-21.md).

## Issues ranked 81–160

The [audit](docs/audits/issue-sweep-81-160-2026-12-21.md) records the review at `1f104a4f`. The four updates above landed in #2564. The archive checks for #1338 cover both build formats.

DONE #1608 | PR #2532 mapped 53 definitions across five families.

DONE #1604 | PR #2527 verified horizon-independent forecasts.

DONE #1549 | PR #1695 matches five pinned digests.

DONE #936 | PR #1154 recorded both BOEM archive hashes.

DONE #778 | PR #1485 linked all 56 Workover cards to serviceability.

|Partial|Remaining work|
|---|---|
|#361, #1322|Verify citations|
|#124, #720, #855|Finish ingestion|
|#1897, #1215, #742, #698|Fill and verify records|
|#1704, #1686, #1683|Finish chart and quality exports|
|#1633, #1529|Verify original files|
|#1353, #1346|Require lint, review maps|
|#1336, #1325, #1323, #1127|Validate source evidence|
|#1313|Resolve optional pin|
|#1199, #1082|Reconcile retired reports|
|#1164, #1148, #1144|Audit access and approve exports|
|#1081, #1080, #1079, #1065, #1063, #1062|Confirm drilling definitions and republish|
|#1017, #978, #973, #955|Review release evidence|
|#944, #769|Connect engineering inputs|
|#935, #934, #933|Fetch and validate grids|
|#832, #736, #651|Reconcile cash flows and tax|
|#825, #823, #818, #816, #814|Connect authorized live data|
|#780, #779, #777, #776, #775, #774|Complete comparisons and navigation|

## Recent issues at `53605a4f`

DONE #2533 | PR #2535. [Nightly 50745005245](https://github.com/vamseeachanta/worldenergydata/actions/runs/50745005245) passed.

DONE #2519 | PR #2522 rejects conflicting duplicates.

DONE #2505 | PR #2509 reports 9/20 hatch detections.

DONE #2500 | PR #2504 records 510 fixes.

DONE #2492 | PR #2499 registered well-dashboard.

DONE #2343 | PR #2489 sourced 360 chains.

DONE #2451 | PR #2469 requires local models.

DONE #2432 | PR #2530 documents 27 IT loads.

| Partial | Outstanding |
|---|---|
| #2342 | [Restore survey](docs/audits/bsee-current-2026-12-20.md#downloads-needed) |
| #2515 | [Atlas/ranking rebuild](tests/unit/audit/test_boe_basis_pro127.py) |
| #2445 | [IMO editions, mapping](packages/worldenergydata-marine_safety/src/worldenergydata/marine_safety/README.md) |
| #2512 | [Dashboard zeroes](docs/audits/report-verdicts-2026-12-20.md) |
| #2511 | [Casualty undercounts](docs/audits/dropped-rows-2026-12-20.md) |
| #2506 | [Ignored switches](docs/audits/unused-inputs-2026-12-20.md#open) |
| #2502 | [BOE labels](docs/audits/identity-leftovers-2026-12-20.md#barrels-of-oil-equivalent) |
| #783 | [DataVic links](docs/modules/fdas/country-wells.html) |
| #2346 | [Licensing, deduplication](data/modules/vessel_hull_models/INVENTORY.md) |
| #919 | [Ingestion rights](docs/data-sources/west-africa/source-contract.json) |
| #770 | [Decommissioning forecasts](tests/unit/lower_tertiary/test_well_abandonment_cards.py) |
| #420 | [Aliases, scanning](data/modules/bsee/operator-aggregation-denylist.md) |
| #795 | [Depth, equity, consents](packages/worldenergydata-ukcs/src/worldenergydata/ukcs/field_metadata.py) |
| #129 | [Verified refresh](docs/data/bsee-registry-cache-audit.md) |
| #368 | [Automated comments](.github/workflows/main-full-run.yml#L552) |
| #2431 | [Cost comparability](docs/data/offshore_wind_cost_and_capacity_checks.md) |
| #766 | [Roster, eras](reports/field-atlas/_roster.json) |
| #913 | [Full ingestion](docs/data-sources/onshore/blm-capture.md) |
| #1048 | [Producer verification](docs/data/source-refresh-acceptance-criteria.md#producer-identity) |
| #928 | [Fixture alignment](tests/unit/audit/test_data_freshness_scorecard.py#L345) |
| #2382 | [TSB, NTSB, USCG](packages/worldenergydata-marine_safety/src/worldenergydata/marine_safety/incident_query_mcp.py) |
| #916 | [Sourced report](examples/underwriting/index.html) |
| #1262 | [Four citations](data/modules/metocean/table_sources.json) |
| #2402 | [Main timing](https://github.com/vamseeachanta/worldenergydata/issues/2402) |
| #2 | [Towers, t/tonnes](data/modules/wind/schema.yaml#L56) |
| #46 | [Exports, benchmarking](tests/unit/bsee/analysis/test_npv_sensitivity_export.py) |
| #1084 | [Demonstrations](docs/research/semiconductor-cad-fem-taxonomy.md) |
| #1087 | [Demonstration links](docs/career/semiconductor-packet.json) |
| #833 | [Probabilistic forecasts](packages/worldenergydata-production/src/worldenergydata/production/forecast/decline.py) |
| #418 | [Joins, recommendations, reporting](packages/worldenergydata-bsee/src/worldenergydata/bsee/analysis/intervention_hse/README.md) |
| #708 | [Panhandle validation](docs/data-sources/onshore/state-well-databases/underpressured-gas-fields.md) |
| #738 | [First-page PDF](scripts/lower_tertiary/build_lifecycle_posters.py) |
| #940 | [Routing, schemas](src/worldenergydata/field_development/explorer_contract.py) |
| #941 | [Play backfill](tests/unit/bsee/data/test_atlas_play_projection.py) |
| #942 | [Field rollout](tests/unit/site/test_asset_plane_render.py) |
| #37 | [BOEM boundaries](tests/unit/bsee/test_block_map.py) |
| #127 | [Regulator feeds](docs/data/rig-fleet-website-validation.md) |
| #1102 | [Caching, dimensions](packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet/collectors/spec_pdf_collector.py) |
| #271 | [Live run](scripts/validation/verify_scheduler_output_run.py) |
| #407 | [Missing rigs](docs/data/fleet-merge-readiness.md) |
| #425 | [Anonymity, reports](tests/unit/hse/test_peer_quartiles.py) |
| #761 | [Reservoir measurements](src/worldenergydata/field_development/models.py) |
| #768 | [Component links](tests/unit/bsee/pipeline/test_field_component_details.py) |

Outstanding at `53605a4f` — #2340, [#18](docs/data-sources/onshore/texas-rrc/source-catalog.md#full-wellbore-review-18) (implemented here).

## PR conflict review, 21 December 2026

All five PRs were already closed. Their changes are on `main`, so no merge or data change was needed.

| PR | Result | Tests |
| --- | --- | --- |
| [#2560](https://github.com/vamseeachanta/worldenergydata/pull/2560) | Skipped. [#2567](https://github.com/vamseeachanta/worldenergydata/pull/2567) included the issue audit and Baker Hughes archive checks. | Skipped (closed) |
| [#2553](https://github.com/vamseeachanta/worldenergydata/pull/2553) | Skipped. [#2567](https://github.com/vamseeachanta/worldenergydata/pull/2567) included the recent issue audit and Texas wellbore review. | Skipped (closed) |
| [#2537](https://github.com/vamseeachanta/worldenergydata/pull/2537) | Skipped. [#2567](https://github.com/vamseeachanta/worldenergydata/pull/2567) included the PR and nightly runner changes. | Skipped (closed) |
| [#2462](https://github.com/vamseeachanta/worldenergydata/pull/2462) | Skipped. [#2530](https://github.com/vamseeachanta/worldenergydata/pull/2530) already covered the campus capacity corrections and tests. | Skipped (closed) |
| [#2257](https://github.com/vamseeachanta/worldenergydata/pull/2257) | Skipped. [#2567](https://github.com/vamseeachanta/worldenergydata/pull/2567) included the article catalog and offshore support fleet sample. | Skipped (closed) |
