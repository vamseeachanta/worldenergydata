"""Private input discovery and default loading with synthetic inputs."""

from pathlib import Path

import pytest

from worldenergydata import private_data
from worldenergydata.field_development.subseaiq import load_subseaiq_fields

DIRECT = "WORLDENERGYDATA_OFFSHORE_ASSETS_DIR"
ROOT = "WORLDENERGYDATA_PRIVATE_DATA_DIR"


@pytest.fixture(autouse=True)
def clear_settings(monkeypatch):
    monkeypatch.delenv(DIRECT, raising=False)
    monkeypatch.delenv(ROOT, raising=False)
    monkeypatch.delenv("FDAS_V30_DIR", raising=False)
    monkeypatch.delenv("LLM_WIKI_FDAS_DIR", raising=False)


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


@pytest.mark.parametrize("settings", ["direct", "wiki", "sibling", "empty"])
def test_v30_directory_precedence(tmp_path, monkeypatch, settings):
    repository = tmp_path / "public"
    wiki = tmp_path / "selected-wiki"
    direct = tmp_path / "selected-workbooks"
    sibling = tmp_path / "llm-wiki-fdas"
    for folder in (repository, wiki, direct, sibling):
        folder.mkdir()
    monkeypatch.setattr(
        private_data, "__file__", repository / "src/worldenergydata/private_data.py"
    )
    expected = sibling / private_data.FDAS_V30_IN_WIKI
    if settings in {"wiki", "direct"}:
        monkeypatch.setenv("LLM_WIKI_FDAS_DIR", str(wiki))
        expected = wiki / private_data.FDAS_V30_IN_WIKI
    if settings == "direct":
        monkeypatch.setenv("FDAS_V30_DIR", str(direct))
        expected = direct
    if settings == "empty":
        monkeypatch.setenv("FDAS_V30_DIR", "")
        monkeypatch.setenv("LLM_WIKI_FDAS_DIR", "")
    assert private_data.fdas_v30_dir() == expected


@pytest.mark.parametrize("windows", [False, True])
def test_legacy_workbook_mapping(tmp_path, monkeypatch, windows):
    monkeypatch.setenv("FDAS_V30_DIR", str(tmp_path))
    relative = private_data.FDAS_V30_LEGACY_PATH + "/nested/input.xlsx"
    if windows:
        relative = relative.replace("/", "\\")
    assert private_data.fdas_v30_path(relative) == tmp_path / "nested/input.xlsx"
    assert private_data.fdas_v30_path(Path(relative)) == (
        tmp_path / "nested/input.xlsx"
    )


@pytest.mark.parametrize(
    "relative",
    ["inputs/input.csv", "docs/modules/bsee/analysis/production/FDAS_V300/input.xlsx"],
)
def test_unrelated_input_is_unchanged(relative):
    assert private_data.fdas_v30_path(relative) == Path(relative)


def test_root_input_precedes_private_copy(tmp_path, monkeypatch):
    root = tmp_path / "root"
    relative = private_data.FDAS_V30_LEGACY_PATH + "/input.xlsx"
    local = root / relative
    local.parent.mkdir(parents=True)
    local.write_bytes(b"synthetic local input")
    private = tmp_path / "private"
    private.mkdir()
    (private / "input.xlsx").write_bytes(b"synthetic private input")
    monkeypatch.setenv("FDAS_V30_DIR", str(private))
    assert private_data.resolve_input(root, relative) == local
    assert private_data.resolve_input(root, relative).read_bytes() == local.read_bytes()


@pytest.mark.parametrize("windows", [False, True])
def test_private_input_fallback(tmp_path, monkeypatch, windows):
    private = tmp_path / "private"
    private.mkdir()
    workbook = private / "input.xlsx"
    workbook.write_bytes(b"synthetic private input")
    monkeypatch.setenv("FDAS_V30_DIR", str(private))
    relative = private_data.FDAS_V30_LEGACY_PATH + "/input.xlsx"
    if windows:
        relative = relative.replace("/", "\\")
    assert private_data.resolve_input(tmp_path / "root", relative) == workbook


@pytest.mark.parametrize("directory_only", [False, True])
def test_missing_private_input_names_configuration(
    tmp_path, monkeypatch, directory_only
):
    monkeypatch.setenv("FDAS_V30_DIR", str(tmp_path))
    if directory_only:
        (tmp_path / "input.xlsx").mkdir()
    relative = private_data.FDAS_V30_LEGACY_PATH + "/input.xlsx"
    with pytest.raises(FileNotFoundError) as exc:
        private_data.resolve_input(tmp_path / "root", relative)
    assert "FDAS_V30_DIR" in str(exc.value)
    assert "LLM_WIKI_FDAS_DIR" in str(exc.value)


def test_missing_unrelated_input_keeps_root_path(tmp_path):
    assert private_data.resolve_input(tmp_path, "inputs/input.csv") == (
        tmp_path / "inputs/input.csv"
    )
