"""Lower Tertiary field economics on public inputs and the engine's stated defaults.

Every input is public or a default written in this repository:

* Production: BSEE OGOR-A monthly oil and gas by lease and well
  (``ogora<YEAR>delimit.txt`` inside
  https://www.data.bsee.gov/Production/Files/ogora<YEAR>delimit.zip).
* Price: monthly WTI from the committed snapshot ``data/wti-monthly.csv``
  (EIA spot series as mirrored by the ``datasets/oil-prices`` project).
* Drilling and completion days: ``reports/lower_tertiary/data/lt_war_dc_days.csv``,
  counted from public BSEE Well Activity Reports.
* Royalty, operating costs, host and SURF capital, rig day rate and discount
  rate: the fields engine's built-in table ``AssumptionsManager(version=
  "source-note-v2")`` (its ``DEFAULT_ASSUMPTIONS`` in the engine's core config).

These are screening defaults, not any operator's costs. Capital is
``HOST_CAPEX + SURF_PER_WELL x producers + (drilling + completion days) x
MODU_LOADED_DAYRATE``. Each bore's rig cost is booked in its spud month, host and
SURF capital at field first oil. Cash flows are monthly; NPV is discounted from the
first non-zero month at the annual rate compounded monthly; MIRR uses the same
rate for finance and reinvestment. Revenue is oil only (gas is reported, not
priced). Per-block and per-well figures are an indicative split: their own
production and revenue, with field capital and fixed opex allocated by oil share.
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from worldenergydata.fieldecon.core.config import AssumptionsManager, normalize_dev_system

PROJECT_ROOT = Path(__file__).resolve().parents[5]
WTI_CSV = PROJECT_ROOT / "data/wti-monthly.csv"
WAR_DC_CSV = PROJECT_ROOT / "reports/lower_tertiary/data/lt_war_dc_days.csv"
ASSUMPTIONS_VERSION = "source-note-v2"

OGOR_COLUMNS = [
    "LEASE_NUMBER", "COMPLETION_NAME", "PRODUCTION_DATE", "DAYS_ON_PROD",
    "PRODUCT_CODE", "MON_O_PROD_VOL", "MON_G_PROD_VOL", "MON_WTR_PROD_VOL",
    "API_WELL_NUMBER", "WELL_STAT_CD", "AREA_CODE_BLOCK_NUM", "OPERATOR_NUM",
    "SORT_NAME", "BOEM_FIELD", "INJECTION_VOLUME", "PROD_INTERVAL_CD",
    "FIRST_PROD_DATE", "UNIT_AGT_NUMBER", "UNIT_ALOC_SUFFIX",
]


@dataclass(frozen=True)
class Basis:
    """Engine defaults for one development system, in USD and USD/bbl."""

    dev_system: str
    royalty: float
    variable_opex_per_bbl: float
    fixed_opex_per_year: float
    host_capex: float
    surf_per_well: float
    rig_rate_per_day: float
    discount_annual: float

    def as_dict(self) -> dict:
        return {
            "assumptions_version": ASSUMPTIONS_VERSION,
            "dev_system": self.dev_system,
            "royalty_rate": self.royalty,
            "variable_opex_usd_per_bbl": self.variable_opex_per_bbl,
            "fixed_opex_usd_per_year": self.fixed_opex_per_year,
            "host_capex_usd": self.host_capex,
            "surf_per_producer_usd": self.surf_per_well,
            "rig_rate_usd_per_day": self.rig_rate_per_day,
            "discount_rate_annual": self.discount_annual,
        }


def basis_for(dev_system: str | None) -> Basis:
    """The engine's stated defaults for ``dev_system`` (tieback15 reads as subsea15)."""
    mgr = AssumptionsManager(version=ASSUMPTIONS_VERSION)
    system = normalize_dev_system(dev_system or "default")
    if system not in set(mgr.assumptions["DEV_SYSTEM"]):
        system = "default"

    def get(name: str) -> float:
        return float(mgr.get(system, name))

    return Basis(
        dev_system=system,
        royalty=get("ROYALTY_RATE"),
        variable_opex_per_bbl=get("VARIABLE_OPEX_$/BBL"),
        fixed_opex_per_year=get("FIXED_OPEX_MM_PER_YEAR") * 1e6,
        host_capex=get("HOST_CAPEX_MM") * 1e6,
        surf_per_well=get("SURF_PER_WELL_MM") * 1e6,
        rig_rate_per_day=get("MODU_LOADED_DAYRATE_MM") * 1e6,
        discount_annual=get("DISCOUNT_RATE_ANNUAL"),
    )


# ---------------------------------------------------------------------------
# inputs
# ---------------------------------------------------------------------------


def _clean(series: pd.Series) -> pd.Series:
    return series.astype(str).str.replace('"', "", regex=False).str.strip()


