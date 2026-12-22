"""DuckDB pilot parity test; skips cleanly when duckdb is not installed.

Run with: uv run --with duckdb pytest tests/unit/oss_pilots -q
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

duckdb = pytest.importorskip("duckdb")

from worldenergydata.field_development.phase_norms import compute_abandon_context  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]
PILOT = REPO_ROOT / "scripts" / "oss_pilots" / "duckdb_bsee_wells.py"


def _load_pilot():
    spec = importlib.util.spec_from_file_location("duckdb_bsee_wells", PILOT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def well_csv(tmp_path):
    p = tmp_path / "well_data.csv"
    p.write_text(
        "API_WELL_NUMBER,BOREHOLE_STAT_CD\n"
        "1,PA\n2,TA\n3,COM\n4, PA \n5,\n6,ST\n7,PA\n"
    )
    return p


def test_duckdb_abandon_context_matches_ours(well_csv):
    pilot = _load_pilot()
    cfg = {"abandon": {"pa_codes": ["PA", "TA"]}}
    ours = compute_abandon_context(well_csv, cfg)
    duck = pilot.duckdb_abandon_context(duckdb.connect(), well_csv)
    assert duck == {k: ours[k] for k in ("share_pct", "n", "pa_n")}
    assert duck == {"share_pct": 66.7, "n": 6, "pa_n": 4}


def test_duckdb_status_counts_match_pandas(well_csv):
    pilot = _load_pilot()
    duck = pilot.duckdb_status_counts(duckdb.connect(), well_csv)
    assert duck == pilot.pandas_status_counts(well_csv)
    assert duck == {"PA": 3, "TA": 1, "COM": 1, "ST": 1}
