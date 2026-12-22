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

The summary records the input SHA-256, the declared source, the delimiter,
input rows, the case numbers read back from the written file, the duplicate
case numbers, duplicate and skipped counts, and the first and last incident
date. Coverage is `unknown` unless `--expected-rows` is given; no count is
assumed.

The command passes (exit 0) only when the importer reports no errors, every
row is accounted for as imported, duplicate, skipped or error, and the case
number and date pairs read back from the written database file equal the
pairs the importer accepted, captured before they were inserted. Otherwise it
exits 1 and the summary still records `"status": "fail"` and the problems.
Exit 2 means the input or a destination was refused.

The delimiter (comma or tab) is the one that splits the header into a known
case-number column and a known incident-date column; `MISLEImporter` uses the
same rule, so a comma inside a TSV value cannot change it. A file whose header
has neither is refused before any output exists.

Both outputs are reserved with an exclusive create before the import and are
written only through those reservations. A file that already exists, or that
another process creates, replaces or writes at either path during the run, is
refused and left as it is.

The command makes no network call and never changes the input. It reads
CSV/TSV text only: an Access (`.mdb`/`.accdb`) or Excel receipt must be
exported to CSV first.

## Evidence a real receipt needs

Before a real extract is imported into a shared database, record: the
publication and URL, the retrieval date, the reuse terms, the SHA-256 from the
summary, the format, the coverage the publisher states, and the readback
counts. Raw records are not committed to this repository until a
redistribution and privacy check is done.

The synthetic example in `tests/unit/marine_safety/test_misle_receipt.py`
shows the expected result for five rows: two accepted case numbers, one
duplicate, one row without a case number and one with an unparseable date
(2 + 1 + 2 = 5), and two vessels: a rejected duplicate creates none.
