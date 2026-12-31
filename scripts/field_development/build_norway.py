"""Build the Norway field and annual investment tables from public exports."""

from __future__ import annotations

import argparse
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from tempfile import mkdtemp
from urllib.request import urlopen

import numpy as np
import pandas as pd

from worldenergydata.sodir.field_development import _check_key, build_tables

OUTPUT = Path(__file__).resolve().parents[2] / "data/modules/field_development/norway"
FACTPAGES = (
    "https://factpages.sodir.no/public?/Factpages/external/tableview/{}"
    "&rs:Command=Render&rc:Toolbar=false&rc:Parameters=f&IpAddress=not_used"
    "&CultureCode=en&rs:Format=CSV&Top100=false"
)
CPI = (
    "https://data.ssb.no/api/pxwebapi/v2/tables/14711/data?lang=en"
    "&outputFormat=json-stat2&valueCodes%5BTid%5D=*&valueCodes%5BContentsCode%5D=KpiAar"
)

# Derived columns that each source measure feeds. All missing means a broken
# export, never a real state of the Norwegian shelf.
REQUIRED = (
    "reserves_as_of",  # fldDateOffResEstDisplay, latest edition
    "water_depth_m",  # fclWaterDepth
    "host_kind",  # fclKind
    "first_production_year",  # prfPrdOeNetMillSm3
    "to_date_real_mnok",  # prfInvestmentsMillNOK, past nonzero year
)


def parse_cpi(payload: dict) -> dict[int, float]:
    """Read SSB annual averages in JSON-stat position order, skipping nulls."""
    dimensions = payload["dimension"]
    years = dimensions["Tid"]["category"]["index"]
    if dimensions["ContentsCode"]["category"]["index"] != {"KpiAar": 0} or len(
        payload["value"]
    ) != len(years):
        raise ValueError("expected one annual CPI series")
    return {
        int(year): payload["value"][position]
        for year, position in years.items()
        if payload["value"][position] is not None
    }


def _export(table: str) -> pd.DataFrame:
    with urlopen(FACTPAGES.format(table), timeout=60) as response:
        return pd.read_csv(response, encoding="utf-8-sig")


def _folder(folder: str | os.PathLike) -> Path:
    """Accept nonblank text paths, including PathLike[str], without NULs."""
    if isinstance(folder, os.PathLike):
        folder = os.fspath(folder)
    if not isinstance(folder, str) or not folder.strip() or "\0" in folder:
        raise TypeError(f"folder must be a path, not {folder!r}")
    return Path(folder)


