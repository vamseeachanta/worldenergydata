# USCG MISLE receipt validation (#153)

`scripts/marine_safety/validate_misle_receipt.py` checks a received MISLE CSV
extract offline before anyone relies on it. It imports the file into a new
SQLite database with `MISLEImporter`, reads the stored incidents back and
writes a JSON summary.

```bash
python scripts/marine_safety/validate_misle_receipt.py \
  --input misle_extract.csv \
  --source "USCG MISLE extract, received 2027-01-05 from <publication URL>" \
  --database "$WORK/misle.db" --summary "$WORK/misle_summary.json" \
  --expected-rows 123456   # only when the publisher states the count
```

The summary records the input SHA-256, the declared source, input rows, the
accepted case numbers, duplicate and skipped counts, and the first and last
incident date. Coverage is `unknown` unless `--expected-rows` is given; no
count is assumed. Exit status: 0 pass, 1 readback or count mismatch (summary
still written with `"status": "fail"`), 2 refused input or destination.

The command makes no network call, never overwrites a file and never changes
the input. It reads CSV/TSV text only: an Access (`.mdb`/`.accdb`) or Excel
receipt must be exported to CSV first.

## Evidence a real receipt needs

Before a real extract is imported into a shared database, record: the
publication and URL, the retrieval date, the reuse terms, the SHA-256 from the
summary, the format, the coverage the publisher states, and the readback
counts. Raw records are not committed to this repository until a
redistribution and privacy check is done.

The synthetic example in `tests/unit/marine_safety/test_misle_receipt.py`
shows the expected result for five rows: two accepted case numbers, one
duplicate, one row without a case number and one with an unparseable date.
