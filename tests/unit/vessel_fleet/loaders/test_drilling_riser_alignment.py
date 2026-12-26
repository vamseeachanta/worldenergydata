"""Delimiter integrity and semantic anchors for the canonical component CSV."""

import csv
import hashlib
import re
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from worldenergydata.vessel_fleet.loaders.drilling_riser_loader import (
    _DATA_DIR,
    DrillingRiserLoader,
)

CSV_NAME = "drilling_riser_components.csv"
QUERY_VALUES = {
    "COMPONENT_TYPE": "riser_joint",
    "OD_IN": 21,
    "PRESSURE_RATING_PSI": 5000,
    "BORE_SIZE_IN": 21,
    "BOP_TYPE": "subsea",
    "MANUFACTURER": "Synthetic",
}
# Withdrawn API Spec 16R in any spelling or case, joined ("API16R") or not.
# The lookarounds spare API Spec 16RCD; \b would miss "API16R" and "API_16R".
WITHDRAWN_16R = r"(?i)(?<!\d)16R(?![A-Z0-9])"
# API 16F is a Specification; "STD 16F" names the wrong document type.
STD_16F = r"(?i)\bSTD\s*16F\b"
TEXT_DIGEST = "2247debd8400009bcdfa9d8e74142b08f744d045e74d62f6d93891dd7acc9e83"
EXPECTED_IDS = """
RJ-21-75-BARE RJ-21-75-BUOY RJ-21-50-PUP RJ-21-40-PUP RJ-21-75-HW
RJ-18.75-75-BARE RJ-18.75-75-BUOY RJ-18.75-50-PUP
BOP-SUB-18.75-15K BOP-SUB-18.75-20K BOP-SUB-18.75-15K-NOV
BOP-SURF-13.625-5K BOP-SURF-18.75-10K
LMRP-18.75-15K LMRP-18.75-20K LMRP-18.75-15K-NOV
FJ-UPPER-21 FJ-LOWER-21 FJ-UPPER-18.75 FJ-LOWER-18.75
TJ-21-50 TJ-21-75 TJ-18.75-50
RJ-21-75-NOV-MERLIN RJ-21-75-NOV-MERLIN-BUOY RJ-21-75-CAM
RJ-21-75-CAM-BUOY RJ-21-75-HYD RJ-21-75-S135 RJ-21-50-PUP-NOV
RJ-21-30-PUP RJ-18.75-75-NOV RJ-18.75-75-CAM RJ-21.5-75-BARE
RJ-24-75-BARE RJ-24-75-BUOY
""".split()


def test_canonical_width_and_text_preservation():
    """The 36 records repaired under #1046 stay byte-identical, first and in order.

    Issue #698 grows the catalog by appending rows only, so the pinned digest
    covers the header and the first 36 records rather than the whole file.
    The digest is over the raw bytes, commas included, so a comma moved inside
    a pinned record is caught even when the field count stays 31.
    """
    raw = (_DATA_DIR / CSV_NAME).read_bytes()
    rows = list(csv.reader(raw.decode().splitlines()))
    assert len(rows) >= 37
    assert all(len(row) == 31 for row in rows)
    assert [row[0] for row in rows[1:37]] == EXPECTED_IDS
    assert len(set(EXPECTED_IDS)) == 36
    pinned = b"".join(raw.splitlines(keepends=True)[:37])
    assert hashlib.sha256(pinned).hexdigest() == TEXT_DIGEST


@pytest.mark.parametrize("width", [29, 30, 32])
def test_bad_width_rejected_before_pandas(tmp_path: Path, width: int):
    header = (_DATA_DIR / CSV_NAME).read_text().splitlines()[0]
    (tmp_path / CSV_NAME).write_text(header + "\n" + ",".join(["x"] * width))
    loader = DrillingRiserLoader(tmp_path)
    with patch("pandas.read_csv") as read_csv:
        with pytest.raises(ValueError, match=rf"line 2.*expected 31.*actual {width}"):
            loader.load()
        read_csv.assert_not_called()
    assert loader._df is None


def test_physical_line_number_after_quoted_newline(tmp_path: Path):
    (tmp_path / CSV_NAME).write_text(
        'COMPONENT_ID,DATA_SOURCE,NOTES\nA,public,"first\nsecond"\nB,public\n'
    )
    with pytest.raises(ValueError, match="line 4.*expected 3.*actual 2"):
        DrillingRiserLoader(tmp_path).load()


