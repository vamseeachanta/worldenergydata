"""Independent arithmetic examples for the decline-EUR audit (#973).

All quantities below are synthetic MMbbl oil, not field estimates or acceptance
limits. Hand calculation: wells of 12, 8 and 5 total 25; excluding flagged 8
and missing-quality 5 leaves 12, so excluded volume is 13. A comparable
reference of 10 gives raw/reference = 2.5 and filtered/reference = 1.2.
No empirical fit threshold or oil-equivalent conversion is assumed.
"""

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location(
    "audit_field_eur", ROOT / "scripts/lower_tertiary/audit_field_eur.py"
)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def row(api="well_a", eur="12", flag="", field="Example"):
    return {"api12": api, "field": field, "eur_mmbbl": eur, "decline_flag": flag}


def reference(**changes):
    result = {
        "eur_mmbbl": 10,
        "unit": "MMbbl_oil",
        "quantity": "recoverable",
        "scope": "full_field",
        "value_kind": "estimate",
        "source": "Synthetic hand calculation in test_eur_audit.py",
    }
    result.update(changes)
    return result


def test_filter_before_sum_and_preserve_raw_diagnostic():
    rows = [row(), row("well_b", "8", "low_fit_quality"), row("well_c", "5", None)]
    result = audit.audit_rows(rows, {"example": reference()})["example"]
    assert result["raw_decline_eur_mmbbl"] == 25
    assert result["filtered_decline_eur_mmbbl"] == 12
    assert result["excluded_decline_eur_mmbbl"] == 13
    assert result["included_wells"] == 1
    assert result["excluded_wells"] == 2
    assert result["exclusion_counts"] == {"decline_flag": 1, "missing_quality": 1}
    assert result["raw_to_reference_ratio"] == 2.5
    assert result["filtered_to_reference_ratio"] == 1.2
    assert result["trust_verdict"] == "NOT_EVALUATED"
    assert result["full_cycle_eligible"] is False
    assert "acceptance_criterion_not_supplied" in result["reasons"]
    assert "incomplete_reliable_coverage" in result["reasons"]


@pytest.mark.parametrize(
    "flag",
    ["insufficient_history", "low_fit_quality", "fit_failed: ValueError", "unknown"],
)
def test_every_nonempty_flag_is_excluded(flag):
    """One flagged synthetic well: raw = 12, reliable sum has no observation."""
    result = audit.audit_rows([row(flag=flag)], {})["example"]
    assert result["raw_decline_eur_mmbbl"] == 12
    assert result["filtered_decline_eur_mmbbl"] is None
    assert result["included_wells"] == 0
    assert result["excluded_wells"] == 1


@pytest.mark.parametrize("value", ["", None, "nan", "inf", "-inf", "-1", "bad", True])
def test_invalid_volume_does_not_become_zero_or_poison_sum(value):
    """Only the valid synthetic well contributes 12; the other is unknown."""
    result = audit.audit_rows([row(), row("well_b", value)], {})["example"]
    assert result["raw_decline_eur_mmbbl"] == 12
    assert result["filtered_decline_eur_mmbbl"] == 12
    assert result["unknown_eur_wells"] == 1
    assert result["excluded_wells"] == 1
    assert "incomplete_reliable_coverage" in result["reasons"]
    json.dumps(result, allow_nan=False)


def test_zero_is_a_known_volume():
    """Synthetic zero is valid, distinct from no valid observations."""
    result = audit.audit_rows([row(eur="0")], {})["example"]
    assert result["raw_decline_eur_mmbbl"] == 0
    assert result["filtered_decline_eur_mmbbl"] == 0
    assert result["unknown_eur_wells"] == 0


@pytest.mark.parametrize(
    "changes, reason",
    [
        ({"unit": "MMboe"}, "reference_unit_not_oil"),
        ({"unit": None}, "reference_unit_not_oil"),
        ({"quantity": "in_place"}, "reference_not_recoverable"),
        ({"scope": "phase_one"}, "reference_scope_not_full_field"),
        ({"value_kind": "lower_bound"}, "reference_not_point_estimate"),
        ({"source": ""}, "reference_source_missing"),
        ({"status": "pending"}, "reference_pending"),
        ({"eur_mmbbl": None}, "reference_value_invalid"),
        ({"eur_mmbbl": 0}, "reference_value_invalid"),
        ({"eur_mmbbl": float("nan")}, "reference_value_invalid"),
    ],
)
def test_incomparable_reference_never_produces_ratio(changes, reason):
    result = audit.audit_rows([row()], {"example": reference(**changes)})["example"]
    assert result["raw_to_reference_ratio"] is None
    assert result["filtered_to_reference_ratio"] is None
    assert reason in result["reasons"]
    assert result["trust_verdict"] == "NOT_EVALUATED"
    assert result["full_cycle_eligible"] is False
    json.dumps(result, allow_nan=False)


