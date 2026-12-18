# BSEE cache check

`scripts/bsee/audit_registry_cache.py` compares the local BSEE cache with the dataset
registry. It only reads: it never downloads, repairs or unpickles a file.

```bash
uv run python scripts/bsee/audit_registry_cache.py --cache-root data/modules/bsee/bin
uv run python scripts/bsee/audit_registry_cache.py --cache-root DIR --digests digests.json --dir war
```

The result is JSON on standard output, with one entry per registered file and paths
relative to the cache root. On 18 Dec 2026 the registry listed 64 datasets and 139 files.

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
cache being checked prove nothing. No trusted list exists yet, so a full cache reports
`UNVERIFIED` and exit status 1.

`MATCH` covers the bytes only. It does not show that the data is current, has the
right columns or units, or is safe to unpickle.

## Not covered yet

- Writing digests during a refresh.
- Checking table content.
- Correcting the OGOR-A year list.
- A recorded full live refresh.