def test_valid_quoted_fields_and_cache(tmp_path: Path):
    (tmp_path / CSV_NAME).write_text(
        "COMPONENT_ID,DATA_SOURCE,NOTES,COMPONENT_TYPE,OD_IN,"
        "PRESSURE_RATING_PSI,BORE_SIZE_IN,BOP_TYPE,MANUFACTURER\n"
        'A,"public, source","first\nsecond",riser_joint,21,5000,21,subsea,Synthetic\n'
    )
    loader = DrillingRiserLoader(tmp_path)
    df = loader.load()
    assert df.iloc[0]["DATA_SOURCE"] == "public, source"
    assert df.iloc[0]["NOTES"] == "first\nsecond"
    assert loader.load() is df


@pytest.mark.parametrize("field", ["DATA_SOURCE", "NOTES"])
@pytest.mark.parametrize("value", ["", "   "])
def test_empty_provenance_rejected(tmp_path: Path, field: str, value: str):
    row = {
        **QUERY_VALUES,
        "COMPONENT_ID": "A",
        "DATA_SOURCE": "public",
        "NOTES": "test",
    }
    row[field] = value
    pd.DataFrame([row]).to_csv(tmp_path / CSV_NAME, index=False)
    loader = DrillingRiserLoader(tmp_path)
    with pytest.raises(ValueError, match=field):
        loader.load()
    assert loader._df is None


@pytest.mark.parametrize("field", ["DATA_SOURCE", "NOTES"])
def test_missing_provenance_column_rejected(tmp_path: Path, field: str):
    row = {
        **QUERY_VALUES,
        "COMPONENT_ID": "A",
        "DATA_SOURCE": "public",
        "NOTES": "test",
    }
    del row[field]
    pd.DataFrame([row]).to_csv(tmp_path / CSV_NAME, index=False)
    with pytest.raises(ValueError, match=field):
        DrillingRiserLoader(tmp_path).load()


def test_canonical_provenance_populated():
    df = DrillingRiserLoader().load()
    for field in ("DATA_SOURCE", "NOTES"):
        assert df[field].notna().all()
        assert df[field].str.strip().ne("").all()
    # The issuer is deliberately not pinned; citations identify a document.
    sources = df["DATA_SOURCE"]
    assert sources.map(lambda value: isinstance(value, str)).all()
    assert sources.eq(sources.str.strip()).all()
    assert sources.str.match(r"^[A-Za-z].*\d").all()
    # API withdrew Spec 16R on 1 May 2018 (notice of 8 Jan 2018); its riser
    # coupling content is in API Spec 16F, 2nd edition. A row may not rest on
    # the withdrawn document at all, in any spelling ("API Spec 16R",
    # "API 16R 2001", "API 16R / ..."). API Spec 16RCD is a separate, current
    # document, so the token match stops at a word boundary.
    assert not sources.str.contains(WITHDRAWN_16R, regex=True).any()
    # API 16F is a Specification, not a Standard (API 2025 catalogue:
    # Spec 16F, 2nd edition, November 2017, product G16F02).
    assert not sources.str.contains(STD_16F, regex=True).any()


@pytest.mark.parametrize(
    "source,withdrawn",
    [
        ("API 16R", True),
        ("API Spec 16R", True),
        ("API 16R 2001", True),
        ("API 16R / API STD 16F", True),
        ("API 16R / API 53", True),
        ("API/16R", True),
        ("API Spec 16r", True),
        ("API Spec 16r / API 53", True),
        ("api spec 16r", True),
        ("API16R", True),
        ("api16r", True),
        ("API_16R", True),
        ("API Spec 16RCD", False),
        ("API Spec 16rcd", False),
        ("API 116R", False),
        ("API Spec 16F", False),
        ("API 16A / API 53", False),
    ],
)
def test_withdrawn_16r_guard_matches_every_spelling(source: str, withdrawn: bool):
    assert bool(re.search(WITHDRAWN_16R, source)) is withdrawn


