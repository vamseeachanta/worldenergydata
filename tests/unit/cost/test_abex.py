"""Offline regression tests for BSEE lease totals and the cost comparison."""

import io
import json
from datetime import date, timedelta
from zipfile import ZipFile

import pytest

from scripts.cost import refresh_abex as cli
from worldenergydata.bsee.analysis.abex import CATEGORIES, SOURCES, observations
from worldenergydata.decommissioning.abex import comparison_report

DAY = date(2026, 12, 14)


def archive(**tables):
    out = io.BytesIO()
    with ZipFile(out, "w") as z:
        for name, table in tables.items():
            z.writestr(f"raw/{name}.txt", table)
    return out.getvalue()


def inputs(well="2,1000000,2000000,4000000,500000"):
    counts = ",".join(column for _, _, column in CATEGORIES.values())
    return {
        "decomcost": archive(
            mv_decom_cost_estimates=(
                f"LEASE_NUMBER,BLK_MAX_WTR_DPTH,{counts}\n"
                " G01,1000,2,1,1,1,0,0,0,0\n"
                "G02,304,1,0,0,0,0,0,0,0\n"
            ),
            mv_decom_cost_totals=(
                "AUTH_TYPE_CODE,AUTH_NUMBER,TYPE,CNT,P50_COST,P70_COST,P90_COST,DTR_COST\n"
                f"LSE,G01,Wells Decom Cost,{well}\n"
                "LSE,G01,Platforms Decom Cost,1,0,0,0,50000000\n"
                "LSE,G01,Platforms Site Clear Cost,1,0,0,0,700000\n"
                "LSE,G01,Pipelines Decom Cost,1,200000,300000,400000,0\n"
                "ROW,G01,Pipelines Decom Cost,1,100,200,300,0\n"
                "LSE,G02,Wells Decom Cost,1,100,200,300,0\n"
            ),
            mv_decom_cost_inst_pipe=(
                "AUTH_TYPE_CODE,AUTH_NUMBER,SEGMENT_NUM,SEGMENT_DCOM_P50,SEGMENT_DCOM_INDTR\n"
                "LSE,G01,1,200000,0\n"
            ),
            mv_decom_cost_inst_plat=(
                "AUTH_TYPE_CODE,AUTH_NUMBER,COMPLEX_ID_NUM,STRUCTURE_NUMBER,"
                "PLT_REMOVAL_DCOM_P50,PLT_REMOVAL_DCOM_INDTR\n"
                "LSE,G01,11,1,0,50000000\n"
                "LSE,G01,12,1,0,0\n"
            ),
        ),
        "platstruc": archive(
            mv_platstruc_structures=(
                "COMPLEX_ID_NUM,STRUCTURE_NUMBER,STRUC_TYPE_CODE\n11,1,SPAR\n12,1,FIXED\n"
            )
        ),
        "permits": archive(mv_pipeperm_segments="SEGMENT_NUM,SEG_LENGTH\n1,10000\n"),
        "fieldreserves_master": archive(
            mastdatadelimit="AA001,G01,,,,,,,,\nBB002,G01,,,,,,,,\n"
        ),
    }


def test_totals_and_comparison_use_matching_quantities():
    rows = observations(inputs(), DAY)
    assert len(rows) == 12
    assert {r["FIELD"] for r in rows} == {"AA001|BB002"}
    assert {r["ASSET_OR_LEASE"] for r in rows} == {"G01"}
    assert {r["PIPELINE_KM"] for r in rows if r["ASSET_CLASS"] == "pipeline"} == {
        "3.0480000"
    }
    report = comparison_report(rows)
    # 2 wells at $23MM, mixed deterministic + distributed costs.
    assert (
        "well_p_and_a | 1000–1499 | 1 | 46.000 | 1.500 | 2.500 | 4.500 | indicative"
        in report
    )
    # Deterministic-only spar. The separate clearance amount stays out.
    assert (
        "spar | 1000–1499 | 1 | 53.000 | 50.000 | 50.000 | 50.000 | indicative"
        in report
    )
    assert "pipeline_km | 1000–1499 | 1 | 1.524 | 0.200 |" in report


def test_report_separates_method_history_from_retrieval_date():
    rows = observations(inputs(), DAY + timedelta(days=1))
    report = comparison_report(rows)
    assert f"dated {DAY + timedelta(days=1)}." in report
    assert (
        "## Revision history\n\nThis table records changes to the comparison method"
        in report
    )
    assert "not individual data refreshes" in report
    assert "| 1 | 2026-12-14 |" in report
    assert "| 2 | 2026-12-15 |" in report