def test_missing_flag_column_is_not_a_quality_pass():
    item = row()
    del item["decline_flag"]
    result = audit.audit_rows([item], {})["example"]
    assert result["filtered_decline_eur_mmbbl"] is None
    assert result["exclusion_counts"] == {"missing_quality": 1}


@pytest.mark.parametrize("field", ["Example", "Other"])
def test_duplicate_well_cannot_be_counted_twice(field):
    with pytest.raises(ValueError, match="duplicate well"):
        audit.audit_rows([row(), row(field=field)], {})


@pytest.mark.parametrize("key", ["api12", "field"])
def test_missing_identity_is_rejected(key):
    item = row()
    del item[key]
    with pytest.raises(ValueError, match="identity"):
        audit.audit_rows([item], {})


def test_order_independent_and_no_input_mutation():
    rows = [row(), row("well_b", "8", field="Other")]
    refs = {"example": reference()}
    before = json.dumps([rows, refs], sort_keys=True)
    assert audit.audit_rows(rows, refs) == audit.audit_rows(reversed(rows), refs)
    assert json.dumps([rows, refs], sort_keys=True) == before


def test_reference_without_benchmark_is_explicit():
    result = audit.audit_rows([], {"example": reference()})["example"]
    assert "no_benchmark_wells" in result["reasons"]
    assert result["raw_decline_eur_mmbbl"] is None
    assert result["filtered_decline_eur_mmbbl"] is None
    assert result["full_cycle_eligible"] is False


def test_cli_writes_deterministic_report_without_changing_inputs(tmp_path):
    """Hand example: raw 12 + 8 = 20; flagged 8 excluded; reliable sum 12."""
    bench = tmp_path / "benchmark.csv"
    with bench.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=row().keys())
        writer.writeheader()
        writer.writerows([row(), row("well_b", "8", "insufficient_history")])
    reserves = tmp_path / "reserves.yml"
    # JSON is a YAML subset; no external reserves values are introduced.
    reserves.write_text(json.dumps({"fields": {"example": reference()}}))
    out = tmp_path / "audit.json"
    before = (bench.read_bytes(), reserves.read_bytes())
    args = [
        "--benchmark",
        str(bench),
        "--reserves",
        str(reserves),
        "--output",
        str(out),
    ]
    assert audit.main(args) == 0
    first = out.read_bytes()
    assert audit.main(args) == 0
    assert out.read_bytes() == first
    assert (bench.read_bytes(), reserves.read_bytes()) == before
    result = json.loads(first)["fields"]["example"]
    assert result["raw_decline_eur_mmbbl"] == 20
    assert result["filtered_decline_eur_mmbbl"] == 12


@pytest.mark.parametrize("input_name", ["benchmark", "reserves"])
def test_cli_refuses_to_overwrite_inputs(tmp_path, input_name):
    bench = tmp_path / "benchmark.csv"
    bench.write_text("api12,field,eur_mmbbl,decline_flag\nwell_a,Example,12,\n")
    reserves = tmp_path / "reserves.yml"
    reserves.write_text("fields: {}\n")
    paths = {"benchmark": bench, "reserves": reserves}
    before = {key: path.read_bytes() for key, path in paths.items()}
    with pytest.raises(ValueError, match="output.*input"):
        audit.main(
            [
                "--benchmark",
                str(bench),
                "--reserves",
                str(reserves),
                "--output",
                str(paths[input_name]),
            ]
        )
    assert {key: path.read_bytes() for key, path in paths.items()} == before


@pytest.mark.parametrize("link_kind", ["symlink", "hardlink"])
def test_cli_refuses_output_alias_of_input(tmp_path, link_kind):
    bench = tmp_path / "benchmark.csv"
    bench.write_text("api12,field,eur_mmbbl,decline_flag\nwell_a,Example,12,\n")
    reserves = tmp_path / "reserves.yml"
    reserves.write_text("fields: {}\n")
    out = tmp_path / "alias.json"
    if link_kind == "symlink":
        out.symlink_to(bench)
    else:
        out.hardlink_to(bench)
    before = bench.read_bytes()
    with pytest.raises(ValueError, match="output.*input"):
        audit.main(
            [
                "--benchmark",
                str(bench),
                "--reserves",
                str(reserves),
                "--output",
                str(out),
            ]
        )
    assert bench.read_bytes() == before


def test_overflow_is_reported_before_any_result_is_written():
    """Two largest representable finite volumes cannot form a finite sum."""
    import sys

    with pytest.raises(ValueError, match="volume overflow"):
        audit.audit_rows(
            [row(eur=sys.float_info.max), row("well_b", sys.float_info.max)], {}
        )


