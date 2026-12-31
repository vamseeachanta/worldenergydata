"""Synthetic draft pairs must retain one source through fusion and storage."""

import csv
import importlib.util
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from worldenergydata.vessel_fleet.dedup.deduplicator import _merge_records
from worldenergydata.vessel_fleet.storage.parquet import ParquetStore


def load_script(name):
    path = Path(__file__).resolve().parents[3] / "scripts/vessel_fleet" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("source", ["bsee_war", "contractor_spec_pdf", "manual"])
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("condition", [{}, {"RAW_DRAFT_LOAD_LINE_FT": None}])
def test_winning_draft_clears_condition_from_other_source(source, reverse, condition):
    old = {"DATA_SOURCE": source, "DRAFT_M": 6.7, "RAW_DRAFT_LOAD_LINE_FT": 21.9}
    new = {"DATA_SOURCE": "contractor_spec_pdf", "DRAFT_M": 6.1, **condition}
    records = [new, old] if reverse else [old, new]

    merged = _merge_records(records)

    old_wins = source == "manual" or (source == "contractor_spec_pdf" and reverse)
    assert merged["DRAFT_M"] == (6.7 if old_wins else 6.1)
    assert merged["RAW_DRAFT_LOAD_LINE_FT"] == (21.9 if old_wins else None)
    assert old["RAW_DRAFT_LOAD_LINE_FT"] == 21.9
    assert new == {"DATA_SOURCE": "contractor_spec_pdf", "DRAFT_M": 6.1, **condition}


@pytest.mark.parametrize("missing_draft", [{}, {"DRAFT_M": None}])
@pytest.mark.parametrize("condition", [None, 21.9])
def test_record_without_draft_cannot_relabel_existing_pair(missing_draft, condition):
    draft = {"DATA_SOURCE": "bsee_war", "DRAFT_M": 6.1, "RAW_DRAFT_LOAD_LINE_FT": 20.0}
    unrelated = {
        "DATA_SOURCE": "manual",
        "BEAM_M": 35.0,
        "RAW_DRAFT_LOAD_LINE_FT": condition,
        **missing_draft,
    }

    merged = _merge_records([draft, unrelated])

    assert merged["DRAFT_M"] == 6.1
    assert merged["RAW_DRAFT_LOAD_LINE_FT"] == 20.0
    assert merged["BEAM_M"] == 35.0


@pytest.mark.parametrize("source", ["bsee_war", "contractor_spec_pdf"])
@pytest.mark.parametrize(
    "condition, expected",
    [
        ({}, None),
        ({"RAW_DRAFT_LOAD_LINE_FT": None}, None),
        ({"RAW_DRAFT_LOAD_LINE_FT": 20.0}, 20.0),
    ],
)
def test_raw_write_fuse_readback(tmp_path, monkeypatch, source, condition, expected):
    ingest = load_script("ingest_contractor_spec_pdfs")
    fuse = load_script("fuse_and_deduplicate")
    old = {
        "vessels": {
            "Rig": {
                "specs": {
                    "DRAFT_M": 6.7,
                    "RAW_DRAFT_LOAD_LINE_FT": 21.9,
                }
            }
        }
    }
    new = {"vessels": {"Rig": {"specs": {"DRAFT_M": 6.1, **condition}}}}
    assert ingest.write_raw_source(old, tmp_path, {}, "01-old") == 1
    assert ingest.write_raw_source(new, tmp_path, {}, "02-new") == 1
    raw = ParquetStore(tmp_path / "raw/spec_pdf_dimensions")
    [record] = raw.load("01-old.parquet")
    record["DATA_SOURCE"] = source
    raw.save([record], "01-old.parquet")
    monkeypatch.setattr(sys, "argv", ["fuse", "--data-dir", str(tmp_path)])

    assert fuse.main() == 0

    [record] = ParquetStore(tmp_path / "curated").load("drilling_rigs.parquet")
    assert record["DRAFT_M"] == 6.1
    assert record["RAW_DRAFT_LOAD_LINE_FT"] == expected
    with (tmp_path / "curated/drilling_rigs.csv").open(newline="") as handle:
        [exported] = csv.DictReader(handle)
    assert exported["DRAFT_M"] == "6.1"
    assert exported["RAW_DRAFT_LOAD_LINE_FT"] == (
        "" if expected is None else str(expected)
    )


@pytest.mark.parametrize("condition", [{}, {"RAW_DRAFT_LOAD_LINE_FT": None}])
def test_merge_preserves_optional_condition_field(condition):
    older = {"DRAFT_M": 6.7, **condition}
    newer = {"DRAFT_M": 6.1}

    assert _merge_records([older, newer]) == {"DRAFT_M": 6.1, **condition}


def _write_raw_rig(tmp_path, name):
    ingest = load_script("ingest_contractor_spec_pdfs")
    doc = {"vessels": {name: {"specs": {"DRAFT_M": 6.1}}}}
    assert ingest.write_raw_source(doc, tmp_path, {}, "01-new") == 1


