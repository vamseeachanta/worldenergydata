"""Offshore catalog discovery and default loading with synthetic inputs."""

import pytest

from worldenergydata import private_data
from worldenergydata.field_development.subseaiq import load_subseaiq_fields

DIRECT = "WORLDENERGYDATA_OFFSHORE_ASSETS_DIR"
ROOT = "WORLDENERGYDATA_PRIVATE_DATA_DIR"


@pytest.fixture(autouse=True)
def clear_settings(monkeypatch):
    monkeypatch.delenv(DIRECT, raising=False)
    monkeypatch.delenv(ROOT, raising=False)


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


def test_catalog_with_blank_lines(tmp_path, monkeypatch):
    folder = catalog(tmp_path)
    (folder / "curated" / "fields.csv").write_text(
        "FIELD_NAME,WATER_DEPTH_M\nA,120\n\nB,1200\n\n", encoding="utf-8"
    )
    monkeypatch.setenv(DIRECT, str(folder))
    fields = load_subseaiq_fields()
    assert [(f.name, f.water_depth_m) for f in fields] == [("A", 120), ("B", 1200)]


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
        "FIELD_NAME,WATER_DEPTH_M\nA,120\nB,1,200\n",
        "FIELD_NAME,WATER_DEPTH_M\nA,120\nB\n",
        "FIELD_NAME,WATER_DEPTH_M,WATER_DEPTH_M\nA,120,12\n",
        "NOTICE,LOCATION\nData moved,contact administrator\n",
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
