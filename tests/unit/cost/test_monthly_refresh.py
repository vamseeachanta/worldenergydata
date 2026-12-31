"""Offline tests of cost preparation, publication and rollback."""

import csv
import hashlib
import json
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from worldenergydata.cost import monthly_refresh as api
from worldenergydata.cost import project_field_crosswalk as crosswalk
from worldenergydata.cost.timeseries import dataset as ds
from worldenergydata.cost.timeseries.reference_series import FRED_PAGE, REFERENCE_SERIES

ROOT = Path(__file__).resolve().parents[3]
CURATED = Path("data/modules/cost/curated")
INDEX = CURATED / "cost_component_timeseries.csv"
TODAY = date(2026, 11, 13)


def snapshot(root):
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in root.rglob("*")
        if p.is_file()
    }


def fetch(series):
    return [
        (date(y, m, 1), 100.0 + y - 1998 + m / 100)
        for y in range(1998, 2027)
        for m in range(1, 13)
        if date(y, m, 1) <= date(2026, 9, 1)
    ]


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "source"
    shutil.copytree(ROOT / crosswalk.COST, root / crosswalk.COST)
    for path in (crosswalk.CATALOG, crosswalk.FIELD_IDENTITIES):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, root / path)
    urls = {FRED_PAGE.format(series_id=s.series_id) for s in REFERENCE_SERIES}
    ds.write_timeseries_csv(
        [r for r in ds.read_timeseries_csv(root / INDEX) if r.source_url not in urls],
        root / INDEX,
    )
    return root


def test_prepares_five_products_without_publication(source, tmp_path):
    before, stage = snapshot(source), tmp_path / "stage"
    receipt = api.prepare(source, stage, fetch, TODAY, source_revision="example")
    assert receipt == json.loads((stage / "refresh-prepared.json").read_text())
    assert receipt["disposition"] == "PREPARED" and receipt["promoted"] is False
    assert receipt["source_revision"] == "example" and receipt["inputs"]
    assert len(receipt["products"]) == 5
    for path, digest in receipt["products"].items():
        assert hashlib.sha256((stage / path).read_bytes()).hexdigest() == digest
    assert not api.reference.check_freshness(stage / INDEX, TODAY)
    assert crosswalk.validate_repository(stage)["accounted_for"] > 0
    assert snapshot(source) == before


@pytest.mark.parametrize(
    "target",
    (
        "reference.refresh escalation.main crosswalk.validate_repository "
        "outturn_check.main reference.check_freshness"
    ).split(),
)
def test_stage_failure(source, tmp_path, monkeypatch, target):
    component, function = target.split(".")
    module = getattr(api, component)
    original, calls = getattr(module, function), []

    def fail(*args, **kwargs):
        calls.append(True)
        if len(calls) < (2 if component == "crosswalk" else 1):
            return original(*args, **kwargs)
        if function == "main":
            return 2
        if function == "check_freshness":
            return ["injected stale data"]
        raise ValueError("injected stage failure")

    monkeypatch.setattr(module, function, fail)
    before, stage = snapshot(source), tmp_path / "stage"
    with pytest.raises(ValueError, match="injected|failed"):
        api.prepare(source, stage, fetch, TODAY)
    assert snapshot(source) == before
    assert not list(stage.glob("refresh-prepared.*"))


