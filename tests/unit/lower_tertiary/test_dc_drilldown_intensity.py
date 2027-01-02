"""Synthetic integration cases; expected ratios are hand-calculated below."""

import csv
import importlib.util
import json
import re
import socket
import subprocess
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[3]


@pytest.fixture
def builder(monkeypatch, tmp_path):
    def denied(*args, **kwargs):
        raise AssertionError("Network access is forbidden in synthetic tests")

    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket, "create_connection", denied)
    spec = importlib.util.spec_from_file_location(
        "drilldown_intensity", REPO / "scripts/lower_tertiary/build_dc_drilldown.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "SLUG", {"synthetic-field": "synthetic-field"})
    monkeypatch.setattr(mod, "STATUS", {"synthetic-field": ("synthetic", "ok")})
    for name in ("SOURCE_CSV", "BENCHMARK_CSV", "VINTAGE_CSV"):
        path = tmp_path / f"{name}.csv"
        path.write_text("api12\n", encoding="utf-8")
        monkeypatch.setattr(mod, name, path)
    return mod


def write_bores(builder, *changes, labelled=True):
    """Synthetic units: days and feet; no measured well data."""
    base = {
        "API_WELL_NUMBER": "synthetic-00",
        "WELL_NAME": "synthetic",
        "LEASE_NAME": "synthetic-field",
        "SURF_LEASE_NUM": "synthetic-block",
        "WATER_DEPTH": "",
        "WELL_SPUD_DATE": "",
        "TOTAL_DEPTH_DATE": "",
        "DRILLING_DAYS": "40",
        "COMPLETION_DAYS": "900",
        "MAX_BH_TOTAL_MD": "20000",
        "MAX_WELL_BORE_TVD": "10000",
        "MAX_DRILL_FLUID_WGT": "",
    }
    if labelled:
        base.update(BASIS="synthetic-rule", PND_DAYS="", DAYS_STATUS="war_covered")
    rows = [
        dict(base, **({"API_WELL_NUMBER": f"synthetic-{i}"} | row))
        for i, row in enumerate(changes)
    ] or [base]
    with builder.SOURCE_CSV.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


@pytest.mark.parametrize("denominator,expected", [("md", 20), ("tvd", 40)])
def test_opt_in_bore_ratio_and_declared_denominator(builder, denominator, expected):
    """40 / 20000 * 10000 = 20 MD; 40 / 10000 * 10000 = 40 TVD."""
    write_bores(builder)
    legacy = builder.load_payload()
    payload = builder.load_payload(intensity_denominator=denominator)
    bore = payload["bores"][0]
    assert bore["days_per_10k_ft"] == expected
    assert bore["days_per_10k_md"] == 20
    assert bore["days_per_10k_tvd"] == 40
    assert bore["days_per_10k_ft_denominator"] == denominator
    assert bore["basis"] == "synthetic-rule"
    for key, value in legacy["bores"][0].items():
        assert bore[key] == value
    assert "days_per_10k_ft" not in legacy["bores"][0]
    json.dumps(payload, allow_nan=False)


@pytest.mark.parametrize("raw", ["", "-1"])
def test_missing_or_invalid_drilling_is_not_zero(builder, raw):
    """An absent/invalid numerator has no defined ratio, for either depth."""
    write_bores(builder, {"DRILLING_DAYS": raw})
    payload = builder.load_payload(intensity_denominator="md")
    for surface in ("bores", "fields", "blocks"):
        row = payload[surface][0]
        assert row["days_per_10k_ft"] is None
        assert row["days_per_10k_tvd"] is None
        assert row["included_bores_md"] == 0
        assert row["excluded_bores_md"] == 1


def test_zero_and_fractional_days_are_preserved(builder):
    """0 / 20000 * 10000 = 0; 0.5 / 20000 * 10000 = 0.25."""
    write_bores(builder, {"DRILLING_DAYS": "0"}, {"DRILLING_DAYS": "0.5"})
    bores = builder.load_payload(intensity_denominator="md")["bores"]
    assert [b["days_per_10k_ft"] for b in bores] == [0, 0.25]


@pytest.mark.parametrize("depth", ["", "0", "-1"])
def test_depth_coverage_is_independent(builder, depth):
    """MD undefined; 40 / 10000 * 10000 = 40 TVD still defined."""
    write_bores(builder, {"MAX_BH_TOTAL_MD": depth})
    payload = builder.load_payload(intensity_denominator="md")
    for surface in ("bores", "fields", "blocks"):
        row = payload[surface][0]
        assert row["days_per_10k_ft"] is None
        assert row["days_per_10k_tvd"] == 40
        assert row["excluded_bores_md"] == 1
        assert row["excluded_bores_tvd"] == 0


def test_rollups_use_matched_pairs_and_depth_weighting(builder):
    """MD: (10+90)/(10000+30000)*10000=25, not (10+30)/2=20.

    TVD: (10+90+40)/(10000+10000+10000)*10000=140/3.
    The third bore lacks MD; its days must also be excluded from MD totals.
    """
    write_bores(
        builder,
        {
            "API_WELL_NUMBER": "synthetic-00",
            "DRILLING_DAYS": "10",
            "MAX_BH_TOTAL_MD": "10000",
        },
        {
            "API_WELL_NUMBER": "synthetic-01",
            "DRILLING_DAYS": "90",
            "MAX_BH_TOTAL_MD": "30000",
        },
        {"API_WELL_NUMBER": "synthetic-02", "MAX_BH_TOTAL_MD": ""},
    )
    payload = builder.load_payload(intensity_denominator="md")
    for surface in ("fields", "blocks"):
        row = payload[surface][0]
        assert row["days_per_10k_ft"] == 25
        assert row["total_drilling_days_md"] == 100
        assert row["total_depth_ft_md"] == 40000
        assert row["excluded_bores_md"] == 1
        assert row["excluded_bores_tvd"] == 0
        assert row["days_per_10k_tvd"] == pytest.approx(140 / 3)
        assert row["intensity_status"] == "computed_partial"


def test_unlabelled_source_refuses_ratios(builder):
    """Days/depth alone cannot establish a measurement basis."""
    write_bores(builder, labelled=False)
    payload = builder.load_payload(intensity_denominator="md")
    for surface in ("bores", "fields", "blocks"):
        row = payload[surface][0]
        assert row["days_per_10k_ft"] is None
        assert row["intensity_status"] == "missing_basis"


def test_conflicting_basis_refuses_group_even_on_excluded_bore(builder):
    """An invalid depth must not hide conflicting provenance."""
    write_bores(builder, {}, {"BASIS": "another-rule", "MAX_BH_TOTAL_MD": ""})
    payload = builder.load_payload(intensity_denominator="md")
    for surface in ("fields", "blocks"):
        assert payload[surface][0]["days_per_10k_ft"] is None
        assert payload[surface][0]["intensity_status"] == "mixed_basis"


def test_completion_does_not_affect_intensity(builder):
    """40 / 20000 * 10000 = 20 regardless of completion duration."""
    write_bores(builder, {"COMPLETION_DAYS": "0"})
    before = builder.load_payload(intensity_denominator="md")
    write_bores(builder, {"COMPLETION_DAYS": "900"})
    after = builder.load_payload(intensity_denominator="md")
    for surface in ("bores", "fields", "blocks"):
        for key, value in before[surface][0].items():
            if "10k" in key or key.startswith("total_"):
                assert after[surface][0][key] == value


def test_invalid_denominator_is_rejected(builder):
    with pytest.raises(ValueError, match="denominator"):
        builder.load_payload(intensity_denominator="unknown")


def test_duplicate_bore_ids_are_refused(builder):
    """Bore sums require distinct members; duplicated identifiers cannot be counted."""
    write_bores(
        builder,
        {"API_WELL_NUMBER": "duplicate"},
        {"API_WELL_NUMBER": "duplicate"},
    )
    with pytest.raises(ValueError, match="unique bore"):
        builder.load_payload(intensity_denominator="md")


def test_rollup_groups_and_sorted_bores_keep_their_own_ratios(builder):
    """First input: 90/30000*10000=30; second: 10/10000*10000=10.

    Sorting the fields reverses the source order; neither bore may inherit
    its neighbour's ratio. Each field/block has only its own bore's ratio.
    """
    builder.SLUG["another-field"] = "another-field"
    builder.STATUS["another-field"] = ("synthetic", "ok")
    write_bores(
        builder,
        {"DRILLING_DAYS": "90", "MAX_BH_TOTAL_MD": "30000"},
        {
            "LEASE_NAME": "another-field",
            "SURF_LEASE_NUM": "another-block",
            "DRILLING_DAYS": "10",
            "MAX_BH_TOTAL_MD": "10000",
        },
    )
    payload = builder.load_payload(intensity_denominator="md")
    assert [b["days_per_10k_ft"] for b in payload["bores"]] == [10, 30]
    for surface in ("fields", "blocks"):
        assert [g["days_per_10k_ft"] for g in payload[surface]] == [10, 30]


def test_optional_html_contains_null_safe_ratios_and_metadata(builder):
    """40 / 20000 * 10000 = 20; absent days render a gap, not zero."""
    write_bores(builder, {}, {"DRILLING_DAYS": ""})
    payload = builder.load_payload(intensity_denominator="md")
    html = builder.build_html(payload)
    assert "Days/10K (MD)" in html
    assert "Days/10K (TVD)" in html
    assert "synthetic-rule" in html
    assert "computed_partial" in html
    assert "no_valid_pairs" in html
    assert "Included / excluded (MD)" in html
    assert "20.0" in html
    assert "—" in html
    raw = re.search(r"<script>const DATA=(\{.*\});\nconst \$=", html, re.DOTALL).group(
        1
    )
    assert json.loads(raw.replace("<\\/", "</"))["bores"][1]["days_per_10k_ft"] is None
    assert "Normalized drilling intensity" not in builder.build_html(
        builder.load_payload()
    )


def test_cli_opt_in_writes_only_selected_output(builder, monkeypatch, tmp_path):
    """CLI requires an explicit MD/TVD choice and an output destination."""
    write_bores(builder)
    output = tmp_path / "intensity.html"
    monkeypatch.setattr(builder, "OUT_HTML", tmp_path / "default.html")
    builder.main(["--intensity-denominator", "tvd", "--output", str(output)])
    assert "Days/10K (TVD)" in output.read_text(encoding="utf-8")
    assert not builder.OUT_HTML.exists()


def test_cli_intensity_requires_separate_output(builder):
    with pytest.raises(SystemExit) as exc:
        builder.main(["--intensity-denominator", "md"])
    assert exc.value.code != 0


def test_cli_preview_cannot_overwrite_default_page(builder, monkeypatch, tmp_path):
    output = tmp_path / "published.html"
    monkeypatch.setattr(builder, "OUT_HTML", output)
    with pytest.raises(SystemExit) as exc:
        builder.main(["--intensity-denominator", "md", "--output", str(output)])
    assert exc.value.code != 0
    assert not output.exists()


def test_html_escapes_supplied_basis(builder):
    """User-supplied basis is text, including a closing script-tag sequence."""
    write_bores(builder, {"BASIS": "synthetic</script><b>"})
    payload = builder.load_payload(intensity_denominator="md")
    table = builder.intensity_html(payload)
    assert "synthetic&lt;/script&gt;&lt;b&gt;" in table
    html = builder.build_html(payload)
    assert html.count("</script>") == 1


@pytest.mark.parametrize(
    "depth,group,first,last",
    [("md", "25.0", "10.0", "30.0"), ("tvd", "50.0", "10.0", "90.0")],
)
def test_days_per_10k_in_interactive_views(builder, depth, group, first, last):
    """100 days over 40000 ft MD or 20000 ft TVD, excluding the missing bore."""
    write_bores(
        builder,
        {"DRILLING_DAYS": np.int32(10), "MAX_BH_TOTAL_MD": "10000"},
        {"DRILLING_DAYS": ""},
        {"DRILLING_DAYS": "90", "MAX_BH_TOTAL_MD": "30000"},
    )
    page = builder.build_html(builder.load_payload(intensity_denominator=depth))
    script = page.split("<script>", 1)[1].split("</script>", 1)[0]
    harness = """
const nodes = {};
const document = {querySelector: s => nodes[s] ??= {addEventListener(){}},
  querySelectorAll: () => [], addEventListener(){}};
const window = {addEventListener(){}}, location = {hash:'#/'};
"""
    routes = """
const views = [$('#index').innerHTML];
axis='block'; renderIndex(); views.push($('#index').innerHTML);
for (const kind of ['field','block']) {
  renderNode(kind,'synthetic-'+kind); views.push($('#detail').innerHTML);
}
for (const b of DATA.bores) { renderBore(b.api); views.push($('#detail').innerHTML); }
console.log(JSON.stringify(views));
"""
    result = subprocess.run(
        ["node", "-"],
        input=harness + script + routes,
        text=True,
        capture_output=True,
        check=True,
        timeout=10,
    )
    views = json.loads(result.stdout)
    label = f"Days/10K ({depth.upper()})"
    for view in views[:4]:
        assert f"{label} {group}" in view
        assert "2 of 3 bores" in view
    for view in views[2:4]:
        assert f'<th class="num">{label}</th>' in view
        rows = re.findall(r'<tr tabindex="0".*?</tr>', view, re.S)
        assert len(rows) == 3
        for row, value in zip(rows, [first, "—", last]):
            assert f'<td class="num">{value}</td>' in row
    for view, value in zip(views[4:], [first, "—", last]):
        assert f"{label} {value}" in view
    assert "no valid pairs" in views[5]


def test_unlabelled_preview_renders_without_inventing_provenance(builder):
    write_bores(builder, labelled=False)
    page = builder.build_html(builder.load_payload(intensity_denominator="md"))
    assert "missing_basis" in page
    assert "Basis: unqualified" in page
    assert "Recorded provenance" not in page


@pytest.mark.parametrize(
    "column", ["DRILLING_DAYS", "MAX_BH_TOTAL_MD", "MAX_WELL_BORE_TVD"]
)
@pytest.mark.parametrize(
    "raw", ["NaN", "inf", None], ids=["nan", "inf", "absent-column"]
)
def test_preview_missing_measurement(builder, column, raw):
    """40 days over 20000 ft MD or 10000 ft TVD, only where both inputs exist."""
    write_bores(builder, {column: raw})
    if raw is None:
        with builder.SOURCE_CSV.open() as stream:
            row = next(csv.DictReader(stream))
        row.pop(column)
        with builder.SOURCE_CSV.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=row)
            writer.writeheader()
            writer.writerow(row)
    payload = builder.load_payload(intensity_denominator="md")
    json.dumps(payload, allow_nan=False)
    for surface in ("bores", "fields", "blocks"):
        record = payload[surface][0]
        assert record["days_per_10k_ft"] == (
            20 if column == "MAX_WELL_BORE_TVD" else None
        )
        assert record["days_per_10k_tvd"] == (
            40 if column == "MAX_BH_TOTAL_MD" else None
        )


