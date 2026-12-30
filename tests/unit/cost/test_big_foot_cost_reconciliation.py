"""Exact bidirectional reconciliation tests for the Big Foot cost-map pilot."""

import subprocess
import sys
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest


def test_standalone_cost_package_reconciles_and_builds_trace_without_fdas():
    # -I ignores PYTHONPATH and -S prevents editable installs from registering
    # import hooks for the other workspace packages. Keep third-party libraries.
    libraries = [
        p for p in sys.path if Path(p).name in {"site-packages", "dist-packages"}
    ]
    script = """
import sys
from importlib.util import find_spec
from pathlib import Path

sys.path.extend(f"packages/worldenergydata-{name}/src" for name in ("cost", "core"))
import worldenergydata
worldenergydata.__path__ = list(worldenergydata.__path__)
sys.path.extend(sys.argv[1:])
assert find_spec("worldenergydata.fdas") is None
from worldenergydata.cost.timeseries.cost_map import reconcile_big_foot_targets
from worldenergydata.cost.timeseries.project_trace import build_big_foot_trace

root = Path("data/modules/cost/curated")
targets = reconcile_big_foot_targets(root)
trace = {event.event_id: event for event in build_big_foot_trace(root)}
assert list(targets) == ["evt-000003"]
assert targets["evt-000003"].target == trace["evt-000003"].money.low_value
assert trace["evt-000004"].money is None
"""
    subprocess.run(
        [sys.executable, "-ISB", "-c", script, *libraries],
        cwd=Path(__file__).resolve().parents[3],
        check=True,
    )


def test_project_amounts_require_positive_csv_text_in_both_readers():
    from worldenergydata.cost.timeseries.cost_map import (
        _load_big_foot_events,
        load_big_foot_evidence,
        reconcile_target_event,
    )
    from worldenergydata.cost.timeseries.project_trace import _event_from_source

    root = Path("data/modules/cost/curated")
    (event,) = _load_big_foot_events(root)
    evidence = load_big_foot_evidence(root)
    missing = {k: v for k, v in event.items() if k != "VALUE_MM"}
    invalid = (
        True,
        np.bool_(True),
        np.ma.masked,
        np.int32(4000),
        float("nan"),
        None,
        timedelta(days=1),
        np.timedelta64(1, "D"),
        datetime(2010, 1, 1),
        np.datetime64("2010"),
        1 + 0j,
        "",
        "NaN",
        "inf",
        "-1",
        "0",
        "4_000",
    )
    rows = [missing] + [{**event, "VALUE_MM": value} for value in invalid]
    for row in rows:
        with pytest.raises(ValueError):
            reconcile_target_event(row, evidence)
        with pytest.raises(ValueError):
            _event_from_source(event, row, root, "prj-000001")


def test_bottom_up_rejects_incompatible_currency_basis_scope_or_ownership():
    from worldenergydata.cost.timeseries.cost_map import (
        ComparisonBasis,
        ObservedContribution,
        reconcile_bottom_up,
    )

    target = ComparisonBasis("USD", "nominal", "gross", "project", "project_capex")
    changes = {
        "currency": "NOK",
        "price_basis": "real",
        "ownership_basis": "net",
        "scope_basis": "midstream",
        "capex_basis": "total_investment",
    }
    for field, incompatible in changes.items():
        mapping = ComparisonBasis(**{**target.__dict__, field: incompatible})
        row = ObservedContribution.point(
            award_id=f"awd-{field}",
            requirement_ids=("req-000005",),
            value=Decimal("45"),
            source_basis=target,
            comparison_basis=mapping,
            counting_disposition="included",
        )
        with pytest.raises(ValueError, match=field):
            reconcile_bottom_up(Decimal("4000"), target, (row,))
    for field, incompatible in {"currency": "NOK", "price_basis": "real"}.items():
        source = ComparisonBasis(**{**target.__dict__, field: incompatible})
        row = ObservedContribution.point(
            award_id=f"awd-source-{field}",
            requirement_ids=("req-000005",),
            value=Decimal("45"),
            source_basis=source,
            comparison_basis=target,
            counting_disposition="included",
        )
        with pytest.raises(ValueError, match=field):
            reconcile_bottom_up(Decimal("4000"), target, (row,))
    for disposition in ("excluded", "overlap"):
        row = ObservedContribution.point(
            award_id=f"awd-{disposition}",
            requirement_ids=("req-000005",),
            value=Decimal("10"),
            source_basis=ComparisonBasis(
                "EUR", "real", "gross", "component", "component_capex"
            ),
            comparison_basis=target if disposition == "overlap" else None,
            counting_disposition=disposition,
        )
        with pytest.raises(ValueError, match="currency"):
            reconcile_bottom_up(Decimal("4000"), target, (row,))


