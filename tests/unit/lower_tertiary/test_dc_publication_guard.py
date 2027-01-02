"""Published D&C day tables must name their basis (issue #1076, acceptance 1).

Synthetic, offline fixtures only. Intensity previews stay exempt: they write
only to a separate output and are never published.
"""

import csv
import datetime as dt
import sys

import numpy as np
import pandas as pd
import pytest

from tests.unit.lower_tertiary.test_dc_provenance import (  # noqa: F401
    REPO,
    load_script,
    offline,
    patch_inputs,
    publisher,
    remove_source_labels,
    synthetic_inputs,
    write_rows,
)

SCRIPTS = REPO / "scripts" / "lower_tertiary"
LABELLED_VINTAGE = (
    "api12,dev,category,drill_v30,compl_v30,drill_wed,compl_wed,d_drill,d_compl,"
    "spud_wed,basis,basis_v30,basis_wed,pnd_days,days_status\n"
    "100,Anchor,unchanged,0,0,0,0,0,0,,synthetic rule a,synthetic rule a,"
    "synthetic rule a,,no_war_activity\n"
    "101,Anchor,servicing_accrual,3,1,3,2,0,1,,synthetic rule b,synthetic rule b,"
    "synthetic rule b,1,war_covered\n"
)


def guard():
    sys.path.insert(0, str(REPO / "scripts"))
    from lower_tertiary.dc_provenance import require_published_basis

    return require_published_basis


@pytest.mark.parametrize("basis", ["synthetic rule", "mixed"])
def test_recorded_or_mixed_basis_is_publishable(basis):
    guard()([{"drill": 3, "compl": 2, "basis": basis}])


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [{"drill": 3, "compl": 2}],
        [{"drilling_days": np.int32(3)}],
        [{"d_drill": 0, "basis": "rule"}, {"d_drill": 1}],
    ],
    ids=["empty", "no-basis", "int32-days-no-basis", "one-row-missing"],
)
def test_unlabelled_day_rows_are_refused(rows):
    with pytest.raises(ValueError, match="basis"):
        guard()(rows)


@pytest.mark.parametrize(
    "basis",
    [
        None,
        "",
        "   ",
        "unavailable",
        float("nan"),
        pd.NA,
        True,
        np.bool_(True),
        np.int32(1),
        1 + 2j,
        dt.datetime(2026, 1, 1),
        dt.timedelta(days=1),
        np.ma.masked,
    ],
)
def test_malformed_basis_values_are_refused(basis):
    with pytest.raises(ValueError, match="basis"):
        guard()([{"drill": 3, "basis": basis}])


def _vintage(inputs, labelled):
    if labelled:
        inputs[2].write_text(LABELLED_VINTAGE, encoding="utf-8")


@pytest.mark.parametrize(
    "script",
    [
        "build_wo_per_well_dc.py",
        "build_dc_drilldown.py",
    ],
)
@pytest.mark.parametrize("unlabelled", ["source", "vintage"])
def test_builders_refuse_unlabelled_publication(
    monkeypatch, tmp_path, synthetic_inputs, script, unlabelled  # noqa: F811
):
    mod = load_script(SCRIPTS / script)
    if unlabelled == "source":
        remove_source_labels(synthetic_inputs[0])
        _vintage(synthetic_inputs, labelled=True)
    patch_inputs(monkeypatch, mod, synthetic_inputs)
    if hasattr(mod, "SLUG"):
        monkeypatch.setitem(mod.SLUG, "Anchor", "anchor")
        monkeypatch.setitem(mod.STATUS, "Anchor", ("synthetic", "synthetic"))
    output = tmp_path / "published.out"
    with pytest.raises(ValueError, match="basis"):
        mod.main(["--output", str(output)])
    assert not output.exists()


@pytest.mark.parametrize("script", ["build_wo_per_well_dc.py", "build_dc_drilldown.py"])
def test_builders_publish_labelled_tables(
    monkeypatch, tmp_path, synthetic_inputs, script  # noqa: F811
):
    mod = load_script(SCRIPTS / script)
    _vintage(synthetic_inputs, labelled=True)
    patch_inputs(monkeypatch, mod, synthetic_inputs)
    if hasattr(mod, "SLUG"):
        monkeypatch.setitem(mod.SLUG, "Anchor", "anchor")
        monkeypatch.setitem(mod.STATUS, "Anchor", ("synthetic", "synthetic"))
    output = tmp_path / "published.out"
    mod.main(["--output", str(output)])
    assert "synthetic rule a" in output.read_text(encoding="utf-8")


