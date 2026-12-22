# CI pilot: remove checks that catch nothing (22 Dec 2026, batch c146)

Builds on #2596 (PR checks toward 45 s). Every change below is a measured pilot:
it stays if the measures improve against the baseline, and is reverted if they do not.

## Baseline: 20 to 22 Dec 2026, 58.6 h

| Measure | Value |
|---|---|
| Pull requests | 197 |
| PRs renamed after opening | 45 (23 %) |
| `Validate PR Title` failed runs | 37, on 26 PRs; it caught nothing (advisory, and no tool reads the type prefix: the release changelog lists commit subjects as they are) |
| PR CI failures | 41 |
| of which Black or isort formatting | 16 (39 %); `scripts/ci/fast_check.sh` did not run either |
| of which tests already red on main | 17 (41 %): one pin test 12 runs on 4 PRs until #2586; a hull-inventory digest 5 runs on 3 PRs |
| of which other causes | 8 |

## What changed

1. **Validate PR Title removed** (`pr-validation.yml`). Check Sensitive Files (required, with the
   large-file warning that was Check File Sizes) and Lint Changed Knowledge Packs stay.
2. **A title or body edit runs no CI.** CI and PR Validation no longer subscribe to `edited`.
   GitHub reports a base-branch change only as an `edited` event and cannot filter it by field,
   so `pr-retarget.yml` subscribes instead: when the base changed (or an edit GitHub does not
   describe) it calls both workflows in full; for a title or body edit its jobs are skipped and
   use no runner. Its checks are named `Retarget CI / …` and `Retarget validation / …`, so a
   skipped one can never stand in for a failed required check (the problem #2551 fixed by
   running everything on every edit). Trade-off: after a retarget the required checks still
   show the last push's result; the retarget results appear beside them.
3. **`scripts/ci/fast_check.sh` runs Black and isort** on the changed files, at the versions
   CI reads from `uv.lock` and with CI's own file selection (`select_lint_targets.py`), then
   `scripts/test_changed.sh`. `--format-only` stops after formatting. AGENTS.md now names it
   as the pre-push command.
4. **Quarantine for tests red on main**, the existing `scripts/ci/quarantine.txt` flow, now
   documented, tested and enforced:
   - a test failing on main is listed with `# issue #N`, the issue of its fix
     (`scripts/ci/check_quarantine.py` rejects an entry without one, or one whose file is gone);
   - pull requests skip it: the PR gate (`domain-matrix.yml`) and `test_changed.sh` pass it as
     `--deselect`;
   - the nightly Main full run still runs it, as `xfail(strict=False)` (`tests/conftest.py`), so a
     fix shows as XPASS;
   - the fix PR removes the line and closes the issue; if a line outlives its closed issue, the
     nightly's `check_quarantine.py --closed` step fails and names it.

Tests: `tests/workflows/test_metadata_edits.py`, `tests/workflows/test_ci_triggers.py`,
`tests/ci/test_fast_check.py`, `tests/ci/test_quarantine_flow.py`.

## How the pilot is judged

Measure again over a comparable window (about 60 h, or 200 PRs) from the merge:

- **PR CI failures per day, by cause**: formatting, test already red on main, PR title, other.
  Expected: formatting and red-on-main failures fall towards zero; PR title failures are zero.
- **PR renames** (count and share of PRs) and the **CI runs they start**: expected zero runs
  with runner time per rename.
- Guard: no required check is reported green on a head whose last code run failed.

Revert a change whose cause does not fall, or that lets a red head merge.
