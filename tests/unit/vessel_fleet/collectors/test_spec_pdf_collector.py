"""Synthetic rig PDF collection examples; no contractor data is embedded.

Length basis: NIST SP 811 (2008), Appendix B.8, row 'foot (ft)':
https://www.nist.gov/pml/special-publication-811/nist-guide-si-appendix-b-conversion-factors/nist-guide-si-appendix-b8
The fixture dimensions and loads below are arbitrary test inputs, not ratings.
"""

from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest

URL = "https://example.org/spec.pdf"
TEXT = """Length: 100 ft
Breadth: 50 ft
Depth: 20 ft
Moonpool: 10 ft x 5 ft
Hook Load: 1,000 kips
Custom Equipment: synthetic equipment
"""


@pytest.fixture
def module():
    from worldenergydata.vessel_fleet.collectors import spec_pdf_collector

    return spec_pdf_collector


@pytest.fixture
def collector(module):
    return module.SpecPdfCollector(name="synthetic", owner="synthetic", rate_limit=0)


@pytest.fixture
def stub_pdf(collector, monkeypatch, module):
    """Download bytes are synthetic; extraction is isolated in these unit tests."""
    paths = []
    monkeypatch.setattr(collector, "get_bytes", lambda url: b"synthetic bytes")

    def extract(path, **kwargs):
        paths.append(Path(path))
        assert paths[-1].read_bytes() == b"synthetic bytes"
        return TEXT

    monkeypatch.setattr(module, "extract_text_from_pdf", extract)
    return paths


def test_parses_rig_specs_without_field_mapping(collector, stub_pdf):
    """Hand calculation: multiply each input ft value by 0.3048 m/ft.

    100 -> 30.48 -> 30.5; 50 -> 15.24 -> 15.2; 20 -> 6.096 -> 6.1;
    10 -> 3.048 -> 3.0; 5 -> 1.524 -> 1.5, using parser rounding to
    one decimal. The 1,000 kips input requires only removing its comma.
    Conversion source: NIST SP 811 (2008), Appendix B.8, foot row.
    """
    [record] = collector.collect_from_urls({"synthetic": URL})
    assert record == {
        "VESSEL_NAME": "synthetic",
        "VESSEL_CATEGORY": "drilling_rig",
        "OWNER": "synthetic",
        "DATA_SOURCE": "contractor_spec_pdf",
        "DATA_SOURCE_URL": URL,
        "LOA_M": 30.5,
        "RAW_LENGTH_FT": 100.0,
        "BEAM_M": 15.2,
        "RAW_BREADTH_FT": 50.0,
        "DEPTH_M": 6.1,
        "RAW_DEPTH_FT": 20.0,
        "MOONPOOL_LENGTH_M": 3.0,
        "MOONPOOL_WIDTH_M": 1.5,
        "RAW_MOONPOOL_FT": "10 x 5",
        "HOOKLOAD_RATING_KIPS": 1000,
    }
    assert all(not path.exists() for path in stub_pdf)


def test_mapping_adds_custom_fields_without_overwriting_typed_specs(
    collector, stub_pdf
):
    """The direct text mapping must not replace converted metre values with ft."""
    collector.field_mapping = {"Length": "LOA_M", "Custom Equipment": "EQUIPMENT"}
    [record] = collector.collect_from_urls({"synthetic": URL})
    assert record["LOA_M"] == 30.5  # Hand calculation in the preceding test.
    assert record["EQUIPMENT"] == "synthetic equipment"


def test_mapping_cannot_overwrite_source_identity(collector, stub_pdf):
    collector.field_mapping = {"Custom Equipment": "DATA_SOURCE"}
    [record] = collector.collect_from_urls({"synthetic": URL})
    assert record["DATA_SOURCE"] == "contractor_spec_pdf"


def test_non_rig_mapping_is_preserved(collector, stub_pdf):
    collector.vessel_category = "construction_vessel"
    collector.field_mapping = {"Custom Equipment": "EQUIPMENT"}
    [record] = collector.collect_from_urls({"synthetic": URL})
    assert record["EQUIPMENT"] == "synthetic equipment"
    assert "LOA_M" not in record


@pytest.mark.parametrize("text", ["", " \n ", "Marketing: no recognised rig specs"])
def test_no_specs_returns_no_high_priority_record(
    collector, stub_pdf, monkeypatch, caplog, text, module
):
    monkeypatch.setattr(module, "extract_text_from_pdf", lambda path, **kwargs: text)
    assert collector.collect_from_urls({"synthetic": URL}) == []
    assert "synthetic" in caplog.text