def test_preview_display_matches_table_rounding_and_measured_zero(builder):
    """At 20000 ft MD, half a drilling day gives 0.25, displayed as 0.2."""
    write_bores(builder, {"DRILLING_DAYS": "0"}, {"DRILLING_DAYS": "0.5"})
    payload = builder.load_payload(intensity_denominator="md")
    assert [b["days_per_10k_display"] for b in payload["bores"]] == ["0.0", "0.2"]
    assert "<td>0.2</td>" in builder.intensity_html(payload)


def test_preview_requires_scalar_denominator(builder):
    write_bores(builder)
    for bad in (
        np.array("md"),
        np.ma.masked,
        np.bool_(True),
        False,
        np.int32(1),
        np.nan,
        np.timedelta64(1, "D"),
        np.datetime64("2026-01-01"),
        1j,
        "md ",
    ):
        with pytest.raises(ValueError, match="denominator"):
            builder.load_payload(intensity_denominator=bad)


def _views(builder, payload):
    """Render index, field, block and every bore view in Node."""
    script = (
        builder.build_html(payload).split("<script>", 1)[1].split("</script>", 1)[0]
    )
    harness = """
const nodes = {};
const document = {querySelector: s => nodes[s] ??= {addEventListener(){}},
  querySelectorAll: () => [], addEventListener(){}};
const window = {addEventListener(){}}, location = {hash:'#/'};
"""
    routes = """
const views = [$('#index').innerHTML];
for (const kind of ['field','block']) {
  renderNode(kind,'synthetic-'+kind); views.push($('#detail').innerHTML);
}
for (const b of DATA.bores) { renderBore(b.api); views.push($('#detail').innerHTML); }
console.log(JSON.stringify(views));
"""
    result = subprocess.run(
        ["node", "-"],
        input=harness + script + routes,
        text=True,
        capture_output=True,
        check=True,
        timeout=10,
    )
    return json.loads(result.stdout)


