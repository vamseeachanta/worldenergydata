# BSEE cache check

Use `bsee refresh --verify FILE` to compare the local BOEM/BSEE binaries with trusted
SHA-256 digests. Verification reads the selected files without downloading, repairing
or unpickling them. Use the same registry selection that produced the digest file.

```bash
uv run worldenergydata bsee refresh --verify baseline.json
uv run scripts/refresh_bsee_all.py --dir war --verify war-refresh.json
```

For a different cache root or an inventory without trusted digests, use the
standalone auditor.

```bash
uv run python scripts/bsee/audit_registry_cache.py --cache-root data/modules/bsee/bin
uv run python scripts/bsee/audit_registry_cache.py --cache-root DIR --digests digests.json --dir war
```

The result is JSON on standard output, with one entry per registered file and paths
relative to the cache root. The selection comes from `url_registry.py` on each run.

| State | Meaning |
| --- | --- |
| `MATCH` | The bytes equal the trusted digest |
| `MISMATCH` | The bytes differ from the trusted digest |
| `UNVERIFIED` | The file has content, but no trusted digest was given |
| `MISSING`, `EMPTY` | No file, or a file of 0 bytes |
| `LFS_POINTER` | A Git LFS placeholder instead of data |
| `UNREADABLE` | It cannot be read, or it links outside the cache |
| `UNSTABLE` | It changed while it was being read |

Table 1. File states.

| Exit status | Meaning |
| --- | --- |
| 0 | Every registered file is `MATCH` |
| 1 | At least one file is not |
| 2 | An input cannot be used: the cache folder, registry selection or digest file |

Table 2. Exit status.

## Trusted digests

`--digests` takes a JSON object of relative path to lowercase SHA-256, for example
`{"war/mv_war_main.bin": "<64 hex digits>"}`. Record the digests when a verified
refresh writes the files, and keep them apart from the cache. Digests taken from the
cache being checked prove nothing.

To write a new baseline during a refresh and check it later, use the same directory
selection in both commands. The example uses `--force` to refresh even existing WAR
tables, which the refresh script backs up before replacement.

```bash
uv run scripts/refresh_bsee_all.py --dir war --force --write-digests war-refresh.json
uv run scripts/refresh_bsee_all.py --dir war --verify war-refresh.json
```

Use a new filename outside the cache. The refresh hashes each registered table
before installation and checks the installed bytes again after all workers finish.
Skipped tables remain `UNVERIFIED`. Extra files from the archive are excluded.
Dry runs, failed downloads, changed files and runs with no new registered tables
produce no baseline. Keep a verified copy of the JSON separate from the data.

`MATCH` covers the bytes only. It does not show that the data is current, has the
right columns or units, or is safe to unpickle.

## Not covered yet

- Checking table content beyond the required row and column checks during refresh.
- A recorded full live refresh.
