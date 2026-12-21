# BSEE Atlas 2024

The 2024 edition holds 13,495 sands with data as of 1 January 2025. BSEE posted it
on 14 December 2026. The 2023 edition (13,434 sands) stays in
[`../2023`](../2023/README.md).

Source: [BSEE Atlas download page](https://www.data.bsee.gov/Main/GandG.aspx).

```sh
uv run python scripts/bsee/fetch_sands_atlas.py --edition 2024 --manifest-only --data-dir DIR
```

`DIR` must be a new folder outside the repository. The fetcher reads the Excel
copy in the archive, so this edition does not need MDB Tools. The archive also has
an Access copy; the two were not compared.

- `2024plays.csv` and `2024chronozones.csv` are committed. The sands (5.8 MB) and
  cross-reference (7.2 MB) exports stay outside Git; `manifest.json` pins them.
- `schema.json` has the same columns and types as the 2023 edition. The
  [2023 data dictionary](../2023/data_dictionary.html) describes them.
- The cross-reference table renamed columns in 2024: `BOEM_FIELD` is now
  `FIELD_NAME_CODE` and `LEASE` is now `LEASE_NUMBER`, among others.
- Field attribution still uses the 2023 edition only.