@pytest.mark.parametrize(
    "raw", ["NaN", "inf", "", "-1", None], ids=["nan", "inf", "blank", "neg", "absent"]
)
def test_unknown_drilling_days_are_a_gap_not_zero(builder, raw):
    """Known bore: 40 drilling + 12 completion = 52 D&C days.

    Unknown bore: drilling and D&C render as gaps; 12 completion days stay.
    Groups and page: 40 known drilling days, qualified as 1 of 2 bores unknown;
    D&C 40 + 12 + 12 = 64 known days.
    """
    write_bores(
        builder,
        {"COMPLETION_DAYS": "12"},
        {"DRILLING_DAYS": "NaN" if raw is None else raw, "COMPLETION_DAYS": "12"},
    )
    if raw is None:
        with builder.SOURCE_CSV.open() as stream:
            rows = list(csv.DictReader(stream))
        for row in rows:
            row.pop("DRILLING_DAYS")
        with builder.SOURCE_CSV.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)
    payload = builder.load_payload(intensity_denominator="md")
    json.dumps(payload, allow_nan=False)
    unknown = 2 if raw is None else 1
    drills = [b["drill"] for b in payload["bores"]]
    assert drills == ([None, None] if raw is None else [40, None])
    for surface in ("fields", "blocks"):
        group = payload[surface][0]
        assert group["drill"] == (0 if raw is None else 40)
        assert group["drill_unknown"] == unknown
        assert group["compl"] == 24
    page = builder.build_html(payload)
    assert f"({unknown} of 2 bores unknown; totals use known days only)" in page
    views = _views(builder, payload)
    for view in views[:3]:
        assert f"(known only; {unknown} of 2 bores unknown)" in view
    gap_bore = views[-1]
    assert "source days</dt><dd>—</dd>" in gap_bore
    assert "completion-category source days</dt><dd>12</dd>" in gap_bore
    assert "D&amp;C source days</dt><dd>—</dd>" in gap_bore
    rows = re.findall(r'<tr tabindex="0".*?</tr>', views[1], re.S)
    assert (
        '<td class="num">—</td><td class="num">12</td><td class="num">—</td>' in rows[1]
    )
    if raw is not None:
        assert "source days</dt><dd>52</dd>" in views[-2]


