import json
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from threading import Event, current_thread

import numpy as np
import pytest

from tests.unit.federal_acreage.fixture_paths import EXAMPLE_DIR, FIXTURE
from worldenergydata.federal_acreage.evidence import evaluate
from worldenergydata.federal_acreage.provider import FixtureRecordProvider
from worldenergydata.federal_acreage.report import render_html, write_outputs


class TableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables = []
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tables.append([])
        elif tag == "tr":
            self.tables[-1].append([])
        elif tag in {"td", "th"}:
            self.cell = ""

    def handle_data(self, data):
        if self.cell is not None:
            self.cell += data

    def handle_endtag(self, tag):
        if tag in {"td", "th"}:
            self.tables[-1][-1].append(self.cell)
            self.cell = None


def expected_area(item):
    if item.value is not None:
        return f"{item.value:.3f}"
    return f"unavailable ({item.status}: {item.note})"


def assert_record_cells(html, result):
    parser = TableParser()
    parser.feed(html)
    inputs, _, records, _, _ = parser.tables
    assert dict(inputs[1:])["aliquots"] == ", ".join(result.tract.aliquots)
    assert len(records[1:]) == len(result.records)
    for cells, record in zip(records[1:], result.records):
        assert cells[0] == record.record_serial
        assert cells[8] == expected_area(record.area_acres)
        assert cells[9] == expected_area(record.intersect_acres)
    for table in parser.tables:
        for row in table:
            for cell in row:
                assert cell != "None"
                assert not any(token in cell for token in ("{'", "['", "model_dump"))


def test_report_contract_and_determinism(tmp_path):
    provider = FixtureRecordProvider(FIXTURE)
    result = evaluate(provider.tract, *provider.records_for_tract(provider.tract))
    outputs = write_outputs(result, tmp_path, "pilot")
    before = {key: path.read_bytes() for key, path in outputs.items()}
    html = outputs["report_html"].read_text()
    assert_record_cells(html, result)
    assert "derived-no-record" in html
    assert result.acreage.no_record_acres.note in html
    assert "Derived from tract-input and fixture-mlrs-synthetic" in html
    payload = json.loads(outputs["result_json"].read_text())
    assert payload == result.model_dump(mode="json")
    for sourced in payload["acreage"].values():
        assert f'{sourced["value"]:.3f}' in html
    for text in [
        "evidence_partial",
        "FIXTURE-DATA",
        "PILOT-TRACT-A",
        "Federal land records are not evidence of title.",
        "County recorder / title-chain records were NOT evaluated.",
    ]:
        assert text in html
    for forbidden in ["<script", "<link ", "src=", "url(", "@import"]:
        assert forbidden not in html
    write_outputs(result, tmp_path, "pilot")
    assert before == {key: path.read_bytes() for key, path in outputs.items()}


@pytest.mark.parametrize("record_area", [100, 160])
def test_report_ambiguity_and_missing_values(record_area):
    provider = FixtureRecordProvider(FIXTURE)
    records, sources = provider.records_for_tract(provider.tract)
    record = records[0].model_copy(
        update={"area": records[0].area.model_copy(update={"value": record_area})}
    )
    result = evaluate(provider.tract, [record], sources)
    html = render_html(result)
    assert_record_cells(html, result)
    assert "not stated" in html


def test_committed_outputs_match_fresh_render(tmp_path):
    example = EXAMPLE_DIR
    provider = FixtureRecordProvider(example / "fixture_records.json")
    result = evaluate(provider.tract, *provider.records_for_tract(provider.tract))
    outputs = write_outputs(result, tmp_path, "federal_acreage_evidence")
    for path in outputs.values():
        assert path.read_bytes() == (example / "outputs" / path.name).read_bytes()


@pytest.fixture
def export_results():
    provider = FixtureRecordProvider(FIXTURE)
    records, sources = provider.records_for_tract(provider.tract)
    lease = records[-1]
    tract = provider.tract.model_copy(
        update={"aliquots": lease.aliquots, "gross_area_acres": 40.0}
    )
    complete = evaluate(tract, [lease], sources)
    assert complete.screening_status == "evidence_complete"
    assert complete.acreage.leased_acres.value == 40
    return complete, evaluate(tract, [], sources)