def test_bundled_link_contributes_value_once():
    from worldenergydata.cost.timeseries.cost_map import (
        ComparisonBasis,
        ObservedContribution,
        reconcile_bottom_up,
    )

    basis = ComparisonBasis("USD", "nominal", "gross", "project", "project_capex")
    bundled = ObservedContribution.point(
        award_id="awd-000001",
        requirement_ids=("req-000004", "req-000005"),
        value=Decimal("45"),
        source_basis=basis,
        comparison_basis=basis,
        counting_disposition="included",
    )
    result = reconcile_bottom_up(Decimal("4000"), basis, (bundled, bundled))

    assert result.eligible.low == result.eligible.high == Decimal("45")
    conflicting = ObservedContribution.point(
        award_id="awd-000001",
        requirement_ids=("req-000004", "req-000005"),
        value=Decimal("46"),
        source_basis=basis,
        comparison_basis=basis,
        counting_disposition="included",
    )
    with pytest.raises(ValueError, match="conflicting duplicate award_id"):
        reconcile_bottom_up(Decimal("4000"), basis, (bundled, conflicting))
    from worldenergydata.cost.timeseries.cost_map import requirement_award_references

    references = requirement_award_references((bundled,))
    assert references["req-000004"][0].additive is False
    assert references["req-000005"][0].additive is False
    assert not hasattr(references["req-000004"][0], "amount")
    with pytest.raises(ValueError, match="negative"):
        ObservedContribution.point(
            award_id="awd-negative",
            requirement_ids=("req-000005",),
            value=Decimal("-1"),
            source_basis=basis,
            comparison_basis=basis,
            counting_disposition="included",
        )


def test_synthetic_status_axis_fixture_supports_linked_midstream_excluded_and_linked_not_public():
    from worldenergydata.cost.timeseries.cost_map import (
        ComparisonBasis,
        ObservedContribution,
        reconcile_bottom_up,
    )

    target = ComparisonBasis("USD", "nominal", "gross", "project", "project_capex")
    midstream = ObservedContribution.point(
        award_id="awd-midstream",
        requirement_ids=("req-000006",),
        value=Decimal("200"),
        source_basis=ComparisonBasis(
            "USD", "nominal", "gross", "midstream", "non_capex"
        ),
        comparison_basis=None,
        counting_disposition="excluded",
        value_basis="midstream",
    )
    undisclosed = ObservedContribution.not_public(
        award_id="awd-undisclosed",
        requirement_ids=("req-000001",),
        source_basis=target,
        comparison_basis=None,
        counting_disposition="excluded",
    )
    overlap = ObservedContribution.point(
        award_id="awd-overlap",
        requirement_ids=("req-000005",),
        value=Decimal("10"),
        source_basis=target,
        comparison_basis=target,
        counting_disposition="overlap",
    )
    result = reconcile_bottom_up(
        Decimal("4000"), target, (midstream, undisclosed, overlap)
    )

    assert result.excluded == result.excluded.__class__(Decimal("200"), Decimal("200"))
    assert result.not_public_awards == ("awd-undisclosed",)
    assert result.overlap.low == result.overlap.high == Decimal("10")


