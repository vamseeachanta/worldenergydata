"""Tests for the unit-rate database and its validating loader (#1922).

The first block pins a sample of curated rows so an edit that changes a stored
rate, its derivation or its conversion fails here. The rest exercises the
contract by mutating copies of curated rows.
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import pytest

from worldenergydata.cost import unit_rates as ur

ROOT = Path(__file__).resolve().parents[3]
CURATED_DIR = ROOT / "data" / "modules" / "cost" / "curated"
TODAY = date(2026, 12, 19)


@pytest.fixture(scope="module")
def rows() -> list[dict[str, str]]:
    return ur.load_rates(ROOT, today=TODAY)


@pytest.fixture(scope="module")
def by_id(rows) -> dict[str, dict[str, str]]:
    return {r["RATE_ID"]: r for r in rows}


@pytest.fixture(scope="module")
def checks() -> dict:
    return {
        "index": ur.load_index(CURATED_DIR),
        "evidence_urls": ur._evidence_urls(CURATED_DIR),
    }


def _validate(rows: list[dict[str, str]], checks: dict) -> None:
    ur.validate_rows(rows, TODAY, **checks)


def _edited(by_id, rid: str, **changes: str) -> list[dict[str, str]]:
    row = dict(by_id[rid])
    row.update(changes)
    return [row]


# ---- pinned sample -------------------------------------------------------

PINNED = {
    # rate_id: (kind, value, low, high, currency, money year, factor, converted value, low, high)
    "inst-granmorgu-saipem-2024": (
        "point",
        "10.00",
        "",
        "",
        "USD",
        "2024",
        "1.0000",
        "10.00",
        "",
        "",
    ),
    "inst-qatargas-mcdermott-2023": (
        "range",
        "",
        "3.95",
        "7.89",
        "USD",
        "2023",
        "1.0295",
        "",
        "4.07",
        "8.12",
    ),
    "inst-sakarya-subsea7-2023": (
        "lower_bound",
        "",
        "8.93",
        "",
        "USD",
        "2023",
        "1.0295",
        "",
        "9.19",
        "",
    ),
    "inst-payara-saipem-2019": (
        "upper_bound",
        "",
        "",
        "6.77",
        "USD",
        "2019",
        "1.2270",
        "",
        "",
        "8.31",
    ),
    "inst-mariner-subsea7-2013": (
        "point",
        "4.40",
        "",
        "",
        "USD",
        "2013",
        "1.3466",
        "5.93",
        "",
        "",
    ),
    "sub-payara-technipfmc-2020": (
        "range",
        "",
        "12.20",
        "24.39",
        "USD",
        "2020",
        "1.2119",
        "",
        "14.79",
        "29.56",
    ),
    "sub-jack-stmalo-cameron-2010": (
        "point",
        "19.17",
        "",
        "",
        "USD",
        "2010",
        "1.4385",
        "27.58",
        "",
        "",
    ),
    "flt-moho-nord-tlp-hhi-2013": (
        "point",
        "47945",
        "",
        "",
        "USD",
        "2013",
        "1.3466",
        "64563",
        "",
        "",
    ),
}


@pytest.mark.parametrize("rid", sorted(PINNED))
def test_pinned_rows(by_id, rid):
    row = by_id[rid]
    got = tuple(
        row[c]
        for c in (
            "VALUE_KIND",
            "RATE_VALUE",
            "RATE_LOW",
            "RATE_HIGH",
            "CURRENCY",
            "MONEY_YEAR",
            "CONVERSION_FACTOR",
            "CONVERTED_VALUE",
            "CONVERTED_LOW",
            "CONVERTED_HIGH",
        )
    )
    assert got == PINNED[rid]
    assert row["CONVERSION_INDEX"] == "index_cpi"
    assert row["CONVERTED_MONEY_YEAR"] == "2024"


def test_pinned_derivations(by_id):
    assert by_id["inst-granmorgu-saipem-2024"]["DERIVATION"].startswith(
        "RATE_VALUE = 1900 / (100 + 90)"
    )
    assert by_id["sub-payara-technipfmc-2020"]["DERIVATION"].startswith(
        "RATE_LOW = 500 / 41; RATE_HIGH = 1000 / 41"
    )
    assert by_id["inst-sakarya-subsea7-2023"]["QUOTED_TEXT"].startswith(
        "the contract is worth over $750 million"
    )


def test_culzean_notes_state_the_condensate_line_and_export_only_basis(by_id):
    # The cited article gives a 22-inch, 52 km export line and a 3.6 km
    # condensate pipe-in-pipe (#2658); the note must not call the length absent.
    row = by_id["inst-culzean-subsea7-2015"]
    assert "not stated" not in row["NOTES"]
    assert "3.6 km pipe-in-pipe" in row["NOTES"]
    assert "3.6 km" in row["SCOPE_NOTE"]
    assert "export line only" in row["NOTES"]
    # Export-only basis kept: 150 / 52, with the both-lines figure stated.
    assert row["RATE_LOW"] == f"{150 / 52:.2f}" == "2.88"
    assert f"150 / 55.6 = {150 / 55.6:.2f}" in row["NOTES"]


SUBSEA7_ZINIA_RELEASE = (
    "https://www.subsea7.com/en/media/company-news/2018/"
    "subsea-7-awarded-contract-offshore-angola.html"
)


def test_zinia_range_is_the_subsea7_substantial_band(by_id):
    """#2656: USD 150-300 MM is Subsea7's own band (footnote 1), not NS Energy's."""
    row = by_id["inst-zinia2-subsea7-2018"]
    assert row["DERIVATION"].startswith("RATE_LOW = 150 / 36; RATE_HIGH = 300 / 36")
    assert "Subsea7 'substantial' band" in row["DERIVATION"]
    assert row["PAGE_REFERENCE"] == "Subsea7 release footnote (1)"
    assert row["QUOTED_TEXT"] == (
        "Subsea 7 defines a substantial contract as being between "
        "USD 150 million and USD 300 million."
    )
    assert SUBSEA7_ZINIA_RELEASE in row["NOTES"]
    assert "publisher's" not in row["NOTES"] + row["DERIVATION"]
    # A company band, like the Barossa Subsea7 'large' row.
    assert row["CONFIDENCE"] == by_id["inst-barossa-subsea7-2020"]["CONFIDENCE"]
    assert (row["RATE_LOW"], row["RATE_HIGH"]) == ("4.17", "8.33")


