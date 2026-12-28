"""Contracts for the EIA US implementation map and synthetic boundary."""

import ast
import hashlib
import inspect
import json
import re
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = Path("packages/worldenergydata-eia_us/src/worldenergydata/eia_us")
MAP = ROOT / PACKAGE / "docs/implementation-map.json"


def definitions(content):
    """Resolve qualified symbols without importing the enrolled implementation."""
    tree = ast.parse(content)
    found = {}

    class Visitor(ast.NodeVisitor):
        prefix = ""

        def visit_ClassDef(self, node):
            parent = self.prefix
            self.prefix += node.name + "."
            self.generic_visit(node)
            self.prefix = parent

        def visit_FunctionDef(self, node):
            found[self.prefix + node.name] = node

        visit_AsyncFunctionDef = visit_FunctionDef

    Visitor().visit(tree)
    return found


def test_enrollment_covers_every_method():
    """A new or removed method must be reviewed in the map.

    Line numbers and file digests in the map describe its recorded revision, so
    they are not compared with the current files.
    """
    inventory = json.loads(MAP.read_text())
    assert inventory["status"] == "reviewed"
    assert re.fullmatch(r"[0-9a-f]{40}", inventory["revision"])
    assert {f["id"] for f in inventory["families"]} == {
        "retrieval-cache",
        "normalisation-aggregation",
        "decline",
        "fiscal",
        "production-crosscheck",
    }
    expected = {
        (str(path.relative_to(ROOT)), symbol)
        for path in (ROOT / PACKAGE).rglob("*.py")
        for symbol in definitions(path.read_bytes())
    }
    entries = [row for f in inventory["families"] for row in f["implementations"]]
    assert {(row["path"], row["symbol"]) for row in entries} == expected
    assert len(entries) == len(expected)
    for family in inventory["families"]:
        assert family["qualification"] == "NOT_EVALUATED"
    for row in entries + inventory["overlaps"]:
        path = ROOT / row["path"]
        # The historical map predates the dashboard re-export. Require the
        # same class and check each recorded method in its live source.
        if row["path"] == (
            "src/worldenergydata/modules/well_production_dashboard/well_detail_views.py"
        ):
            from src.worldenergydata.modules.well_production_dashboard import (
                well_detail_views as legacy,
            )
            from worldenergydata.well_production_dashboard import views_decline

            assert legacy.DeclineCurveAnalyzer is views_decline.DeclineCurveAnalyzer
            path = Path(inspect.getfile(legacy.DeclineCurveAnalyzer))
        assert row["symbol"] in definitions(path.read_bytes())
        assert row["relation"] in {"independent", "delegates", "helper"}
        assert 0 < row["line"] <= row["end_line"]
        assert re.fullmatch(r"[0-9a-f]{64}", row["file_sha256"])
        assert row["basis"]
        assert row["targets"] or row["relation"] != "delegates"


def test_counted_families_and_search_evidence():
    inventory = json.loads(MAP.read_text())
    families = inventory["families"]
    # A8 counts the first three by package membership, preserving file-order ties.
    ranked = sorted(families, key=lambda f: -len(f["implementations"]))
    assert [f["id"] for f in ranked[:3]] == [
        "normalisation-aggregation",
        "retrieval-cache",
        "decline",
    ]
    for family in families:
        assert family["counted"] == (family in ranked[:3])
        search = family["search"]
        assert search["results"]
        for hit in search["results"]:
            assert hit["classification"] in {
                "in_package",
                "test_consumer",
                "caller",
                "reference",
                "reviewed_overlap",
            }
            if hit["classification"] == "reviewed_overlap":
                assert any(
                    r["family"] == family["id"] and r["path"] == hit["path"]
                    for r in inventory["overlaps"]
                )
        assert search["package_hits"]
        for hit in search["package_hits"]:
            assert hit["path"].startswith(f"{PACKAGE}/")
            assert hit["classification"] and hit["lines"]


def test_review_distinguishes_delegation_from_local_arithmetic():
    inventory = json.loads(MAP.read_text())
    rows = [
        row for family in inventory["families"] for row in family["implementations"]
    ]
    local = {row["symbol"]: row for row in rows}
    assert local["DrillingProductivityReport.load_all_basins"]["targets"] == [
        "BasinProductionLoader.load"
    ]
    for name in (
        "BasinRecord.net_change_bopd",
        "DrillingProductivityReport.net_change_summary",
    ):
        assert local[name]["relation"] == "independent"
    for name in (
        "ArpsDeclineCurve._rate_fn",
        "ProductionForecaster.hyperbolic_decline",
    ):
        [row] = [r for r in inventory["overlaps"] if r["symbol"] == name]
        assert row["relation"] == "delegates"
        assert "hyperbolic_rate" in row["targets"]


