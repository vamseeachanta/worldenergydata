"""GEBCO 2024 type-identifier (TID) grid reader and per-code summary (#934).

The TID grid says which kind of source data each GEBCO cell comes from. The
reader is checked on tiny synthetic netCDF files; the manifest row is checked
against the evidence recorded from one full fetch on 2026-12-26.
"""

import re
from pathlib import Path

import numpy as np
import pytest

from worldenergydata.field_development.bathymetry import file_sha256, load_manifest
from worldenergydata.field_development.gebco_tid import (
    TID_DEFINITIONS,
    read_tid_grid,
    summarise_tid,
)
from worldenergydata.field_development.terrain import TerrainFetchError

FLAGS = np.array(sorted(TID_DEFINITIONS), dtype=np.int8)


def _write(path: Path, tid: np.ndarray, *, units: str = "1", flags=FLAGS) -> None:
    netcdf = pytest.importorskip("netCDF4")
    lon = np.array([-93.0, -92.9, -92.8])
    lat = np.array([26.0, 26.1])
    with netcdf.Dataset(path, "w") as dataset:
        dataset.createDimension("lon", len(lon))
        dataset.createDimension("lat", len(lat))
        x = dataset.createVariable("lon", "f8", ("lon",))
        y = dataset.createVariable("lat", "f8", ("lat",))
        x.units, y.units = "degrees_east", "degrees_north"
        x[:], y[:] = lon, lat
        var = dataset.createVariable("tid", "i1", ("lat", "lon"))
        var.units = units
        var.flag_values = flags
        var[:] = tid


def _entry(path: Path) -> dict:
    return {
        "source_id": "gebco_type_identifier_grid",
        "size_bytes": path.stat().st_size,
        "head": {"status": 200},
        "sha256": file_sha256(path),
    }


def test_reads_codes_inside_the_box(tmp_path: Path) -> None:
    path = tmp_path / "tid.nc"
    _write(path, np.array([[12, 12, 11], [40, 12, 0]], dtype=np.int8))
    grid = read_tid_grid(path, _entry(path), (-93.05, 25.95, -92.85, 26.15))
    assert grid.longitude.tolist() == [-93.0, -92.9]
    assert grid.tid.tolist() == [[12, 12], [40, 12]]


def test_refuses_changed_bytes(tmp_path: Path) -> None:
    path = tmp_path / "tid.nc"
    _write(path, np.zeros((2, 3), dtype=np.int8))
    entry = _entry(path) | {"sha256": "0" * 64}
    with pytest.raises(TerrainFetchError, match="SHA-256"):
        read_tid_grid(path, entry, (-93.05, 25.95, -92.85, 26.15))


def test_refuses_flag_values_other_than_the_published_codes(tmp_path: Path) -> None:
    path = tmp_path / "tid.nc"
    _write(path, np.zeros((2, 3), dtype=np.int8), flags=FLAGS[:-1])
    with pytest.raises(TerrainFetchError, match="flag_values"):
        read_tid_grid(path, _entry(path), (-93.05, 25.95, -92.85, 26.15))


def test_refuses_units_other_than_dimensionless(tmp_path: Path) -> None:
    path = tmp_path / "tid.nc"
    _write(path, np.zeros((2, 3), dtype=np.int8), units="m")
    with pytest.raises(TerrainFetchError, match="units"):
        read_tid_grid(path, _entry(path), (-93.05, 25.95, -92.85, 26.15))


def test_refuses_a_clip_over_the_cell_budget(tmp_path: Path) -> None:
    path = tmp_path / "tid.nc"
    _write(path, np.zeros((2, 3), dtype=np.int8))
    with pytest.raises(TerrainFetchError, match="max_cells"):
        read_tid_grid(path, _entry(path), (-93.05, 25.95, -92.75, 26.15), max_cells=5)


def test_summary_counts_each_code_and_each_group() -> None:
    tid = np.array([[12, 12, 11], [40, 12, 70]], dtype=np.int8)
    summary = summarise_tid(tid)
    assert summary["cells"] == 6
    assert summary["codes"]["12"] == {
        "name": "Seismic",
        "group": "direct",
        "cells": 3,
        "fraction": 0.5,
    }
    assert summary["groups"] == {
        "land": 0,
        "direct": 4,
        "indirect": 1,
        "unknown": 1,
    }


def test_summary_refuses_a_code_without_a_published_definition() -> None:
    with pytest.raises(ValueError, match="undefined TID code"):
        summarise_tid(np.array([[12, 99]], dtype=np.int8))


def test_definitions_are_the_nineteen_published_codes() -> None:
    assert sorted(TID_DEFINITIONS) == [
        0, 10, 11, 12, 13, 14, 15, 16, 17,
        40, 41, 42, 43, 44, 45, 46, 70, 71, 72,
    ]  # fmt: skip
    assert TID_DEFINITIONS[12] == ("Seismic", "direct")
    assert TID_DEFINITIONS[70] == ("Pre-generated grid", "unknown")


@pytest.fixture(scope="module")
def row() -> dict:
    rows = [
        r for r in load_manifest() if r["source_id"] == "gebco_type_identifier_grid"
    ]
    assert len(rows) == 1
    return rows[0]


def test_manifest_row_pins_the_fetched_file(row: dict) -> None:
    assert row["filename"] == "GEBCO_2024_TID.nc"
    assert row["size_bytes"] == row["head"]["size_bytes"] == 3733540422
    assert re.fullmatch(r"[0-9a-f]{64}", row["sha256"])
    assert row["final_url"].startswith("https://dap.ceda.ac.uk/bodc/gebco/global/")
    assert row["retrieval_date_utc"].startswith("2026-12-26")


def test_manifest_row_records_the_flag_meanings_defect(row: dict) -> None:
    evidence = row["convention_evidence"]
    assert evidence["variables"]["tid"]["flag_values"] == sorted(TID_DEFINITIONS)
    # 19 values, 18 names: two names run together in the published attribute.
    assert evidence["flag_meanings_word_count"] == 18
