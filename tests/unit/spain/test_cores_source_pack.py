"""Check the CORES evidence cited by the public Spain pack."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SPAIN = ROOT / "packages/worldenergydata-spain/src/worldenergydata/spain"


def test_source_citations_cover_the_claims():
    pack = (SPAIN / "docs/agent-pack.md").read_text(encoding="utf-8")
    source = (
        (SPAIN / "production/cores_source.py").read_text(encoding="utf-8").splitlines()
    )
    claims = {
        "Gas workbook values": ['source_unit="GWh"'],
        "Source metadata": ["hashlib.sha256", "refreshed_at_utc"],
        "Workbook acquisition": [
            "endswith(filename)",
            "response.status",
            "hashlib.sha256",
            "tmp_path.replace",
        ],
        "Cached source metadata": ["cache_reused"],
        "SF4": ["checked_at_utc", "min(_utc_instant", "acquired_at_utc"],
        "W3": ["return {}"],
        "W6": ['errors="replace"', "valid_type", "workbook.source_unit"],
        "2026-10-15 | Initial documentation | A recorded digest": ["cache_reused"],
        "CORES oil and gas workbook datasets": [
            'source_unit="tonnes"',
            'source_unit="GWh"',
        ],
        "HTTP discovery/cache": [
            "def discover",
            "def _cached_metadata",
            "def _validate_workbook_response",
            "def _workbook_metadata",
        ],
        "`production/__init__.py`": ["def _workbook_metadata"],
        "O3": ["cache_reused"],
    }
    for label, markers in claims.items():
        row = next(line for line in pack.splitlines() if line.startswith("| " + label))
        ranges = re.findall(r"cores_source\.py:L(\d+)-L(\d+)", row)
        cited = "\n".join(
            line for a, b in ranges for line in source[int(a) - 1 : int(b)]
        )
        for marker in markers:
            assert marker in cited, (label, marker)
        if label == "SF4":
            assert "checked_at_utc" in row and "refreshed_at_utc" in row
            assert "test_cache_reuse_keeps_acquisition_time" in row
