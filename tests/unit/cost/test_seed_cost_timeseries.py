"""Offline reseeding must preserve hand-curated records and corrections."""

from datetime import datetime, timedelta
from shutil import copyfile

import numpy as np
import pytest

from scripts.cost import seed_cost_timeseries as seed
from worldenergydata.cost.timeseries.dataset import (
    read_timeseries_csv,
    write_timeseries_csv,
)
from worldenergydata.cost.timeseries.schema import (
    CostComponent,
    FigureType,
    PriceBasis,
    Provenance,
)
from worldenergydata.cost.timeseries.series import (
    FIXTURE_LENS,
    MARKET_RATE_LENS,
    annual_means,
)


@pytest.fixture
def offline_seed(tmp_path, monkeypatch):
    curated = seed.curated_dir(seed.PROJECT_ROOT)
    for name in (seed.TIMESERIES_CSV, seed.SANCTIONED_CSV):
        copyfile(curated / name, tmp_path / name)
    rows = read_timeseries_csv(tmp_path / seed.TIMESERIES_CSV)
    held = [
        r
        for r in rows
        if (r.source_url or "").startswith("https://fred.stlouisfed.org/series/")
    ]
    assert held
    monkeypatch.setattr(seed, "curated_dir", lambda root: tmp_path)
    monkeypatch.setattr(seed, "build_reference_observations", lambda **kwargs: held)
    return curated, tmp_path, rows


def test_seed_preserves_curated_files(offline_seed):
    curated, tmp_path, _ = offline_seed
    assert seed.main() == 0
    for name in (seed.TIMESERIES_CSV, seed.SANCTIONED_CSV):
        assert (tmp_path / name).read_bytes() == (curated / name).read_bytes()


@pytest.mark.parametrize(
    "edit",
    [
        {"page_reference": "2004, jackups below 300 ft"},
        {"quoted_text": "$44,511"},
    ],
)
def test_reseed_preserves_corrected_citation(offline_seed, edit):
    _, tmp_path, rows = offline_seed
    path = tmp_path / seed.TIMESERIES_CSV
    component = CostComponent.RIG_DAY_RATE_JACKUP
    index = next(
        i
        for i, row in enumerate(rows)
        if row.component == component and row.year == 2004 and row.segment == "standard"
    )
    rows[index] = rows[index].model_copy(update=edit)
    write_timeseries_csv(rows, path)
    assert seed.main() == 0
    result = read_timeseries_csv(path)
    assert annual_means(result, component)[2004] == 59143
    assert result == rows


def test_nominal_basis_year_does_not_duplicate_a_rate(offline_seed):
    _, tmp_path, rows = offline_seed
    path = tmp_path / seed.TIMESERIES_CSV
    component = CostComponent.RIG_DAY_RATE_JACKUP
    index = next(
        i for i, r in enumerate(rows) if r.component == component and r.value == 44511
    )
    rows[index] = rows[index].model_copy(update={"basis_year": np.int32(2004)})
    write_timeseries_csv(rows, path)

    assert seed.main() == 0
    result = read_timeseries_csv(path)
    assert annual_means(result, component)[2004] == (44511 + 73775) / 2
    assert result == rows


@pytest.mark.parametrize("clear_all", [False, True], ids=["encourage", "whole-column"])
def test_missing_segment_preserves_identical_citations(offline_seed, clear_all):
    _, tmp_path, rows = offline_seed
    path = tmp_path / seed.TIMESERIES_CSV
    component = CostComponent.RIG_DAY_RATE_SEMI
    for i, row in enumerate(rows):
        if clear_all or (row.component == component and row.value == 416000):
            rows[i] = row.model_copy(update={"segment": None})
    write_timeseries_csv(rows, path)

    assert seed.main() == 0
    result = read_timeseries_csv(path)
    assert len(result) == len(rows)
    means = annual_means(
        result, component, figure_types=FIXTURE_LENS, region="North Sea"
    )
    assert means[2026] == (455000 + 416000) / 2
    assert result == rows
    assert seed.main() == 0
    assert read_timeseries_csv(path) == rows


