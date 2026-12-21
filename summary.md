Four issues from the [21 December sweep](https://github.com/vamseeachanta/worldenergydata/pull/2560) are finished locally.

FINISHED #922 | Marketing directory exemptions fell from 1 to 0. The dark-page test accepts brand accents and rejects navy drift. The 3 withdrawn pages remain offline.

FINISHED #1337 | [Map revision 1](packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes/docs/implementation-map.json) adds 3 package families with 3 definitions and 2 external families with 4 definitions. The reviewed count stays at 0. If both rig downloads fail, the script exits with 1 even when the platform export succeeds.

FINISHED #1680 | [Workbook checks](data/modules/hse/incident_statistics/incident-quality.json) found 0 row defects across 7,488 records in 12 workbooks. The 5 with event keys use them. The other 7 retain exact repeats because distinct identity is not established. The 2019 workbook remains unavailable.

FINISHED #1682 | The [manifest](data/modules/hse/incident_statistics/manifest.json) adds 8 CSV and JSON files including the quality pair. Chart rows cover 160 incident-type counts, 20 injury counts and 20 fatality counts. The 10 fourth-quarter 2017 values are flagged. All 200 totals, 108 recounts and 46 differences are unchanged.

Module and smoke tests passed 4,862 cases with 20 skipped. [Previous sweep](docs/audits/issue-sweep-161-240-2026-12-21.md).
