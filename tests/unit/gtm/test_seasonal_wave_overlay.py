"""Monthly NDBC wave overlay for the seasonal intervention report (#427).

Hand-worked expectations from the retained public NDBC monthly percentiles
(data/modules/metocean/first_set_percentiles.csv, stations 42001, 42002,
42003, 42040, dominant period kind):

Jan p50 Hs = (1.26 + 1.40 + 1.23 + 1.16) / 4 = 5.05 / 4 = 1.2625 m
Jul p50 Hs = (0.46 + 0.65 + 0.58 + 0.47) / 4 = 2.16 / 4 = 0.54 m
Jan p90 Hs = (2.47 + 2.61 + 2.41 + 2.22) / 4 = 9.71 / 4 = 2.4275 m
"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
REPORT = ROOT / "reports/gtm/seasonal_intervention_risk_windows.py"
WAVES = ROOT / "data/modules/metocean/first_set_percentiles.csv"
HEADER = "station_id,period_kind,season,height_p50_m,height_p90_m\n"


@pytest.fixture
def report():
    spec = importlib.util.spec_from_file_location("seasonal_waves", REPORT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(tmp_path, rows, header=HEADER):
    path = tmp_path / "waves.csv"
    path.write_text(header + "".join(r + "\n" for r in rows), encoding="utf-8")
    return path


def _full_rows(p50="1.0", p90="2.0", station="S1"):
    return [f"{station},dominant,month_{m:02d},{p50},{p90}" for m in range(1, 13)]


def test_retained_ndbc_monthly_means_match_hand_values(report):
    ov = report.load_wave_overlay(WAVES)
    assert ov["stations"] == ["42001", "42002", "42003", "42040"]
    months = {row["month"]: row for row in ov["months"]}
    assert [row["month"] for row in ov["months"]] == list(range(1, 13))
    assert months[1]["hs_p50_m"] == pytest.approx(1.2625)
    assert months[7]["hs_p50_m"] == pytest.approx(0.54)
    assert months[1]["hs_p90_m"] == pytest.approx(2.4275)
    assert all(row["station_count"] == 4 for row in ov["months"])


def test_season_means_use_the_hurricane_calendar(report, tmp_path):
    rows = [
        f"S1,dominant,month_{m:02d},{'0.5' if 6 <= m <= 11 else '1.5'},3.0"
        for m in range(1, 13)
    ]
    rows += ["S1,dominant,all,9.9,9.9", "S1,dominant,oct_mar,9.9,9.9"]
    ov = report.load_wave_overlay(_write(tmp_path, rows))
    assert ov["hs_p50_m_in_season_mean"] == pytest.approx(0.5)
    assert ov["hs_p50_m_off_season_mean"] == pytest.approx(1.5)


def test_missing_file_gives_no_overlay(report, tmp_path):
    assert report.load_wave_overlay(tmp_path / "absent.csv") is None


@pytest.mark.parametrize(
    "bad", ["nan", "NaN", "inf", "-1", "0", "", "True", "1+2j", "1.2 m", "None"]
)
def test_bad_height_text_is_refused(report, tmp_path, bad):
    rows = _full_rows()
    rows[3] = f"S1,dominant,month_04,{bad},2.0"
    with pytest.raises(ValueError, match="month_04"):
        report.load_wave_overlay(_write(tmp_path, rows))
    rows = _full_rows()
    rows[3] = f"S1,dominant,month_04,1.0,{bad}"
    with pytest.raises(ValueError, match="month_04"):
        report.load_wave_overlay(_write(tmp_path, rows))


def test_missing_column_is_refused(report, tmp_path):
    header = "station_id,period_kind,season,height_p50_m\n"
    rows = [f"S1,dominant,month_{m:02d},1.0" for m in range(1, 13)]
    with pytest.raises(ValueError, match="height_p90_m"):
        report.load_wave_overlay(_write(tmp_path, rows, header))


def test_missing_month_and_duplicate_are_refused(report, tmp_path):
    with pytest.raises(ValueError, match="month 12"):
        report.load_wave_overlay(_write(tmp_path, _full_rows()[:11]))
    rows = _full_rows() + ["S1,dominant,month_05,1.0,2.0"]
    with pytest.raises(ValueError, match="duplicate"):
        report.load_wave_overlay(_write(tmp_path, rows))


def test_bad_month_label_is_refused(report, tmp_path):
    rows = _full_rows() + ["S2,dominant,month_13,1.0,2.0"]
    with pytest.raises(ValueError, match="month_13"):
        report.load_wave_overlay(_write(tmp_path, rows))


def test_other_period_kinds_are_ignored(report, tmp_path):
    rows = _full_rows() + _full_rows("7.0", "8.0", "S2")
    rows = rows[:12] + [r.replace("dominant", "average") for r in rows[12:]]
    ov = report.load_wave_overlay(_write(tmp_path, rows))
    assert ov["stations"] == ["S1"]
    assert ov["months"][0]["hs_p50_m"] == pytest.approx(1.0)


@pytest.mark.parametrize("bad", [None, True, 3, b"x.csv", 1.5])
def test_non_path_argument_is_refused(report, bad):
    with pytest.raises(TypeError):
        report.load_wave_overlay(bad)


def test_payload_and_memo_carry_the_overlay(report):
    payload = report.compute()
    assert payload["metocean_overlay"]["stations"] == [
        "42001",
        "42002",
        "42003",
        "42040",
    ]
    md = report.render_md(payload)
    assert "## Wave climate by month (DATA, NDBC)" in md
    assert "| Jan | 1.26 | 2.43 | 4 |" in md
    assert "No metocean current/wave overlay" not in md
    assert "Wave climate by month" in report.render_html(payload)