def _write_curated(tmp_path, names):
    curated = tmp_path / "curated"
    curated.mkdir(parents=True, exist_ok=True)
    path = curated / "drilling_rigs.csv"
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["RIG_NAME", "DATA_SOURCE"])
        for name in names:
            writer.writerow([name, "bsee_war"])
    return path


def test_fuse_refuses_to_drop_named_rigs(tmp_path, monkeypatch):
    # #407: a narrower raw set must not silently replace the curated table.
    fuse = load_script("fuse_and_deduplicate")
    _write_raw_rig(tmp_path, "Rig")
    path = _write_curated(tmp_path, ["Rig", "Lost Rig"])
    before = path.read_bytes()
    monkeypatch.setattr(sys, "argv", ["fuse", "--data-dir", str(tmp_path)])

    assert fuse.main() == 1
    assert path.read_bytes() == before
    assert not (tmp_path / "curated/drilling_rigs.parquet").exists()


def test_fuse_allow_drop_writes_narrower_table(tmp_path, monkeypatch):
    fuse = load_script("fuse_and_deduplicate")
    _write_raw_rig(tmp_path, "Rig")
    path = _write_curated(tmp_path, ["Rig", "Lost Rig"])
    monkeypatch.setattr(
        sys, "argv", ["fuse", "--data-dir", str(tmp_path), "--allow-drop"]
    )

    assert fuse.main() == 0
    with path.open(newline="") as handle:
        assert len(list(csv.DictReader(handle))) == 1


def test_dropped_named_rigs_matches_normalised_names(tmp_path):
    fuse = load_script("fuse_and_deduplicate")
    path = _write_curated(tmp_path, ["Noble  Globetrotter", "West Capella", ""])

    dropped = fuse.dropped_named_rigs(path, [{"VESSEL_NAME": "noble globetrotter"}])

    assert dropped == ["West Capella"]
    assert fuse.dropped_named_rigs(tmp_path / "absent.csv", []) == []


@pytest.mark.parametrize(
    "value",
    [
        float("nan"),
        np.float64("nan"),
        None,
        pd.NA,
        np.int32(7),
        True,
        np.bool_(True),
        1 + 2j,
        datetime(2026, 1, 1),
        timedelta(days=1),
    ],
)
def test_dropped_named_rigs_ignores_non_text_names(tmp_path, value):
    # #407: the drilling frame turns a contractor row's missing RIG_NAME into
    # NaN; the guard must not crash, and a non-text value is never a kept rig.
    fuse = load_script("fuse_and_deduplicate")
    path = _write_curated(tmp_path, ["Kept Rig", "Lost Rig"])
    records = [
        {"VESSEL_NAME": value, "RIG_NAME": "Kept Rig"},
        {"VESSEL_NAME": value, "RIG_NAME": value},
    ]

    assert fuse.dropped_named_rigs(path, records) == ["Lost Rig"]


def test_fuse_guard_reads_contractor_rows_without_rig_name(tmp_path, monkeypatch):
    # Packaged raw/bsee_war rows carry VESSEL_NAME and RIG_NAME, both set and
    # equal. Contractor spec rows carry only VESSEL_NAME, so the drilling
    # frame turns their RIG_NAME into NaN (130 packaged rows, first Arabia I).
    fuse = load_script("fuse_and_deduplicate")
    _write_raw_rig(tmp_path, "Rig")
    ParquetStore(tmp_path / "raw/bsee_war").save(
        [
            {
                "VESSEL_NAME": "War Rig",
                "RIG_NAME": "War Rig",
                "VESSEL_CATEGORY": "drilling_rig",
                "DATA_SOURCE": "bsee_war",
            }
        ],
        "war.parquet",
    )
    path = _write_curated(tmp_path, ["Rig", "War Rig", "Lost Rig"])
    before = path.read_bytes()
    seen = []
    row_names = fuse._row_names

    def spy(row):
        seen.append(row)
        return row_names(row)

    monkeypatch.setattr(fuse, "_row_names", spy)
    monkeypatch.setattr(sys, "argv", ["fuse", "--data-dir", str(tmp_path)])

    assert fuse.main() == 1
    assert path.read_bytes() == before
    fused_rows = [row for row in seen if "DATA_SOURCE_URL" in row]
    assert all(isinstance(row["VESSEL_NAME"], str) for row in fused_rows)
    fused = {row["VESSEL_NAME"]: row for row in fused_rows}
    assert sorted(fused) == ["Rig", "War Rig"]
    assert pd.isna(fused["Rig"]["RIG_NAME"])
    assert fused["War Rig"]["RIG_NAME"] == "War Rig"
    assert fuse.dropped_named_rigs(path, list(fused.values())) == ["Lost Rig"]


