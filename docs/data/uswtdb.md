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
| 3 | 2026-12-19 | Delete the release 3.2 map layers and codebook (#2347); take column meanings from the 9.1 metadata and build map layers from the CSV. |

## Retained source basis

The inputs are retained under `data/modules/wind/`. The metadata file inside the
9.1 archive, `uswtdb_V9_1_20260928.xml`, gives use constraints as "None" and is
the codebook: it defines all 28 columns and their units. Missing optional values
are empty cells. No numeric sentinel meaning is inferred; release 9.1 has no
negative measurement.

| Input | SHA-256 |
| --- | --- |
| `uswtdbCSV.zip` | `aabd87ee12357819d40128282b43edef3b8c6f2a6df06fe4b7e882b72c04bee6` |
| CSV member `uswtdb_V9_1_20260928.csv` | `a77c72ca94e3882bd6995d6bb5a933c3f39b776b4afb127d2cd9ca591964c0ac` |

## Supported schema

All headers below must occur exactly once. Their order may vary; additional
columns are accepted but not exposed. Field names and units remain those of the
9.1 metadata; no unit conversion or geometry inference occurs.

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
Uniqueness uses the integer value of `case_id`. Total height below a reported
hub height is rejected. When both rotor fields are present, the reader warns
if the reported area differs from the circular area π·t_rd²/4 by more than
1% of that calculated area, with a floor of 0.01 m². This consistency check
preserves both source values. Eight rows
in release 9.1 trigger the warning.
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

## Map layer

The release 3.2 GeoJSON and shapefile layers were deleted on 19 December 2026:
they were six years behind the CSV and no code read them. Build a current layer
from the CSV when one is needed, and do not commit the output:

```bash
uv run python scripts/wind/build_uswtdb_geojson.py turbines.geojson
```

The script reads the retained archive (or `--archive`) with the loader above,
so a failed check writes nothing. Each turbine is a Point feature with
`case_id` as its id and the other supported fields as properties; the
collection carries the release and the CSV digest. Coordinates stay NAD83 as
published, about a metre from the WGS 84 that GeoJSON assumes. Only the
supported fields are included.

## Limits

Live API access, shapefile export, foundation and material
properties, confidence filtering and structural qualification remain outside
this reader. Other source fields, including confidence flags, are not exposed.
The broader structural-data request remains open in #2.
