#!/usr/bin/env python3
# ABOUTME: Builds the 3D field architecture page for one BSEE field from public files.
# ABOUTME: Usage: build_field_scene_3d.py --config config/field_scene_3d/mars-ursa.json --raw-dir DIR
"""Build a 3D field architecture scene from public BSEE and BOEM files.

Inputs are the extracted public downloads listed in the config under
``inputs``. ``--raw-dir`` holds one folder per archive (see the README beside
the config). ``--dl-dir`` is optional and holds the archives themselves, so
their SHA-256 values can be shown in the sources panel.

Example::

    python scripts/bsee/build_field_scene_3d.py \
        --config config/field_scene_3d/mars-ursa.json \
        --raw-dir /data/field-architecture-3d/raw \
        --dl-dir /data/field-architecture-3d/dl \
        --retrieved-utc 2026-12-01T03:51:00Z \
        --out site_assets/field-architecture-3d/mars-ursa.html
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from worldenergydata.bsee.visualization import field_scene_3d as fs

INPUTS = {
    "boreholes": {
        "file": "Borehole/BoreholeRawData/mv_boreholes_all.txt",
        "archive": "BoreholeRawData.zip",
        "url": "https://www.data.bsee.gov/Well/Files/BoreholeRawData.zip",
        "publisher": "BSEE Data Center",
        "title": "Borehole raw data",
        "used_for": "well list, surface and bottom-hole locations, depths, water depth, status",
    },
    "surveys": {
        "file": "dsptsdelimit/dsptsdelimit.txt",
        "archive": "dsptsdelimit.ZIP",
        "url": "https://www.data.bsee.gov/Well/Files/dsptsdelimit.ZIP",
        "publisher": "BSEE Data Center",
        "title": "Directional survey points",
        "used_for": "well path stations",
    },
    "structures": {
        "file": "PlatStrucRawData/PlatStrucRawData/mv_platstruc_structures.txt",
        "archive": "PlatStrucRawData.zip",
        "url": "https://www.data.bsee.gov/Platform/Files/PlatStrucRawData.zip",
        "publisher": "BSEE Data Center",
        "title": "Platform structures raw data",
        "used_for": "host position, structure type, water depth, install date",
    },
    "deepqual": {
        "file": "DeepQualRawData/DeepQualRawData/mv_deep_water_field_leases.txt",
        "archive": "DeepQualRawData.zip",
        "url": "https://www.data.bsee.gov/Other/Files/DeepQualRawData.zip",
        "publisher": "BSEE Data Center",
        "title": "Deepwater qualified field leases",
        "used_for": "field lease blocks, discovery and first production dates",
    },
    "pipeline_points": {
        "file": "PipeLocRawData/PipeLocRawData/mv_pipelinelocation.txt",
        "archive": "PipeLocRawData.zip",
        "url": "https://www.data.bsee.gov/Pipeline/Files/PipeLocRawData.zip",
        "publisher": "BSEE Data Center",
        "title": "Pipeline location raw data",
        "used_for": "pipeline plan route points",
    },
    "pipeline_master": {
        "file": "pplmastdelimit/pplmastdelimit.txt",
        "archive": "pplmastdelimit.zip",
        "url": "https://www.data.bsee.gov/Pipeline/Files/pplmastdelimit.zip",
        "publisher": "BSEE Data Center",
        "title": "Pipeline masters",
        "used_for": "pipeline origin, destination, status, size and product",
    },
    "pipeline_layer": {
        "file": "ppl_arcs/ppl_arcs.dbf",
        "archive": "ppl_arcs.zip",
        "url": "https://www.data.boem.gov/Mapping/Files/ppl_arcs.zip",
        "publisher": "BOEM Data Center",
        "title": "Pipelines GIS layer (attribute table)",
        "used_for": "pipeline operator and current status",
    },
}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--config", required=True, type=Path)
    ap.add_argument("--raw-dir", required=True, type=Path)
    ap.add_argument("--dl-dir", type=Path, help="folder with the downloaded archives")
    ap.add_argument(
        "--boreholes", type=Path, help="override path of mv_boreholes_all.txt"
    )
    ap.add_argument(
        "--borehole-archive", type=Path, help="archive to hash for the borehole file"
    )
    ap.add_argument(
        "--retrieved-utc", default="", help="download time shown in the sources"
    )
    ap.add_argument("--borehole-retrieved-utc", default="")
    ap.add_argument(
        "--out", type=Path, help="defaults to the output path in the config"
    )
    ap.add_argument("--json-out", type=Path, help="also write the scene JSON here")
    args = ap.parse_args(argv)

    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    raw = args.raw_dir

    def path(key: str) -> Path:
        if key == "boreholes" and args.boreholes:
            return args.boreholes
        return raw / INPUTS[key]["file"]

    info = fs.read_field_blocks(path("deepqual"), cfg["bsee_field_code"])
    # Additional configured blocks extend the geographic selection.
    extra = [tuple(b) for b in cfg.get("extra_blocks", [])]
    info["blocks"] = sorted(set(info["blocks"]) | set(extra))
    boreholes = fs.read_boreholes(path("boreholes"), info["blocks"])
    surveys = fs.read_surveys(path("surveys"), [b["api12"] for b in boreholes])
    structures = fs.read_structures(
        path("structures"), info["blocks"], cfg["bsee_field_code"]
    )
    print(
        f"{cfg['bsee_field_code']}: {len(info['blocks'])} blocks, {len(boreholes)} boreholes, "
        f"{len(surveys)} with survey stations, {len(structures)} structures",
        file=sys.stderr,
    )

    # First pass without pipelines gives the extent; pipelines are then read for it.
    sources = []
    for key, meta in INPUTS.items():
        archive = None
        if key == "boreholes" and args.borehole_archive:
            archive = args.borehole_archive
        elif args.dl_dir:
            archive = args.dl_dir / meta["archive"]
        retrieved = args.retrieved_utc
        if key == "boreholes" and args.borehole_retrieved_utc:
            retrieved = args.borehole_retrieved_utc
        sources.append(
            {
                "publisher": meta["publisher"],
                "title": meta["title"],
                "url": meta["url"],
                "retrieved_utc": retrieved or "date not recorded",
                "sha256": fs.sha256_file(archive)
                if archive and archive.is_file()
                else "",
                "used_for": meta["used_for"],
            }
        )

    common = dict(
        title=cfg["title"],
        field_code=cfg["bsee_field_code"],
        field_info={**info, "blocks": [" ".join(b) for b in info["blocks"]]},
        boreholes=boreholes,
        surveys=surveys,
        structures=structures,
        sources=sources,
        margin_m=float(cfg.get("margin_m", 2500.0)),
        generated_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    draft = fs.build_scene(**common)
    frame = fs.LocalFrame(draft["origin"]["lon"], draft["origin"]["lat"])
    ex, ey = draft["extent"]["x"], draft["extent"]["y"]
    lon_a, lat_a = frame.lonlat(ex[0], ey[0])
    lon_b, lat_b = frame.lonlat(ex[1], ey[1])
    lon_range, lat_range = (lon_a, lon_b), (lat_a, lat_b)
    seq_ranges: dict[str, tuple[int, int]] = {}
    points = fs.read_pipeline_points(
        path("pipeline_points"), lon_range, lat_range, seq_ranges
    )
    attrs = fs.read_pipeline_master(path("pipeline_master"), points)
    for seg, row in fs.read_pipeline_attributes(path("pipeline_layer"), points).items():
        # Keep the masters' product, size code and named endpoints. The GIS
        # layer supplies the current status, operator and missing attributes.
        master = attrs.setdefault(seg, {})
        master.update({
            k: v for k, v in row.items()
            if v and (k == "STATUS_COD" or not master.get(k))
        })
    scene = fs.build_scene(
        **common,
        pipeline_points=points,
        pipeline_attributes=attrs,
        pipeline_seq_ranges={seg: seq_ranges[seg] for seg in points},
    )

    out = fs.render_field_scene_html(scene, args.out or Path(cfg["output"]))
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(scene, indent=1), encoding="utf-8")
    print(json.dumps(scene["counts"]), file=sys.stderr)
    print(f"wrote {out} ({out.stat().st_size / 1e6:.2f} MB)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
