"""Core screen: BHP estimate → gradient tiers → field ranking → validation gate.

Tier semantics (on the estimated-BHP gradient, psi/ft):

- ``normal``                     >= hydrostatic_normal_min (0.433 default)
- ``mildly_underpressured``      [mild_underpressure_min, hydrostatic_normal_min)
- ``severely_underpressured``    <  mild_underpressure_min
- ``near_vacuum`` flag           shut-in wellhead pressure below ~50 psia,
  the West Panhandle vacuum-operations regime.

The screen works on each well's earliest observation as the best available
virgin-pressure proxy, and carries the source ``era`` label (virgin/depleted)
so depleted-era programs are never silently presented as virgin pressure.
"""

from __future__ import annotations

import argparse
import json
from datetime import MAXYEAR, MINYEAR
from decimal import Decimal, Inexact, localcontext
from numbers import Integral, Real
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from worldenergydata.analysis.underpressured_screen.observations import (
    FLUID_GAS,
    FLUID_NOT_EVALUATED,
    FLUID_OIL,
    load_observations,
)
from worldenergydata.common.observation_dates import has_calendar_date

TIER_NORMAL = "normal"
TIER_MILD = "mildly_underpressured"
TIER_SEVERE = "severely_underpressured"

# 16 Tex. Admin. Code 3.79, items (11)(B) and (18): a well producing one barrel
# or more of oil per 100,000 cubic feet of gas is an oil well; above that ratio
# it is a gas well. https://www.law.cornell.edu/regulations/texas/16-Tex-Admin-Code-SS-3-79
# classify_fluid applies it exactly, in decimal, as 100 Mcf per barrel.
GAS_WELL_MIN_GOR_SCF_PER_BBL = 100_000.0
_GAS_WELL_MIN_MCF_PER_BBL = Decimal(GAS_WELL_MIN_GOR_SCF_PER_BBL) / 1000


_PRESSURE_KINDS = {
    "BHP_measured",
    "BHP_calc",
    "WHP_shut_in",
    "WHP_flowing_tubing",
    "WHP_casing",
    "WHP_flowing_tubing_initial_test",
    "WHP_casing_initial_test",
}


def load_config(config_path: str | Path) -> dict:
    with Path(config_path).open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _positive_number(value: object) -> float:
    if not isinstance(value, (Real, Decimal)) or isinstance(
        value, (bool, np.timedelta64)
    ):
        return np.nan
    number = float(value)
    return number if np.isfinite(number) and number > 0 else np.nan


def _positive_setting(settings: dict, key: str) -> float:
    number = _positive_number(settings.get(key))
    if np.isnan(number):
        raise ValueError(f"{key} must be finite and positive")
    return number


def _gradient_limits(tiers: dict) -> tuple[float, float]:
    normal = _positive_setting(tiers, "hydrostatic_normal_min")
    mild = _positive_setting(tiers, "mild_underpressure_min")
    if mild >= normal:
        raise ValueError("mild_underpressure_min must be below hydrostatic_normal_min")
    return normal, mild


def estimate_bhp(observations: pd.DataFrame, settings: dict) -> pd.DataFrame:
    """Add ``bhp_psia_est`` and ``bhp_gradient_psi_ft``.

    Shut-in wellhead readings get the average-temperature-and-z static gas-column
    correction; measured BHP and non-shut-in WHP values pass through unchanged.
    Invalid measurements or unsupported kinds yield NOT_EVALUATED. Pressure
    and depth must be finite positive real numbers; booleans, timedeltas,
    text, None and NaN are refused, including in categorical columns.
    """
    frame = observations.copy()
    # Empty and all-null loader columns may be object-typed, and a one-value
    # Parquet partition may be categorical. _positive_number refuses booleans,
    # timedeltas, text, None, NaN and non-positive values; mapping and casting
    # to float gives an ordinary float Series on the source index.
    depth = frame["reference_depth_ft"].map(_positive_number).astype(float)
    pressure = frame["pressure_psia"].map(_positive_number).astype(float)
    frame["pressure_psia"] = pressure
    kind = frame["pressure_kind"].astype("string").str.strip()
    frame["pressure_kind"] = kind
    is_shut_in_whp = kind.eq("WHP_shut_in").fillna(False)
    gas_sg = _positive_setting(settings, "gas_sg")
    z = _positive_setting(settings, "z_avg")
    temperature = _positive_setting(settings, "t_avg_rankine")
    with np.errstate(over="ignore"):
        multiplier = np.exp(0.01875 * gas_sg * depth / (z * temperature))
        bhp = pressure.where(~is_shut_in_whp, pressure * multiplier)
        gradient = bhp / depth
    usable = kind.isin(_PRESSURE_KINDS) & np.isfinite(bhp) & np.isfinite(gradient)
    frame["bhp_psia_est"] = bhp.where(usable)
    frame["bhp_gradient_psi_ft"] = gradient.where(usable)
    frame["bhp_method"] = np.where(
        is_shut_in_whp, "static_gas_column_avg_zt", "as_reported"
    )
    frame.loc[~usable, "bhp_method"] = "NOT_EVALUATED"
    return frame