@pytest.mark.parametrize(
    "failure", ["write", "read", "receipt", "product", "source", "rename"]
)
def test_late_failure_removes_pending_receipt(source, tmp_path, monkeypatch, failure):
    before, stage = snapshot(source), tmp_path / "stage"
    pending = stage / "refresh-prepared.pending"
    write_text, read_text, rename = Path.write_text, Path.read_text, Path.rename
    injected = []

    def write(path, text, *args, **kwargs):
        result = write_text(path, text, *args, **kwargs)
        if path == pending:
            injected.append(True)
            if failure == "write":
                raise OSError("injected receipt write failure")
            if failure == "receipt":
                receipt = json.loads(text)
                receipt["promoted"] = True
                write_text(path, json.dumps(receipt), encoding="utf-8")
            elif failure in ("product", "source"):
                changed = (
                    stage / INDEX
                    if failure == "product"
                    else source / crosswalk.CATALOG
                )
                changed.write_bytes(changed.read_bytes() + b"\n")
        return result

    def read(path, *args, **kwargs):
        if path == pending and failure == "read":
            raise OSError("injected receipt read failure")
        return read_text(path, *args, **kwargs)

    def publish(path, target):
        if path == pending and failure == "rename":
            raise OSError("injected receipt rename failure")
        return rename(path, target)

    monkeypatch.setattr(Path, "write_text", write)
    monkeypatch.setattr(Path, "read_text", read)
    monkeypatch.setattr(Path, "rename", publish)
    message = {
        "receipt": "receipt readback mismatch",
        "product": "product readback mismatch",
        "source": "source changed before receipt publication",
    }.get(failure, "injected receipt")
    with pytest.raises((OSError, ValueError), match=message):
        api.prepare(source, stage, fetch, TODAY)
    assert injected == [True]
    assert not list(stage.glob("refresh-prepared.*"))
    assert all((stage / path).is_file() for path in api.PRODUCTS)
    if failure != "source":
        assert snapshot(source) == before


@pytest.mark.parametrize(
    "change",
    ("label crosswalk catalog identities added removed research concurrent").split(),
)
def test_changed_stage_inputs_require_review(source, tmp_path, monkeypatch, change):
    original = api.escalation.main

    def tamper(argv):
        result = original(argv)
        stage = Path(argv[argv.index("--output") + 1]).parents[4]
        path = stage / CURATED / "sanctioned_projects_2026.csv"
        if change == "label":
            label = crosswalk.read_csv(path)[1][0]["PROJECT"]
            path.write_text(path.read_text().replace(label, label + " changed"))
        elif change == "research":
            path = stage / INDEX
            rows = ds.read_timeseries_csv(path)
            row = next(r for r in rows if "fred.stlouisfed.org" not in r.source_url)
            rows[rows.index(row)] = row.model_copy(
                update={"notes": "changed provenance"}
            )
            ds.write_timeseries_csv(rows, path)
        elif change == "removed":
            path.unlink()
        elif change == "added":
            (stage / CURATED / "extra.csv").write_text("PROJECT\nExample\n")
        else:
            path = (source if change == "concurrent" else stage) / getattr(
                crosswalk, "CATALOG" if change == "concurrent" else change.upper()
            )
            path.write_bytes(path.read_bytes() + b"\n")
            if change == "concurrent":
                before.update(snapshot(source))
        return result

    monkeypatch.setattr(api.escalation, "main", tamper)
    before, stage = snapshot(source), tmp_path / "stage"
    with pytest.raises(ValueError, match="review|source changed"):
        api.prepare(source, stage, fetch, TODAY)
    assert snapshot(source) == before
    assert not list(stage.glob("refresh-prepared.*"))


def test_rejects_project_edit_after_validation(source, tmp_path, monkeypatch):
    stage = tmp_path / "stage"
    original = api.outturn_check.main

    def edit_project(argv):
        result = original(argv)
        path = stage / api.DERIVED
        label = crosswalk.read_csv(path)[1][0]["PROJECT"]
        path.write_text(path.read_text().replace(label, "Wrong project", 1))
        return result

    monkeypatch.setattr(api.outturn_check, "main", edit_project)
    with pytest.raises(ValueError, match="product readback mismatch"):
        api.prepare(source, stage, fetch, TODAY)
    assert not list(stage.glob("refresh-prepared.*"))