def refresh(folder: str | os.PathLike) -> None:
    """Refresh a directory given as a nonblank, NUL-free str or PathLike[str].

    Require a positive, finite CPI series and each FactPages measure as a
    column of finite integers or floats. Individual blanks, signed amounts and
    zeros are valid. Every column in ``REQUIRED`` must keep at least one value
    after the build. Require positive current volume at published precision.
    Keep saved investment keys, historical CPI years and at least the saved
    reserve edition. Allow one newly blank field per monitored column.
    """
    folder = _folder(folder)
    read_on = datetime.now(timezone.utc).date()
    with urlopen(CPI, timeout=60) as response:
        cpi = parse_cpi(json.load(response))
    measures = {
        "field_investment_yearly": "prfInvestmentsMillNOK",
        "field_reserves": "fldRecoverableOE",
        "facility_fixed": "fclWaterDepth",
        "field_production_yearly": "prfPrdOeNetMillSm3",
    }
    tables = {name: _export(name) for name in measures}
    # An outage or a changed query can return a header without records. Stop
    # before writing, so the saved snapshot is never replaced by empty tables.
    empty = [name for name, table in tables.items() if table.empty]
    if empty or not cpi:
        raise ValueError(f"no records in {empty or ['CPI']}; snapshot kept")
    kinds = pd.api.types
    if any(
        not (kinds.is_integer(value) or kinds.is_float(value)) or not np.isfinite(value)
        for value in cpi.values()
    ):
        raise ValueError("invalid annual CPI; snapshot kept")
    for name, column in measures.items():
        values = tables[name].get(column)
        if (
            values is None
            or not (kinds.is_integer_dtype(values) or kinds.is_float_dtype(values))
            or not np.isfinite(values.dropna()).all()
        ):
            raise ValueError(f"missing or invalid {column}; snapshot kept")
    if "fldDateOffResEstDisplay" not in tables["field_reserves"]:
        raise ValueError("missing fldDateOffResEstDisplay; snapshot kept")
    fields, annual = build_tables(*tables.values(), cpi, read_on=read_on)
    # Validate the values that will actually appear in the CSV.
    fields = fields.round(6)
    lost = [column for column in REQUIRED if fields[column].isna().all()]
    if not fields.recoverable_mmboe_hindsight.gt(0).any():
        lost.append("recoverable_mmboe_hindsight (positive)")
    if lost:
        raise ValueError(f"no values in {lost}; snapshot kept")
    folder.mkdir(parents=True, exist_ok=True)
    fields_path = folder / "fields.csv"
    annual_path = folder / "investment_yearly.csv"
    if annual_path.exists():
        keys = ["field_id", "year"]
        saved = pd.read_csv(annual_path)
        missing = saved.set_index(keys).index.difference(annual.set_index(keys).index)
        if len(missing):
            raise ValueError(
                f"lost {len(missing)} investment field-years; snapshot kept"
            )
        priced_years = saved.loc[saved.in_history & saved.cpi.notna(), "year"]
        if missing_years := set(priced_years).difference(cpi):
            raise ValueError(f"lost CPI for {sorted(missing_years)}; snapshot kept")

    had_fields = fields_path.exists()
    previous = pd.read_csv(fields_path) if had_fields else pd.DataFrame()
    if not previous.empty:
        edition = fields.reserves_version.max()
        saved_edition = previous.reserves_version.max()
        if edition < saved_edition:
            raise ValueError(
                f"reserve edition {edition} predates {saved_edition}; snapshot kept"
            )
        # Compare by field number so new fields cannot hide lost observations.
        columns = [*REQUIRED, "recoverable_mmboe_hindsight"]
        before = previous.set_index("field_id")[columns]
        after = fields.set_index("field_id").reindex(before.index)[columns]
        losses = (before.notna() & after.isna()).sum()
        substantial = losses[losses > 1]
        if not substantial.empty:
            raise ValueError(f"lost coverage {substantial.to_dict()}; snapshot kept")

    # Stage on the destination filesystem so each rename is atomic. Only
    # fields needs a backup: a failed second rename leaves annual untouched.
    stage = Path(mkdtemp(dir=folder, prefix=".norway-"))
    keep_backup = False
    try:
        for frame, path in ((fields, fields_path), (annual.round(6), annual_path)):
            frame.to_csv(stage / path.name, index=False, lineterminator="\n")
        backup = stage / "previous.csv"
        if had_fields:
            shutil.copy2(fields_path, backup)
        os.replace(stage / fields_path.name, fields_path)
        try:
            os.replace(stage / annual_path.name, annual_path)
        except BaseException:
            if not had_fields:
                fields_path.unlink()
                raise
            try:
                os.replace(backup, fields_path)
            except OSError as error:
                keep_backup = True
                raise OSError(
                    f"rollback failed; restore {fields_path} from {backup}"
                ) from error
            raise
    finally:
        if not keep_backup:
            shutil.rmtree(stage)


