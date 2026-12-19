# UNVERIFIED subsea component rows: not for use

These rows were moved out of `../curated/` on 19 December 2026 (issue #2343).
None has a checkable source: the `DATA_SOURCE` column names a catalogue,
product guide or standard table without an address, page or retrieval date.
Each row's `UNVERIFIED_REASON` says what was and was not checked.

No loader in this repository reads this folder by default, and no code should.
Rows whose values cannot be true were removed, not moved; see `../README.md`.
