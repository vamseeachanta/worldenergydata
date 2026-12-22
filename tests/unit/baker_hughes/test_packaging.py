"""Check the Baker Hughes documentation shipped to readers of each archive (#1338)."""

import shutil
import subprocess
import sys
import tarfile
from pathlib import Path
from zipfile import ZipFile

import pytest

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # Python 3.10, the declared minimum
    import tomli as tomllib

MEMBER = Path(__file__).resolve().parents[3] / "packages/worldenergydata-baker_hughes"
PACK = "worldenergydata/baker_hughes/docs/agent-pack.md"
MAP = "worldenergydata/baker_hughes/docs/implementation-map.json"
PACKAGE = MEMBER / "src/worldenergydata/baker_hughes"


def selected_package_data(member=MEMBER):
    """Non-Python files the member's package-data globs select, without building."""
    config = tomllib.loads((member / "pyproject.toml").read_text("utf-8"))
    patterns = config["tool"]["setuptools"]["package-data"][
        "worldenergydata.baker_hughes"
    ]
    package = member / "src/worldenergydata/baker_hughes"
    return {
        path.relative_to(member / "src").as_posix()
        for pattern in patterns
        for path in package.glob(pattern)
        if path.is_file() and "__pycache__" not in path.parts
    }


def test_package_data_ships_exactly_the_pack_documents():
    """Fast offline form of the #1338 policy: the pack and its map ship, nothing else."""
    assert selected_package_data() == {PACK, MAP}


# A module can only reach a file shipped inside the package by naming it or by
# building a path from its own location: these are the ways to do the latter.
OWN_LOCATION = (
    "__file__",
    "importlib.resources",
    "importlib_resources",
    "pkgutil",
    "pkg_resources",
)


def test_no_module_names_the_pack_or_locates_its_own_files():
    """Static check over every module, nested ones included.

    No source names either document, and none builds a path from its own
    installed location, so a constructed filename cannot reach docs/ either.
    """
    modules = sorted(PACKAGE.rglob("*.py"))
    assert modules
    for module in modules:
        source = module.read_text("utf-8")
        for token in ("agent-pack", "implementation-map", *OWN_LOCATION):
            assert token not in source, (module, token)


def test_importing_every_module_opens_no_pack_document(monkeypatch):
    """Runtime check: importing each module does not open anything under docs/."""
    import builtins
    import importlib
    import io
    import pkgutil

    docs = (PACKAGE / "docs").resolve()
    opened = []
    real_open = builtins.open

    def recording_open(file, *args, **kwargs):
        if isinstance(file, (str, Path)):
            opened.append(Path(file).resolve())
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", recording_open)
    monkeypatch.setattr(io, "open", recording_open)
    package = importlib.import_module("worldenergydata.baker_hughes")
    for info in pkgutil.walk_packages(package.__path__, package.__name__ + "."):
        importlib.reload(importlib.import_module(info.name))
    importlib.reload(package)
    assert not [p for p in opened if docs in p.parents]


@pytest.mark.slow
def test_distributed_documentation(tmp_path):
    """Build off-tree so neither stale egg metadata nor local builds affect discovery."""
    source = tmp_path / "member"
    shutil.copytree(
        MEMBER,
        source,
        ignore=shutil.ignore_patterns("build", "dist", "*.egg-info", "__pycache__"),
    )
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            "from setuptools.build_meta import build_sdist, build_wheel\n"
            "build_sdist('dist')\n"
            "build_wheel('dist')",
        ],
        cwd=source,
        check=True,
    )
    pack = (MEMBER / "src" / PACK).read_bytes()
    readme = (MEMBER / "README.md").read_bytes()
    (wheel,) = (source / "dist").glob("*.whl")
    with ZipFile(wheel) as archive:
        assert [p for p in archive.namelist() if p.endswith(".md")] == [PACK]
        assert archive.read(PACK) == pack
        package_data = {
            p
            for p in archive.namelist()
            if p.startswith("worldenergydata/") and not p.endswith(".py")
        }
        assert package_data == {PACK, MAP}
        assert archive.read(MAP) == (MEMBER / "src" / MAP).read_bytes()
        (metadata,) = [
            p for p in archive.namelist() if p.endswith(".dist-info/METADATA")
        ]
        assert readme.replace(b"\r\n", b"\n").strip() in archive.read(metadata)

    (sdist,) = (source / "dist").glob("*.tar.gz")
    with tarfile.open(sdist) as archive:
        # Drop the versioned directory at the root of the source archive.
        docs = {
            entry.name.split("/", 1)[1]: archive.extractfile(entry).read()
            for entry in archive
            if entry.isfile() and entry.name.endswith(".md")
        }
        assert docs == {"README.md": readme, f"src/{PACK}": pack}
        names = {entry.name.split("/", 1)[1] for entry in archive if entry.isfile()}
        assert f"src/{MAP}" in names
        assert not any(name.startswith("docs/") for name in names)