def test_failed_extraction_cleans_temporary_file(
    collector, stub_pdf, monkeypatch, caplog, module
):
    paths = []

    def fail(path, **kwargs):
        paths.append(Path(path))
        raise ValueError("synthetic extraction failure")

    monkeypatch.setattr(module, "extract_text_from_pdf", fail)
    assert collector.collect_from_urls({"synthetic": URL}) == []
    assert paths and all(not path.exists() for path in paths)
    assert "synthetic extraction failure" in caplog.text


def test_failed_download_does_not_stop_batch(collector, monkeypatch, caplog, module):
    calls = []

    def download(url):
        calls.append(url)
        if url.endswith("missing.pdf"):
            raise OSError("synthetic download failure")
        return b"synthetic bytes"

    monkeypatch.setattr(collector, "get_bytes", download)
    monkeypatch.setattr(module, "extract_text_from_pdf", lambda path, **kwargs: TEXT)
    records = collector.collect_from_urls(
        {"missing": "https://example.org/missing.pdf", "synthetic": URL}
    )
    assert [record["VESSEL_NAME"] for record in records] == ["synthetic"]
    assert calls == ["https://example.org/missing.pdf", URL]
    assert "synthetic download failure" in caplog.text


def _pdf_bytes(*, image_only=False):
    """Build a PDF in memory; page coordinates and image sizes are arbitrary.

    A blank leading page exercises extraction across pages. The second page
    holds either the worked-example text or an image without a text layer.
    """
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    stream = BytesIO()
    canvas = Canvas(stream)
    canvas.showPage()
    if image_only:
        image = Image.new("RGB", (10, 10), "black")
        canvas.drawImage(ImageReader(image), 40, 600)
    else:
        text = canvas.beginText(40, 700)
        for line in TEXT.splitlines():
            text.textLine(line)
        canvas.drawText(text)
    canvas.save()
    return stream.getvalue()


def test_real_pdfplumber_extraction_and_deduplication(collector, monkeypatch):
    """The PDF dimensions follow the hand calculation above.

    A deliberately conflicting synthetic source-table length of 99.0 m must
    lose to the spec PDF, according to the existing source-priority table in
    dedup/deduplicator.py. Unstated source-table fields must remain present.
    """
    from worldenergydata.vessel_fleet.dedup.deduplicator import deduplicate_fleet

    payload = _pdf_bytes()
    monkeypatch.setattr(collector, "get_bytes", lambda url: payload)
    fleet_record = {
        "VESSEL_NAME": "synthetic",
        "DATA_SOURCE": "contractor_fleet_page",
        "LOA_M": 99.0,
        "RIG_TYPE": "drillship",
    }
    pdf_records = collector.collect_from_urls({"synthetic": URL})
    [merged] = deduplicate_fleet([fleet_record, *pdf_records])
    assert merged["LOA_M"] == 30.5
    assert merged["MOONPOOL_WIDTH_M"] == 1.5
    assert merged["HOOKLOAD_RATING_KIPS"] == 1000
    assert merged["RIG_TYPE"] == "drillship"
    assert merged["DATA_SOURCE"] == "contractor_spec_pdf"
    assert fleet_record["LOA_M"] == 99.0


def test_real_image_only_pdf_leaves_fleet_table_unchanged(
    collector, monkeypatch, caplog
):
    from worldenergydata.vessel_fleet.dedup.deduplicator import deduplicate_fleet

    payload = _pdf_bytes(image_only=True)
    monkeypatch.setattr(collector, "get_bytes", lambda url: payload)
    fleet_record = {
        "VESSEL_NAME": "synthetic",
        "DATA_SOURCE": "contractor_fleet_page",
        "RIG_TYPE": "drillship",
    }
    pdf_records = collector.collect_from_urls({"synthetic": URL})
    assert pdf_records == []
    assert deduplicate_fleet([fleet_record, *pdf_records]) == [fleet_record]
    assert "Empty PDF text" in caplog.text


def test_real_malformed_pdf_does_not_stop_batch(collector, monkeypatch, caplog):
    payload = _pdf_bytes()
    monkeypatch.setattr(
        collector,
        "get_bytes",
        lambda url: b"not a PDF" if url.endswith("bad.pdf") else payload,
    )
    records = collector.collect_from_urls(
        {"bad": "https://example.org/bad.pdf", "synthetic": URL}
    )
    assert [record["VESSEL_NAME"] for record in records] == ["synthetic"]
    assert "Failed to collect bad" in caplog.text