@pytest.mark.parametrize(
    "rate, edit, lens, region, expected",
    [
        # The held 2004 standard jackup rate is $44,511; the other is $73,775.
        (
            44511,
            {"figure_type": FigureType.SPOT_RATE},
            MARKET_RATE_LENS,
            "global",
            (44511 + 73775) / 2,
        ),
        (44511, {"figure_type": None}, None, "global", (44511 + 73775) / 2),
        (44511, {"currency": "NOK"}, None, "global", (44511 + 73775) / 2),
        # Encourage ($416,000) leaves the fixture lens; Enabler ($455,000) stays.
        (
            416000,
            {"figure_type": FigureType.MARKET_AVERAGE},
            FIXTURE_LENS,
            "North Sea",
            455000,
        ),
        (416000, {"figure_type": None}, FIXTURE_LENS, "North Sea", 455000),
        (416000, {"figure_type": None}, None, "North Sea", (455000 + 416000) / 2),
    ],
    ids=["spot", "no-type", "nok", "fixture-avg", "fixture-none", "fixture-all"],
)
def test_reclassified_held_row_does_not_restore_its_seed(
    offline_seed, rate, edit, lens, region, expected
):
    _, tmp_path, rows = offline_seed
    path = tmp_path / seed.TIMESERIES_CSV
    component = (
        CostComponent.RIG_DAY_RATE_SEMI
        if rate == 416000
        else CostComponent.RIG_DAY_RATE_JACKUP
    )
    index = next(
        i for i, r in enumerate(rows) if r.component == component and r.value == rate
    )
    rows[index] = rows[index].model_copy(update=edit)
    write_timeseries_csv(rows, path)

    for _ in range(2):
        assert seed.main() == 0
        result = read_timeseries_csv(path)
        assert len(result) == len(rows)
        if edit.get("currency") is None:
            means = annual_means(result, component, figure_types=lens, region=region)
            assert means[2026 if rate == 416000 else 2004] == expected
        assert result == rows


@pytest.mark.parametrize(
    "rate, segment, expected",
    [
        (416000, "Harsh Environment", (455000 + 416000) / 2),
        (376000, "deepwater", (467000 + 376000 + 361000) / 3),
    ],
)
def test_reclassified_segment_keeps_one_rate(offline_seed, rate, segment, expected):
    _, tmp_path, rows = offline_seed
    path = tmp_path / seed.TIMESERIES_CSV
    component = CostComponent.RIG_DAY_RATE_SEMI
    row = next(r for r in rows if r.component == component and r.value == rate)
    rows[rows.index(row)] = row.model_copy(update={"segment": segment})
    write_timeseries_csv(rows, path)

    for _ in range(2):
        assert seed.main() == 0
        result = read_timeseries_csv(path)
        if row.year == 2026:
            means = annual_means(
                result, component, figure_types=FIXTURE_LENS, region="North Sea"
            )
        else:
            means = annual_means(result, component)
        assert means[row.year] == expected
        assert result == rows


@pytest.mark.parametrize("segment", ["Benign", "deepwater", None])
def test_reclassified_rate_keeps_the_corrected_quarter(offline_seed, segment):
    _, tmp_path, rows = offline_seed
    path = tmp_path / seed.TIMESERIES_CSV
    component = CostComponent.RIG_DAY_RATE_SEMI
    row = next(
        r
        for r in rows
        if r.component == component and r.year == 2016 and r.segment == "benign"
    )
    # The same report row quotes both Q1 and Q2. Use Q1 for both segments.
    assert row.value == 221000
    rows[rows.index(row)] = row.model_copy(
        update={
            "segment": segment,
            "value": np.int32(320000),
            "notes": "Use Q1 2016 to match Harsh Environment.",
        }
    )
    write_timeseries_csv(rows, path)

    for _ in range(2):
        assert seed.main() == 0
        result = read_timeseries_csv(path)
        assert annual_means(result, component)[2016] == (361000 + 320000) / 2
        assert result == rows


def test_equivalent_segment_spelling_allows_a_quote_edit(offline_seed):
    _, tmp_path, rows = offline_seed
    path = tmp_path / seed.TIMESERIES_CSV
    row = next(
        r for r in rows if r.segment == "harsh_environment" and r.value == 416000
    )
    rows[rows.index(row)] = row.model_copy(
        update={"segment": "Harsh Environment", "quoted_text": "$416,000"}
    )
    write_timeseries_csv(rows, path)

    assert seed.main() == 0
    assert read_timeseries_csv(path) == rows


@pytest.mark.parametrize("segment", [None, "other"])
@pytest.mark.parametrize(
    "edit, restore",
    [
        ({"quoted_text": "Other fixture"}, True),
        ({"value": 396000, "page_reference": "Other page"}, True),
        ({"value": 396000}, False),
    ],
)
def test_reclassified_fixture_identity(offline_seed, segment, edit, restore):
    _, tmp_path, rows = offline_seed
    path = tmp_path / seed.TIMESERIES_CSV
    component = CostComponent.RIG_DAY_RATE_SEMI
    enabler = next(r for r in rows if r.component == component and r.value == 455000)
    encourage = next(r for r in rows if r.component == component and r.value == 416000)
    rows.remove(enabler)
    rows.remove(encourage)
    other = enabler.model_copy(update={"segment": segment, **edit})
    held = encourage.model_copy(update={"segment": None})
    write_timeseries_csv([*rows, other, held], path)

    assert seed.main() == 0
    result = read_timeseries_csv(path)
    # A new rate with Enabler's exact citation is a correction to Enabler.
    assert result.count(enabler) == int(restore)
    assert result.count(other) == result.count(held) == 1
    assert encourage not in result