def test_rejects_source_edit_during_product_readback(source, tmp_path, monkeypatch):
    stage = tmp_path / "stage"
    pending = stage / "refresh-prepared.pending"
    projects = source / CURATED / "sanctioned_projects.csv"
    original, edited = api._digest, []

    def digest(path):
        if path == stage / INDEX and pending.exists() and not edited:
            label = crosswalk.read_csv(projects)[1][0]["PROJECT"]
            projects.write_text(projects.read_text().replace(label, label + " x", 1))
            edited.append(True)
        return original(path)

    monkeypatch.setattr(api, "_digest", digest)
    with pytest.raises(ValueError, match="source changed before receipt publication"):
        api.prepare(source, stage, fetch, TODAY)
    assert edited == [True]
    assert not list(stage.glob("refresh-prepared.*"))


@pytest.mark.parametrize("kind", ["inside", "ancestor", "existing", "symlink", "input"])
def test_rejects_unsafe_destinations(source, tmp_path, kind):
    stage = source / "stage" if kind == "inside" else tmp_path / "stage"
    if kind == "ancestor":
        stage = source.parent
    elif kind == "existing":
        stage.mkdir()
    elif kind == "symlink":
        stage.symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    elif kind == "input":
        path = source / INDEX
        saved = tmp_path / "held.csv"
        path.rename(saved)
        path.symlink_to(saved)
    before = snapshot(source)
    with pytest.raises((ValueError, FileExistsError)):
        api.prepare(source, stage, fetch, TODAY)
    assert snapshot(source) == before


@pytest.mark.parametrize("args", [["--prepare"], ["--stage", "stage"]])
def test_cli_requires_prepare_and_stage_together(args):
    with pytest.raises(SystemExit) as error:
        api.main(args)
    assert error.value.code == 2


@pytest.mark.parametrize("missing", ["SOURCE_URL", "COMPONENT"])
def test_cli_rejects_missing_research_column(
    source, tmp_path, monkeypatch, capsys, missing
):
    header, rows = crosswalk.read_csv(source / INDEX)
    header.remove(missing)
    with (source / INDEX).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, header, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    monkeypatch.setattr(
        api.reference, "fetch_fred_series", lambda _: pytest.fail("fetched")
    )
    stage = tmp_path / "stage"
    with pytest.raises(SystemExit) as error:
        api.main(["--root", str(source), "--prepare", "--stage", str(stage)])
    assert error.value.code == 2
    assert (
        f"preparation failed: {INDEX.name} missing column {missing}"
        in capsys.readouterr().err
    )
    assert not stage.exists()


def test_cli_refreshes_stale_checkout_and_preserves_research(source, monkeypatch):
    # Start with the complete checkout, including existing held FRED rows.
    for path in (INDEX, api.REPORT):
        (source / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, source / path)
    monkeypatch.chdir(source)
    manifest = json.loads(api.REFERENCE.read_text())
    retrieved = date.fromisoformat(manifest["retrieved_date"])
    before = snapshot(source)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(
                retrieved.year, retrieved.month, retrieved.day, tzinfo=tz
            ) + timedelta(days=60)

    class CheckDate(date):
        @classmethod
        def today(cls):
            return Clock.now().date()

    monkeypatch.setattr(api, "datetime", Clock)
    monkeypatch.setattr(api.reference, "date", CheckDate)
    assert api.reference.main(["--check"]) == 1
    held = ds.read_timeseries_csv(INDEX)

    def revision(series):
        url = FRED_PAGE.format(series_id=series)
        return [
            (date(row.year, month, 1), row.value * (1.01 if row.year % 2 else 1.02))
            for row in held
            if row.source_url == url
            for month in range(1, 13)
        ]

    def hand_cited_lines():
        return [
            line
            for line in INDEX.read_bytes().splitlines(keepends=True)
            if b"fred.stlouisfed.org/series/" not in line
        ]

    research = hand_cited_lines()
    monkeypatch.setattr(api.reference, "fetch_fred_series", revision)
    assert api.main([]) == 0
    assert api.reference.main(["--check"]) == 0
    assert crosswalk.validate_repository(source)["accounted_for"] > 0
    assert research and hand_cited_lines() == research
    after = snapshot(source)
    assert before.keys() == after.keys()
    assert {p for p in before if before[p] != after[p]} == {
        p.as_posix() for p in api.PRODUCTS
    }


