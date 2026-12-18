---
purpose: Global energy market data aggregation and analysis — BSEE, EIA, drilling, economics
entry_points: [src/worldenergydata/bsee/, src/worldenergydata/eia/, src/worldenergydata/cli/]
test_command: "PYTHONPATH='src:../assetutilities/src' uv run python -m pytest --noconftest"
depends_on: [assetutilities]
maturity: beta
---
# worldenergydata

Contract: ../workspace-hub/AGENTS.md | Source: src/worldenergydata/
Key modules: bsee/, eia/, drilling/, economics/, analysis/, cli/
Note: BSEE binary data (~300 MB) not in git — run scripts/refresh_bsee_all.py after clone
CI: Python 3.12 only. Pull request checks finish in 2 to 3 minutes: the tests of the touched modules plus a smoke check. The full suite runs every night on main (`main-full-run.yml`). A slow test goes to the nightly run; never skip or weaken a check to save time.
