"""Tests for the field OPEX observations table and its validating loader (#1923).

The pinned sample in ``fixtures/field_opex_synthetic.csv`` is synthetic: it
exercises the contract and is not a disclosure. The curated table is checked
separately for what it actually holds.
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import pytest

from worldenergydata.cost import field_opex as fo

ROOT = Path(__file__).resolve().parents[3]
CURATED = ROOT / "data" / "modules" / "cost" / "curated" / fo.OBSERVATIONS_CSV
SAMPLE = Path(__file__).parent / "fixtures" / "field_opex_synthetic.csv"
TODAY = date(2026, 12, 19)


def _sample() -> list[dict[str, str]]:
    with SAMPLE.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _write(tmp_path: Path, rows: list[dict[str, str]]) -> Path:
    path = tmp_path / fo.OBSERVATIONS_CSV
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fo.COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return path


def _edit(tmp_path: Path, oid: str, **changes: str) -> Path:
    rows = _sample()
    for row in rows:
        if row["OBSERVATION_ID"] == oid:
            row.update(changes)
    return _write(tmp_path, rows)


# --- curated table ----------------------------------------------------------


def test_curated_table_validates_on_read():
    rows = fo.load_observations(ROOT, today=TODAY)
    assert rows, "the curated table should hold at least the candidate sources"


def test_curated_table_holds_no_unsourced_value():
    for row in fo.load_observations(ROOT, today=TODAY):
        if row["PROVENANCE"] == "todo":
            assert not any(row[c] for c in fo.VALUE_COLUMNS), row["OBSERVATION_ID"]
        else:
            assert row["PAGE_REFERENCE"] and row["QUOTED_TEXT"], row["OBSERVATION_ID"]


def test_curated_table_is_canonical_csv():
    raw = CURATED.read_bytes()
    assert b"\r" not in raw and raw.endswith(b"\n")
    raw.decode("utf-8")


# --- pinned sample ----------------------------------------------------------


def test_pinned_sample_loads_unchanged():
    rows = fo.load_observations(path=SAMPLE, today=TODAY)
    assert [r["OBSERVATION_ID"] for r in rows] == [
        "syn-reported",
        "syn-range",
        "syn-derived",
        "syn-todo",
    ]
    reported, ranged, derived, todo = rows
    assert (reported["OPEX_VALUE"], reported["UNIT"], reported["CURRENCY"]) == (
        "1234.5",
        "mm_per_year",
        "USD",
    )
    assert (ranged["OPEX_LOW"], ranged["OPEX_HIGH"], ranged["MONEY_YEAR"]) == (
        "12",
        "18.5",
        "2020",
    )
    assert derived["DERIVATION"].startswith("OPEX_VALUE = 1234.5 /")
    assert not any(todo[c] for c in fo.VALUE_COLUMNS)


def test_select_requires_one_unit_currency_scope_and_basis():
    rows = fo.load_observations(path=SAMPLE, today=TODAY)
    picked = fo.select(
        rows,
        unit="per_boe",
        currency="USD",
        cost_scope="production",
        price_basis="nominal",
    )
    assert [r["OBSERVATION_ID"] for r in picked] == ["syn-derived"]
    assert (
        fo.select(
            rows,
            unit="per_boe",
            currency="GBP",
            cost_scope="lifting",
            price_basis="real",
            asset_scope="hub",
        )[0]["OBSERVATION_ID"]
        == "syn-range"
    )
    with pytest.raises(ValueError):
        fo.select(
            rows,
            unit="usd_per_boe",
            currency="USD",
            cost_scope="production",
            price_basis="nominal",
        )
    with pytest.raises(ValueError):
        fo.select(
            rows,
            unit="per_boe",
            currency="usd",
            cost_scope="production",
            price_basis="nominal",
        )


def test_cli_validates_a_given_file(capsys):
    assert fo.main(["--path", str(SAMPLE)]) == 0
    assert "4 rows valid: reported 2, derived 1, todo 1" in capsys.readouterr().out


# --- rejections -------------------------------------------------------------


@pytest.mark.parametrize(
    ("oid", "changes", "message"),
    [
        ("syn-todo", {"OPEX_VALUE": "10"}, "todo row carries no value"),
        (
            "syn-reported",
            {"QUOTED_TEXT": "Field A costs were high."},
            "not found in QUOTED_TEXT",
        ),
        ("syn-reported", {"DERIVATION": "x"}, "mark it derived"),
        ("syn-derived", {"DERIVATION": ""}, "must show its derivation"),
        ("syn-reported", {"PAGE_REFERENCE": ""}, "PAGE_REFERENCE is required"),
        ("syn-reported", {"COST_SCOPE": ""}, "COST_SCOPE must be one of"),
        ("syn-reported", {"ASSET_SCOPE": "per_boe"}, "ASSET_SCOPE must be one of"),
        ("syn-reported", {"UNIT": "usd_per_boe"}, "UNIT must be one of"),
        ("syn-reported", {"CURRENCY": "US$"}, "ISO 4217"),
        ("syn-reported", {"MONEY_YEAR": "2020"}, "money of its own YEAR"),
        ("syn-range", {"MONEY_YEAR": ""}, "MONEY_YEAR"),
        ("syn-range", {"OPEX_HIGH": ""}, "needs both"),
        ("syn-range", {"OPEX_LOW": "19", "QUOTED_TEXT": "from 19 to 18.5"}, "exceeds"),
        (
            "syn-range",
            {"OPEX_VALUE": "20", "QUOTED_TEXT": "12 to 18.5, 20"},
            "outside its range",
        ),
        ("syn-reported", {"OPEX_VALUE": "-1234.5"}, "positive"),
        ("syn-reported", {"SOURCE_URL": "http://example.invalid/ar-2022.pdf"}, "https"),
        ("syn-reported", {"ACCESSED_DATE": "2027-01-01"}, "full past date"),
        ("syn-reported", {"YEAR": "2030"}, "YEAR"),
        ("syn-reported", {"PROVENANCE": "estimated"}, "PROVENANCE must be one of"),
        ("syn-reported", {"CONFIDENCE": ""}, "CONFIDENCE"),
        ("syn-reported", {"NOTES": "range 1\u20132"}, "en or em dash"),
        ("syn-derived", {"OBSERVATION_ID": "syn-reported"}, "duplicate OBSERVATION_ID"),
    ],
)
def test_invalid_rows_fail_loudly(tmp_path, oid, changes, message):
    path = _edit(tmp_path, oid, **changes)
    with pytest.raises(ValueError, match=message):
        fo.load_observations(path=path, today=TODAY)


def test_same_locator_twice_is_a_duplicate(tmp_path):
    rows = _sample()
    rows.append({**rows[0], "OBSERVATION_ID": "syn-copy"})
    with pytest.raises(ValueError, match="duplicates another row"):
        fo.load_observations(path=_write(tmp_path, rows), today=TODAY)


def test_header_must_match_schema(tmp_path):
    path = tmp_path / fo.OBSERVATIONS_CSV
    path.write_text("FIELD,YEAR\nA,2020\n", encoding="utf-8")
    with pytest.raises(ValueError, match="header"):
        fo.load_observations(path=path, today=TODAY)
