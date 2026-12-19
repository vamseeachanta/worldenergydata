"""Every configured source URL is well formed; the freshness register is in sync.

Cheap and offline: parses config files and the source contract, never opens a
connection.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "audit"))

import render_freshness_register as register_mod  # noqa: E402

CONFIG_DIR = REPO_ROOT / "config"
CONTRACT_PATH = REPO_ROOT / "data" / "source-refresh-acceptance-contract.json"

HOST_RE = re.compile(
    r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$", re.IGNORECASE
)
# Template placeholders such as {station_id} are allowed in paths and queries.
PLACEHOLDER_RE = re.compile(r"\{[A-Za-z_][A-Za-z0-9_.]*\}")


def url_problem(url: str) -> str | None:
    """Return why ``url`` is malformed, or None when it is well formed."""
    if url != url.strip() or re.search(r"\s", url):
        return "contains whitespace"
    parts = urlsplit(PLACEHOLDER_RE.sub("x", url))
    if parts.scheme not in {"http", "https"}:
        return f"scheme {parts.scheme!r} is not http(s)"
    if parts.username or parts.password:
        return "embeds credentials"
    if not parts.hostname or not HOST_RE.match(parts.hostname):
        return f"host {parts.hostname!r} is not a valid DNS name"
    try:
        parts.port  # noqa: B018 - raises ValueError on a bad port
    except ValueError:
        return "invalid port"
    if re.search(r"[<>\"{}|\\^`]", parts.path + parts.query):
        return "contains characters that must be percent-encoded"
    return None


def _walk_strings(node, trail=()):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _walk_strings(value, (*trail, str(key)))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _walk_strings(value, (*trail, str(index)))
    elif isinstance(node, str):
        yield trail, node


def _is_url_field(trail: tuple[str, ...], value: str) -> bool:
    """True for any value under a URL-named key, or any http(s) value.

    Values under URL keys are collected whatever they contain, so a value that
    lost its scheme (``www.example.org/x``, ``https//example.org``) is checked
    and rejected rather than skipped. The one exemption is a root-relative
    path (``/dashboardPozos.html``), which loaders join to a sibling base URL.
    """
    key = next((part for part in reversed(trail) if not part.isdigit()), "").lower()
    looks_like_url_key = key == "urls" or key.endswith("url")
    if looks_like_url_key:
        return not value.startswith("/")
    return value.startswith(("http://", "https://"))


def configured_urls() -> list[tuple[str, str]]:
    """(origin, url) for every source URL in config/ and the source contract."""
    found: list[tuple[str, str]] = []
    for path in sorted(CONFIG_DIR.rglob("*")):
        if path.suffix in {".yml", ".yaml"}:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        elif path.suffix == ".json":
            data = json.loads(path.read_text(encoding="utf-8"))
        else:
            continue
        rel = path.relative_to(REPO_ROOT).as_posix()
        for trail, value in _walk_strings(data):
            if _is_url_field(trail, value):
                found.append((f"{rel}:{'.'.join(trail)}", value))

    contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    for row in contract["sources"]:
        for value in str(row["source_url_or_api"]).split(";"):
            value = value.strip()
            if "://" in value:  # other entries are repo-local paths
                found.append((f"contract:{row['module_id']}", value))
    return found


CONFIGURED = configured_urls()


def test_collects_a_meaningful_number_of_urls():
    assert len(CONFIGURED) > 50


@pytest.mark.parametrize(("origin", "url"), CONFIGURED, ids=[o for o, _ in CONFIGURED])
def test_configured_url_is_well_formed(origin, url):
    problem = url_problem(url)
    assert problem is None, f"{origin}: {url!r} {problem}"


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("ftp://example.org/x", "scheme"),
        ("https://", "host"),
        ("https://bad host.org/", "whitespace"),
        ("https://user:pw@example.org/", "credentials"),
        ("https://localhost/x", "host"),
        ("https://example.org:99999/", "port"),
        ("www.example.org/data", "scheme"),
    ],
)
def test_url_problem_rejects_malformed(url, reason):
    assert reason in (url_problem(url) or "")


@pytest.mark.parametrize(
    ("trail", "value", "collected"),
    [
        (("source", "url"), "www.example.org/data", True),
        (("source", "url"), "https//example.org/data", True),
        (("source", "urls", "0"), "example.org", True),
        (("sih", "sections", "wells", "url"), "/dashboardPozos.html", False),
        (("source", "note"), "see the manual", False),
        (("source", "note"), "https://example.org/", True),
    ],
)
def test_url_fields_are_collected_even_without_a_scheme(trail, value, collected):
    assert _is_url_field(trail, value) is collected


def test_url_problem_accepts_templates():
    assert url_problem("https://www.datos.gov.co/api/views/{dataset_id}.json") is None


# --- freshness register ---------------------------------------------------

REGISTER = register_mod.load_register()
REQUIRED_FIELDS = {
    "name",
    "publisher",
    "urls",
    "fetched",
    "newest_data",
    "newest_data_basis",
    "publisher_cadence",
    "repo_cadence",
    "module",
}


def _module_exists(token: str) -> bool:
    if "/" in token:  # repo path such as scripts/eia/refresh_prices.py
        return (REPO_ROOT / token.split(" ")[0]).exists()
    rel = Path(*token.split("."))
    roots = [REPO_ROOT / "src", *REPO_ROOT.glob("packages/*/src")]
    return any(
        (root / rel).with_suffix(".py").exists()
        or (root / rel / "__init__.py").exists()
        for root in roots
    )


@pytest.mark.parametrize("source", REGISTER["sources"], ids=lambda s: s["name"][:40])
def test_register_row_is_complete(source):
    assert REQUIRED_FIELDS <= source.keys()
    assert source["urls"], "at least one URL"
    for url in source["urls"]:
        assert url_problem(url) is None, f"{url!r} {url_problem(url)}"
    if source["newest_data"] is not None:
        register_mod.date.fromisoformat(str(source["newest_data"]))
    for token in str(source["module"]).split(";"):
        token = token.strip()
        assert _module_exists(token), f"loading module {token!r} not found"


def test_register_doc_matches_yaml():
    doc = register_mod.DOC_PATH.read_text(encoding="utf-8")
    assert doc == register_mod.render(REGISTER), (
        "docs/data-freshness-register.md is out of date; run "
        "python scripts/audit/render_freshness_register.py"
    )


def test_staleness_rule():
    as_of = register_mod.date(2026, 12, 19)
    row = {"newest_data": "2026-11-01", "repo_cadence": "monthly"}
    assert register_mod.staleness(row, as_of) == ("current", 48)
    row["newest_data"] = "2026-10-01"
    assert register_mod.staleness(row, as_of)[0] == "stale"
    assert register_mod.staleness({"newest_data": None}, as_of)[0] == "no data in repo"
