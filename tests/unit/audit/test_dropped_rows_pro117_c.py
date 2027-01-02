"""PRO-117 (issue #2511), area C: casualty and safety counts.

One test per correction; each fails on origin/main. Inputs are synthetic rows
or the invented fixture rows under ``tests/fixtures/marine_safety/``. The size
of each error on main is stated beside the assertion.
"""

from __future__ import annotations

import contextlib
import csv
import importlib.util
import io
import json
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[3]


# ---------------------------------------------------------------------------
# Shared: an in-memory marine safety database (SQLite, schema attached)
# ---------------------------------------------------------------------------


class _Manager:
    """The two DatabaseManager methods the stats commands use."""

    def __init__(self, engine, reachable: bool = True):
        self.engine = engine
        self.reachable = reachable

    def check_connection(self) -> bool:
        return self.reachable

    @contextlib.contextmanager
    def session(self):
        from sqlalchemy.orm import Session

        with Session(self.engine) as session:
            yield session


@pytest.fixture
def marine_db():
    from sqlalchemy import create_engine, event
    from sqlalchemy.pool import StaticPool

    from worldenergydata.marine_safety import constants as c
    from worldenergydata.marine_safety.database import models as m

    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )

    @event.listens_for(engine, "connect")
    def _attach(conn, _record):
        conn.execute("ATTACH DATABASE ':memory:' AS marine_safety")

    m.Base.metadata.create_all(engine)
    kind = list(c.IncidentType)[0]
    rows = [
        # source, id, date, fatalities, injuries
        (c.DataSource.MAIB, "m1", date(2020, 1, 1), 2, 1),
        (c.DataSource.NTSB, "n1", date(2021, 6, 30), 5, 0),
        (c.DataSource.TSB, "t1", date(2024, 2, 29), 1, 3),
        (c.DataSource.IMO, "i1", date(2024, 12, 31), 0, 4),
    ]
    from sqlalchemy.orm import Session

    with Session(engine) as session:
        for agency, ident, when, fat, inj in rows:
            session.add(
                m.Incident(
                    source_agency=agency,
                    source_incident_id=ident,
                    incident_date=when,
                    incident_type=kind,
                    fatalities=fat,
                    injuries=inj,
                )
            )
        session.commit()
    yield engine
    engine.dispose()


# ---------------------------------------------------------------------------
# 1. worldenergydata marine-safety stats: per-source rows add up to the total
# ---------------------------------------------------------------------------


def _cli_stats(monkeypatch, manager, *args):
    from typer.testing import CliRunner

    import worldenergydata.marine_safety.database.db_manager as dbm
    from worldenergydata.cli.commands import marine_safety as cmd

    monkeypatch.setattr(dbm, "get_db_manager", lambda: manager)
    monkeypatch.setattr(cmd.console, "width", 200)
    return CliRunner().invoke(cmd.app, ["stats", *args])


def _row(output: str, label: str) -> str:
    for line in output.splitlines():
        if label in line:
            return " ".join(line.replace("│", " ").split())
    raise AssertionError(f"{label!r} not in output:\n{output}")


def test_cli_stats_source_rows_add_up_to_total(monkeypatch, marine_db):
    # main: GROUP BY a "source" column the table lacks; the error was swallowed
    # and USCG/NTSB/BSEE/MAIB showed 0 beside a total of 4, and TSB and IMO had
    # no row: 4 of 4 incidents missing from the breakdown.
    result = _cli_stats(monkeypatch, _Manager(marine_db))
    assert result.exit_code == 0, result.output
    assert _row(result.output, "Total Incidents").endswith(" 4")
    for name in ("MAIB", "NTSB", "TSB", "IMO"):
        assert _row(result.output, f"{name} Incidents").endswith(" 1")
    assert _row(result.output, "USCG Incidents").endswith(" 0")


def test_cli_stats_unreachable_database_reports_no_count(monkeypatch, marine_db):
    # main: an unreachable database printed "Total Incidents 0" as a count.
    result = _cli_stats(monkeypatch, _Manager(marine_db, reachable=False))
    assert result.exit_code == 0, result.output
    assert "not available: database not reachable" in result.output
    assert not _row(result.output, "Total Incidents").endswith(" 0")


# ---------------------------------------------------------------------------
# 2. marine-safety stats --source: casualty totals use the source filter
# ---------------------------------------------------------------------------


