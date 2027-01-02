"""Synthetic normalized BSEE observations with hand-counted releases."""

import hashlib
import json

import pytest

from worldenergydata.hse.enforcement_charts import export_enforcement
from worldenergydata.reporting.chart_bundle import validate_chart_bundle


def inputs(folder, amounts, *, change=None):
    entries = []
    for name, body in {
        "incs.csv": (
            "bsee_incident_id,incident_date,violation_type,inc_count,operator\n"
            "i1,2022-04-01,warning,8,Hidden Co\n"
            "i2,2022-04-02,warning,5,Hidden Co\n"
        ),
        "penalties.csv": (
            "incident_id,incident_date,penalty_amount,operator_name\n"
            "previous,2021-01-01,999.99,Hidden Co\n"
            + "".join(
                f"{i},2022-03-03,{amount},Hidden Co\n"
                for i, amount in enumerate(amounts)
            )
        ),
    }.items():
        if change and change[0] == name:
            body = body.replace(change[1], change[2], 1)
        data = body.encode()
        (folder / name).write_bytes(data)
        entries.append(
            dict(
                file=name,
                sha256=hashlib.sha256(data).hexdigest(),
                size_bytes=len(data),
                downloaded_at="2023-01-02T00:00:00Z",
                url="https://example.org/" + name,
                http_status=200,
            )
        )
    (folder / "manifest.json").write_text(
        json.dumps(dict(source_kind="synthetic", files=entries))
    )


def test_paired_releases_hide_small_year_and_preserve_cents(tmp_path):
    inputs(tmp_path, ["0.10", "0.20", "0", "90", "10"])
    out = tmp_path / "results"
    export_enforcement(tmp_path, out)
    inc = validate_chart_bundle(out / "incs.json")
    assert inc.series[0].values == (13,)
    count = validate_chart_bundle(out / "penalties.json")
    amount = validate_chart_bundle(out / "penalty_amount.json")
    assert count.x_values == (2021, 2022)
    assert count.series[0].values == (None, 5)
    assert amount.series[0].values == (None, 100.30)
    assert amount.unit == "nominal USD"
    assert amount.source.date == "2023-01-02"
    assert (
        amount.input_sha256
        == hashlib.sha256((tmp_path / "penalties.csv").read_bytes()).hexdigest()
    )
    assert json.loads((out / "qa.json").read_text())["status"] == "pass"
    assert not any(
        "Hidden Co" in f.read_text() or "999.99" in f.read_text() for f in out.iterdir()
    )


@pytest.mark.parametrize("bad", ["", "-1", "NaN", "0.001", "1e4"])
def test_invalid_dollars_block_both_releases(tmp_path, bad):
    inputs(tmp_path, [bad])
    with pytest.raises(ValueError, match="penalty_amount"):
        export_enforcement(tmp_path, tmp_path / "out")
    assert not (tmp_path / "out/incs.csv").exists()


@pytest.mark.parametrize("table", ["incs.csv", "penalties.csv"])
def test_unclosed_quote_blocks_release(tmp_path, table):
    inputs(tmp_path, ["1"] * 5, change=(table, "Hidden Co", '"Hidden Co'))
    with pytest.raises(ValueError, match="malformed"):
        export_enforcement(tmp_path, tmp_path / "out")
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("table", ["incs.csv", "penalties.csv"])
def test_incident_after_download_blocks_release(tmp_path, table):
    inputs(tmp_path, ["1"] * 5, change=(table, "2022-", "2032-"))
    with pytest.raises(ValueError, match="after retrieval"):
        export_enforcement(tmp_path, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_tampered_table_is_not_used(tmp_path):
    inputs(tmp_path, ["1"])
    (tmp_path / "incs.csv").write_text("changed")
    with pytest.raises(ValueError, match="integrity"):
        export_enforcement(tmp_path, tmp_path / "out")


def test_four_cases_withhold_amount_and_count_together(tmp_path):
    inputs(tmp_path, ["1"] * 4)
    out = tmp_path / "out"
    export_enforcement(tmp_path, out)
    for name in ("penalties", "penalty_amount"):
        assert validate_chart_bundle(out / f"{name}.json").series[0].values == (
            None,
            None,
        )


def test_duplicate_assessment_blocks_release(tmp_path):
    inputs(tmp_path, ["10,Hidden Co\nprevious,2022-01-04,20"])
    with pytest.raises(ValueError, match="duplicate incident_id"):
        export_enforcement(tmp_path, tmp_path / "out")