def test_lowercase_16r_in_canonical_csv_is_caught(tmp_path: Path):
    """After-merge read of #2828: a lowercase citation must fail the guard."""
    df = DrillingRiserLoader().load()
    row = df.index[df["COMPONENT_ID"] == "RJ-21-10-PUP"]
    assert len(row) == 1
    df.loc[row, "DATA_SOURCE"] = "API Spec 16r / API 53"
    df.to_csv(tmp_path / CSV_NAME, index=False)
    sources = DrillingRiserLoader(tmp_path).load()["DATA_SOURCE"]
    assert sources.str.contains(WITHDRAWN_16R, regex=True).sum() == 1


@pytest.mark.parametrize(
    "source,wrong_type",
    [
        ("API STD 16F", True),
        ("API Std 16F", True),
        ("API 16R / API STD 16F", True),
        ("API Spec 16F", False),
        ("API STD 53", False),
    ],
)
def test_std_16f_guard(source: str, wrong_type: bool):
    assert bool(re.search(STD_16F, source)) is wrong_type


@pytest.mark.parametrize(
    "component_id,anchors",
    [
        (
            "RJ-21-75-BUOY",
            {
                "OD_IN": 21.0,
                "LENGTH_FT": 75.0,
                "BUOYANCY_OD_IN": 49.0,
                "PRESSURE_RATING_PSI": 5000.0,
                "DATA_SOURCE": "API Spec 16F",
            },
        ),
        (
            "BOP-SUB-18.75-20K",
            {
                "BOP_TYPE": "subsea",
                "BORE_SIZE_IN": 18.75,
                "HEIGHT_FT": 38.0,
                "ANNULAR_COUNT": 1,
                "SHEAR_RAM_COUNT": 2,
                "PIPE_RAM_COUNT": 3,
                "CASING_SHEAR_RAM": True,
                "DATA_SOURCE": "API 16A / API 53",
            },
        ),
        (
            "LMRP-18.75-15K",
            {
                "BORE_SIZE_IN": 18.75,
                "HEIGHT_FT": 18.0,
                "ANNULAR_COUNT": 1,
                "CONNECTOR_TYPE": "H-4 collet",
                "DATA_SOURCE": "API 16A / API 53",
            },
        ),
        (
            "TJ-21-50",
            {
                "STROKE_FT": 50.0,
                "OUTER_BARREL_LENGTH_FT": 65.0,
                "INNER_BARREL_LENGTH_FT": 45.0,
                "DATA_SOURCE": "API Spec 16F",
            },
        ),
        (
            "FJ-UPPER-21",
            {
                "MAX_ANGLE_DEG": 10.0,
                "STIFFNESS_FT_KIP_PER_DEG": 15.0,
                "POSITION": "upper",
                "DATA_SOURCE": "API Spec 16F",
            },
        ),
        (
            "FJ-LOWER-21",
            {
                "MAX_ANGLE_DEG": 10.0,
                "STIFFNESS_FT_KIP_PER_DEG": 20.0,
                "POSITION": "lower",
                "DATA_SOURCE": "API Spec 16F",
            },
        ),
        (
            "FJ-UPPER-18.75",
            {
                "MAX_ANGLE_DEG": 10.0,
                "STIFFNESS_FT_KIP_PER_DEG": 12.0,
                "POSITION": "upper",
                "DATA_SOURCE": "API Spec 16F",
            },
        ),
        (
            "FJ-LOWER-18.75",
            {
                "MAX_ANGLE_DEG": 10.0,
                "STIFFNESS_FT_KIP_PER_DEG": 18.0,
                "POSITION": "lower",
                "DATA_SOURCE": "API Spec 16F",
            },
        ),
    ],
)
def test_type_specific_anchors(component_id: str, anchors: dict):
    row = DrillingRiserLoader().get_by_id(component_id)
    assert row is not None
    for field, expected in anchors.items():
        assert row[field] == expected, (component_id, field)
    if component_id.startswith("FJ-"):
        assert pd.isna(row["CASING_SHEAR_RAM"])
    if component_id.startswith("TJ-"):
        assert pd.isna(row["POSITION"])