_HULL_COLUMNS = (
    "HULL_NAME RIG_TYPE IMO_NUMBER IMO_SOURCE_URL OWNER RIG_STATUS STATUS_DATE"
    " OWNER_BASIS SOURCE_URL SOURCE_LOCATOR ACCESS_DATE NOTES"
).split()
_LINK_COLUMNS = (
    "RIG_NAME HULL_NAME LINK_BASIS SOURCE_URL ACCESS_DATE REASON_UNRESOLVED"
).split()


def _write_hull_tables(tmp_path, hulls, links=()):
    curated = tmp_path / "curated"
    curated.mkdir(parents=True, exist_ok=True)
    url = "https://example.org/fleet"
    with (curated / "rig_hulls.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(_HULL_COLUMNS)
        for name in hulls:
            writer.writerow(
                [
                    name,
                    "jack_up",
                    "",
                    "",
                    "Owner Co",
                    "active_fleet",
                    "",
                    "fleet_page",
                    url,
                    "",
                    "2026-12-18",
                    "",
                ]
            )
    with (curated / "rig_name_links.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(_LINK_COLUMNS)
        for name, hull in links:
            writer.writerow([name, hull, "same_hull", url, "2026-12-18", ""])


def test_fuse_keeps_rigs_listed_only_in_hull_table(tmp_path, monkeypatch):
    # #407: rows added from curated/rig_hulls.csv have no raw/ source; a
    # rebuild must add them again instead of refusing (or dropping) them.
    fuse = load_script("fuse_and_deduplicate")
    _write_raw_rig(tmp_path, "Rig")
    _write_hull_tables(tmp_path, ["Rig", "Hull Only Rig"])
    _write_curated(tmp_path, ["Rig", "Hull Only Rig"])
    monkeypatch.setattr(sys, "argv", ["fuse", "--data-dir", str(tmp_path)])

    assert fuse.main() == 0

    rows = ParquetStore(tmp_path / "curated").load("drilling_rigs.parquet")
    by_name = {row.get("RIG_NAME") or row["VESSEL_NAME"]: row for row in rows}
    assert set(by_name) == {"Rig", "Hull Only Rig"}
    assert by_name["Hull Only Rig"]["DATA_SOURCE"] == "rig_hulls"
    assert by_name["Hull Only Rig"]["OWNER"] == "Owner Co"
    assert by_name["Rig"]["HULL_NAME"] == "Rig"


def test_fuse_puts_hull_facts_on_spec_sheet_rows_in_a_mixed_raw_set(
    tmp_path, monkeypatch
):
    # After-merge read of #2722: spec-sheet raw rows carry only VESSEL_NAME;
    # next to BSEE rows (RIG_NAME) they reach the hull match with RIG_NAME
    # None, so each listed spec-sheet rig was added a second time.
    from worldenergydata.vessel_fleet.exporters.war_export import (
        export_war_to_vessel_fleet,
    )

    fuse = load_script("fuse_and_deduplicate")
    _write_raw_rig(tmp_path, "Spec Ship")
    war = export_war_to_vessel_fleet(
        pd.DataFrame(
            {"RIG_NAME": ["Other Rig"], "DATA_SOURCE_URL": ["https://www.bsee.gov"]}
        )
    )
    ParquetStore(tmp_path / "raw/bsee_war").save(war, "war_fleet.parquet")
    _write_hull_tables(tmp_path, ["Spec Ship"])
    monkeypatch.setattr(sys, "argv", ["fuse", "--data-dir", str(tmp_path)])

    assert fuse.main() == 0

    rows = ParquetStore(tmp_path / "curated").load("drilling_rigs.parquet")
    names = sorted(row.get("RIG_NAME") or row["VESSEL_NAME"] for row in rows)
    assert names == ["Other Rig", "Spec Ship"]
    spec = next(row for row in rows if row["VESSEL_NAME"] == "Spec Ship")
    assert spec["DATA_SOURCE"] == "contractor_spec_pdf"
    assert spec["DRAFT_M"] == 6.1
    assert spec["HULL_NAME"] == "Spec Ship"
    assert spec["OWNER"] == "Owner Co"
    assert spec["RIG_STATUS"] == "active_fleet"


def test_fuse_preserves_parquet_without_csv(tmp_path, monkeypatch):
    fuse = load_script("fuse_and_deduplicate")
    _write_raw_rig(tmp_path, "Rig")
    curated = tmp_path / "curated"
    curated.mkdir()
    path = curated / "drilling_rigs.parquet"
    pd.DataFrame({"RIG_NAME": ["Rig", "Lost Rig"]}).to_parquet(path)
    before = path.read_bytes()
    monkeypatch.setattr(sys, "argv", ["fuse", "--data-dir", str(tmp_path)])

    assert fuse.main() == 1
    assert path.read_bytes() == before
    assert not path.with_suffix(".csv").exists()
