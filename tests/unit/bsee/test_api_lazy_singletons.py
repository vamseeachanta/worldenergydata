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


QUERY_NAMES = ("production", "wells", "companies")


@pytest.mark.parametrize("name", QUERY_NAMES)
def test_concurrent_first_access_returns_one_object(name):
    # Two threads pass a barrier and read the attribute on a cold module. The
    # factory is slowed so both threads are inside the first build at once;
    # without a lock each thread built and returned its own object (#2702).
    code = (
        "import json, threading, time\n"
        "import worldenergydata.bsee.api as api\n"
        f"name = {name!r}\n"
        "real = api._LAZY_QUERIES[name]\n"
        "calls = []\n"
        "def slow():\n"
        "    calls.append(1)\n"
        "    time.sleep(0.3)\n"
        "    return real()\n"
        "api._LAZY_QUERIES[name] = slow\n"
        "barrier = threading.Barrier(2)\n"
        "got = [None, None]\n"
        "def worker(i):\n"
        "    barrier.wait()\n"
        "    got[i] = getattr(api, name)\n"
        "ts = [threading.Thread(target=worker, args=(i,)) for i in range(2)]\n"
        "[t.start() for t in ts]\n"
        "[t.join() for t in ts]\n"
        "print(json.dumps({'same': got[0] is got[1],"
        " 'cached': vars(api)[name] is got[0], 'builds': len(calls)}))\n"
    )
    assert _run(code) == {"same": True, "cached": True, "builds": 1}


def test_cold_wildcard_import_exposes_all_query_objects():
    # ``from api import *`` does not consult ``__dir__``; before #2702 the
    # three objects were module globals and so were exported.
    code = (
        "import json\n"
        "ns = {}\n"
        "exec('from worldenergydata.bsee.api import *', ns)\n"
        "print(json.dumps(sorted(n for n in ('production', 'wells', 'companies',"
        " 'ProductionQuery', 'WellsQuery', 'CompaniesQuery') if n in ns)))\n"
    )
    assert _run(code) == sorted(
        list(QUERY_NAMES) + ["ProductionQuery", "WellsQuery", "CompaniesQuery"]
    )


def test_wildcard_after_one_access_still_exposes_all_three():
    code = (
        "import json\n"
        "import worldenergydata.bsee.api as api\n"
        "api.production\n"
        "ns = {}\n"
        "exec('from worldenergydata.bsee.api import *', ns)\n"
        "print(json.dumps({n: type(ns[n]).__name__ for n in"
        " ('production', 'wells', 'companies') if n in ns}))\n"
    )
    assert _run(code) == {
        "production": "ProductionQuery",
        "wells": "WellsQuery",
        "companies": "CompaniesQuery",
    }


def test_all_names_resolve_to_module_attributes():
    import worldenergydata.bsee.api as api

    for name in api.__all__:
        assert getattr(api, name) is not None
    assert set(QUERY_NAMES) <= set(api.__all__)


def test_non_text_rejection_is_local_to_the_hook():
    import worldenergydata.bsee.api as api

    with pytest.raises(AttributeError):
        api.__getattr__(None)
    with pytest.raises(TypeError):
        getattr(api, None)
    assert "as PEP 562 requires" not in api.__getattr__.__doc__


def _unusual_names():
    import datetime as dt

    import numpy as np

    return [
        True,
        False,
        np.bool_(True),
        0,
        np.int64(0),
        np.timedelta64(1, "D"),
        np.datetime64("2020-01-01"),
        np.ma.masked,
        float("nan"),
        np.float64("nan"),
        None,
        1 + 2j,
        dt.timedelta(days=1),
        dt.datetime(2020, 1, 1),
        dt.date(2020, 1, 1),
        b"production",
        "",
        " production",
        "production ",
        "Production",
        "PRODUCTION",
        "production\n",
        "production\x00",
        "2020-01-01",
        "12:00",
    ]


def test_unusual_names_raise_attribute_error_and_build_nothing():
    # The accepted domain of ``__getattr__`` is exactly the three query names
    # (exact, case-sensitive text). Everything else is refused with
    # AttributeError, which hasattr() and getattr(default) rely on.
    import worldenergydata.bsee.api as api

    before = {n: vars(api).get(n) for n in QUERY_NAMES}
    for bad in _unusual_names():
        with pytest.raises(AttributeError):
            api.__getattr__(bad)
    assert {n: vars(api).get(n) for n in QUERY_NAMES} == before
    assert getattr(api, "Production", "default") == "default"
