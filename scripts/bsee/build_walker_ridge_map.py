"""Rebuild the #37 display from the unmodified, offline BOEM response."""

import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode

from worldenergydata.bsee.visualization.block_map import render_svg

DATA = Path(__file__).resolve().parents[2] / "docs/data"
BLOCKS = {
    ("WR", "758"): "Jack",
    ("WR", "759"): "Jack",
    ("WR", "678"): "St. Malo",
    ("WR", "540"): "Julia",
    ("WR", "583"): "Julia",
    ("WR", "584"): "Julia",
    ("WR", "627"): "Julia",
    ("WR", "628"): "Julia",
}
LAYER = "https://gis.boem.gov/arcgis/rest/services/BOEM_BSEE/GOA_Layers/MapServer/6"
DIGEST = "38efdafeb6e6be0934a3789ed028f568ab2904cc334e3a657e520c30082f71a9"


def source_url() -> str:
    numbers = ",".join(f"'{number:>5}'" for _, number in sorted(BLOCKS))
    return (
        LAYER
        + "/query?"
        + urlencode(
            {
                "where": f"PROT_NUMBER='NG15-06' AND BLOCK_NUMBER IN ({numbers})",
                "outFields": "PROT_NUMBER,BLOCK_NUMBER,BLK_FED_APRV_DT",
                "outSR": 4326,
                "f": "geojson",
            }
        )
    )


def build_map(raw: bytes) -> str:
    """Limit the dated source and CRS declaration to the reviewed extract."""
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("BOEM response changed. Review the source before rebuilding.")
    document = json.loads(raw)
    for feature in document["features"]:
        props = feature["properties"]
        if props["PROT_NUMBER"] != "NG15-06":
            raise ValueError("Expected Walker Ridge (NG15-06)")
        props.update(area="WR", block=props["BLOCK_NUMBER"].strip())
    document["source"] = {
        "source_id": source_url(),
        "release": "BOEM / BSEE OCS lease blocks, retrieved 2026-12-21T14:14:39Z",
        "sha256": DIGEST,
        "terms": "US federal public domain, BOEM / BSEE. Display only. "
        "https://www.boem.gov/about-boem/copyright-restrictions-and-permissions",
        "crs": "EPSG:4326",
        "units": "degrees",
    }
    return render_svg(document, BLOCKS, title="Walker Ridge · Selected OCS blocks")


if __name__ == "__main__":
    page = build_map((DATA / "walker-ridge.geojson").read_bytes())
    (DATA / "walker-ridge.svg").write_text(page, encoding="utf-8", newline="\n")
