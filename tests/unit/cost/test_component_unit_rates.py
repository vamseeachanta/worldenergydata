"""Check the public inputs and arithmetic of the #1922 cost observations."""

from pathlib import Path

import pytest

from worldenergydata.cost.timeseries.dataset import read_timeseries_csv
from worldenergydata.cost.timeseries.schema import FigureType, Provenance

TABLE = Path("data/modules/cost/curated/cost_component_timeseries.csv")


@pytest.fixture(scope="module")
def observations():
    return read_timeseries_csv(TABLE)


@pytest.mark.parametrize(
    "component,start,source,values",
    [
        ("steel_plate", 2017, "pub5455", (857, 1061, 1091, 1059, 1318, 1775)),
        ("line_pipe_welded", 2019, "pub5598", (984, 779, 1106, 1569, 1269)),
    ],
)
def test_import_unit_values(observations, component, start, source, values):
    rows = [r for r in observations if r.component == component]
    assert [r.year for r in rows] == list(range(start, start + len(values)))
    for row, raw in zip(rows, values, strict=True):
        assert row.unit == "usd_per_tonne" and row.currency == "USD"
        assert row.figure_type is FigureType.MARKET_AVERAGE
        assert row.value == round(raw * 1000 / 907.18474, 2)
        assert source in row.source_url and "Table I-" in row.page_reference
        assert f"{raw:,}" in row.quoted_text


@pytest.mark.parametrize(
    "component,denominator,awards",
    [
        (
            "installation_per_km",
            "km",
            {
                "GranMorgu": (1900, 190),
                "Kaombo": (3500, 300),
                "Mariner": (170, 39),
                "Gulf of Thailand": (45, 70),
                "Fram": (55, 10.6),
                "Danish pipeline bundle": (55, 2.2),
                "Martin Linge": (800, 73),
                "Filanovsky": (134, 20),
                "Knarr": (400, 4.5),
                "Lianzi": (600, 43),
            },
        ),
        (
            "subsea_package_per_tree",
            "tree",
            {
                "Laggan-Tormore": (210, 9),
                "Vigdis North-East": (75, 4),
                "Petrobras frame balance": (125, 32),
                "Petrobras initial call-off": (900, 78),
                "Petrobras second call-off": (500, 49),
                "Angola Block 17 option": (36, 4),
                "CLOV": (520, 36),
                "Tyrihans": (39, 2),
                "Johan Sverdrup": (1300, 13),
                "Svalin": (400, 2),
            },
        ),
        ("floating_production_unit", "tonne", {"Moho Nord": (1300, 62000)}),
    ],
)
def test_nominal_awards(observations, component, denominator, awards):
    rows = [r for r in observations if r.component == component]
    assert len(rows) == len(awards)
    assert {r.segment for r in rows} == set(awards)
    for row in rows:
        millions, quantity = awards[row.segment]
        currency = "NOK" if row.segment in {"Svalin", "Johan Sverdrup"} else "USD"
        assert row.currency == currency and row.basis_year == row.year
        assert row.unit == f"{currency.lower()}_per_{denominator}"
        assert row.value == round(millions * 1_000_000 / quantity, 2)
        assert row.figure_type is FigureType.SINGLE_FIXTURE
        assert row.provenance is Provenance.SOURCED
        assert row.page_reference and "/" in row.notes


def test_no_charter_rates_inferred_from_lump_sums(observations):
    for component in ("vessel_day_rate_heavy_lift", "vessel_day_rate_pipelay"):
        gaps = [
            r
            for r in observations
            if r.component == component and r.provenance is Provenance.TODO
        ]
        assert gaps and all(r.source_url and r.notes and r.value is None for r in gaps)