@pytest.mark.parametrize("failure", ["read_only", "replace"])
def test_failed_export_preserves_both_outputs(
    tmp_path, monkeypatch, failure, export_results
):
    complete, blocked = export_results
    outputs = write_outputs(complete, tmp_path, "pilot")
    before = {path: path.read_bytes() for path in outputs.values()}
    html = outputs["report_html"]
    if failure == "read_only":
        html.chmod(0o444)
    else:
        replace = Path.replace

        def fail_html(path, target):
            if target == html:
                raise PermissionError
            return replace(path, target)

        monkeypatch.setattr(Path, "replace", fail_html)
    with pytest.raises(PermissionError):
        write_outputs(blocked, tmp_path, "pilot")
    assert {path: path.read_bytes() for path in tmp_path.iterdir()} == before


def test_failed_export_cannot_remove_concurrent_success(
    tmp_path, monkeypatch, export_results
):
    complete, blocked = export_results
    first = current_thread()
    json_published, second_attempted = Event(), Event()
    mkdir, replace = Path.mkdir, Path.replace

    def observe_lock(path, *args, **kwargs):
        try:
            return mkdir(path, *args, **kwargs)
        except FileExistsError:
            if current_thread() is not first and path.parent == tmp_path:
                second_attempted.set()
            raise

    def fail_first_html(path, target):
        if current_thread() is first and target == tmp_path / "pilot_report.html":
            json_published.set()
            assert second_attempted.wait(5)
            raise PermissionError("HTML in use")
        return replace(path, target)

    def publish_complete():
        assert json_published.wait(5)
        outputs = write_outputs(complete, tmp_path, "pilot")
        # On the old implementation the second writer finishes unimpeded.
        second_attempted.set()
        return outputs

    monkeypatch.setattr(Path, "mkdir", observe_lock)
    monkeypatch.setattr(Path, "replace", fail_first_html)
    with ThreadPoolExecutor(max_workers=1) as executor:
        other = executor.submit(publish_complete)
        with pytest.raises(PermissionError, match="HTML in use"):
            write_outputs(blocked, tmp_path, "pilot")
        outputs = other.result(timeout=5)
    assert json.loads(outputs["result_json"].read_text()) == complete.model_dump(
        mode="json"
    )
    assert outputs["report_html"].read_text(encoding="utf-8") == render_html(complete)


def test_failed_restore_keeps_and_reports_previous_json(
    tmp_path, monkeypatch, export_results
):
    complete, blocked = export_results
    outputs = write_outputs(complete, tmp_path, "pilot")
    original = outputs["result_json"].read_bytes()
    html = outputs["report_html"].read_bytes()
    replace = Path.replace

    def fail_after_json(path, target):
        if target == outputs["report_html"] or path.name == "previous.json":
            raise PermissionError("destination in use")
        return replace(path, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail_after_json)
        with pytest.raises(OSError) as error:
            write_outputs(blocked, tmp_path, "pilot")
    assert outputs["report_html"].read_bytes() == html
    assert (
        json.loads(outputs["result_json"].read_text())["screening_status"]
        == "evidence_blocked"
    )
    backups = list(tmp_path.rglob("previous.json"))
    assert len(backups) == 1
    assert str(backups[0]) in str(error.value)
    assert backups[0].read_bytes() == original
    write_outputs(complete, tmp_path, "pilot")
    assert backups[0].read_bytes() == original


def test_export_refuses_invalid_inputs_before_writing(tmp_path, export_results):
    complete, _ = export_results
    folder = tmp_path / "uncreated"
    for invalid in (
        None,
        True,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        np.int32(1),
        np.timedelta64(1, "D"),
        np.datetime64("2026-01-01"),
        1j,
        "  ",
    ):
        for args in (
            (invalid, folder, "pilot"),
            (complete, invalid, "pilot"),
            (complete, folder, invalid),
        ):
            with pytest.raises((TypeError, ValueError)):
                write_outputs(*args)
    assert not folder.exists()
