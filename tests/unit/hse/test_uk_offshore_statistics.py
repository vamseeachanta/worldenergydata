"""Offline checks for the reviewed UK offshore tables and monthly inputs."""

import csv
import hashlib
import io
import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
import yaml

from scripts.hse.build_uk_offshore_statistics import check_source, render_counts

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data/modules/hse/uk_offshore"
URL = "https://example.org/hsr2025.pdf"
PDF = b"%PDF-synthetic"


@pytest.fixture
def reviewed():
    review = json.loads((DATA / "reviewed.json").read_text())
    review.update(url=URL, sha256=hashlib.sha256(PDF).hexdigest())
    return review


def link(year):
    return {
        "text": f"Annual offshore statistics and regulatory activity report {year}",
        "url": f"https://example.org/hsr{year}.pdf",
    }


def test_reviewed_tables_keep_zeros_and_distinguish_provisional_counts(reviewed):
    current = link(2025) | {"text": link(2025)["text"] + " (PDF)"}
    check_source(reviewed, PDF, [link(2024), current])
    rows = list(csv.DictReader(io.StringIO(render_counts(reviewed))))
    assert len(rows) == 100
    assert {
        "year": "2024",
        "provisional": "false",
        "series": "injuries",
        "category": "fatal",
        "count": "0",
        "figure": "10",
        "page": "16",
        "pdf_page": "18",
        "source_url": URL,
    } in rows
    assert rows[-1]["provisional"] == "true"
    assert rows[-1]["count"] == "98"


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
    reviewed["tables"][2]["counts"]["fatal"] = [0] * 8 + bad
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


@pytest.mark.parametrize(
    "edition",
    [
        "2026 (PDF)",
        "2026 – provisional",
        "2024/2026",
        "2024/25",
        "forthcoming",
        "2024 (PDF)",
    ],
)
def test_new_or_unclear_listing_requires_review(reviewed, edition):
    from worldenergydata.hse.monthly_refresh_fetch import ListingParser

    parser = ListingParser("https://example.org/")
    parser.feed(f'<a href="hsr2025.pdf">{link(2025)["text"]}</a>')
    href = "hsr2026.pdf" if edition == "2024 (PDF)" else "report.pdf"
    parser.feed(f'<a href="{href}">{link(edition)["text"]}</a>')
    links = [{"url": url, "text": text} for url, text in parser.links.items()]
    with pytest.raises(ValueError, match="listing"):
        check_source(reviewed, PDF, links)


@pytest.mark.parametrize(
    "damage",
    [
        "missing category",
        "empty",
        "missing table",
        "duplicate table",
        "duplicate year",
        "short",
    ],
)
def test_incomplete_review_preserves_csv(tmp_path, monkeypatch, damage, reviewed):
    from scripts.hse import build_uk_offshore_statistics as builder

    tables = reviewed["tables"]
    if damage == "missing category":
        del tables[1]["counts"]["non_process"]
    elif damage == "empty":
        tables.clear()
    elif damage == "missing table":
        tables.pop()
    elif damage == "duplicate table":
        tables.append(tables[0])
    elif damage == "duplicate year":
        reviewed["years"][0] = 2017
    else:
        reviewed["years"].pop(0)
        for table in tables:
            for counts in table["counts"].values():
                counts.pop(0)

    monkeypatch.setattr(builder, "DATA", tmp_path)
    monkeypatch.chdir(tmp_path)
    Path("reviewed.json").write_text(json.dumps(reviewed))
    Path("links.json").write_text(json.dumps([link(2025)]))
    Path("report.pdf").write_bytes(PDF)
    output = Path("annual_counts.csv")
    original = (DATA / output).read_bytes()
    output.write_bytes(original)
    monkeypatch.setattr(
        "sys.argv", ["build", "--links", "links.json", "--pdf", "report.pdf"]
    )
    with pytest.raises(ValueError):
        builder.main()
    assert output.read_bytes() == original