@pytest.mark.parametrize(
    "drill,bore_dc,total_dc",
    [(10.5, 22.5, 34.5), (0.5, 12.5, 24.5), (0.0001, 12.0001, 24.0001)],
)
def test_fractional_drilling_days_with_a_gap(builder, drill, bore_dc, total_dc):
    """Each bore contributes 12 completion days. Only the first has known drilling."""
    write_bores(
        builder,
        {"DRILLING_DAYS": drill, "COMPLETION_DAYS": "12"},
        {"DRILLING_DAYS": "NaN", "COMPLETION_DAYS": "12"},
    )
    payload = builder.load_payload(intensity_denominator="md")
    assert [b["drill"] for b in payload["bores"]] == [drill, None]
    for surface in ("fields", "blocks"):
        group = payload[surface][0]
        assert group["drill"] == group["total_drilling_days_md"] == drill
        assert group["drill_unknown"] == 1
    page = builder.build_html(payload)
    assert f'D&amp;C source days</div><div class="v">{total_dc}</div>' in page
    assert f"drilling-category source days: {drill} ·" in page
    assert "1 of 2 bores unknown" in page
    index, field, block, known, unknown = _views(builder, payload)
    assert f"drilling-category source days<b>{drill} <small>" in index
    for view in (field, block):
        assert f"drilling-category source days</dt><dd>{drill} <small>" in view
        assert f"D&amp;C source days</dt><dd>{total_dc} <small>" in view
        assert (
            f'<td class="num">{drill}</td><td class="num">12</td>'
            f'<td class="num">{bore_dc}</td>' in view
        )
    assert f"drilling-category source days</dt><dd>{drill}</dd>" in known
    assert f"D&amp;C source days</dt><dd>{bore_dc}</dd>" in known
    assert "D&amp;C source days</dt><dd>—</dd>" in unknown