def test_package_stats_source_filter_scopes_casualty_totals(monkeypatch, marine_db):
    from click.testing import CliRunner

    import worldenergydata.marine_safety.database.db_manager as dbm
    from worldenergydata.marine_safety import cli_stats

    monkeypatch.setattr(dbm, "get_db_manager", lambda: _Manager(marine_db))
    monkeypatch.setattr(cli_stats.console, "width", 200)
    result = CliRunner().invoke(cli_stats.stats, ["--source", "maib", "--verbose"])
    assert result.exit_code == 0, result.output
    # MAIB holds 1 incident with 2 fatalities and 1 injury. main reported the
    # whole database: 8 fatalities (overstated by 6) and 8 injuries (by 7),
    # and a date range of 2020-01-01 to 2024-12-31.
    assert _row(result.output, "Total Incidents").endswith(" 1")
    assert _row(result.output, "Total Fatalities").endswith(" 2")
    assert _row(result.output, "Total Injuries").endswith(" 1")
    assert "2020-01-01 to 2020-01-01" in result.output
    assert "NTSB" not in result.output


def _package_stats_with_url(monkeypatch, marine_db, *args):
    """Run package ``stats``: the configured database is empty, the URL one holds 4."""
    from click.testing import CliRunner
    from sqlalchemy import create_engine
    from sqlalchemy.pool import StaticPool

    import worldenergydata.marine_safety.database.db_manager as dbm
    from worldenergydata.marine_safety import cli_stats
    from worldenergydata.marine_safety.database import models as m

    empty = create_engine("sqlite://", poolclass=StaticPool)
    m.Base.metadata.create_all(empty)
    opened: list = []

    class _UrlManager(_Manager):
        def __init__(self, db_url=None):
            opened.append(db_url)
            super().__init__(marine_db)

        def close(self):
            opened.append("closed")

    monkeypatch.setattr(dbm, "get_db_manager", lambda: _Manager(empty))
    monkeypatch.setattr(dbm, "DatabaseManager", _UrlManager)
    monkeypatch.setattr(cli_stats.console, "width", 200)
    result = CliRunner().invoke(cli_stats.stats, list(args))
    empty.dispose()
    return result, opened


def test_package_stats_reads_the_database_named_by_db_url(monkeypatch, marine_db):
    # main: --db-url was accepted and ignored; the configured database was
    # read, so the 4 incidents in the named database were reported as none.
    result, opened = _package_stats_with_url(
        monkeypatch, marine_db, "--db-url", "sqlite:///named.db"
    )
    assert result.exit_code == 0, result.output
    assert opened == ["sqlite:///named.db", "closed"]
    assert _row(result.output, "Total Incidents").endswith(" 4")


@pytest.mark.parametrize("blank", ["", "   ", "\t"])
def test_package_stats_refuses_a_blank_db_url(monkeypatch, marine_db, blank):
    # main: a blank --db-url fell back to the configured database without a word.
    result, opened = _package_stats_with_url(monkeypatch, marine_db, "--db-url", blank)
    assert result.exit_code == 2, result.output
    assert "--db-url" in result.output
    assert opened == []


def test_package_stats_without_db_url_uses_the_configured_database(
    monkeypatch, marine_db
):
    result, opened = _package_stats_with_url(monkeypatch, marine_db)
    assert opened == []
    assert "No incident data found" in result.output


# ---------------------------------------------------------------------------
# 3. marine_incident_query MCP: a repeated or missing snapshot row is refused
# ---------------------------------------------------------------------------