def test_every_derivation_reproduces_its_rate(rows):
    """Evaluate each formula's arithmetic and compare it with the stored rate."""
    for row in rows:
        if row["PROVENANCE"] != "derived":
            continue
        for part in row["DERIVATION"].split(";"):
            column, formula = (s.strip() for s in part.split("=", 1))
            arithmetic = (
                formula.split("(", 1)[0]
                if formula.count("(") == 1
                else formula.rsplit(" (", 1)[0]
            )
            expected = eval(
                arithmetic, {"__builtins__": {}}
            )  # noqa: S307 - digits and operators only
            stored = row[column]
            places = len(stored.split(".", 1)[1]) if "." in stored else 0
            assert float(stored) == pytest.approx(round(expected, places)), row[
                "RATE_ID"
            ]


def test_composition(rows):
    valued = [r for r in rows if r["PROVENANCE"] != "todo"]
    todo = [r for r in rows if r["PROVENANCE"] == "todo"]
    assert len(rows) == 32
    assert len(valued) == 20 and len(todo) == 12
    by_cat = {c: sum(r["CATEGORY"] == c for r in valued) for c in ur.CATEGORIES}
    assert by_cat == {
        "steel_plate": 0,
        "line_pipe": 0,
        "installation": 11,
        "subsea_hardware": 6,
        "vessel_day_rate": 0,
        "floater": 3,
    }
    # Categories with too few valued rows name the sources still to read.
    for category in ("steel_plate", "line_pipe", "subsea_hardware", "vessel_day_rate"):
        assert any(r["CATEGORY"] == category for r in todo)


def test_only_usd_rows_are_converted(rows):
    for row in rows:
        if row["CONVERSION_FACTOR"]:
            assert row["CONVERTED_CURRENCY"] == row["CURRENCY"] == "USD"


def test_select_requires_all_filters(rows):
    km = ur.select(
        rows,
        category="installation",
        unit="mm_per_km",
        currency="USD",
        scope="epci_line",
    )
    assert len(km) == 10
    assert "inst-sangomar-sia-2020" not in {r["RATE_ID"] for r in km}
    with pytest.raises(ValueError, match="scope"):
        ur.select(
            rows, category="installation", unit="mm_per_km", currency="USD", scope="any"
        )
    with pytest.raises(ValueError, match="currency"):
        ur.select(
            rows,
            category="installation",
            unit="mm_per_km",
            currency="usd",
            scope="epci_line",
        )


def test_cli_summary(capsys):
    assert ur.main([]) == 0
    assert "installation: 11 valued, 0 todo" in capsys.readouterr().out


# ---- contract --------------------------------------------------------------


