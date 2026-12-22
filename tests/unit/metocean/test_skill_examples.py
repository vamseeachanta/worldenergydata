"""The metocean skill examples name only functions the library has (#1315).

Each ``python`` block of a metocean skill is read as text. Every
``from worldenergydata... import name`` must resolve, and every method called
on an object built from an imported class must exist on that class.
Nothing is executed. Supported syntax: single-line ``from worldenergydata...
import`` statements, ``x = Cls(...)`` with or without spaces around ``=``,
``with Cls(...) as x`` and calls ``x.method(...)``. Other forms (``import
worldenergydata...``, attribute chains, ``Cls.method`` without an instance)
are not checked.
"""

from __future__ import annotations

import importlib
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SKILLS = sorted((REPO / ".claude/skills").glob("metocean-*/SKILL.md"))

BLOCK = re.compile(r"```python\n(.*?)```", re.S)
IMPORT = re.compile(r"^\s*from (worldenergydata[\w.]*) import ([^\n#]+)", re.M)
ASSIGN = re.compile(r"\b(\w+)\s*=\s*(\w+)\(")
WITH = re.compile(r"\bwith\s+(\w+)\([^)]*\)\s+as\s+(\w+)")
CALL = re.compile(r"\b(\w+)\.(\w+)\s*\(")


def missing_names(text: str) -> list[str]:
    problems = []
    for number, block in enumerate(BLOCK.findall(text)):
        imported = {}
        for module_name, names in IMPORT.findall(block):
            for name in re.split(r"[\s,()]+", names):
                if not name:
                    continue
                try:
                    module = importlib.import_module(module_name)
                    imported[name] = getattr(module, name)
                except (ImportError, AttributeError):
                    problems.append(f"block {number}: {module_name}.{name}")
        pairs = ASSIGN.findall(block) + [(v, c) for c, v in WITH.findall(block)]
        objects = {
            var: imported[name]
            for var, name in pairs
            if isinstance(imported.get(name), type)
        }
        for var, method in CALL.findall(block):
            owner = objects.get(var)
            if owner is not None and not hasattr(owner, method):
                problems.append(f"block {number}: {owner.__name__}.{method}")
    return problems


def test_metocean_skills_are_found():
    names = {path.parent.name for path in SKILLS}
    assert {"metocean-data-fetcher", "metocean-visualizer"} <= names


@pytest.mark.parametrize("skill", SKILLS, ids=lambda path: path.parent.name)
def test_skill_examples_name_existing_functions(skill):
    assert missing_names(skill.read_text(encoding="utf-8")) == []


def test_checker_reports_a_missing_module_and_method():
    text = (
        "```python\n"
        "from worldenergydata.metocean.visualize import ChartBuilder\n"
        "from worldenergydata.metocean.clients.ndbc_client import NDBCClient\n"
        "with NDBCClient() as client:\n"
        "    client.fetch_everything()\n"
        "    client.fetch_realtime(station_id='1')\n"
        "```\n"
    )
    assert missing_names(text) == [
        "block 0: worldenergydata.metocean.visualize.ChartBuilder",
        "block 0: NDBCClient.fetch_everything",
    ]


@pytest.mark.parametrize(
    "assignment", ["x=NDBCClient()", "x = NDBCClient()", "x  =  NDBCClient()"]
)
def test_checker_reports_a_missing_method_after_any_assignment_spacing(assignment):
    text = (
        "```python\n"
        "from worldenergydata.metocean.clients.ndbc_client import NDBCClient\n"
        f"{assignment}\n"
        "x.missing()\n"
        "x.fetch_realtime(station_id='1')\n"
        "```\n"
    )
    assert missing_names(text) == ["block 0: NDBCClient.missing"]
