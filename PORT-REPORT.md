# International source reconciliation port

Saved branch `codex/spwe917-work`, head `47079be4a40427cef1ff8fb4b32cc0c6ccb2cea6`, was ported onto `42f15ddde26abad85c840bd8db3fe33748c3042a` in `port/saved-spwe917`. All six file changes were retained. [Issue 917](https://github.com/vamseeachanta/worldenergydata/issues/917)

## Changes

- The refresh contract removes Brazil’s closed endpoint blocker and changes freshness from `blocked` to `missing`. The repaired endpoint has no accepted refresh timestamp or source vintage in the contract. [Endpoint repair](https://github.com/vamseeachanta/worldenergydata/issues/459)
- The contract adds Spain’s configured `spain_cores_refresh` output at `data/spain/cores`. Strict refresh remains blocked by gaps in accepted density factors. Counts, freshness grace period, last successful refresh and source date remain unknown.
- The dated evidence register and companion guide cover eight international sources. The offline audit compares capability files, scheduler configuration and contract rows. It inspects storage only when given a data root. The new regression tests cover those distinctions, and the acceptance criteria link to the guide.

## Conflict resolution

The only conflicting hunk was in `data/source-refresh-acceptance-contract.json`. Lean main had added `source_registry` to the HSE row used as patch context. The Brazil row was replaced and the Spain row inserted immediately after it. All other rows match lean main, including HSE. The acceptance-criteria insertion applied cleanly and preserved the newer generator integrity guidance. The four new files match the saved Git blobs. No saved changes were dropped. Dependencies and `uv.lock` have no diff, and the assetutilities pin remains `v0.2.1`.

## Verification

```sh
uv run --frozen --extra dev pytest tests/unit/audit/test_international_source_reconciliation.py tests/unit/audit/test_source_refresh_contract.py tests/unit/audit/test_source_refresh_contract_review_regressions.py --no-cov -p no:cacheprovider -q
```

The command exited with status 2 before pytest started. The sandbox made the uv cache read-only, so uv could not create a temporary file to acquire its lock. No tests ran and there was no test failure to compare against main. The suite remains unverified.

`git diff --check` passed. Static checks confirmed all 15 capability paths exist, both added Python files parse, and the additions and removals in both modified files match the saved patch. External storage and live refresh results were outside the port and remain unevaluated.
