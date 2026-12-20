"""PRO-140: repeated production rows are checked in the loaders.

Refs vamseeachanta/worldenergydata#2519. A repeated well and month was summed
twice without a message. Every production loader that feeds a total now uses
``worldenergydata.bsee.data.production_duplicates.check_production_duplicates``:
an exact copy is dropped and counted (``attrs["duplicate_rows_dropped"]``,
warning); the same record key with different values raises ``ValueError``
naming the key and the differing columns. The remaining tests close the
texas_rrc and SODIR rows of docs/audits/dropped-rows-2026-12-20.md that were
left open because #2514 changed their files.

The shared helper is imported inside the tests that need it, so on main each
loader test fails on its own assertion rather than on the import.
"""

from __future__ import annotations

import hashlib
import json
import logging
import pickle
import shutil
from pathlib import Path

import pandas as pd
import pytest

from worldenergydata.bsee.data.production.production_data_sources import (
    ProductionDataFromSources,
)
from worldenergydata.bsee.data.sources.bin.ogor_production_loader import (
    OGOR_COLUMN_NAMES,
    load_all_fields_production,
    to_runner_schema,
)

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[3]
GC478 = (
    ROOT / "examples" / "workflows" / "bsee-production-summary" / "ogora2024_GC478.csv"
)
JULIA = ROOT / "data" / "economics" / "julia_life_to_date"


def _row(month, oil, completion="E001", interval="Q01", api="608054010300"):
    values = dict.fromkeys(OGOR_COLUMN_NAMES, "")
    values.update(
        LEASE_NUMBER="G12345",
        COMPLETION_NAME=completion,
        PRODUCTION_DATE=month,
        DAYS_ON_PROD=30,
        PRODUCT_CODE="O",
        MON_O_PROD_VOL=oil,
        MON_G_PROD_VOL=10.0,
        MON_WTR_PROD_VOL=1.0,
        API_WELL_NUMBER=api,
        SORT_NAME="OPERATOR A",
        BOEM_FIELD="MC807",
        INJECTION_VOLUME=0.0,
        PROD_INTERVAL_CD=interval,
    )
    return [values[name] for name in OGOR_COLUMN_NAMES]


def _frame(rows):
    return pd.DataFrame(rows, columns=OGOR_COLUMN_NAMES)


def _gc478_ogor_frame():
    frame = pd.read_csv(GC478, dtype=str, keep_default_na=False)
    frame = frame.rename(
        columns={
            "PROD_DATE": "PRODUCTION_DATE",
            "OIL_PRODUCTION": "MON_O_PROD_VOL",
            "GAS_PRODUCTION": "MON_G_PROD_VOL",
            "WATER_PRODUCTION": "MON_WTR_PROD_VOL",
        }
    )
    return frame[OGOR_COLUMN_NAMES]


# --- shared helper ---------------------------------------------------------


def test_helper_drops_and_counts_exact_copies(caplog):
    from worldenergydata.bsee.data.production_duplicates import (
        OGOR_RECORD_KEY,
        check_production_duplicates,
    )

    raw = _frame([_row(202401, 100.0), _row(202401, 100.0), _row(202402, 50.0)])
    raw.attrs["unparsed_values"] = {}
    with caplog.at_level(logging.WARNING):
        out = check_production_duplicates(raw, OGOR_RECORD_KEY, source="probe")
    assert list(out.index) == [0, 2]
    assert out.attrs["duplicate_rows_dropped"] == 1
    assert out.attrs["unparsed_values"] == {}
    assert "1 exact duplicate" in caplog.text


def test_helper_raises_on_conflict_naming_key_and_columns():
    from worldenergydata.bsee.data.production_duplicates import (
        OGOR_RECORD_KEY,
        DuplicateProductionError,
        check_production_duplicates,
    )

    raw = _frame([_row(202401, 100.0), _row(202401, 120.0)])
    with pytest.raises(DuplicateProductionError) as info:
        check_production_duplicates(raw, OGOR_RECORD_KEY, source="probe")
    message = str(info.value)
    assert "LEASE_NUMBER='G12345'" in message
    assert "PRODUCTION_DATE=202401" in message
    assert "['MON_O_PROD_VOL']" in message
    assert isinstance(info.value, ValueError)


def test_helper_requires_key_columns():
    from worldenergydata.bsee.data.production_duplicates import (
        check_production_duplicates,
    )

    with pytest.raises(ValueError, match="PROD_INTERVAL_CD"):
        check_production_duplicates(
            pd.DataFrame({"API_WELL_NUMBER": ["1"]}),
            ["API_WELL_NUMBER", "PROD_INTERVAL_CD"],
        )


