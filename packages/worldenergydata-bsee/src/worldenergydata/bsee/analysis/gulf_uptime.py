"""Calendar exposure for US Gulf API12 wells with oil or gas production."""

from __future__ import annotations

from decimal import Decimal

import numpy as np
import pandas as pd

from worldenergydata.bsee.analysis.drilling_intensity import _valid_number
from worldenergydata.bsee.analysis.intervention.well_inventory_by_band import (
    BAND_LABELS,
    classify_modu_band,
)
from worldenergydata.bsee.analysis.uptime import (
    _LOW_CONFIDENCE_MISSING_FRACTION,
    compute_uptime,
)
from worldenergydata.bsee.data.utils.api_well_normalizer import (
    normalize_api_well_number,
)

API = "API_WELL_NUMBER"

# Selected months of Gulf disruptions. The exclusion is a sensitivity only.
# See data/modules/bsee/gulf_uptime/README.md for the sources and scope.
STORMS = {
    "2005-08": "Katrina",
    "2005-09": "Rita",
    "2008-09": "Gustav and Ike",
    "2012-08": "Isaac",
    "2017-08": "Harvey",
    "2017-10": "Nate",
    "2018-10": "Michael",
    "2019-07": "Barry",
    "2020-08": "Marco and Laura",
    "2020-09": "Sally",
    "2020-10": "Delta and Zeta",
    "2021-08": "Ida",
    "2022-09": "Ian",
    "2024-09": "Francine and Helene",
}


def _api12(values):
    # Numeric ZIP readers drop the initial 0 on Alabama and California APIs.
    api = normalize_api_well_number(values)
    if not api.str.fullmatch(r"(?:\d{12}|[14]\d{10})", na=False).all():
        raise ValueError("expected a 12-digit API well number")
    return api.str.zfill(12)


def _well_info(boreholes, reports):
    bore = boreholes.set_index(_api12(boreholes[API]), verify_integrity=True)
    flags = reports.SUBSEA_COMPLETION_FLAG.astype("string").str.strip().str.upper()
    completed = reports.BOREHOLE_STAT_CD.eq("COM")
    yes = flags.eq("YES").fillna(False)
    height = pd.to_numeric(reports.SUBSEA_TREE_HEIGHT_AML, errors="coerce")
    evidence = (
        pd.DataFrame(
            {
                "dry": completed & flags.eq("NO").fillna(False),
                "subsea": completed & yes,
                "wet_warning": yes | height.gt(0),
            }
        )
        .groupby(_api12(reports[API]))
        .any()
    )
    info = bore[["REGION_CODE", "UNDWTR_COMP_STUB", "WATER_DEPTH"]].join(
        evidence, how="outer"
    )
    info["depth_band"] = info.WATER_DEPTH.map(classify_modu_band).fillna("unknown")
    stub = info.UNDWTR_COMP_STUB.isin(["C", "D"])
    reported = info.subsea.fillna(False)
    wet = stub | reported
    dry = info.dry.fillna(False)
    conflict = dry & (stub | info.wet_warning.fillna(False))
    info["tree"] = "unlabelled"
    info.loc[wet & ~dry, "tree"] = "subsea"
    info.loc[dry & ~conflict, "tree"] = "dry"
    info["tree_basis"] = "insufficient"
    info.loc[dry | reported, "tree_basis"] = "eor"
    info.loc[stub, "tree_basis"] = "borehole"
    info.loc[stub & reported, "tree_basis"] = "both"
    info.loc[conflict, "tree_basis"] = "conflict"
    lease = bore.get("SURF_LEASE_NUMBER", pd.Series(dtype="string"))
    info["surface_lease"] = lease.astype("string").str.strip().replace("", pd.NA)
    return info[["REGION_CODE", "depth_band", "tree", "tree_basis", "surface_lease"]]


