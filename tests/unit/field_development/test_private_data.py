"""Offshore catalog discovery and default loading with synthetic inputs."""

from pathlib import Path

import pytest

from worldenergydata import private_data
from worldenergydata.field_development.subseaiq import load_subseaiq_fields

DIRECT = "WORLDENERGYDATA_OFFSHORE_ASSETS_DIR"
ROOT = "WORLDENERGYDATA_PRIVATE_DATA_DIR"
V30_DIRECT = "FDAS_V30_DIR"
V30_WIKI = "LLM_WIKI_FDAS_DIR"


@pytest.fixture(autouse=True)
def clear_settings(monkeypatch):
    monkeypatch.delenv(DIRECT, raising=False)
    monkeypatch.delenv(ROOT, raising=False)
    monkeypatch.delenv(V30_DIRECT, raising=False)
    monkeypatch.delenv(V30_WIKI, raising=False)


def catalog(folder):
    curated = folder / "curated"
    curated.mkdir(parents=True)
    (curated / "fields.csv").write_text(
        "FIELD_NAME,WATER_DEPTH_M\nSynthetic field,120\n", encoding="utf-8"
    )
    return folder


def test_dataset_directory_wins(tmp_path, monkeypatch):
    direct = catalog(tmp_path / "catalog")
    monkeypatch.setenv(ROOT, str(tmp_path / "unused"))
    monkeypatch.setenv(DIRECT, str(direct))
    assert private_data.offshore_assets_dir() == direct
    [field] = load_subseaiq_fields()
    assert (field.name, field.water_depth_m) == ("Synthetic field", 120)


def test_private_root(tmp_path, monkeypatch):
    folder = catalog(tmp_path / "offshore_assets")
    monkeypatch.setenv(ROOT, str(tmp_path))
    assert private_data.offshore_assets_dir() == folder


def test_repository_fallback(tmp_path, monkeypatch):
    folder = catalog(tmp_path / "data/modules/offshore_assets")
    monkeypatch.setattr(
        private_data, "__file__", tmp_path / "src/worldenergydata/private_data.py"
    )
    assert private_data.offshore_assets_dir() == folder
    assert load_subseaiq_fields()[0].name == "Synthetic field"


@pytest.mark.parametrize(
    "contents",
    [
        None,
        "",
        "# Data unavailable\n",
        "Data withheld, see README\n",
        "version https://git-lfs.github.com/spec/v1\n",
    ],
)
def test_missing_or_placeholder_catalog(tmp_path, monkeypatch, contents):
    catalog(tmp_path / "offshore_assets")
    monkeypatch.setenv(ROOT, str(tmp_path))
    monkeypatch.setenv(DIRECT, str(tmp_path))
    curated = tmp_path / "curated"
    curated.mkdir()
    (curated / "fields.csv.md").write_text("# Data unavailable\n", encoding="utf-8")
    if contents is not None:
        (curated / "fields.csv").write_text(contents, encoding="utf-8")
    with pytest.raises(private_data.PrivateDataMissing) as exc:
        private_data.offshore_assets_dir()
    assert isinstance(exc.value, FileNotFoundError)
    message = str(exc.value)
    assert DIRECT in message and ROOT in message and "held privately" in message


def test_v30_direct_directory_wins(tmp_path, monkeypatch):
    direct = tmp_path / "direct"
    direct.mkdir()
    monkeypatch.setenv(V30_DIRECT, str(direct))
    monkeypatch.setenv(V30_WIKI, str(tmp_path / "wiki"))
    assert private_data.fdas_v30_dir() == direct


def test_v30_wiki_directory(tmp_path, monkeypatch):
    monkeypatch.setenv(V30_WIKI, str(tmp_path))
    assert private_data.fdas_v30_dir() == tmp_path / private_data.FDAS_V30_IN_WIKI


@pytest.mark.parametrize("empty_settings", [False, True])
def test_v30_sibling_checkout(tmp_path, monkeypatch, empty_settings):
    repo = tmp_path / "public"
    monkeypatch.setattr(
        private_data, "__file__", repo / "src/worldenergydata/private_data.py"
    )
    if empty_settings:
        monkeypatch.setenv(V30_DIRECT, "")
        monkeypatch.setenv(V30_WIKI, "")
    expected = tmp_path / "llm-wiki-fdas" / private_data.FDAS_V30_IN_WIKI
    assert private_data.fdas_v30_dir() == expected


@pytest.mark.parametrize("separator", ["/", "\\"])
def test_v30_legacy_path_mapping(tmp_path, monkeypatch, separator):
    monkeypatch.setenv(V30_DIRECT, str(tmp_path))
    relative = private_data.FDAS_V30_LEGACY_PATH + "/nested/input.xlsx"
    assert private_data.fdas_v30_path(relative.replace("/", separator)) == (
        tmp_path / "nested/input.xlsx"
    )


@pytest.mark.parametrize("relative", ["other/input.csv", "docs/input.xlsx"])
def test_v30_unrelated_paths_unchanged(relative):
    assert private_data.fdas_v30_path(relative) == Path(relative)


def test_v30_prefix_requires_directory_boundary():
    relative = private_data.FDAS_V30_LEGACY_PATH + "_other/input.xlsx"
    assert private_data.fdas_v30_path(relative) == Path(relative)


def test_resolve_input_prefers_existing_root_file(tmp_path, monkeypatch):
    relative = Path(private_data.FDAS_V30_LEGACY_PATH) / "input.xlsx"
    local = tmp_path / "public" / relative
    local.parent.mkdir(parents=True)
    local.write_bytes(b"local synthetic workbook")
    private = tmp_path / "private"
    private.mkdir()
    (private / relative.name).write_bytes(b"private synthetic workbook")
    monkeypatch.setenv(V30_DIRECT, str(private))
    assert private_data.resolve_input(tmp_path / "public", relative) == local
    assert local.read_bytes() == b"local synthetic workbook"


def test_resolve_input_uses_private_file(tmp_path, monkeypatch):
    private = tmp_path / "private"
    private.mkdir()
    workbook = private / "input.xlsx"
    workbook.write_bytes(b"synthetic workbook")
    monkeypatch.setenv(V30_DIRECT, str(private))
    relative = Path(private_data.FDAS_V30_LEGACY_PATH) / workbook.name
    assert private_data.resolve_input(tmp_path / "public", relative) == workbook


@pytest.mark.parametrize("directory_only", [False, True])
def test_resolve_input_missing_private_copy_names_settings(
    tmp_path, monkeypatch, directory_only
):
    private = tmp_path / "private"
    private.mkdir()
    if directory_only:
        (private / "input.xlsx").mkdir()
    monkeypatch.setenv(V30_DIRECT, str(private))
    relative = Path(private_data.FDAS_V30_LEGACY_PATH) / "input.xlsx"
    with pytest.raises(FileNotFoundError) as exc:
        private_data.resolve_input(tmp_path / "public", relative)
    assert V30_DIRECT in str(exc.value) and V30_WIKI in str(exc.value)


def test_resolve_input_unrelated_missing_path_unchanged(tmp_path):
    relative = Path("other/input.csv")
    assert private_data.resolve_input(tmp_path, relative) == tmp_path / relative
