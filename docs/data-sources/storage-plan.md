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

The scheduler relocates relative `data/...` outputs under this directory. Absolute outputs keep their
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
with an existing directory. The audit uses a successful manifest with a valid timestamp, no reported error
and a positive integer update count equal to the total across nonempty live tables. A repository table
counts only when it holds at least one row. Incremental updates
can fall short of this test. The offshore-safety job counts the TXT files it verifies under `raw/bsee`.
The freshness register reads the resulting `source-state.json`.

The storage goal for each raw download is to retain its URL, retrieval date and SHA-256 in Git.
The four state folders have no tracked files under `data/modules`. The register identifies Texas as fetched
at run time and records no repository business date for Oklahoma, Kansas or Colorado.

## Second copy

`scripts/reusable/second_copy.py` takes a tab-separated list of data sets (name, source folder) that each user keeps
outside this repository. Each row must contain exactly two fields, a unique set name and a nonblank source path.
The script validates the list before copying. It exits 2 without copying when the list holds no set, or when
a set's copy (`D/<name>`) would be its source, lie inside it or contain it, with links resolved.

- `copy` uses rsync at low priority on POSIX. It adds and updates files and leaves extra files in place.
  It compares each copy by checksum and records the result. Before copying each set it checks the estimated
  remaining space against `--min-free-gb` (default 500 GB). For a destination not yet created it measures
  the nearest existing parent directory.
- `check` compares the latest recorded destinations with their sources by checksum. It exits 1 on differences
  or missing files, and when a recorded copy is its source. It exits 2 for a missing record, no matching sets or an unknown requested name.
  Each `--only` must name at least one set. Scheduling is up to the operator.

```
python -I scripts/reusable/second_copy.py copy  --list L.tsv --dest-root D --record R.tsv --machine M
python -I scripts/reusable/second_copy.py check --record R.tsv --machine M
```

## Continual improvement

Track which downloads still lack a retrieval date or checksum and test restores from recorded copies.
