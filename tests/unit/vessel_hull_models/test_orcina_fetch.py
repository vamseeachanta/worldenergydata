"""Orcina fetch (#2496): the rebuilt shapes are checked against the manifest's SHA-256; no network."""

from __future__ import annotations

import csv
import zipfile
from pathlib import Path

import pytest

from worldenergydata.vessel_hull_models import orcina_fetch as of
from worldenergydata.vessel_hull_models.provenance import MODULE_DIR, build_rows

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / MODULE_DIR

# A one-panel box face: four vertices, a quad.
GDF = (
    "test panel\n1.0 9.80665 ULEN, GRAV\n0 0 ISX, ISY\n1 NPAN\n"
    "0 0 -1\n1 0 -1\n1 1 -1\n0 1 -1\n"
)
URL = "https://www.orcina.com/wp-content/uploads/examples/l/l01/L01 Default vessel.zip"


def _archive(tmp_path: Path, gdf: str = GDF) -> Path:
    cache = tmp_path / "cache"
    cache.mkdir(exist_ok=True)
    zpath = cache / "L01 Default vessel.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("L01 Vessel mesh.gdf", gdf)
    return zpath


def _manifest(tmp_path: Path) -> Path:
    zpath = _archive(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    with zipfile.ZipFile(zpath) as zf:
        gdf, member_sha = of._member(zf, "L01 Vessel mesh.gdf", work)
    base = (
        "hulls/converted_gdf/data/orcaflex_examples/L_diffraction/L01 Default vessel/"
    )
    entries = [
        of.Entry(
            base + "L01 Vessel mesh." + kind,
            kind,
            URL,
            "",
            "L01 Vessel mesh.gdf",
            member_sha,
            method,
            of.sha256(of._convert(gdf, work, method)),
            "",
            "",
        )
        for kind, method in (("obj", "gdf>obj"), ("msh", "gdf>obj>msh"))
    ]
    path = tmp_path / "manifest.csv"
    path.write_text(of.to_csv(entries), encoding="utf-8")
    return path


def _no_download(url: str, cache: Path) -> Path:
    return cache / Path(url).name


def test_fetch_rebuilds_and_checks_each_file(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path)
    dest = tmp_path / "dest"
    out = of.fetch(
        dest,
        manifest,
        tmp_path / "cache",
        previews=False,
        download_fn=_no_download,
        log=lambda _m: None,
    )
    assert sorted(p.suffix for p in out) == [".msh", ".obj"]
    for e in of.load_manifest(manifest):
        assert of.sha256((dest / e.path).read_bytes()) == e.sha256


def test_fetch_stops_when_orcina_changed_the_source(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path)
    _archive(tmp_path, GDF.replace("1 1 -1", "1 2 -1"))
    with pytest.raises(of.FetchError, match="changed"):
        of.fetch(
            tmp_path / "dest",
            manifest,
            tmp_path / "cache",
            previews=False,
            download_fn=_no_download,
            log=lambda _m: None,
        )
    assert not (tmp_path / "dest").exists()


def test_fetch_stops_when_the_rebuilt_file_differs(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path)
    rows = list(csv.DictReader(manifest.open(encoding="utf-8")))
    rows[0]["sha256"] = "0" * 64
    manifest.write_text(of.to_csv(of.Entry(**r) for r in rows), encoding="utf-8")
    with pytest.raises(of.FetchError, match="does not match the manifest"):
        of.fetch(
            tmp_path / "dest",
            manifest,
            tmp_path / "cache",
            previews=False,
            download_fn=_no_download,
            log=lambda _m: None,
        )


def test_main_reports_a_failed_check(tmp_path: Path, monkeypatch, capsys) -> None:
    def fail(*_a, **_k):
        raise of.FetchError("boom")

    monkeypatch.setattr(of, "fetch", fail)
    assert of.main(["fetch", "--dest", str(tmp_path)]) == 1
    assert "error: boom" in capsys.readouterr().err


def test_source_of_maps_register_paths_to_archive_members() -> None:
    assert of.source_of(
        "hulls/converted_gdf/data/orcaflex_examples/K_renewables/"
        "K02%2010MW%20fixed-bottom%20OWT/hub.obj"
    ) == ("K02", "hub.gdf")
    assert of.source_of(
        "hulls/converted_gdf/docs/modules/orcawave/examples/L01_default_vessel/"
        "L01 Vessel mesh.msh"
    ) == ("L01", "L01 Vessel mesh.gdf")
    assert of.source_of(
        "hulls/converted_gdf/docs/modules/orcawave/L00_validation_wamit/2.5/"
        "Wamit v7.3 files/Coarse/test06.msh"
    ) == ("L00", "Model files/2.5/Wamit v7.3 files/Coarse/test06.gdf")
    with pytest.raises(KeyError):
        of.source_of("marine_components/anchor.obj")


def test_package_manifest_covers_every_link_row() -> None:
    entries = {e.path: e for e in of.load_manifest()}
    rows = {r["path"]: r for r in build_rows(DATA)}
    links = {p for p, r in rows.items() if r["decision"] == "LINK"}
    assert set(entries) == links
    assert len(entries) == 179
    for path, e in entries.items():
        assert e.committed_sha256 == rows[path]["sha256"]
        assert e.archive_url in of.ARCHIVES.values() or e.kind == "png"
        if e.kind == "png":
            assert all(s in entries for s in e.member.split(";"))
            assert e.sha256 == ""
        else:
            assert len(e.sha256) == 64 and len(e.member_sha256) == 64
    # Six shapes differ from the removed copies: Orcina's archive now holds another
    # K02 hub.gdf, and one L02 copy came from an older GDF.
    differ = [e.path for e in entries.values() if e.note.startswith("differs")]
    assert len(differ) == 6