def classify_tiers(frame: pd.DataFrame, tiers: dict) -> pd.DataFrame:
    frame = frame.copy()
    normal, mild = _gradient_limits(tiers)
    gradient = frame["bhp_gradient_psi_ft"]
    frame["pressure_tier"] = np.select(
        [
            gradient >= normal,
            gradient >= mild,
            gradient.notna(),
        ],
        [TIER_NORMAL, TIER_MILD, TIER_SEVERE],
        default=None,
    )
    frame["near_vacuum"] = (frame["pressure_kind"] == "WHP_shut_in") & (
        frame["pressure_psia"] < _positive_setting(tiers, "near_vacuum_whp_psia")
    )
    if "bhp_method" in frame:
        not_evaluated = frame["bhp_method"].eq("NOT_EVALUATED")
        frame.loc[not_evaluated, "pressure_tier"] = "NOT_EVALUATED"
        frame.loc[not_evaluated, "near_vacuum"] = False
    return frame


def classify_fluid(frame: pd.DataFrame) -> pd.DataFrame:
    """Add ``fluid_class``: gas well, oil well or NOT_EVALUATED.

    Accepted input domain:

    - ``source_fluid_class`` (optional column): null (None, NaN, NA) or
      exactly the text ``gas_well`` or ``oil_well``. A non-null value wins
      over the rates. Any other value (booleans, numbers, masked entries,
      timedeltas, datetimes, other text such as ``"GAS_WELL"``) raises
      ``ValueError``.
    - ``gas_mcf_per_day`` and ``oil_bbl_per_day`` (optional columns): finite,
      non-negative Python ints and floats, other ``numbers.Real`` values, and
      NumPy integer and float scalars. Booleans (Python, NumPy and bool
      columns), complex numbers, text, datetimes, timedeltas
      (``np.timedelta64`` included), None, NaN, NA, masked entries,
      infinities and numbers too large for a float are not rates; they, a
      missing column and a test with neither gas nor oil give NOT_EVALUATED.

    The rates decide by 16 TAC 3.79 items (11)(B) and (18): more than
    100,000 scf of gas per barrel (gas with no oil included) is a gas well;
    one barrel or more per 100,000 scf is an oil well. The test is
    ``gas_mcf > 100 * oil_bbl``, done exactly in decimal on each rate's
    shortest decimal form, so a test exactly on the limit (230 Mcf with
    2.3 bbl) is an oil well whatever the binary rounding of the product.
    """
    frame = frame.copy()
    gas_mcf = _rate_values(frame, "gas_mcf_per_day")
    oil_bbl = _rate_values(frame, "oil_bbl_per_day")
    fluid = pd.Series(
        [_fluid_from_rates(gas, oil) for gas, oil in zip(gas_mcf, oil_bbl)],
        index=frame.index,
        dtype=object,
    )
    if "source_fluid_class" in frame:
        source = frame["source_fluid_class"]
        given = ~source.isna()
        valid = source.map(
            lambda value: isinstance(value, str) and value in (FLUID_GAS, FLUID_OIL)
        )
        if bool((given & ~valid).any()):
            raise ValueError(
                f"source_fluid_class must be null, {FLUID_GAS!r} or {FLUID_OIL!r}"
            )
        fluid = fluid.where(~given, source)
    frame["fluid_class"] = fluid
    return frame


