# worldenergydata-metocean

`metocean` domain of the **worldenergydata** namespace, carved out as a uv
workspace member (ADR 0001 Phase 2 — domain-package split, #529).

Importable transparently as `worldenergydata.metocean` once the workspace is
installed (`uv sync --all-extras`). Depends on `worldenergydata-core` for the
shared `worldenergydata.common` layer.

## Unified queries

The [unified query guide](src/worldenergydata/metocean/unified/README.md)
describes attributed multi-source results, explicit source outcomes, the CLI,
optional dataset adapters and a reproducible offline worked example.

## Reanalysis calibration

`worldenergydata.metocean.calibration` provides delta change, EQM, QDM,
Hs-conditioned QDM, joint Hs–Tm02 diagnostics and contiguous time-block validation.
See the [calibration guide](src/worldenergydata/metocean/calibration/README.md)
for assumptions, citations, provenance and the opt-in published-data benchmark.

## Observed site climate

`build_site_climate_index` indexes seasonal wave observations by region,
station and registered source. The caller assigns regions and selects one
complete version of each observed archive file. For example, given an open
`ArchiveStore` named `store` and its `selected_entries`, run the following
from the repository root.

```python
import json
from pathlib import Path

from worldenergydata.metocean.site_climate import build_site_climate_index

metadata = json.loads(Path("data/modules/metocean/first_set.json").read_text("utf-8"))
rows = (row for entry in selected_entries for row in store.read_rows(entry))
index = build_site_climate_index(rows, {"42001": "west"}, station_metadata=metadata)
```

Each entry lists the sorted SHA-256 digests of its input files. Its seasonal
summaries separate peak and dominant periods. Coverage timestamps bound the
valid wave heights in UTC. Heights are in metres and periods in seconds.
An empty season has zero counts and null percentiles. Empty input yields an
empty entry list.

Distinct archive rows at a common timestamp count separately by default.
With `unique_timestamps=True`, the first sample with a valid height takes
precedence within each station and source. If all heights at that timestamp
are missing, the first sample is retained. Its paired periods stay with it.
Input order determines precedence, and the digest list includes all input
files considered. Region labels support station lookup without spatial
averaging. Readiness is `observations_only`. Design return periods require a
separate analysis.

## Open source catalogue

`worldenergydata.metocean.open_catalogue` lists the open metocean datasets
(ship observations, buoys, satellite altimetry, hindcasts, reanalysis, forecast
archives, storm tracks) and the open-source codes that read, model or analyse
them. Each source gives its licence, coverage, access (keyless or free
account), the publisher page the statement was checked against, and a short
example. The audited `source_register` still gates the automated update
workflow; `register_id` links the two.

```python
from worldenergydata.metocean.open_catalogue import (
    fetch_ndbc_stdmet, fetch_ww3_point, list_sources, monthly_workability,
)

for s in list_sources(keyless=True):
    print(s.id, "|", s.period, "|", s.licence)

buoy = fetch_ndbc_stdmet("42001", 2025)             # NOAA NDBC, public domain
model = fetch_ww3_point(25.922, -89.638, "2025-06-01", "2025-06-30")  # WAVEWATCH III
print(monthly_workability(buoy["hs"], limit_m=1.5))
```

Keyless helpers: `fetch_ndbc_stdmet`, `fetch_ww3_point`,
`ecmwf_open_data_index`, `ncep_ww3_hindcast_url`. Account sources (ERA5,
Copernicus Marine) use `era5_point_request` / `fetch_era5` and
`cmems_wave_selection` / `fetch_cmems`; credentials come only from
`CDSAPI_KEY` or `COPERNICUSMARINE_SERVICE_USERNAME` and
`COPERNICUSMARINE_SERVICE_PASSWORD`, never from files in the repository.
`examples/metocean/open_catalogue_tap_in.py` runs the two worked examples of
the AceEngineer article on live data.