def well_months(production):
    """Collapse OGOR-A rows by API12 and timezone-free month-start timestamp.

    Supply a DataFrame with API12 identifiers and naive month starts.
    Oil, gas and days accept finite nonnegative reals or numeric CSV text.
    Text must represent zero exactly to count as zero. Days must be whole
    and fit the month. Invalid measurements are unknown. A valid positive
    volume still establishes production.
    """
    if not isinstance(production, pd.DataFrame):
        raise TypeError("expected an OGOR-A DataFrame")
    date = production["date"]
    if (
        not pd.api.types.is_datetime64_dtype(date)
        or date.isna().any()
        or not date.dt.is_month_start.all()
        or not date.eq(date.dt.normalize()).all()
    ):
        raise ValueError("invalid OGOR-A production month")

    measurements = production[
        ["MON_O_PROD_VOL", "MON_G_PROD_VOL", "DAYS_ON_PROD"]
    ].copy()
    for column, values in measurements.items():
        # Keep ordinary numeric archive columns vectorized. In mixed columns
        # reject booleans and durations before pandas can turn them into counts.
        if values.dtype.kind not in "iuf":
            values = values.map(
                lambda v: v if isinstance(v, str) or _valid_number(v) else np.nan
            )
        numbers = pd.to_numeric(values, errors="coerce").astype(float)
        # Float conversion can turn nonzero text into zero or fractional
        # days into whole days. Check those candidates against the source.
        if values.dtype.kind not in "iuf":
            check = numbers.between(0, 31 if column == "DAYS_ON_PROD" else 0)
            exact = values[check].map(lambda v: Decimal(v) if isinstance(v, str) else v)
            numbers.loc[check] = numbers[check].where(exact.eq(numbers[check]))
        measurements[column] = numbers.where(np.isfinite(numbers) & numbers.ge(0))
    oil = measurements.MON_O_PROD_VOL
    gas = measurements.MON_G_PROD_VOL
    days = measurements.DAYS_ON_PROD
    produced = oil.gt(0) | gas.gt(0)
    idle = oil.eq(0) & gas.eq(0)
    valid = days.le(date.dt.days_in_month) & days.mod(1).eq(0)
    # Intervals can overlap. Without day dates, the longest interval is
    # the lower bound on the union of days, even for unit allocations.
    rows = pd.DataFrame(
        {
            API: _api12(production[API]),
            "date": date,
            "produced": produced,
            "DAYS_ON_PROD": days.where(valid).where(produced, 0),
            "missing": ~(produced | idle) | (produced & ~valid),
        }
    )
    return rows.groupby([API, "date"], as_index=False).max()


def _calendar(monthly):
    """Expand each well's first through last positive volume, once across years."""
    bounds = monthly[monthly.produced].groupby(API).date.agg(["min", "max"])
    if bounds.empty:
        raise ValueError("no producing Gulf wells")
    months = pd.date_range(bounds["min"].min(), bounds["max"].max(), freq="MS")
    starts = months.get_indexer(bounds["min"])
    lengths = months.get_indexer(bounds["max"]) - starts + 1
    # Repeat only months in each window, avoiding a full wells x dates grid.
    offsets = np.arange(lengths.sum()) - np.repeat(lengths.cumsum() - lengths, lengths)
    index = pd.MultiIndex.from_arrays(
        [bounds.index.repeat(lengths), months[np.repeat(starts, lengths) + offsets]],
        names=[API, "date"],
    )
    panel = monthly.set_index([API, "date"]).reindex(index).reset_index()
    panel["missing"] = panel.missing.ne(False)
    panel["calendar_days"] = panel.date.dt.days_in_month
    panel["year"] = panel.date.dt.year
    return panel


def _long_shut_ins(panel):
    """Find runs in the ordered calendar of aggregated API-months.

    Every interval in an idle month must confirm zero oil and zero gas.
    """
    idle = panel.produced.eq(False) & panel.missing.eq(False)
    runs = (panel[API].ne(panel[API].shift()) | idle.ne(idle.shift())).cumsum()
    return idle & idle.groupby(runs).transform("size").ge(12)


def _rates(panel, keys):
    """Ratio of sums for each well's retained months, including idle years."""
    totals = panel.groupby(keys).agg(
        producing_days=("DAYS_ON_PROD", "sum"), calendar_days=("calendar_days", "sum")
    )
    totals["producing_days"] = totals.producing_days.astype("int64")
    totals["uptime_pct"] = 100 * totals.producing_days / totals.calendar_days
    return totals.reset_index()


def _summary(rates, keys, scenario, *, include_days=False):
    group = rates.groupby(keys, observed=True)
    table = group.uptime_pct.quantile([0.1, 0.5, 0.9]).unstack()
    table.columns = ["p10_pct", "median_pct", "p90_pct"]
    table.insert(0, "wells", group.size())
    table.insert(0, "scenario", scenario)
    table["leases"] = group.surface_lease.nunique()
    table["small_sample"] = table.leases.lt(5)
    if include_days:
        table["producing_days"] = group.producing_days.sum()
        table["calendar_days"] = group.calendar_days.sum()
        table["pooled_pct"] = 100 * table.producing_days / table.calendar_days
    return table.reset_index()


