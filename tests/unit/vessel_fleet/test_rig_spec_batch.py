"""Synthetic rig sheets for the four-operator PDF pipeline (#1102)."""

import hashlib
from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest
import yaml
from reportlab.pdfgen.canvas import Canvas

from worldenergydata.vessel_fleet.collectors.spec_pdf_collector import SpecPdfCollector
from worldenergydata.vessel_fleet.dedup.deduplicator import deduplicate_fleet
from worldenergydata.vessel_fleet.parsers.rig_summary import parse_rig_summary_text
from worldenergydata.vessel_fleet.storage.parquet import ParquetStore


def sheet(*lines):
    stream = BytesIO()
    pdf = Canvas(stream)
    for i, line in enumerate(lines):
        pdf.drawString(30, 750 - i * 20, line)
    if not lines:
        pdf.rect(20, 20, 100, 100)
    pdf.save()
    return stream.getvalue()


def test_semi_sub_sheet(tmp_path, monkeypatch):
    data = sheet(
        "Pontoon dimensions: 100 m x 15 m x 8 m",
        "Column diameter: 40 ft",
        "Column spacing: 60 m",
        "Column count: 4",
        'BOP Rams Cameron 18-3/4" 15,000 psi',
        'BOP Annular 18-3/4" 10,000 psi',
        'Marine Riser 21" OD, 75 ft long per joint',
        "Riser capacity: 10,000 ft",
        "Derrick NOV 210 ft high with 40 ft x 40 ft base",
        "Hookload Capacity (Main) 1,250 st",
        "DP System DP Class 3",
    )
    collector = SpecPdfCollector(name="sample", owner="Sample", cache_dir=tmp_path)
    monkeypatch.setattr(collector, "get_bytes", lambda url: data)
    [row] = collector.collect_from_urls({"Example": "https://example.org/rig.pdf"})
    expected = {
        "PONTOON_LENGTH_M": 100,
        "PONTOON_WIDTH_M": 15,
        "PONTOON_HEIGHT_M": 8,
        "COLUMN_DIAMETER_M": 12.2,  # 40 ft * 0.3048 m/ft to one decimal
        "COLUMN_SPACING_M": 60,
        "COLUMN_COUNT": 4,
        "BOP_SIZE_IN": 18.75,
        "BOP_PRESSURE_PSI": 15000,
        "BOP_MANUFACTURER": "Cameron",
        "RISER_SIZE_IN": 21,
        "RISER_LENGTH_FT": 10000,
        "DERRICK_HEIGHT_FT": 210,
        "HOOKLOAD_RATING_KIPS": 2500,
        "DP_CLASS": 3,
    }
    assert expected.items() <= row.items()


@pytest.mark.parametrize(
    "line,bore,pressure",
    [
        ("BOPRams 2xShafferNXT18-3/4”15,000psitriple", 18.75, 15000),
        ('BOP Rams 2 x Cameron double RAMS 13-5/8" 10k psi', 13.625, 10000),
        ("Depth 25,000 ft    BOP   NOV NXT 6 ram 15,000 psi 18-3/4 in", 18.75, 15000),
        ("BOP Stack Hydril 18 ¾” 15,000psi", 18.75, 15000),
    ],
)
def test_bop_formats(line, bore, pressure):
    row = parse_rig_summary_text(line)
    assert row["BOP_SIZE_IN"] == bore
    assert row["BOP_PRESSURE_PSI"] == pressure


def test_joint_length_and_other_equipment_do_not_supply_ratings():
    spec = parse_rig_summary_text(
        'Marine Riser 21" OD, 90 ft long per joint, with 4" lines, 5,000 psi\n'
        'BOP Annular 18-3/4" 10,000 psi\nBOP Handling 500 psi\n'
        "Derrick 2 x 1,000 st\nColumn stabilized unit\n"
        "Pontoon Length: 200 ft\nColumn diameter: 15\n"
        "Riser Details: type H, 133 joints 75 ft length"
    )
    assert spec == {
        "RISER_SIZE_IN": 21,
        "RISER_JOINT_COUNT": 133,
        "RISER_JOINT_LENGTH_FT": 75,
        "PONTOON_LENGTH_M": 61.0,
    }


