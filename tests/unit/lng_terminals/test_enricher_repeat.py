"""Repeated enrichment must not duplicate citations or pipelines (#1164).

Before the fix, ``Enricher`` concatenated the ``sources`` and ``pipelines``
lists, so enriching with the same source twice doubled both: a terminal with
one pipeline reported two, and ``QualityScorer`` counted two sources.
"""

from datetime import date, datetime

import numpy as np
import pytest

from worldenergydata.lng_terminals.constants import (
    PipelineType,
    TerminalFunction,
    TerminalStatus,
    TerminalType,
)
from worldenergydata.lng_terminals.models.data_quality import (
    SourceCitation,
    SourceReliability,
)
from worldenergydata.lng_terminals.models.design import PipelineSpec
from worldenergydata.lng_terminals.models.terminal import LNGTerminal
from worldenergydata.lng_terminals.processors.enricher import Enricher

PIPE_TYPE = list(PipelineType)[0]
RELIABILITY = list(SourceReliability)[0]


def _citation(name: str = "ferc") -> SourceCitation:
    return SourceCitation(
        source_name=name,
        source_url="https://example.org/terminal",
        access_date=date(2026, 12, 1),
        fields_sourced=["capacity_mtpa"],
        reliability=RELIABILITY,
    )


def _terminal(pipelines=None, sources=None, terminal_id="T-1") -> LNGTerminal:
    t = LNGTerminal(
        terminal_name="Synthetic LNG",
        country="USA",
        terminal_type=TerminalType.ONSHORE_EXPORT,
        function=TerminalFunction.EXPORT,
        status=TerminalStatus.OPERATIONAL,
        pipelines=pipelines or [],
        sources=sources or [],
        last_updated=datetime(2026, 12, 1),
    )
    t.terminal_id = terminal_id
    return t


def _pipe(diameter=24.0) -> PipelineSpec:
    return PipelineSpec(pipeline_type=PIPE_TYPE, diameter_inches=diameter)


def test_same_source_twice_keeps_one_pipeline_and_one_citation():
    base = [_terminal()]
    incoming = [_terminal(pipelines=[_pipe()], sources=[_citation()])]
    enricher = Enricher()
    once = enricher.enrich(base, incoming, source_name="ferc")
    twice = enricher.enrich(once, incoming, source_name="ferc")
    assert len(twice[0].pipelines) == 1
    assert len(twice[0].sources) == 1


def test_repeat_within_one_batch_is_not_duplicated():
    rec = _terminal(pipelines=[_pipe()], sources=[_citation()])
    out = Enricher().enrich([_terminal()], [rec, rec], source_name="ferc")
    assert len(out[0].pipelines) == 1
    assert len(out[0].sources) == 1


def test_numpy_int32_diameter_matches_float_pipeline():
    base = [_terminal(pipelines=[_pipe(24.0)])]
    incoming = [_terminal(pipelines=[_pipe(np.int32(24))])]
    out = Enricher().enrich(base, incoming, source_name="gie")
    assert len(out[0].pipelines) == 1


def test_distinct_pipelines_and_citations_are_all_kept():
    base = [_terminal(pipelines=[_pipe(24.0)], sources=[_citation("ferc")])]
    incoming = [_terminal(pipelines=[_pipe(36.0)], sources=[_citation("gie")])]
    out = Enricher().enrich(base, incoming, source_name="gie")
    assert [p.diameter_inches for p in out[0].pipelines] == [24.0, 36.0]
    assert [s.source_name for s in out[0].sources] == ["ferc", "gie"]


def test_duplicates_already_in_base_are_kept():
    """Enrichment adds no copies; it does not rewrite the base record's own list."""
    base = [_terminal(pipelines=[_pipe(), _pipe()])]
    out = Enricher().enrich(base, [_terminal()], source_name="gie")
    assert len(out[0].pipelines) == 2


def test_nan_pipeline_value_is_refused_by_the_model():
    with pytest.raises(ValueError):
        _pipe(float("nan"))
