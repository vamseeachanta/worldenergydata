"""Join Sodir FactPages by NPDID for historical field development comparisons."""

from __future__ import annotations

from datetime import date

import pandas as pd

from .processors import FieldProcessor

MONEY_YEAR = 2025
CARRIER = "prfNpdidInformationCarrier"

# A facility inventory can show subsea equipment without identifying its host.
_SURFACE = {
    "FPSO": "fpso",
    "SEMISUB": "semisub_fps",
    "TLP": "tlp",
    "SPAR": "spar",
    "JACKET": "fixed_jacket",
    "CONDEEP": "concrete_gravity",
    "JACK-UP": "jack_up",
    "MONOTOWER": "monotower",
}
_SUBSEA = {"MULTI WELL TEMPLATE", "SINGLE WELL TEMPLATE", "SUBSEA STRUCTURE"}


def _host_kind(group: pd.DataFrame) -> str | None:
    kinds = group.fclKind.astype("string").str.split().str[0].map(_SURFACE)
    processing = group.fclFunctions.astype("string").str.contains(
        "PROCESSING", na=False
    )
    hosts = set(kinds[processing].dropna()) or set(kinds.dropna())
    if hosts:
        return next(iter(hosts)) if len(hosts) == 1 else "mixed_surface"
    if group.fclKind.isin(_SUBSEA).any():
        return "subsea_only"
    return None


def _check_key(table: pd.DataFrame, *columns: str) -> None:
    if table[list(columns)].isna().any().any():
        raise ValueError(f"missing key in {columns}")
    if table.duplicated(list(columns)).any():
        raise ValueError(f"duplicate key in {columns}")


def _field_attributes(
    field_ids: pd.Index,
    reserves: pd.DataFrame,
    facilities: pd.DataFrame,
    production: pd.DataFrame,
) -> pd.DataFrame:
    _check_key(reserves, "fldNpdidField", "fldVersion")
    _check_key(facilities, "fclNpdidFacility")
    _check_key(production, CARRIER, "prfYear")
    # Never substitute a prior edition for a missing current estimate.
    latest = reserves.loc[reserves.fldVersion == reserves.fldVersion.max()].set_index(
        "fldNpdidField"
    )
    attributes = pd.DataFrame(index=field_ids)
    attributes["reserves_version"] = latest.fldVersion
    attributes["reserves_as_of"] = pd.to_datetime(
        latest.fldDateOffResEstDisplay, format="%d.%m.%Y"
    ).dt.strftime("%Y-%m-%d")
    attributes["recoverable_million_sm3_oe_hindsight"] = latest.fldRecoverableOE
    attributes["recoverable_mmboe_hindsight"] = (
        latest.fldRecoverableOE * FieldProcessor.SM3_TO_BARRELS
    )
    producing = production.loc[production.prfPrdOeNetMillSm3 > 0]
    attributes["first_production_year"] = producing.groupby(CARRIER).prfYear.min()
    linked = facilities.loc[facilities.fclBelongsToKind == "FIELD"]
    attributes["water_depth_m"] = (
        linked.loc[linked.fclWaterDepth > 0]
        .groupby("fclBelongsToS")
        .fclWaterDepth.median()
    )
    attributes["host_kind"] = pd.Series(
        {key: _host_kind(group) for key, group in linked.groupby("fclBelongsToS")}
    )
    return attributes


def _totals(history: pd.DataFrame, first_production: pd.Series) -> pd.DataFrame:
    grouped = history.groupby("field_id")
    result = grouped.year.agg(first="min", last="max", rows="size")
    result["gap_years"] = result["last"] - result["first"] + 1 - result.rows
    result["first_spend_year"] = (
        history.loc[history.nominal_mnok > 0].groupby("field_id").year.min()
    )
    cutoff = first_production.reindex(result.index) + 3
    early = history.loc[history.year <= history.field_id.map(cutoff)].groupby(
        "field_id"
    )
    # Require observations all the way to the inclusive cutoff. A short history
    # or a gap is not evidence of zero spend in the missing years.
    complete = early.size().reindex(result.index) == cutoff - result["first"] + 1
    for column in ("nominal_mnok", "real_mnok"):
        result[f"to_date_{column}"] = grouped[column].agg(lambda s: s.sum(skipna=False))
        result[f"through_plus3_{column}"] = (
            early[column].agg(lambda s: s.sum(skipna=False)).where(complete)
        )
    return result.drop(columns=["first", "rows"]).rename(
        columns={"last": "last_investment_year"}
    )


def build_tables(
    investment: pd.DataFrame,
    reserves: pd.DataFrame,
    facilities: pd.DataFrame,
    production: pd.DataFrame,
    cpi: dict[int, float],
    *,
    read_on: date,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return one row per investment field and one per published field-year.

    Every investment row needs a field number, a year and a nonblank name.
    """
    _check_key(investment, CARRIER, "prfYear")
    names = investment[[CARRIER, "prfInformationCarrier"]].drop_duplicates()
    # A name is nonblank text. Treat anything else (blank, NaN, None, numbers,
    # booleans, dates, timedeltas) as missing, then refuse conflicts.
    name = names.prfInformationCarrier
    text = name.where(name.map(lambda v: isinstance(v, str) and bool(v.strip())))
    _check_key(names.assign(prfInformationCarrier=text), *names.columns)
    _check_key(names, CARRIER)
    fields = names.set_index(CARRIER).rename_axis("field_id").sort_index()
    fields = fields.rename(columns={"prfInformationCarrier": "field_name"})
    attributes = _field_attributes(fields.index, reserves, facilities, production)
    fields = fields.join(attributes, validate="one_to_one")

    annual = investment[[CARRIER, "prfYear", "prfInvestmentsMillNOK"]].copy()
    annual.columns = ["field_id", "year", "nominal_mnok"]
    annual = annual.sort_values(["field_id", "year"], ignore_index=True)
    # The export includes all-zero years out to 2100. Retain the original
    # rows for audit, without using them to complete a development window.
    active = annual.nominal_mnok.abs().gt(0) & annual.year.lt(read_on.year)
    annual["in_history"] = annual.year <= annual.loc[active, "year"].max()
    annual["cpi"] = annual.year.map(cpi)
    if MONEY_YEAR not in cpi or any(value <= 0 for value in cpi.values()):
        raise ValueError("annual CPI must be positive and include the money year")
    annual["real_mnok"] = (annual.nominal_mnok * cpi[MONEY_YEAR] / annual.cpi).where(
        annual.in_history
    )
    totals = _totals(annual.loc[annual.in_history], fields.first_production_year)
    fields = fields.join(totals, validate="one_to_one")
    for column in (
        "reserves_version",
        "first_production_year",
        "first_spend_year",
        "last_investment_year",
        "gap_years",
    ):
        fields[column] = fields[column].astype("Int64")
    for frame in (fields, annual):
        frame["money_year"] = MONEY_YEAR
        frame["read_on"] = read_on.isoformat()
    return fields.reset_index(), annual