def test_preview_adds_fractions_even_without_matched_depth(builder):
    """0.5 + 1.75 = 2.25 drilling days, plus 24 completion days gives 26.25."""
    write_bores(
        builder,
        {"DRILLING_DAYS": "0.5", "COMPLETION_DAYS": np.int32(12)},
        {"DRILLING_DAYS": "1.75", "COMPLETION_DAYS": "12", "MAX_WELL_BORE_TVD": ""},
    )
    legacy = builder.load_payload()
    assert [b["drill"] for b in legacy["bores"]] == [0, 1]
    payload = builder.load_payload(intensity_denominator="tvd")
    for surface in ("fields", "blocks"):
        group = payload[surface][0]
        assert group["drill"] == 2.25
        assert group["total_drilling_days_tvd"] == 0.5
        assert group["drill_unknown"] == 0
    page = builder.build_html(payload)
    assert 'D&amp;C source days</div><div class="v">26.25</div>' in page


def test_preview_sums_decimal_days_without_binary_roundoff(builder):
    """A tenth and two tenths of a day add to three tenths on every surface."""
    write_bores(
        builder,
        {"DRILLING_DAYS": "0.1", "COMPLETION_DAYS": "0"},
        {"DRILLING_DAYS": "0.2", "COMPLETION_DAYS": "0"},
        labelled=False,
    )
    payload = builder.load_payload(intensity_denominator="md")
    for surface in ("fields", "blocks"):
        assert payload[surface][0]["drill"] == 0.3
    page = builder.build_html(payload)
    assert 'D&amp;C source days</div><div class="v">0.3</div>' in page
    for view in _views(builder, payload)[1:3]:
        assert "D&amp;C source days</dt><dd>0.3</dd>" in view


