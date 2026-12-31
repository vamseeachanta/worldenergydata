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

Notes:
- A refresh writes its tables below the data folder named by `WORLDENERGYDATA_DATA_DIR`, not inside a Git checkout,
  with two exceptions that update files kept in Git: `cost_reference_refresh` writes `data/modules/cost` in the
  checkout that holds the scheduler config, and `spain_cores_refresh` with `refresh_fixture: true` (as shipped) writes
  its fixture into the Spain package folder. A checkout can be deleted, and the tables written inside it are lost with it. The 18 Dec 2026 refresh wrote its loaded tables inside a
  checkout, and only their record counts survive (see `source-state-2026-12-30.md`).
- The scheduler's `start` and `run-job` stop with exit code 2 when the variable is not set, is a relative path, starts
  with `~`, has leading or trailing whitespace, or names a folder inside a Git checkout. A running scheduler therefore
  needs the variable set to an absolute path; `systemd/worldenergydata-scheduler.service` sets it and lets the service
  write there.
  `config/scheduler/reload_data_disk.yml` writes each table to `modules/<source>/loaded` under that folder.
- Raw files never go into Git. The intended rule is that the repository keeps the URL, the date and the SHA-256 of each
  raw file, so anyone can download it again. Not every source meets it yet: for Texas, Oklahoma, Kansas and Colorado the
  repository tracks no file under `data/modules`, and the freshness register lists them as fetched at run time.

## Second copy

`scripts/reusable/second_copy.py` takes a tab-separated list of data sets (name, source folder) that each user keeps
outside this repository.
- `copy` runs at low priority (nice 19, ionice idle; POSIX only) and adds or updates files. It never deletes anything. It
  checks every set by checksum and writes one line per set to the record file. It stops before the destination disk would
  fall below 500 GB free (the default of `--min-free-gb`).
- `check` checks every recorded copy against its source by checksum and records the result. It exits non-zero if any file
  differs or is missing, and also when it checked nothing: no record file, no set recorded for the machine, or an
  `--only` name with no record. A list line with an empty source or without a tab is refused.

```
python -I scripts/reusable/second_copy.py copy  --list L.tsv --dest-root D --record R.tsv --machine M
python -I scripts/reusable/second_copy.py check --record R.tsv --machine M
```
