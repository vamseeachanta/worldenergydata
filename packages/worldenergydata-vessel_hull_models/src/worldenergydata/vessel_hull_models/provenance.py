# ABOUTME: Provenance register of data/modules/vessel_hull_models: source, licence, units, date and copies per file.
# ABOUTME: Builds and checks provenance.csv; deletes nothing (worldenergydata #2346).

"""Provenance register for the hull-shape files (issue #2346).

``build_rows`` walks ``data/modules/vessel_hull_models`` and returns one row per
data file (the repository-authored descriptions in ``NOT_DATA`` are left out): SHA-256, size, the source set it belongs to with the evidence for that,
the licence status, units, the date recorded for it, and its copy group. A copy
group is the set of files with identical bytes; one member is named as the copy
to keep (paths without ``%20`` first, then the first path in sorted order) and
the others are marked as copies of it. Nothing is deleted.

Source sets are read from repository evidence only: folder names, the
``Converted from GDF`` header and GDF title line that the converter writes into
each OBJ, the existing ``INVENTORY.md`` and ``_metadata.json``. No licence is
recorded anywhere in the repository, so every vendor-derived row says "not
found". ``check`` compares a committed ``provenance.csv`` with the files on disk.

Usage::

    python -m worldenergydata.vessel_hull_models.provenance build   # rewrite provenance.csv
    python -m worldenergydata.vessel_hull_models.provenance check   # exit 1 on any difference
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

MODULE_DIR = Path("data/modules/vessel_hull_models")
REGISTER = "provenance.csv"
#: Repository-authored descriptions; they change with every edit and are not data.
NOT_DATA = ("INVENTORY.md", "_metadata.json", "schema.yaml", REGISTER, "hulls/converted_gdf/specs/README.md")
GEOMETRY = (".obj", ".msh")
COLUMNS = (
    "path", "bytes", "sha256", "kind", "source_set", "source_evidence", "licence",
    "licence_checked", "decision", "units", "date", "copy_group", "copy_status",
)

VENDOR_LICENCE = (
    "not found: no licence or permission recorded in the repository; the vendor's terms "
    "for its example and validation files were not read (vendor site refused by the "
    "session network, 20 Dec 2026)"
)
NO_LICENCE = "not found: no licence recorded"
#: Where the vendor's terms were looked for (21 Dec 2026, #2496). None states a redistribution right.
VENDOR_CHECKED = (
    "2026-12-21: https://www.orcina.com/resources/examples/ and "
    "https://www.orcina.com/resources/validation/ (download pages, no licence or copyright text); "
    "https://www.orcina.com/privacy-policy/ (privacy notice only); "
    "https://www.wamit.com/license.htm (software licences only, no input files). "
    "Redistribution: not stated, so no right is assumed"
)
OTHER_CHECKED = "2026-12-21: no source address recorded, so no terms page could be checked (repository search finds none)"
GEOMETRY_UNITS = (
    "not recorded: the GDF converter drops the GDF length unit (ULEN); coordinates are the GDF's"
)
_K = re.compile(r"/K_renewables/(K\d\d)(?: |%20)(.+?)/")
_L = re.compile(r"/(?:L_diffraction|orcawave/examples)/(L\d\d)[ _%](?:20)?(.+?)/")
_L00 = re.compile(r"/L00_validation_wamit/(\d\.\d)/(.*?)/?([^/]+)$")


@dataclass(frozen=True)
class Source:
    source_set: str
    evidence: str
    licence: str
    units: str


def _obj_title(text: str) -> tuple[str | None, str | None]:
    """Return (GDF file name, GDF title line) from a converted OBJ header."""
    lines = text.splitlines()[:3]
    gdf = title = None
    if lines and lines[0].startswith("# Converted from GDF: "):
        gdf = lines[0][len("# Converted from GDF: "):].strip()
        if len(lines) > 1 and lines[1].startswith("# "):
            title = lines[1][2:].strip()
    return gdf, title


def classify(rel: str, head: str) -> Source:
    """Source set, evidence, licence and units of one file, from its path and first bytes."""
    p = "/" + rel
    gdf, title = _obj_title(head) if rel.endswith(".obj") else (None, None)
    header = f"; OBJ header: converted from {gdf}, GDF title '{title}'" if gdf else ""
    if m := _K.search(p):
        return Source(f"OrcaFlex example {m.group(1)} {m.group(2).replace('%20', ' ')} (Orcina)",
                      f"folder name orcaflex_examples/K_renewables/{m.group(1)}{header}",
                      VENDOR_LICENCE, GEOMETRY_UNITS)
    if m := _L.search(p):
        return Source(f"OrcaWave example {m.group(1)} (Orcina)",
                      f"folder name {m.group(1)} under "
                      f"{'orcaflex_examples/L_diffraction' if 'L_diffraction' in p else 'orcawave/examples'}{header}",
                      VENDOR_LICENCE, GEOMETRY_UNITS)
    if m := _L00.search(p):
        sub = m.group(2) or "."
        return Source(f"OrcaWave validation against WAMIT, case {m.group(1)} (Orcina; WAMIT input set)",
                      f"folder name L00_validation_wamit/{m.group(1)}/{sub}{header}",
                      VENDOR_LICENCE, GEOMETRY_UNITS)
    if rel.startswith("hulls/converted_gdf/previews/"):
        return Source("rendered preview of the converted shapes (derived from the vendor files above)",
                      "file names match converted shapes; renderer and date not recorded",
                      VENDOR_LICENCE + "; follows its source shape", "not applicable (image)")
    if rel == "hulls/sea_cypress.obj":
        return Source("Rhino mesh export of the vessel 'Sea Cypress'; originator not recorded",
                      "OBJ header '# Rhino', material library 'Sea Cypress_0.25 Mesh_Binary.mtl' "
                      "(not in the repository); INVENTORY.md names an OrcaWave diffraction analysis "
                      "and lists the operator and IMO number as unknown",
                      NO_LICENCE, "metres per INVENTORY.md; not stated in the file")
    if rel.startswith("marine_components/"):
        return Source("hand-made placeholder shape; author not recorded",
                      "INVENTORY.md: 'simplified/placeholder models, not engineering-grade'; "
                      f"header '{head.splitlines()[0][:60] if head else ''}'",
                      NO_LICENCE, "not recorded")
    if rel == "csv/rig_hulls/sample_rigs.csv":
        return Source("rig dimensions compiled from operator fleet pages and class records",
                      "SOURCE_CITATION column names fleet pages and class records without an address "
                      "or retrieval date; every row is marked 'measured'",
                      NO_LICENCE + " for the compiled values", "per schema.yaml column units (m, tonnes, ft)")
    return Source("not identified", "no rule matches this path", NO_LICENCE, "not recorded")


def _metadata_dates(root: Path) -> dict[str, str]:
    meta = root / "_metadata.json"
    if not meta.is_file():
        return {}
    data = json.loads(meta.read_text(encoding="utf-8"))
    return {f["path"]: f.get("modified", "") for f in data.get("files", [])}


def build_rows(root: Path = MODULE_DIR) -> list[dict[str, str]]:
    root = Path(root)
    dates = _metadata_dates(root)
    files = sorted(p for p in root.rglob("*") if p.is_file())
    rows = []
    for path in files:
        rel = path.relative_to(root).as_posix()
        if rel in NOT_DATA:
            continue
        data = path.read_bytes()
        src = classify(rel, data[:400].decode("latin-1"))
        date = dates.get(rel)
        vendor = src.licence.startswith(VENDOR_LICENCE)
        rows.append({
            "path": rel,
            "bytes": str(len(data)),
            "sha256": hashlib.sha256(data).hexdigest(),
            "kind": path.suffix.lstrip(".") or "none",
            "source_set": src.source_set,
            "source_evidence": src.evidence,
            "licence": src.licence,
            "licence_checked": VENDOR_CHECKED if vendor else OTHER_CHECKED,
            # KEEP needs a stated right to redistribute; LINK needs one for the pointer
            # and a public fetch address. Neither is found, so every file is a REMOVE candidate.
            "decision": "REMOVE",
            "units": src.units,
            "date": (f"modified {date} per _metadata.json; " if date else "")
                    + "entered current history 2026-11-23 (earlier history archived outside the repository)",
        })
    groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        groups[row["sha256"]].append(row)
    for sha, members in groups.items():
        keep = min(members, key=lambda r: ("%20" in r["path"], r["path"]))
        for row in members:
            row["copy_group"] = sha[:12]
            if len(members) == 1:
                row["copy_status"] = "unique"
            elif row is keep:
                n = len(members) - 1
                row["copy_status"] = f"keep: {n} identical {'copy' if n == 1 else 'copies'} elsewhere"
            else:
                row["copy_status"] = f"copy of {keep['path']}"
    return rows


def to_csv(rows: list[dict[str, str]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def summary(rows: list[dict[str, str]]) -> dict[str, int]:
    geo = [r for r in rows if "." + r["kind"] in GEOMETRY]
    copies = [r for r in geo if r["copy_status"].startswith("copy of")]
    return {
        "files": len(rows),
        "geometry_files": len(geo),
        "geometry_distinct": len({r["sha256"] for r in geo}),
        "geometry_copies": len(copies),
        "geometry_copy_bytes": sum(int(r["bytes"]) for r in copies),
        "files_under_pct20_folders": sum("%20" in r["path"] for r in rows),
        "vendor_derived": sum(r["licence"].startswith(VENDOR_LICENCE) for r in rows),
        "decision_keep": sum(r["decision"] == "KEEP" for r in rows),
        "decision_link": sum(r["decision"] == "LINK" for r in rows),
        "decision_remove": sum(r["decision"] == "REMOVE" for r in rows),
        "licence_not_found": sum(r["licence"].startswith("not found") for r in rows),
    }


def check(root: Path = MODULE_DIR) -> list[str]:
    """Differences between the committed register and the files on disk."""
    path = Path(root) / REGISTER
    if not path.is_file():
        return [f"{path} is missing"]
    expected = to_csv(build_rows(root))
    actual = path.read_text(encoding="utf-8")
    if actual == expected:
        return []
    old = {r["path"]: r for r in csv.DictReader(io.StringIO(actual))}
    new = {r["path"]: r for r in csv.DictReader(io.StringIO(expected))}
    out = [f"not in register: {p}" for p in sorted(new.keys() - old.keys())]
    out += [f"no longer on disk: {p}" for p in sorted(old.keys() - new.keys())]
    out += [f"changed: {p}" for p in sorted(new.keys() & old.keys()) if new[p] != old[p]]
    return out or ["register text differs (column order or formatting)"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=("build", "check"))
    ap.add_argument("--root", type=Path, default=MODULE_DIR)
    a = ap.parse_args(argv)
    if a.cmd == "build":
        rows = build_rows(a.root)
        (a.root / REGISTER).write_text(to_csv(rows), encoding="utf-8")
        print(json.dumps(summary(rows), indent=1))
        return 0
    problems = check(a.root)
    for line in problems:
        print(line)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