@pytest.mark.parametrize(
    "rid, changes, message",
    [
        ("inst-qatargas-mcdermott-2023", {"RATE_VALUE": "5.92"}, "fills exactly"),
        (
            "inst-qatargas-mcdermott-2023",
            {"RATE_LOW": "8.00", "CONVERTED_LOW": "8.24"},
            "below RATE_HIGH",
        ),
        ("inst-sakarya-subsea7-2023", {"VALUE_KIND": "point"}, "fills exactly"),
        (
            "inst-mariner-subsea7-2013",
            {"CONVERSION_FACTOR": "1.3000", "CONVERTED_VALUE": "5.72"},
            "index ratio",
        ),
        ("inst-mariner-subsea7-2013", {"CONVERTED_VALUE": "6.10"}, "factor"),
        ("inst-mariner-subsea7-2013", {"CONVERTED_CURRENCY": "EUR"}, "no FX"),
        ("inst-mariner-subsea7-2013", {"CONVERSION_INDEX": "index_made_up"}, "not in"),
        (
            "inst-mariner-subsea7-2013",
            {"CONVERSION_FACTOR": ""},
            "needs CONVERSION_FACTOR",
        ),
        (
            "inst-mariner-subsea7-2013",
            {"SOURCE_URL": "https://example.org/not-cited"},
            "not cited",
        ),
        ("inst-mariner-subsea7-2013", {"EVIDENCE": "memory"}, "EVIDENCE"),
        ("inst-mariner-subsea7-2013", {"EVIDENCE": "read_at_source"}, "quote"),
        ("inst-mariner-subsea7-2013", {"DERIVATION": ""}, "formula"),
        (
            "inst-mariner-subsea7-2013",
            {"PROVENANCE": "reported", "DERIVATION": ""},
            "QUOTED_TEXT",
        ),
        ("inst-mariner-subsea7-2013", {"SCOPE": "everything"}, "SCOPE"),
        ("inst-mariner-subsea7-2013", {"CURRENCY": "usd"}, "ISO 4217"),
        (
            "inst-mariner-subsea7-2013",
            {"SOURCE_URL": "http://www.offshore-technology.com/"},
            "https",
        ),
        ("inst-mariner-subsea7-2013", {"ACCESSED_DATE": "2027-01-01"}, "past date"),
        (
            "inst-mariner-subsea7-2013",
            {"RATE_VALUE": "-4.40", "CONVERTED_VALUE": "-5.93"},
            "positive",
        ),
        ("steel-plate-usgs-mcs", {"RATE_VALUE": "900"}, "carries no value"),
        ("steel-plate-usgs-mcs", {"PROVENANCE": "guess"}, "PROVENANCE"),
        ("steel-plate-usgs-mcs", {"CATEGORY": "concrete"}, "CATEGORY"),
        ("steel-plate-usgs-mcs", {"RATE_ID": "Steel Plate"}, "RATE_ID"),
    ],
)
def test_contract_rejects(by_id, checks, rid, changes, message):
    with pytest.raises(ValueError, match=message):
        _validate(_edited(by_id, rid, **changes), checks)


def test_non_usd_row_stays_unconverted(by_id, checks):
    blank = dict.fromkeys(ur.CONVERSION_COLUMNS, "")
    rows = _edited(by_id, "inst-mariner-subsea7-2013", CURRENCY="GBP", **blank)
    _validate(rows, checks)


def test_index_currency_must_match_rate_currency(by_id, checks):
    """US CPI cannot escalate a GBP rate even when both currency fields agree."""
    rows = _edited(
        by_id, "inst-mariner-subsea7-2013", CURRENCY="GBP", CONVERTED_CURRENCY="GBP"
    )
    with pytest.raises(ValueError, match="USD index"):
        _validate(rows, checks)


def test_duplicate_ids_rejected(by_id, checks):
    row = by_id["inst-mariner-subsea7-2013"]
    with pytest.raises(ValueError, match="duplicate"):
        _validate([row, row], checks)


def test_header_and_dashes_checked(tmp_path, by_id):
    path = tmp_path / ur.RATES_CSV
    row = dict(by_id["inst-mariner-subsea7-2013"], NOTES="flowline \u2014 riser")
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=ur.COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerow(row)
    with pytest.raises(ValueError, match="dash"):
        ur.load_rates(ROOT, path=path, today=TODAY)
    path.write_text("RATE_ID\nx\n", encoding="utf-8")
    with pytest.raises(ValueError, match="header"):
        ur.load_rates(ROOT, path=path, today=TODAY)