def _first_period(first_month):
    """Separate wells already producing at the start of the observation window."""
    period = pd.cut(
        first_month.str[:4].astype(int),
        bins=[2004, 2009, 2014, 2019, 2024, np.inf],
        labels=["2005-02_to_2009-12", "2010-2014", "2015-2019", "2020-2024", "2025+"],
    ).astype("string")
    return period.mask(first_month.eq("2005-01"), "2005-01")


def _by_depth(rates, scenario):
    # Each well contributes once within a period. The two totals overlap.
    later = rates[rates.first_period.ne("2005-01")]
    groups = pd.concat(
        [
            rates.assign(first_period="all"),
            later.assign(first_period="after_2005-01"),
            rates,
        ],
        ignore_index=True,
    )
    groups["first_period"] = pd.Categorical(
        groups.first_period,
        categories=["all", "after_2005-01", *sorted(rates.first_period.unique())],
    )
    groups["depth_band"] = pd.Categorical(
        groups.depth_band, categories=[*BAND_LABELS, "unknown"]
    )
    return _summary(
        groups, ["first_period", "depth_band", "tree"], scenario, include_days=True
    )


def analyse(production, boreholes, reports):
    """Return well, year-by-band and whole-window tables from loaded BSEE rows."""
    return analyse_months(well_months(production), boreholes, reports)


def analyse_months(monthly, boreholes, reports):
    """Keep the original three-table interface for callers with monthly rows."""
    tables = uptime_tables(monthly, boreholes, reports)
    return tables["wells"], tables["annual"], tables["overall"]


def uptime_tables(monthly, boreholes, reports):
    """Accept pre-aggregated yearly chunks to keep memory use bounded."""
    info = _well_info(boreholes, reports)
    region = monthly[API].map(info.REGION_CODE)
    panel = _calendar(monthly[region.isna() | region.eq("G")])
    # The existing oil_col is a positive-volume gate. Supply oil OR gas.
    base = compute_uptime(
        panel.loc[panel.produced.eq(True), [API, "date", "produced", "DAYS_ON_PROD"]],
        oil_col="produced",
    )
    windows = panel.groupby(API).agg(
        first_month=("date", "min"),
        last_month=("date", "max"),
        months=("date", "size"),
        missing_months=("missing", "sum"),
    )
    for col in ("first_month", "last_month"):
        windows[col] = windows[col].dt.strftime("%Y-%m")
    labels = (
        info[["depth_band", "tree", "tree_basis"]]
        .reindex(windows.index)
        .fillna(
            {
                "depth_band": "unknown",
                "tree": "unlabelled",
                "tree_basis": "insufficient",
            }
        )
    )
    wells = labels.join(windows).join(
        base.set_index(API)[["producing_days", "calendar_days", "uptime_pct"]]
    )
    wells["low_confidence"] = (
        wells.missing_months / wells.months > _LOW_CONFIDENCE_MISSING_FRACTION
    )
    labels["surface_lease"] = info.surface_lease
    labels["first_period"] = _first_period(windows.first_month)
    storms = panel.date.isin(pd.to_datetime(list(STORMS), format="%Y-%m"))
    scenarios = {
        "all": panel,
        "no_storms": panel[~storms],
        "split_12m": panel[~_long_shut_ins(panel)],
    }
    annual, overall, depth = [], [], []
    for name, sample in scenarios.items():
        if sample.empty:
            continue
        years = _rates(sample, [API, "year"]).join(labels, on=API)
        annual.append(_summary(years, ["tree", "depth_band", "year"], name))
        totals = (
            wells[["producing_days", "calendar_days", "uptime_pct"]]
            if name == "all"
            else _rates(sample, [API]).set_index(API)
        )
        rates = totals.join(labels)
        overall.append(_summary(rates, ["tree"], name))
        depth.append(_by_depth(rates, name))
    return {
        "wells": wells.reset_index(),
        "annual": pd.concat(annual, ignore_index=True),
        "overall": pd.concat(overall, ignore_index=True),
        "depth": pd.concat(depth, ignore_index=True),
    }