def test_bottom_up_subtotal_preserves_included_excluded_overlap_and_residual():
    from worldenergydata.cost.timeseries.cost_map import (
        ClosedInterval,
        load_big_foot_evidence,
        reconcile_bottom_up,
    )

    evidence = load_big_foot_evidence()
    result = reconcile_bottom_up(
        Decimal("4000"), evidence.target_basis, evidence.contributions
    )

    assert len(evidence.requirement_ids) == 8
    assert evidence.linked_requirement_ids == ("req-000005", "req-000006")
    assert result.eligible == ClosedInterval(Decimal("45"), Decimal("45"))
    assert result.excluded == ClosedInterval(Decimal("200"), Decimal("200"))
    assert result.overlap == ClosedInterval(Decimal("0"), Decimal("0"))
    assert result.residual == ClosedInterval(Decimal("3955"), Decimal("3955"))
    assert "req-000001" not in evidence.award_references_by_requirement


def test_interval_residual_uses_outward_endpoint_arithmetic():
    from worldenergydata.cost.timeseries.cost_map import (
        ClosedInterval,
        compute_interval_metrics,
    )

    metrics = compute_interval_metrics(
        ClosedInterval(Decimal("90"), Decimal("110")),
        ClosedInterval(Decimal("80"), Decimal("100")),
    )

    assert metrics.residual == ClosedInterval(Decimal("-10"), Decimal("30"))
    assert metrics.coverage == ClosedInterval(
        Decimal("80") / Decimal("110"), Decimal("100") / Decimal("90")
    )
    endpoint_ratios = (
        Decimal("-10") / Decimal("90"),
        Decimal("-10") / Decimal("110"),
        Decimal("30") / Decimal("90"),
        Decimal("30") / Decimal("110"),
    )
    assert metrics.residual_percentage == ClosedInterval(
        min(endpoint_ratios), max(endpoint_ratios)
    )


def test_residual_unallocated_and_unreconciled_are_distinct():
    from worldenergydata.cost.timeseries.cost_map import reconcile_top_down

    accounting = reconcile_top_down(
        total=Decimal("100.00"),
        allocations={"req-1": Decimal("60.00")},
        unallocated=Decimal("35.00"),
        bottom_up_residual=Decimal("55.00"),
    )

    assert accounting.residual == Decimal("55.00")
    assert accounting.unallocated == Decimal("35.00")
    assert accounting.unreconciled_variance == Decimal("5.00")
    exact = reconcile_top_down(
        total=Decimal("1.004"),
        allocations={"req-1": Decimal("1.000")},
        unallocated=Decimal("0"),
        bottom_up_residual=Decimal("0"),
    )
    assert exact.unreconciled_variance == Decimal("0.004")


def test_only_the_sanction_can_be_reconciled_as_project_capex():
    from worldenergydata.cost.timeseries.cost_map import (
        load_big_foot_evidence,
        reconcile_big_foot_targets,
        reconcile_target_event,
    )

    results = reconcile_big_foot_targets()

    assert tuple(results) == ("evt-000003",)
    assert results["evt-000003"].target == Decimal("4000")
    assert (
        results["evt-000003"].target_basis == "gross project cost at Dec-2010 sanction"
    )
    assert results["evt-000003"].accounting.residual.low == Decimal("3955")
    assert results["evt-000003"].source_url.startswith("https://")
    evidence = load_big_foot_evidence()
    drift = {
        "OPAQUE_ID": "evt-drift",
        "VALUE_MM": "100",
        "CURRENCY": "EUR",
        "KIND": "sanction_estimate",
        "BASIS": "real constant-money project cost",
        "STATEMENT_DATE": "2020",
        "PROVENANCE": "operator",
        "CONFIDENCE": "high",
        "SOURCE_TITLE": "Synthetic drift",
        "SOURCE_URL": "https://example.com/drift",
    }
    with pytest.raises(ValueError, match="currency"):
        reconcile_target_event(drift, evidence)
    drift["CURRENCY"] = "USD"
    for basis in (
        "real constant-money project cost",
        "inflation-adjusted 2020 dollars",
        "mystery basis",
    ):
        drift["BASIS"] = basis
        with pytest.raises(ValueError, match="price basis"):
            reconcile_target_event(drift, evidence)


