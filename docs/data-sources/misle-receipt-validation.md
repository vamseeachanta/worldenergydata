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
  # add --delimiter comma|tab only if the command reports an ambiguous header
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

The header is the whole first CSV record, so a quoted newline inside a
heading stays in that heading. The delimiter (comma or tab) is the one that
splits it into a known case-number column and a known incident-date column;
`MISLEImporter` uses the same rule, so a comma inside a TSV value cannot
change it. If both comma and tab give both columns (for example the TSV
heading `RELATED,CASE_NUMBER,DATE`), the header is ambiguous: the command
refuses it (exit 2) and `MISLEImporter` raises, unless the caller names the
delimiter (`--delimiter tab`, or `MISLEImporter(..., delimiter="\t")`). Before any output exists the whole file is parsed with the
importer's strict reader, and the command refuses (exit 2) a header with
neither column, a header that names a mapped column (for example
`CASE_NUMBER`) more than once, malformed quoting (such as an unclosed quote
that would swallow the next row, or a bare quote inside an unquoted field
such as `MC1001",2015-03-04`, which RFC 4180 excludes) and any row whose field count differs from
the header's. Properly quoted multi-line values and blank lines are kept. A row whose
aliases of one field disagree (for example `INCIDENT_DATE` and `DATE`) fails
the import, as does any unexpected parsing error; only a missing case number,
a missing date or an unparseable date is counted as skipped.

Each output is written in full, in binary mode, to a private temporary file
beside it and closed; only then is it published under its name with an
operation that never replaces an existing file (`os.link`, or `os.rename` on
Windows). Nothing appears at either path until it is complete. A file that
already exists, or that another process creates at either path during the
run, is refused and left as it is (exit 2). On POSIX both outputs keep the
temporary file's mode, at most 0600 (owner only; a umask can remove bits but
never adds any). On Windows that mode does not keep other users out: both
files inherit the output folder's access list (for example
`BUILTIN\Users:(I)(RX)`), and the command prints a note saying so. Before
handling a real receipt on Windows, write to a private output directory
whose access list grants only you (check it with `icacls <folder>`). If only the summary is refused,
the database has already been written in full and the message says so.

The command makes no network call and never changes the input. It copies
the input once into a private snapshot and hashes it while copying. Every
1 MiB block is checked as it is copied: a NUL byte anywhere (RFC 4180 excludes
it from fields, and SQLite tools truncate text at it), a ZIP signature or
bytes that are not UTF-8 are refused (exit 2) before any output exists. The
checks, the row count, the delimiter, the import and the reported SHA-256 all
come from that snapshot. If the file on disk no longer matches it at the end,
the receipt fails with "input changed during validation". It reads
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
