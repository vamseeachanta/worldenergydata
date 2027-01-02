"""Tests for the per-domain static-site builder (scripts/build_pages.py, P2 #528).

These verify the per-domain build isolation contract:
- a full build (no args) renders the whole site;
- ``--domains lower_tertiary`` builds just that domain + the landing index and
  leaves a pre-seeded foreign-domain file untouched (incremental compose);
- ``--clean`` wipes the tree;
- the landing index is always regenerated.

The builder writes to module-level ``PUBLIC``/``ASSETS`` paths under the repo;
we redirect those to a tmp dir so tests never touch the working tree.
"""

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "build_pages.py"


@pytest.fixture
def bp(tmp_path, monkeypatch):
    """Import build_pages with PUBLIC/ASSETS redirected to a tmp dir."""
    spec = importlib.util.spec_from_file_location("build_pages_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    public = tmp_path / "public"
    monkeypatch.setattr(mod, "PUBLIC", public)
    monkeypatch.setattr(mod, "ASSETS", public / "assets")
    return mod


def test_full_build_renders_whole_site(bp):
    bp.build()
    public = bp.PUBLIC
    assert (public / "index.html").exists()
    assert (public / "assets" / "style.css").exists()
    # Lower-Tertiary surface present.
    assert (public / "portfolio.html").exists()
    assert (public / "benchmark.html").exists()
    econ = list(public.glob("economics-*.html"))
    assert econ, "expected per-field economics pages"


def test_lower_tertiary_publishes_explorer_sidecar(bp):
    # Explorer shell contract (#946): the enriched-payload sidecar deploys
    # next to the posters so /field-atlas/ can fetch ../lifecycle/_explorer.json.
    bp.build(domains=["lower_tertiary"])
    sidecar = bp.PUBLIC / "lifecycle" / "_explorer.json"
    assert sidecar.exists()
    data = json.loads(sidecar.read_text())
    assert data["fields"], "explorer field payloads present"
    assert "wells" in data


def test_field_atlas_withholds_global_feed(bp):
    bp.build(domains=["field-atlas"])
    assert not (bp.PUBLIC / "field-atlas/_atlas_feed.json").exists()
    page = (bp.PUBLIC / "field-atlas/index.html").read_text()
    assert "held privately pending redistribution-terms review" in page


def test_all_regions_gulf_card_matches_public_reports(bp):
    from catalog_badges import badge_for, load_scorecard

    bp.build(domains=["field_development", "lower_tertiary"])
    page = (bp.PUBLIC / "all-regions-atlas.html").read_text(encoding="utf-8")
    source = (
        bp.REPORTS / "lower_tertiary/lt_well_benchmark_lower_tertiary_2010_latest.csv"
    )
    with source.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    wellbores = {row["api12"] for row in rows}
    groups = {row["field"] for row in rows}
    assert len(wellbores) == len(rows)
    assert wellbores and all(
        w and w.isascii() and w.isdigit() and len(w) == 12 for w in wellbores
    )
    assert groups and all(f and f.strip() for f in groups)
    wells = {w[:10] for w in wellbores}  # API10 well number; suffix is the wellbore
    big_foot = sum(row["field"] == "Big Foot" for row in rows)
    assert (len(rows), len(wells), len(groups), big_foot) == (56, 55, 7, 8)
    assert (
        f"{len(wellbores)} producing wellbores across {len(groups)} "
        "benchmark development groups" in page
    )
    assert f"share {len(wells)} well numbers" in page
    assert "the 7 groups cover 9 fields" in page
    assert f"Big Foot ({big_foot} of {len(rows)} wellbores)" in page
    assert "Miocene" in page
    assert " fields</p>" not in page and "Lower Tertiary wells" not in page
    assert "<h1>All-regions field atlas</h1>" in page
    assert "held privately pending redistribution-terms review" in page
    assert "<table" not in page and "<script" not in page
    assert "bsee-matched/" not in page
    statuses = load_scorecard(bp.ROOT / "data/freshness-scorecard.json")
    badge, _, _ = badge_for("US", statuses)
    assert f'<span class="badge">{badge}</span> US Gulf of Mexico' in page

    posters = list((bp.PUBLIC / "lifecycle").glob("*_lifecycle.html"))
    assert posters and f"{len(posters)} field life-cycle pages" in page
    for target in ("benchmark.html", "lifecycle/index.html", "economics-julia.html"):
        assert f'href="{target}"' in page
        assert (bp.PUBLIC / target).is_file()


def test_all_regions_entry_points_describe_available_coverage(bp):
    bp.build(domains=["field_development", "capabilities"])
    home = (bp.PUBLIC / "index.html").read_text(encoding="utf-8")
    hub = (bp.PUBLIC / "capabilities/insights.html").read_text(encoding="utf-8")
    for text, prefix in ((home, ""), (hub, "../")):
        card = text.split(f'href="{prefix}all-regions-atlas.html"')[1].split("</a>")[0]
        assert "Gulf benchmark wellbores" in card
        assert "Lower Tertiary wells" not in card
        assert "held privately pending redistribution-terms review" in card
        assert "205 countries" not in card
    matched = home.split('href="field-development/bsee-matched/index.html"')[1].split(
        "</a>"
    )[0]
    assert "withheld" in matched and "115" not in matched


def test_partial_build_only_touches_its_domain(bp):
    public = bp.PUBLIC
    # Seed a foreign domain's output as if restored from cache.
    (public / "subsea").mkdir(parents=True)
    seeded = public / "subsea" / "index.html"
    seeded.write_text("<html>seeded subsea</html>", encoding="utf-8")

    bp.build(domains=["lower_tertiary"])

    # Foreign domain output survives the incremental build.
    assert seeded.read_text(encoding="utf-8") == "<html>seeded subsea</html>"
    # Lower-Tertiary + landing index were (re)built.
    assert (public / "index.html").exists()
    assert (public / "portfolio.html").exists()


def test_index_always_regenerated(bp):
    public = bp.PUBLIC
    bp.build(domains=["lower_tertiary"])
    first = (public / "index.html").read_text(encoding="utf-8")
    # Rebuild with no domains: index must still be (re)written over the tree.
    (public / "index.html").unlink()
    bp.build(domains=[])
    assert (public / "index.html").exists()
    assert (public / "index.html").read_text(encoding="utf-8") == first


def test_clean_wipes_tree(bp):
    public = bp.PUBLIC
    (public / "subsea").mkdir(parents=True)
    (public / "subsea" / "index.html").write_text("stale", encoding="utf-8")
    bp.build(clean=True)
    assert not (public / "subsea").exists()
    assert (public / "index.html").exists()


def test_unknown_domain_raises(bp):
    with pytest.raises(SystemExit):
        bp.build(domains=["does_not_exist"])


def test_field_development_domain_publishes_self_contained_surfaces(bp):
    public = bp.PUBLIC
    bp.build(domains=["field_development"])
    fd = public / "field-development"
    # Single self-contained pages copied flat.
    assert (fd / "showcase.html").exists()
    assert (fd / "playbook.html").exists()
    # Multi-page report sets copied as whole trees (index + per-field pages).
    assert (fd / "portfolio" / "index.html").exists()
    assert (fd / "bsee-matched" / "index.html").exists()
    assert len(list((fd / "bsee-matched").glob("*.html"))) > 50
    # The withdrawn showcase carries an explicit availability notice.
    assert "redistribution-terms review" in (fd / "showcase.html").read_text()
    # JSON sidecars are not published.
    assert not list(fd.rglob("*.json"))


def test_field_development_publishes_spain_cores_without_json_sidecar(
    bp, tmp_path, monkeypatch
):
    reports = tmp_path / "reports"
    src = reports / "field_development"
    src.mkdir(parents=True)
    (src / "spain_cores.html").write_text(
        "<!doctype html><html><body>Spain CORES</body></html>",
        encoding="utf-8",
    )
    (src / "spain_cores.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(bp, "REPORTS", reports)

    bp.build(domains=["field_development"])

    fd = bp.PUBLIC / "field-development"
    index = (bp.PUBLIC / "index.html").read_text(encoding="utf-8")
    assert (fd / "spain-cores.html").exists()
    assert not (fd / "spain_cores.json").exists()
    assert 'href="field-development/spain-cores.html"' in index
    assert "Spain CORES" in index
    assert "Field-Development Playbook" in index
    assert "Offshore Field-Development Playbook" not in index


def test_landing_links_the_field_development_showcase(bp):
    bp.build()  # full build
    index = (bp.PUBLIC / "index.html").read_text(encoding="utf-8")
    assert "Field-Development Playbook" in index
    assert 'href="field-development/showcase.html"' in index
    assert 'href="field-development/playbook.html"' in index


def test_pressure_atlas_domain_publishes_self_contained(bp):
    # Registry consistency: the domain is registered and has its reports dir.
    assert "pressure-atlas" in bp.DOMAINS
    assert (Path(bp.REPORTS) / "pressure-atlas").is_dir()

    bp.build()  # full build renders every registered domain

    published = bp.PUBLIC / "pressure-atlas" / "index.html"
    assert published.exists(), "pressure-atlas domain did not publish index.html"

    # Real, traceable tokens straight from reports/pressure-atlas/_pressure.json:
    # the atlas title, plus either the top onshore field (HUGOTON GAS AREA) or
    # Anchor's disclosed 25,000-psi reservoir pressure. Proves the page shipped
    # self-contained with honest data, not an empty shell.
    text = published.read_text(encoding="utf-8")
    lowered = text.lower()
    assert "pressure atlas" in lowered
    assert "hugoton" in lowered or "25,000" in text


def test_registry_keys_match_reports_dirs(bp):
    # Each registered domain key should correspond to a reports/<domain>/ dir.
    reports = Path(bp.REPORTS)
    for name in bp.DOMAINS:
        assert (
            reports / name
        ).is_dir(), f"DOMAINS key {name!r} has no reports/{name}/ dir"


def test_capabilities_overview_is_a_redirect_stub_to_the_hub(bp):
    # C10 (workspace-hub#3485 / #3494, decision A): the /capabilities/ OVERVIEW page
    # redirects to the single canonical surface (aceengineer.com/capabilities) instead
    # of carrying divergent capability copy that could figure-drift or cannibalize SEO.
    # This guards against the divergent overview creeping back in.
    bp.build_capabilities({})
    out = bp.PUBLIC / "capabilities" / "index.html"
    assert out.exists()
    html = out.read_text()
    assert 'rel="canonical"' in html
    assert "https://www.aceengineer.com/capabilities/" in html
    assert 'http-equiv="refresh"' in html
    assert 'content="noindex, follow"' in html
    # the old hand-authored overview copy must not return to this page
    assert "Capability Showcase" not in html


def test_capability_publication_scope_matches_built_reports(bp):
    """Use the isolated Pages builder fixture to check the published cards and map."""
    from bs4 import BeautifulSoup

    from scripts.capabilities.build_onepagers import _SITE, SPECS

    bp.build()
    routes = {s["id"]: s["path"] for s in SPECS if s["kind"] == "work"}
    for key, path in routes.items():
        card = bp.PUBLIC / "capabilities/pdf" / f"{key}.html"
        content = BeautifulSoup(card.read_text(encoding="utf-8"), "html.parser")
        withheld = content.title.get_text().startswith("Data unavailable")
        assert withheld == key.startswith("fd-"), key
        links = [a.get("href") for a in content.select("a.live")]
        assert links == ([] if withheld else [f"{_SITE}/{path}"]), key
    for page in bp.PUBLIC.glob("economics-*.html"):
        assert routes.setdefault(page.stem, page.name) == page.name

    doc = (bp.ROOT / "docs/modules/repository-architecture.md").read_text(
        encoding="utf-8"
    )
    section = doc.partition("## Capability publication scope\n")[2].split("\n## ")[0]
    economics = section.partition("- **Economics.**")[2].partition("\n- **")[0]
    assert "](../data-sources/economics-release.md)" in economics
    assert "#978" in economics
    rows = {}
    for line in section.splitlines():
        if line.startswith("| `"):
            key, path, group, backing, evidence = line.strip("| ").split(" | ")
            key = key.strip("`")
            assert key not in rows, key
            rows[key] = (path.strip("`"), group, backing, evidence)
    assert {key: row[0] for key, row in rows.items()} == routes

    source = bp.REPORTS / "lower_tertiary/lifecycle/_performance.json"
    fields = json.loads(source.read_text(encoding="utf-8"))["fields"]
    for key, (path, group, backing, evidence) in rows.items():
        page = bp.PUBLIC / path
        if page.is_dir():
            page /= "index.html"
        html = page.read_text(encoding="utf-8")
        assert group in {
            "economics",
            "explorer",
            "field-development",
            "marine-safety",
            "standards",
        }
        assert backing == ("release" if key in {"well-path", "ms-exec"} else "table")
        assert (evidence == "unverified") == ('<p class="unverified">' in html), key
        assert (evidence == "unavailable") == ("<title>Data unavailable" in html), key
        if key == "benchmark":
            assert '<h1 id="lower-tertiary-well-benchmarking">' in html
        if key.startswith("economics-"):
            assert group == "economics"
            slug = key.removeprefix("economics-")
            assert evidence == (
                fields[slug]["economics_status"] if slug in fields else "absent"
            ), slug


def test_calendar_insight_download_and_labels(bp):
    """Published report downloads must resolve beside their HTML page."""
    bp.build(domains=["lower_tertiary", "capabilities"])
    hub = (bp.PUBLIC / "capabilities" / "insights.html").read_text().lower()
    assert "rig-days" not in hub
    assert "learning curve" not in hub
    spec = importlib.util.spec_from_file_location(
        "calendar_insights", SCRIPT.parent / "lower_tertiary/build_drilling_insights.py"
    )
    insights = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(insights)
    stats = insights.compute_stats(insights.load_wells(insights.DEFAULT_SOURCE))
    assert f"{stats['n_calendar']} of {stats['n_wellbores']}" in hub
    assert (
        f'<div class="v">{stats["median_days"]:.1f} <small>median calendar days</small>'
        in hub
    )
    page = (bp.PUBLIC / "drilling-insights.html").read_text()
    assert (bp.PUBLIC / "lt_drilling_insights.csv").is_file()
    assert "Calendar cycle time" in page
    assert "Calendar cycle time" in (bp.PUBLIC / "index.html").read_text()
    assert "burned 11,124 rig-days" not in (bp.PUBLIC / "index.html").read_text()


def test_partial_build_removes_stale_restricted_feed(bp):
    target = bp.PUBLIC / "field-atlas/_atlas_feed.json"
    target.parent.mkdir(parents=True)
    target.write_text('{"synthetic_stale_payload": true}')
    bp.build(domains=["field-atlas"])
    assert not target.exists()
