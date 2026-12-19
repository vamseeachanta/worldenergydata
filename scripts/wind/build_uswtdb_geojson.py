#!/usr/bin/env python3
"""Build a GeoJSON map layer of US wind turbines from the retained USWTDB CSV.

Reads ``data/modules/wind/uswtdbCSV.zip`` (or --archive) with the offline loader,
so every record is checked first, and writes one Point feature per turbine.
Properties are the fields the loader exposes, with the release on the
collection. The output is built on demand: do not commit it.

Coordinates are NAD83 decimal degrees as published; GeoJSON assumes WGS 84,
and the two differ by about a metre in the conterminous US.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path
from typing import Any

from worldenergydata.wind.uswtdb import USWTDBData, load_uswtdb_archive

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "data/modules/wind/uswtdbCSV.zip"


def to_geojson(data: USWTDBData) -> dict[str, Any]:
    features = []
    for turbine in data.turbines:
        properties = dataclasses.asdict(turbine)
        lon, lat = properties.pop("xlong"), properties.pop("ylat")
        features.append(
            {
                "type": "Feature",
                "id": turbine.case_id,
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": properties,
            }
        )
    return {
        "type": "FeatureCollection",
        "release": data.release,
        "source_sha256": data.source_sha256,
        "features": features,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output", type=Path, help="GeoJSON file to write")
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    args = parser.parse_args(argv)
    try:
        layer = to_geojson(load_uswtdb_archive(args.archive.read_bytes()))
        args.output.write_text(
            json.dumps(layer, separators=(",", ":")) + "\n", encoding="utf-8"
        )
    except (OSError, ValueError) as error:
        print(f"USWTDB GeoJSON build failed: {error}", file=sys.stderr)
        return 1
    print(
        f"{len(layer['features'])} turbines, release {layer['release']}: {args.output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