@pytest.mark.parametrize(
    "kind,empty_columns,numeric_columns",
    [
        ("riser_joint", slice(15, 29), ["OD_IN", "LENGTH_FT"]),
        ("bop", slice(22, 29), ["BORE_SIZE_IN", "HEIGHT_FT", "PIPE_RAM_COUNT"]),
        ("lmrp", slice(19, 28), ["BORE_SIZE_IN", "HEIGHT_FT", "ANNULAR_COUNT"]),
        (
            "telescopic_joint",
            slice(15, 25),
            ["STROKE_FT", "OUTER_BARREL_LENGTH_FT", "INNER_BARREL_LENGTH_FT"],
        ),
        ("flex_joint", slice(15, 22), ["MAX_ANGLE_DEG", "STIFFNESS_FT_KIP_PER_DEG"]),
    ],
)
def test_every_row_follows_type_layout(kind, empty_columns, numeric_columns):
    df = DrillingRiserLoader().get_by_type(kind)
    if kind == "flex_joint":
        # Generic intermediate rows (#698) carry no numbers yet; the
        # intermediate-flex test checks that they stay blank.
        assert df["POSITION"].isin(["upper", "intermediate", "lower"]).all()
        df = df[df["POSITION"] != "intermediate"]
        assert len(df) == 4
    assert not df.empty
    assert df.iloc[:, empty_columns].isna().all().all()
    for field in numeric_columns:
        assert pd.to_numeric(df[field], errors="raise").gt(0).all()
    if kind == "lmrp":
        assert df["CONNECTOR_TYPE"].isin(["H-4 collet", "mandrel"]).all()
    if kind == "flex_joint":
        assert df["POSITION"].isin(["upper", "lower"]).all()
        assert df.iloc[:, 25:29].isna().all().all()


@pytest.mark.parametrize(
    "content,line_number",
    [
        ('"unterminated\n', 1),
        ('COMPONENT_ID,DATA_SOURCE,NOTES\nA,public,"unterminated\n', 2),
    ],
)
def test_malformed_quotes_raise_value_error(tmp_path, content, line_number):
    (tmp_path / CSV_NAME).write_text(content)
    with pytest.raises(ValueError, match=rf"Malformed CSV at line {line_number}"):
        DrillingRiserLoader(tmp_path).load()


@pytest.mark.parametrize("blank_lines", ["middle", "trailing"])
def test_empty_physical_lines_preserve_loaded_rows(
    tmp_path: Path, blank_lines: str
) -> None:
    content = (_DATA_DIR / CSV_NAME).read_text()
    expected = DrillingRiserLoader().load()
    if blank_lines == "middle":
        header, records = content.split("\n", 1)
        content = header + "\n\n" + records
    else:
        content += "\n"
    (tmp_path / CSV_NAME).write_text(content)
    pd.testing.assert_frame_equal(DrillingRiserLoader(tmp_path).load(), expected)


def test_short_row_after_blank_line_reports_physical_line(tmp_path: Path) -> None:
    (tmp_path / CSV_NAME).write_text("A,B,C\n\nx,y\n")
    with pytest.raises(ValueError, match="line 3.*expected 3.*actual 2"):
        DrillingRiserLoader(tmp_path).load()


def test_whitespace_only_line_is_not_empty(tmp_path: Path) -> None:
    header = (_DATA_DIR / CSV_NAME).read_text().splitlines()[0]
    (tmp_path / CSV_NAME).write_text(header + "\n   \n")
    with pytest.raises(ValueError, match="line 2.*expected 31.*actual 1"):
        DrillingRiserLoader(tmp_path).load()


def test_delimiter_only_record_requires_provenance(tmp_path: Path) -> None:
    header = (_DATA_DIR / CSV_NAME).read_text().splitlines()[0]
    (tmp_path / CSV_NAME).write_text(header + "\n" + "," * 30 + "\n")
    with pytest.raises(ValueError, match="DATA_SOURCE must be populated"):
        DrillingRiserLoader(tmp_path).load()


@pytest.mark.parametrize(
    "fields",
    [
        ["COMPONENT_ID"],
        ["DATA_SOURCE", "NOTES"],
        ["COMPONENT_TYPE"],
        ["OD_IN"],
        ["PRESSURE_RATING_PSI"],
        ["BORE_SIZE_IN"],
        ["BOP_TYPE"],
        ["MANUFACTURER"],
    ],
)
def test_missing_required_columns_remain_uncached(
    tmp_path: Path, fields: list[str]
) -> None:
    df = DrillingRiserLoader().load().drop(columns=fields)
    df.to_csv(tmp_path / CSV_NAME, index=False)
    loader = DrillingRiserLoader(tmp_path)
    for _ in range(2):
        with pytest.raises(ValueError, match="Missing required column") as error:
            loader.load()
        for field in fields:
            assert field in str(error.value)
        assert loader._df is None
