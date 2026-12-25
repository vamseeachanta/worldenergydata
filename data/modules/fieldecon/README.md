# FieldEcon well table

`enhanced/wells/well_data_enhanced.csv` was deleted on 20 December 2026 (#2342,
PRO-132). It was a copy of the old
[`bsee/current/wells/well_data.csv`](../bsee/README.md#what-is-wrong-with-current)
with a `DEV_SYSTEM` column, and had the same fault: 57,181 of 57,281 rows had no
well number. No package code read it.

The FieldEcon adapter works out `DEV_SYSTEM` from the water depth of the rebuilt
`bsee/current/wells/well_data.csv` (`WellDataAdapter.add_dev_system_classification`).
