---
purpose: Public energy data library and CLI — BSEE, EIA, SODIR, UKCS, cost, economics, safety
entry_points: [src/worldenergydata/cli/, packages/]
test_command: "PYTHONPATH='src:../assetutilities/src' uv run python -m pytest --noconftest"
depends_on: [assetutilities]
maturity: beta
---
# worldenergydata

Standing rules: the 10 rules in fleet-ops `harness/AGENTS.md`. This file adds only what is specific to this repo.

## Layout

| Path | What it holds |
|---|---|
| `packages/worldenergydata-<domain>/` | One installable package per data domain (bsee, eia, sodir, ukcs, cost, ...) |
| `src/worldenergydata/` | Shared code, the CLI (`cli/`) and cross-domain analysis |
| `tests/unit/<module>/` | Unit tests; the PR gate maps changed modules to these folders |
| `config/`, `data/`, `scripts/` | Source configs, tracked data, ingest and build scripts |
| `docs/` | Data-source notes, module docs and reports |

BSEE binary data (about 300 MB) is not in git. Run `uv run scripts/refresh_bsee_all.py` after a clone.

## PR check

Python 3.12. A PR runs lint, the secret scan and the tests of the touched modules (2 to 3 minutes).
Run the same selection locally before pushing:

```bash
git diff --name-only origin/main...HEAD | python3 scripts/ci/select_test_targets.py --files-from -
WED_FAST_GATE=1 uv run pytest --no-cov -p no:cacheprovider <xdist_targets printed above>
```

The full suite runs every night on main (`.github/workflows/main-full-run.yml`).
A slow test moves to the nightly run; never skip or weaken a check to save time.
Mark a test over 5 s `nightly_only` and a test that calls an outside host `network`
(or stub the call); the PR run skips both and stops any test after 60 s.

## Repo rules

- This repo is public. Keep client names, hostnames and private paths out of code, data and docs.
  `.legal-deny-list.yaml` and the gitleaks config enforce part of this; do not weaken them.
- New top-level paths must be listed in `config/repo_structure.yml` (checked by `scripts/maintenance/verify_repo_structure.py`).
