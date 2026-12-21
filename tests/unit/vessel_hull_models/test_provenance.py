"""Provenance register of the hull-shape files (#2346): one row per data file, copies listed, nothing deleted."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest

from worldenergydata.vessel_hull_models.provenance import (
    MODULE_DIR,
    REGISTER,
    VENDOR_LICENCE,
    build_rows,
    check,
    classify,
    main,
    summary,
    to_csv,
)

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / MODULE_DIR


def test_committed_register_matches_the_files_on_disk() -> None:
    assert check(DATA) == []


def test_register_counts_match_the_curation_review() -> None:
    # Curation review of 18 Dec 2026 (issue #2346): 174 shapes, 81 distinct,
    # 93 exact copies taking 16.5 MB, 40 files under folders named with %20.
    s = summary(build_rows(DATA))
    assert s["geometry_files"] == 174
    assert s["geometry_distinct"] == 81
    assert s["geometry_copies"] == 93
    assert s["geometry_copy_bytes"] == 16_526_965
    assert s["files_under_pct20_folders"] == 40
    assert s["files"] == 190
    assert s["licence_not_found"] == 190  # no file has a recorded licence


def test_every_copy_points_at_a_kept_file_with_the_same_bytes() -> None:
    rows = {r["path"]: r for r in build_rows(DATA)}
    for row in rows.values():
        status = row["copy_status"]
        if status.startswith("copy of "):
            kept = rows[status[len("copy of ") :]]
            assert kept["sha256"] == row["sha256"]
            assert kept["copy_status"].startswith("keep: ")
            assert "%20" not in kept["path"]
    assert all(r["source_set"] != "not identified" for r in rows.values())


def test_classify_reads_folder_names_and_obj_headers() -> None:
    head = "# Converted from GDF: hub.gdf\n# hub\n# Vertices: 1\n"
    k = classify(
        "hulls/converted_gdf/data/orcaflex_examples/K_renewables/"
        "K02%2010MW%20fixed-bottom%20OWT/hub.obj",
        head,
    )
    assert k.source_set == "OrcaFlex example K02 10MW fixed-bottom OWT (Orcina)"
    assert "converted from hub.gdf, GDF title 'hub'" in k.evidence
    assert k.licence == VENDOR_LICENCE
    l00 = classify(
        "hulls/converted_gdf/docs/modules/orcawave/L00_validation_wamit/2.5/"
        "Wamit v7.3 files/Coarse/test06.msh",
        "$MeshFormat\n",
    )
    assert l00.source_set.startswith("OrcaWave validation against WAMIT, case 2.5")
    assert "Wamit v7.3 files/Coarse" in l00.evidence
    ex = classify(
        "hulls/converted_gdf/docs/modules/orcawave/examples/L01_default_vessel/x.msh",
        "",
    )
    assert ex.source_set == "OrcaWave example L01 (Orcina)"
    assert classify("other/thing.bin", "").source_set == "not identified"


def test_check_reports_added_removed_and_changed_files(tmp_path: Path) -> None:
    (tmp_path / "marine_components").mkdir()
    (tmp_path / "marine_components" / "a.obj").write_text(
        "# A\nv 0 0 0\n", encoding="utf-8"
    )
    (tmp_path / "marine_components" / "b.obj").write_text(
        "# A\nv 0 0 0\n", encoding="utf-8"
    )
    assert check(tmp_path) == [f"{tmp_path / REGISTER} is missing"]
    assert main(["build", "--root", str(tmp_path)]) == 0
    rows = list(
        csv.DictReader(io.StringIO((tmp_path / REGISTER).read_text(encoding="utf-8")))
    )
    assert [r["copy_status"] for r in rows] == [
        "keep: 1 identical copy elsewhere",
        "copy of marine_components/a.obj",
    ]
    assert check(tmp_path) == []
    (tmp_path / "marine_components" / "b.obj").write_text("# B\n", encoding="utf-8")
    (tmp_path / "marine_components" / "c.obj").write_text("# C\n", encoding="utf-8")
    assert check(tmp_path) == [
        "not in register: marine_components/c.obj",
        "changed: marine_components/a.obj",
        "changed: marine_components/b.obj",
    ]
    assert main(["check", "--root", str(tmp_path)]) == 1


def test_to_csv_is_stable() -> None:
    rows = build_rows(DATA)
    assert to_csv(rows) == to_csv(build_rows(DATA))


@pytest.mark.parametrize(
    "name", ["INVENTORY.md", "_metadata.json", "schema.yaml", REGISTER]
)
def test_descriptions_are_not_listed_as_data(name: str) -> None:
    assert name not in {r["path"] for r in build_rows(DATA)}


def test_vendor_source_links_do_not_infer_redistribution_permission():
    # 62 validation paths + 82 diffraction + 24 renewables = 168.
    rows = [r for r in build_rows(DATA) if r["licence"] == VENDOR_LICENCE]
    assert len(rows) == 168
    assert (
        sum(
            "https://www.orcina.com/news/orcawave-validation/" in r["source_evidence"]
            for r in rows
        )
        == 62
    )
    assert (
        sum(
            "https://www.orcina.com/resources/examples/" in r["source_evidence"]
            for r in rows
        )
        == 106
    )
    assert VENDOR_LICENCE.startswith("not found")