def _builder():
    path = ROOT / "scripts" / "mcp" / "build_marine_incident_snapshot.py"
    spec = importlib.util.spec_from_file_location("build_marine_snapshot_c", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tsb_snapshot(tmp_path: Path) -> Path:
    sample = ROOT / "tests" / "fixtures" / "marine_safety" / "tsb_occurrence_sample.csv"
    inputs = {"tsb": dict(file=sample, address="test fixture", retrieved="2026-12-19")}
    csv_path, _ = _builder().build_snapshot(inputs, tmp_path, label="TEST FIXTURE")
    return csv_path


def _rewrite(csv_path: Path, change) -> None:
    from worldenergydata.marine_safety.incident_query_mcp import rows_csv, sha256_text

    rows = list(csv.DictReader(io.StringIO(csv_path.read_text(encoding="utf-8"))))
    text = rows_csv(change(rows))
    csv_path.write_bytes(text.encode("utf-8"))
    meta_path = csv_path.with_suffix(".json")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["csv_sha256"] = sha256_text(text)
    meta_path.write_text(json.dumps(meta), encoding="utf-8")


def _payload(csv_path: Path) -> dict:
    meta = json.loads(csv_path.with_suffix(".json").read_text(encoding="utf-8"))
    held = meta["sources"]["tsb"]
    return dict(source="tsb", start_year=held["first_year"], end_year=held["last_year"])


def test_mcp_snapshot_with_a_repeated_record_is_refused(tmp_path):
    from worldenergydata.marine_safety.incident_query_mcp import (
        SnapshotUnavailableError,
        mcp_tool,
    )

    csv_path = _tsb_snapshot(tmp_path)
    honest = mcp_tool(_payload(csv_path), snapshot_path=csv_path)["total"]
    _rewrite(csv_path, lambda rows: rows + rows[:1])
    # main: total = honest + 1, the repeated record counted twice.
    with pytest.raises(SnapshotUnavailableError, match="repeats tsb record"):
        mcp_tool(_payload(csv_path), snapshot_path=csv_path)
    assert honest == 7


def test_mcp_snapshot_short_of_its_sidecar_count_is_refused(tmp_path):
    from worldenergydata.marine_safety.incident_query_mcp import (
        SnapshotUnavailableError,
        mcp_tool,
    )

    csv_path = _tsb_snapshot(tmp_path)
    _rewrite(csv_path, lambda rows: rows[1:])
    # main: total 6 of the 7 records the sidecar says are held, no warning.
    with pytest.raises(SnapshotUnavailableError, match="holds 6 tsb rows"):
        mcp_tool(_payload(csv_path), snapshot_path=csv_path)


# ---------------------------------------------------------------------------
# 4. HSE risk index assembler: casualty counts, OSHA join, TRI release
# ---------------------------------------------------------------------------


def _assembler():
    from worldenergydata.safety_analysis.risk_index.data_assembler import (
        DataAssembler,
    )

    return DataAssembler()


def test_assembler_refuses_casualty_count_with_thousands_separator():
    marine = pd.DataFrame(
        {"incident_type": ["fire"] * 3, "fatalities": ["1", "1,234", "2"]}
    )
    # main: "1,234" became 0; fatalities 3 instead of 1,237 (understated by
    # 1,234, 1 of 3 rows).
    with pytest.raises(ValueError, match="fatalities: 1 of 3 values"):
        _assembler().assemble({"marine_safety": marine})


def test_assembler_counts_blank_casualty_counts_beside_the_total():
    marine = pd.DataFrame(
        {
            "incident_type": ["fire"] * 4,
            "fatalities": [1, None, 2, None],
            "injuries": [0, 0, 0, 0],
        }
    )
    result = _assembler().assemble({"marine_safety": marine})
    # The known counts total 3; the 2 unknown ones are counted, not zero.
    assert int(result["fatalities"].sum()) == 3
    unknown = result.attrs["casualties_unknown"]["fatalities"]
    assert sum(unknown.values()) == 2  # main: no attrs; 2 of 4 read as 0


def test_osha_loader_refuses_a_repeated_accident(tmp_path):
    acc = tmp_path / "acc.csv"
    inj = tmp_path / "inj.csv"
    acc.write_text(
        "summary_nr,fatality\n1,X\n1,X\n2,\n", encoding="utf-8"
    )  # summary 1 repeated
    inj.write_text("summary_nr,degree\n1,1\n1,1\n2,1\n", encoding="utf-8")
    # main: 3 accidents, 2 fatalities (true 1) and 5 injuries (true 3): the
    # repeat doubled accident 1 and its 2 injuries.
    with pytest.raises(ValueError, match="1 repeated summary_nr"):
        _assembler().load_osha_accidents(acc, inj)


def test_osha_loader_counts_injury_rows_without_an_accident(tmp_path):
    acc = tmp_path / "acc.csv"
    inj = tmp_path / "inj.csv"
    acc.write_text("summary_nr,fatality\n1,X\n2,\n", encoding="utf-8")
    inj.write_text("summary_nr,degree\n1,1\n2,1\n9,1\n,1\n", encoding="utf-8")
    frame = _assembler().load_osha_accidents(acc, inj)
    assert int(frame["injuries"].sum()) == 2
    # main: 2 of 4 injury rows (key 9 and a blank key) dropped, not counted.
    assert frame.attrs["injury_rows_unmatched"] == 2


def test_tri_loader_refuses_release_with_thousands_separator(tmp_path):
    tri = tmp_path / "tri.csv"
    tri.write_text(
        'chemical,carcinogen,on-site release total\nbenzene,YES,"1,234"\n'
        "benzene,YES,10\n",
        encoding="utf-8",
    )
    # main: carcinogen release 10 lb instead of 1,244 lb (understated by
    # 1,234 lb, 1 of 2 rows).
    with pytest.raises(ValueError, match="on-site release total: 1 of 2"):
        _assembler().load_epa_tri(tri)


# ---------------------------------------------------------------------------
# 5. Incident aggregation: missing keys and times
# ---------------------------------------------------------------------------


def _incidents() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "asset_id": ["A", None, "B", "C", "D"],
            "actual_severity": ["minor", "minor", None, "severe", "minor"],
            "work_activity": ["lift", "lift", "dive", None, "dive"],
            "occurred_at": [
                "2024-01-01",
                "2024-01-31",
                "2024-02-29",
                "2024-12-31",
                "2024-12-31",
            ],
        }
    )


