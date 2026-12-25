"""Recorded NOAA CRM volume 3 subset: bytes match the fetch receipt (#935).

The fixture is the exact body ``fetch_crm_subset`` received for the planned
2 x 2 request at row and column indices 0-1 of ``crm_vol3`` (NOAA NCEI U.S.
Coastal Relief Model, US Government public domain). Axis lengths 13201 x 10801
are from NOAA's crm_vol3.nc.dds, and the corner coordinates (24.0 N, -87.0 E)
from its .das ``actual_range``; both were retrieved 2026-12-25 at
https://www.ngdc.noaa.gov/thredds/dodsC/crm/crm_vol3.nc.dds and .das. The values
are source elevations (units meters, positive up per the .das); datum and
suitability are not evaluated here.
"""

import hashlib
import json
from pathlib import Path

from worldenergydata.field_development.coastal_relief import (
    CrmVolume,
    IndexRange,
    plan_crm_subset,
)

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "coastal_relief"
RECEIPT = FIXTURES / "crm_vol3_z_0-1_0-1.receipt.json"


def load_receipt() -> dict:
    return json.loads(RECEIPT.read_text(encoding="utf-8"))


def test_recorded_subset_matches_receipt_hash_and_size():
    receipt = load_receipt()
    body = (FIXTURES / receipt["filename"]).read_bytes()
    assert len(body) == receipt["size_bytes"] == 322
    assert hashlib.sha256(body).hexdigest() == receipt["sha256"]
    assert receipt["sha256"] == (
        "64ae01de27cdaf58a70f47ba28802216d469a6cc66d2eeda55e49b069fa59a5b"
    )


def test_receipt_records_source_url_and_retrieval_date():
    receipt = load_receipt()
    assert receipt["source_id"] == "noaa_ncei_coastal_relief"
    assert receipt["retrieved_at"] == "2026-12-25T00:20:26Z"
    volume = CrmVolume(
        "crm_vol3",
        "https://www.ngdc.noaa.gov/thredds/fileServer/crm/crm_vol3.nc",
        "https://www.ngdc.noaa.gov/thredds/dodsC/crm/crm_vol3.nc",
    )
    rows = IndexRange(start=0, stop=1, stride=1, length=13201)
    columns = IndexRange(start=0, stop=1, stride=1, length=10801)
    assert receipt["url"] == plan_crm_subset(
        volume, rows, columns, grid_name="z", max_cells=4
    )


def test_recorded_subset_is_the_planned_dap_ascii_grid():
    text = (FIXTURES / load_receipt()["filename"]).read_text(encoding="ascii")
    assert text.startswith("Dataset {")
    assert "Float32 z[y = 2][x = 2];" in text
    # Corner coordinates equal the .das actual_range minima (24.0, -87.0).
    assert "z.y[2]\n24.0, " in text
    assert "z.x[2]\n-87.0, " in text
    assert "\r" not in text
