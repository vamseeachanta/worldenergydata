# Infrastructure smoke suite

The smoke collection check took **2.25 s**, down from **137.42 s** across the two original copies (69.38 s at the root and 68.04 s under `unit/`). The target was under 15 s. Measurements are from this worktree at base `42f15dd`.

## Change and assertion coverage

`tests/test_infrastructure_smoke.py` retains all 17 test names. Its configuration object and fixture paths let the configuration, data accessibility and integration assertions run. The removed unit copy unconditionally skipped those three methods. The surviving benchmark test still exercises its fixture and checks the result equals 4950.

| Source in `tests/unit/test_infrastructure_smoke.py` | Destination in `tests/test_infrastructure_smoke.py` |
| --- | --- |
| `TestInfrastructureSmoke.test_parallel_execution_config` | The same method now asserts `xdist.__version__` when the optional package imports. |
| `TestInfrastructureSmoke.test_coverage_configured` | The same method now checks both `"[tool.coverage.run]"` and `"src/worldenergydata"` in pyproject.toml. Its existing coverage version, path and text checks remain active. |
| `test_smoke_suite_executable` in both copies | The retained function collects this file under `-m smoke` and requires exit status 0 and the exact node ID of `TestInfrastructureSmoke.test_pytest_installed` in stdout. This replaces the check for a session banner or the word “collected”, either of which could appear after a collection failure. |
| Other 14 methods | Each has a same-class, same-name counterpart in the retained module. An AST comparison against both original files verified the assertions method by method. The DataFrame equality helper call was also identical. |

Only the deleted path's entry was removed from `scripts/ci/selector_reach_allowlist.txt`. The collection, tree preservation, workflow and repository-structure contracts do not enumerate either smoke module. The infrastructure row in `tests/coverage_report.md` already names the surviving file and its 17 tests.

## Timings and test results

| Scope | Pytest session | Wall time including uv and startup | Result |
| --- | ---: | ---: | --- |
| Before, both smoke files | 139.04 s | 141.61 s | 29 passed, 3 skipped, 2 fixture setup errors |
| After, retained smoke file | 3.34 s | 5.89 s | 16 passed, 1 fixture setup error |

The two timings use Python 3.12.15, pytest 9.2.0 and pytest-benchmark 4.0.0. The setup errors all came from the benchmark fixture reading `Function._nodeid`, which this pytest version does not expose. The baseline recorded that error in both copies. The marker probe itself passed before and after. An independent collection returned 17 selected tests and exit 0 for `smoke`, and zero selected tests and exit 5 for `smoke and not smoke`.

A separate run used pytest-benchmark 5.3.1 in the temporary environment. All **17 passed in 4.34 s** (6.96 s wall), including the benchmark assertion. The tree-preservation benchmark contract also passed separately (1 passed in 3.23 s). The repository dependency files were left at their original versions.

### CI, workflow and repository-structure contracts

The contract run collected **462 tests** with the locked pytest and benchmark versions. It finished in **77.50 s** with **454 passed, 3 failed, 1 xfailed and 4 xpassed**.

| Test file or group | Result |
| --- | --- |
| `tests/ci/test_collection_contract.py` | 18 passed |
| `tests/ci/test_tree_preservation.py` | 25 passed, 1 failed, 4 xpassed |
| `tests/ci/test_audit_selector_reach.py`, `test_selector_reach_example.py` | 15 and 3 passed, respectively |
| `tests/ci/test_select_test_targets.py`, `test_select_fast_gate.py` | 178 and 16 passed, respectively |
| `tests/workflows/test_collection_evidence.py` | 15 passed |
| `tests/repo_structure/test_conflict_marker_scanner.py`, `test_coverage_output_hygiene.py` | 63 and 10 passed, respectively |
| `tests/repo_structure/test_repo_structure_contract.py` | 76 passed, 1 failed |
| `tests/repo_structure/test_report_inventory.py` | 31 passed, 1 xfailed |
| `tests/repo_structure/test_repository_architecture.py` | 4 passed, 1 failed |

All three failures reproduced in a targeted rerun on the clean base checkout at `42f15dd` (3 failed in 2.08 s).

- `test_guard_accepts_declared_benchmark_file` hit the same benchmark fixture error as the smoke module.
- `test_current_contract_accepts_approved_roots_and_exceptions` found two unclassified tracked files under `reports/ukcs_reference/`, namely `_facts.json` and `index.html`.
- `test_report_observation_matches_tree_and_csv` counted 308 HTML files against 307 inventory rows. The missing row was `reports/ukcs_reference/index.html`.

The expected failure was the quarantined report inventory currency check. The four unexpected passes were quarantined coverage-output cases in the tree-preservation contract.

### Measurement conditions

Both timed runs used `uv run --no-project --offline --python "$test_python" python -m pytest --allow-existing-tree-changes --durations=0 -p no:cacheprovider` from the worktree root. The before command named both smoke files and the after command named only the surviving file. Both used `PYTEST_ADDOPTS='--no-cov -p no:cacheprovider'` to exclude coverage-report generation from the timing. The new collection subprocess explicitly disables coverage and the pytest cache.

The frozen project environment could not be installed offline because its Playwright 1.55.0 wheel was absent. The measurements used a temporary environment assembled from cached packages, with the worktree's root and workspace-member sources and the sibling assetutilities source on `PYTHONPATH`. The results establish local smoke and contract behavior. Full-suite execution and hosted CI timing were outside this run.