def _fluid_from_rates(gas_mcf: Decimal | None, oil_bbl: Decimal | None) -> str:
    """Class one test from exact decimal rates (None means not a rate)."""
    if gas_mcf is None or oil_bbl is None or (gas_mcf == 0 and oil_bbl == 0):
        return FLUID_NOT_EVALUATED
    # 100,000 scf/bbl = 100 Mcf/bbl. A float rate has at most 309 integer
    # digits, so 400 digits hold the product exactly; Inexact is trapped so
    # a rounded product could never pass silently.
    with localcontext() as context:
        context.prec = 400
        context.traps[Inexact] = True
        limit_mcf = oil_bbl * _GAS_WELL_MIN_MCF_PER_BBL
    return FLUID_GAS if gas_mcf > limit_mcf else FLUID_OIL


def _rate_values(frame: pd.DataFrame, column: str) -> list[Decimal | None]:
    """Each rate as an exact Decimal of its shortest decimal form, else None.

    ``np.timedelta64`` subclasses ``np.signedinteger`` and so passes an
    ``isinstance`` test on ``Real`` (and on ``np.integer``); NumPy scalars
    are therefore held to integer or float dtype kinds. NumPy floats keep
    their own shortest form (``np.float32(2.3)`` is 2.3, not
    2.299999952316284). Numbers too large for a float become None.
    """
    if column not in frame or pd.api.types.is_bool_dtype(frame[column].dtype):
        return [None] * len(frame)
    return [_rate(value) for value in frame[column].array]


def _rate(value: object) -> Decimal | None:
    if not isinstance(value, Real) or isinstance(value, (bool, np.bool_)):
        return None
    if isinstance(value, np.generic) and value.dtype.kind not in "iuf":
        return None
    try:
        as_float = float(value)
    except (OverflowError, TypeError, ValueError):
        return None
    if not np.isfinite(as_float) or as_float < 0:
        return None
    if isinstance(value, (int, np.integer)):
        return Decimal(int(value))
    if isinstance(value, np.floating):
        return Decimal(str(value))
    return Decimal(repr(as_float))


def _identified(keys: pd.Series) -> pd.Series:
    return keys.astype("string").str.strip().ne("").fillna(False)


def earliest_per_well(frame: pd.DataFrame) -> pd.DataFrame:
    """Select the earliest usable observation for each identified well.

    Input is a DataFrame with well_key, test_year and bhp_gradient_psi_ft.
    Screened rows need a finite gradient and an integral calendar year.
    Within a year, source priority precedes the optional test date. Accept
    complete calendar dates (including timestamps and text) and eight-digit
    integral YYYYMMDD numbers. A numeric offset must be ±HH, ±HHMM or ±HH:MM
    with minutes 00–59 (``has_calendar_date``); a malformed offset such as
    -05:60 counts as invalid. A trailing zone comment cannot change the
    numeric offset. Missing or invalid dates sort last and leave
    the year and priority usable even when the entire column is missing.
    """
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("Expected a pressure observation DataFrame")
    gradient = frame["bhp_gradient_psi_ft"]
    # Python 3.12 datetime: MINYEAR = 1 and MAXYEAR = 9999. _positive_number
    # refuses booleans, timedeltas, text, None and NaN; categorical columns
    # are mapped by value and cast to float before comparison.
    years = frame["test_year"].map(_positive_number).astype(float)
    valid = (
        _identified(frame["well_key"])
        & gradient.notna()
        & ~gradient.isin([np.inf, -np.inf])
        & years.between(MINYEAR, MAXYEAR)
        & years.eq(years.round())
    )
    usable = frame[valid].copy()
    usable["test_year"] = years[valid].astype(int)
    sort_columns = ["well_key", "test_year"]
    if "screen_observation_priority" in usable:
        sort_columns.append("screen_observation_priority")
    if "test_date" in usable:
        sort_columns.append("test_date")

    def sort_key(column):
        if column.name == "test_date":
            dates = []
            for value in column.array:
                if has_calendar_date(value):
                    # The full timestamp passed validation. Keep its offset
                    # without letting pandas interpret a comment as local time.
                    if isinstance(value, str):
                        value = value.partition("(")[0].rstrip()
                    dates.append(value)
                    continue
                # A null can promote YYYYMMDD integers to floats. Only strip
                # the decimal part of an exact integer, never round a date.
                number = _rate(value)
                if number is not None and number == number.to_integral_value():
                    digits = str(int(number))
                    dates.append(digits if len(digits) == 8 else None)
                else:
                    dates.append(None)
            return pd.to_datetime(dates, format="mixed", errors="coerce", utc=True)
        return column

    ordered = usable.sort_values(sort_columns, key=sort_key)
    return ordered.drop_duplicates("well_key", ignore_index=True)


