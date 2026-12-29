"""DuckDB pilot tests. Only SQL comparisons require DuckDB.

Run with: uv run --with duckdb pytest tests/unit/oss_pilots -q
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from worldenergydata.field_development.phase_norms import compute_abandon_context

REPO_ROOT = Path(__file__).resolve().parents[3]
PILOT = REPO_ROOT / "scripts" / "oss_pilots" / "duckdb_bsee_wells.py"


def _load_pilot():
    spec = importlib.util.spec_from_file_location("duckdb_bsee_wells", PILOT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def duckdb():
    return pytest.importorskip("duckdb")


@pytest.fixture
def well_csv(tmp_path):
    p = tmp_path / "well_data.csv"
    p.write_text(
        "API_WELL_NUMBER,BOREHOLE_STAT_CD,REGION_CODE\n"
        "1,PA,G\n2,TA,P\n3,COM,G\n4, PA ,G\n5,,G\n6,ST,G\n7,PA,G\n"
    )
    return p


def test_pilot_describes_multiregional_share():
    description = _load_pilot().__doc__
    assert "multiregional PA/TA share" in description
    assert "labels its earlier result as Gulf-only" in description


def test_pilot_cites_boreholes_and_production_separately():
    path = REPO_ROOT / "docs/oss-landscape/energy-data.md"
    review = path.read_text(encoding="utf-8")
    pilot = review.split("## 4. Pilot", 1)[1].split("## ", 1)[0]
    assert "[BSEE Borehole dataset](https://www.data.bsee.gov/Main/Well.aspx)" in pilot
    assert "[OGOR-A](https://www.data.bsee.gov/Main/OGOR-A.aspx)" in review


@pytest.mark.parametrize("repeat", ["0", "-1"])
def test_cli_rejects_nonpositive_repeat(monkeypatch, capsys, repeat):
    monkeypatch.setattr("sys.argv", [str(PILOT), "--repeat", repeat])
    with pytest.raises(SystemExit) as exc:
        _load_pilot().main()
    assert exc.value.code == 2
    assert "--repeat must be at least 1" in capsys.readouterr().err


def test_duckdb_abandon_context_matches_ours(well_csv, duckdb):
    pilot = _load_pilot()
    cfg = {"abandon": {"pa_codes": ["PA", "TA"]}}
    ours = compute_abandon_context(well_csv, cfg)
    duck = pilot.duckdb_abandon_context(duckdb.connect(), well_csv)
    assert duck == {k: ours[k] for k in ("share_pct", "n", "pa_n")}
    assert duck == {"share_pct": 66.7, "n": 6, "pa_n": 4}


def test_duckdb_status_counts_match_pandas(well_csv, duckdb):
    pilot = _load_pilot()
    duck = pilot.duckdb_status_counts(duckdb.connect(), well_csv)
    assert duck == pilot.pandas_status_counts(well_csv)
    assert duck == {"PA": 3, "TA": 1, "COM": 1, "ST": 1}
