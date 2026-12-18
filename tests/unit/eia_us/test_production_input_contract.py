"""Missing, impossible and part-year inputs to the EIA US loaders (#1605).

All records are synthetic.
"""

from math import isnan

import pytest

from worldenergydata.eia_us.international.country_production import (
    CountryProductionLoader,
)
from worldenergydata.eia_us.production.alaska_production import AlaskaProductionLoader
from worldenergydata.eia_us.production.basin_production import BasinProductionLoader

ALASKA = {"period": "2024-02", "field": "F", "crude_bopd": 10.0, "ngl_bopd": 1.0}
BASIN = {
    "period": "2024-02",
    "basin": "B",
    "rig_count": 3,
    "new_well_ip_bopd": 5.0,
    "legacy_decline_bopd": -2.0,
    "total_production_bopd": 100.0,
}
COUNTRY = {"country": "C", "year": 2023, "production_kbd": 7.0}

QUANTITIES = [
    (loader, record, name)
    for loader, record in (
        (AlaskaProductionLoader, ALASKA),
        (BasinProductionLoader, BASIN),
        (CountryProductionLoader, COUNTRY),
    )
    for name in record
    if name not in {"period", "field", "basin", "country", "year"}
]


@pytest.mark.parametrize(("loader", "record", "name"), QUANTITIES)
def test_absent_or_null_quantity_stays_unknown(loader, record, name):
    absent = {key: value for key, value in record.items() if key != name}
    frame = loader().load([absent, {**record, name: None}, {**record, name: 0}])
    assert isnan(frame[name][0]) and isnan(frame[name][1])
    assert frame[name][2] == 0.0


@pytest.mark.parametrize(("loader", "record", "name"), QUANTITIES)
@pytest.mark.parametrize("value", ["nan", "inf", float("inf"), "n/a", ""])
def test_unusable_quantity_is_rejected(loader, record, name, value):
    with pytest.raises(ValueError, match=f"Invalid {name}"):
        loader().load([{**record, name: value}])


@pytest.mark.parametrize(("loader", "record", "name"), QUANTITIES)
def test_only_the_legacy_decline_may_be_negative(loader, record, name):
    records = [{**record, name: -1.0}]
    if name == "legacy_decline_bopd":
        assert loader().load(records)[name][0] == -1.0
    else:
        with pytest.raises(ValueError, match=f"Invalid {name}"):
            loader().load(records)


@pytest.mark.parametrize(
    ("loader", "record", "label"),
    [
        (AlaskaProductionLoader, ALASKA, "field"),
        (BasinProductionLoader, BASIN, "basin"),
        (CountryProductionLoader, COUNTRY, "country"),
        (CountryProductionLoader, COUNTRY, "year"),
    ],
)
def test_missing_label_is_rejected(loader, record, label):
    with pytest.raises(ValueError, match=f"Invalid {label}"):
        loader().load([{**record, label: None}])


@pytest.mark.parametrize(
    ("loader", "record"),
    [(AlaskaProductionLoader, ALASKA), (BasinProductionLoader, BASIN)],
)
@pytest.mark.parametrize("period", [None, "", "2024", "2024-13", "2024-2", 202402])
def test_period_must_be_a_calendar_month(loader, record, period):
    with pytest.raises(ValueError, match="Invalid period"):
        loader().load([{**record, "period": period}])


def test_annual_volume_weights_each_month_by_its_days():
    """Constant 10 and 1 bbl/day over leap year 2024: 366 days."""
    loader = AlaskaProductionLoader()
    frame = loader.load([{**ALASKA, "period": f"2024-{m:02d}"} for m in range(1, 13)])
    assert loader.annual_total(frame).to_dict("records") == [
        {"field": "F", "year": 2024, "months": 12, "crude_bbl": 3660, "ngl_bbl": 366}
    ]


def test_unknown_month_makes_only_its_own_total_unknown():
    loader = AlaskaProductionLoader()
    frame = loader.load(
        [
            {**ALASKA, "period": "2023-01"},
            {**ALASKA, "period": "2023-02", "crude_bopd": None},
            {**ALASKA, "period": "2024-01"},
        ]
    )
    part, other = loader.annual_total(frame).to_dict("records")
    # Hand calculation: 1 x (31 + 28) = 59 bbl NGL; 10 x 31 = 310 bbl crude.
    assert isnan(part["crude_bbl"]) and part["ngl_bbl"] == 59.0
    assert (part["months"], other["months"]) == (2, 1)
    assert other["crude_bbl"] == 310.0


def test_repeated_month_is_not_counted_twice():
    loader = AlaskaProductionLoader()
    with pytest.raises(ValueError, match="Duplicate field/month"):
        loader.annual_total(loader.load([ALASKA, ALASKA]))