def test_shifted_dimensions_are_withheld():
    spec = parse_rig_summary_text(
        "Drilling Depth: 12,000 ft\nLength: 40,000 ft\nBreadth: 748 ft\nDepth: 137 ft"
    )
    assert not {"LOA_M", "BEAM_M", "DEPTH_M", "DRILLING_DEPTH_RATING_FT"} & spec.keys()


def test_scrape_download_cache_and_fusion(tmp_path, monkeypatch, caplog):
    from scripts.vessel_fleet.collect_rig_spec_pdfs import collect_operator

    calls = []
    url = "https://example.org/"
    fleet = [
        dict(
            VESSEL_NAME=name,
            DATA_SOURCE="contractor_fleet_page",
            DATA_SOURCE_URL=url + name + ".pdf",
            LOA_M=50,
            BEAM_M=20,
        )
        for name in ("Alpha", "Beta", "Scan")
    ]
    sheets = [sheet("Length: 300 ft"), sheet("Breadth: 100 ft"), sheet()]

    def download(self, link):
        calls.append(link)
        return sheets[len(calls) - 1]

    monkeypatch.setattr(SpecPdfCollector, "get_bytes", download)
    for _ in range(2):
        assert collect_operator("noble", tmp_path, tmp_path, fleet) == 2
    assert calls == [r["DATA_SOURCE_URL"] for r in fleet]
    assert "Scan" in caplog.text
    store = ParquetStore(tmp_path / "raw/spec_details")
    rows = store.load("noble_pdf.parquet")
    assert len(rows) == 2
    assert rows[0]["DATA_SOURCE_URL"] == calls[0]
    assert rows[0]["COLLECTION_DATE"]
    assert rows[0]["PDF_SHA256"] == hashlib.sha256(sheets[0]).hexdigest()
    manual = dict(VESSEL_NAME="Beta", DATA_SOURCE="manual", LOA_M=60)
    merged = deduplicate_fleet(fleet + rows + [manual])
    a, b, scan = merged
    assert (a["LOA_M"], a["BEAM_M"]) == (91.4, 20)
    assert (b["LOA_M"], b["BEAM_M"]) == (60, 30.5)
    assert scan == fleet[-1]


def test_verified_archive_never_substitutes_yaml_specs(tmp_path, caplog):
    from scripts.vessel_fleet.collect_rig_spec_pdfs import collect_operator

    base = tmp_path / "raw/spec_pdfs/transocean"
    base.mkdir(parents=True)
    archive = tmp_path / "archive"
    (archive / "transocean").mkdir(parents=True)
    data = sheet("Length: 300 ft")
    digest = hashlib.sha256(data).hexdigest()
    vessels, files = {}, {}
    for name, payload in [("Good", data), ("Bad", sheet("Length: 400 ft"))]:
        filename = name + ".pdf"
        (archive / "transocean" / filename).write_bytes(payload)
        vessels[name] = dict(pdf=filename, specs={"LOA_M": 999}, rig_type="drillship")
        files[filename] = dict(url="https://example.org/" + filename, sha256=digest)
    (base / "manifest.yaml").write_text(
        yaml.safe_dump(dict(files=files, retrieved="2025-01-02"))
    )
    (base / "extracted_specs.yaml").write_text(
        yaml.safe_dump(dict(vessels=vessels, owner="Example"))
    )
    assert collect_operator("transocean", tmp_path, tmp_path, [], archive) == 1
    [row] = ParquetStore(tmp_path / "raw/spec_details").load("transocean_pdf.parquet")
    assert row["LOA_M"] == 91.4
    assert row["COLLECTION_DATE"] == "2025-01-02"
    assert "Bad" in caplog.text and "mismatch" in caplog.text


@pytest.mark.parametrize("bad", ["15, 00 psi", "0 psi", "15,000 psi", "5k psi"])
def test_annular_and_malformed_stack_pressures_are_omitted(bad):
    line = f'BOP Annular 18-3/4" {bad}'
    assert "BOP_PRESSURE_PSI" not in parse_rig_summary_text(line)
    if bad in ("15, 00 psi", "0 psi"):
        assert "BOP_PRESSURE_PSI" not in parse_rig_summary_text(
            line.replace("Annular", "Stack")
        )


