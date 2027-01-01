# Where data lives

**Answer.** Code, small tables and source lists go in Git. Raw downloads and large loaded tables stay outside Git, in the
data folder named by `WORLDENERGYDATA_DATA_DIR`. A second copy of that folder, checked by checksum, can be made with
`scripts/reusable/second_copy.py`.

## The rule

| What | Where it goes |
|---|---|
| Code, tests, configuration | This repository |
| Small tables (under about 50 MB each): curated CSV and Parquet, lookup tables, manifests with SHA-256 | This repository, under `data/modules/<source>/` |
| Lists of sources: URLs, licences, refresh dates, record counts | This repository (`config/source_freshness_register.yml`, `data/source-refresh-acceptance-contract.json`, `data/catalog.yaml`) |
| Raw public downloads (ZIP, bulk files), and loaded tables over 50 MB | The data folder named by `WORLDENERGYDATA_DATA_DIR`, outside Git, one folder per source |
| Private data | Never this repository. Users bring their own data through the MCP. |

## Scheduler destinations

For a live `start` or `run-job`, the scheduler CLI requires an absolute `WORLDENERGYDATA_DATA_DIR` outside
Git checkouts. Unset, blank, relative, tilde-prefixed or whitespace-padded values stop the command with exit 2.
Dry runs only list the schedule.

The scheduler relocates relative `data/...` outputs under this directory. The CLI checks enabled
destinations before starting. At execution the scheduler checks the resolved data root and
job directory again, including all their ancestors. Redirecting either path into a checkout
stops the relocated job. Absolute outputs keep their
configured locations. Other relative paths resolve from the checkout containing the configuration.
The monthly cost job keeps `data/modules/cost` in that checkout. Spain's `refresh_fixture: true`
also updates the tracked fixture in the Spain package. Check those paths before removing a checkout.

The service template uses `/var/lib/worldenergydata`. Set the service user, group and checkout paths,
then create that folder and the checkout's `logs` directory with the ownership shown in
`systemd/worldenergydata-scheduler.service`. The unit permits writes there, in the checkout's `data`
directory and in the Spain fixture directory.

## Reload and inventory

Use `config/scheduler/reload_data_disk.yml` for full reloads into `modules/<source>/loaded`.
In the project environment, run `python scripts/audit/source_state.py --data-dir "$WORLDENERGYDATA_DATA_DIR"`
with an existing directory. The audit requires a successful manifest from the expected job with
a valid timestamp and no reported error. It measures the completed `runs/` snapshot with the
same manifest, since a failed retry may have overwritten some live tables. The reported folder
identifies that snapshot. Each designated table must have rows. The audit checks coverage
against the shipped reload jobs. It cannot establish that a publisher returned every available observation.

- BSEE needs all five catalog datasets. The adapter records counts only for entries matching the
  shipped dataset identity, URL, archive member patterns and output filename.
- EIA needs both weekly feeds. Before appending, the job compares each previously recorded
  JSONL feed with the start of its live file, byte for byte. Missing, shortened or altered
  history stops the refresh before it advances the feed cursor. Restore the affected feed
  from the last completed snapshot before retrying. The audit compares each cumulative
  Parquet row count with the saved table and its JSONL input. A run with zero new records
  can still qualify. A conversion error fails the job before publication.
- UKCS refreshes one production year per run. Trials use a separate download cache. Unrestricted
  runs always fetch fresh data, bypassing older caches. An empty reply or a row outside
  the requested year fails the job, leaving the last successful snapshot in place. This
  includes a new calendar year with no production yet. The audit checks the current monthly
  table against the manifest. Each counted table must have the year in its filename on every
  row and carry its unrestricted filename and row count in Parquet metadata.
- Sodir needs blocks, wellbores and fields. Both Sodir and UKCS must explicitly record
  `row_limit_applied: false`. A trial or a legacy manifest without coverage evidence cannot qualify.
- Open-Meteo needs both GOM and NCS forecast tables from the current run. Locations that
  resolve to the same output filename fail before the first fetch.

The manifest's `table_rows` lists the tables completed by BSEE, EIA, UKCS or Open-Meteo in that run.
`records_updated` counts new EIA records or the requested UKCS year's records. For the other
jobs the positive update count must match the sum of the designated tables.

A repository table needs at least one populated record. The audit skips headers and blank records in CSV files,
including ZIP members. Quoted fields spanning multiple lines belong to one record.
An unreadable ZIP, malformed CSV or invalid Parquet table disqualifies that measurement.
The inventory continues with the remaining sources.

For offshore safety, both `raw/bsee/IncInvRawData` and `raw/bsee/INCSRawData` must contain
populated tab-delimited TXT tables. The audit reads both saved ZIPs, verifies each member
against its extracted bytes and rejects duplicate flattened names and extra TXT tables.
Both ZIPs and all their extracted members must have modification times between the
manifest's `start_time` and `last_success_ts`.
The freshness register reads the resulting `source-state.json`. The external figures in the
31 Dec snapshot remain unverified under these checks.

The storage goal for each raw download is to retain its URL, retrieval date and SHA-256 in Git.
The four state folders have no tracked files under `data/modules`. The register identifies Texas as fetched
at run time and records no repository business date for Oklahoma, Kansas or Colorado.

## Second copy

`scripts/reusable/second_copy.py` takes a tab-separated list of data sets (name, source folder or file) that each user keeps
outside this repository. Each row must contain exactly two fields, a unique set name and a nonblank source path.
Before any transfer, the script rejects an empty list, a blank destination root (including
`--dest-root=`), a single-file symlink or a source directory containing no regular file with
exit 2. Zero-byte regular files count. List actual files and directories. Links inside a
source tree, including broken links and links to directories, fail preflight.
It also exits 2 if any resolved destination equals, contains or lies within any source or another
destination. Both commands require a separate record outside the sources and copies.
The list must be a separate file outside every destination. The script checks both its
given path and resolved location and refuses multiple hard links to the list or record.
Even a filtered check protects all sets recorded for the selected machine. Copy preflight
compares source file identities with the entire destination tree. A shared file fails
even under a different name or in a different subdirectory. Copy repeats this check after transfer.

- `copy` uses rsync at low priority on POSIX. It adds and updates files and leaves extra files in place.
  It records resolved absolute paths and the checksum comparison result. Before each transfer it measures
  free space at the resolved set destination, using the nearest existing parent for a new directory.
  It stops with exit 3 if subtracting the set size leaves less than `--min-free-gb` (default 500 GB).
- `check` compares the latest recorded destinations with their sources by checksum. It exits 1 on differences
  or missing files, when a copy shares a file with its source, when a source directory has
  no regular files or when a source file or an entry inside the source tree is a symlink.
  It exits 2 for a missing record, no matching sets, an unknown requested name or a selected record
  with relative paths. Rerun `copy` from the original working directory to replace a relative record.
  Each `--only` must name at least one set. Scheduling is up to the operator.

```
python -I scripts/reusable/second_copy.py copy  --list L.tsv --dest-root D --record R.tsv --machine M
python -I scripts/reusable/second_copy.py check --record R.tsv --machine M
```

## Continual improvement

Track which downloads still lack a retrieval date or checksum and test restores from recorded copies.