def test_real_pdf_preserves_wide_gap_dimensions_and_mapping(collector, monkeypatch):
    """Synthetic metric inputs are retained directly, without conversion.

    Separate positioned strings reproduce a table's wide label/value gap.
    Collapsed extraction removes that gap and loses the typed dimensions.
    """
    from reportlab.pdfgen.canvas import Canvas

    stream = BytesIO()
    canvas = Canvas(stream)
    canvas.drawString(40, 700, "DIMENSIONS")
    canvas.drawString(220, 700, "100 m (Long) x 50 m (Wide) x 20 m")
    canvas.drawString(40, 680, "Custom Equipment: synthetic equipment")
    canvas.save()
    monkeypatch.setattr(collector, "get_bytes", lambda url: stream.getvalue())
    collector.field_mapping = {"Custom Equipment": "EQUIPMENT"}

    [record] = collector.collect_from_urls({"synthetic": URL})

    assert record["LOA_M"] == 100.0
    assert record["BEAM_M"] == 50.0
    assert record["DEPTH_M"] == 20.0
    assert record["EQUIPMENT"] == "synthetic equipment"


@pytest.mark.parametrize(
    "font_size, mapping_key",
    [(12, "Custom Equipment"), (16, "Custom Equipment"), (16, "Custom  Equipment")],
)
def test_real_pdf_mapping_handles_expanded_key_spacing(
    collector, monkeypatch, font_size, mapping_key
):
    """Synthetic labels retain their mapping when layout expands word spacing."""
    from reportlab.pdfgen.canvas import Canvas

    stream = BytesIO()
    canvas = Canvas(stream)
    canvas.setFont("Helvetica", font_size)
    canvas.drawString(40, 700, "Length: 100 ft")
    canvas.drawString(40, 670, "Custom Equipment: synthetic equipment")
    canvas.save()
    monkeypatch.setattr(collector, "get_bytes", lambda url: stream.getvalue())
    collector.field_mapping = {mapping_key: "EQUIPMENT"}

    [record] = collector.collect_from_urls({"synthetic": URL})

    assert record["LOA_M"] == 30.5  # Hand calculation in the first test.
    assert " ".join(record["EQUIPMENT"].split()) == "synthetic equipment"


# --- On-disk spec PDF cache (issue #1102: 30-day TTL) -----------------------
#
# Time basis: 1 day = 24 x 60 x 60 = 86,400 s (Python datetime docs), so the
# 30-day TTL is 2,592,000 s. An entry is reused while its age is at most the
# TTL, equality included, and downloaded again once it is older.

TTL_S = 30 * 86_400  # 2,592,000 s


@pytest.fixture
def cached(module, tmp_path, monkeypatch):
    """A cached collector whose downloads and extractions are counted.

    The bytes are synthetic. Time is frozen: ``clock[0]`` is the current time
    the collector sees, in seconds since the epoch.
    """
    downloads = []
    extracted = []
    clock = [1_700_000_000.0]
    cache = module.SpecPdfCollector(
        name="synthetic",
        owner="synthetic",
        rate_limit=0,
        cache_dir=tmp_path / "spec_cache",
    )

    def download(url):
        downloads.append(url)
        return b"%PDF synthetic " + str(len(downloads)).encode()

    def extract(path, **kwargs):
        extracted.append(Path(path).read_bytes())
        return TEXT

    monkeypatch.setattr(cache, "get_bytes", download)
    monkeypatch.setattr(module, "extract_text_from_pdf", extract)
    monkeypatch.setattr(module.time, "time", lambda: clock[0])
    return cache, downloads, extracted, clock


def _entry_name(url):
    import hashlib

    return hashlib.sha256(url.encode("utf-8")).hexdigest() + ".pdf"


def _set_age(entry, clock, age_s):
    import os

    written = clock[0] - age_s
    os.utime(entry, (written, written))


def test_default_ttl_is_thirty_days(module):
    assert module.SPEC_CACHE_TTL_DAYS == 30
    assert module.DEFAULT_SPEC_CACHE_DIR.as_posix().endswith(
        "data/modules/vessel_fleet/.local/spec_cache"
    )


