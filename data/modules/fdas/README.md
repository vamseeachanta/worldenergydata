# FDAS well table

**Do not use `enhanced/wells/well_data_enhanced.csv`.** It is a copy of
[`bsee/current/wells/well_data.csv`](../bsee/README.md#what-is-wrong-with-current)
with one extra column, `DEV_SYSTEM`, and has the same fault: 57,181 of 57,281 rows
have no well number. `DEV_SYSTEM` is `unknown` in those rows because it is worked
out from the missing water depth.

No package code reads it. `scripts/fdas/fdas_enhance_bsee_data.py` writes it.