def test_lease_completion_month_is_not_unique_on_real_ogor_extract():
    # GC478 SS006 reports intervals S01 and S02 in the same month (5 pairs):
    # a lease + completion + month key would merge them; the record key keeps
    # all 35 committed rows.
    from worldenergydata.bsee.data.production_duplicates import (
        OGOR_RECORD_KEY,
        check_production_duplicates,
    )

    raw = _gc478_ogor_frame()
    triple = ["LEASE_NUMBER", "COMPLETION_NAME", "PRODUCTION_DATE"]
    assert int(raw.duplicated(triple).sum()) == 5
    out = check_production_duplicates(raw, OGOR_RECORD_KEY)
    assert len(out) == 35
    assert out.attrs["duplicate_rows_dropped"] == 0


# --- BSEE OGOR .bin loader --------------------------------------------------


def test_runner_schema_drops_exact_copy():
    # Before: the copied row was summed twice (field total 250 instead of 150).
    out = to_runner_schema(
        _frame([_row(202401, 100.0), _row(202401, 100.0), _row(202402, 50.0)])
    )
    assert out["MON_O_PROD_VOL"].sum() == pytest.approx(150.0)
    assert out.attrs["duplicate_rows_dropped"] == 1


def test_runner_schema_keeps_separate_intervals_and_refuses_conflict():
    intervals = to_runner_schema(
        _frame([_row(202401, 100.0, interval="S01"), _row(202401, 0.0, interval="S02")])
    )
    assert len(intervals) == 2
    with pytest.raises(ValueError, match="MON_O_PROD_VOL"):
        to_runner_schema(_frame([_row(202401, 100.0), _row(202401, 120.0)]))


def _write_bin(path, rows):
    # Header-corrupted like the real pickles: the first row becomes the header.
    full = _frame(rows)
    corrupted = pd.DataFrame(full.iloc[1:].values, columns=list(full.iloc[0].values))
    with open(path, "wb") as handle:
        pickle.dump(corrupted, handle)


def test_all_fields_loader_drops_record_repeated_across_yearly_files(tmp_path):
    # The same December 2023 record is in the 2023 and 2024 files.  Before:
    # summed twice, total 1,800 bbl instead of 200 + 300 + 1,000 = 1,500 bbl.
    header = _row(202301, 1.0, completion="HDR")
    _write_bin(
        tmp_path / "ogora2023delimit.bin",
        [header, _row(202311, 200.0), _row(202312, 300.0)],
    )
    _write_bin(
        tmp_path / "ogora2024delimit.bin",
        [header, _row(202312, 300.0), _row(202401, 1000.0)],
    )
    out = load_all_fields_production(data_dir=tmp_path, start_year=2023, end_year=2024)
    assert len(out) == 3
    assert out["MON_O_PROD_VOL"].sum() == pytest.approx(1500.0)
    assert out.attrs["duplicate_rows_dropped"] == 1


def test_all_fields_loader_refuses_conflict_across_yearly_files(tmp_path):
    header = _row(202301, 1.0, completion="HDR")
    _write_bin(tmp_path / "ogora2023delimit.bin", [header, _row(202312, 300.0)])
    _write_bin(tmp_path / "ogora2024delimit.bin", [header, _row(202312, 310.0)])
    with pytest.raises(ValueError, match="across yearly files"):
        load_all_fields_production(data_dir=tmp_path, start_year=2023, end_year=2024)


# --- workflow CSV loader ----------------------------------------------------


def _csv_cfg(tmp_path, files):
    return {
        "Analysis": {"analysis_root_folder": str(tmp_path)},
        "data": {
            "groups": [
                {
                    "label": "gc478",
                    "api12": ["608114078100"],
                    "production": {"files": files},
                }
            ]
        },
    }


def test_csv_loader_drops_file_listed_twice(tmp_path):
    # Before: GC478 SS006 oil read 2,089,330 bbl (twice 1,044,665).
    shutil.copy(GC478, tmp_path / "a.csv")
    groups = ProductionDataFromSources().get_production_from_csv(
        _csv_cfg(tmp_path, ["a.csv", "a.csv"])
    )
    well = groups[0]["608114078100"]
    assert well["MON_O_PROD_VOL"].sum() == pytest.approx(1_044_665.0)
    assert len(well) == 10
    assert well.attrs["duplicate_rows_dropped"] == 10


