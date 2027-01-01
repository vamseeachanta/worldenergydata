"""Build annual counts from reviewed UK HSE chart tables and a local monthly pull."""

import argparse
import csv
import hashlib
import io
import json
import re
from pathlib import Path

from worldenergydata.hse.monthly_refresh_fetch import (
    check_content,
    url_filename,
    validate_url,
)

COVER_TITLE = "offshore statistics and regulatory activity report"
DATA = Path(__file__).resolve().parents[2] / "data/modules/hse/uk_offshore"

# Coverage of the reviewed 2025 edition, figures 8–10.
EXPECTED_TABLES = {
    (8, "dangerous_occurrences"): {
        "hydrocarbon_releases",
        "wells",
        "pipelines",
        "other",
    },
    (9, "releases"): {"non_process", "minor", "significant", "major"},
    (10, "injuries"): {"fatal", "non_fatal"},
}


def check_source(reviewed: dict, pdf: bytes, links: list[dict]) -> None:
    """Match reviewed JSON metadata, PDF bytes and monthly listing records.

    Reviewed metadata supplies four-digit JSON integer years, an HTTPS URL
    and the SHA-256 digest of the PDF bytes. Listing records have nonempty
    text and HTTPS URLs. Either published title spelling or an hsr filename
    triggers validation. The full annual listing title must use "and" and a
    single year, allowing variations in case, whitespace and an optional (PDF).
    """
    if not isinstance(reviewed, dict) or not isinstance(links, list):
        raise ValueError("Expected reviewed metadata and a listing array")
    years = reviewed.get("years")
    if (
        not isinstance(years, list)
        or not years
        or any(type(y) is not int or not 1000 <= y <= 9999 for y in years)
    ):
        raise ValueError("Expected four-digit years in reviewed metadata")
    year = max(years)
    reviewed_url = validate_url(reviewed.get("url"))
    if not isinstance(pdf, bytes):
        raise ValueError("Expected PDF bytes")
    check_content(pdf, "pdf")

    reports = []
    for link in links:
        if not isinstance(link, dict) or not isinstance(link.get("text"), str):
            raise ValueError("Expected report listing text")
        title = " ".join(link["text"].split())
        if not title or not isinstance(link.get("url"), str):
            raise ValueError("Expected report listing text and URL")
        url = validate_url(link["url"])
        filename = url_filename(url, "pdf").casefold()
        is_hsr = filename.startswith("hsr")
        # HSE's preface uses "&". Normalize only for discovery, never for approval.
        if not is_hsr and COVER_TITLE not in title.casefold().replace("&", "and"):
            continue
        edition = re.fullmatch(
            rf"Annual {COVER_TITLE} ([0-9]{{4}})(?: \(PDF\))?", title, re.IGNORECASE
        )
        if not edition or (is_hsr and filename != f"hsr{edition[1]}.pdf"):
            raise ValueError("Ambiguous report edition in listing, review the tables")
        reports.append((int(edition[1]), url))
    if {row for row in reports if row[0] >= year} != {(year, reviewed_url)}:
        raise ValueError("Check the latest report listing and review the tables")
    digest = reviewed.get("sha256")
    if not isinstance(digest, str) or hashlib.sha256(pdf).hexdigest() != digest:
        raise ValueError("Report digest changed, review the tables again")


def render_counts(reviewed: dict) -> str:
    """Unpivot count rows in source order. Missing cells cannot become zeros."""
    tables = reviewed["tables"]
    coverage = {
        (table["figure"], table["series"]): set(table["counts"]) for table in tables
    }
    if len(tables) != len(EXPECTED_TABLES) or coverage != EXPECTED_TABLES:
        raise ValueError(
            "Check the reviewed tables and categories against figures 8–10"
        )
    if reviewed["years"] != list(range(2016, 2026)):
        raise ValueError("Expected annual counts in order from 2016 through 2025")

    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(
        [
            "year",
            "provisional",
            "series",
            "category",
            "count",
            "figure",
            "page",
            "pdf_page",
            "source_url",
        ]
    )
    for table in tables:
        for category, counts in table["counts"].items():
            for year, count in zip(reviewed["years"], counts, strict=True):
                if type(count) is not int or count < 0:
                    raise ValueError(f"Invalid count for {category} in {year}")
                writer.writerow(
                    [
                        year,
                        str(year in reviewed["provisional_years"]).lower(),
                        table["series"],
                        category,
                        count,
                        table["figure"],
                        table["page"],
                        table["pdf_page"],
                        reviewed["url"],
                    ]
                )
    return stream.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--links", required=True, type=Path)
    parser.add_argument("--pdf", required=True, type=Path)
    args = parser.parse_args()
    reviewed = json.loads((DATA / "reviewed.json").read_text(encoding="utf-8"))
    links = json.loads(args.links.read_text(encoding="utf-8"))
    check_source(reviewed, args.pdf.read_bytes(), links)
    (DATA / "annual_counts.csv").write_text(
        render_counts(reviewed), encoding="utf-8", newline=""
    )


if __name__ == "__main__":
    main()