def load_ogor(raw_dir: Path, leases: set[str], start_year: int, end_year: int) -> pd.DataFrame:
    """OGOR-A rows for ``leases`` from ``ogora<YEAR>delimit.txt`` files.

    Returns columns ``lease, date, oil, gas, api, block``.
    """
    frames = []
    wanted = {lease.upper() for lease in leases}
    for year in range(start_year, end_year + 1):
        path = Path(raw_dir) / f"ogora{year}delimit.txt"
        if not path.exists():
            raise FileNotFoundError(path)
        df = pd.read_csv(path, header=None, names=OGOR_COLUMNS, dtype=str,
                         encoding="latin-1", keep_default_na=False)
        lease = _clean(df["LEASE_NUMBER"]).str.replace(" ", "", regex=False).str.upper()
        df = df[lease.isin(wanted)]
        frames.append(pd.DataFrame({
            "lease": lease[lease.isin(wanted)],
            "date": pd.to_datetime(_clean(df["PRODUCTION_DATE"]), format="%Y%m", errors="coerce"),
            "oil": pd.to_numeric(_clean(df["MON_O_PROD_VOL"]), errors="coerce").fillna(0.0),
            "gas": pd.to_numeric(_clean(df["MON_G_PROD_VOL"]), errors="coerce").fillna(0.0),
            "api": _clean(df["API_WELL_NUMBER"]),
            "block": _clean(df["AREA_CODE_BLOCK_NUM"]),
        }))
    return pd.concat(frames, ignore_index=True)


def load_wti(path: Path = WTI_CSV) -> pd.Series:
    """Monthly WTI (USD/bbl) indexed by month start, from the committed snapshot."""
    df = pd.read_csv(path)
    month = pd.to_datetime(df["Date"]).dt.to_period("M").dt.to_timestamp()
    return pd.Series(df["Price"].astype(float).values, index=month).sort_index()


def load_war_days(path: Path = WAR_DC_CSV) -> dict[str, list[dict]]:
    """Field id -> per-bore rows from the WAR day-count table."""
    out: dict[str, list[dict]] = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            out.setdefault(row["field_id"], []).append(row)
    return out


def _days(value: str) -> float | None:
    return float(value) if value not in (None, "") else None


def bore_rig_days(row: dict) -> float:
    """Drilling + completion WAR days; a phase with no coded week adds nothing."""
    return (_days(row["drilling_days"]) or 0.0) + (_days(row["completion_days"]) or 0.0)


# ---------------------------------------------------------------------------
# cash-flow arithmetic
# ---------------------------------------------------------------------------


def month_floor(ts) -> pd.Timestamp:
    return pd.Timestamp(ts).to_period("M").to_timestamp()


def _monthly_rate(annual: float) -> float:
    return (1.0 + annual) ** (1.0 / 12.0) - 1.0


def npv_trimmed(cf: np.ndarray, annual: float) -> float:
    """NPV discounted to the first non-zero month."""
    nz = np.flatnonzero(np.abs(cf) > 1e-6)
    if not nz.size:
        return 0.0
    c = cf[nz[0]: nz[-1] + 1]
    r = _monthly_rate(annual)
    return float(np.sum(c / (1.0 + r) ** np.arange(c.size)))


def mirr_annual(cf: np.ndarray, annual: float) -> float | None:
    """Annualised MIRR of a monthly series (finance = reinvest = ``annual``)."""
    nz = np.flatnonzero(np.abs(cf) > 1e-6)
    if not nz.size:
        return None
    c = cf[nz[0]: nz[-1] + 1]
    if not (np.any(c > 0) and np.any(c < 0)) or c.size < 2:
        return None
    n = c.size - 1
    r = _monthly_rate(annual)
    t = np.arange(c.size)
    fv = float(np.sum(np.where(c > 0, c, 0.0) * (1.0 + r) ** (n - t)))
    pv = float(np.sum(np.where(c < 0, c, 0.0) / (1.0 + r) ** t))
    if pv >= 0 or fv <= 0:
        return None
    return (1.0 + ((fv / -pv) ** (1.0 / n) - 1.0)) ** 12 - 1.0


def payback_years(cf: np.ndarray) -> float | None:
    nz = np.flatnonzero(np.abs(cf) > 1e-6)
    if not nz.size:
        return None
    cum = np.cumsum(cf[nz[0]:])
    if cum[0] >= 0:
        return None
    hit = np.flatnonzero(cum >= 0)
    return float(hit[0]) / 12.0 if hit.size else None


def _round(value, digits=2):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return round(float(value), digits)