def test_csv_loader_refuses_conflicting_copy(tmp_path):
    shutil.copy(GC478, tmp_path / "a.csv")
    frame = pd.read_csv(GC478, dtype=str, keep_default_na=False)
    frame.loc[frame["OIL_PRODUCTION"] == "440297", "OIL_PRODUCTION"] = "440298"
    frame.to_csv(tmp_path / "b.csv", index=False)
    with pytest.raises(ValueError, match="MON_O_PROD_VOL"):
        ProductionDataFromSources().get_production_from_csv(
            _csv_cfg(tmp_path, ["a.csv", "b.csv"])
        )


# --- OGOR zip/bin API12 loader ---------------------------------------------


def test_api12_bin_loader_drops_record_repeated_across_bins(tmp_path):
    from worldenergydata.bsee.data.sources.zip.production_data import (
        GetProdDataFromZip,
    )

    rows = [_row("202401", "100"), _row("202402", "50")]
    for name in ("ogora2024a.bin", "ogora2024b.bin"):
        with open(tmp_path / name, "wb") as handle:
            pickle.dump(_frame(rows), handle)

    class _Paths:
        def get_library_filepath(self, cfg, src_relative_location_flag=False):
            return str(tmp_path)

    loader = GetProdDataFromZip()
    loader._wwy = _Paths()
    cfg = {"parameters": {"filepath": {"production": {"bin": str(tmp_path)}}}}
    well = loader.get_data_by_api12_array(cfg, ["608054010300"])["608054010300"]
    assert len(well) == 2
    assert pd.to_numeric(well["MON_O_PROD_VOL"]).sum() == pytest.approx(150.0)


# --- lower-tertiary life-to-date loader -------------------------------------


