"""Synthetic examples for optional lifecycle asset-page publication.

The literal HTML below defines the expected bytes and links independently of
the publisher. No generated reports or named real facilities are needed.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "build_pages.py"
INDEX_HTML = (
    b'<!doctype html><a href="assets/fixture_assets.html#facility">'
    b"Synthetic field assets</a>\r\n"
)
ASSET_HTML = """<!doctype html>
<meta charset="utf-8">
<a href="../index.html">Lifecycle gallery</a>
<section id="facility">
  <a href="#asset">Facility → asset</a>
  <section id="asset">
    <a href="#component">Asset → component</a>
    <section id="component">
      <a href="../../index.html#engineering">Component → engineering</a>
    </section>
  </section>
</section>
""".replace(
    "\n", "\r\n"
).encode(
    "utf-8"
)


@pytest.fixture
def lifecycle_builder(tmp_path, monkeypatch):
    """Redirect every report and publication path to a synthetic tree."""
    spec = importlib.util.spec_from_file_location(
        "build_pages_assets_under_test", SCRIPT
    )
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    public = tmp_path / "public"
    reports = tmp_path / "reports"
    monkeypatch.setattr(builder, "PUBLIC", public)
    monkeypatch.setattr(builder, "ASSETS", public / "assets")
    monkeypatch.setattr(builder, "REPORTS", reports)
    lifecycle = reports / "lower_tertiary" / "lifecycle"
    lifecycle.mkdir(parents=True)
    (lifecycle / "index.html").write_bytes(INDEX_HTML)
    return builder, lifecycle


def test_lifecycle_asset_pages_publish_without_link_rewrite(lifecycle_builder):
    builder, lifecycle = lifecycle_builder
    assets = lifecycle / "assets"
    assets.mkdir()
    (assets / "fixture_assets.html").write_bytes(ASSET_HTML)

    builder.build_lower_tertiary({})

    published = builder.PUBLIC / "lifecycle"
    assert (published / "index.html").read_bytes() == INDEX_HTML
    page = (published / "assets" / "fixture_assets.html").read_bytes()
    assert page == ASSET_HTML
    assert b'href="../index.html"' in page
    assert b'href="#asset"' in page
    assert b'href="#component"' in page
    assert b'href="../../index.html#engineering"' in page
    metadata = json.loads(
        (builder.PUBLIC / "war-methodology.json").read_text(encoding="utf-8")
    )
    assert metadata == builder.methodology_metadata()


def test_missing_asset_directory_is_optional(lifecycle_builder):
    builder, lifecycle = lifecycle_builder
    assert not (lifecycle / "assets").exists()

    builder.build_lower_tertiary({})

    published = builder.PUBLIC / "lifecycle"
    assert (published / "index.html").read_bytes() == INDEX_HTML
    assert not (published / "assets").exists()
    metadata = json.loads(
        (builder.PUBLIC / "war-methodology.json").read_text(encoding="utf-8")
    )
    assert metadata == builder.methodology_metadata()


def test_asset_templates_are_not_published(lifecycle_builder):
    builder, lifecycle = lifecycle_builder
    assets = lifecycle / "assets"
    assets.mkdir()
    (assets / "fixture_assets.html").write_bytes(ASSET_HTML)
    (assets / "lifecycle_template.html").write_bytes(b"<html>Template only</html>\n")
    (assets / "notes.txt").write_bytes(b"Unpublished notes\n")

    builder.build_lower_tertiary({})

    published = builder.PUBLIC / "lifecycle" / "assets"
    assert {path.name for path in published.iterdir()} == {"fixture_assets.html"}
    assert (published / "fixture_assets.html").read_bytes() == ASSET_HTML


@pytest.fixture
def stones_bundle(lifecycle_builder):
    builder, lifecycle = lifecycle_builder
    assets = lifecycle / "assets"
    assets.mkdir()
    name = "stones_assets.html"
    original = (
        builder.ROOT / "reports/lower_tertiary/lifecycle/assets" / name
    ).read_bytes()
    (assets / name).write_bytes(original)
    bundle = builder.REPORTS / "bsee/field_infrastructure/stones"
    bundle.mkdir(parents=True)
    field = {"field_name": "Stones", "field_code": "A1"}
    (bundle / "field_context.json").write_text(json.dumps(field))
    summary = dict(field, pipeline_segment_count=1, appurtenance_count=2)
    (bundle / "engineering_summary.json").write_text(json.dumps(summary))
    (bundle / "structures.csv").write_text("asset_type,structure_name\nhost,Demo\n")
    (bundle / "documents.csv").write_text("document_id\n")
    (bundle / "pipeline_segments.csv").write_text("segment_number\n123\n123\n")
    (bundle / "appurtenances.csv").write_text(
        "segment_number,appurtenance_type\n123,RISER\n404,WELL\n"
    )

    return bundle, assets, name, original


@pytest.mark.parametrize(
    "key, value",
    [("field_code", "B2"), ("pipeline_segment_count", 2), ("appurtenance_count", 3)],
)
def test_stones_rejects_conflicting_inventory(
    lifecycle_builder, stones_bundle, key, value
):
    builder, _ = lifecycle_builder
    bundle, _, _, _ = stones_bundle
    path = bundle / "engineering_summary.json"
    summary = json.loads(path.read_text())
    summary[key] = value
    path.write_text(json.dumps(summary))
    with pytest.raises(ValueError, match=key):
        builder.build_lower_tertiary({})
    assert not (builder.PUBLIC / "lifecycle/assets/stones_register.html").exists()


@pytest.mark.parametrize("alias", ["123.0", "00123"])
def test_stones_segment_alias_is_one_group(lifecycle_builder, stones_bundle, alias):
    builder, _ = lifecycle_builder
    bundle, _, _, _ = stones_bundle
    (bundle / "pipeline_segments.csv").write_text(f"segment_number\n123\n{alias}\n")
    path = bundle / "engineering_summary.json"
    summary = json.loads(path.read_text())
    path.write_text(json.dumps(dict(summary, pipeline_segment_count=2)))
    with pytest.raises(ValueError, match="pipeline_segment_count"):
        builder.build_lower_tertiary({})
    register = builder.PUBLIC / "lifecycle/assets/stones_register.html"
    assert not register.exists()

    path.write_text(json.dumps(summary))
    builder.build_lower_tertiary({})
    html = register.read_text()
    assert html.count('<details class="segment"') == 1
    assert html.count('<div class="segment-record">') == 2


@pytest.mark.parametrize("cell", ["NaN", "True", "123..0", "123.5", "   ", None])
def test_stones_rejects_unusable_segment(lifecycle_builder, stones_bundle, cell):
    builder, _ = lifecycle_builder
    bundle, _, _, _ = stones_bundle
    inventory = "other\n123\n" if cell is None else f'segment_number\n"{cell}"\n'
    (bundle / "pipeline_segments.csv").write_text(inventory)
    with pytest.raises(ValueError, match="segment_number"):
        builder.build_lower_tertiary({})


def test_stones_overview_links_to_verified_component_inventory(
    lifecycle_builder, stones_bundle
):
    builder, _ = lifecycle_builder
    bundle, assets, name, original = stones_bundle
    builder.build_lower_tertiary({})

    published = builder.PUBLIC / "lifecycle/assets"
    assert (
        b'href="stones_register.html#pipeline-components"'
        in (published / name).read_bytes()
    )
    register = (published / "stones_register.html").read_text()
    assert 'href="stones_assets.html"' in register
    assert 'id="pipeline-components"' in register
    assert "Demo" in register and "Segment 123" in register
    assert "Component 1: RISER" in register
    assert "No matching segment inventory" in register
    assert (assets / name).read_bytes() == original

    (bundle / "field_context.json").write_text('{"field_name":"Julia"}')
    with pytest.raises(ValueError, match="field name"):
        builder.build_lower_tertiary({})
