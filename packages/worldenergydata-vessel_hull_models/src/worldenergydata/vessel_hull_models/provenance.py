# ABOUTME: Provenance register of data/modules/vessel_hull_models: source, licence, units, date and copies per file.
# ABOUTME: Builds and checks provenance.csv; rows of removed or linked files stay in the register (#2346, #2496).

"""Provenance register for the hull-shape files (issue #2346).

``build_rows`` walks ``data/modules/vessel_hull_models`` and returns one row per
data file (the repository-authored descriptions in ``NOT_DATA`` are left out): SHA-256, size, the source set it belongs to with the evidence for that,
the licence status, units, the date recorded for it, and its copy group. A copy
group is the set of files with identical bytes; one member is named as the copy
to keep (paths without ``%20`` first, then the first path in sorted order) and
the others are marked as copies of it.

Decisions (desk decision 22 Dec 2026, #2496): a public repository keeps only
files it may redistribute. No file has a stated redistribution right, so none
is KEEP. A file that ``orcina_fetch`` can rebuild from Orcina's published
archives (listed in its manifest) is LINK, with the archive address in
``source_url``; it is no longer committed and ``orcina_fetch fetch`` rebuilds it
on the user's machine. Every other file is REMOVE. Rows of files that are no
longer on disk are carried forward from the committed register, so the record
of what was removed or linked stays. A fetched copy on disk is not re-read.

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
NOT_DATA = (
    "INVENTORY.md", "_metadata.json", "schema.yaml", REGISTER, ".gitignore",
    "hulls/converted_gdf/specs/README.md",
)
GEOMETRY = (".obj", ".msh")
COLUMNS = (
    "path", "bytes", "sha256", "kind", "source_set", "source_evidence", "licence",
    "licence_checked", "decision", "source_url", "units", "date", "copy_group", "copy_status",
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
#: Previews of shapes that are not Orcina's: none of Orcina's archives holds them.
OTHER_PREVIEWS = {
    "Body_1.png": "AQWA-to-OrcaWave multibody test output (_metadata.json of 15 May 2026, in Git history: "
                  "docs/modules/orcaflex/aqwa/to_orcawave/multibody_test1/output/Body_1.obj)",
    "Body_2.png": "AQWA-to-OrcaWave multibody test output (_metadata.json of 15 May 2026, in Git history: "
                  "docs/modules/orcaflex/aqwa/to_orcawave/multibody_test1/output/Body_2.obj)",
    "barge.png": "shape named 'barge'; source not recorded",
    "simple_semisub.png": "shape named 'simple_semisub'; source not recorded",
}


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
    name = rel.rsplit("/", 1)[-1]
    if rel.startswith("hulls/converted_gdf/previews/") and name in OTHER_PREVIEWS:
        return Source("rendered preview of a shape that is neither in the repository nor in Orcina's archives",
                      f"{OTHER_PREVIEWS[name]}; no GDF of this name in Orcina's example or validation "
                      "archives (checked 21 Dec 2026)",
                      NO_LICENCE, "not applicable (image)")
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


def is_orcina(row: dict[str, str]) -> bool:
    """True for a row derived from Orcina's example or validation files."""
    return row["licence"].startswith(VENDOR_LICENCE)


def _links(manifest: Path | None) -> dict[str, str]:
    """Register path -> source address, for every file ``orcina_fetch`` rebuilds."""
    from .orcina_fetch import MANIFEST, load_manifest

    path = MANIFEST if manifest is None else Path(manifest)
    if not path.is_file():
        return {}
    return {e.path: e.archive_url for e in load_manifest(path)}


def _committed(root: Path) -> dict[str, dict[str, str]]:
    path = root / REGISTER
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        return {r["path"]: r for r in csv.DictReader(f)}


def build_rows(root: Path = MODULE_DIR, manifest: Path | None = None) -> list[dict[str, str]]:
    """Rows for the files on disk, plus the committed rows of files no longer on disk.

    ``manifest`` defaults to the package's Orcina manifest; pass a path to use another.
    """
    root = Path(root)
    dates = _metadata_dates(root)
    links = _links(manifest)
    committed = _committed(root)
    files = sorted(p for p in root.rglob("*") if p.is_file())
    rows = []
    seen = set()
    for path in files:
        rel = path.relative_to(root).as_posix()
        if rel in NOT_DATA:
            continue
        seen.add(rel)
        if rel in links and rel in committed:
            rows.append(dict(committed[rel]))  # a fetched copy: the register keeps the removed file's record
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
            "decision": "",
            "source_url": "",
            "units": src.units,
            "date": (f"modified {date} per _metadata.json; " if date else "")
                    + "entered current history 2026-11-23 (earlier history archived outside the repository)",
        })
    rows += [dict(r) for p, r in committed.items() if p not in seen]
    rows.sort(key=lambda r: r["path"])
    for row in rows:
        # KEEP needs a stated right to redistribute; none is found. LINK needs a public
        # address from which orcina_fetch rebuilds the file; everything else is REMOVE.
        row["decision"] = "LINK" if row["path"] in links else "REMOVE"
        row["source_url"] = links.get(row["path"], "")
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
        "vendor_derived": sum(is_orcina(r) for r in rows),
        "decision_keep": sum(r["decision"] == "KEEP" for r in rows),
        "decision_link": sum(r["decision"] == "LINK" for r in rows),
        "decision_remove": sum(r["decision"] == "REMOVE" for r in rows),
        "licence_not_found": sum(r["licence"].startswith("not found") for r in rows),
    }


def check(root: Path = MODULE_DIR, manifest: Path | None = None) -> list[str]:
    """Differences between the committed register and the files on disk."""
    path = Path(root) / REGISTER
    if not path.is_file():
        return [f"{path} is missing"]
    expected = to_csv(build_rows(root, manifest))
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
