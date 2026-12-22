# wed2578: second-review CHANGES addressed

All three review items are done. They are in commit 6c4b897b on `desk/wedissues2-feed-3`, which already contained main, so no merge was needed. The PR body is updated and the PR is still a draft. Nothing was deleted. summary.md is not committed.

1. **Before/after table in the PR body: done.** The table is in the PR body. It covers:
   - the Nangang seed and review fields, including source_name and the name, capacity and status agreement fields
   - change_mtpa, which stays "not established" because the old capacity was blank, so the change is unknown rather than +5
   - the access date, 2026-12-20 → 2026-12-22, on both files
   - the manifest, the scorecard JSON and Markdown catalog and freshness status (full → sample), and JSON in_scheduler (true → false)

   The counts come from the full head seed:
   - 221 of 227 rows verified and 6 unverified (main had 220 and 7).
   - 10 verified rows have no source_locator, all of them cost-table rows. The body lists their IDs.
   - With the one unverified row (shenzhen_yingde), 11 rows in all have no locator.
   - The other 6 unverified rows changed only in their notes.

   The body also notes that the 111-line summary.md was replaced by an 11-line desk report.
2. **GTA Phase 2 note: done.** In both CSVs the 2.5–3.0 MTPA gravity-based concept is now dated to the 2023 Kosmos Q1 10-Q and the 2023 bp release. The note says these do not establish the design or any sanction as of 2026-12-22. It also says the recheck, including the Kosmos Q3 2026 10-Q, found no confirming floating rating and no Phase 2 decision. That last point repeats the reviewer's finding; I did not open the Q3 filing myself. The row is still unverified, and a test pins the wording.
3. **Tests and claims: done.**
   - **Sinopec:** the test now checks capacity 10.8, and that capacity_mtpa is a verified field, as well as the operator.
   - **Python 3.10:** `test_packaging.py` now uses `tomli` when `tomllib` is missing, the same way other tests in the repo do. I did not run it under 3.10.
   - **Static read check:** it now scans nested modules too. Besides the two document names, it looks for the ways a module could find files beside its own code (`__file__`, `importlib.resources`, `pkgutil`, `pkg_resources`).
   - **Runtime read check (new test):** it imports every module and records every file opened, and fails if anything under `docs/` is read. When I added a real read of the pack to loader.py, both checks failed; loader.py is restored.
   - **Pack wording:** sections 10 and 17 now claim only what these tests show and say that loader calls are not run.

Tests: tests/unit/baker_hughes, lng_terminals and audit: 1,653 passed, 1 skipped. I ran only these selected suites, not the full suite.