def test_dataset_publisher_refuses_unlabelled_tables_before_staging(monkeypatch):
    mod = load_script(REPO / "scripts" / "hf_export" / "publish_dc_days_to_hf.py")
    tables = {
        "dc_development_summary": pd.DataFrame({"dc_days_wed": [5], "basis": ["r"]}),
        "dc_bores": pd.DataFrame({"drilling_days": [3], "completion_days": [2]}),
        "dc_vintage_diff": pd.DataFrame({"d_drill": [0], "basis": ["r"]}),
    }
    monkeypatch.setattr(mod, "build_tables", lambda **_: tables)

    def staged(*args, **kwargs):
        raise AssertionError("staging reached")

    monkeypatch.setattr(mod.tempfile, "mkdtemp", staged)
    with pytest.raises(ValueError, match="basis"):
        mod.main(["--dry-run"])


@pytest.mark.parametrize("consumer", ["listing", "drilldown", "dataset"])
@pytest.mark.parametrize("index,side", [(0, "v30"), (-1, "wed")])
def test_each_present_vintage_needs_its_own_basis(
    monkeypatch, synthetic_inputs, consumer, index, side  # noqa: F811
):
    rows = list(csv.DictReader(LABELLED_VINTAGE.splitlines()))
    rows[index][f"basis_{side}"] = ""
    write_rows(synthetic_inputs[2], rows)
    if consumer == "dataset":
        load = publisher(monkeypatch, synthetic_inputs).build_tables
    else:
        script, loader = {
            "listing": ("build_wo_per_well_dc.py", "load_vintage_diff"),
            "drilldown": ("build_dc_drilldown.py", "load_payload"),
        }[consumer]
        module = load_script(SCRIPTS / script)
        patch_inputs(monkeypatch, module, synthetic_inputs)
        load = getattr(module, loader)
    with pytest.raises(ValueError, match=f"basis_{side}"):
        load()


@pytest.mark.parametrize("present,absent", [("v30", "wed"), ("wed", "v30")])
@pytest.mark.parametrize("metric", ["drill", "compl"])
def test_only_absent_vintage_can_have_blank_basis(present, absent, metric):
    validate = load_script(SCRIPTS / "dc_provenance.py").validate_vintage_row
    row = next(csv.DictReader(LABELLED_VINTAGE.splitlines()))
    row["category"] = f"{present}_only"
    row[f"basis_{absent}"] = ""
    row[f"{metric}_{present}"] = np.int32(1)
    row[f"{metric}_{absent}"] = np.int32(0)
    validate(row)
    row[f"{metric}_{absent}"] = np.int32(1)
    with pytest.raises(ValueError, match="absent"):
        validate(row)


@pytest.mark.parametrize(
    "changes",
    [
        {"category": "unknown"},
        {"category": "wed_only"},
        {"category": "v30_only"},
        {"category": None},
        {"category": np.bool_(False)},
        {"category": np.ma.masked},
        {"category": float("nan")},
        {"days_status": ""},
        {"pnd_days": "-1"},
        {"pnd_days": True},
        {"basis": " mixed ", "basis_v30": " mixed ", "basis_wed": " mixed "},
    ],
)
def test_invalid_vintage_provenance_refused(changes):
    validate = load_script(SCRIPTS / "dc_provenance.py").validate_vintage_row
    row = next(csv.DictReader(LABELLED_VINTAGE.splitlines()))
    with pytest.raises(ValueError):
        validate({**row, **changes})


@pytest.mark.parametrize("column", ["category", "drill_v30", "compl_wed"])
def test_incomplete_labelled_vintage_schema_refused(column):
    validate = load_script(SCRIPTS / "dc_provenance.py").validate_vintage_row
    row = next(csv.DictReader(LABELLED_VINTAGE.splitlines()))
    with pytest.raises(ValueError, match=column):
        validate({key: value for key, value in row.items() if key != column})
