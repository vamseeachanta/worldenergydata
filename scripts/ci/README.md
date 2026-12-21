# Main health and workflow times

Main ran lint and the secret scan after merge. The domain gate ran only on PRs and skipped artifact currency checks. The full run also installs more extras and exercises network, slow and integration cases. Main now retests the push range. Changes to reports, generators and the hull inventory reach the corresponding checks. Pull requests exercise a clean Pages build before publication.

Expect about 2–3 minutes for ordinary PRs and a similar test cost on push. The nightly sample includes older runner configurations. The last two scheduled runs took about 16 and 18 minutes.

Run `python3.12 scripts/ci/main_health.py` with GitHub CLI access. The command prints one JSON record. Exit 0 requires successful push workflows at the current main commit and a successful scheduled run started within 36 hours. This allows 12 hours for scheduling delays. Exit 1 includes incomplete checks and lookup errors. Both normal and `--dry-run` modes are read-only. The log lists test identifiers found in failed job logs, which can be incomplete after a timeout or log expiry. The nightly commit may differ from the current commit.

## Before the changes on 20 December 2026

Sampled up to 30 latest runs per workflow with `gh api repos/{owner}/{repo}/actions/workflows/FILE/runs?per_page=30`. Times in seconds include queueing, from `created_at` to `updated_at` for completed runs excluding skips and cancellations. Shares use all sampled runs. Failed job steps and selected logs identify causes. Cancellation events show which trigger was affected. Forecasts above have yet to be measured on hosted runners.

| Workflow | Runs | Median (s) | Slowest (s) | Cancelled | Failed | Observations |
|---|---:|---:|---:|---:|---:|---|
| `brand-guard.yml` | 30 | 18.5 | 77 | 0 (0.0%) | 0 (0.0%) | — |
| `ci.yml` | 30 | 134.5 | 185 | 0 (0.0%) | 3 (10.0%) | Black, isort and flake8 step. Four skipped runs. |
| `docs.yml` | 30 | 237.5 | 17573 | 0 (0.0%) | 0 (0.0%) | — |
| `domain-matrix.yml` | 0 | — | — | — | — | No standalone runs. Reusable jobs counted under CI. |
| `main-full-run.yml` | 30 | 9049 | 39822 | 1 (3.3%) | 28 (93.3%) | Manual run cancelled. Coverage and sequential tests, collection, installation timeouts, runner setup and lock drift. Latest failure involved the hull inventory digest. |
| `pages.yml` | 30 | 64 | 1770 | 5 (16.7%) | 0 (0.0%) | Push cancellations under shared concurrency. |
| `pr-validation.yml` | 30 | 23 | 40 | 1 (3.3%) | 3 (10.0%) | Superseded PR runs can cancel. PR title format. |
| `release.yml` | 0 | — | — | — | — | No standalone runs. |
| `wheel-ownership.yml` | 30 | 32 | 52 | 0 (0.0%) | 0 (0.0%) | — |

For pull requests alone, `ci.yml` finished 17 runs with a median of 152 seconds and a maximum of 185 seconds.

GitHub limits [concurrency queues](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency). Pages publications queue in order, up to 100 pending. [Reusable workflows](https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations) set timeouts on each executing job.

## Pull request dependency cache, 21 December 2026