def test_display_rounding_does_not_feed_ratio_calculation():
    """Hand calculation: 12.37 / 9.9 < 1.25 -> 1.2, while volume -> 12.4.

    Dividing the rounded volume gives 12.4 / 9.9 > 1.25, rounding to 1.3;
    therefore this example distinguishes arithmetic from presentation.
    """
    result = audit.audit_rows(
        [row(eur="12.37")], {"example": reference(eur_mmbbl=9.9)}
    )["example"]
    assert result["raw_decline_eur_mmbbl"] == 12.4
    assert result["filtered_decline_eur_mmbbl"] == 12.4
    assert result["raw_to_reference_ratio"] == 1.2


def test_all_unknown_volumes_stay_unknown():
    """No valid observation is different from a synthetic observed zero."""
    result = audit.audit_rows([row(eur="")], {})["example"]
    assert result["raw_decline_eur_mmbbl"] is None
    assert result["filtered_decline_eur_mmbbl"] is None
    assert result["excluded_decline_eur_mmbbl"] is None
    assert result["unknown_eur_wells"] == 1
    assert result["exclusion_counts"] == {"invalid_eur": 1}


def test_ratio_overflow_is_unknown_and_json_remains_finite():
    """The largest finite float divided by the smallest normal float overflows.

    These are representation bounds from sys.float_info, not reserve inputs
    or empirical thresholds; an unrepresentable ratio is never emitted as inf.
    """
    import sys

    result = audit.audit_rows(
        [row(eur=sys.float_info.max)],
        {"example": reference(eur_mmbbl=sys.float_info.min)},
    )["example"]
    assert result["raw_to_reference_ratio"] is None
    assert result["filtered_to_reference_ratio"] is None
    assert "ratio_overflow" in result["reasons"]
    json.dumps(result, allow_nan=False)


def test_committed_field_report_matches_committed_inputs(tmp_path):
    """The committed #973 report is regenerated from the committed inputs."""
    committed = ROOT / "reports/lower_tertiary/lt_field_eur_audit.json"
    output = tmp_path / "audit.json"
    assert (
        audit.main(
            [
                "--benchmark",
                str(
                    ROOT
                    / "reports/lower_tertiary/lt_well_benchmark_lower_tertiary_2010_latest.csv"
                ),
                "--reserves",
                str(ROOT / "config/lt_field_reserves.yml"),
                "--output",
                str(output),
            ]
        )
        == 0
    )
    assert committed.read_text(encoding="utf-8") == output.read_text(encoding="utf-8")
    fields = json.loads(committed.read_text(encoding="utf-8"))["fields"]
    # Hand check from the CSV: Anchor wells 572.635 + 425.85 = 998.485 MMbbl;
    # the third well has no EUR, so it stays unknown rather than zero.
    assert fields["anchor"]["raw_decline_eur_mmbbl"] == round(572.635 + 425.85, 1)
    assert fields["anchor"]["unknown_eur_wells"] == 1
    assert fields["anchor"]["filtered_decline_eur_mmbbl"] is None
    assert all(f["trust_verdict"] == "NOT_EVALUATED" for f in fields.values())
    assert not any(f["full_cycle_eligible"] for f in fields.values())


# Each public reference figure is pinned to the page that states it, read for
# the #2716 follow-up (retrieved 2026-12-25). The quoted text is from that page.
REVIEWED_SOURCES = {
    # Shell FID release, 8 May 2013: "more than 250 million boe of recoverable
    # resources" and "over 2 billion boe of oil in place". The 2016 first-oil
    # release cited before has neither figure.
    "stones": "https://www.prnewswire.com/news-releases/"
    "shell-moves-forward-on-new-gulf-of-mexico-development-at-stones-206577141.html",
    # NSAI letter of 27 Feb 2024: gross 2P oil 152,102.2 + 180,537.4
    # = 332,639.6 MBBL, page 1, first table (archived copy read 2026-12-26).
    # The original navitaspet.com address returns 404.
    "shenandoah": "https://web.archive.org/web/20260114162730/"
    "https://navitaspet.com/wp-content/uploads/2024/02/NSAI-Shenandoah-2023.pdf",
    # Statoil sanction release, 8 May 2013: "nearly six billion barrels of
    # resource in place". The 2016 ExxonMobil start-up release has no volume.
    "julia": "https://www.prnewswire.com/news-releases/"
    "statoil-sanctions-the-julia-field-development-in-the-gulf-of-mexico-206504111.html",
    # Chevron 2016 factsheet: "in excess of 500 million oil-equivalent
    # barrels". The live asset page cited before says "up to 500 million".
    "jack_st_malo": "https://web.archive.org/web/20250504082929/"
    "https://www.chevron.com/-/media/chevron/projects/documents/Jack-St-Malo-Factsheet-2016.pdf",
}


