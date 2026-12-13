# Comparable-based scope cost check

The port brings all 14 paths from saved head `f99af33fb678ba427d934915c23c529447250532` onto lean main `42f15ddde26abad85c840bd8db3fe33748c3042a` for [issue 1900](https://github.com/vamseeachanta/worldenergydata/issues/1900). The changes are local and unstaged. Runtime verification remains open.

## Ported behavior

The checker reads the existing `unit_cost_benchmarks.csv` and scales a matching group's p10, p50 and p90 unit costs by the supplied scope quantity. Each metric gives an alternative whole-project CAPEX range. Results identify the comparable projects, cost basis and benchmark file digest. A quote on the same cost basis can be positioned within each range. Equally close groups yield an ambiguity reason for the affected metric, and malformed tables raise validation errors.

The port includes the Python checker, CSV validation, the optional Flask endpoint, the `worldenergydata cost-check` command, input and output schemas, documentation, an explicitly invented example and regression tests. The CLI imports the command adapter on invocation. The existing benchmark producer, command-family registry and lazy dispatch helpers retain their lean-main implementations.

## Conflict resolution

| Path | Resolution |
| --- | --- |
| Ten new files, `src/worldenergydata/cli/main.py` and `tests/unit/cli/test_lazy_dispatch.py` | Applied the saved changes directly. All twelve resulting Git blob IDs match the IDs in the patch. |
| `pyproject.toml` | Added only `jsonschema>=4.0.0,<5.0` to the `test` extra. Lean main's `pytest>=9.2.0` and `assetutilities` source tag `v0.2.1` are preserved. |
| `uv.lock` | Added the saved package records for `jsonschema`, `jsonschema-specifications`, `referencing` and both Python-specific versions of `rpds-py`, plus two references in the root package's test metadata. The final hunk was aligned with lean main's newer `loguru` constraint. The diff adds 311 lines and removes none. |

No feature was dropped. The older dependency context from the saved branch was discarded. A parsed TOML comparison against lean main confirmed that removing the additions recovers the original manifest and lock data, including the `assetutilities` revision `dcae00f34c473195b0a88935833498626412710f` and all resolution markers.

## Verification and open items

Both commands ran from the worktree root.

```sh
uv lock
uv run --frozen --extra dev pytest tests/unit/cli/test_lazy_dispatch.py tests/unit/cost/test_scope_check.py tests/unit/cost/test_scope_check_review.py --no-cov -p no:cacheprovider -q
```

Both exited 2. The sandbox's read-only uv cache prevented creation of the temporary lock file. Dependency resolution did not run, and pytest collected and executed zero tests. The error occurred before project code loaded, so there was no test failure to compare with unmodified main.

Static checks passed. The changed Python files parsed, the schemas and example decoded as JSON, and `git diff --check` reported no whitespace errors. Resolver verification and the test run remain open in an environment with a writable uv cache. The saved branch declares `jsonschema` in the `test` extra. The requested `--extra dev` command does not select that extra, so the schema tests also require `jsonschema` to be present when they run.