def _append_ogor_row(dataset, line):
    sources_path = dataset / "sources.json"
    sources = json.loads(sources_path.read_text())
    source = next(f for f in sources["files"] if f["path"] == "raw/ogora2016.csv")
    path = dataset / source["path"]
    path.write_bytes(path.read_bytes() + line)
    source["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    source["record_count"] += 1
    source["source_row_numbers"].append(source["source_row_numbers"][0])
    sources_path.write_text(json.dumps(sources))


def _producing_line():
    lines = (JULIA / "raw" / "ogora2016.csv").read_bytes().splitlines(keepends=True)
    return next(
        line for line in lines if b'"O"' in line and b'"000000000"' not in line[40:60]
    )


def test_life_to_date_drops_exact_copy(tmp_path):
    from worldenergydata.lower_tertiary.life_to_date import load_verified

    dataset = tmp_path / "data"
    shutil.copytree(JULIA, dataset)
    _append_ogor_row(dataset, _producing_line())
    monthly, _, _ = load_verified(dataset)
    original, _, _ = load_verified(JULIA)
    assert monthly.attrs["duplicate_rows_dropped"] == 1
    assert monthly["oil_bbl"].sum() == pytest.approx(original["oil_bbl"].sum())
    assert original.attrs["duplicate_rows_dropped"] == 0


def test_life_to_date_refuses_conflicting_copy(tmp_path):
    from worldenergydata.lower_tertiary.life_to_date import load_verified

    dataset = tmp_path / "data"
    shutil.copytree(JULIA, dataset)
    fields = _producing_line().decode().rstrip("\n").split(",")
    fields[5] = '"000000001"'
    _append_ogor_row(dataset, (",".join(fields) + "\n").encode())
    with pytest.raises(ValueError, match="MON_O_PROD_VOL"):
        load_verified(dataset)


# --- small-operator screen OGOR input --------------------------------------


def test_screen_input_drops_exact_copy_and_keeps_intervals(tmp_path):
    from worldenergydata.analysis.small_operator_screen.ogor_input import (
        read_ogor_csv,
        screen_data_from_ogor,
    )

    rows = [
        _row("202401", "100", interval="S01"),
        _row("202401", "40", interval="S02"),
        _row("202401", "100", interval="S01"),
    ]
    for row in rows:
        row[OGOR_COLUMN_NAMES.index("OPERATOR_NUM")] = "00001"
        row[OGOR_COLUMN_NAMES.index("FIRST_PROD_DATE")] = "20200101"
    path = tmp_path / "ogor.csv"
    _frame(rows).to_csv(path, header=False, index=False)
    frame = read_ogor_csv(path)
    assert frame.attrs["duplicate_rows_dropped"] == 1
    data = screen_data_from_ogor(frame, "2024-01")
    assert data["wells"][0]["production"] == [{"month": "2024-01", "oil_bbl": 140.0}]


# --- BSEE run-ledger pilot metrics -----------------------------------------


def test_pilot_metrics_ignore_exact_copy_and_refuse_conflict():
    from worldenergydata.workflow_api.bsee_pilot import compute_metrics

    data = GC478.read_bytes()
    lines = data.splitlines(keepends=True)
    producing = next(line for line in lines if b",SS001,202401," in line)
    api = ["608114068000"]
    assert compute_metrics(data + producing, api) == compute_metrics(data, api)
    conflict = producing.replace(b",402181,", b",402182,")
    with pytest.raises(ValueError, match="OIL_PRODUCTION"):
        compute_metrics(data + conflict, api)


# --- texas_rrc (rows left open for #2514) -----------------------------------


def test_texas_processor_refuses_thousands_separator():
    from worldenergydata.texas_rrc.processors.production_processor import (
        ProductionProcessor,
    )

    frame = pd.DataFrame(
        {
            "district": ["08", "08"],
            "production_date": ["202401", "202402"],
            "oil_production": ["1,234", "10"],
            "gas_production": ["", "60"],
        }
    )
    with pytest.raises(ValueError, match="oil_production has 1 unparseable"):
        ProductionProcessor().process(frame, validate=False)
    # The record path skips the record and counts it as invalid (with a
    # warning) instead of reading 1,234 bbl as 0.
    records = [{"district": "08", "oil_production": "1,234"}]
    processor = ProductionProcessor()
    assert processor.process(records, validate=False) == []
    assert processor._records_invalid == 1
    frame["oil_production"] = ["1234", "10"]
    out = ProductionProcessor().process(frame, validate=False)
    assert out["oil_production"].sum() == pytest.approx(1244.0)
    assert out["gas_production"].tolist() == [0.0, 60.0]


def test_texas_monthly_and_annual_totals_count_undated_rows():
    from worldenergydata.texas_rrc.processors.production_processor import (
        ProductionProcessor,
    )

    frame = pd.DataFrame(
        {
            "production_date": ["2024-01", None, "2024-02"],
            "oil_production": [100.0, 40.0, 50.0],
            "gas_production": [0.0, 6.0, 0.0],
        }
    )
    monthly = ProductionProcessor().aggregate_monthly(frame)
    assert monthly["oil_production"].sum() == pytest.approx(150.0)
    assert monthly.attrs["dropped_rows"] == {
        "rows": 1,
        "reason": "missing production_date",
        "oil_production": 40.0,
        "gas_production": 6.0,
    }
    annual = ProductionProcessor().aggregate_annual(frame)
    assert annual.attrs["dropped_rows"]["rows"] == 1


def test_texas_atlas_refuses_thousands_separator():
    from worldenergydata.texas_rrc.production_atlas.atlas import (
        normalize_production_frame,
    )

    frame = pd.DataFrame(
        {
            "district": ["08"],
            "lease_number": ["1001"],
            "year": [2024],
            "month": [1],
            "oil_production": ["1,234"],
            "gas_production": ["0"],
        }
    )
    with pytest.raises(ValueError, match="oil_production"):
        normalize_production_frame(frame)


def test_texas_portfolio_counts_refuse_thousands_separator():
    from worldenergydata.texas_rrc.architecture_portfolio.models import (
        summarize_architecture_classes,
    )

    queue = pd.DataFrame(
        {
            "architecture_signal_class": ["a", "a"],
            "opportunity_score": [1.0, 2.0],
            "active_well_count": ["1,234", "5"],
        }
    )
    with pytest.raises(ValueError, match="active_well_count"):
        summarize_architecture_classes(queue)


# --- SODIR datasets (row left open for #2514) -------------------------------


def test_sodir_production_dataset_counts_unreadable_dates():
    from worldenergydata.sodir.datasets import DatasetGenerator

    production = pd.DataFrame(
        {
            "field_id": [1, 1],
            "production_date": ["2024-01-01", "2024-13-45"],
            "oil_production": [10.0, 20.0],
        }
    )
    out = DatasetGenerator().create_production_dataset(
        production, pd.DataFrame({"field_id": [1]})
    )
    assert out.attrs["unparsed_values"] == {"production_date": 1}


def test_sodir_summary_statistics_count_missing_group_key():
    from worldenergydata.sodir.datasets import DatasetGenerator

    frame = pd.DataFrame({"field": ["A", None, "A"], "oil": [1.0, 2.0, 3.0]})
    summary = DatasetGenerator().create_summary_statistics(frame, ["field"], ["oil"])
    assert summary["oil_sum"].sum() == pytest.approx(4.0)
    assert summary.attrs["dropped_rows"]["rows"] == 1