def rank_fields(wells: pd.DataFrame, settings: dict) -> pd.DataFrame:
    grouped = wells.groupby(wells["field"].fillna("(unmatched)"))
    ranking = grouped.agg(
        well_count=("well_key", "nunique"),
        median_gradient_psi_ft=("bhp_gradient_psi_ft", "median"),
        p10_gradient_psi_ft=("bhp_gradient_psi_ft", lambda s: s.quantile(0.1)),
        p90_gradient_psi_ft=("bhp_gradient_psi_ft", lambda s: s.quantile(0.9)),
        near_vacuum_wells=("near_vacuum", "sum"),
        earliest_test_year=("test_year", "min"),
        states=("state", lambda s: ",".join(sorted(s.dropna().unique()))),
        era=("era", lambda s: ",".join(sorted(s.dropna().unique()))),
    ).reset_index()
    if "fluid_class" in wells:
        fluid = wells["fluid_class"]
        counts = (
            pd.DataFrame(
                {
                    "field": wells["field"].fillna("(unmatched)"),
                    "evaluated": fluid.isin([FLUID_GAS, FLUID_OIL]),
                    "gas": fluid.eq(FLUID_GAS),
                }
            )
            .groupby("field")[["evaluated", "gas"]]
            .sum()
        )
        evaluated = ranking["field"].map(counts["evaluated"]).astype(int)
        gas = ranking["field"].map(counts["gas"]).astype(float)
        ranking["fluid_evaluated_wells"] = evaluated
        ranking["gas_well_share"] = (gas / evaluated).where(evaluated > 0)
    ranking = ranking[ranking["well_count"] >= settings["min_wells_per_field"]]
    return ranking.sort_values("well_count", ascending=False).reset_index(drop=True)


def apply_field_tier(ranking: pd.DataFrame, tiers: dict) -> pd.DataFrame:
    ranking = ranking.copy()
    normal, mild = _gradient_limits(tiers)
    gradient = ranking["median_gradient_psi_ft"]
    ranking["field_tier"] = np.select(
        [
            gradient >= normal,
            gradient >= mild,
            gradient.notna(),
        ],
        [TIER_NORMAL, TIER_MILD, TIER_SEVERE],
        default=None,
    )
    return ranking


def run_validation_gate(ranking: pd.DataFrame, gate: dict) -> dict:
    """The screen must recover the known analogs in the top 10 by well count,
    classified at the required tier — otherwise the run fails loudly."""
    top10 = ranking.head(10)
    results = {}
    for field in gate["required_fields_in_top10"]:
        row = top10[top10["field"] == field]
        present = not row.empty
        tier_ok = present and row["field_tier"].iloc[0] == gate["required_tier"]
        results[field] = {"in_top10": present, "tier_ok": bool(tier_ok)}
    passed = all(r["in_top10"] and r["tier_ok"] for r in results.values())
    return {"passed": passed, "fields": results}


def run_participation_gate(wells: pd.DataFrame, gate: dict) -> dict:
    """Verify configured state/source participation without tier claims."""
    results = {}
    for state, rules in gate.get("required_states", {}).items():
        state_wells = wells[(wells["state"] == state) & _identified(wells["well_key"])]
        minimum = rules.get("min_wells", 1)
        if (
            not isinstance(minimum, Integral)
            or isinstance(minimum, (bool, np.timedelta64))
            or minimum < 0
        ):
            raise ValueError("min_wells must be a non-negative integer")
        min_wells = int(minimum)
        well_count = int(state_wells["well_key"].nunique())
        results[state] = {
            "well_count": well_count,
            "min_wells": min_wells,
            "passed": well_count >= min_wells,
        }
    return {
        "passed": all(item["passed"] for item in results.values()),
        "states": results,
    }