@pytest.mark.parametrize(
    ("href", "title"),
    [
        ("hsr2025.pdf", link("2025 to 26")["text"]),
        ("hsr2025.pdf", link("2025—26")["text"]),
        ("hsr2025.pdf", link("2025 (withdrawn)")["text"]),
        ("hsr2025.pdf", link("31 December 2025")["text"]),
        (
            "hsr2026-revised.pdf",
            "2026 Annual offshore statistics and regulatory activity report",
        ),
        ("report.pdf", "New: " + link(2026)["text"]),
        ("report.pdf", "Offshore Statistics and Regulatory Activity Report 2026"),
        ("report.pdf", "Offshore Statistics & Regulatory Activity Report 2026"),
        ("report.pdf", "Annual Offshore Statistics & Regulatory Activity Report 2026"),
        # Even an older edition must have the full listing title with "and".
        ("report.pdf", "Annual Offshore Statistics & Regulatory Activity Report 2024"),
        ("hsr2026-revised.pdf", link(2024)["text"]),
        ("hsr2026-revised.pdf", "Revised report"),
    ],
)
def test_ambiguous_reviewed_link_preserves_csv(
    tmp_path, monkeypatch, reviewed, href, title
):
    from scripts.hse import build_uk_offshore_statistics as builder
    from worldenergydata.hse.monthly_refresh_fetch import ListingParser

    parser = ListingParser("https://example.org/")
    if href != "hsr2025.pdf":
        current = link(2025)["text"] + " (PDF)"
        parser.feed(f'<a href="hsr2025.pdf">{current}</a>')
        assert parser.links == {URL: current}
    parser.feed(f'<a href="{href}">{title}</a>')
    links = [{"url": url, "text": text} for url, text in parser.links.items()]
    assert links[-1] == {"url": f"https://example.org/{href}", "text": title}
    monkeypatch.setattr(builder, "DATA", tmp_path)
    monkeypatch.chdir(tmp_path)
    Path("reviewed.json").write_text(json.dumps(reviewed))
    Path("links.json").write_text(json.dumps(links))
    Path("report.pdf").write_bytes(PDF)
    output = Path("annual_counts.csv")
    output.write_bytes(b"previous review\n")
    monkeypatch.setattr(
        "sys.argv", ["build", "--links", "links.json", "--pdf", "report.pdf"]
    )
    with pytest.raises(ValueError, match="listing"):
        builder.main()
    assert output.read_bytes() == b"previous review\n"


@pytest.mark.parametrize(
    "invalid",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        float("nan"),
        None,
        timedelta(days=1),
        datetime(2025, 1, 1),
        np.timedelta64(1, "D"),
        np.datetime64("2025-01-01"),
        2025 + 0j,
        "bad",
        np.int32(2016),
    ],
)
def test_source_requires_json_fields_and_pdf_bytes(reviewed, invalid):
    years = [invalid, *reviewed["years"][1:]]
    for key, value in (("years", years), ("url", invalid), ("sha256", invalid)):
        with pytest.raises(ValueError):
            check_source(reviewed | {key: value}, PDF, [link(2025)])
    for key in ("text", "url"):
        with pytest.raises(ValueError):
            check_source(reviewed, PDF, [link(2025) | {key: invalid}])
    with pytest.raises(ValueError):
        check_source(reviewed, invalid, [link(2025)])
    with pytest.raises(ValueError):
        check_source(invalid, PDF, [link(2025)])
    with pytest.raises(ValueError):
        check_source(reviewed, PDF, invalid)
    reviewed["tables"][0]["counts"]["wells"] = [invalid] * len(years)
    with pytest.raises(ValueError):
        render_counts(reviewed)


@pytest.mark.parametrize("field", ["url", "text"])
def test_missing_listing_column_requires_review(reviewed, field):
    links = [link(2024), link(2025)]
    for record in links:
        del record[field]
    with pytest.raises(ValueError, match="listing"):
        check_source(reviewed, PDF, links)


def test_digest_does_not_make_malformed_pdf_valid(reviewed):
    payload = b"not a PDF"
    reviewed["sha256"] = hashlib.sha256(payload).hexdigest()
    with pytest.raises(ValueError, match="PDF"):
        check_source(reviewed, payload, [link(2025)])
