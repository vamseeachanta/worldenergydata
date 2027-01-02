"""Tests for the per-field one-pager builder (scripts/capabilities/build_field_onepagers.py, #945).

Static/deterministic checks that need no headless Chrome: they load the frozen
Explorer payload and render the one-pager HTML in-memory, asserting

- all 10 Explorer fields render an HTML intermediate;
- the three pre-production fields (performance is null) show a VISIBLE placeholder
  that LINKS the rollout issue #948 (the OWNER PRINCIPLE), while producing fields
  do NOT show that placeholder;
- key content (name, operator, provenance) is present.

If a committed PDF set already exists on disk, we additionally assert all 10 PDFs
are present and non-empty.
"""

from __future__ import annotations

import importlib.util
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

SCRIPT = (
    Path(__file__).resolve().parent.parent
    / "scripts"
    / "capabilities"
    / "build_field_onepagers.py"
)
_ISSUE_948 = "https://github.com/vamseeachanta/worldenergydata/issues/948"
_PREPRODUCTION = {"kaskida", "north_platte", "tiber"}


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "build_field_onepagers_under_test", SCRIPT
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_all_ten_fields_render_html():
    mod = _load_module()
    data = mod.load_explorer()
    fields = data["fields"]
    assert len(mod.FIELD_ORDER) == 10
    rendered = {}
    for fid in mod.FIELD_ORDER:
        assert fid in fields, f"Explorer payload missing field {fid}"
        html_text = mod.render_field_html(fid, fields[fid])
        assert html_text.lstrip().startswith("<!doctype html>")
        assert fields[fid]["name"] in html_text
        rendered[fid] = html_text
    assert len(rendered) == 10


def test_preproduction_placeholder_links_issue_948():
    mod = _load_module()
    fields = mod.load_explorer()["fields"]
    for fid in mod.FIELD_ORDER:
        html_text = mod.render_field_html(fid, fields[fid])
        is_preprod = fields[fid].get("performance") is None
        assert (
            fid in _PREPRODUCTION
        ) == is_preprod, f"{fid} preproduction assumption drifted"
        if is_preprod:
            # OWNER PRINCIPLE: visible, issue-linked placeholder — not a bare em-dash.
            assert _ISSUE_948 in html_text, f"{fid} must link the rollout issue #948"
            assert "pre-production" in html_text
        else:
            assert (
                _ISSUE_948 not in html_text
            ), f"{fid} should not carry the pre-production note"


def test_committed_pdfs_present_when_built():
    """If the PDF set has been built/committed, all 10 must be present and non-empty."""
    out = SCRIPT.resolve().parents[2] / "reports" / "field-atlas" / "onepagers"
    mod = _load_module()
    pdfs = sorted(out.glob("field-*.pdf")) if out.exists() else []
    if not pdfs:
        # PDF render is environment-gated (needs headless Chrome); HTML intermediates
        # are the always-available deliverable and are covered above.
        return
    got = {p.stem.replace("field-", "") for p in pdfs}
    assert got == set(mod.FIELD_ORDER), f"expected all 10 field PDFs, got {sorted(got)}"
    for p in pdfs:
        assert p.stat().st_size > 0, f"{p.name} is empty"


def test_onepager_requires_explicit_release_for_both_economics_columns():
    """Synthetic cash flow of -100 + 2p gives -20 at p=40 and zero at p=50."""
    mod = _load_module()
    performance = {
        "economics_status": "surfaced",
        "economics_basis": "life_to_date_pretax_npv_at_10pct",
        "npv_mm": -20,
        "breakeven_wti": 50,
        "sens_mm_per_dollar": 2,
        "wells": 3,
    }

    def render(record, **field):
        return mod.render_field_html("sample", {"performance": record, **field})

    for npv in (-20, 0, 20):
        page = render(dict(performance, npv_mm=npv))
        assert f">{npv} $MM<" in page and ">$50<" in page

    def check_hidden(page):
        assert "-20 $MM" not in page and ">$50<" not in page
        assert (
            'href="https://github.com/vamseeachanta/worldenergydata/blob/main/'
            'docs/data-sources/economics-release.md"' in page
        )
        assert ">3<" in page  # The well count remains visible.

    check_hidden(render(dict(performance, economics_status="withheld")))
    check_hidden(render(performance, status="withheld"))
    check_hidden(render(dict(performance, status="withheld")))
    check_hidden(render(dict(performance, economics_status="future")))
    check_hidden(render(dict(performance, economics_status="early_life")))
    for key in (
        "economics_status",
        "economics_basis",
        "npv_mm",
        "breakeven_wti",
        "sens_mm_per_dollar",
    ):
        check_hidden(render({k: v for k, v in performance.items() if k != key}))
        for bad in (
            True,
            np.bool_(True),
            np.ma.masked,
            np.int32(2),  # Outside the JSON scalar contract.
            float("nan"),
            float("inf"),
            None,
            timedelta(days=1),
            datetime(2020, 1, 1),
            np.timedelta64(2, "D"),
            np.datetime64("2020-01-01"),
            2j,
            "invalid",
        ):
            check_hidden(render(dict(performance, **{key: bad})))


def test_onepager_rejects_malformed_performance_records():
    mod = _load_module()
    for value in (
        True,
        np.bool_(False),
        np.ma.masked,
        np.int32(1),
        float("nan"),
        "bad",
    ):
        with pytest.raises(ValueError, match="performance"):
            mod.render_field_html("sample", {"performance": value})


def test_published_snapshots_follow_the_economics_gate():
    """Frozen HTML must use the same performance panel as a fresh build."""
    mod = _load_module()
    fields = mod.load_explorer()["fields"]
    for fid in mod.FIELD_ORDER:
        page = (mod._OUT / f"field-{fid}.html").read_text(encoding="utf-8")
        panel = mod._perf(fields[fid])
        if (
            fields[fid]["performance"]
            and fields[fid]["performance"]["economics_status"] != "surfaced"
        ):
            assert "economics-release.md" in page, fid
        assert panel in page, fid