def test_indicative_counts_leases_once_across_percentiles():
    wells = [r for r in observations(inputs(), DAY) if r["ASSET_CLASS"] == "well"]
    rows = [
        dict(r, ASSET_OR_LEASE=f"G{i}", WATER_DEPTH_M="999" if i < 4 else "1000")
        for i in range(9)
        for r in wells
    ]
    lines = [s for s in comparison_report(rows).splitlines() if "well_p_and_a" in s]
    assert len(lines) == 2
    assert "305–999 | 4 |" in lines[0] and "indicative" in lines[0]
    assert "1000–1499 | 5 |" in lines[1] and "indicative" not in lines[1]


def test_missing_segment_length_is_not_zero_cost():
    archives = inputs()
    archives["permits"] = archive(mv_pipeperm_segments="SEGMENT_NUM,SEG_LENGTH\n1,0\n")
    rows = observations(archives, DAY)
    assert len(rows) == 12
    report = comparison_report(rows)
    assert "incomplete segment lengths" in report
    assert "pipeline_km" not in report


@pytest.mark.parametrize("scope", ["installed", "proposed"])
@pytest.mark.parametrize("dollars,fixed", [(0, 0), (1, 0), (0, 1), (2, 0)])
def test_pipeline_placeholders_are_unpriced(scope, dollars, fixed):
    archives = inputs()
    with ZipFile(io.BytesIO(archives["decomcost"])) as z:
        tables = {
            name.rsplit("/", 1)[-1].removesuffix(".txt"): z.read(name).decode()
            for name in z.namelist()
        }
    category = "Pipelines Decom Cost"
    if scope == "proposed":
        tables["mv_decom_cost_estimates"] = tables["mv_decom_cost_estimates"].replace(
            " G01,1000,2,1,1,1,0,0,0,0", " G01,1000,2,0,1,1,0,1,0,0"
        )
        category = "Pipelines (Proposed) Decom Cost"
    tables["mv_decom_cost_totals"] = tables["mv_decom_cost_totals"].replace(
        "LSE,G01,Pipelines Decom Cost,1,200000,300000,400000,0",
        f"LSE,G01,{category},1,{dollars},{dollars},{dollars},{fixed}",
    )
    archives["decomcost"] = archive(**tables)
    rows = observations(archives, DAY)
    pipes = [r for r in rows if r["ASSET_CLASS"] == "pipeline"]
    assert len(pipes) == (3 if dollars + fixed > 1 else 0)
    if dollars + fixed <= 1:
        assert "pipeline_km" not in comparison_report(rows)


@pytest.mark.parametrize("well", ["2,2,2,2,0", "2,1,1,1,0", "2,0,0,0,2", "2,2,3,4,0"])
def test_placeholder_floor_uses_count_and_includes_deterministic_cost(well):
    rows = observations(inputs(well), DAY)
    assert not any(r["ASSET_CLASS"] == "well" for r in rows)


def test_snapshot_validation_rejects_nominal_estimates():
    rows = observations(inputs(), DAY)
    rows += [r for r in cli.read_table() if r["REGION"] != "GoM"]
    for row in rows:
        if row["REGION"] == "GoM" and row["ASSET_CLASS"] == "pipeline":
            row["ESTIMATE_USD_MM"] = "0.000001"
    with pytest.raises(ValueError, match="Invalid BSEE record"):
        cli.validate(rows, DAY)


@pytest.mark.parametrize(
    "model,code",
    [("jacket", "FIXED"), ("spar", "SPAR"), ("tlp", "TLP"), ("fpso", "FPSO")],
)
def test_structure_comparisons_warn_when_weight_is_missing(model, code):
    rows = observations(inputs(), DAY)
    for row in rows:
        if row["ASSET_CLASS"] == "floating host":
            row["STRUCTURE_TYPE"] = code
            if code == "FIXED":
                row["ASSET_CLASS"] = "platform"
    lines = [
        line for line in comparison_report(rows).splitlines() if f"| {model} |" in line
    ]
    assert len(lines) == 1
    assert "indicative; weight term omitted, not comparable" in lines[0]