@pytest.mark.parametrize("surface", ["bores", "fields", "blocks"])
def test_preview_refuses_invalid_drilling_values_before_rendering(builder, surface):
    write_bores(builder)
    payload = builder.load_payload(intensity_denominator="md")
    for invalid in (
        np.nan,
        -0.5,
        True,
        np.bool_(False),
        np.ma.masked,
        np.timedelta64(1, "ns"),
        np.datetime64("2026-01-01"),
        1j,
        "bad",
    ):
        payload[surface][0]["drill"] = invalid
        with pytest.raises(ValueError, match="drilling days"):
            builder.build_html(payload)


def test_measured_zero_drilling_days_stay_zero(builder):
    """0 drilling + 12 completion = 12 D&C days; no gap qualifier."""
    write_bores(builder, {"DRILLING_DAYS": "0", "COMPLETION_DAYS": "12"})
    payload = builder.load_payload(intensity_denominator="md")
    assert payload["bores"][0]["drill"] == 0
    assert payload["fields"][0]["drill_unknown"] == 0
    assert "totals use known days only" not in builder.build_html(payload)
    views = _views(builder, payload)
    assert not any("bores unknown" in view for view in views)
    bore = views[-1]
    assert "drilling-category source days</dt><dd>0</dd>" in bore
    assert "D&amp;C source days</dt><dd>12</dd>" in bore


@pytest.mark.parametrize("raw", ["abc", "True", "1j", "2026-01-01", "1 day"])
def test_malformed_drilling_text_is_refused(builder, raw):
    write_bores(builder, {"DRILLING_DAYS": raw})
    with pytest.raises(ValueError):
        builder.load_payload(intensity_denominator="md")


def test_legacy_payload_has_no_gap_fields(builder):
    write_bores(builder)
    payload = builder.load_payload()
    assert "drill_unknown" not in payload["fields"][0]
    page = builder.build_html(payload)
    assert "@@" not in page and "gap(" not in page and "days(" not in page