def build_screen_summary(
    wells: pd.DataFrame,
    ranking: pd.DataFrame,
    validation_gate: dict,
    participation_gate: dict,
    load_summary: dict,
) -> dict:
    """Report configured gate results without upgrading source qualification."""
    for name, gate in (
        ("validation_gate", validation_gate),
        ("participation_gate", participation_gate),
    ):
        if not isinstance(gate.get("passed"), bool):
            raise ValueError(f"{name}.passed must be a boolean")
    tier_counts = wells["pressure_tier"].value_counts().to_dict()
    summary = {
        "screening_status": (
            "pass"
            if validation_gate["passed"] and participation_gate["passed"]
            else "fail"
        ),
        "screening_scope": (
            "Configured validation and participation gates only; does not establish "
            "measured virgin bottom-hole pressure, coverage beyond configured "
            "requirements, or commercial viability."
        ),
        "wells_screened": int(len(wells)),
        "tier_counts": {k: int(v) for k, v in tier_counts.items()},
        "near_vacuum_wells": int(wells["near_vacuum"].sum()),
        "fields_ranked": int(len(ranking)),
        "median_gradient_psi_ft": _median_gradient(wells),
        "validation_gate": validation_gate,
        "participation_gate": participation_gate,
        "era_note": _unique_values(wells["era"]),
        "state_counts": _counts(wells["state"]),
        "source_counts": _counts(wells["source_name"]),
        "input_row_counts": load_summary.get("input_row_counts", {}),
        "loaded_row_counts": load_summary.get("loaded_row_counts", {}),
        "source_warnings": load_summary.get("source_warnings", {}),
    }
    if "fluid_class" in wells:
        summary["fluid_class_counts"] = _counts(wells["fluid_class"])
    return summary


def run_screen(config_path: str | Path) -> dict:
    config = load_config(config_path)
    observations, load_summary = load_observations(config["inputs"])
    enriched = classify_fluid(
        classify_tiers(
            estimate_bhp(observations, config["bhp_estimate"]), config["tiers"]
        )
    )
    wells = earliest_per_well(enriched)
    ranking = apply_field_tier(
        rank_fields(wells, config["field_ranking"]), config["tiers"]
    )
    gate = run_validation_gate(ranking, config["validation_gate"])
    participation_gate = run_participation_gate(
        wells, config.get("participation_gate", {})
    )
    summary = build_screen_summary(
        wells, ranking, gate, participation_gate, load_summary
    )

    out_dir = Path(config["output"]["base_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    _parquet_safe_frame(wells).to_parquet(out_dir / "well_screen_earliest.parquet")
    _parquet_safe_frame(ranking).to_parquet(
        out_dir / "underpressured_field_ranking.parquet"
    )
    (out_dir / "screen_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )

    if not gate["passed"]:
        raise RuntimeError(f"Validation gate failed: {gate['fields']}")
    if not participation_gate["passed"]:
        raise RuntimeError(f"Participation gate failed: {participation_gate['states']}")
    return summary


def _counts(series: pd.Series) -> dict:
    counts = series.dropna().value_counts().to_dict()
    return {str(key): int(value) for key, value in counts.items()}


def _median_gradient(wells: pd.DataFrame) -> float | None:
    median = wells["bhp_gradient_psi_ft"].median()
    if pd.isna(median):
        return None
    return round(float(median), 4)


def _unique_values(series: pd.Series) -> list[str]:
    return sorted(str(value) for value in series.dropna().unique().tolist())


def _parquet_safe_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Normalize optional object metadata columns before parquet serialization."""
    result = frame.copy()
    for column in result.select_dtypes(include=["object"]).columns:
        if column.endswith("_date"):
            parsed = pd.to_datetime(result[column], errors="coerce")
            if int(parsed.notna().sum()) == int(result[column].notna().sum()):
                result[column] = parsed
                continue
        result[column] = result[column].map(_nullable_text).astype("string")
    return result


def _nullable_text(value: object) -> str | None:
    if pd.isna(value):
        return None
    return str(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Under-pressured screen (#710)")
    parser.add_argument("--config", default="config/underpressured_screen.yml")
    args = parser.parse_args()
    print(json.dumps(run_screen(args.config), indent=2))


if __name__ == "__main__":
    main()