@pytest.mark.slow
def test_map_replays_at_its_source_revision():
    """Check the historical snapshot when available, including Git search results.

    A shallow checkout can still check live membership and the evidence format.
    """
    inventory = json.loads(MAP.read_text())
    revision = inventory["revision"]
    if subprocess.run(
        ["git", "cat-file", "-e", f"{revision}^{{commit}}"], cwd=ROOT
    ).returncode:
        assert (
            subprocess.check_output(
                ["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT, text=True
            ).strip()
            == "true"
        )
        return
    rows = [row for f in inventory["families"] for row in f["implementations"]]
    evidence = {}
    for row in rows + inventory["overlaps"]:
        path = row["path"]
        if path not in evidence:
            content = subprocess.check_output(
                ["git", "show", f"{revision}:{path}"], cwd=ROOT
            )
            evidence[path] = definitions(content), hashlib.sha256(content).hexdigest()
        symbols, digest = evidence[path]
        node = symbols[row["symbol"]]
        assert (row["line"], row["end_line"]) == (node.lineno, node.end_lineno)
        assert row["file_sha256"] == digest
    subprocess.run(
        [sys.executable, "scripts/eia/generate_implementation_map.py", "--check"],
        cwd=ROOT,
        check=True,
    )


def test_dpr_independent_arithmetic_and_delegation(monkeypatch):
    """Synthetic addition, not a measured or calibrated DPR example.

    basin_production.py, BasinRecord.net_change_bopd, and
    drilling_productivity.py, net_change_summary, at the inventory pin:
    new contribution 120 bbl/day plus legacy change -45 bbl/day = 75 bbl/day.
    Both operands and the expected sum are explicit hand-calculation inputs.
    No numerical acceptance tolerance is needed for these exact integers.
    """
    from worldenergydata.eia_us.production.basin_production import BasinRecord
    from worldenergydata.eia_us.production.drilling_productivity import (
        DrillingProductivityReport,
    )

    record = BasinRecord("2024-01", "synthetic-region", 1, 120, -45, 900)
    report = DrillingProductivityReport()
    supplied = [{"sentinel": "caller-supplied"}]
    sentinel = pd.DataFrame({"sentinel": ["loader-result"]})

    def loader(records):
        assert records is supplied
        return sentinel

    monkeypatch.setattr(report._loader, "load", loader)
    assert report.load_all_basins(supplied) is sentinel
    df = pd.DataFrame([record.__dict__])
    assert record.net_change_bopd == 75
    assert report.net_change_summary(df)["net_change_bopd"].tolist() == [75]


def test_adapter_provenance_without_loader_calls(monkeypatch):
    """An adapter success must survive loaders that reject every call.

    The synthetic table is replaced with neutral inputs. Only source labels and
    routing/filter behavior are checked; no production magnitude is qualified.
    """
    from worldenergydata.eia_us.client.eia_api import EIAApiClient
    from worldenergydata.eia_us.international.country_production import (
        CountryProductionLoader,
    )
    from worldenergydata.eia_us.production.alaska_production import (
        AlaskaProductionLoader,
    )
    from worldenergydata.eia_us.production.basin_production import BasinProductionLoader
    from worldenergydata.eia_us.production.drilling_productivity import (
        DrillingProductivityReport,
    )
    from worldenergydata.eia_us.production.state_production import StateProductionLoader
    from worldenergydata.production.unified.adapters.eia_us_adapter import EiaUsAdapter
    from worldenergydata.production.unified.query import ProductionQuery

    def forbidden(*args, **kwargs):
        pytest.fail("Synthetic adapter called an EIA US loader or series client")

    for cls in (
        CountryProductionLoader,
        AlaskaProductionLoader,
        BasinProductionLoader,
        StateProductionLoader,
    ):
        monkeypatch.setattr(cls, "load", forbidden)
    monkeypatch.setattr(DrillingProductivityReport, "load_all_basins", forbidden)
    monkeypatch.setattr(EIAApiClient, "fetch_series", forbidden)
    # Magnitudes and calendar are arbitrary synthetic fixture inputs.
    monkeypatch.setattr(
        EiaUsAdapter,
        "_FIELDS",
        [
            ("synthetic-region", 48, 48, 48, 48, 2024, 1, 2),
        ],
    )
    df = EiaUsAdapter().fetch(
        ProductionQuery(
            regions=["eia_us"],
            fields=["SYNTHETIC-REGION"],
            start="2024-02",
            end="2024-02",
        )
    )
    assert df.attrs["synthetic"] is True
    assert df["source"].tolist() == ["eia_us_mock"]
    assert df["region"].tolist() == ["eia_us"]
    assert df["field_name"].tolist() == ["synthetic-region"]
    assert df["month"].tolist() == [2]
