"""The published scorecard must not overstate the LNG terminal seed (#2345)."""

import csv
import json
from datetime import date
from pathlib import Path

import yaml

from worldenergydata.lng_terminals.config import DATA_DIR

ROOT = Path(__file__).resolve().parents[3]
SEED = DATA_DIR / "curated" / "terminals_seed.csv"


def _seed():
    with SEED.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _manifest_entry():
    manifest = yaml.safe_load((ROOT / "module-manifest.yaml").read_text())
    return next(m for m in manifest["modules"] if m["id"] == "lng_terminals")


def _scorecard_entry():
    scorecard = json.loads((ROOT / "data" / "freshness-scorecard.json").read_text())
    return scorecard["modules"]["lng_terminals"]


def test_every_verified_row_cites_a_dated_source():
    for row in _seed():
        if row["verification_status"] != "verified":
            continue
        tid = row["terminal_id"]
        assert row["source_url"].startswith("https://"), tid
        assert row["verified_fields"].strip(), tid
        read = date.fromisoformat(row["source_accessed_date"])
        assert date(2026, 1, 1) <= read <= date(2026, 12, 31), tid


def test_catalog_status_is_sample_until_every_row_is_cited():
    unverified = [r for r in _seed() if r["verification_status"] != "verified"]
    expected = "sample" if unverified else "full"
    assert _manifest_entry()["catalog_status"] == expected
    entry = _scorecard_entry()
    assert entry["catalog_status"] == expected
    assert entry["freshness_status"] == expected
    assert entry["record_count"] == len(_seed())


def test_scorecard_scheduler_flag_matches_manifest():
    # lng_terminals_refresh is disabled in scheduler_config.yml (#458).
    assert _scorecard_entry()["in_scheduler"] is _manifest_entry()["in_scheduler"]
    assert _manifest_entry()["in_scheduler"] is False


def test_scorecard_markdown_row_matches_json():
    report = ROOT / "docs" / "reports" / "data-freshness-scorecard-2026-12-18.md"
    entry = _scorecard_entry()
    row = next(
        line
        for line in report.read_text().splitlines()
        if line.startswith("| lng_terminals |")
    )
    cells = [c.strip() for c in row.strip("|").split("|")]
    assert cells[1:3] == [entry["catalog_status"], entry["freshness_status"]]


# The cited page refused an automated read (HTTP 403) on 2026-12-22; its note
# says so. Remove the id once a quote is recorded.
LOCATOR_PENDING = {"delfin_flng_1"}


def test_every_verified_row_says_where_on_the_page_its_figure_is():
    missing = {
        row["terminal_id"]
        for row in _seed()
        if row["verification_status"] == "verified"
        and not row["source_locator"].strip()
    }
    assert missing == LOCATOR_PENDING


def test_capacity_quotes_state_the_seed_capacity():
    # The nine rows whose locator was added on 2026-12-22 quote the page; the
    # quoted figure must be the seed capacity.
    quoted = {
        "golden_pass_lng": "18",
        "rio_grande_lng_p1": "17.6",
        "port_arthur_lng_p1": "13.5",
        "nfe_qatar": "32",
        "coral_north": "3.6",
        "cap_lopez": "0.7",
        "woodfibre_lng": "2.1",
        "cedar_lng": "3.3",
        "ksi_lisims": "12",
    }
    rows = {row["terminal_id"]: row for row in _seed()}
    for tid, figure in quoted.items():
        row = rows[tid]
        assert row["source_locator"].startswith('Quote: "'), tid
        assert figure in row["source_locator"], tid
        assert float(row["capacity_mtpa"]) == float(figure), tid
