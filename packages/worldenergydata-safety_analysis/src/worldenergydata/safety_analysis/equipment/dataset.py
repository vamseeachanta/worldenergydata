# ABOUTME: Stored equipment failure table for offshore reports, with its sources and digests.
# ABOUTME: Lets a report appendix be generated without downloading the source files again.

"""Stored offshore incident table.

``data/modules/hse/equipment_failures/`` holds the classified records of the
BSEE incident investigation file and the offshore records of the PHMSA
hazardous liquid export. ``manifest.json`` gives, for each source, the address,
retrieval date, licence, digest and the number of records read.

Onshore pipeline records are left out: they are 99 % of the pipeline records and
would hide the offshore history. Their number is in the manifest and is printed
in the appendix.
"""

from __future__ import annotations

import dataclasses
import json
from collections import Counter
from pathlib import Path
from typing import Sequence

from worldenergydata.safety_analysis.equipment.classify import EquipmentFailureRow
from worldenergydata.safety_analysis.equipment.phmsa_files import sha256_of
from worldenergydata.safety_analysis.equipment.table import (
    SourceStats,
    read_csv,
    write_csv,
)
from worldenergydata.safety_analysis.equipment.taxonomy import EQUIPMENT_CLASSES

TABLE = "offshore_equipment_failures.csv"
MANIFEST = "manifest.json"

# The exact header of the BSEE file. A change means the rules must be reviewed.
BSEE_HEADER = (
    "DATE_OCCURRED",
    "MILITARY_TIME",
    "LEASE_NUMBER",
    "AREA_BLOCK",
    "ACCIDENT_TYPE",
    "PANEL_DISTRICT",
    "STATUS",
)
# Facility names typed into the event text. The table names no facility.
WITHHELD = {"Prince TLP": "[facility name withheld]"}


def check_bsee_header(path: Path) -> None:
    """Stop if the BSEE file no longer has the columns the rules were written for."""
    with open(path, encoding="cp1252", errors="replace") as fh:
        names = tuple(n.strip().strip('"') for n in fh.readline().split(","))
    if names != BSEE_HEADER:
        raise ValueError(
            f"BSEE incident file changed shape: expected {BSEE_HEADER}, got {names}"
        )


def is_offshore(row: EquipmentFailureRow) -> bool:
    """BSEE covers offshore facilities only; a PHMSA row must be coded offshore."""
    return (
        row.source_id == "bsee_incident_investigations"
        or row.equipment_subclass == "offshore"
    )


def write_dataset(
    rows: Sequence[EquipmentFailureRow], stats: Sequence[SourceStats], folder: Path
) -> dict:
    """Write the offshore rows and their manifest; return the manifest."""
    kept = []
    for row in rows:
        if not is_offshore(row):
            continue
        text = row.event_text
        for name, instead in WITHHELD.items():
            text = text.replace(name, instead)
        kept.append(dataclasses.replace(row, event_text=text))
    write_csv(kept, folder / TABLE)
    left_out = Counter(r.equipment_class for r in rows if not is_offshore(r))
    by_class = Counter(r.equipment_class for r in kept)
    manifest = {
        "schema_version": 1,
        "rows": len(kept),
        "rows_by_equipment_class": {k: by_class[k] for k in EQUIPMENT_CLASSES},
        "onshore_rows_left_out": dict(left_out),
        "table_sha256": sha256_of(folder / TABLE),
        "sources": [s.as_record() for s in stats],
    }
    (folder / MANIFEST).write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def read_dataset(
    folder: Path,
) -> tuple[list[EquipmentFailureRow], list[SourceStats], dict]:
    """Read the stored table; refuse it when it does not match its manifest."""
    manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    if sha256_of(folder / TABLE) != manifest["table_sha256"]:
        raise ValueError(f"{TABLE} does not match the digest in {MANIFEST}")
    rows = read_csv(folder / TABLE)
    if len(rows) != manifest["rows"]:
        raise ValueError(f"{TABLE} holds {len(rows)} rows, not {manifest['rows']}")
    return rows, [SourceStats(**s) for s in manifest["sources"]], manifest