def test_changed_held_crosswalk_label_requires_review(source):
    path = source / crosswalk.CROSSWALK
    label = crosswalk.read_csv(path)[1][0]["PROJECT"]
    path.write_text(path.read_text().replace(label, label + " changed"))
    before = snapshot(source)
    with pytest.raises(ValueError, match="review required"):
        api.run_refresh(
            source, fetch=lambda _: pytest.fail("fetched"), accessed_date=TODAY
        )
    assert snapshot(source) == before


def test_final_validation_failure_writes_nothing(source, monkeypatch, capsys):
    class Clock:
        @staticmethod
        def now(tz):
            return datetime.combine(TODAY, datetime.min.time(), tzinfo=tz)

    before = snapshot(source)
    monkeypatch.setattr(api.reference, "fetch_fred_series", fetch)
    monkeypatch.setattr(api, "datetime", Clock)
    monkeypatch.setattr(api.reference, "check_freshness", lambda *_: ["bad digest"])
    with pytest.raises(SystemExit) as error:
        api.main(["--root", str(source)])
    assert error.value.code == 2
    assert "bad digest" in capsys.readouterr().err
    assert snapshot(source) == before


def test_publish_failure_restores_all_products(source, monkeypatch):
    before = snapshot(source)
    replace = api.os.replace

    def fail_report(pending, target):
        if target == source / api.REPORT:
            raise OSError("report write failed")
        replace(pending, target)

    monkeypatch.setattr(api.os, "replace", fail_report)
    with pytest.raises(OSError, match="report write failed"):
        api.run_refresh(source, fetch=fetch, accessed_date=TODAY)
    assert snapshot(source) == before
    assert not (source / crosswalk.COST / ".monthly-refresh.lock").exists()


@pytest.mark.parametrize("changed", ["source", "stage", "locked"])
def test_publication_rechecks_prepared_state(source, tmp_path, changed):
    stage = tmp_path / "stage"
    receipt = api.prepare(source, stage, fetch, TODAY)
    lock = source / crosswalk.COST / ".monthly-refresh.lock"
    if changed == "source":
        (source / crosswalk.CROSSWALK).write_text("concurrent edit")
    elif changed == "stage":
        (stage / api.REPORT).write_text("corrupt report")
    else:
        lock.mkdir()
    before = snapshot(source)
    with pytest.raises((ValueError, RuntimeError), match="changed|locked"):
        api._publish(source, stage, receipt)
    assert snapshot(source) == before
    assert lock.exists() == (changed == "locked")


def test_cli_uses_utc_access_date(tmp_path, monkeypatch, capsys):
    calls = []
    instant = datetime(2001, 1, 1, tzinfo=timezone.utc)

    class Clock:
        @staticmethod
        def now(tz):
            assert tz is timezone.utc
            return instant

    monkeypatch.setattr(api, "datetime", Clock)
    monkeypatch.setattr(api, "prepare", lambda *args: calls.append(args))
    stage, root = tmp_path / "stage", tmp_path / "source"
    assert api.main(["--prepare", "--stage", str(stage), "--root", str(root)]) == 0
    assert calls == [(root, stage, api.reference.fetch_fred_series, instant.date())]
    assert capsys.readouterr().out == "PREPARED; promoted: false\n"


@pytest.mark.parametrize("error", [ValueError, OSError, RuntimeError])
def test_cli_reports_preparation_failure(tmp_path, monkeypatch, capsys, error):
    def fail(*args, **kwargs):
        raise error("injected preparation failure")

    monkeypatch.setattr(api, "prepare", fail)
    with pytest.raises(SystemExit) as exit_error:
        api.main(["--prepare", "--stage", str(tmp_path / "stage")])
    assert exit_error.value.code == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err == "preparation failed: injected preparation failure\n"