def test_missing_segment_cannot_choose_between_identical_rates(
    offline_seed, monkeypatch
):
    _, tmp_path, rows = offline_seed
    path = tmp_path / seed.TIMESERIES_CSV
    rate = next(r for r in rows if r.value == 44511)
    second = rate.model_copy(update={"segment": "other"})
    monkeypatch.setattr(seed, "RIG_DAY_RATES", [*seed.RIG_DAY_RATES, second])
    held = rate.model_copy(update={"segment": None})
    rows[rows.index(rate)] = held
    write_timeseries_csv(rows, path)

    assert seed.main() == 0
    result = read_timeseries_csv(path)
    assert result.count(rate) == result.count(second) == result.count(held) == 1


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        float("nan"),
        None,
        timedelta(days=1),
        np.timedelta64(2004, "ns"),
        datetime(2004, 1, 1),
        np.datetime64("2004-01-01"),
        1j,
        np.complex128(1j),
        "bad",
    ],
)
def test_observation_key_rejects_invalid_records_and_numbers(bad):
    row = seed.RIG_DAY_RATES[0]
    # Currency and figure type no longer group rows, but stay validated.
    for field in ("year", "value", "basis_year", "currency", "figure_type"):
        if field in ("basis_year", "figure_type") and bad is None:
            continue  # optional fields
        if field == "currency" and bad == "bad":
            continue  # a three-letter code; "us dollar" is tested below
        with pytest.raises(ValueError):
            seed._observation_key(row.model_copy(update={field: bad}))
    with pytest.raises((TypeError, ValueError)):
        seed._observation_key(bad)


@pytest.mark.parametrize("currency", ["us dollar", "US", ""])
def test_observation_key_rejects_malformed_currency(currency):
    row = seed.RIG_DAY_RATES[0].model_copy(update={"currency": currency})
    with pytest.raises(ValueError):
        seed._observation_key(row)


def test_only_real_basis_years_distinguish_observations():
    row = seed.RIG_DAY_RATES[0]
    nominal = row.model_copy(
        update={"year": np.int32(row.year), "basis_year": np.int32(2000)}
    )
    real = nominal.model_copy(update={"price_basis": PriceBasis.REAL})
    other = real.model_copy(update={"basis_year": np.int32(2001)})
    assert seed._observation_key(row) == seed._observation_key(nominal)
    assert seed._observation_key(real) != seed._observation_key(other)


@pytest.mark.parametrize("missing", [44511, 73775, 455000, 416000])
def test_reseed_restores_distinct_observation_from_same_source(offline_seed, missing):
    _, tmp_path, rows = offline_seed
    path = tmp_path / seed.TIMESERIES_CSV
    row = next(
        r
        for r in rows
        if r.component
        in (CostComponent.RIG_DAY_RATE_JACKUP, CostComponent.RIG_DAY_RATE_SEMI)
        and r.value == missing
    )
    rows.remove(row)
    write_timeseries_csv(rows, path)
    assert seed.main() == 0
    assert read_timeseries_csv(path).count(row) == 1


def test_distinct_fixture_does_not_replace_missing_seed(offline_seed):
    _, tmp_path, rows = offline_seed
    path = tmp_path / seed.TIMESERIES_CSV
    component = CostComponent.RIG_DAY_RATE_SEMI
    enabler = next(r for r in rows if r.component == component and r.value == 455000)
    rows.remove(enabler)
    spitsbergen = enabler.model_copy(
        update={"value": 396000, "quoted_text": "396,000", "notes": "Spitsbergen"}
    )
    write_timeseries_csv([*rows, spitsbergen], path)

    assert seed.main() == 0
    result = read_timeseries_csv(path)
    means = annual_means(
        result, component, figure_types=FIXTURE_LENS, region="North Sea"
    )
    assert means[2026] == pytest.approx((455000 + 416000 + 396000) / 3)
    assert result.count(enabler) == result.count(spitsbergen) == 1
    assert seed.main() == 0
    assert read_timeseries_csv(path) == result


