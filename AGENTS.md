---
purpose: Public energy data library and CLI — BSEE, EIA, SODIR, UKCS, cost, economics, safety
entry_points: [src/worldenergydata/cli/, packages/]
test_command: "bash scripts/ci/fast_check.sh"
depends_on: [assetutilities]
maturity: beta
---
# worldenergydata

## Objective

Public energy data (BSEE, EIA, NOAA, USGS) as clean tables the tools query, every value with its source and retrieval date.

- Serves: More useful MCP tools
- Measure: Datasets behind a live tool; days since refresh.
- Ecosystem objective: watch real-world work, help with the Deckhand MCP, reach people, do the work, offer paid support, and improve every cycle.
- Seamless rule: each repository states what it hands to the next layer and one measure. Work that moves neither this repository's measure nor an ecosystem objective's measure waits.

## This repository

Turn public energy data (BSEE, BOEM, EIA, SODIR, NSTA, state regulators, safety authorities) into
clean, cited datasets and checked calculations: production, wells, leases, costs, field economics, incidents.
It serves engineers, analysts and small operators who need sourced numbers without building the pipeline.
The work reaches them as MCP tools on aceengineer.com, published datasets, one-page reports and this library.
Every value carries its source and retrieval date; nothing is invented to fill a gap.

## How to pick work

1. Take the highest-priority open issue labelled `agent-ready` (`priority:high`, then medium, then low)
   that no open PR and no `pump/*` or `desk/*` branch references. Issues labelled `mcp-candidate` count too.
2. One issue per PR. Say `Closes #N` only when every acceptance item is met; otherwise `Refs #N`.
3. Write the test first; run `bash scripts/ci/fast_check.sh` (see How to test).
4. Never merge, never force-push, never close an owner-decision issue. Stop and comment on the issue
   if the work needs credentials, paid data, a new install or an owner decision.

Standing rules: the 10 rules in fleet-ops `harness/AGENTS.md`. This file adds only what is specific to this repo.

## How to test

Run `bash scripts/ci/fast_check.sh` before pushing: Black and isort on your changed files at the versions CI pins,
then `scripts/test_changed.sh` (the PR gate's own selection for your branch, `pytest -n auto`);
never run the whole suite in a job. Main and the nightly run cover the rest (`bash scripts/test_changed.sh --all` runs it locally).
Mark a test over 1 s `slow`, over 5 s `nightly_only`, and one that calls an outside host `network`.
Never skip or weaken a check to save time. A test already red on main goes in `scripts/ci/quarantine.txt`
with `# issue #N` for its fix (see `scripts/ci/check_quarantine.py`); the fix PR removes the line.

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
