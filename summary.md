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