@pytest.mark.parametrize(
    "edit",
    [
        {
            "provenance": Provenance.TODO,
            "value": None,
            "quoted_text": None,
            "page_reference": None,
        },
        {"provenance": Provenance.ASSUMED, "notes": "Assumed rate for testing"},
    ],
)
def test_unsourced_row_does_not_replace_sourced_seed(offline_seed, edit):
    _, tmp_path, rows = offline_seed
    path = tmp_path / seed.TIMESERIES_CSV
    component = CostComponent.RIG_DAY_RATE_JACKUP
    standard = next(r for r in rows if r.component == component and r.value == 44511)
    held = standard.model_copy(update=edit)
    rows[rows.index(standard)] = held
    write_timeseries_csv(rows, path)

    assert seed.main() == 0
    result = read_timeseries_csv(path)
    assert annual_means(result, component)[2004] == (44511 + 73775) / 2
    assert result.count(held) == result.count(standard) == 1
    assert seed.main() == 0
    assert read_timeseries_csv(path) == result


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
@pytest.mark.parametrize(
    "component", [CostComponent.RIG_DAY_RATE_JACKUP, CostComponent.INDEX_CPI]
)
def test_nonfinite_rate_is_refused_before_writing(offline_seed, value, component):
    _, tmp_path, rows = offline_seed
    path = tmp_path / seed.TIMESERIES_CSV
    index = next(i for i, row in enumerate(rows) if row.component == component)
    rows[index] = rows[index].model_copy(update={"value": value})
    write_timeseries_csv(rows, path)
    original = path.read_bytes()
    with pytest.raises(ValueError, match="finite"):
        seed.main()
    assert path.read_bytes() == original


# Transocean February 2016 Fleet Status Report, page 5: one table row per
# segment quotes four distinct quarterly averages for 2016.
QUARTERS = {
    "harsh_environment": (361000, 335000, 346000, 384000),
    "benign": (320000, 221000, 242000, 267000),
}


@pytest.mark.parametrize(
    "segment, missing, held_rate",
    [("harsh_environment", 361000, 221000), ("benign", 221000, 361000)],
    ids=["harsh-q1", "deepwater-q2"],
)
def test_other_quarters_of_one_quote_do_not_replace_missing_seed(
    offline_seed, segment, missing, held_rate
):
    _, tmp_path, rows = offline_seed
    path = tmp_path / seed.TIMESERIES_CSV
    component = CostComponent.RIG_DAY_RATE_SEMI
    seeds = {
        r.segment: r
        for r in rows
        if r.component == component and r.year == 2016 and r.region == "global"
    }
    assert {s: r.value for s, r in seeds.items()} == {
        "harsh_environment": 361000,
        "benign": 221000,
    }
    added = [
        seeds[name].model_copy(
            update={
                "value": np.int32(rate),
                "page_reference": f"p. 5, 2016 Q{q}",
                "notes": f"Q{q} 2016 {name} average.",
            }
        )
        for name, rates in QUARTERS.items()
        for q, rate in enumerate(rates, start=1)
        if rate != seeds[name].value
    ]
    rows = [r for r in rows if r is not seeds[segment]] + added
    write_timeseries_csv(rows, path)

    for _ in range(2):
        assert seed.main() == 0
        result = read_timeseries_csv(path)
        assert len(result) == len(rows) + 1
        assert result.count(seeds[segment]) == 1
        assert [r.value for r in result if r == seeds[segment]] == [missing]
        assert any(r.value == held_rate for r in result)
        means = annual_means(result, component, region="global")
        assert (
            means[2016] == sum(QUARTERS["harsh_environment"] + QUARTERS["benign"]) / 8
        )


# Transocean February 2026 Fleet Status Report, page 21: separate Australian
# firm periods. Equinox Sep-Nov 2026 shares the $540,000 rate of the one-well
# option seed, but its quote and page identify another fixture.
AUSTRALIA_FIXTURES = [
    ("Transocean Equinox", 540000, "Sep-26 | Nov-26"),
    ("Transocean Endurance", 390000, "Endurance first period"),
    ("Transocean Endurance", 419000, "Endurance second period"),
]


@pytest.mark.parametrize("rate_type", [int, np.int32, float])
def test_same_rate_distinct_fixture_does_not_replace_missing_seed(
    offline_seed, rate_type
):
    _, tmp_path, rows = offline_seed
    path = tmp_path / seed.TIMESERIES_CSV
    component = CostComponent.RIG_DAY_RATE_SEMI
    option = next(
        r
        for r in rows
        if r.component == component and r.year == 2026 and r.region == "Australia"
    )
    assert option.value == 540000
    added = [
        option.model_copy(
            update={
                "value": rate_type(rate),
                "quoted_text": f"{rig} | semi | Australia | {period} | {rate:,}",
                "page_reference": f"p. 21, {rig}, {period}",
                "notes": f"{rig} firm period.",
            }
        )
        for rig, rate, period in AUSTRALIA_FIXTURES
    ]
    rows = [r for r in rows if r is not option] + added
    write_timeseries_csv(rows, path)

    for _ in range(2):
        assert seed.main() == 0
        result = read_timeseries_csv(path)
        assert len(result) == len(rows) + 1
        assert result.count(option) == 1
        means = annual_means(
            result, component, figure_types=FIXTURE_LENS, region="Australia"
        )
        assert means[2026] == (390000 + 419000 + 540000 + 540000) / 4
