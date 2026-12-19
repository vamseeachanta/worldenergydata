#!/usr/bin/env python3
"""Build the stored offshore equipment failure table.

Downloads the BSEE incident investigation archive into --raw-dir (an empty folder
outside the checkout), or reads the archive of an earlier run with --stored and
--retrieved, adds the PHMSA hazardous liquid export held in the repository, and
writes the table with its manifest. A changed column list stops the run before
anything is written.

    uv run python scripts/hse/build_equipment_failure_dataset.py --raw-dir DIR
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import httpx

from worldenergydata.safety_analysis.equipment.dataset import (
    check_bsee_header,
    write_dataset,
)
from worldenergydata.safety_analysis.equipment.table import SourceFile, build_table

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "data/modules/hse/equipment_failures"
BSEE_URL = "https://www.data.bsee.gov/Other/Files/IncInvRawData.zip"
MEMBER = "mv_acc_investigations.txt"
USER_AGENT = (
    "worldenergydata-hse-refresh/1 (+https://github.com/vamseeachanta/worldenergydata)"
)
PHMSA = SourceFile(
    "phmsa_hazardous_liquid",
    ROOT / "data/modules/pipeline_safety/raw/kaggle_usdot_pipeline/database.csv",
    "https://www.kaggle.com/datasets/usdot/pipeline-accidents",
    "2026-05-05",
    title="PHMSA hazardous liquid accident reports, 2010 to January 2017 (curated copy)",
    licence="CC0-1.0",
    sha256="1d4abf457565e2661b70f735c590a793204d59b3537c1995725d376dafc52c76",
)


def extract(archive: Path) -> Path:
    """Write the one known member beside the archive; its path is not trusted."""
    with zipfile.ZipFile(archive) as zf:
        names = [n for n in zf.namelist() if n.rsplit("/", 1)[-1] == MEMBER]
        if len(names) != 1:
            raise ValueError(f"expected one {MEMBER} in the archive, found {names}")
        target = archive.with_name(MEMBER)
        target.write_bytes(zf.read(names[0]))
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw-dir", required=True, type=Path)
    parser.add_argument("--stored", action="store_true", help="do not download")
    parser.add_argument("--retrieved", help="with --stored: download date, YYYY-MM-DD")
    args = parser.parse_args()
    archive = args.raw_dir / "IncInvRawData.zip"
    if args.stored:
        if not args.retrieved:
            parser.error("--stored needs --retrieved")
        retrieved = args.retrieved
    else:
        args.raw_dir.mkdir(parents=True, exist_ok=True)
        if any(args.raw_dir.iterdir()):
            parser.error("use a new or empty raw folder")
        reply = httpx.get(BSEE_URL, headers={"User-Agent": USER_AGENT}, timeout=60)
        reply.raise_for_status()
        archive.write_bytes(reply.content)
        retrieved = datetime.now(timezone.utc).date().isoformat()
    text = extract(archive)
    check_bsee_header(text)
    bsee = SourceFile(
        "bsee_incident_investigations",
        text,
        BSEE_URL,
        retrieved,
        title="BSEE Incident Investigations raw data",
        licence="US federal government data; working database, see the site disclaimer",
        sha256=hashlib.sha256(text.read_bytes()).hexdigest(),
    )
    rows, stats = build_table([bsee, PHMSA])
    OUTPUT.mkdir(parents=True, exist_ok=True)
    manifest = write_dataset(rows, stats, OUTPUT)
    print(manifest["rows"], manifest["rows_by_equipment_class"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
