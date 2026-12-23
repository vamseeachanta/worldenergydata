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
change it. If both comma and tab give both columns, the header is
ambiguous. An example is the TSV header `CASE_NUMBER⇥INCIDENT_DATE⇥RELATED,CASE_NUMBER,DATE`
(⇥ is a tab): tab gives `CASE_NUMBER` and `INCIDENT_DATE`, comma gives
`CASE_NUMBER` and `DATE`. The command refuses it (exit 2) and `MISLEImporter`
raises, unless the caller names the delimiter (`--delimiter tab`, or
`MISLEImporter(..., delimiter="\t")`). Before any output exists the whole file
is parsed with the importer's strict reader, and the command refuses (exit 2) a header with
neither column, a header that names a mapped column (for example
`CASE_NUMBER`) more than once, malformed quoting (such as an unclosed quote
that would swallow the next row, or a bare quote inside an unquoted field
such as `MC1001",2015-03-04`, which RFC 4180 excludes) and any row whose field count differs from
the header's. Properly quoted multi-line values are kept; blank records are
skipped and not counted as rows. A case number has one rule throughout:
spaces around it are not part of it, so ` MC1001 ` and `MC1001` are the same
case for alias agreement, duplicate detection and storage (stored as
`MC1001`). A row whose
aliases of one field disagree (for example `INCIDENT_DATE` and `DATE`) fails
the import, as does any unexpected parsing error; only a missing case number,
a missing date or an unparseable date is counted as skipped.

Each output is written in full, in binary mode, through the descriptor that
created it, to a file in a private (0700) staging directory beside the
destination; only then is it published under its name with an
operation that never replaces an existing file (`os.link`, or `os.rename` on
Windows). Nothing appears at either path until it is complete. A file that
already exists, or that another process creates at either path during the
run, is refused and left as it is (exit 2). If another process replaces a
staging file, that file is refused (exit 2) and is not written, published or
deleted. On POSIX both outputs keep the
temporary file's mode, at most 0600 (owner only; a umask can remove bits but
never adds any). On Windows that mode does not keep other users out: both
files inherit the output folder's access list (for example
`BUILTIN\Users:(I)(RX)`), and the command prints a note saying so. Before
handling a real receipt on Windows, write to a private output directory
whose access list grants only you (check it with `icacls <folder>`). An
existing summary path is detected before anything is written, so neither
output is created. Only when the summary path appears late, during the run,
has the database already been written in full; the message then says so.

The command makes no network call and never changes the input. It copies
the input once into a private snapshot and hashes it while copying. Every
1 MiB block is checked as it is copied: a NUL byte anywhere (RFC 4180 excludes
it from fields, and SQLite tools truncate text at it) or bytes that are not
UTF-8 anywhere are refused, and so is a ZIP local-header signature
(`PK\x03\x04`) at offset 0, the only place it is checked; these are refused (exit 2) before any output exists. The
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