def test_html_response_does_not_poison_cache(tmp_path, monkeypatch):
    collector = SpecPdfCollector(name="sample", owner="Sample", cache_dir=tmp_path)
    monkeypatch.setattr(collector, "get_bytes", lambda url: b"<html>not a PDF</html>")
    assert collector.collect_from_urls({"sample": "https://example.org/spec.pdf"}) == []
    assert not list(tmp_path.glob("*.pdf"))


def test_riser_capacity_keeps_joint_and_load_units_separate():
    spec = parse_rig_summary_text(
        "Marine Riser Sample 21” , 1,750 st (1,587.5 mt)\n"
        'Marine Riser Sample 21", 75 ft long per joint'
    )
    assert spec["RISER_CAPACITY_ST"] == 1750
    assert spec["RISER_JOINT_LENGTH_FT"] == 75
    assert "RISER_LENGTH_FT" not in spec


def test_annular_after_column_gap_is_not_stack():
    assert not parse_rig_summary_text('BOP    Annular 18-3/4" 10,000 psi')


def test_duplicate_download_is_not_assigned_to_two_rigs(tmp_path, monkeypatch, caplog):
    from scripts.vessel_fleet.collect_rig_spec_pdfs import collect_operator

    payload = sheet("Length: 600 ft")
    monkeypatch.setattr(SpecPdfCollector, "get_bytes", lambda self, url: payload)
    fleet = [
        dict(VESSEL_NAME=name, DATA_SOURCE_URL="https://example.org/" + name + ".pdf")
        for name in ("First", "Second")
    ]
    assert collect_operator("borr", tmp_path, tmp_path, fleet) == 1
    assert "duplicate" in caplog.text


def test_missing_pdf_draft_does_not_clear_fleet_draft_or_condition():
    fleet = dict(
        VESSEL_NAME="Test",
        DATA_SOURCE="contractor_fleet_page",
        DRAFT_M=6.1,
        RAW_DRAFT_LOAD_LINE_FT=20.0,
    )
    pdf = dict(
        VESSEL_NAME="Test",
        DATA_SOURCE="contractor_spec_pdf",
        DRAFT_M=float("nan"),
        RAW_DRAFT_LOAD_LINE_FT=float("nan"),
    )
    [merged] = deduplicate_fleet([fleet, pdf])
    assert (merged["DRAFT_M"], merged["RAW_DRAFT_LOAD_LINE_FT"]) == (6.1, 20.0)


def test_published_batch_has_distinct_sourced_engineering_records():
    from scripts.vessel_fleet.collect_rig_spec_pdfs import FIELDS, OPERATORS

    root = Path(__file__).resolve().parents[3]
    store = ParquetStore(root / "data/modules/vessel_fleet/raw/spec_details")
    digests = set()
    for operator in OPERATORS:
        rows = store.load(f"{operator}_pdf.parquet")
        assert rows
        for row in rows:
            assert row["DATA_SOURCE"] == "contractor_spec_pdf"
            assert row["DATA_SOURCE_URL"].startswith("https://")
            assert row["COLLECTION_DATE"]
            assert len(row["PDF_SHA256"]) == 64
            assert row["PDF_SHA256"] not in digests
            digests.add(row["PDF_SHA256"])
            assert any(pd.notna(row.get(k)) for k in FIELDS)
    assert len(digests) >= 50


def test_parenthesized_hull_labels_keep_depth_distinct_from_draft():
    row = parse_rig_summary_text(
        "Overall Dimensions .... 250ft (L) x 200ft (W) x 30ft (D)\n"
        "Drafts .... 22ft\nDisplacement .... 44092 Kips"
    )
    assert (row["LOA_M"], row["BEAM_M"], row["DEPTH_M"]) == (76.2, 61.0, 9.1)
    assert "RAW_DRAFT_LOAD_LINE_FT" not in row
