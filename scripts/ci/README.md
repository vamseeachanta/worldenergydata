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
