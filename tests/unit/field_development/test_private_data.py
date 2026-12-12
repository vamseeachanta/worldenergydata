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


def test_relative_v30_overrides_are_absolute(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_WIKI_FDAS_DIR", "wiki")
    monkeypatch.setenv("FDAS_V30_DIR", "inputs/v30")
    assert private_data.fdas_v30_dir() == tmp_path / "inputs/v30"
    monkeypatch.delenv("FDAS_V30_DIR")
    assert private_data.fdas_v30_dir() == tmp_path / "wiki" / private_data.FDAS_V30_IN_WIKI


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
        private_data, "__file__",
        tmp_path / "packages/worldenergydata-core/src/worldenergydata/private_data/__init__.py",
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