Every domain job restored a cache, yet each prepared all 279 packages.
The 50 consecutive PR runs of `ci.yml` from [50608842294](https://github.com/vamseeachanta/worldenergydata/actions/runs/50608842294)
through [50719765148](https://github.com/vamseeachanta/worldenergydata/actions/runs/50719765148)
included 11 skips and one cancellation before setup. The other 38 runs
had 216 exact hits for domain jobs and 38 for lint, with zero misses.
Count a hit when the restored key
equals the requested key. Exclude jobs that never attempted a restore.
Median times were 26 s for dependency installation and 6 s for uv setup.

The key used the runner's Python 3.14.4 before installation of Python 3.12.
Lint shared the domain key in 14 runs. Each domain log recorded 42
`Downloaded` lines during sync. The default `uv cache prune --ci` removed
downloaded wheels before saving. Domain jobs and the nightly warmer now
use the same Python 3.12, lockfile and test key and retain the wheels.
Lint has a separate key. The first restore for a new key can miss until
main warms it.

| PR head | Frozen sync with dev and test | Frozen sync with test |
|---|---:|---:|
| [58aeb150](https://github.com/vamseeachanta/worldenergydata/actions/runs/50670736501) | 18.63 s | 24.76 s |
| [90dac04b](https://github.com/vamseeachanta/worldenergydata/actions/runs/50667644946) | 40.79 s | 34.50 s |

Each pair used the same revision, four CPUs, Python 3.12.16, uv 0.13.10,
fresh environments and warm offline caches. We reversed the order for the
second pair. These times isolate the extra change and show no consistent
speedup. Hosted restore, queue and install times after the change remain
unmeasured.

On both revisions, `uv sync --frozen --dry-run` reported 279 packages to
prepare with both extras after CI pruning. With the test extra and retained
wheels it reported 39, all local workspace builds. The offline installs
confirmed 267 packages including those builds. The default dev group keeps
mypy and numpy-financial available to tests. The full nightly suite still
installs every extra.

## Nightly failures and the two-minute PR target (#2533)

All three scheduled Python 3.12 jobs collected tests and started the parallel coverage step.

| Run in December 2026 | Cause and impact | Main change |
|---|---|---|
| [18 Dec](https://github.com/vamseeachanta/worldenergydata/actions/runs/50240788969) | The runner lost contact. No test result was recorded and sequential tests never ran. The cause is not established. [#2271](https://github.com/vamseeachanta/worldenergydata/issues/2271) reports excessive memory use after an import raised the CSV field limit. | `f931ab08` restored the limit. Both later runs completed testing. |
| [19 Dec](https://github.com/vamseeachanta/worldenergydata/actions/runs/50454669423) | Two survey extraction tests depended on catalog order. Four inventory checks missed seven published well tables. | `caa978d7` fixed the fixture and `47452f18` classified the tables. |
| [20 Dec](https://github.com/vamseeachanta/worldenergydata/actions/runs/50591552165) | One construction evidence check failed after a provenance edit changed the hull inventory digest. The model list was unchanged. | `4eeb0a6a` refreshed the digest and manifest. #2525 (`fcf774de`) routes inventory edits to the check. |

The last two runs finished sequential tests but skipped the Codecov upload. All 195 cases in the five affected modules passed locally on main. The [successful dispatch](https://github.com/vamseeachanta/worldenergydata/actions/runs/50504619899) tested another revision. A scheduled pass after #2525 is not established.

A local run also exposed a collection bug. The marine analysis hook applied its own `--runslow` requirement to the entire session. It suppressed 173 slow checks even in nightly mode, including 41 CI tooling checks and 12 report inventory checks. The root hook now controls which slow tests run. A separate rerun of the 173 yielded 172 passes and one existing stale-feed skip for NDBC station 42001. The opt-in model checks retain their own flag.

The initial local coverage run could not resolve an isolated ZIP example dependency from the temporary offline cache. The unchanged test passed after the cache was populated. A repeat exposed a 120 s timeout in the tracker lifecycle test. Even a nested run that selected no tests was configured to generate all the project coverage reports. Only the parent generates project coverage reports now. The tracker test passed in 10.68 s under coverage with no change to its timeout.

The final local run at `caca8ce2` used Python 3.12.16, all frozen extras, `WED_NIGHTLY=1`, eight xdist workers with work stealing, then sequential integration and performance tests. Both phases passed with coverage XML enabled. The parallel phase took 517.5 s (39,103 passed, 546 skipped, 3 expected failures, 792 subtests passed). The sequential phase took 95.7 s (369 passed, 12 skipped). Coverage warned about unavailable source for a temporary probe and a compiled extension. The smoke marker run passed 42 and skipped 5. Files named for smoke tests passed 46 and skipped 3. The smoke sets overlap.

### Timing

[PR run 50691419665](https://github.com/vamseeachanta/worldenergydata/actions/runs/50691419665) took 143 s including queues. The critical shared job spent 31 s installing dependencies (15.84 s compiling bytecode) and 37 s running tests. Discovery started 17 s after the trigger. It can now start alongside the base lookup, with the required result still waiting for both. With the same queues and the observed local improvement to the shared job, this example projects to about 118 s (143 s minus 10 s of discovery delay and 15 s of pytest time). The [follow-up](#follow-up-to-2534) records the actual time with BSEE finishing last.

We measured wall time on the same four CPUs with Python 3.12.16, a warm frozen dev/test environment and identical target lists. We used each revision’s PR runner with `-n logical --maxprocesses=4 --dist=worksteal` and JUnit XML. The initial profile used `--durations=0 --durations-min=0`. The last three pairs used `--durations=20`. CI runs the entries concurrently when selected. Times include process startup. System load, live feeds and available archives vary.

| PR tests | Before (`fcf774de`) | After | Passed before → after | Skipped before → after |
|---|---:|---:|---:|---:|
| Shared (`_always`) | 35.5 | 20.1 | 1,284 → 1,271 | 3 → 23 |
| CI tooling (`tests/ci`) | 57.9 | 35.0 | 825 → 825 | 0 → 0 |
| BSEE | 71.8 | 58.5 | 5,923 → 5,919 | 54 → 61 |
| Marine safety | 30.4 | 22.9 | 2,318 → 2,320 | 9 → 39 |
| CI unit tests (`tests/unit/ci`) | 18.3 | 10.5 | 46 → 46 | 0 → 0 |
| Metocean | 46.7 | 29.5 | 1,380 → 1,371 | 24 → 37 |
| All six groups in one local session | 104.9 | 137.4 | 11,669 → 11,752 | 197 → 160 |

Two restored marine checks exercise the missing-input CLI and documented sample results. The combined command on main skipped 110 slow cases because of the marine hook. Collecting marine analysis in that session let its hook affect every group. The combined session now passes 83 additional tests and keeps all 782 subtests. We ran the paired combined, CI unit and metocean timings with no other suites running. A final `bash scripts/ci/fast_check.sh fcf774de` took 136.1 s with the same counts. The separate matrix timings reflect how CI runs the tests.

JUnit timings from different workers overlap. Shared mypy input checks fell from 13.76 to 4.44 s and Git merge checks from 7.55 to 4.49 s with worker-local caches. The slowest shared setup before the change was the Bandit fetch at 0.39 s. Nested tree-preservation sessions fell from 125.54 to 43.50 worker seconds by loading only the plugins each uses.

A `python -X importtime -m pytest -s --collect-only` profile of the shared targets measured 0.40 s importing Faker’s factory. The command took 7.18 s before and 6.44 s after. PRs skip the unused Faker and Dash pytest plugins. Both libraries remain importable.

Marine matching fixture setup took 17.89 → 5.66 worker seconds from `--durations`. Each worker seeds one three-row SQLite database, then copies it per test to isolate CLI commits.

### Coverage

73 cases now require the nightly suite (`WED_NIGHTLY=1`). PRs gained 46 small cases. All 73 appeared in the local nightly JUnit results. 72 passed and `test_fetch_realtime_42001` skipped on the stale feed. The test assertions and input requirements remain in place.

| Nightly case | Cases | PR coverage |
|---|---:|---|
| `test_module_yaml_invocation_exits_zero` | 12 | The engine still verifies all registered outputs. Two fixed YAML files check entry-point dispatch. The subprocesses previously used 25.42 worker seconds. |
| `test_domain_changes_select_only_their_domain_and_shared_contracts` on the checkout | 4 | The same four cases use a fixed three-package graph. |
| `test_scan_status_propagates` | 3 | Workflow and failure-masking assertions remain. Only the scanner cases need the network fixture. |
| `test_render_all_writes_three_outputs` | 1 | Markdown and HTML checks remain. A new case exercises delivery without a browser. |
| `test_real_data*` in `test_activity_by_band`, `test_intervention_demand`, `test_rlwi_war_coverage` and `test_war_vessel_crossref` | 4 | Synthetic intervention examples remain. Reading the optional WAR archive took 13.27 worker seconds where present. |
| `test_reused_output_folder_drops_stale_war_statistics` | 2 | Two fixture cases check stale output removal in 0.71 worker seconds. Publishing charts twice took 16.12. |
| `test_wrong_zip_fails_with_expected_and_actual_digests[script-dependencies]` | 1 | The same bad ZIP and digest assertions run with project Python. Nightly also uses the script's isolated dependencies. |
| `test_hatch_maloperation_analysis.py` with the default detector | 32 | The same cases use fixed incidents and pattern detection. Nightly also shares the optional model per worker and resets counters between tests. With all extras the 32 cases took 279.68 worker seconds including a cold download. The next run used a warm model cache, so the isolated saving is not established. |
| `test_integration.py` in metocean, classes `TestNDBCIntegration`, `TestCOOPSIntegration`, `TestOpenMeteoIntegration` and `TestDataHarmonizerIntegration` | 10 | Mocked clients, recorded endpoint samples and the local cache check remain. |
| `TestExtremeValueAnalysis` methods `test_return_periods_table_structure`, `test_full_analysis_workflow`, `test_reproducibility_with_seed` and `test_different_seeds_produce_different_results` with 20 draws | 4 | Two seeded draws exercise the fallback path. The interval-ordering test still uses 100 draws in both runs. |

### Follow-up to #2534

[Hosted CI](https://github.com/vamseeachanta/worldenergydata/actions/runs/50705443348) took **134 s** including queues. The 118 s estimate assumed the shared job would finish last. [BSEE](https://github.com/vamseeachanta/worldenergydata/actions/runs/50705443348/job/156463871313) finished last, spending 31 s installing dependencies and 45 s testing. Hosted time after the split is not established.

Local wall times used the same four CPUs, Python 3.12.16, warm frozen dev/test extras, PR flags and work stealing. Profiles used JUnit XML and `--durations=0 --durations-min=0`.

| Run | Before (5d62e2fe) | After (7b408f2a) |
|---|---:|---:|
| `bash scripts/ci/fast_check.sh fcf774de` | 107.84 s | 101.21 s |
| Combined with fixture timing | 129.75 s | 123.72 s |
| Passed / skipped | 11,752 / 160 | 11,756 / 160 |
| BSEE, timed separately | 42.39 s | 26.16 s directories, 20.49 s files |

The [50 slowest tests and fixtures](../../docs/ci/pr-profile.csv) use JUnit elapsed times and cumulative `pytest_fixture_setup` times per module and fixture. These overlap. Eight ocean replays fell from 21.495 to 0.170 worker seconds. Joint model setups fell from four to one and calibration fits from twelve to one.

BSEE uses a spare job within the existing cap. Parallel execution costs more total runner time. All 5,980 BSEE results matched. Only the full incident archive and BSEE calibration exports moved to nightly. Both already skipped locally for missing inputs.

### PR checks after #2534, #2535 and #2536

**Hosted median 143 s**, above the 120 s target. The [30 completed checks](../../docs/ci/pr-gate-2026-12-21.csv) include 24 passes and 6 failures. The latest 30 events included 8 skips. The 22 checks that ran also had a median of 143 s. We sampled `ci.yml` with `event=pull_request` on 21 December 2026 at 05:20 UTC. Event rank counts skips. Elapsed time runs from creation to update, including queues. Every job that ran used `ubuntu-latest`.

Three checks completed after #2536 merged, with a median of 114 s. [The 112 s run](https://github.com/vamseeachanta/worldenergydata/actions/runs/50727766021) tested `13f9cb9d` against `d47397c6` with all three changes. [The 132 s run](https://github.com/vamseeachanta/worldenergydata/actions/runs/50731041034) tested `c27cc18c` against `e0019283` without them. The checkout logs show that #2538 changed base while its head stayed at `96b1173c`. [The 114 s run](https://github.com/vamseeachanta/worldenergydata/actions/runs/50734107466) included all three merges and #2539’s separate change to aggregation. Of those three, the two runs containing the merges had a median of 113 s. The hosted median for this draft is **not established**.

`Test (PR gate)` finished last in all 30. The shared tests finished last among domains 18 times. Median time through discovery was 28 s. For the last domain, median wait after discovery was 7 s, installation 29 s and tests 33.5 s. The job logs show a median 15.21 s of installation spent compiling bytecode. Another 20 s elapsed after the last domain finished, including aggregation and the required result. These medians are independent. The CSV records the checkout commit, compiled file count and compilation time from the last domain’s job log. The run and job timestamps come from the GitHub Actions API.

[The #2536 run](https://github.com/vamseeachanta/worldenergydata/actions/runs/50721373761) took 123 s. Its checkout `36f49b38` has the same Git tree as `d47397c6`. The [CI tooling job](https://github.com/vamseeachanta/worldenergydata/actions/runs/50721373761/job/156514301453) spent 30 s on installation, including 15.10 s compiling bytecode, and 31 s on tests. The full selector audit took 9.47 s and duplicate-name collection took 4.05 s.

In the 112 s run, the [shared job](https://github.com/vamseeachanta/worldenergydata/actions/runs/50727766021/job/156534524749) finished last. It spent 26 s on installation, including 13.43 s compiling bytecode, and 23 s on tests. The deep-history merge fixture took 10.71 s.

#### Local replay

We replayed the last domain of each of these two runs twice with the original code and twice with the draft. The second pair reversed the order. Each pair used the same four CPUs, Python 3.12.16, uv 0.14.0, 267 frozen packages from a warm offline cache, fresh environments and separate empty bytecode caches. Jobs ran one at a time with the PR targets and flags, four workers, work stealing and JUnit output. Setup includes the explicit compilation step. Local wall times exclude checkout, queues, lint, secret scanning, result upload and aggregation.

| Last domain | Pair | Setup (s) | Pytest (s) | Total (s) |
|---|---|---:|---:|---:|
| CI tooling (`36f49b38`) | 1 | 138.34 → 5.13 | 62.52 → 72.57 | 200.86 → 77.70 |
| CI tooling (`36f49b38`) | 2 | 26.28 → 1.61 | 66.97 → 45.45 | 93.25 → 47.07 |
| Shared (`13f9cb9d`) | 1 | 30.80 → 1.82 | 70.37 → 32.73 | 101.17 → 34.55 |
| Shared (`13f9cb9d`) | 2 | 38.94 → 1.60 | 29.45 → 40.63 | 68.38 → 42.23 |

Median setup plus test time fell from 147.06 to 62.38 s for CI tooling and from 84.78 to 38.39 s for shared tests. Totals use unrounded times.

LNG terminals, the other domain on `13f9cb9d`, ran after the shared tests and passed all 499 cases (8.65 → 8.99 s and 7.65 → 8.26 s). Local disk contention varied. Compiling the same 30,352 files took 125 s and 30.27 s in the first two baselines. Some imports now take longer during pytest. The size of the hosted saving is not established.

PRs precompile 45 files in `metocean_stats` and `virocon`, where invalid escapes can fail collection under Python 3.12. Other imports compile on demand. Push and nightly compilation, warning filters, the frozen test extra and the four-worker limit stay unchanged. Duplicate-name collection still executes both files in the project's import mode. Isolating its subprocess from unrelated plugins and coverage cut that case to a fraction of a second (3.67 → 0.34 s and 4.05 → 0.54 s).

CI tooling went from 829 passes and no skips to 828 passes and one skip. Shared went from 1,273 passes and 23 skips to 1,272 passes and 25 skips. JUnit comparison found one new workflow test and three checks moved to nightly. The full selector audit and both Git merges with 55 extra commits per side passed under `WED_NIGHTLY=1`. PRs keep the small routing and allowlist checks and both merge scripts with depth-one clones.
