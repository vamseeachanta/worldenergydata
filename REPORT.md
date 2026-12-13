# BSEE URL importer retry timing

The full integration test module fell from **104.19 s to 3.87 s** in pytest. All 11 tests passed on both runs. The saving was 100.32 s against a target of less than 5 s for the module.

## Change

`BSEEWebScraper.download_zip_to_memory` calls `time.sleep(self.RETRY_DELAY)` between attempts. The production delay is 10 s. Two tests exhaust five attempts and two recover on the second attempt, accounting for ten waits across four tests.

A function-scoped autouse fixture in `tests/unit/hse/importers/test_bsee_importers_url_integration.py` sets `BSEEWebScraper.RETRY_DELAY` to zero. Pytest restores the class attribute after each test. The scraper still issues requests through the mocked HTTP layer and executes the same retry and response-processing code. The diff adds one import and one fixture. All tests and assertions remain in their original functions, including the HTTP-attempt assertion.

## Measurements

| Measurement | Before (s) | After (s) |
| --- | ---: | ---: |
| HTTP timeout, call | 40.01 | <0.005 |
| HTTP 404, call | 40.01 | <0.005 |
| Network interruption recovery, call | 10.34 | 0.32 |
| HTTP 500 followed by success, call | 10.28 | 0.18 |
| Full module, pytest elapsed | 104.19 | 3.87 |
| Full command, wall clock | 107.51 | 6.22 |

Both runs used `uv run` with Python 3.12, the repository conftest, strict markers, importlib import mode and coverage disabled. The pytest invocation was `python -m pytest -q --durations=0 -p no:cacheprovider tests/unit/hse/importers/test_bsee_importers_url_integration.py`. Pytest groups durations below 0.005 s. The final run added the repository's `--allow-existing-tree-changes` option to verify preservation of the uncommitted edit. The first post-edit run passed all 11 tests but exited 1 because the default tree check requires a clean checkout.

The worktree had no project virtual environment. Both timings used the same existing interpreter environment through `uv run --offline --no-project --python`, with the worktree's package sources on `PYTHONPATH` and the locked `responses` version (0.26.3) loaded from its upstream tag. These are local measurements. A separate run with the repository-documented `--noconftest` entry point passed all 11 tests in 2.21 s, or 3.12 s including command startup.

## CI and workflow contracts

A search of `tests/ci`, `tests/workflows` and `.github/workflows` identified the HSE shard selection, importer collection and workflow collection checks. These files ran together after the edit with `uv run`, `--no-cov`, `-p no:cacheprovider` and `--allow-existing-tree-changes`.

- `tests/ci/test_collection_contract.py`
- `tests/ci/test_select_test_targets.py`
- `tests/ci/test_select_fast_gate.py`
- `tests/workflows/test_collection_evidence.py`

**227 passed, 0 failed** in 7.06 s. Across the changed module and these contracts, 238 distinct test cases passed. Full-suite and hosted CI timings remain unmeasured.
