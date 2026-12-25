# ABOUTME: bsee.api builds its production/wells/companies objects on first use.
# ABOUTME: Importing the module must not import loaders or resolve data paths.

"""Lazy module-level query objects in ``worldenergydata.bsee.api`` (#431)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

LOADER_MODULES = [
    "worldenergydata.bsee.data.loaders.production.production_loader",
    "worldenergydata.bsee.data.loaders.company.company_loader",
    "worldenergydata.bsee.data.loaders.well.borehole_acquirer",
]


def _run(code: str) -> dict:
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_import_builds_no_query_objects():
    code = (
        "import json, sys\n"
        "import worldenergydata.bsee.api as api\n"
        f"mods = {LOADER_MODULES!r}\n"
        "print(json.dumps({'loaded': [m for m in mods if m in sys.modules],"
        " 'in_dict': [n for n in ('production', 'wells', 'companies')"
        " if n in vars(api)]}))\n"
    )
    result = _run(code)
    assert result == {"loaded": [], "in_dict": []}


@pytest.mark.parametrize(
    "name,cls",
    [
        ("production", "ProductionQuery"),
        ("wells", "WellsQuery"),
        ("companies", "CompaniesQuery"),
    ],
)
def test_attribute_is_built_once_and_reused(name, cls):
    import worldenergydata.bsee.api as api

    first = getattr(api, name)
    assert type(first).__name__ == cls
    assert getattr(api, name) is first


def test_package_attribute_returns_same_object():
    import worldenergydata.bsee as bsee
    import worldenergydata.bsee.api as api

    assert bsee.production is api.production
    assert bsee.wells is api.wells
    assert bsee.companies is api.companies


def test_from_import_still_works():
    from worldenergydata.bsee.api import companies, production, wells

    assert production.__class__.__name__ == "ProductionQuery"
    assert wells.__class__.__name__ == "WellsQuery"
    assert companies.__class__.__name__ == "CompaniesQuery"


def test_unknown_attribute_raises_attribute_error():
    import worldenergydata.bsee.api as api

    with pytest.raises(AttributeError, match="no_such_query"):
        api.no_such_query  # noqa: B018
    assert not hasattr(api, "Production")
