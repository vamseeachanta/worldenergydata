# ABOUTME: TDD suite for the phase-norm layer (issue #848) — stage metrics vs
# ABOUTME: leave-one-field-out play baselines with honest degradation states.

import json
import statistics
from datetime import date, datetime, timedelta

import numpy as np
import openpyxl
import pytest

from worldenergydata.field_development import phase_norms as pn
from worldenergydata.private_data import fdas_v30_path

# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------

CFG = {
    "min_n": 4,  # small values so fixtures stay tiny; prod values live in YAML
    "field_min_n": 2,
    "low_n_threshold": 4,
    "max_days": 1000,
    "join_coverage_min": 0.9,
    "lease_name_to_field": {
        "Alpha": "alpha",
        "Beta": "beta",
        "Gamma North": "gamma",
        "Gamma South": "gamma",
    },
    "benchmark_field_to_field": {
        "Alpha": "alpha",
        "Beta": "beta",
        "Gamma": "gamma",
    },
    "field_ids": ["alpha", "beta", "gamma"],
    "abandon": {"pa_codes": ["PA", "TA"]},
    "chip_metrics": {
        "drill": "drill_days_median",
        "complete": "completion_days_median",
        "produce": "uptime_median",
        "workover": "interventions_per_well",
        "abandon": "pa_share",
    },
}

SPUD = date(2020, 1, 1)
# Drilling days come from the two date columns. DRILLING_DAYS holds a
# deliberately different value (days + 1000) so a loader reading it fails.
XLSX_ROWS = [
    # LEASE_NAME, API_WELL_NUMBER, calendar drill days, COMPLETION_DAYS, TVD
    ("Alpha", "608100000001.0", 10, 20, 10000),
    ("Alpha", "608100000002.0", 20, 30, 20000),
    ("Beta", "608100000003.0", 30, 40, 15000),
    ("Beta", "608100000004.0", 40, 50, 15000),
    ("Gamma North", "608100000005.0", 50, 60, 15000),
    ("Gamma South", "608100000006.0", 60, 70, 15000),
    # censor targets:
    ("Alpha", "608100000007.0", -5, 10, 15000),  # TD before spud
    ("Beta", "608100000008.0", 2000, 10, 15000),  # over max_days
    ("Unknown Lease", "608100000009.0", 10, 10, 15000),  # unmapped lease
    (None, None, 99999, None, None),  # blank/TOTALS trailer analogue
]

HEADER = [
    "LEASE_NAME",
    "API_WELL_NUMBER",
    "WELL_SPUD_DATE",
    "TOTAL_DEPTH_DATE",
    "DRILLING_DAYS",
    "COMPLETION_DAYS",
    "MAX_WELL_BORE_TVD",
]


def _mdy(d):
    return d.strftime("%m/%d/%Y")


