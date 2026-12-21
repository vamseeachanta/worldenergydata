---
purpose: Public energy data library and CLI — BSEE, EIA, SODIR, UKCS, cost, economics, safety
entry_points: [src/worldenergydata/cli/, packages/]
test_command: "bash scripts/ci/fast_check.sh"
depends_on: [assetutilities]
maturity: beta
---
# worldenergydata

## Objective

Turn public energy data (BSEE, BOEM, EIA, SODIR, NSTA, state regulators, safety authorities) into
clean, cited datasets and checked calculations: production, wells, leases, costs, field economics, incidents.
It serves engineers, analysts and small operators who need sourced numbers without building the pipeline.
The work reaches them as MCP tools on aceengineer.com, published datasets, one-page reports and this library.
Every value carries its source and retrieval date; nothing is invented to fill a gap.

## How to pick work

1. Take the highest-priority open issue labelled `agent-ready` (`priority:high`, then medium, then low)
   that no open PR and no `pump/*` or `desk/*` branch references. Issues labelled `mcp-candidate` count too.
2. One issue per PR. Say `Closes #N` only when every acceptance item is met; otherwise `Refs #N`.
3. Write the test first; run the tests of the modules you touch (the fast check below).
4. Never merge, never force-push, never close an owner-decision issue. Stop and comment on the issue
   if the work needs credentials, paid data, a new install or an owner decision.

Standing rules: the 10 rules in fleet-ops `harness/AGENTS.md`. This file adds only what is specific to this repo.

## Fast check (run before every PR)

```bash
bash scripts/ci/fast_check.sh
```

It runs the tests the PR gate selects for your changed files (the selector in pull-request mode), with the
CI markers, 60 s timeout and quarantine (Python 3.12). It takes 1 to 3 minutes and stops if the base ref is missing.
The full suite runs every night on main (`.github/workflows/main-full-run.yml`, `WED_NIGHTLY=1`).
A plain `uv run pytest -n 4` (the full default run) leaves out tests marked `slow`, `nightly_only` and `network`
and should finish within two minutes. Mark a test over 1 s `slow`, a test over 5 s `nightly_only` and a test
that calls an outside host `network` (or stub the call).
Never skip or weaken a check to save time.

## Layout

| Path | What it holds |
|---|---|
| `packages/worldenergydata-<domain>/` | One installable package per data domain (bsee, eia, sodir, ukcs, cost, ...) |
| `src/worldenergydata/` | Shared code, the CLI (`cli/`) and cross-domain analysis |
| `tests/unit/<module>/` | Unit tests; the PR gate maps changed modules to these folders |
| `config/`, `data/`, `scripts/` | Source configs, tracked data, ingest and build scripts |
| `docs/` | Data-source notes, module docs and reports |

BSEE binary data (about 300 MB) is not in git. Run `uv run scripts/refresh_bsee_all.py` after a clone.
Tests must not need it: use the small fixtures under `tests/`.

## Repo rules

- This repo is public. Keep client names, hostnames and private paths out of code, data and docs.
  `.legal-deny-list.yaml` and the gitleaks config enforce part of this; do not weaken them.
- Record the source address, licence and retrieval date of every dataset you add.
- Definitions: use the definition the source publishes first, with its address and retrieval date; then add our
  interpretation, marked as inference. Keep each definition in one place that the code imports. Mark each value
  published, inferred or unknown, and footnote every inferred or unknown value wherever it is published.
- New top-level paths must be listed in `config/repo_structure.yml` (checked by `scripts/maintenance/verify_repo_structure.py`).
