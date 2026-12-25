# Two-Tier Data Architecture

## Why

The full dataset (~12 GB) was too large for git. It was slimmed to ~400 MB by
moving large binary and raw files to a local mount, keeping only small processed
files in the repository.

## How

`scripts/setup-data-link.sh` creates a symlink from the repo's `data/` directory
to the external storage mount:

```
data/ -> /mnt/ace/worldenergydata/data/
```

The `DataResolver` (`packages/worldenergydata-core/src/worldenergydata/common/data_resolver.py`) resolves
paths in this order:

1. `WED_DATA_ROOT` env var (explicit override)
2. Symlink at `data/` (convention on dev machines)
3. Plain `data/` directory (fallback for CI or lightweight dev)

## What lives where

| Location | Contents | Size |
|---|---|---|
| **Git repo** `data/modules/` | Processed CSVs, catalogs, small datasets | ~400 MB |
| **Mount** `/mnt/ace/.../data/modules/bsee/` | BSEE binary files, zipped archives | ~2.7 GB |
| **Mount** `/mnt/ace/.../data/modules/hse/` | HSE raw OSHA CSV files | ~6.7 GB |

## CI / testing

No symlink or external mount is needed in CI: the link tests run the setup
script on a temporary project. To check the links on a machine, run
`scripts/setup-data-link.sh --check`. Set `WED_DATA_ROOT` to
a temp directory to test the resolver without external data.

See `tests/integration/test_data_symlink.py` for the full verification suite.

## Reference

`RELOCATION-LOG.md` on `/mnt/ace/worldenergydata/` documents the original file
moves and checksums.

## Retired capability PDFs

The generated capability PDFs are retained in the cold store at
`worldenergydata/reports/capabilities/pdf/`. The folder contains
`SHA256SUMS.txt`; the store records the retirement in `RELOCATION-LOG.md`
and keeps no separate manifest for this repository.

To retrieve a PDF, request read access to the cold store, copy the named file
from that folder to a local destination outside the repository, and verify its
SHA-256 against `SHA256SUMS.txt` and `config/generated_retirements.yml`.
The HTML capability pages remain the maintained outputs.