def test_no_cache_dir_downloads_every_call(module, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    collector = module.SpecPdfCollector(name="s", owner="s", rate_limit=0)
    downloads = []
    monkeypatch.setattr(
        collector, "get_bytes", lambda url: downloads.append(url) or b"%PDF x"
    )
    monkeypatch.setattr(module, "extract_text_from_pdf", lambda path, **kw: TEXT)
    first = collector.collect_from_urls({"synthetic": URL})
    second = collector.collect_from_urls({"synthetic": URL})
    assert collector.cache_dir is None
    assert first == second
    assert downloads == [URL, URL]
    assert not any(tmp_path.rglob("*.pdf"))


@pytest.mark.parametrize("mode", ["expired", "disabled", "empty"])
def test_pdf_refresh_reaches_http(module, monkeypatch, tmp_path, mode):
    collector = module.SpecPdfCollector(
        name="s",
        owner="s",
        rate_limit=0,
        cache_dir=None if mode == "disabled" else tmp_path,
        cache_ttl_days=1 / 96,
    )
    old = b"" if mode == "empty" else b"Hook Load: 1,000 kips"
    new = b"Hook Load: 800 kips"
    get = Mock(side_effect=[Mock(content=old), Mock(content=new)])
    monkeypatch.setattr(collector.session, "get", get)
    monkeypatch.setattr(
        module, "extract_text_from_pdf", lambda path, **kw: Path(path).read_text()
    )
    urls = {"synthetic": URL}
    first = collector.collect_from_urls(urls)
    if old:
        assert first[0]["HOOKLOAD_RATING_KIPS"] == 1000
    else:
        assert first == []
    entry = tmp_path / _entry_name(URL)
    if mode == "expired":
        _set_age(entry, [module.time.time()], 901)

    [record] = collector.collect_from_urls(urls)
    assert record["HOOKLOAD_RATING_KIPS"] == 800
    assert get.call_count == 2
    if mode != "disabled":
        assert entry.read_bytes() == new


def test_entry_is_named_by_the_url_digest(cached):
    collector, downloads, extracted, _ = cached
    collector.collect_from_urls({"synthetic": URL})
    entries = sorted(p.name for p in collector.cache_dir.iterdir())
    assert entries == [_entry_name(URL)]
    assert (collector.cache_dir / _entry_name(URL)).read_bytes() == b"%PDF synthetic 1"
    assert extracted == [b"%PDF synthetic 1"]


@pytest.mark.parametrize(
    "age_s, reused",
    [
        (TTL_S - 1, True),  # 2,591,999 s: just before expiry
        (TTL_S, True),  # 2,592,000 s: exactly 30 days, still reused
        (TTL_S + 1, False),  # 2,592,001 s: refreshed
    ],
)
def test_ttl_boundary(cached, age_s, reused):
    collector, downloads, extracted, clock = cached
    first = collector.collect_from_urls({"synthetic": URL})
    entry = collector.cache_dir / _entry_name(URL)
    _set_age(entry, clock, age_s)

    second = collector.collect_from_urls({"synthetic": URL})
    assert first == second
    if reused:
        assert downloads == [URL]
        assert entry.read_bytes() == b"%PDF synthetic 1"
        assert extracted == [b"%PDF synthetic 1", b"%PDF synthetic 1"]
    else:
        assert downloads == [URL, URL]
        assert entry.read_bytes() == b"%PDF synthetic 2"
        assert extracted == [b"%PDF synthetic 1", b"%PDF synthetic 2"]


def test_entries_are_keyed_by_url(cached):
    collector, downloads, _, _ = cached
    other = "https://example.org/other.pdf"
    collector.collect_from_urls({"a": URL, "b": other, "c": URL})
    assert downloads == [URL, other]
    assert sorted(p.name for p in collector.cache_dir.iterdir()) == sorted(
        [_entry_name(URL), _entry_name(other)]
    )


def test_failed_or_empty_download_is_not_cached(cached, monkeypatch, caplog):
    collector, _, extracted, _ = cached
    monkeypatch.setattr(collector, "get_bytes", lambda url: b"")
    assert collector.collect_from_urls({"synthetic": URL}) == []
    assert not collector.cache_dir.exists() or not any(collector.cache_dir.iterdir())

    def fail(url):
        raise OSError("synthetic download failure")

    monkeypatch.setattr(collector, "get_bytes", fail)
    assert collector.collect_from_urls({"synthetic": URL}) == []
    assert not collector.cache_dir.exists() or not any(collector.cache_dir.iterdir())
    assert "synthetic download failure" in caplog.text
    assert extracted == []


def test_empty_cache_file_is_downloaded_again(cached):
    collector, downloads, extracted, _ = cached
    collector.cache_dir.mkdir(parents=True)
    (collector.cache_dir / _entry_name(URL)).write_bytes(b"")
    collector.collect_from_urls({"synthetic": URL})
    assert downloads == [URL]
    assert extracted == [b"%PDF synthetic 1"]
    assert (collector.cache_dir / _entry_name(URL)).read_bytes() == b"%PDF synthetic 1"


def test_nonpositive_ttl_is_refused(module, tmp_path):
    for ttl in (0, -1, float("nan")):
        with pytest.raises(ValueError, match="cache_ttl_days"):
            module.SpecPdfCollector(
                name="s", owner="s", cache_dir=tmp_path, cache_ttl_days=ttl
            )
