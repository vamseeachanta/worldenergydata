"""Field selection and request isolation at the report generation boundary."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from scripts.lower_tertiary import generate_field_economics_report as gen
from scripts.lower_tertiary import regenerate_all_field_reports as batch
from worldenergydata.lower_tertiary import v30_financial_reproducer as fin
from worldenergydata.validation import ValidationError

FIELDS = [
    "Jack St Malo",
    "Stones",
    "Julia",
    "Big Foot",
    "Cascade Chinook",
    "Anchor",
    "Shenandoah",
    "Buckskin",
]


@pytest.fixture
def report_inputs(monkeypatch):
    # Isolate disk-heavy financial and operations inputs; assemble real Markdown.
    rows = {
        name: {
            "npv_usd": (index - 3) * 100_000_000.0,
            "total_oil_bbl": 1_000_000,
            "revenue_usd": 80_000_000,
            "royalty_usd": 15_000_000,
            "variable_opex_usd": 4_000_000,
            "fixed_opex_usd": 20_000_000,
            "dnc_total_usd": 100_000_000,
            "facilities_cost_usd": 200_000_000,
            "net_cashflow_usd": -259_000_000,
            "producers": 1,
            "injectors": 0,
            "wellbores": 1,
        }
        for index, name in enumerate(FIELDS)
    }

    def timeline(name, **kwargs):
        # A distinct timeline value catches a header using the wrong result source.
        npv = rows[name]["npv_usd"] + 1_234_567.0
        return {
            "timeline": pd.DataFrame(
                {
                    "date": pd.to_datetime(["2025-04-01", "2025-05-01"]),
                    "cumulative_npv_usd": [-500_000_000, npv],
                    "net_cashflow_usd": [-500_000_000, npv + 500_000_000],
                }
            ),
            "terminal_npv_usd": npv,
            "dev_system": "subsea15",
            "first_oil": pd.Timestamp("2025-04-01"),
            "discount_rate_annual": 0.10,
        }

    def stackup(name, **kwargs):
        npv = rows[name]["npv_usd"]
        return {
            "field_terminal_npv_usd": npv,
            "sum_well_npv_usd": npv,
            "residual_usd": 0,
            "wells": [],
            "blocks": [],
            "blocks_note": "Synthetic generation inputs",
        }

    monkeypatch.setattr(gen, "_ensure_ogor_loader", lambda: "synthetic inputs")
    monkeypatch.setattr(gen, "leases_for_dev", lambda name: ["G12345"])
    monkeypatch.setattr(
        gen, "build_operations_timeline", lambda *a, **kw: pd.DataFrame()
    )

    def financials(**kwargs):
        assert kwargs == {
            "end_date": "2026-04-30",
            "first_oil_overrides": {"Cascade Chinook": "2012-09-01"},
            "input_set": "v30",
        }
        return rows

    monkeypatch.setattr(fin, "reproduce_v30_financials", financials)
    monkeypatch.setattr(fin, "build_field_npv_timeline", timeline)
    monkeypatch.setattr(fin, "build_well_npv_stackup", stackup)
    return rows


@pytest.mark.parametrize(
    "end_date, expected",
    [
        ("2016-02-29", 0),
        ("2016-04-30", 1),
        ("2016-05-01", 2),
        ("2019-12-31", 3),
        ("2020-02-01", 4),
        ("2026-04-30", 4),
        (None, 4),
    ],
)
def test_julia_status_counts_stackup_rows(
    monkeypatch, report_inputs, end_date, expected
):
    field = gen.PROJECT_ROOT / "reports/lower_tertiary/field_economics_julia.md"
    starts = re.findall(
        r"^\| ([\d-]+) \| Well online \(first production\) \| API (\d+) \|",
        field.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    # The financial summary is deliberately fixed at one producer. Only the
    # dated stackup can tell us how many rows this report actually shows.
    base = fin.build_well_npv_stackup("Julia")
    well = dict(oil_bbl=1, gross_npv_usd=0, shared_npv_usd=0, net_npv_usd=0)

    def stackup(name, *, end_date, **kwargs):
        wells = [
            dict(well, api=api, well_name=api)
            for start, api in starts
            if end_date is None or start <= end_date
        ]
        return dict(base, wells=wells)

    monkeypatch.setattr(fin, "reproduce_v30_financials", lambda **kw: report_inputs)
    monkeypatch.setattr(fin, "build_well_npv_stackup", stackup)
    md = gen.build_report("Julia", "G20351", end_date=end_date)
    assert len(re.findall(r"^\| \d+ \| \d{12} \|", md, re.MULTILINE)) == expected
    status = next(line for line in md.splitlines() if line.startswith("_Julia status"))
    assert f"NPV stackup above includes {expected} of them" in status


@pytest.mark.parametrize(
    "value",
    [
        False,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        np.int32(1),
        np.timedelta64(1, "D"),
        np.datetime64("2020-02-01"),
        timedelta(days=1),
        datetime(2020, 2, 1),
        1j,
        " ",
        "bad!",
        None,
    ],
)
def test_invalid_report_inputs_fail_before_loading(monkeypatch, value):
    monkeypatch.setattr(gen, "_ensure_ogor_loader", lambda: pytest.fail("loaded OGOR"))
    cases = [
        {"dev_name": value},
        {"input_set": value},
        {"first_oil_overrides": {"Julia": value}},
    ]
    if value is not np.ma.masked:
        cases.append({"first_oil_overrides": {value: "2016-03-01"}})
    if value is not None:
        cases.extend(
            {key: value} for key in ("lease_num", "end_date", "first_oil_overrides")
        )
    for case in cases:
        with pytest.raises(ValidationError):
            gen.build_report(**({"dev_name": "Julia"} | case))


@pytest.mark.parametrize(
    "case",
    [
        {"lease_num": "G2035X"},
        {"input_set": "v31"},
        {"end_date": "2019-02-29"},
        {"end_date": "2020-2-1"},
        {"first_oil_overrides": {"Julia": "2016-04-31"}},
    ],
)
def test_malformed_report_text_fails_before_loading(monkeypatch, case):
    monkeypatch.setattr(gen, "_ensure_ogor_loader", lambda: pytest.fail("loaded OGOR"))
    with pytest.raises(ValidationError):
        gen.build_report("Julia", **case)


@pytest.mark.parametrize(
    "name, expected",
    [
        ("Jack St Malo", "$-300.0 M"),
        ("Stones", "$-200.0 M"),
        ("Julia", "$-100.0 M"),
        ("Big Foot", "$0.0 M"),
        ("Cascade Chinook", "$100.0 M"),
        ("Anchor", "$200.0 M"),
        ("Shenandoah", "$300.0 M"),
        ("Buckskin", "$400.0 M"),
    ],
)
def test_generated_header_uses_selected_field_npv(name, expected, report_inputs):
    md = gen.build_report(
        name,
        end_date="2026-04-30",
        first_oil_overrides={"Cascade Chinook": "2012-09-01"},
    )
    header = md.splitlines()[4]
    body = next(line for line in md.splitlines() if line.startswith("| **NPV @"))
    assert "2000-09 -> 2026-04" in header
    assert f"**{expected}**" in header
    assert f"**{expected}**" in body
    assert "## Revision history" in md
    assert not re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", md)


@pytest.fixture
def preserve_batch_globals(monkeypatch):
    # The batch cache installer patches module globals; let monkeypatch restore them.
    from worldenergydata.lower_tertiary import v30_reproducer as rep
    from worldenergydata.lower_tertiary import wti_prices as wti

    for module in (fin, rep, wti):
        for key, value in vars(module).copy().items():
            if key.startswith("load_") or key == "reproduce_v30_production":
                monkeypatch.setattr(module, key, value)


@pytest.mark.parametrize(
    "changed, expected",
    [
        ({"end_date": "2026-04-30"}, 100),
        ({"first_oil_overrides": {"Cascade Chinook": "2012-09-01"}}, 10),
        ({"input_set": "v50_kc"}, 1),
        ({"end_date": "2026-04-30", "input_set": "v50_kc"}, 101),
    ],
)
def test_batch_financial_cache_distinguishes_requests(
    monkeypatch, preserve_batch_globals, changed, expected
):
    calls = []

    def financials(end_date=None, first_oil_overrides=None, input_set="v30"):
        calls.append((end_date, first_oil_overrides, input_set))
        return {
            "npv_usd": 100 * bool(end_date)
            + 10 * bool(first_oil_overrides)
            + (input_set == "v50_kc")
        }

    monkeypatch.setattr(fin, "reproduce_v30_financials", financials)
    batch._install_batch_caches()

    base = {"end_date": None, "first_oil_overrides": None, "input_set": "v30"}
    assert fin.reproduce_v30_financials(**base)["npv_usd"] == 0
    assert fin.reproduce_v30_financials()["npv_usd"] == 0
    assert fin.reproduce_v30_financials(**base)["npv_usd"] == 0
    assert fin.reproduce_v30_financials(**(base | changed))["npv_usd"] == expected
    assert fin.reproduce_v30_financials(**base)["npv_usd"] == 0
    assert len(calls) == 2


def test_batch_cache_reuses_equivalent_calls_and_isolates_mutation(
    monkeypatch, preserve_batch_globals
):
    calls = []

    def financials(end_date=None, first_oil_overrides=None, input_set="v30"):
        calls.append(1)
        return {"overrides": dict(first_oil_overrides or {})}

    monkeypatch.setattr(fin, "reproduce_v30_financials", financials)
    batch._install_batch_caches()
    overrides = {"Julia": "2010-01-01", "Stones": "2011-01-01"}
    expected = dict(overrides)
    result = fin.reproduce_v30_financials("2026-04-30", overrides, "v30")
    result["overrides"]["Julia"] = "2009-01-01"
    reordered = dict(reversed(list(overrides.items())))
    assert fin.reproduce_v30_financials(
        end_date="2026-04-30", first_oil_overrides=reordered, input_set="v30"
    ) == {"overrides": expected}
    assert len(calls) == 1
    overrides["Julia"] = "2012-01-01"
    assert fin.reproduce_v30_financials("2026-04-30", overrides) == {
        "overrides": overrides
    }
    assert len(calls) == 2
    assert fin.reproduce_v30_financials("2026-04-30", expected) == {
        "overrides": expected
    }
    assert len(calls) == 2


@pytest.mark.parametrize(
    "bad", [[], "Julia", np.int32(1), True, np.nan, pd.NaT, np.timedelta64(1)]
)
def test_first_oil_overrides_must_be_a_mapping_when_given(bad):
    from worldenergydata.validation.exceptions import DataTypeError

    with pytest.raises(DataTypeError):
        gen.build_report("Julia", "G20351", first_oil_overrides=bad)
