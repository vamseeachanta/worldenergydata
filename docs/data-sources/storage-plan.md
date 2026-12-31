# Where data lives, and how many copies (plan, 30 Dec 2026)

**Answer.** Code, small tables and source lists go in Git. Raw downloads stay on the data disk, with a second copy on the
backup disk in the same house, and that copy is checked by checksum. Data that cannot be downloaded again also gets a third
copy outside the house. That third copy is a proposal and needs the owner's approval, because it costs money.

## The rule

| What | Where it goes | Copies |
|---|---|---|
| Code, tests, configuration | This repository (public) | GitHub plus every clone |
| Small tables (under about 50 MB each): curated CSV and Parquet, lookup tables, manifests with SHA-256 | This repository, under `data/modules/<source>/` | GitHub plus every clone |
| Lists of sources: URLs, licences, refresh dates, record counts | This repository (`config/source_freshness_register.yml`, `data/source-refresh-acceptance-contract.json`, `data/catalog.yaml`) | GitHub plus every clone |
| Raw public downloads (ZIP, bulk files), and loaded tables over 50 MB | The data disk of the home server, outside Git, under one folder per source | Data disk, plus a second copy on the backup disk, checked by checksum |
| Our own results that cannot be made again cheaply (solver runs, wiki sources, archives) | The data disk, or the repository of the subject if small | Data disk, backup disk, and a third copy outside the house |
| Private, client and family data | Private repositories or the backup disk only. **Never** a public repository, a public page or a public dataset. | Same as above, under the client's terms |

Notes:
- A refresh run must write to the data folder named by `WORLDENERGYDATA_DATA_DIR`, never only inside a job's checkout.
  Job checkouts are deleted when the job ends. The 18 Dec 2026 refresh wrote its loaded tables inside a checkout, and only
  their record counts survive (see `source-state-2026-12-30.md`).
  Since 31 Dec 2026 the scheduler's `start` and `run-job` stop with a message when the variable is not set or names a
  folder inside a Git checkout. `config/scheduler/reload_data_disk.yml` writes each table to `modules/<source>/loaded`.
- Raw files never go into Git. The repository keeps the URL, the date and the SHA-256, so anyone can download them again.
- Users bring their own private data through the MCP. It is not stored here.

## Third copy, outside the house (proposal only)

Only data that cannot be downloaded again needs a third copy: our own results, archives and wiki sources, plus client and
family data where the terms allow it. On 30 Dec this came to roughly 0.35 TB of our own data, plus the client and family
sets. Public raw downloads do not need one, because the publisher is the third copy.

| Option | Cost | Notes |
|---|---|---|
| A second USB disk, kept at another address and swapped once a month | The one-off price of a 4 TB disk (not checked) | Cheapest over several years; it relies on a person doing the swap |
| Backblaze B2, encrypted on our machine before upload (`rclone crypt`) | $6.95 per TB per month, so about $2.50 a month for 0.35 TB | No minimum storage time, and egress is free up to 3 times the stored amount ([pricing](https://www.backblaze.com/cloud-storage/pricing)) |
| Amazon S3 Glacier Deep Archive | Storage and retrieval prices not confirmed (the price table did not load) | 180-day minimum storage time ([pricing](https://aws.amazon.com/s3/pricing/)); getting data back is slow and costs extra |

Recommendation: B2 with client-side encryption, for our own data first. Client and family data go there only after the
owner decides, set by set.

## How often the copy and the check run (proposal, not installed)

The script is `scripts/reusable/second_copy.py`. Its list of data sets is private and stays on the backup disk.
- `copy` runs at low priority (nice 19, ionice idle) and adds or updates files. It never deletes anything. It checks every
  set by checksum and writes one line per set to the record. It stops before the backup disk would fall below 500 GB free.
- `check` checks every recorded copy against its source by checksum and records the result. It exits non-zero if any file
  differs or is missing.

| Task (would be named desk-*) | When | Command |
|---|---|---|
| desk-second-copy | Sundays at 04:00, and after each weekly BSEE refresh | `second_copy.py copy --list <private list> --dest-root <backup>/datasets --record <backup>/dataset-second-copies.tsv --machine <host>` |
| desk-second-copy-check | First Sunday of each month, at 05:00 | `second_copy.py check --record <backup>/dataset-second-copies.tsv --machine <host>` |

A failed set shows on the data sources page of the ecosystem dashboard, through the single-copy count of the dataset audit.