def unit_economics(prod: pd.DataFrame, wti: pd.Series, basis: Basis, *,
                   start: pd.Timestamp, end: pd.Timestamp,
                   capex_events: dict[pd.Timestamp, float],
                   fixed_opex_share: float) -> dict:
    """Monthly cash flow and metrics for one unit (field, block or well).

    ``prod`` carries ``date, oil, gas`` rows already limited to the unit.
    ``capex_events`` maps month -> capital spent (positive USD).
    """
    months = pd.date_range(month_floor(start), month_floor(end), freq="MS")
    g = prod.groupby("date")[["oil", "gas"]].sum().reindex(months, fill_value=0.0)
    price = wti.reindex(months)
    if price.isna().any():
        missing = [m.strftime("%Y-%m") for m in price.index[price.isna()]]
        raise ValueError(f"WTI snapshot lacks months {missing[:3]}...")
    oil = g["oil"].to_numpy(float)
    revenue = oil * price.to_numpy(float)
    producing = oil > 0
    fixed = np.where(producing, basis.fixed_opex_per_year / 12.0 * fixed_opex_share, 0.0)
    ops = revenue * (1.0 - basis.royalty) - oil * basis.variable_opex_per_bbl - fixed
    capex = np.zeros(months.size)
    pos = {m: i for i, m in enumerate(months)}
    for month, amount in capex_events.items():
        capex[pos[month_floor(month)]] += amount
    cf = ops - capex
    return {
        "oil_bbl": _round(oil.sum(), 0),
        "gas_mcf": _round(g["gas"].sum(), 0),
        "revenue_usd": _round(revenue.sum()),
        "royalty_usd": _round(revenue.sum() * basis.royalty),
        "variable_opex_usd": _round(oil.sum() * basis.variable_opex_per_bbl),
        "fixed_opex_usd": _round(fixed.sum()),
        "capex_usd": _round(capex.sum()),
        "net_cashflow_usd": _round(cf.sum()),
        "npv_usd": _round(npv_trimmed(cf, basis.discount_annual)),
        "mirr_annual": _round(mirr_annual(cf, basis.discount_annual), 4),
        "payback_years": _round(payback_years(cf), 2),
        "prod_months": int(producing.sum()),
    }


def field_economics(reg: dict, ogor: pd.DataFrame, wti: pd.Series, bores: list[dict], *,
                    end: pd.Timestamp) -> dict:
    """Field, block and well economics for one registry field on the public basis."""
    basis = basis_for(reg.get("dev_system"))
    leases = {str(x).upper() for x in reg["leases"]}
    first_oil = pd.Timestamp(reg["first_oil"]) if reg.get("first_oil") else None
    prod = ogor[ogor["lease"].isin(leases) & (ogor["oil"] > 0) & (ogor["date"] <= end)]
    if first_oil is not None:
        prod = prod[prod["date"] >= first_oil]
    else:
        prod = prod.iloc[0:0]
    producers = sorted(prod["api"].unique())

    # A bore counts when it was spudded by ``end``; its rig days are then booked.
    rig_days = 0.0
    dnc_events: dict[pd.Timestamp, float] = {}
    spuds = []
    for b in bores:
        days = bore_rig_days(b)
        when = pd.Timestamp(b["spud"]) if b.get("spud") else None
        if not days or when is None or when > end:
            continue
        cost = days * basis.rig_rate_per_day
        rig_days += days
        spuds.append(when)
        dnc_events[month_floor(when)] = dnc_events.get(month_floor(when), 0.0) + cost
    dnc_total = sum(dnc_events.values())
    facilities = (basis.host_capex + basis.surf_per_well * len(producers)) if producers else 0.0
    starts = spuds + ([first_oil] if producers else [])
    start = min(starts) if starts else (first_oil or end)

    field_events = dict(dnc_events)
    if producers:
        m = month_floor(first_oil)
        field_events[m] = field_events.get(m, 0.0) + facilities
    field = unit_economics(prod, wti, basis, start=start, end=end,
                           capex_events=field_events, fixed_opex_share=1.0)
    field.update({
        "dnc_usd": _round(dnc_total), "facilities_usd": _round(facilities),
        "producers": len(producers), "wellbores": len(bores),
        "rig_days": _round(rig_days, 0),
    })

    by_block, by_well = {}, {}
    field_oil = float(prod["oil"].sum())
    capex_total = dnc_total + facilities
    if producers and field_oil > 0:
        for key, group_col, out in (("block", "block", by_block), ("api", "api", by_well)):
            for label, grp in prod.groupby(group_col):
                share = float(grp["oil"].sum()) / field_oil
                r = unit_economics(
                    grp, wti, basis, start=month_floor(first_oil), end=end,
                    capex_events={month_floor(first_oil): capex_total * share},
                    fixed_opex_share=share)
                r["share_pct"] = round(share * 100, 1)
                if key == "api":
                    r["api"] = str(label)
                out[str(label).strip()] = r
    return {"basis": basis.as_dict(), "field": field, "by_block": by_block,
            "by_well": by_well}
