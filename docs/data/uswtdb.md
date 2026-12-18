# USWTDB offline turbine geometry

The repo holds USWTDB **release 9.1, dated 28 September 2026**, with 77,839
turbines. It replaced release 3.2 (14 October 2020, 65,548 turbines) on
18 December 2026. The readers are in `worldenergydata.wind.uswtdb`. They provide
reported turbine geometry and location, without structural design qualification.

## Refresh

```bash
uv run python scripts/wind/refresh_uswtdb.py
```

The script downloads the current CSV archive, checks every record, and writes
`uswtdbCSV.zip` and `uswtdb_source.json` (address, release, retrieval time and
digests). A file that fails a check, or an older release, changes nothing.
USGS publishes about every three months.

## Revision history

| Revision | Date | Change and reason |
| --- | --- | --- |
| 1 | 2026-11-22 | Define offline ingestion and validation for the retained release. |
| 2 | 2026-12-18 | Move the CSV to release 9.1, read the release from the archive and add the refresh script. |

## Retained source basis

The inputs are retained under `data/modules/wind/`. The metadata file inside the
9.1 archive gives use constraints as "None". Release 9.1 keeps every supported
column of release 3.2 under the same name, and the release 3.2 codebook supplies
their types and units. Missing optional values are empty cells. No numeric
sentinel meaning is inferred; release 9.1 has no negative measurement.

`uswtdbGeoJSON.zip`, `uswtdbSHP.zip` and the codebook are still **release 3.2**.
No code reads them. Do not combine them with the CSV.

| Input | SHA-256 |
| --- | --- |
| `uswtdbCSV.zip` | `aabd87ee12357819d40128282b43edef3b8c6f2a6df06fe4b7e882b72c04bee6` |
| CSV member `uswtdb_V9_1_20260928.csv` | `a77c72ca94e3882bd6995d6bb5a933c3f39b776b4afb127d2cd9ca591964c0ac` |
| `uswtdb_v3_2_20201014_codebook.xlsx` | `72c37d22798d2041342f81248cf6e2014db81ea846d6df33428a9309a655b65e` |

## Supported schema

All headers below must occur exactly once. Their order may vary; additional
columns are accepted but not exposed. Field names and units remain those of the
codebook; no unit conversion or geometry inference occurs.

| Field | Returned type | Meaning and unit | Empty cell |
| --- | --- | --- | --- |
| `case_id` | `str` | Unique USWTDB identifier | Rejected |
| `faa_ors` | `str` | Obstacle repository identifier | `None` |
| `faa_asn` | `str` | Aeronautical study identifier | `None` |
| `usgs_pr_id` | `str` | Prior turbine identifier | `None` |
| `eia_id` | `str` | Plant identifier | `None` |
| `t_cap` | `int` | Turbine capacity, kW | `None` |
| `t_hh` | `float` | Hub height, meters | `None` |
| `t_rd` | `float` | Rotor diameter, meters | `None` |
| `t_rsa` | `float` | Rotor swept area, square meters | `None` |
| `t_ttlh` | `float` | Source-calculated total height, meters | `None` |
| `xlong` | `float` | Longitude, NAD83 decimal degrees | Rejected |
| `ylat` | `float` | Latitude, NAD83 decimal degrees | Rejected |

Identifiers preserve their text, including leading zeros. Integer identifiers
and capacity accept ASCII digits only. Other numbers accept a dot decimal
separator and optional exponent; grouped thousands, decimal commas, whitespace,
non-finite values and numeric overflow are rejected. Measurements must be
nonnegative; longitude must be within [-180, 180], latitude within [-90, 90].
These are parser checks, not physical plausibility or survey accuracy checks.
Reported zero remains zero. An empty optional cell alone becomes `None`;
placeholder strings and negative sentinels are not treated as missing.

## Usage and error handling

```python
from pathlib import Path

from worldenergydata.wind.uswtdb import load_uswtdb_archive

data = load_uswtdb_archive(Path("data/modules/wind/uswtdbCSV.zip").read_bytes())
print(data.release, len(data.turbines), data.source_sha256)
```

The retained CSV reads as **77,839 records**. The result contains immutable
records in source order, the release and the SHA-256 of the exact CSV bytes
(including a UTF-8 BOM if present). `load_uswtdb_archive` takes the release from
the CSV's file name. `load_uswtdb_csv` reads bare CSV bytes and labels them with
the release you pass, by default the retained one. Neither checks a digest;
compare the one above when reading the retained source.

Invalid UTF-8, missing or duplicate headers, inconsistent row widths, blank
records, duplicate `case_id` values and invalid numeric values raise `ValueError`.
Row errors identify the physical CSV line and affected field without echoing
source values. No partial dataset is returned. Empty datasets are rejected.

Live API access, GIS exports, foundation and material
properties, confidence filtering and structural qualification remain outside
this reader. Other source fields, including confidence flags, are not exposed.
The broader structural-data request remains open in #2.