@pytest.fixture
def snapshot(tmp_path, monkeypatch):
    manual = [
        dict(r, ACCESSED_DATE=DAY.isoformat())
        for r in cli.read_table()
        if r["REGION"] != "GoM"
    ]
    for name in ("TABLE", "MANIFEST", "REPORT"):
        monkeypatch.setattr(cli, name, tmp_path / getattr(cli, name).name)
    cli.TABLE.write_bytes(cli._csv_bytes(manual))
    raw = tmp_path / "external"
    archives = inputs()
    urls = {url: key for key, url in SOURCES.items()}
    monkeypatch.setattr(
        cli, "urlopen", lambda url, timeout: io.BytesIO(archives[urls[url]])
    )
    cli.refresh(raw, DAY)
    assert cli.read_table()[12:] == manual
    return raw, archives


def test_refresh_and_offline_checks(snapshot, monkeypatch):
    raw, _ = snapshot
    monkeypatch.setattr(
        cli, "urlopen", lambda *a, **kw: pytest.fail("unexpected network")
    )
    manifest = cli.check(DAY, raw)
    assert manifest["bsee_row_count"] == 12
    assert manifest["bsee_lease_count"] == 1
    assert manifest["row_count"] == len(cli.read_table())
    assert manifest["retrieved_date"] == DAY.isoformat()
    with pytest.raises(ValueError, match="older than"):
        cli.check(DAY + timedelta(days=46))
    next(raw.glob("*.zip")).write_bytes(b"damaged")
    with pytest.raises(ValueError, match="Raw digest"):
        cli.check(DAY, raw)
    assert cli.check(DAY) == manifest
    cli.TABLE.write_bytes(cli.TABLE.read_bytes().replace(b"AA001", b"AA002"))
    with pytest.raises(ValueError, match="digest"):
        cli.check(DAY)


def test_check_command_detects_report_drift_without_writing(
    snapshot, monkeypatch, capsys
):
    class Clock(date):
        @classmethod
        def today(cls):
            return DAY

    monkeypatch.setattr(cli, "date", Clock)
    monkeypatch.setattr(
        cli, "urlopen", lambda *a, **kw: pytest.fail("unexpected network")
    )
    cli.main(["--check"])
    cli.REPORT.write_text("outdated", encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        cli.main(["--check"])
    assert error.value.code != 0
    assert "report is out of date" in capsys.readouterr().err
    assert cli.REPORT.read_text() == "outdated"


@pytest.mark.parametrize("bad", ["1,1,2,3,0", "2,4,2,3,0", "2,1,,3,0", "2,1,2,3,-1"])
def test_invalid_fetch_leaves_every_output_untouched(snapshot, bad):
    raw, archives = snapshot
    paths = (cli.TABLE, cli.REPORT, cli.MANIFEST, *raw.iterdir())
    before = [p.read_bytes() for p in paths]
    archives.update(inputs(bad))
    with pytest.raises(ValueError):
        cli.refresh(raw, DAY)
    assert [p.read_bytes() for p in paths] == before
    assert len(list(raw.iterdir())) == len(SOURCES)


def test_missing_citation_and_in_tree_storage_rejected(snapshot):
    raw, _ = snapshot
    rows = cli.read_table()
    rows[-1]["TABLE_REFERENCE"] = ""
    cli.TABLE.write_bytes(cli._csv_bytes(rows))
    with pytest.raises(ValueError, match="citation"):
        cli.refresh(raw, DAY)
    with pytest.raises(ValueError, match="outside"):
        cli.refresh(cli.ROOT / "data", DAY)


def test_committed_table_and_report_reproduce_without_network(monkeypatch):
    monkeypatch.setattr(
        cli, "urlopen", lambda *a, **kw: pytest.fail("unexpected network")
    )
    manifest = json.loads(cli.MANIFEST.read_text())
    cli.check(date.fromisoformat(manifest["retrieved_date"]))
    rows = cli.read_table()
    assert all(
        float(r["ESTIMATE_USD_MM"]) * 1_000_000 > int(r["ASSET_COUNT"])
        for r in rows
        if r["REGION"] == "GoM"
    )
    assert {"GoM", "UKCS", "NCS", "Australia"} <= {r["REGION"] for r in rows}
    assert any(
        r["UNIT"] == "per well"
        and r["CURRENCY"] == "GBP"
        and r["PERCENTILE"] == "P50"
        and not r["ESTIMATE_USD_MM"]
        for r in rows
    )
