"""GEBCO TID grid reader and per-box summary (#934).

The TID grid codes the type of source data behind each GEBCO cell
(GEBCO_Grid_Documentation.pdf, GEBCO_2024 release, section 3.0). These tests
use tiny synthetic netCDF files; no network and no global grid are needed.
"""

from pathlib import Path

import numpy as np
import pytest

from worldenergydata.field_development.bathymetry_tid import (
    GEBCO_2024_TID,
    TID_DEFINITIONS,
    TidGrid,
    read_tid_grid,
    summarize_tid,
)
from worldenergydata.field_development.terrain import TerrainFetchError

DOCUMENTED = (0, 10, 11, 12, 13, 14, 15, 16, 17, 40, 41, 42, 43, 44, 45, 46, 70, 71, 72)


def write_tid(
    path: Path,
    values,
    *,
    flag_values=DOCUMENTED,
    dtype: str = "i1",
    dims=("lat", "lon"),
) -> Path:
    netcdf = pytest.importorskip("netCDF4")
    values = np.asarray(values)
    with netcdf.Dataset(path, "w") as dataset:
        dataset.createDimension("lat", values.shape[0])
        dataset.createDimension("lon", values.shape[1])
        lon = dataset.createVariable("lon", "f8", ("lon",))
        lat = dataset.createVariable("lat", "f8", ("lat",))
        lon.units, lat.units = "degrees_east", "degrees_north"
        lon[:] = -92.0 + 0.1 * np.arange(values.shape[1])
        lat[:] = 26.0 + 0.1 * np.arange(values.shape[0])
        tid = dataset.createVariable("tid", dtype, dims)
        tid.flag_values = np.asarray(flag_values, dtype="i1")
        tid[:] = values
    return path


def test_definitions_are_the_documented_codes() -> None:
    assert tuple(sorted(TID_DEFINITIONS)) == DOCUMENTED
    assert TID_DEFINITIONS[12] == ("direct", "Seismic")
    assert TID_DEFINITIONS[11] == ("direct", "Multibeam")
    assert TID_DEFINITIONS[40][0] == "indirect"
    assert TID_DEFINITIONS[70][0] == "unknown"
    assert TID_DEFINITIONS[0] == ("land", "Land")


def test_pinned_release_record() -> None:
    assert GEBCO_2024_TID["zip_size_bytes"] == 107140419
    assert GEBCO_2024_TID["member_size_bytes"] == 3733540422
    assert GEBCO_2024_TID["member"] == "GEBCO_2024_TID.nc"


def test_reads_clip_and_codes(tmp_path: Path) -> None:
    path = write_tid(tmp_path / "t.nc", [[12, 12, 11], [40, 12, 0]])
    grid = read_tid_grid(path, (-92.0, 26.0, -91.85, 26.1), verify=False)
    np.testing.assert_allclose(grid.longitude, [-92.0, -91.9])
    np.testing.assert_allclose(grid.latitude, [26.0, 26.1])
    np.testing.assert_array_equal(grid.tid, [[12, 12], [40, 12]])


def test_undocumented_code_in_clip_is_refused(tmp_path: Path) -> None:
    path = write_tid(tmp_path / "t.nc", [[12, 99], [12, 12]])
    with pytest.raises(TerrainFetchError, match="undocumented TID"):
        read_tid_grid(path, (-92.0, 26.0, -91.9, 26.1), verify=False)


def test_file_declaring_other_codes_is_refused(tmp_path: Path) -> None:
    path = write_tid(tmp_path / "t.nc", [[12, 12]], flag_values=DOCUMENTED + (80,))
    with pytest.raises(TerrainFetchError, match="flag_values"):
        read_tid_grid(path, (-92.0, 25.95, -91.9, 26.05), verify=False)


def test_wrong_dimension_order_is_refused(tmp_path: Path) -> None:
    path = write_tid(tmp_path / "t.nc", [[12, 12], [12, 12]], dims=("lon", "lat"))
    with pytest.raises(TerrainFetchError, match="dimensions"):
        read_tid_grid(path, (-92.0, 26.0, -91.9, 26.1), verify=False)


def test_clip_budget_is_enforced(tmp_path: Path) -> None:
    path = write_tid(tmp_path / "t.nc", [[12, 12], [12, 12]])
    with pytest.raises(TerrainFetchError, match="max_cells"):
        read_tid_grid(path, (-92.0, 26.0, -91.9, 26.1), max_cells=3, verify=False)


def test_verify_refuses_unpinned_bytes(tmp_path: Path) -> None:
    path = write_tid(tmp_path / "t.nc", [[12, 12]])
    with pytest.raises(TerrainFetchError, match="size"):
        read_tid_grid(path, (-92.0, 25.95, -91.9, 26.05))


def test_summary_counts_every_cell_by_code_and_group() -> None:
    grid = TidGrid(
        np.array([-92.0, -91.9]),
        np.array([26.0, 26.1]),
        np.array([[12, 11], [40, 12]], dtype=np.int8),
    )
    summary = summarize_tid(grid)
    assert summary["cells"] == 4
    assert summary["by_code"] == {
        "11": {"group": "direct", "label": "Multibeam", "cells": 1, "fraction": 0.25},
        "12": {"group": "direct", "label": "Seismic", "cells": 2, "fraction": 0.5},
        "40": {
            "group": "indirect",
            "label": TID_DEFINITIONS[40][1],
            "cells": 1,
            "fraction": 0.25,
        },
    }
    assert summary["by_group"] == {"direct": 3, "indirect": 1}


@pytest.mark.parametrize(
    "values,mask",
    [
        ([[12, 11], [40, 12]], [[False, True], [False, True]]),
        ([[12]], True),
    ],
)
def test_summary_refuses_masked_cells(values, mask) -> None:
    codes = np.ma.array(values, dtype=np.int8, mask=mask)
    grid = TidGrid(np.arange(codes.shape[1]), np.arange(codes.shape[0]), codes)
    with pytest.raises(TerrainFetchError, match="missing values"):
        summarize_tid(grid)


def test_box_list_matches_the_comparison_script() -> None:
    import importlib.util

    root = Path(__file__).resolve().parents[3] / "scripts" / "field_development"
    boxes = []
    for name in ("qualify_gebco_against_boem.py", "gebco_tid_in_boem_boxes.py"):
        spec = importlib.util.spec_from_file_location(name[:-3], root / name)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        boxes.append(module.BOXES)
    assert boxes[0] == boxes[1]


@pytest.mark.parametrize("codes", [[[11.5, 41]], [[False, False]], [[99, 41]]])
def test_summary_requires_documented_integer_codes(codes):
    grid = TidGrid([-90, -89], [27], codes)
    with pytest.raises(TerrainFetchError, match="TID"):
        summarize_tid(grid)
