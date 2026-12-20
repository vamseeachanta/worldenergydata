"""PRO-123: HSE grounding writers show an unavailable corpus as unavailable.

A missing BSEE incident file is not evidence of zero incidents. The source
count, the markdown card and the demand log must say the corpus is unavailable
instead of reporting ``BSEE=0`` or a thin corpus.
"""

from __future__ import annotations

import json


def test_missing_corpus_is_not_reported_as_zero_incidents(tmp_path):
    from worldenergydata.hse.grounding import ground

    g = ground("mooring_fatigue", bsee_path=tmp_path / "absent.txt")
    assert g.source_counts["BSEE"] != 0
    assert "not available" in str(g.source_counts["BSEE"])
    card = g.render_card()
    assert "BSEE=0" not in card
    assert "no incident records" in card


def test_missing_corpus_logs_unavailable_not_thin(tmp_path):
    from worldenergydata.hse.grounding_demand import ground_and_log, load_demand

    log = tmp_path / "demand.jsonl"
    ground_and_log(
        "mooring_fatigue",
        when="2026-12-20",
        log_path=log,
        bsee_path=tmp_path / "absent.txt",
    )
    (record,) = load_demand(log)
    assert record["reason"] == "corpus_unavailable", json.dumps(record)


def test_rollup_of_unread_corpus_is_not_zero_incidents():
    from worldenergydata.hse.grounding_demand import render_rollup_md, rollup

    roll = rollup(
        [
            {
                "failure_mode": "mooring_fatigue",
                "n_incidents": 0,
                "reason": "corpus_unavailable",
            }
        ]
    )
    md = render_rollup_md(roll)
    assert "| corpus unavailable | not available |" in md
    assert "| thin | 0 |" not in md
