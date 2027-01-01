"""Monthly NDBC current overlay for the seasonal intervention report (#427).

Hand-worked expectations from the retained public NDBC TABS percentiles
(data/modules/metocean/ndbc_tabs_current_monthly.csv, stations 42049, 42050,
42051, 2 m depth):

Jan p50 = (0.301 + 0.145 + 0.1695) / 3 = 0.6155 / 3 = 0.205167 m/s (shown 0.21)
Jul p50 = (0.174 + 0.203 + 0.110) / 3 = 0.487 / 3 = 0.16233 m/s
Jan p90 = (0.632 + 0.342 + 0.429) / 3 = 1.403 / 3 = 0.46767 m/s
"""

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
REPORT = ROOT / "reports/gtm/seasonal_intervention_risk_windows.py"
CURRENTS = ROOT / "data/modules/metocean/ndbc_tabs_current_monthly.csv"
MANIFEST = ROOT / "data/modules/metocean/ndbc_tabs_current_manifest.csv"
HEADER = "station_id,month,speed_p50_m_s,speed_p90_m_s\n"


@pytest.fixture
def report():
    spec = importlib.util.spec_from_file_location("seasonal_currents", REPORT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(tmp_path, rows, header=HEADER):
    path = tmp_path / "currents.csv"
    path.write_text(header + "".join(r + "\n" for r in rows), encoding="utf-8")
    return path


def _full_rows(p50="0.2", p90="0.5", station="S1"):
    return [f"{station},{m},{p50},{p90}" for m in range(1, 13)]


def test_retained_monthly_means_match_hand_values(report):
    ov = report.load_current_overlay(CURRENTS)
    assert ov["stations"] == ["42049", "42050", "42051"]
    months = {row["month"]: row for row in ov["months"]}
    assert [row["month"] for row in ov["months"]] == list(range(1, 13))
    assert months[1]["speed_p50_m_s"] == pytest.approx(0.6155 / 3)
    assert months[7]["speed_p50_m_s"] == pytest.approx(0.487 / 3)
    assert months[1]["speed_p90_m_s"] == pytest.approx(1.403 / 3)
    assert all(row["station_count"] == 3 for row in ov["months"])


def test_manifest_lists_every_source_file(report):
    lines = MANIFEST.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "file,url,bytes,sha256,valid_readings"
    assert len(lines) == 34  # 11 + 12 + 10 annual files
    assert all(
        ",https://www.ndbc.noaa.gov/data/historical/adcp/" in line for line in lines[1:]
    )


def test_season_means_use_the_hurricane_calendar(report, tmp_path):
    rows = [f"S1,{m},{'0.1' if 6 <= m <= 11 else '0.3'},0.6" for m in range(1, 13)]
    ov = report.load_current_overlay(_write(tmp_path, rows))
    assert ov["speed_p50_m_s_in_season_mean"] == pytest.approx(0.1)
    assert ov["speed_p50_m_s_off_season_mean"] == pytest.approx(0.3)


def test_missing_file_gives_no_overlay(report, tmp_path):
    assert report.load_current_overlay(tmp_path / "absent.csv") is None


@pytest.mark.parametrize(
    "bad", ["nan", "NaN", "inf", "-1", "0", "", "True", "1+2j", "0.2 m/s", "None"]
)
def test_bad_speed_text_is_refused(report, tmp_path, bad):
    rows = _full_rows()
    rows[3] = f"S1,4,{bad},0.5"
    with pytest.raises(ValueError, match="S1 month 4"):
        report.load_current_overlay(_write(tmp_path, rows))
    rows = _full_rows()
    rows[3] = f"S1,4,0.2,{bad}"
    with pytest.raises(ValueError, match="S1 month 4"):
        report.load_current_overlay(_write(tmp_path, rows))


def test_p90_below_p50_is_refused(report, tmp_path):
    rows = _full_rows()
    rows[0] = "S1,1,0.5,0.2"
    with pytest.raises(ValueError, match="p90 below p50"):
        report.load_current_overlay(_write(tmp_path, rows))


@pytest.mark.parametrize("bad", ["0", "13", "1.0", "True", "nan", "", "-1", "jan"])
def test_bad_month_is_refused(report, tmp_path, bad):
    rows = _full_rows() + [f"S2,{bad},0.2,0.5"]
    with pytest.raises(ValueError, match="calendar month"):
        report.load_current_overlay(_write(tmp_path, rows))


def test_missing_column_month_and_duplicate_are_refused(report, tmp_path):
    header = "station_id,month,speed_p50_m_s\n"
    rows = [f"S1,{m},0.2" for m in range(1, 13)]
    with pytest.raises(ValueError, match="speed_p90_m_s"):
        report.load_current_overlay(_write(tmp_path, rows, header))
    with pytest.raises(ValueError, match="month 12"):
        report.load_current_overlay(_write(tmp_path, _full_rows()[:11]))
    with pytest.raises(ValueError, match="duplicate"):
        report.load_current_overlay(_write(tmp_path, _full_rows() + ["S1,5,0.2,0.5"]))


@pytest.mark.parametrize("bad", [None, True, 3, b"x.csv", 1.5])
def test_non_path_argument_is_refused(report, bad):
    with pytest.raises(TypeError):
        report.load_current_overlay(bad)


def test_payload_and_memo_carry_the_current_overlay(report):
    payload = report.compute()
    assert payload["current_overlay"]["stations"] == ["42049", "42050", "42051"]
    md = report.render_md(payload)
    assert "## Near-surface current by month (DATA, NDBC)" in md
    assert "| Jan | 0.21 | 0.47 | 3 |" in md
    assert "No current overlay" not in md
    assert "Near-surface current by month" in report.render_html(payload)


def test_current_terms_qualify_publication_of_percentiles(report):
    payload = report.compute()
    for text in (
        payload["current_overlay"]["source_note"],
        report.render_md(payload),
        report.render_html(payload),
    ):
        assert "Permission to publish these derived percentiles is assumed" in text
        assert "NDBC file terms remain unconfirmed" in text


def test_source_note_discloses_sustained_runs(report):
    # The kept files hold runs of several hours above 1.3 m/s (42050, 21 Aug 2010:
    # 20 readings, 9.5 h, to 5.25 m/s), not only single spikes.
    note = report.CURRENT_SOURCE_NOTE
    assert "including runs of several hours" in note
    assert "single readings" not in note


def test_builder_parses_and_skips_missing_speeds(tmp_path, monkeypatch):
    import gzip

    sys.path.insert(0, str(ROOT / "reports/gtm"))
    try:
        import build_tabs_current_monthly as builder
    finally:
        sys.path.pop(0)
    lines = ["#YY  MM DD hh mm DEP01 DIR01 SPD01", "#yr  mo dy hr mn m degT cm/s"]
    lines += [f"2015 03 01 00 {i:02d} 2.0 90 {10 + i}.0" for i in range(4)]
    lines += ["2015 03 01 01 00 2.0 999 999.0"]
    path = tmp_path / "42050a2015.txt.gz"
    with gzip.open(path, "wt", encoding="ascii") as f:
        f.write("\n".join(lines) + "\n")
    got = list(builder.parse_file(path))
    assert got == [(3, 2.0, 0.10), (3, 2.0, 0.11), (3, 2.0, 0.12), (3, 2.0, 0.13)]
    monkeypatch.setattr(builder, "MIN_VALID", 4)
    rows, manifest = builder.build(tmp_path)
    assert rows[0]["speed_p50_m_s"] == pytest.approx(0.115)  # (0.11 + 0.12) / 2
    assert rows[0]["speed_p90_m_s"] == pytest.approx(0.127)  # 0.12 + 0.7 * 0.01
    assert manifest[0]["valid_readings"] == 4


def _builder():
    sys.path.insert(0, str(ROOT / "reports/gtm"))
    try:
        import build_tabs_current_monthly as builder
    finally:
        sys.path.pop(0)
    return builder


def test_retained_csv_keeps_full_precision():
    text = CURRENTS.read_text(encoding="utf-8")
    assert "42051,1,2.0,11662,9,0.1695,0.429" in text


def test_main_refuses_empty_dir_and_leaves_outputs(tmp_path, monkeypatch):
    builder = _builder()
    monkeypatch.setattr(builder, "REPO_ROOT", str(tmp_path))
    for rel in (builder.CURRENT_CSV, builder.CURRENT_MANIFEST):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("keep\n", encoding="utf-8")
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ValueError, match="nothing written"):
        builder.main(["x", str(empty)])
    with pytest.raises(ValueError, match="nothing written"):
        builder.main(["x", str(empty), "--refresh"])
    for rel in (builder.CURRENT_CSV, builder.CURRENT_MANIFEST):
        assert (tmp_path / rel).read_text(encoding="utf-8") == "keep\n"


def test_check_refuses_partial_or_changed_files():
    builder = _builder()
    rows = [{"station_id": "42049"}]
    retained = {"a.gz": "11", "b.gz": "22"}
    builder.check(
        rows,
        [{"file": "a.gz", "sha256": "11"}, {"file": "b.gz", "sha256": "22"}],
        retained,
    )
    with pytest.raises(ValueError, match=r"missing \['b.gz'\]"):
        builder.check(rows, [{"file": "a.gz", "sha256": "11"}], retained)
    with pytest.raises(ValueError, match=r"sha256 changed \['b.gz'\]"):
        builder.check(
            rows,
            [{"file": "a.gz", "sha256": "11"}, {"file": "b.gz", "sha256": "99"}],
            retained,
        )
    builder.check(rows, [{"file": "a.gz", "sha256": "11"}], retained, refresh=True)
