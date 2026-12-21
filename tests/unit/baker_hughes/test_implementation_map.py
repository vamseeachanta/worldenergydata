"""Check the #1337 inventory against the loader and fleet entry points."""

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = "packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes"
DOCS = ROOT / PACKAGE / "docs"
COLLECTOR = (
    "packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet/"
    "collectors/baker_hughes_collector.py"
)
EXPORT = "scripts/vessel_fleet/enrich_from_government.py"


def test_map_separates_package_methods_from_fleet_downloads_and_export():
    inventory = json.loads((DOCS / "implementation-map.json").read_text("utf-8"))
    pack = (DOCS / "agent-pack.md").read_text("utf-8")
    assert re.fullmatch("[0-9a-f]{40}", inventory["revision"])
    assert inventory["revision"] in pack
    assert f"Local map revision {inventory['map_revision']}" in pack
    assert inventory["status"] == "pending_review"
    expected = {
        "pivot": (f"{PACKAGE}/loader.py", {"load_pivot_table"}),
        "summary": (f"{PACKAGE}/loader.py", {"load_summary"}),
        "report": (f"{PACKAGE}/report.py", {"generate_report"}),
        "download": (
            COLLECTOR,
            {
                "BakerHughesCollector.download_na_rig_count",
                "BakerHughesCollector.download_international_rig_count",
            },
        ),
        "export": (EXPORT, {"main", "_refresh"}),
    }
    families = inventory["families"]
    assert len(families) == len(expected)
    assert {family["id"] for family in families} == expected.keys()
    for family in families:
        path, symbols = expected[family["id"]]
        assert family["scope"] == (
            "package" if path.startswith(PACKAGE) else "external"
        )
        assert family["counted"] is False
        assert family["qualification"] == "NOT_EVALUATED"
        rows = family["implementations"]
        assert len(rows) == len(symbols)
        assert {row["symbol"] for row in rows} == symbols
        for row in rows:
            assert row["path"] == path
            body = ast.parse((ROOT / path).read_bytes()).body
            for name in row["symbol"].split("."):
                node = next(
                    n
                    for n in body
                    if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name == name
                )
                body = node.body
            assert isinstance(node, ast.FunctionDef)
            if path == COLLECTOR:
                calls = {
                    ast.unparse(n.func)
                    for n in ast.walk(node)
                    if isinstance(n, ast.Call)
                }
                assert "pd.read_excel" in calls
                assert not any(
                    call.endswith(("load_pivot_table", "load_summary"))
                    for call in calls
                )
    for scope, count in (("package", 3), ("external", 2)):
        assert sum(f["scope"] == scope for f in families) == count
        assert f"{count} {scope} families" in " ".join(pack.split())
