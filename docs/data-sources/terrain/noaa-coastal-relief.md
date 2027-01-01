# NOAA Coastal Relief Model subset planning

The existing terrain catalog records NOAA NCEI Coastal Relief Model access
endpoints. `worldenergydata.field_development.coastal_relief` discovers the
numbered volumes from saved THREDDS catalog XML and plans small OPeNDAP ASCII
requests. Only `fetch_crm_subset` contacts NOAA, and only when called; nothing else
performs network access or writes raster data.

## Revision history

| Revision | Date | Change and reason |
| --- | --- | --- |
| Initial | 2026-10-19 | Document discovery and bounded index planning for coastal data access. |
| Fetch receipt | 2026-12-24 | Add bounded fetch of a planned subset with a SHA-256 receipt (issue #935). |

## Discovery

Obtain the public [NOAA catalog XML][catalog] using an HTTPS client and save it
outside the repository. Retain the source URL, retrieval time and HTTP status
with the response. Pass the saved XML to `discover_crm_volumes`:

```python
from pathlib import Path

from worldenergydata.field_development.coastal_relief import discover_crm_volumes

volumes = discover_crm_volumes(Path("crm-catalog.xml").read_bytes())
volume = next(item for item in volumes if item.name == "crm_vol3")
```

Only numbered `crm_vol*.nc` products are returned. Other CRM products and nested
catalog references are excluded. Returned HTTP and OPeNDAP URLs use the endpoint
templates in `terrain_sources.yml`; XML cannot redirect a volume to another
host. Discovery rejects malformed catalog XML, unexpected volume paths,
duplicates and empty inventories. Catalog presence establishes availability in
that saved inventory, not current endpoint health or engineering suitability.

## Index subset requests

Inspect each selected volume's `.dds` for its variable names, dimension order and
lengths, and its `.das` for coordinate units, missing values and vertical datum.
The [volume 3 DDS][dds], accessed 2026-10-19, declares a grid `z[y][x]`.
The following example plans an ASCII request; the caller decides whether and how
to execute it:

```python
from worldenergydata.field_development.coastal_relief import (
    IndexRange,
    plan_crm_subset,
)

# Axis lengths: NOAA volume 3 DDS, accessed 2026-10-19 (linked below).
# First two indices per axis are an arbitrary small example, not a location.
rows = IndexRange(start=0, stop=1, stride=1, length=13201)
columns = IndexRange(start=0, stop=1, stride=1, length=10801)
# Four cells = two rows times two columns; caller-selected request budget.
url = plan_crm_subset(volume, rows, columns, grid_name="z", max_cells=4)
```

The [OPeNDAP User Guide, section 4.4.2][guide] defines zero-based hyperslabs as
`[start:stride:stop]` with an inclusive stop. The selected count is
`floor((stop - start) / stride) + 1`. The guide's published `[0:5:19]` example
selects indices `0, 5, 10, 15`. The planner multiplies the two axis counts and
refuses a request above the required caller-supplied `max_cells` budget. The
returned URL percent-encodes brackets for transport. An ASCII grid response
includes coordinate maps; it is not a netCDF file.

## Fetching a planned subset and recording its hash

`fetch_crm_subset` executes one URL from `plan_crm_subset` and writes the body to
a new file; the caller should choose a path outside the repository. It accepts
only `crm_vol*.nc.ascii?` requests on the catalogued OPeNDAP endpoint, refuses
redirects and non-200 replies, stops once the caller's `max_bytes` budget is
exceeded, never replaces an existing file, and requires the body to begin with
`Dataset {`.

That header check is specific to NOAA's THREDDS server, whose ASCII reply opens
with the request's DDS ([recorded reply][reply], accessed 2026-12-25). It is not
a DAP2 rule: the [OPeNDAP User Guide, section 4.3.1][guide] says its ASCII
response carries no DDS. A server that answers in the guide's form is refused,
so the check fails closed rather than passing a wrong body.

```python
import json
from pathlib import Path

from worldenergydata.field_development.coastal_relief import fetch_crm_subset

# max_bytes and timeout are caller-chosen operational budgets.
receipt = fetch_crm_subset(url, Path("crm_vol3_subset.ascii"), max_bytes=65536, timeout=60)
print(json.dumps(receipt.to_dict(), indent=2))
```

The receipt records the source ID, request URL, file name, byte count, SHA-256
and UTC retrieval time. Record it next to any subset used downstream. A receipt
proves which bytes were received, not their datum, sign or suitability.

## Limits and later work

- Dimension lengths and grid order are required inputs from inspected metadata;
  the planner cannot authenticate those inputs or detect subsequent source changes.
- Cell budgets bound selected grid values, not response bytes or server resources.
- No geographic bounding-box conversion, retry or resumable cache is included. Source resolution is not treated as a navigation or design tolerance.
- Vertical datum, elevation sign, missing values and suitability remain
  `NOT_EVALUATED`. The planner does not convert elevations to positive depths.
- One recorded NOAA reply, the volume 3 `z[0:1:1][0:1:1]` ASCII subset, is kept
  with its receipt in `tests/fixtures/coastal_relief/` for offline tests
  (issue #935). Only volume 3 was fetched; other volumes and later THREDDS
  releases are not confirmed to keep the DDS-first form.
- A later reader must qualify these conventions before integrating CRM with
  `bathymetry_grid.py`, whose current netCDF reader expects different variables.

[catalog]: https://www.ngdc.noaa.gov/thredds/catalog/crm/catalog.xml
[dds]: https://www.ngdc.noaa.gov/thredds/dodsC/crm/crm_vol3.nc.dds
[guide]: https://opendap.github.io/documentation/UserGuideComprehensive.html
[reply]: https://www.ngdc.noaa.gov/thredds/dodsC/crm/crm_vol3.nc.ascii?z%5B0:1:1%5D%5B0:1:1%5D
