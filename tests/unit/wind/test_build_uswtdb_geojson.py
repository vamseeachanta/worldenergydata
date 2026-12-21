"""GeoJSON map layer built on demand from the USWTDB CSV archive."""

import io
import json
import runpy
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
BUILD = runpy.run_path(str(ROOT / "scripts/wind/build_uswtdb_geojson.py"))
HEADER = (
    "case_id,faa_ors,faa_asn,usgs_pr_id,eia_id,t_cap,t_hh,t_rd,t_rsa,t_ttlh,xlong,ylat"
)


def write_archive(path, rows):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as target:
        target.writestr(
            "uswtdb_V9_1_20260928.csv", HEADER + "\n" + "\n".join(rows) + "\n"
        )
    path.write_bytes(stream.getvalue())


def test_each_turbine_becomes_a_point(tmp_path):
    source = tmp_path / "uswtdbCSV.zip"
    write_archive(
        source,
        ["007,,,,,2000,80,90,6361.73,125,-100.25,40.5", "8,,,,,,,,,,-99,41"],
    )
    output = tmp_path / "turbines.geojson"
    assert BUILD["main"]([str(output), "--archive", str(source)]) == 0
    layer = json.loads(output.read_text(encoding="utf-8"))
    assert layer["type"] == "FeatureCollection"
    assert layer["release"] == "9.1 (2026-09-28)"
    first, second = layer["features"]
    assert first["id"] == "007"
    assert first["geometry"] == {"type": "Point", "coordinates": [-100.25, 40.5]}
    assert first["properties"]["t_cap"] == 2000
    assert "xlong" not in first["properties"]
    assert second["properties"]["t_hh"] is None


def test_invalid_archive_writes_nothing(tmp_path):
    source = tmp_path / "uswtdbCSV.zip"
    write_archive(source, ["1,,,,,,,,,,-100,95"])
    output = tmp_path / "turbines.geojson"
    assert BUILD["main"]([str(output), "--archive", str(source)]) == 1
    assert not output.exists()


@pytest.mark.slow
def test_retained_archive_builds(tmp_path):
    output = tmp_path / "turbines.geojson"
    assert BUILD["main"]([str(output)]) == 0
    layer = json.loads(output.read_text(encoding="utf-8"))
    assert len(layer["features"]) == 77839