@pytest.fixture()
def xlsx_path(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(HEADER)
    for lease, api, days, compl, tvd in XLSX_ROWS:
        if lease is None:
            ws.append([None, None, None, None, days, compl, tvd])
            continue
        td = SPUD + timedelta(days=days)
        ws.append([lease, api, _mdy(SPUD), _mdy(td), days + 1000, compl, tvd])
    p = tmp_path / "dc.xlsx"
    wb.save(p)
    return p


BENCH_ROWS = [
    {
        "api12": "608100000001",
        "field": "Alpha",
        "uptime_pct": "90.0",
        "decline_annual_pct": "10.0",
        "cum_oil_mmbbl": "10.0",
        "interventions": "1",
    },
    {
        "api12": "608100000002",
        "field": "Alpha",
        "uptime_pct": "92.0",
        "decline_annual_pct": "12.0",
        "cum_oil_mmbbl": "20.0",
        "interventions": "0",
    },
    {
        "api12": "608100000003",
        "field": "Beta",
        "uptime_pct": "94.0",
        "decline_annual_pct": "14.0",
        "cum_oil_mmbbl": "30.0",
        "interventions": "2",
    },
    {
        "api12": "608100000004",
        "field": "Beta",
        "uptime_pct": "96.0",
        "decline_annual_pct": "16.0",
        "cum_oil_mmbbl": "40.0",
        "interventions": "1",
    },
    {
        "api12": "608100000005",
        "field": "Gamma",
        "uptime_pct": "98.0",
        "decline_annual_pct": "18.0",
        "cum_oil_mmbbl": "50.0",
        "interventions": "3",
    },
    {
        "api12": "608100000006",
        "field": "Gamma",
        "uptime_pct": "88.0",
        "decline_annual_pct": "20.0",
        "cum_oil_mmbbl": "60.0",
        "interventions": "0",
    },
]


@pytest.fixture()
def bench_csv(tmp_path):
    p = tmp_path / "bench.csv"
    cols = list(BENCH_ROWS[0].keys())
    lines = [",".join(cols)]
    lines += [",".join(r[c] for c in cols) for r in BENCH_ROWS]
    p.write_text("\n".join(lines) + "\n")
    return p


# ---------------------------------------------------------------------------
# 1 — loader drops blank/TOTALS rows and censors durations, with counts
# ---------------------------------------------------------------------------


def test_lt_loader_drops_blank_and_totals_rows_and_censors(xlsx_path):
    rows, exclusions = pn.load_lt_population(xlsx_path, CFG)
    apis = {r["api"] for r in rows}
    assert "608100000009" not in apis  # unmapped lease excluded
    # 6 clean wells + 2 rows whose drill value was censored to None but whose
    # completion value stays usable (censoring is per-metric, not per-row)
    assert len(rows) == 8
    censored = {r["api"]: r for r in rows}
    assert censored["608100000007"]["drill_days"] is None
    assert censored["608100000007"]["compl_days"] == 10
    assert censored["608100000008"]["drill_days"] is None
    assert exclusions["blank_or_totals"] == 1
    assert exclusions["unmapped_lease"] == 1
    assert exclusions["drill_nonpositive"] == 1
    assert exclusions["drill_over_max"] == 1


# 2 — api normalization (float-string suffix + zero padding)


def test_normalize_api_float_suffix_and_padding():
    assert pn.normalize_api("608100000001.0") == "608100000001"
    assert pn.normalize_api("608100000001") == "608100000001"
    assert pn.normalize_api("8100000001") == "008100000001"
    assert pn.normalize_api(None) is None


# 3 — benchmark↔xlsx consistency gate


def test_join_coverage_gate_fails_below_threshold(xlsx_path, bench_csv):
    lt_rows, _ = pn.load_lt_population(xlsx_path, CFG)
    bench = pn.load_benchmark(bench_csv, CFG)
    cov = pn.benchmark_consistency(bench, lt_rows)
    assert cov == 1.0
    bad_cfg = dict(CFG, join_coverage_min=1.01)
    with pytest.raises(pn.JoinCoverageError):
        pn.assert_join_coverage(cov, bad_cfg)


# 4 — leave-one-field-out baseline excludes the field itself


def test_leave_one_field_out_baseline_excludes_self(xlsx_path):
    rows, _ = pn.load_lt_population(xlsx_path, CFG)
    # drill_days pool: alpha[10,20] beta[30,40] gamma[50,60]
    base = pn.loo_baseline(rows, "alpha", "drill_days", CFG)
    assert base.status == "ok"
    assert base.metric.value == 45  # median of [30,40,50,60]
    assert base.metric.n == 4
    assert base.method == "leave_one_field_out"


# 5 — field-side low-n flag and insufficient states


def test_field_side_low_n_flag_and_insufficient(xlsx_path):
    rows, _ = pn.load_lt_population(xlsx_path, CFG)
    entries = pn.compute_norms(rows, [], CFG)
    drill = {e.field_id: e for e in entries if e.metric_id == "drill_days_median"}
    assert drill["alpha"].field_status == "low_n"  # n=2 < low_n_threshold=4
    assert drill["alpha"].field.n == 2
    solo_cfg = dict(CFG, field_min_n=3)
    entries2 = pn.compute_norms(rows, [], solo_cfg)
    drill2 = {e.field_id: e for e in entries2 if e.metric_id == "drill_days_median"}
    assert drill2["alpha"].field_status == "insufficient"
    assert drill2["alpha"].field is None


# 6 — roadmap/unavailable comparators never carry numbers


def test_unavailable_and_roadmap_never_carry_numbers(xlsx_path):
    rows, _ = pn.load_lt_population(xlsx_path, CFG)
    entries = pn.compute_norms(rows, [], CFG)
    for e in entries:
        if e.country.status in ("roadmap", "unavailable"):
            assert e.country.metric is None
            assert e.delta_country_pct is None
            assert e.country.reason
        if e.stage == "abandon":
            assert e.field is None and e.field_status == "unavailable"
            assert e.play.status == "unavailable"


# 7 — deltas only within same basis AND population


def test_delta_requires_same_basis_and_population():
    a = pn.MetricValue(50, 10, "calendar_days", "xlsx_wellbores", "median")
    b = pn.MetricValue(40, 10, "calendar_days", "xlsx_wellbores", "median")
    assert pn.delta_pct(a, b) == 25.0
    c = pn.MetricValue(40, 10, "rig_days", "xlsx_wellbores", "median")
    with pytest.raises(pn.BasisMismatchError):
        pn.delta_pct(a, c)
    d = pn.MetricValue(40, 10, "calendar_days", "benchmark_wells", "median")
    with pytest.raises(pn.BasisMismatchError):
        pn.delta_pct(a, d)


# 8 — schema completeness + deterministic serialization


def test_norms_json_schema_complete_and_deterministic(xlsx_path, bench_csv, tmp_path):
    rows, exclusions = pn.load_lt_population(xlsx_path, CFG)
    bench = pn.load_benchmark(bench_csv, CFG)
    entries = pn.compute_norms(rows, bench, CFG)
    prov = pn.build_provenance(
        sources=[{"path": str(xlsx_path), "rows_total": 10, "rows_used": 6}],
        exclusions=exclusions,
        join_coverage=1.0,
    )
    out1 = tmp_path / "a.json"
    out2 = tmp_path / "b.json"
    pn.write_norms_json(entries, prov, out1)
    pn.write_norms_json(entries, prov, out2)
    assert out1.read_text() == out2.read_text()  # deterministic
    doc = json.loads(out1.read_text())
    assert doc["schema_version"] == pn.SCHEMA_VERSION
    assert doc["provenance"]["join_coverage"] == 1.0
    got = {(e["field_id"], e["stage"], e["metric_id"]) for e in doc["entries"]}
    for fid in CFG["field_ids"]:
        for stage in ("drill", "complete", "produce", "workover", "abandon"):
            assert any(k[0] == fid and k[1] == stage for k in got)
    for e in doc["entries"]:
        assert {"field_id", "stage", "metric_id", "unit", "field_status"} <= set(e)


# 9 — golden reconciliation contract (against the published drilling-insights
#     figure; uses the REAL repo workbook)


def test_golden_reconciliation_against_drilling_insights():
    cfg = pn.load_config(pn.DEFAULT_CONFIG_PATH)
    rows, _ = pn.load_lt_population(fdas_v30_path(cfg["sources"]["lt_dc_xlsx"]), cfg)
    drill = [r["drill_days"] for r in rows if r["drill_days"] is not None]
    med = pn.median(drill)
    assert len(drill) == cfg["golden"]["drill_population_n"]
    assert med == pytest.approx(cfg["golden"]["drill_play_median_days"], abs=0.05)


# 10 — lease-name split mapping (Cascade/Chinook, Jack/St Malo analogue)


def test_lease_name_field_split_mapping(xlsx_path):
    rows, _ = pn.load_lt_population(xlsx_path, CFG)
    gamma = [r for r in rows if r["field_id"] == "gamma"]
    assert len(gamma) == 2  # Gamma North + Gamma South merged


# 11 — chips payload for the poster generator (incl. degraded states)


def test_chips_payload_states(xlsx_path, bench_csv):
    rows, _ = pn.load_lt_population(xlsx_path, CFG)
    bench = pn.load_benchmark(bench_csv, CFG)
    # gamma has no benchmark rows in this variant → produce/workover no-data
    bench_no_gamma = [b for b in bench if b["field_id"] != "gamma"]
    entries = pn.compute_norms(rows, bench_no_gamma, CFG)
    chips = pn.chips_for_field(entries, "gamma", CFG)
    assert [c["stage"] for c in chips] == [
        "drill",
        "complete",
        "produce",
        "workover",
        "abandon",
    ]
    produce = next(c for c in chips if c["stage"] == "produce")
    assert produce["state"] == "no_data"
    drill = next(c for c in chips if c["stage"] == "drill")
    assert drill["state"] in ("ok", "low_n")
    assert drill["href"] == "norms/drill.html#gamma"


# 12 — abandon context share from status codes


def test_abandon_context_share_from_status_codes(tmp_path):
    p = tmp_path / "well_data.csv"
    p.write_text(
        "API_WELL_NUMBER,BOREHOLE_STAT_CD\n" "1,PA\n2,TA\n3,COM\n4,ST\n5,PA\n6,\n"
    )
    ctx = pn.compute_abandon_context(p, CFG)
    assert ctx["n"] == 5  # blank status excluded
    assert ctx["share_pct"] == pytest.approx(60.0)  # 3 of 5
    assert "vintage" in ctx["caveat"].lower()


@pytest.mark.parametrize(
    "field,other,delta",
    [([1, 0, 0, 0], [0] * 5, None), ([1] + [0] * 5, [1] + [0] * 6, 16.7)],
)
def test_intervention_delta(field, other, delta):
    rows = [
        {"field_id": fid, "interventions": v}
        for fid, vals in (("alpha", field), ("beta", other))
        for v in vals
    ]
    e = next(
        e
        for e in pn.compute_norms([], rows, CFG)
        if e.field_id == "alpha" and e.stage == "workover"
    )
    assert e.field.value == pytest.approx(sum(field) / len(field))
    assert e.play.metric.value == pytest.approx(sum(other) / len(other))
    assert e.delta_play_pct == delta


def test_drill_days_come_from_calendar_dates(xlsx_path):
    rows, exclusions = pn.load_lt_population(xlsx_path, CFG)
    assert [r["drill_days"] for r in rows[:6]] == [10, 20, 30, 40, 50, 60]
    assert rows[0]["drill_days_per_kft"] == pytest.approx(1.0)
    assert exclusions["drill_missing_dates"] == 0


@pytest.mark.parametrize(
    "spud",
    [
        None,
        "",
        "NaN",
        "2020-01-01",
        "13/01/2020",
        "02/30/2020",
        "1/1/2020",
        "01/01/2020 extra",
        "01/ 1/2020",
        " 1/01/2020",
        "01/01/ 020",
        "01/\t1/2020",
        "02/1\uff10/2008",
        "02/17/\uff12\uff10\uff10\uff18",
        "\u0660\u0661/\u0660\u0661/\u0662\u0660\u0662\u0660",
        True,
        43831,
        43831.0,
        float("nan"),
        np.int32(43831),
        np.float64("nan"),
        np.bool_(True),
        np.timedelta64(1, "D"),
        np.ma.masked,
        datetime(2020, 1, 1),
        date(2020, 1, 1),
        timedelta(days=1),
        1 + 2j,
    ],
)
def test_workbook_date_parser_refuses_non_mdy_values(spud):
    assert pn._mdy(spud) is None
    assert pn._mdy(" 02/29/2020 ") == date(2020, 2, 29)


@pytest.mark.parametrize(
    "spud", ["01/ 1/2020", "01/1\uff10/2020", "01/01/\uff12\uff10\uff12\uff10"]
)
def test_malformed_spud_excludes_duration_and_fails_reconciliation(xlsx_path, spud):
    # With TD on January 11, misreading the spud as January 10 would
    # shorten the span to one day but leave both count and median unchanged.
    clean, _ = pn.load_lt_population(xlsx_path, CFG)
    drill = [r["drill_days"] for r in clean if r["drill_days"] is not None]
    golden = dict(
        CFG,
        golden={
            "drill_population_n": len(drill),
            "drill_play_median_days": statistics.median(drill),
        },
    )
    pn.assert_golden(clean, golden)
    wb = openpyxl.load_workbook(xlsx_path)
    assert wb.active["C2"].value == "01/01/2020"
    wb.active["C2"] = spud
    wb.save(xlsx_path)
    rows, exclusions = pn.load_lt_population(xlsx_path, CFG)
    assert rows[0]["drill_days"] is None
    assert rows[0]["drill_days_per_kft"] is None
    assert [r["drill_days"] for r in rows[1:6]] == [20, 30, 40, 50, 60]
    assert exclusions["drill_missing_dates"] == 1
    with pytest.raises(pn.GoldenMismatchError, match="reconcile"):
        pn.assert_golden(rows, golden)


def test_missing_dates_and_missing_columns(xlsx_path):
    wb = openpyxl.load_workbook(xlsx_path)
    wb.active["C3"] = "NaN"
    wb.active["D4"] = None
    wb.save(xlsx_path)
    rows, exclusions = pn.load_lt_population(xlsx_path, CFG)
    assert [r["drill_days"] for r in rows[:3]] == [10, None, None]
    assert rows[1]["compl_days"] == 30
    assert exclusions["drill_missing_dates"] == 2
    wb = openpyxl.load_workbook(xlsx_path)
    wb.active.delete_cols(3)
    wb.save(xlsx_path)
    with pytest.raises(KeyError, match="WELL_SPUD_DATE"):
        pn.load_lt_population(xlsx_path, CFG)


def test_nonfinite_golden_fails():
    cfg = dict(CFG, golden={"drill_population_n": 3, "drill_play_median_days": 90})
    with pytest.raises(pn.GoldenMismatchError):
        pn.assert_golden([{"drill_days": v} for v in [10, float("nan"), 20]], cfg)


@pytest.mark.parametrize(
    "values, expected",
    [([90, 80, "NaN", 70], 80), ([80, 90, 100, 150], 90), ([80, 90, 100, -1], 90)],
)
def test_invalid_uptime_excluded(bench_csv, values, expected):
    bench_csv.write_text("field,uptime_pct\n" + "".join(f"Alpha,{x}\n" for x in values))
    rows = pn.load_benchmark(bench_csv, CFG)
    e = next(
        e
        for e in pn.compute_norms([], rows, CFG)
        if e.field_id == "alpha" and e.metric_id == "uptime_median"
    )
    assert (e.field.value, e.field.n, e.field_status) == (expected, 3, "low_n")


@pytest.mark.parametrize("api", ["NaN", "0", "12ab", "1234567890123", None])
def test_join_requires_verified_wells(api):
    rows = [{"field_id": "alpha", "api": pn.normalize_api(api)}] if api else []
    if api:
        assert pn.normalize_api(api) is None
        raw = [{"field_id": "alpha", "api": api}]
        assert pn.benchmark_consistency(raw, raw) == 0
    coverage = pn.benchmark_consistency(rows, rows)
    assert coverage == 0
    with pytest.raises(pn.JoinCoverageError):
        pn.assert_join_coverage(coverage, CFG)
