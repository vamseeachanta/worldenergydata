# ABOUTME: Fetches Orcina's published example and validation archives and rebuilds the hull shapes locally.
# ABOUTME: Each rebuilt file is checked against the SHA-256 in orcina_manifest.csv; previews are re-rendered.

"""Fetch Orcina's example and validation files and rebuild the converted hull shapes.

This public repository keeps only files it may redistribute (desk decision of
22 Dec 2026, worldenergydata #2496). The OBJ and MSH shapes converted from
Orcina's OrcaFlex and OrcaWave examples, and the previews rendered from them,
are therefore not committed. This module downloads Orcina's own archives on the
user's machine, takes the named GDF from each, converts it with this package's
converter and checks the result against the SHA-256 recorded in
``_data/orcina_manifest.csv``. The previews are then rendered from the rebuilt
shapes (matplotlib needed; PNG bytes depend on its version, so previews are
checked through their source shapes, not byte for byte).

Usage::

    python -m worldenergydata.vessel_hull_models.orcina_fetch fetch            # into data/modules/vessel_hull_models
    python -m worldenergydata.vessel_hull_models.orcina_fetch fetch --dest DIR --no-previews
    python -m worldenergydata.vessel_hull_models.orcina_fetch build-manifest   # maintainers: re-record the SHA-256s

The fetched files sit at the paths the register (``provenance.csv``) lists and
are ignored by Git (``data/modules/vessel_hull_models/.gitignore``).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import os
import re
import shutil
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from .geometry.gdf_parser import convert_gdf_to_obj
from .geometry.msh_exporter import convert_gdf_to_msh, convert_obj_to_msh

MANIFEST = Path(__file__).resolve().parent / "_data" / "orcina_manifest.csv"
MODULE_DIR = Path("data/modules/vessel_hull_models")
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "worldenergydata" / "orcina"
USER_AGENT = "worldenergydata-orcina-fetch/1.0"
RETRIEVED = "2026-12-21"

_UPLOADS = "https://www.orcina.com/wp-content/uploads"
#: Orcina's published archives (download pages https://www.orcina.com/resources/examples/
#: and https://www.orcina.com/resources/validation/, read 21 Dec 2026).
ARCHIVES = {
    "K02": f"{_UPLOADS}/examples/k/k02/K02 10MW fixed-bottom OWT.zip",
    "K03": f"{_UPLOADS}/examples/k/k03/K03 15MW semi-sub FOWT.zip",
    "L01": f"{_UPLOADS}/examples/l/l01/L01 Default vessel.zip",
    "L02": f"{_UPLOADS}/examples/l/l02/L02 OC4 Semi-sub.zip",
    "L03": f"{_UPLOADS}/examples/l/l03/L03 Semi-sub multibody analysis.zip",
    "L04": f"{_UPLOADS}/examples/l/l04/L04 Sectional bodies.zip",
    "L05": f"{_UPLOADS}/examples/l/l05/L05 Panel pressures.zip",
    "L06": f"{_UPLOADS}/examples/l/l06/L06 Full QTF diffraction analysis.zip",
    "L00": f"{_UPLOADS}/resources/validation/R14290101-OrcaWave-Validation-Report.zip",
}

PREVIEW_DIR = "hulls/converted_gdf/previews/"
_EX = "hulls/converted_gdf/data/orcaflex_examples/"
_VAL = "hulls/converted_gdf/docs/modules/orcawave/L00_validation_wamit/"
#: Single previews and the shape each was rendered from (read from the image's mesh statistics).
PREVIEWS = {
    "BMC.png": _VAL + "3.1/OrcaWave v11.0 files/BMC.obj",
    "Control surface mesh.png": _EX + "K_renewables/K03 15MW semi-sub FOWT/Control surface mesh.obj",
    "Cylinder.png": _VAL + "3.3/OrcaWave v11.0 files/Cylinder.obj",
    "Ellipsoid.png": _VAL + "3.3/OrcaWave v11.0 files/Ellipsoid.obj",
    "L01 Vessel mesh.png": _EX + "L_diffraction/L01 Default vessel/L01 Vessel mesh.obj",
    "L02 OC4 Semi-sub mesh.png": _EX + "L_diffraction/L02 OC4 Semi-sub/L02 OC4 Semi-sub mesh.obj",
    "L06 ISSC TLP 1.25m panels.png": _EX + "L_diffraction/L06 Full QTF diffraction analysis/L06 ISSC TLP 1.25m panels.obj",
    "UMaineSemi.png": _EX + "K_renewables/K03 15MW semi-sub FOWT/UMaineSemi.obj",
    "hub.png": _EX + "K_renewables/K02 10MW fixed-bottom OWT/hub.obj",
    "nacelle.png": _EX + "K_renewables/K02 10MW fixed-bottom OWT/nacelle.obj",
}
#: The comparison grid, rebuilt from Orcina shapes only (the removed copy also showed two
#: shapes of our own AQWA conversion test, which are not Orcina's and are not fetched).
GRID = "hull_comparison_grid.png"
GRID_SOURCES = (
    PREVIEWS["BMC.png"],
    PREVIEWS["Control surface mesh.png"],
    PREVIEWS["Cylinder.png"],
    PREVIEWS["Ellipsoid.png"],
    _VAL + "2.8/OrcaWave v11.0 files/Ellipsoid0096.obj",
    _EX + "L_diffraction/L01 Default vessel/L01 Control surface mesh.obj",
    PREVIEWS["L01 Vessel mesh.png"],
    PREVIEWS["L02 OC4 Semi-sub mesh.png"],
    _EX + "L_diffraction/L03 Semi-sub multibody analysis/L03 Centre column.obj",
    _EX + "L_diffraction/L03 Semi-sub multibody analysis/L03 Centre column CS.obj",
    PREVIEWS["UMaineSemi.png"],
    PREVIEWS["L06 ISSC TLP 1.25m panels.png"],
)

COLUMNS = (
    "path", "kind", "archive_url", "archive_sha256", "member", "member_sha256",
    "method", "sha256", "committed_sha256", "note",
)
_KEY = re.compile(r"/(K\d\d|L0[1-9])[ _]")
_L00 = re.compile(r"/L00_validation_wamit/(.+)$")


class FetchError(RuntimeError):
    """A download or a SHA-256 check failed."""


@dataclass(frozen=True)
class Entry:
    path: str
    kind: str
    archive_url: str
    archive_sha256: str
    member: str
    member_sha256: str
    method: str
    sha256: str
    committed_sha256: str
    note: str


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def source_of(path: str) -> tuple[str, str]:
    """(archive key, archive member) of a converted shape, from its register path."""
    p = "/" + path.replace("%20", " ")
    stem = Path(p).stem
    if m := _KEY.search(p):
        return m.group(1), stem + ".gdf"
    if m := _L00.search(p):
        return "L00", "Model files/" + str(Path(m.group(1)).with_suffix(".gdf"))
    raise KeyError(f"no Orcina archive for {path}")


def load_manifest(path: Path = MANIFEST) -> list[Entry]:
    with Path(path).open(encoding="utf-8", newline="") as f:
        return [Entry(**row) for row in csv.DictReader(f)]


def to_csv(entries: Iterable[Entry]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    for e in entries:
        w.writerow(e.__dict__)
    return buf.getvalue()


def download(url: str, cache: Path) -> Path:
    """Download ``url`` into ``cache`` once; return the local file."""
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / Path(urllib.parse.urlparse(url).path).name
    if target.is_file() and target.stat().st_size:
        return target
    req = urllib.request.Request(urllib.parse.quote(url, safe=":/"), headers={"User-Agent": USER_AGENT})
    part = target.with_suffix(target.suffix + ".part")
    with urllib.request.urlopen(req, timeout=300) as resp, part.open("wb") as out:  # noqa: S310 (fixed https host)
        shutil.copyfileobj(resp, out)
    part.replace(target)
    return target


def _convert(gdf: Path, work: Path, method: str) -> bytes:
    obj = work / (gdf.stem + ".obj")
    if method == "gdf>obj":
        convert_gdf_to_obj(gdf, obj)
        return obj.read_bytes()
    msh = work / (gdf.stem + ".msh")
    if method == "gdf>obj>msh":
        convert_gdf_to_obj(gdf, obj)
        convert_obj_to_msh(obj, msh)
    elif method == "gdf>msh":
        convert_gdf_to_msh(gdf, msh)
    else:
        raise ValueError(f"unknown method {method}")
    return msh.read_bytes()


def _member(zf: zipfile.ZipFile, name: str, work: Path) -> tuple[Path, str]:
    """Write one named archive member to ``work`` (never an archive-chosen path)."""
    data = zf.read(name)
    out = work / Path(name).name
    out.write_bytes(data)
    return out, sha256(data)


def build_manifest(
    register_rows: list[dict[str, str]], cache: Path = CACHE_DIR,
    fetch: Callable[[str, Path], Path] = download,
) -> list[Entry]:
    """Record, for each Orcina-derived row of the register, where it comes from and its SHA-256."""
    from .provenance import is_orcina  # local import: provenance reads this module's manifest

    archives = {k: fetch(u, cache) for k, u in ARCHIVES.items()}
    archive_sha = {k: sha256(p.read_bytes()) for k, p in archives.items()}
    entries: list[Entry] = []
    by_path = {r["path"]: r for r in register_rows}
    with tempfile.TemporaryDirectory() as tmp:
        for row in register_rows:
            path, kind = row["path"], row["kind"]
            if kind not in ("obj", "msh") or not is_orcina(row):
                continue
            key, member = source_of(path)
            work = Path(tempfile.mkdtemp(dir=tmp))
            with zipfile.ZipFile(archives[key]) as zf:
                gdf, member_sha = _member(zf, member, work)
            methods = ("gdf>obj",) if kind == "obj" else ("gdf>obj>msh", "gdf>msh")
            built = {m: sha256(_convert(gdf, work, m)) for m in methods}
            method = next((m for m in methods if built[m] == row["sha256"]), methods[0])
            same = built[method] == row["sha256"]
            note = ("rebuilds the removed file byte for byte" if same else
                    f"differs from the removed file: Orcina's archive (retrieved {RETRIEVED}) "
                    "holds another version of this GDF; sha256 is the rebuilt file")
            entries.append(Entry(path, kind, ARCHIVES[key], archive_sha[key], member, member_sha,
                                 method, built[method], row["sha256"], note))
    shapes = {e.path: e for e in entries}
    for name, src in [*PREVIEWS.items(), (GRID, ";".join(GRID_SOURCES))]:
        path = PREVIEW_DIR + name
        sources = src.split(";")
        missing = [s for s in sources if s not in shapes]
        if missing or path not in by_path:
            raise KeyError(f"{path}: source shape not in the manifest: {missing}")
        urls = sorted({shapes[s].archive_url for s in sources})
        entries.append(Entry(path, "png", ";".join(urls), "", src, "", "grid" if name == GRID else "render",
                             "", by_path[path]["sha256"],
                             "rendered locally from the fetched shapes; PNG bytes depend on matplotlib, "
                             "so the source shapes are checked instead"))
    return entries


def fetch(
    dest: Path = MODULE_DIR, manifest: Path = MANIFEST, cache: Path = CACHE_DIR,
    previews: bool = True, download_fn: Callable[[str, Path], Path] = download,
    log: Callable[[str], None] = print,
) -> list[Path]:
    """Download, rebuild and check every manifest file into ``dest``; return the files written."""
    entries = load_manifest(manifest)
    written: list[Path] = []
    archives: dict[str, Path] = {}
    shapes = [e for e in entries if e.kind != "png"]
    with tempfile.TemporaryDirectory() as tmp:
        for e in shapes:
            if e.archive_url not in archives:
                log(f"downloading {e.archive_url}")
                archives[e.archive_url] = download_fn(e.archive_url, cache)
                got = sha256(archives[e.archive_url].read_bytes())
                if e.archive_sha256 and got != e.archive_sha256:
                    log(f"note: archive changed since {RETRIEVED} ({got[:12]}); checking each file instead")
            work = Path(tempfile.mkdtemp(dir=tmp))
            with zipfile.ZipFile(archives[e.archive_url]) as zf:
                try:
                    gdf, member_sha = _member(zf, e.member, work)
                except KeyError as exc:
                    raise FetchError(f"{e.member} is no longer in {e.archive_url}") from exc
            if member_sha != e.member_sha256:
                raise FetchError(f"{e.member} in {e.archive_url} changed: sha256 {member_sha}, "
                                 f"manifest {e.member_sha256}. Review it, then run build-manifest.")
            data = _convert(gdf, work, e.method)
            if sha256(data) != e.sha256:
                raise FetchError(f"{e.path}: rebuilt sha256 {sha256(data)} does not match the manifest {e.sha256}")
            out = Path(dest) / e.path
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
            written.append(out)
    log(f"rebuilt and checked {len(written)} shapes")
    if previews:
        written += render_previews(dest, [e for e in entries if e.kind == "png"], log)
    return written


def render_previews(dest: Path, entries: list[Entry], log: Callable[[str], None] = print) -> list[Path]:
    """Render the previews from the fetched shapes; skip with a message when matplotlib is missing."""
    try:
        from .visualization.png_exporter import create_comparison_grid, render_obj_to_png
        import matplotlib  # noqa: F401
    except ImportError:
        log("previews skipped: matplotlib is not installed (pip install matplotlib)")
        return []
    out = []
    for e in entries:
        target = Path(dest) / e.path
        target.parent.mkdir(parents=True, exist_ok=True)
        sources = [Path(dest) / s for s in e.member.split(";")]
        if e.method == "grid":
            create_comparison_grid(sources, target, cols=4)
        else:
            render_obj_to_png(sources[0], target)
        out.append(target)
    log(f"rendered {len(out)} previews")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="download, rebuild and check the Orcina-derived files")
    f.add_argument("--dest", type=Path, default=MODULE_DIR)
    f.add_argument("--cache", type=Path, default=CACHE_DIR)
    f.add_argument("--no-previews", action="store_true")
    b = sub.add_parser("build-manifest", help="re-record the manifest from Orcina's current archives")
    b.add_argument("--root", type=Path, default=MODULE_DIR, help="folder holding provenance.csv")
    b.add_argument("--cache", type=Path, default=CACHE_DIR)
    a = ap.parse_args(argv)
    if a.cmd == "fetch":
        try:
            fetch(a.dest, cache=a.cache, previews=not a.no_previews)
        except FetchError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        return 0
    with (a.root / "provenance.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    entries = build_manifest(rows, a.cache)
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(to_csv(entries), encoding="utf-8")
    print(f"{len(entries)} rows written to {MANIFEST}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
