"""Read bounded clips of the GEBCO Type Identifier (TID) grid and count codes.

The TID grid states the type of source data behind each GEBCO cell. It does
not name the contributing data set or survey, so a TID count establishes the
measurement type only, never which survey a cell derives from.

Code definitions: GEBCO_Grid_Documentation.pdf shipped in the GEBCO_2024 TID
ZIP, section 3.0 "GEBCO Type Identifier (TID) Grid"; the same codes are the
``tid`` variable's ``flag_values`` and the file's ``comment`` attribute. The
file's ``flag_meanings`` attribute is not parsed: in GEBCO_2024 it joins
``iceberg_grounding`` and ``pre-generated_grid`` without a separator, so it
holds 18 words for 19 codes.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .bathymetry import file_sha256
from .bathymetry_grid import _netcdf_axis
from .terrain import TerrainFetchError, _validate_bbox

# code -> (group, label); groups follow the section 3.0 headings.
TID_DEFINITIONS: dict[int, tuple[str, str]] = {
    0: ("land", "Land"),
    10: ("direct", "Singlebeam"),
    11: ("direct", "Multibeam"),
    12: ("direct", "Seismic"),
    13: ("direct", "Isolated sounding"),
    14: ("direct", "ENC sounding"),
    15: ("direct", "Lidar"),
    16: ("direct", "Optical light sensor"),
    17: ("direct", "Combination of direct measurement methods"),
    40: ("indirect", "Predicted from satellite-derived gravity"),
    41: ("indirect", "Interpolated by a computer algorithm"),
    42: ("indirect", "Contours from charts"),
    43: ("indirect", "Contours from ENCs"),
    44: ("indirect", "Bathymetric sounding, gravity-guided interpolation"),
    45: ("indirect", "Predicted from airborne gravity"),
    46: ("indirect", "Grounded iceberg draft"),
    70: ("unknown", "Pre-generated grid"),
    71: ("unknown", "Unknown source"),
    72: ("unknown", "Steering points"),
}

# Fetched 2026-12-26 from the BODC open-download link, which redirects to
# dap.ceda.ac.uk; sizes from the HTTP response and the extracted member.
GEBCO_2024_TID: dict[str, Any] = {
    "source_url": "https://www.bodc.ac.uk/data/open_download/gebco/gebco_2024_tid/zip/",
    "final_url": (
        "https://dap.ceda.ac.uk/bodc/gebco/global/gebco_2024/"
        "type_identifier_grid/netcdf/gebco_2024_tid.zip"
    ),
    "retrieval_date_utc": "2026-12-26",
    "zip_size_bytes": 107140419,
    "zip_sha256": "874bd5942c743b5285f32d2515c50f5cf47841f4e2203fc7ca892317ce29a1bf",
    "member": "GEBCO_2024_TID.nc",
    "member_size_bytes": 3733540422,
    "member_sha256": "2e8ffbb6bf4774149e4a973c4d92a094cf655838f371dd85a6eeb9a90257fcff",
    "license": "Public domain (GEBCO grid; attribution requested)",
}


@dataclass(frozen=True)
class TidGrid:
    """Cell-centre WGS84 axes with tid[latitude, longitude]."""

    longitude: Any
    latitude: Any
    tid: Any

    def __post_init__(self) -> None:
        if np.shape(self.tid) != (len(self.latitude), len(self.longitude)):
            raise ValueError("TID array does not match axes")


def _verify(path: Path) -> None:
    if not path.is_file() or path.stat().st_size != GEBCO_2024_TID["member_size_bytes"]:
        raise TerrainFetchError("TID file size does not match the pinned release")
    if file_sha256(path) != GEBCO_2024_TID["member_sha256"]:
        raise TerrainFetchError("TID file SHA-256 does not match the pinned release")


def read_tid_grid(
    path: Path,
    bbox: tuple[float, float, float, float],
    *,
    max_cells: int = 1_000_000,
    verify: bool = True,
) -> TidGrid:
    """Return the TID cells whose centres lie inside ``bbox`` (inclusive).

    Uses the same cell selection as the GEBCO depth reader, so a clip of the
    same box covers the same cells. Requires optional netCDF4. ``verify``
    checks the pinned size and SHA-256 first; tests pass ``verify=False``.
    """
    _validate_bbox(bbox)
    # A caller-selected resource budget, not a source accuracy threshold.
    if isinstance(max_cells, bool) or not isinstance(max_cells, int) or max_cells <= 0:
        raise ValueError("max_cells must be a positive integer")
    path = Path(path)
    if verify:
        _verify(path)
    try:
        from netCDF4 import Dataset
    except ImportError as exc:
        raise TerrainFetchError("TID reader requires optional netCDF4") from exc
    with Dataset(path, "r") as dataset:
        if not {"lon", "lat", "tid"}.issubset(dataset.variables):
            raise TerrainFetchError("netCDF required lon/lat/tid variables missing")
        lon_var, lat_var = dataset.variables["lon"], dataset.variables["lat"]
        if (
            getattr(lon_var, "units", None) != "degrees_east"
            or getattr(lat_var, "units", None) != "degrees_north"
        ):
            raise TerrainFetchError(
                "netCDF coordinate units are not geographic degrees"
            )
        lon = _netcdf_axis(lon_var, "lon", 180)
        lat = _netcdf_axis(lat_var, "lat", 90)
        tid = dataset.variables["tid"]
        if (
            getattr(tid, "dimensions", None) != ("lat", "lon")
            or getattr(tid, "shape", None) != (len(lat), len(lon))
            or np.dtype(tid.dtype).kind not in "iu"
        ):
            raise TerrainFetchError("unsupported tid dimensions, shape or type")
        declared = {int(v) for v in np.atleast_1d(getattr(tid, "flag_values", []))}
        if declared != set(TID_DEFINITIONS):
            raise TerrainFetchError("tid flag_values differ from the documented codes")
        west, south, east, north = bbox
        x = np.flatnonzero((lon >= west) & (lon <= east))
        y = np.flatnonzero((lat >= south) & (lat <= north))
        if not len(x) or not len(y):
            raise ValueError("bbox outside grid")
        if (x[-1] - x[0] + 1) * (y[-1] - y[0] + 1) > max_cells:
            raise TerrainFetchError("clip exceeds max_cells")
        values = np.ma.asarray(tid[y[0] : y[-1] + 1, x[0] : x[-1] + 1])
    if np.any(np.ma.getmaskarray(values)):
        raise TerrainFetchError("tid clip contains missing values")
    codes = np.asarray(values).astype(np.int16)
    unknown = sorted(set(np.unique(codes).tolist()) - set(TID_DEFINITIONS))
    if unknown:
        raise TerrainFetchError(f"undocumented TID codes in clip: {unknown}")
    return TidGrid(lon[x], lat[y], codes)


def summarize_tid(grid: TidGrid) -> dict[str, Any]:
    """Count every cell by TID code and by group; nothing is excluded."""
    if np.ma.is_masked(grid.tid):
        raise TerrainFetchError("tid clip contains missing values")
    codes, counts = np.unique(np.asarray(grid.tid), return_counts=True)
    if (
        codes.dtype.kind not in "iu"
        or not set(codes.tolist()) <= TID_DEFINITIONS.keys()
    ):
        raise TerrainFetchError("expected documented integer TID codes")
    total = int(counts.sum())
    by_code: dict[str, dict[str, Any]] = {}
    by_group: dict[str, int] = {}
    for code, count in zip(codes.tolist(), counts.tolist()):
        group, label = TID_DEFINITIONS[code]
        by_code[str(code)] = {
            "group": group,
            "label": label,
            "cells": int(count),
            "fraction": count / total,
        }
        by_group[group] = by_group.get(group, 0) + int(count)
    return {"cells": total, "by_code": by_code, "by_group": by_group}