def test_aggregate_by_severity_keeps_incidents_without_severity_or_asset():
    from worldenergydata.safety_analysis.analysis.incident_aggregation import (
        aggregate_by_severity,
    )

    result = aggregate_by_severity(_incidents())
    # main: 3 counted of 5 (blank severity dropped, blank asset_id not counted).
    assert int(result["count"].sum()) == 5
    assert int(result.loc[result["actual_severity"].isna(), "count"].iloc[0]) == 1


def test_hurt_index_keeps_incidents_without_a_group():
    from worldenergydata.safety_analysis.analysis.incident_aggregation import (
        compute_hurt_index,
    )

    result = compute_hurt_index(_incidents(), "work_activity")
    # Minor=1, Severe=3: total 1+1+0+3+1 = 6; main lost the Severe incident
    # with no work_activity (hurt index understated by 3, 1 of 5 rows).
    assert int(result["hurt_index"].sum()) == 6


def test_aggregate_by_time_counts_boundary_days_and_refuses_missing_time():
    from worldenergydata.safety_analysis.analysis.incident_aggregation import (
        aggregate_by_time,
    )

    monthly = aggregate_by_time(_incidents(), freq="MS")
    by_month = dict(zip(monthly["occurred_at"].dt.month, monthly["count"]))
    # First day, month end, leap day and last day each land in their month.
    assert by_month[1] == 2 and by_month[2] == 1 and by_month[12] == 2
    blank = _incidents()
    blank.loc[0, "occurred_at"] = None
    # main: resample dropped the NaT row; 4 counted of 5.
    with pytest.raises(ValueError, match="1 of 5 incidents have no time"):
        aggregate_by_time(blank, freq="MS")


# ---------------------------------------------------------------------------
# 6. PHMSA importer: missing or unreadable files are named in the result
# ---------------------------------------------------------------------------


def test_phmsa_import_names_missing_and_unreadable_files(tmp_path):
    import openpyxl

    from worldenergydata.pipeline_safety.importers.phmsa_importer import (
        PHMSAImporter,
    )

    # A workbook without the manifest's sheet: pandas raises ValueError, which
    # the importer catches and skips.
    workbook = openpyxl.Workbook()
    workbook.active.title = "other"
    workbook.save(tmp_path / "gd2010toPresent.xlsx")
    importer = PHMSAImporter(
        db_session=MagicMock(),
        data_dir=str(tmp_path),
        pipeline_types=["gas_distribution"],
    )
    stats = importer.import_data()
    # main: files_processed 0 and total_records 0 with no reason; the three
    # gas distribution files were absent from the result.
    unread = {entry["file"]: entry["reason"] for entry in stats["files_unread"]}
    assert unread["gd1986tofeb2004.xlsx"] == "not found"
    assert unread["gd2010toPresent.xlsx"].startswith("unreadable")
    assert len(unread) == 3


# ---------------------------------------------------------------------------
# 7. Cross-database query: undated incidents left out by a year filter
# ---------------------------------------------------------------------------


def _analyzer_with(rows: list[dict]):
    from worldenergydata.marine_safety.cross_database import CrossDatabaseAnalyzer

    analyzer = CrossDatabaseAnalyzer(allow_synthetic=True)
    frame = analyzer._add_derived_columns(pd.DataFrame(rows))
    analyzer._load_base = lambda: (frame, "live", [])
    return analyzer


def test_cross_database_year_filter_counts_undated_incidents():
    from worldenergydata.marine_safety.cross_database import CrossDatabaseQuery

    base = dict(
        incident_type="fire",
        vessel_type="tanker",
        region="north_sea",
        fatalities=0,
        injuries=0,
        severity="moderate",
    )
    rows = [
        dict(base, incident_id="a", source="maib", date="2024-01-01"),
        dict(base, incident_id="b", source="maib", date="2024-02-29"),
        dict(base, incident_id="c", source="maib", date="2024-12-31"),
        dict(base, incident_id="d", source="maib", date="2024-13-45"),
        dict(base, incident_id="e", source="maib", date=None),
    ]
    analyzer = _analyzer_with(rows)
    result = analyzer.query(
        CrossDatabaseQuery(sources=["maib"], start_year=2024, end_year=2024)
    )
    # First day, leap day and last day are kept: 3 incidents.
    assert result.total_incidents == 3
    # main: the 2 undated incidents vanished with no count beside the result.
    assert result.undated_left_out == {"maib": 2}
    assert result.data.attrs["undated_left_out"] == {"maib": 2}
    trend = analyzer.trend_analysis(analyzer.query(CrossDatabaseQuery()).data)
    assert int(trend["count"].sum()) == 3
    assert trend.attrs["undated_left_out"] == 2
