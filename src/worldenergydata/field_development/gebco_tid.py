"""GEBCO type-identifier (TID) grid: bounded reads and per-code counts (#934).

The TID grid records, for each 15 arc-second GEBCO cell, the type of source
data behind its depth. A TID code is a data type, not a contributor: a cell
coded Seismic says the depth comes from seismic methods, not which survey.

``TID_DEFINITIONS`` holds the codes and names as GEBCO publishes them in the
``comment`` global attribute of GEBCO_2024_TID.nc (read 2026-12-26), grouped
as that attribute groups them (direct, in-direct, unknown; 0 is land). The
names are not taken from the ``tid`` variable's ``flag_meanings``: in that
file it holds 18 names for 19 ``flag_values`` (``iceberg_grounding`` and
``pre-generated_grid`` run together), so a positional split would misname
codes 46 to 72.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .bathymetry import verify_file
from .bathymetry_grid import _netcdf_axis
from .terrain import TerrainFetchError, _validate_bbox

# code: (name, group), from the GEBCO_2024_TID.nc ``comment`` attribute.
TID_DEFINITIONS: dict[int, tuple[str, str]] = {
    0: ("Land", "land"),
    10: ("Singlebeam", "direct"),
    11: ("Multibeam", "direct"),
    12: ("Seismic", "direct"),
    13: ("Isolated sounding", "direct"),
    14: ("ENC sounding", "direct"),
    15: ("Lidar", "direct"),
    16: ("Optical", "direct"),
    17: ("Combination of direct measurement methods", "direct"),
    40: ("Predicted based on satellite-derived gravity data", "indirect"),
    41: ("Interpolated based on a computer algorithm", "indirect"),
    42: ("Digital bathymetric contours from charts", "indirect"),
    43: ("Digital bathymetric contours from ENCs", "indirect"),
    44: ("Bathymetric sounding", "indirect"),
    45: (
        "Predicted based on airborne (helicopter/flight)-derived gravity data",
        "indirect",
    ),
    46: (
        "Depth estimated by calculating the draft of a grounded iceberg using "
        "satellite-derived freebord measurement",
        "indirect",
    ),
    70: ("Pre-generated grid", "unknown"),
    71: ("Unknown source", "unknown"),
    72: ("Steering points", "unknown"),
}
GROUPS = ("land", "direct", "indirect", "unknown")


@dataclass(frozen=True)
class TidGrid:
    """Cell-centre WGS84 axes with tid[latitude, longitude]."""

    longitude: Any
    latitude: Any
    tid: Any


def read_tid_grid(
    path: Path,
    entry: dict[str, Any],
    bbox: tuple[float, float, float, float],
    *,
    max_cells: int = 1_000_000,
) -> TidGrid:
    """Verify the file against its manifest row, then read the cells in a box.

    Cells are selected by centre, as ``read_depth_grid`` selects GEBCO depth
    cells, so the same box gives the same cells in both grids. The file must
    declare dimensionless units and exactly the published ``flag_values``;
    a masked cell is refused rather than counted under any code.
    """
    _validate_bbox(bbox)
    # A caller-selected resource budget, not a source accuracy threshold.
    if isinstance(max_cells, bool) or not isinstance(max_cells, int) or max_cells <= 0:
        raise ValueError("max_cells must be a positive integer")
    if entry.get("source_id") != "gebco_type_identifier_grid":
        raise ValueError("not a GEBCO type-identifier manifest row")
    verify_file(path, entry)
    try:
        from netCDF4 import Dataset
    except ImportError as exc:
        raise TerrainFetchError("netCDF4 reader requires optional netCDF4") from exc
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
        if getattr(tid, "dimensions", None) != ("lat", "lon") or getattr(
            tid, "shape", None
        ) != (len(lat), len(lon)):
            raise TerrainFetchError("unsupported tid dimensions or shape")
        if getattr(tid, "units", None) != "1":
            raise TerrainFetchError("tid units are not dimensionless '1'")
        flags = np.asarray(getattr(tid, "flag_values", []), dtype=int).tolist()
        if sorted(flags) != sorted(TID_DEFINITIONS):
            raise TerrainFetchError("tid flag_values differ from the published codes")
        west, south, east, north = bbox
        x = np.flatnonzero((lon >= west) & (lon <= east))
        y = np.flatnonzero((lat >= south) & (lat <= north))
        if not len(x) or not len(y):
            raise ValueError("bbox outside grid")
        if (x[-1] - x[0] + 1) * (y[-1] - y[0] + 1) > max_cells:
            raise TerrainFetchError("clip exceeds max_cells")
        values = np.ma.asarray(tid[y[0] : y[-1] + 1, x[0] : x[-1] + 1])
        if np.any(np.ma.getmaskarray(values)):
            raise TerrainFetchError("tid clip holds missing cells")
        return TidGrid(lon[x], lat[y], np.asarray(values, dtype=np.int16))


def summarise_tid(tid: Any) -> dict[str, Any]:
    """Count cells per published TID code and per group; refuse other codes."""
    values = np.asarray(tid)
    if values.size == 0:
        raise ValueError("no TID cells")
    codes, counts = np.unique(values, return_counts=True)
    undefined = [int(c) for c in codes if int(c) not in TID_DEFINITIONS]
    if undefined:
        raise ValueError(f"undefined TID code(s) {undefined}")
    total = int(values.size)
    per_code = {}
    groups = dict.fromkeys(GROUPS, 0)
    for code, count in zip(codes.tolist(), counts.tolist()):
        name, group = TID_DEFINITIONS[code]
        per_code[str(code)] = {
            "name": name,
            "group": group,
            "cells": count,
            "fraction": count / total,
        }
        groups[group] += count
    return {"cells": total, "codes": per_code, "groups": groups}
