"""Collect four operators' spec sheets for fuse_and_deduplicate.py.

Use contractor scrape links first, then the packaged PDF manifests. Pass
--pdf-root for offline replay of manifest-verified <operator>/<file> originals.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "packages/worldenergydata-vessel_fleet/src"
sys.path.insert(0, str(PACKAGE))

from worldenergydata.vessel_fleet.collectors.scrape_parser import (
    parse_noble_scrape,
    parse_seadrill_scrape,
)
from worldenergydata.vessel_fleet.collectors.spec_pdf_collector import (
    SpecPdfCollector,
)
from worldenergydata.vessel_fleet.storage.parquet import ParquetStore

logger = logging.getLogger(__name__)
OPERATORS = ("transocean", "noble", "borr", "seadrill")
SCRAPES = {"noble": parse_noble_scrape, "seadrill": parse_seadrill_scrape}

# Limit the new priority-6 source to engineering fields. In particular, a
# merged PDF text column is unreliable evidence of flag, design or ownership.
FIELDS = {
    "LOA_M",
    "BEAM_M",
    "DEPTH_M",
    "DRAFT_M",
    "DISPLACEMENT_TONNES",
    "MOONPOOL_LENGTH_M",
    "MOONPOOL_WIDTH_M",
    "MOONPOOL_DIAMETER_M",
    "PONTOON_LENGTH_M",
    "PONTOON_WIDTH_M",
    "PONTOON_HEIGHT_M",
    "COLUMN_DIAMETER_M",
    "COLUMN_SPACING_M",
    "COLUMN_COUNT",
    "DERRICK_HEIGHT_FT",
    "HOOKLOAD_RATING_KIPS",
    "DP_CLASS",
    "BOP_PRESSURE_PSI",
    "BOP_SIZE_IN",
    "BOP_MANUFACTURER",
    "RISER_CAPACITY_ST",
    "RISER_SIZE_IN",
    "RISER_LENGTH_FT",
    "RISER_JOINT_COUNT",
    "RISER_JOINT_LENGTH_FT",
    "WATER_DEPTH_RATING_FT",
    "DRILLING_DEPTH_RATING_FT",
}


def collect_operator(
    operator: str,
    source_dir: Path,
    data_dir: Path,
    fleet: list[dict],
    pdf_root: Path | None = None,
    seen: set[str] | None = None,
) -> int:
    """Write only parsed sheets, keeping the lower-priority fleet source separate."""
    base = source_dir / "raw/spec_pdfs" / operator
    manifest = {}
    index = {}
    if base.is_dir():
        manifest = yaml.safe_load((base / "manifest.yaml").read_text())
        index = yaml.safe_load((base / "extracted_specs.yaml").read_text())
    vessels = index.get("vessels", {})
    links = {
        r["VESSEL_NAME"]: r["DATA_SOURCE_URL"]
        for r in fleet
        if r.get("DATA_SOURCE_URL")
    }
    names = dict.fromkeys([*vessels, *links])
    collector = SpecPdfCollector(
        name=operator,
        owner=index.get("owner", operator),
        cache_dir=data_dir / ".local/spec_cache",
    )
    if seen is None:
        seen = set()
    records = []
    for name in names:
        entry = vessels.get(name, {})
        filename = entry.get("pdf")
        meta = manifest.get("files", {}).get(filename, {})
        try:
            if pdf_root is not None:
                if not filename:
                    raise ValueError("no archived PDF in manifest")
                path = pdf_root / operator / filename
                url = meta["url"]
                date = str(manifest["retrieved"])
            else:
                url = links.get(name) or meta["url"]
                try:
                    path = collector.cached_pdf(url)
                except Exception:
                    if not meta.get("url") or url == meta["url"]:
                        raise
                    logger.warning(
                        "%s: scrape download failed, trying manifest URL", name
                    )
                    url = meta["url"]
                    path = collector.cached_pdf(url)
                date = (
                    datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
                    .date()
                    .isoformat()
                )

            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if pdf_root is not None and digest != meta.get("sha256"):
                raise ValueError("PDF SHA-256 mismatch")
            if digest in seen:
                raise ValueError("duplicate PDF for another rig")
            row = collector.parse_pdf_file(name, url, path)
            if not row:
                continue
            specs = {k: v for k, v in row.items() if k in FIELDS}
            if not specs:
                logger.warning("%s: no rig dimensions or equipment ratings", name)
                continue
            seen.add(digest)
            records.append(
                {
                    "VESSEL_NAME": name,
                    "VESSEL_CATEGORY": "drilling_rig",
                    "DATA_SOURCE": "contractor_spec_pdf",
                    "DATA_SOURCE_URL": url,
                    "COLLECTION_DATE": date,
                    "PDF_SHA256": digest,
                    "RIG_TYPE": entry.get("rig_type"),
                    "SPEC_SHEET_OWNER": entry.get("owner") or index.get("owner"),
                    **specs,
                    **{k: v for k, v in row.items() if k.startswith("RAW_")},
                }
            )
        except Exception as exc:
            logger.warning("%s: %s", name, exc)

    logger.info("%s: parsed %d/%d sheets", operator, len(records), len(names))
    if records:
        ParquetStore(data_dir / "raw/spec_details").save(
            records, f"{operator}_pdf.parquet"
        )
    return len(records)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source-dir",
        type=Path,
        default=PACKAGE / "worldenergydata/vessel_fleet/_data",
    )
    parser.add_argument(
        "--data-dir", type=Path, default=ROOT / "data/modules/vessel_fleet"
    )
    parser.add_argument(
        "--pdf-root", type=Path, help="Offline manifest-verified PDF archive"
    )
    args = parser.parse_args()
    counts = {}
    seen = set()
    for operator in OPERATORS:
        fleet = []
        scrape = args.source_dir / "raw/contractor_scrape" / f"{operator}.json"
        if operator in SCRAPES and scrape.exists():
            fleet = SCRAPES[operator](scrape)
            if fleet:
                source = json.loads(scrape.read_text())
                for row in fleet:
                    row["COLLECTION_DATE"] = source["timestamp"][:10]
                    row["FLEET_PAGE_URL"] = source["url"]
                ParquetStore(args.data_dir / "raw/contractor_scrape").save(
                    fleet, f"{operator}_fleet.parquet"
                )
        counts[operator] = collect_operator(
            operator, args.source_dir, args.data_dir, fleet, args.pdf_root, seen
        )
    total = sum(counts.values())
    logger.info("Parsed %d sheets across four operators: %s", total, counts)
    return 0 if all(counts.values()) and total >= 50 else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    sys.exit(main())
