# Metocean endpoint audit port

The full 31-file change from `codex/pa1312-work` at `c444df02f3edc2fb603f3377232424a2cb417064` was ported onto `42f15ddde26abad85c840bd8db3fe33748c3042a` in `port/saved-pa1312`. The changes are uncommitted. Static checks passed. The sandbox blocked uv before dependency resolution and pytest collection.

## Scope

- The endpoint register grew from 16 to 23 sources. The port includes access and terms evidence, register validation, and response checks for NDBC, CO-OPS, MET Norway and Irish weather buoys. The source-health report distinguishes sources requiring credentials from sources that have yet to be checked.
- The Copernicus download adapters require environment credentials and suppress underlying SDK exceptions during import, initialization and download. The optional `copernicus` extra adds CDSAPI and Copernicus Marine Toolbox. Live and credentialed checks retain their saved opt-in conditions.
- The station-day example, reference CSV, four recorded samples, provenance manifest, endpoint audit, and tests were retained. The example preserves missing measurements and reports observed values for the selected UTC day.

## Conflict resolution

All saved changes were retained. Twenty-nine files match their saved Git blob IDs. The two files that had diverged from the patch base were reconciled as follows.

| File or lock entry | Resolution |
| --- | --- |
| Root `pyproject.toml` | The credentialed pytest marker applied one line later. The marker is the only change to this file. Main’s selectors and assetutilities v0.2.1 source pin are intact. |
| `fasteners` | Main has FastAPI 0.162.5 and 0.165.0 where the patch expected 0.162.0. The saved block was inserted before `filelock`, preserving both FastAPI records and their environment markers. |
| `locket` | The patch expected Loguru 0.7.3. The saved block was inserted before main’s Loguru 0.8.0 record. |
| `pystac` and its related packages | The patch expected pytest 8.4.2. The 24 saved blocks were inserted before main’s pytest 9.2.0 record. |

The remaining 19 lock hunks applied with matching context. The lock grew from 396 to 446 package records. Among existing records, only Click (8.3.0 to 8.5.1) and the metocean extra metadata changed. Static comparison confirmed that the top-level lock metadata and all other existing package records matched main, including the assetutilities v0.2.1 Git source at `dcae00f`. Every dependency name and explicitly versioned reference checked in the lock has a matching record.

## Commands and results

Baseline on unmodified main, before applying any hunk:

```sh
uv run --frozen --extra dev pytest tests/unit/metocean/test_copernicus_clients.py tests/unit/metocean/test_source_register.py --no-cov -p no:cacheprovider -q
```

After applying the port:

```sh
uv lock
uv run --frozen --extra dev pytest tests/unit/metocean/test_account_endpoints.py tests/unit/metocean/test_copernicus_clients.py tests/unit/metocean/test_copernicus_live.py tests/unit/metocean/test_endpoint_live.py tests/unit/metocean/test_endpoint_register.py tests/unit/metocean/test_endpoint_samples.py tests/unit/metocean/test_environment_access.py tests/unit/metocean/test_source_health.py tests/unit/metocean/test_station_day.py tests/unit/metocean/test_source_register.py tests/unit/metocean/test_clients.py tests/unit/metocean/clients/test_coops_client.py --no-cov -p no:cacheprovider -q
```

All three commands exited 2. Each reported `Could not acquire lock` because the uv cache was read-only (OS error 30). Both pytest invocations stopped before collection. Zero tests ran, so there is no failing test case to attribute to the port.

The changed Python and JSON files parsed, all four retained sample SHA-256 digests matched the provenance manifest, and `git diff --check` passed.

## Open items

- Resolver confirmation and the targeted test results remain open until the two post-port commands can run with a writable uv cache. The endpoint evidence describes the saved branch’s observations. This port made no live requests.
- The saved endpoint audit names Click 8.5.0. The saved lock and the ported lock both specify 8.5.1. The audit text was retained as requested.
