"""Check the Baker Hughes documentation shipped to readers of each archive (#1338)."""

import shutil
import subprocess
import sys
import tarfile
from pathlib import Path
from zipfile import ZipFile

import pytest

MEMBER = Path(__file__).resolve().parents[3] / "packages/worldenergydata-baker_hughes"
PACK = "worldenergydata/baker_hughes/docs/agent-pack.md"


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
