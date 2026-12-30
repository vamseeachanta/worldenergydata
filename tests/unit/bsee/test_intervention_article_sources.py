"""Keep the intervention articles tied to their published code and archives."""

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
ARTICLE = ROOT / "docs/articles/gulf-of-america-well-interventions/reusable-prompt.md"
OUTPUT = ROOT / "examples/bsee/interventions_by_depth/output"
ARCHIVES = ROOT / "data/modules/bsee/zip/2026-11-13"
NAMES = (
    "BoreholeRawData.zip",
    "eWellAPMRawData.zip",
    "eWellEORRawData.zip",
    "eWellWARRawData.zip",
)


def article_checksums():
    prompt = ARTICLE.read_text(encoding="utf-8")
    rows = re.findall(r"^([0-9a-f]{64})  (\w+\.zip)$", prompt, re.MULTILINE)
    assert sorted(name for _, name in rows) == sorted(NAMES)
    return {name: digest for digest, name in rows}


def test_prompt_checksums_match_published_receipts():
    receipts = json.loads((OUTPUT / "manifest.json").read_bytes())["files"]
    assert article_checksums() == {
        row["name"]: row["sha256"] for row in receipts if row["status"] == "downloaded"
    }


def test_revision_four_code_pin_matches_published_receipt():
    """Check the code pin even in a checkout without the historical Git objects."""
    pin = "84fb8fdd332b2a04c01c683efe7cad5c0260370e"
    folder = "examples/bsee/interventions_by_depth"
    page = (OUTPUT.parent / "article/gom-well-interventions-r4.html").read_text(
        encoding="utf-8"
    )
    assert re.findall(r"repository at commit ([^,]+), folder " + folder, page) == [pin]
    study = f"https://github.com/vamseeachanta/worldenergydata/tree/{pin}/{folder}"
    assert page.count(f'href="{study}"') == 2

    # SHA-256 of output/verification.json fetched from GitHub at this commit.
    receipt = (OUTPUT / "verification.json").read_bytes()
    assert hashlib.sha256(receipt).hexdigest() == (
        "03dddc7fbce8effadd4baf58061c70576ecea92099fc10f5b0d5065ca5fc4be9"
    )
    builder = f"{folder}/build_article.py"
    expected = json.loads(receipt)["code_and_basis_sha256"][builder]
    assert hashlib.sha256((ROOT / builder).read_bytes()).hexdigest() == expected


@pytest.mark.parametrize("name", NAMES)
def test_archived_bytes_match_article_checksum(name):
    if not ARCHIVES.exists():
        pytest.skip("historical archives are distributed separately")
    with (ARCHIVES / name).open("rb") as archive:
        digest = hashlib.sha256()
        for chunk in iter(lambda: archive.read(1024 * 1024), b""):
            digest.update(chunk)
    assert digest.hexdigest() == article_checksums()[name]


def analysis_block():
    prompt = ARTICLE.read_text(encoding="utf-8")
    blocks = re.findall(r"^```sh\n(.*?)^```$", prompt, re.MULTILINE | re.DOTALL)
    matches = [block for block in blocks if "count_interventions.py" in block]
    assert len(matches) == 1
    return matches[0]


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_analysis_block_stops_at_first_failure(tmp_path):
    log = tmp_path / "calls.log"
    stub = (
        'python() { echo "$1" >> "$CALL_LOG"; '
        'case "$1" in *count_interventions.py) return 1;; esac; }\n'
    )
    result = subprocess.run(
        ["bash", "-c", stub + analysis_block()],
        cwd=tmp_path,
        env={**os.environ, "CALL_LOG": str(log)},
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    calls = log.read_text(encoding="utf-8").splitlines()
    assert calls == ["examples/bsee/interventions_by_depth/count_interventions.py"]
