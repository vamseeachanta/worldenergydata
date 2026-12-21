# Linux runner routing

Every pull request uses GitHub-hosted Ubuntu, including same-repository changes, drafts, forks and events with missing head information.
The former `WED_PR_RUNNER` switch has no effect.
The reusable domain matrix uses the caller's event.
Only pushes and manual dispatches can select its self-hosted Linux labels.

## Work by runner

The counts below cover jobs declared in each workflow.
A job calling another workflow has no runner of its own.
Columns for Linux and x64 describe pool jobs on eligible events.
The last column counts jobs that always run on GitHub-hosted Ubuntu.

| Workflow | Pool events | Either Linux architecture | Linux x64 | Always hosted |
| --- | --- | ---: | ---: | ---: |
| `brand-guard.yml` | Push | 1 | 0 | 0 |
| `ci.yml` | Push, dispatch | 6 | 0 | 0 |
| `docs.yml` | Dispatch | 1 | 0 | 0 |
| `domain-matrix.yml` | Push via CI | 1 | 1 | 0 |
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
Other pool jobs request `self-hosted` and `Linux` so either architecture can take them.

The nightly coverage upload reads the full suite's Python 3.12 artifact on a hosted worker.
This keeps the Codecov token off the pool.
Issue updates, the weekly closure check and the job warming the hosted PR cache also stay hosted.
Both package-index uploads run on separate GitHub-hosted workers.

## Verification

Run the workflow checks in the Python 3.12 test environment.

```bash
python -m pytest --noconftest -o addopts= -q tests/ci/test_runner_routing.py \
  tests/workflows/test_ci_runner_routing.py tests/workflows/test_ci_triggers.py \
  tests/workflows/test_collection_evidence.py tests/workflows/test_closure_check_job.py
```

The tests check event selection, runner labels, coverage collection and publication boundaries.
Check the first scheduled run for actual queue time, package installation and artifact transfer.
