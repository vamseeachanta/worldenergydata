# ABOUTME: Back-test the recommendation engine against real field concepts.
# ABOUTME: Issue #570/#569 (epic #567) — calibration harness + accuracy metrics.
"""
worldenergydata.field_development.calibration
=============================================

Back-tests :func:`recommend` against the **real** development concepts of the
enriched SubseaIQ fields (the ground truth attached in #569). For each field we
strip the answer (``concept_type``/``operator``), run the engine on the remaining
inputs, and compare its ranked picks to what was actually built.

This is a *calibration* tool, not a unit of business logic: it measures how often
the heuristics' top pick (and top-k) match reality, and exposes the confusion
pattern so the priors can be tuned. The benchmark defaults to the public 2014
field list, which has no bundled facility labels or host registry. For a
historical back-test, select a private catalogue with those inputs or pass
labelled fields directly.
Mechanics are tested with synthetic inputs; historical accuracy is not
established by those tests.

The default catalog supplies water depth, fluid and region. Regional affinity
can change the ranking. Satellite label correction requires a matching name
and the same recognized catalog location. For US rows the facility-enriched
catalog resolves Gulf geography from a recognized area and number in BLOCK.
The US_GOM_FLAG alone cannot establish a match with a Gulf host. An unknown
location or a shared regional scoring preference is insufficient.
Without an independently established host distance, a tieback is infeasible.
"""

from __future__ import annotations

import collections
import math
from dataclasses import dataclass, field
from typing import Optional

from worldenergydata.field_development.host_enrichment import (
    correct_satellite_labels,
)
from worldenergydata.field_development.models import FieldConcept
from worldenergydata.field_development.recommendation import recommend
from worldenergydata.field_development.subseaiq import load_subseaiq_fields


@dataclass
class CalibrationReport:
    """Accuracy + confusion from a back-test run."""

    n: int = 0
    top1: int = 0
    topk: int = 0
    k: int = 3
    confusion: dict[tuple[str, str], int] = field(default_factory=dict)

    @property
    def top1_acc(self) -> float:
        return self.top1 / self.n if self.n else 0.0

    @property
    def topk_acc(self) -> float:
        return self.topk / self.n if self.n else 0.0


def backtest_fields(
    fields: Optional[list[FieldConcept]] = None, k: int = 3, enrich: bool = False
) -> CalibrationReport:
    """Run the engine over fields with a known real concept and score it.

    Args:
        fields: Concepts carrying a real ``concept_type`` (defaults to the
            enriched SubseaIQ catalog). Fields without a concept or water depth
            are skipped.
        k: Positive integer cutoff for the secondary accuracy metric.
        enrich: Correct satellite labels for caller-supplied fields using the
            registry. The default catalog always checks for a geographic match.
            Supply only measurements available before concept selection.

    Returns:
        A :class:`CalibrationReport`.
    """
    if isinstance(k, bool) or not isinstance(k, int) or k < 1:
        raise ValueError("k must be a positive integer")
    if fields is None:
        fields = load_subseaiq_fields(enrich_facilities=True)
        enrich = True
    if enrich:
        fields = correct_satellite_labels(fields)
    eligible = [
        f
        for f in fields
        if f.concept_type is not None
        and f.water_depth_m is not None
        and math.isfinite(f.water_depth_m)
    ]

    rep = CalibrationReport(n=len(eligible), k=k)
    conf: collections.Counter = collections.Counter()
    for f in eligible:
        real = f.concept_type
        # Strip the answer so the engine can't see it.
        missing = {
            name: None
            for name, value in f
            if isinstance(value, float) and not math.isfinite(value)
        }
        probe = f.model_copy(update={"concept_type": None, "operator": None, **missing})
        picks = [r.concept_type for r in recommend(probe)]
        if picks and picks[0] == real:
            rep.top1 += 1
        if real in picks[:k]:
            rep.topk += 1
        pred = picks[0].value if picks else "none"
        conf[(real.value, pred)] += 1
    rep.confusion = dict(conf)
    return rep


def concept_recall(rep: CalibrationReport) -> dict[str, tuple[int, int]]:
    """Per-real-concept top-1 recall as ``{concept: (correct, total)}``."""
    out: dict[str, list[int]] = {}
    for (real, pred), n in rep.confusion.items():
        bucket = out.setdefault(real, [0, 0])
        bucket[1] += n
        if real == pred:
            bucket[0] += n
    return {k: (v[0], v[1]) for k, v in out.items()}


def compare_enrichment(
    k: int = 3, *, fields: Optional[list[FieldConcept]] = None
) -> dict[str, CalibrationReport]:
    """Compare the same corrected targets with and without supplied host inputs.

    Both runs retain the supplied label unless satellite name and location match.
    Pass fields with independently known pre-decision host distance and capacity.
    The public list lacks these measurements and the required host registry.
    """
    if fields is None:
        fields = load_subseaiq_fields(enrich_facilities=True)
    corrected = correct_satellite_labels(fields)
    baseline = [
        f.model_copy(update={"distance_to_host_km": None, "host_spare_capacity": None})
        for f in corrected
    ]
    return {
        "baseline": backtest_fields(baseline, k=k),
        "enriched": backtest_fields(corrected, k=k),
    }