def held_out_errors(
    fields: pd.DataFrame, target: str = "through_plus3_real_mnok"
) -> pd.DataFrame:
    """Leave each field out of both fits. Return absolute errors as fractions.

    ``fields`` needs a unique, non-missing ``field_id`` and real numeric volume,
    depth and ``target`` columns (NumPy or nullable pandas integers or floats).
    Missing values and values <= 0 drop that field. Boolean, complex, datetime,
    timedelta, text and infinite values are refused. Every holdout needs at
    least three training fields of full rank for the three-term regression.
    """
    if not isinstance(fields, pd.DataFrame):
        raise TypeError("fields must be a DataFrame")
    if not isinstance(target, str) or target not in fields:
        raise ValueError(f"target must name a column, not {target!r}")
    _check_key(fields, "field_id")
    columns = ["recoverable_mmboe_hindsight", "water_depth_m", target]
    arrays = []
    for column in columns:
        series = fields[column]
        kinds = pd.api.types
        if (
            not kinds.is_numeric_dtype(series)
            or kinds.is_bool_dtype(series)
            or kinds.is_complex_dtype(series)
        ):
            raise ValueError(f"{column} must be real numbers, not {series.dtype}")
        # Nullable columns hold pd.NA, which comparisons skip rather than
        # reject. Turn every missing entry into NaN before testing positivity.
        array = series.astype("Float64").to_numpy(dtype=float, na_value=np.nan)
        if np.isinf(array).any():
            raise ValueError(f"{column} has infinite values")
        arrays.append(array)
    values = np.column_stack(arrays)
    keep = (values > 0).all(axis=1)  # NaN > 0 is False
    index = pd.Index(fields.field_id[keep], name="field_id")
    volume, depth, cost = values[keep].T
    design = np.column_stack((np.ones(len(cost)), np.log(volume), np.log(depth)))
    errors = []
    for i in range(len(cost)):
        train = np.arange(len(cost)) != i
        # An empty or collinear training set gives no meaningful fit.
        width = design.shape[1]
        if train.sum() < width or np.linalg.matrix_rank(design[train]) < width:
            raise ValueError(
                f"holding out field {index[i]} leaves {train.sum()} training "
                "fields, too few or collinear for the regression"
            )
        beta = np.linalg.lstsq(design[train], np.log(cost[train]), rcond=None)[0]
        regression = np.exp(design[i] @ beta)
        per_boe = volume[i] * np.median(cost[train] / volume[train])
        errors.append((abs(regression / cost[i] - 1), abs(per_boe / cost[i] - 1)))
    return pd.DataFrame(
        errors, index=index, columns=["regression", "per_boe"], dtype=float
    )


def report(folder: str | os.PathLike) -> None:
    folder = _folder(folder)
    fields = pd.read_csv(folder / "fields.csv")
    annual = pd.read_csv(folder / "investment_yearly.csv")
    matched = fields.query("recoverable_mmboe_hindsight > 0 and water_depth_m > 0")
    producing = matched.dropna(subset=["first_production_year"])
    print(
        f"{len(annual)} investment rows, {len(fields)} fields, {len(matched)} "
        f"with volume and depth, {len(producing)} also with production"
    )
    # Sensitivity check only. Never put a partial subtotal in a full-window column.
    cutoff = producing.set_index("field_id").first_production_year + 3
    observed = annual.in_history & (annual.year <= annual.field_id.map(cutoff))
    subtotals = (
        annual.loc[observed]
        .groupby("field_id")
        .real_mnok.agg(lambda s: s.sum(skipna=False))
    )
    fields["available_real_mnok"] = fields.field_id.map(subtotals)
    for label, errors in (
        ("complete", held_out_errors(fields)),
        ("including incomplete", held_out_errors(fields, "available_real_mnok")),
    ):
        if errors.empty:
            raise ValueError(f"no {label} histories to compare")
        print(
            f"{len(errors)} {label} histories, held-out median absolute "
            f"percentage error {errors.regression.median():.1%} for log regression "
            f"and {errors.per_boe.median():.1%} for median cost per boe"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument(
        "--check", action="store_true", help="report on saved CSVs offline"
    )
    args = parser.parse_args()
    if not args.check:
        refresh(args.output)
    report(args.output)
