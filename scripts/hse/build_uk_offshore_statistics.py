"""Build annual counts from reviewed UK HSE chart tables and a local monthly pull."""

import argparse
import csv
import hashlib
import io
import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data/modules/hse/uk_offshore"


def check_source(reviewed: dict, pdf: bytes, links: list[dict]) -> None:
    """Require the same report edition and bytes that were transcribed."""
    reports = []
    for link in links:
        match = re.fullmatch(
            r"Annual offshore statistics and regulatory activity report (\d{4})",
            link["text"],
            re.IGNORECASE,
        )
        if match:
            reports.append((int(match[1]), link["url"]))
    year = max(reviewed["years"])
    if {row for row in reports if row[0] >= year} != {(year, reviewed["url"])}:
        raise ValueError("Check the latest report listing and review the tables")
    if hashlib.sha256(pdf).hexdigest() != reviewed["sha256"]:
        raise ValueError("Report digest changed, review the tables again")


def render_counts(reviewed: dict) -> str:
    """Unpivot count rows in source order. Missing cells cannot become zeros."""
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
    for table in reviewed["tables"]:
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
