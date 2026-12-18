"""Read back the committed unit-cost benchmark outputs against the register."""

import csv
import html
from pathlib import Path

import pytest

from worldenergydata.cost import benchmarks

ROOT = Path(__file__).resolve().parents[3]
CURATED = ROOT / "data/modules/cost/curated"
REGISTER = CURATED / "sanctioned_projects_2026.csv"
OUTPUT = ROOT / "reports/cost"


def read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


@pytest.fixture(scope="module")
def published():
    return read(OUTPUT / "unit_cost_benchmarks.csv")


@pytest.fixture(scope="module")
def sources():
    """Map every comparable ID to the source URLs of its register row."""
    names = {row["PROJECT"].strip(): row["SOURCE_URL"] for row in read(REGISTER)}
    found = {f"PROJECT:{name}": url for name, url in names.items()}
    for row in read(CURATED / "cost_project_identity.csv"):
        locator = row["SOURCE_RECORD_LOCATOR"].partition("PROJECT=")[2]
        if locator in names:
            found[row["OPAQUE_ID"]] = names[locator]
    return found


def test_every_comparable_is_a_sourced_register_project(published, sources):
    assert published
    for row in published:
        for project in row["comparables"].split(";"):
            assert sources[project].startswith("http"), project


def test_counts_and_small_group_flags_match_the_listed_projects(published):
    for row in published:
        listed = row["comparables"].split(";")
        assert len(set(listed)) == len(listed) == int(row["n"])
        assert row["indicative_only"] == ("true" if int(row["n"]) < 5 else "false")
        assert row["cost_basis"] == "USD_2026"
        assert float(row["p10"]) <= float(row["p50"]) <= float(row["p90"])


def test_page_lists_every_comparable_with_its_source(published, sources):
    page = html.unescape(
        (OUTPUT / "unit_cost_benchmarks.html").read_text(encoding="utf-8")
    )
    for project in {p for row in published for p in row["comparables"].split(";")}:
        assert project in page
        assert sources[project].split(";")[0].strip() in page


def test_committed_csv_matches_the_curated_register(tmp_path):
    """Rerun the command in UNIT_COST_BENCHMARKS.md when this fails."""
    assert (
        benchmarks.main(
            [
                "benchmarks",
                "--data-dir",
                str(CURATED),
                "--projects",
                str(REGISTER),
                "--output-dir",
                str(tmp_path),
                "--report-date",
                "2026-12-18",
            ]
        )
        == 0
    )
    name = "unit_cost_benchmarks.csv"
    assert read(tmp_path / name) == read(OUTPUT / name)
