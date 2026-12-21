"""Offline checks for the reviewed UK offshore tables and monthly inputs."""

import csv
import hashlib
import io
import json
from pathlib import Path

import pytest
import yaml

from scripts.hse.build_uk_offshore_statistics import check_source, render_counts

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data/modules/hse/uk_offshore"
URL = "https://example.org/hsr2025.pdf"
PDF = b"%PDF-synthetic"


@pytest.fixture
def reviewed():
    return {
        "url": URL,
        "sha256": hashlib.sha256(PDF).hexdigest(),
        "years": [2024, 2025],
        "provisional_years": [2025],
        "tables": [
            {
                "figure": 10,
                "page": 16,
                "pdf_page": 18,
                "series": "injuries",
                "counts": {"fatal": [0, 1], "non_fatal": [4, 3]},
            }
        ],
    }


def link(year):
    return {
        "text": f"Annual offshore statistics and regulatory activity report {year}",
        "url": f"https://example.org/hsr{year}.pdf",
    }


def test_reviewed_tables_keep_zeros_and_distinguish_provisional_counts(reviewed):
    check_source(reviewed, PDF, [link(2024), link(2025)])
    rows = list(csv.DictReader(io.StringIO(render_counts(reviewed))))
    assert len(rows) == 4
    assert rows[0] == {
        "year": "2024",
        "provisional": "false",
        "series": "injuries",
        "category": "fatal",
        "count": "0",
        "figure": "10",
        "page": "16",
        "pdf_page": "18",
        "source_url": URL,
    }
    assert rows[-1]["provisional"] == "true"
    assert rows[-1]["count"] == "3"


def test_fresh_review_required_for_replacement_or_new_report(reviewed):
    with pytest.raises(ValueError, match="digest"):
        check_source(reviewed, PDF + b"revision", [link(2025)])
    for links in ([], [link(2025), link(2026)], [link(2025) | {"url": URL + ".new"}]):
        with pytest.raises(ValueError, match="listing"):
            check_source(reviewed, PDF, links)


@pytest.mark.parametrize(
    "bad", [[1], [1, 2, 3], [0, None], [-1, 0], [True, 2], [0.5, 1]]
)
def test_counts_must_be_complete_nonnegative_integers(reviewed, bad):
    reviewed["tables"][0]["counts"]["fatal"] = bad
    with pytest.raises(ValueError):
        render_counts(reviewed)


def test_held_counts_match_review_config_and_inventory():
    reviewed = json.loads((DATA / "reviewed.json").read_text())
    output = (DATA / "annual_counts.csv").read_text()
    assert output == render_counts(reviewed)
    config = yaml.safe_load((ROOT / "config/hse/monthly_sources.yml").read_text())
    sources = {s["id"]: s for s in config["sources"] if s["enabled"]}
    report = sources["uk_hse_offshore_report"]
    assert report["kind"] == "bulk_file" and report["expect"] == "pdf"
    assert report["urls"] == [reviewed["url"]]
    assert report["licence"] == reviewed["licence"]
    inventory = yaml.safe_load((DATA.parent / "source_inventory.yml").read_text())
    key = "uk_hse_offshore_statistics"
    entry = next(s for s in inventory["sources"] if s["id"] == key)
    assert sources[key]["urls"] == [entry["url"]] == [reviewed["listing"]["url"]]
    for record in (reviewed, reviewed["listing"]):
        assert record["retrieved_at_utc"].startswith(entry["checked"] + "T")
        assert record["retrieved_at_utc"].endswith("Z")
        assert len(bytes.fromhex(record["sha256"])) == 32
    assert entry["held"] == "yes"
    assert ROOT / entry["held_where"] == DATA / "annual_counts.csv"
    rows = list(csv.DictReader(io.StringIO(output)))
    assert len(rows) == entry["held_records"] == 100
    assert len({(r["year"], r["series"], r["category"]) for r in rows}) == 100
    assert max(r["year"] for r in rows) == entry["held_latest_date"] == "2025"
    assert {r["year"] for r in rows if r["provisional"] == "true"} == {"2025"}
    assert all(r["source_url"] == report["urls"][0] for r in rows)


def test_published_counts_against_figure_columns():
    # Hand sums down the count columns of figures 8–10, excluding rates.
    # The last column also appears in the narrative on printed pages 13 and 16.
    with (DATA / "annual_counts.csv").open(encoding="utf-8", newline="") as table:
        rows = list(csv.DictReader(table))
    expected = {
        ("dangerous_occurrences", "8", "14", "16"): [
            249,
            217,
            223,
            209,
            174,
            236,
            175,
            174,
            177,
            184,
        ],
        ("releases", "9", "15", "17"): [100, 108, 100, 128, 94, 91, 75, 85, 91, 67],
        ("injuries", "10", "16", "18"): [98, 84, 106, 98, 58, 65, 72, 78, 108, 99],
    }
    for key, totals in expected.items():
        series = [
            r
            for r in rows
            if (r["series"], r["figure"], r["page"], r["pdf_page"]) == key
        ]
        for year, total in enumerate(totals, 2016):
            assert (
                sum(int(r["count"]) for r in series if r["year"] == str(year)) == total
            )
    # The release rows on these two pages overlap, but have different populations.
    latest = {
        (r["series"], r["category"]): int(r["count"])
        for r in rows
        if r["year"] == "2025"
    }
    assert latest["dangerous_occurrences", "hydrocarbon_releases"] == 53
    assert latest["releases", "non_process"] == 17
    assert latest["injuries", "fatal"] == 1
    assert latest["injuries", "non_fatal"] == 98
