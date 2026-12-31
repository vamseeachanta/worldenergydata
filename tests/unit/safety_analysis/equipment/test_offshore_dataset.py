"""The stored offshore incident table and the appendix generated from it."""

import csv
import json
import shutil
from pathlib import Path

import pytest

from worldenergydata.safety_analysis.equipment.__main__ import main
from worldenergydata.safety_analysis.equipment.classify import (
    COLUMNS,
    EquipmentFailureRow,
)
from worldenergydata.safety_analysis.equipment.dataset import (
    BSEE_HEADER,
    MANIFEST,
    TABLE,
    check_bsee_header,
    read_dataset,
    write_dataset,
)
from worldenergydata.safety_analysis.equipment.table import query

ROOT = Path(__file__).resolve().parents[4]
STORED = ROOT / "data/modules/hse/equipment_failures"
EXAMPLES = ROOT / "docs/hse/examples/code-variation"


def test_stored_table_has_the_expected_shape_and_counts():
    rows, stats, manifest = read_dataset(STORED)
    with open(STORED / TABLE, encoding="utf-8", newline="") as fh:
        assert tuple(next(csv.reader(fh))) == tuple(COLUMNS)
    # 13 + 7 + 28 + 3 + 343 + 79 + 4 = 477
    assert manifest["rows_by_equipment_class"] == {
        "riser": 13,
        "mooring_line": 7,
        "pipeline": 28,
        "jack_up": 3,
        "lifting_rigging": 343,
        "wellhead_conductor": 79,
        "fpso_topsides": 4,
    }
    assert len(rows) == 477
    assert (
        stats[0].records_classified
        == len({r.source_record_id for r in rows if r.source_id == stats[0].source_id})
        == 451
    )
    for name, count in manifest["rows_by_equipment_class"].items():
        assert len(query(rows, name)) == count
    # 2,795 PHMSA reports less 2,777 onshore = 18 offshore; 10 more from BSEE.
    pipeline = query(rows, "pipeline")
    assert sum(r.source_id == "phmsa_hazardous_liquid" for r in pipeline) == 2795 - 2777
    assert sum(r.source_id.startswith("bsee") for r in pipeline) == 10
    assert manifest["onshore_rows_left_out"] == {"pipeline": 2777}
    assert [s.records_read for s in stats] == [2035, 2795]


def test_every_source_has_address_date_licence_and_digest():
    _, stats, _ = read_dataset(STORED)
    for source in stats:
        assert source.url.startswith("https://")
        assert source.retrieved and source.licence and len(source.sha256) == 64


def test_no_onshore_row_and_no_facility_name():
    rows, _, _ = read_dataset(STORED)
    assert not any(r.equipment_subclass == "onshore" for r in rows)
    assert sum("[facility name withheld]" in r.event_text for r in rows) == 1


def test_an_edited_table_is_refused(tmp_path):
    folder = tmp_path / "copy"
    shutil.copytree(STORED, folder)
    with open(folder / TABLE, "a", encoding="utf-8") as fh:
        fh.write("extra\n")
    with pytest.raises(ValueError, match="does not match the digest"):
        read_dataset(folder)


@pytest.mark.parametrize(
    "header",
    [
        BSEE_HEADER[:-1],  # a column is gone
        BSEE_HEADER + ("REMARKS",),  # a column is new
        (BSEE_HEADER[1], BSEE_HEADER[0]) + BSEE_HEADER[2:],  # the order changed
    ],
)
def test_a_changed_bsee_header_stops_the_build(tmp_path, header):
    path = tmp_path / "x.txt"
    path.write_text(",".join(f'"{n}"' for n in header) + "\n", encoding="cp1252")
    with pytest.raises(ValueError, match="changed shape"):
        check_bsee_header(path)


def test_the_expected_bsee_header_passes(tmp_path):
    path = tmp_path / "x.txt"
    path.write_text(",".join(f'"{n}"' for n in BSEE_HEADER) + "\r\n", encoding="cp1252")
    check_bsee_header(path)


@pytest.mark.network
def test_live_bsee_file_still_has_the_expected_shape(tmp_path):
    """Runs in the nightly job; by hand with WED_NIGHTLY=1 and -m network."""
    import io
    import zipfile

    import httpx

    reply = httpx.get("https://www.data.bsee.gov/Other/Files/IncInvRawData.zip")
    reply.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(reply.content)) as zf:
        (name,) = [n for n in zf.namelist() if n.endswith("/mv_acc_investigations.txt")]
        path = tmp_path / "x.txt"
        path.write_bytes(zf.read(name))
    check_bsee_header(path)
    assert path.read_bytes().count(b"\n") > 2000


def row(**over) -> EquipmentFailureRow:
    values = dict.fromkeys(COLUMNS, "")
    values.update(
        equipment_class="pipeline",
        source_id="phmsa_hazardous_liquid",
        date="2012-01-01",
        failure_modes="loss_of_containment",
        fatality=False,
        injury=False,
        pollution=True,
    )
    values.update(over)
    return EquipmentFailureRow(**values)


def test_onshore_rows_are_counted_but_not_stored(tmp_path):
    rows = [
        row(equipment_subclass="onshore"),
        row(equipment_subclass="onshore"),
        row(equipment_subclass="offshore"),
        row(
            source_id="bsee_incident_investigations",
            equipment_subclass="not_stated",
            event_text="Well Control on Prince TLP",
        ),
    ]
    manifest = write_dataset(rows, [], tmp_path)
    assert (manifest["rows"], manifest["onshore_rows_left_out"]) == (2, {"pipeline": 2})
    stored, _, _ = read_dataset(tmp_path)
    assert [r.event_text for r in stored] == [
        "",
        "Well Control on [facility name withheld]",
    ]


@pytest.mark.parametrize(
    "equipment_class, letter, name",
    [
        ("pipeline", "D1", "pipeline-hse-appendix.md"),
        ("lifting_rigging", "D2", "lifting-rigging-hse-appendix.md"),
    ],
)
def test_the_report_appendix_is_reproduced(tmp_path, equipment_class, letter, name):
    """Exit code 0 means every lesson names its answer in the report."""
    stored = (EXAMPLES / name).read_text(encoding="utf-8")
    missing = [
        line.removeprefix("Missing data: ")
        for line in stored.splitlines()
        if line.startswith("Missing data: ")
    ]
    out = tmp_path / name
    code = main(
        [
            "section",
            "--dataset",
            str(STORED),
            "--alerts",
            str(ROOT / "data/modules/hse/safety_alerts/safety_alert_index.csv"),
            "--design-links",
            str(EXAMPLES / "design-links.json"),
            "--equipment-class",
            equipment_class,
            "--letter",
            letter,
            "--missing-data",
            "".join(missing),
            "--out",
            str(out),
        ]
    )
    assert code == 0
    assert out.read_text(encoding="utf-8") == stored


def test_manifest_is_the_only_other_file():
    assert {p.name for p in STORED.iterdir()} == {TABLE, MANIFEST}
    assert json.loads((STORED / MANIFEST).read_text())["schema_version"] == 1
