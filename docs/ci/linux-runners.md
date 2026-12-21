# Linux runner routing

Every pull request uses GitHub-hosted Ubuntu, including same-repository changes, drafts, forks and events with missing head information.
The former `WED_PR_RUNNER` switch has no effect.
The reusable domain matrix uses the caller's event.
Only pushes and manual dispatches can select its self-hosted Linux labels.

## Revision history

| Revision | Date | Change and reason |
| --- | --- | --- |
| 1 | 2026-11-04 | Align routing and tests with the mixed policy; retain x64 where frozen dependencies block ARM64. |
| 2 | 2026-11-12 | Document the full-name guard, all local selectors and the package-index publishing exception. |
| 3 | 2026-11-13 | Admit either Linux architecture for four lightweight PR-validation jobs and domain discovery; retain x64 for domain tests and aggregation. |
| 4 | 2026-11-22 | Route same-repository pull requests to GitHub-hosted runners by default, behind the `WED_PR_RUNNER` repository variable. |
| 5 | 2026-12-21 | Isolate domain tests on pushes to `main` from concurrent work on shared disks. |
| 6 | 2026-12-21 | Keep every PR hosted and route nightly tests on main to the Linux pool. |

## Work by runner

The counts below cover jobs declared in each workflow.
A job calling another workflow has no runner of its own.
Columns for Linux and x64 describe pool jobs on eligible events.
The last column counts jobs that always run on GitHub-hosted Ubuntu.

## Domain tests after a merge

On a push to `main`, each `test-domain` job uses a separate GitHub-hosted
`ubuntu-latest` x64 runner. Discovery and the final gate stay on the Linux
pool. The same domain tests on `develop` pushes stay on self-hosted x64.

On 21 December, post-merge jobs reached the 60-second timeout while
[importing plotting and scientific libraries](https://github.com/vamseeachanta/worldenergydata/actions/runs/50729595432/job/156540496581)
and [reading Python files for the selector](https://github.com/vamseeachanta/worldenergydata/actions/runs/50744442848/job/156587102294).
All five tests passed in under two seconds each in the
[nightly run](https://github.com/vamseeachanta/worldenergydata/actions/runs/50745005245).
They stay in the fast gate with the same timeout.

| Workflow | Pool events | Either Linux architecture | Linux x64 | Always hosted |
| --- | --- | ---: | ---: | ---: |
| `brand-guard.yml` | Push | 1 | 0 | 0 |
| `ci.yml` | Push, dispatch | 6 | 0 | 0 |
| `docs.yml` | Dispatch | 1 | 0 | 0 |
| `domain-matrix.yml` | Push or manual CI dispatch (x64 pool except on pushes to main) | 1 | 2 | 0 |
| `main-full-run.yml` | Schedule or dispatch on main | 4 | 5 | 4 |
| `pages.yml` | Push, dispatch | 0 | 2 | 0 |
| `pr-validation.yml` | None | 0 | 0 | 4 |
| `release.yml` | Tag push, dispatch | 0 | 4 | 2 |
| `wheel-ownership.yml` | Dispatch | 1 | 0 | 0 |

## Dependencies and credentials

The nightly suite runs at 06:23 UTC. A manual full run on another branch stays hosted.
The five jobs using `uv sync --frozen --all-extras` need x64 for the locked CAD dependencies.
These are the full suite, F821 inventory, type check, dependency audit and performance benchmark.
Domain tests also retain x64.
Discovery and the single summary in `Test (PR gate)` can run on either architecture.
The summary checks discovery, the domain matrix, its size and the workflow result.
On PRs it also checks that both early workers selected the same domains as discovery.
The `early` and `test-domain` jobs share the x64 selector. Only `test-domain` runs on pushes.
Other pool jobs request `self-hosted` and `Linux` so either architecture can take them.

The nightly coverage upload reads the full suite's Python 3.12 artifact on a hosted worker.
This keeps the Codecov token off the pool.
Issue updates, the weekly closure check and the job warming the hosted PR cache also stay hosted.
Both package-index uploads run on separate GitHub-hosted workers.

### Publishing exception

The `release.yml` jobs `publish-testpypi` and `publish-pypi` use
`ubuntu-latest` on trusted events. These package-index uploads stay on ephemeral
GitHub-hosted runners to keep publishing tokens and OIDC uploads off persistent
self-hosted runners. The current upload steps use tokens. The release workflow
accepts tag pushes and manual dispatches; the publishing job conditions remain
in force. Other release jobs retain self-hosted Linux x64 routing. No release
concurrency group is defined, preserving independent release runs without a
shared pending-run queue.

## Dependency boundary

`uv.lock` pins `nlopt==2.10.0` without a Linux aarch64 wheel or source archive.
The CAD extra selects it through CadQuery on Python 3.11 and newer. The five
frozen `--all-extras` jobs in `main-full-run.yml` therefore retain x64: `full-suite`, `f821-inventory`,
`type-check`, `dependency-audit` and `performance-benchmark`. No dependency or
lockfile change is included. A separately validated dependency update is required
before opening those jobs to ARM64. Other existing x64 selectors are retained
as shown above; this change does not broaden their architecture support.

The workflow step audit found no pinned x86 downloads, architecture-specific
artifact names, apt installs, X64 cache keys or setup action architecture inputs.
ARM64 execution still requires validation of the Python 3.10 Cartopy source
build, the CadQuery OCP glibc requirement of 2.31 or newer, and external tools
used by source-only dependencies. Static inspection does not establish successful
installation or execution.

## Verification

Run the workflow checks in the Python 3.12 test environment.

```bash
python -m pytest --noconftest -o addopts= -q tests/ci/test_runner_routing.py \
  tests/workflows/test_ci_runner_routing.py tests/workflows/test_ci_triggers.py \
  tests/workflows/test_collection_evidence.py tests/workflows/test_closure_check_job.py
```

The tests check event selection, runner labels, coverage collection and publication boundaries.
Check the first scheduled run for actual queue time, package installation and artifact transfer.
