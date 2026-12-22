Five unclaimed open issues were worked on `desk/wedissues-feed-2` (base `4bbce421`), with one commit each. No published data number changes, so every PR can merge on green. Each fix leaves work that is still open, so every commit uses Refs, not Closes.

| Issue | PR (commit) | Outcome |
|---|---|---|
| #2506 Inputs accepted without effect | `1d758440` | The bsee `well_data` and `block_data` switches now raise an error that names the key. `production_data: false` and `analysis.flag: false` in pipeline_safety and marine_safety are now refused. Embedded runs warn when a caller sets `output_directory`. 10 new tests failed before the fix. Found but not fixed: 8 of the 12 registry workflows fail when run embedded. |
| #2512 Missing results shown as such | `9d1dd89f` | Most leftovers were already fixed by #2523. The unsourced "~6,800 ft" depth was removed from the Buckskin operator history. Still open: reports that need a live build or a cache. |
| #2340 Canada loaders | `c89027b4` | The Alberta and British Columbia clients now refuse an HTML page served in place of a data file. The 18 Dec address results are recorded. Still open: an owner decision on the Petrinex disclaimer, a new Alberta download route and the British Columbia map service. |
| #1605 EIA US units and missing values | `00307f9b` | The basin, Alaska and country frames now state their units. Each of the 25 built-in country estimates is marked with source, revision and retrieval date unknown. No values changed. Still open: published annual totals to compare against (needs network). |
| #2569 DemoSATH storm source | `401678c7` | A dated record now holds the reported values (Hmax 13.75 m, Hs 8.28 m, 130 km/h), marked reported, not verified. No primary source was found on 21 Dec 2026; the AEMET storm Diane notice is a forecast. |

Tests: `scripts/ci/fast_check.sh` passed with 19,306 passed and 239 skipped. The new and touched module tests pass (audit 2,849, canada 687, eia_us 501, metocean 13, bsee and workflow_api). One test fails, `tests/workflow_api/test_runner.py::test_run_workflow_wed_returns_envelope`, because the fleet venv has no `worldenergydata` package metadata. The change does not cause it.
