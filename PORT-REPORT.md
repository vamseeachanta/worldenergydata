# Decommissioning forecast port

The port applies saved revision `414162a107e1176a89321a72ab45ff50ba782edb` to lean main `42f15ddd`. All four file changes from the saved patch are included.

## Forecast and regression coverage

`build_forecast` now raises `ValueError` when the combined Gulf well count for TA, COM, DSI and AST is zero or negative. The check runs immediately after the sum, before the forecast reads assumptions or calculates scenarios. On main, a zero count reached the division by eligible inventory when calculating the implied historical abandonment pace.

The forecast guard and both test hunks applied directly. The new inventory tests cover an empty inventory, six wells already permanently abandoned, and validation order with the assumptions removed. A hand-calculated case with 320 synthetic eligible wells checks the full result, including historical rates, idle-well counts, annual drawdown and scenario costs.

## CI conflict resolution

Main added `CONTRACT_PREFIX_ROUTES` after `CONTRACT_ROUTES`, so the trailing context of the saved selector hunk no longer matched. The single exact-path entry for `reports/gtm/decommissioning_market_outlook.py` was added to the current `CONTRACT_ROUTES` table. The saved selector test checks that a report-only change selects `tests/unit/gtm` exactly once and includes the always-on tests. All existing selectors and routes were preserved.

No saved changes were dropped. The patch has no dependency changes. The assetutilities pin remains at `v0.2.1`, and `uv.lock` is unchanged.

## Verification

```sh
uv run --frozen --extra dev pytest tests/unit/gtm/test_decommissioning_forecast_inventory.py tests/ci/test_select_test_targets.py --no-cov -p no:cacheprovider -q
```

The command exited with status 2 before pytest started. The sandbox mounted the uv cache read-only, so uv could not create the temporary file needed to acquire its lock (OS error 30). This failure occurs before project code loads and applies to unmodified main under the same cache permissions. No tests ran. The test result remains open until the command runs with a writable uv cache.

`git diff --check` passed for the tracked edits. The new forecast test file matches the saved patch's Git blob `b21604902`.