@pytest.mark.parametrize("field", sorted(REVIEWED_SOURCES))
def test_committed_report_cites_the_page_that_states_the_figure(field):
    """A public reference figure must cite a page that contains it."""
    committed = ROOT / "reports/lower_tertiary/lt_field_eur_audit.json"
    fields = json.loads(committed.read_text(encoding="utf-8"))["fields"]
    assert fields[field]["reference_source"] == REVIEWED_SOURCES[field]


def test_shenandoah_letter_figures_are_confirmed_and_add_up():
    """The NSAI figures in public text were read in the archived letter.

    Hand check (MBBL): 152,102.2 + 180,537.4 = 332,639.6, so 2P is
    332.6396 MMbbl; eur_mmbbl 332 is that value truncated, not rounded.
    """
    import re
    from decimal import Decimal

    import yaml

    shen = yaml.safe_load(
        (ROOT / "config/lt_field_reserves.yml").read_text(encoding="utf-8")
    )["fields"]["shenandoah"]
    check = shen["source_check"]
    assert check["status"] == "confirmed"
    assert check["where"].startswith("page 1 of 19, first table")
    assert "February 27, 2024" in check["letter"]
    assert "December 31, 2023" in check["letter"]
    assert re.fullmatch(r"[0-9a-f]{64}", check["pdf_sha256"])
    parts = dict(
        (name.strip(), Decimal(value.replace(",", "")))
        for name, value in (
            re.fullmatch(r"(.+?) ([\d,]+\.\d)", item.strip()).groups()
            for item in check["figures"].split(";")
        )
    )
    assert parts == {
        "Proved Undeveloped": Decimal("152102.2"),
        "Probable": Decimal("180537.4"),
        "Proved + Probable (2P)": Decimal("332639.6"),
    }
    assert (
        parts["Proved Undeveloped"] + parts["Probable"]
        == parts["Proved + Probable (2P)"]
    )
    assert int(parts["Proved + Probable (2P)"] / 1000) == shen["eur_mmbbl"] == 332


# Evidence assertions per curated reference, read from each source page
# (retrieved 2026-12-25). Only Shenandoah is a like-for-like oil estimate:
# NSAI gross 2P crude oil for Shenandoah Field (Walker Ridge 51 and 52),
# all proved undeveloped at 31 Dec 2023, so no prior production is missing.
# Every benchmark Shenandoah well is on lease G31938 (block WR051).
# The others are MMboe lower bounds, a phase figure or in-place resource.
EVIDENCE = {
    "jack_st_malo": ("MMboe", "recoverable", "full_field", "lower_bound"),
    "stones": ("MMboe", "recoverable", "phase", "lower_bound"),
    "big_foot": ("MMboe", "recoverable", "unconfirmed", "lower_bound"),
    "anchor": ("MMboe", "recoverable", "full_field", "lower_bound"),
    "shenandoah": ("MMbbl_oil", "recoverable", "full_field", "estimate"),
    "julia": ("none", "in_place", "full_field", "approximate"),
    "cascade_chinook": ("none", "none", "none", "none"),
}


def test_every_curated_reference_states_its_evidence():
    """Each reference asserts unit, quantity, scope and value kind."""
    import yaml

    reserves = yaml.safe_load(
        (ROOT / "config/lt_field_reserves.yml").read_text(encoding="utf-8")
    )["fields"]
    assert set(reserves) == set(EVIDENCE)
    for field, expected in EVIDENCE.items():
        got = tuple(
            reserves[field].get(k) for k in ("unit", "quantity", "scope", "value_kind")
        )
        assert got == expected, field


def test_only_the_like_for_like_reference_yields_a_ratio():
    """Hand check: Shenandoah wells 731.494 + 667.497 + 41.408 + 136.239
    = 1576.638 MMbbl; 1576.638 / 332 = 4.749, shown as 4.7. All four wells
    carry low_fit_quality, so the filtered subtotal and its ratio stay null."""
    committed = ROOT / "reports/lower_tertiary/lt_field_eur_audit.json"
    fields = json.loads(committed.read_text(encoding="utf-8"))["fields"]
    shen = fields["shenandoah"]
    assert shen["raw_to_reference_ratio"] == round(1576.638 / 332, 1) == 4.7
    assert shen["filtered_to_reference_ratio"] is None
    assert shen["reference_unit"] == "MMbbl_oil"
    assert not any(r.startswith("reference_") for r in shen["reasons"])
    assert shen["trust_verdict"] == "NOT_EVALUATED"
    others = [f for name, f in fields.items() if name != "shenandoah"]
    assert all(f["raw_to_reference_ratio"] is None for f in others)