def test_platform_figure_is_rejected_even_when_submitted_directly():
    import csv

    from worldenergydata.cost.timeseries.cost_map import (
        load_big_foot_evidence,
        reconcile_target_event,
    )

    path = Path("data/modules/cost/curated/cost_revision_trails.csv")
    with path.open(encoding="utf-8", newline="") as stream:
        platform = next(
            row
            for row in csv.DictReader(stream)
            if row["PROJECT"] == "Big Foot" and row["KIND"] == "final_outturn"
        )
    for basis in (platform["BASIS"], None):
        with pytest.raises(ValueError, match="incompatible target price basis"):
            reconcile_target_event(
                {**platform, "OPAQUE_ID": "evt-000004", "BASIS": basis},
                load_big_foot_evidence(),
            )


def test_current_evidence_vintage_is_not_backdated_to_sanction():
    from worldenergydata.cost.timeseries.cost_map import reconcile_big_foot_targets

    sanction = reconcile_big_foot_targets()["evt-000003"]

    assert sanction.target_vintage == "2010"
    assert sanction.accounting.evidence_vintage == "current_registry"
    assert sanction.accounting.target_event_id == "evt-000003"
    assert sanction.accounting.evidence_vintage != sanction.target_vintage


def test_each_joint_allocation_scenario_sums_exactly_to_project_total():
    from worldenergydata.cost.timeseries.cost_map import (
        BIG_FOOT_JOINT_SCENARIOS,
        largest_remainder_allocate,
        reconcile_top_down,
    )

    assert tuple(BIG_FOOT_JOINT_SCENARIOS) == ("reference", "host_heavy", "well_heavy")
    for total in (Decimal("4000"), Decimal("5100")):
        for scenario in BIG_FOOT_JOINT_SCENARIOS.values():
            assert sum(scenario.shares.values(), Decimal("0")) == Decimal("1.00")
            assert (
                scenario.derivation,
                scenario.status,
                scenario.confidence,
                scenario.reuse_allowed,
            ) == ("assumed", "proposed", "low", False)
            assert scenario.rationale
            allocations = largest_remainder_allocate(total, scenario.shares)
            assert sum(allocations.values(), Decimal("0")) == total
            accounting = reconcile_top_down(
                total=total,
                allocations=allocations,
                unallocated=Decimal("0"),
                bottom_up_residual=total - Decimal("45"),
            )
            assert (
                accounting.unallocated
                == accounting.unreconciled_variance
                == Decimal("0")
            )


def test_largest_remainder_uses_stable_requirement_id_ties():
    from worldenergydata.cost.timeseries.cost_map import largest_remainder_allocate

    allocations = largest_remainder_allocate(
        Decimal("0.03"),
        {"req-000002": Decimal("0.50"), "req-000001": Decimal("0.50")},
    )

    assert tuple(allocations) == ("req-000001", "req-000002")
    assert allocations == {
        "req-000001": Decimal("0.02"),
        "req-000002": Decimal("0.01"),
    }
    with pytest.raises(ValueError, match="quantum-aligned"):
        largest_remainder_allocate(
            Decimal("1.00"),
            {"req-1": Decimal("0.50"), "req-2": Decimal("0.50")},
            Decimal("0.03"),
        )
    with pytest.raises(ValueError, match="positive"):
        largest_remainder_allocate(
            Decimal("1.00"), {"req-1": Decimal("1.00")}, Decimal("0")
        )


def test_top_down_allocations_are_banded_and_marked_allocated():
    from worldenergydata.cost.timeseries.cost_map import allocate_big_foot_bands

    bands = allocate_big_foot_bands(Decimal("4000"))

    assert len(bands) == 8
    assert bands["req-000001"].low == Decimal("800.00")
    assert bands["req-000001"].high == Decimal("1520.00")
    assert {
        (band.derivation, band.provenance, band.scenario_status, band.confidence)
        for band in bands.values()
    } == {("allocated", "assumed", "proposed", "low")}


def test_non_additive_marginal_bands_are_never_summed():
    from worldenergydata.cost.timeseries.cost_map import allocate_big_foot_bands

    bands = allocate_big_foot_bands(Decimal("4000"))

    assert bands.additive is False
    assert sum((band.low for band in bands.values()), Decimal("0")) < Decimal("4000")
    assert sum((band.high for band in bands.values()), Decimal("0")) > Decimal("4000")
