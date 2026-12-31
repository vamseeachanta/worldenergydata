"""Round-trip real batches in isolated copies of the repository layout."""

import csv
import os
import runpy
from collections import Counter
from pathlib import Path

import pytest
import yaml

from scripts.reusable import data_batches

ROOT = Path(__file__).resolve().parents[3]
FLEET = Path("packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet")
CURATED = FLEET / "_data/curated"
OBS = CURATED / "subsea_equipment_observations.csv"
RISER = CURATED / "drilling_riser_components.csv"
LOADER = FLEET / "loaders/drilling_riser_loader.py"
DOC = Path("docs/hse/source-inventory.md")
INVENTORY = Path("data/modules/hse/source_inventory.yml")
CHECKS = Path("tests/unit/vessel_fleet/loaders")


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def read(path):
    return path.read_text(encoding="utf-8")


def snapshot(root):
    return {f: f.read_bytes() for f in root.rglob("*") if f.is_file()}


def run_twice(root, *args):
    args = [*args, "--root", str(root)]
    before = snapshot(root)
    assert data_batches.main([*args, "--dry"]) == 0
    assert snapshot(root) == before
    assert data_batches.main(args) == 0
    after = snapshot(root)
    assert data_batches.main(args) == 0
    assert snapshot(root) == after


def remove_batch(root, path, prefix):
    """Remove complete records from a copy, keeping the originals as the oracle."""
    with (ROOT / path).open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    with (root / path).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=reader.fieldnames)
        writer.writeheader()
        batch = []
        for row in rows:
            if row[reader.fieldnames[0]].startswith(prefix):
                batch.append(row)
            else:
                writer.writerow(row)
    assert batch
    return batch


def replay(root, path, payload, expected):
    source = root / "review.yml"
    put(source, yaml.safe_dump(dict(reviewed=True, batch="replay", **payload)))
    run_twice(root, "build", str(source))
    with (root / path).open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert rows[-len(expected) :] == expected
    assert len({next(iter(row.values())) for row in rows}) == len(rows)
    (test,) = (root / CHECKS).glob("test_*.py")
    checks = runpy.run_path(str(test))
    assert checks["EXPECTED"] == expected
    for row in checks["EXPECTED"]:
        checks["test_reviewed_record"](row)
    # A lost row or provenance field must break the generated checks.
    put(
        root / path,
        read(root / path).replace(expected[0][checks["ID"]], "LOST"),
    )
    with pytest.raises(AssertionError):
        checks["test_reviewed_record"](checks["EXPECTED"][0])


@pytest.mark.parametrize("prefix", ["DNV-STACK-", "MODULAR-", "BOP-MASS-GAP"])
def test_observation_batch(tmp_path, prefix):
    with (ROOT / OBS).open(encoding="utf-8") as original_csv:
        counts = Counter(r["status"] for r in csv.DictReader(original_csv))
    expected = remove_batch(tmp_path, OBS, prefix)
    doc = OBS.with_suffix(".md")
    original = read(ROOT / doc)
    put(tmp_path / doc, original)
    payload = observation_payload(expected)
    replay(tmp_path, OBS, payload, expected)
    updated = read(tmp_path / doc)
    assert updated.count("| Replay |") == 1
    assert f"{counts['REPORTED']} public-source observations" in updated
    assert f"{counts['NOT_TRANSCRIBED']} untranscribed" in updated
    assert f"{counts['NOT_FOUND']} explicit gaps" in updated
    assert (
        updated.split("## Dataset contract")[1]
        == original.split("## Dataset contract")[1]
    )


@pytest.mark.parametrize("prefix", ["MPD-RCD-", "FJ-INT-", "RJ-21-10-PUP"])
def test_riser_variants(tmp_path, prefix):
    expected = remove_batch(tmp_path, RISER, prefix)
    loader = read(ROOT / LOADER)
    if prefix == "MPD-RCD-":
        loader = loader.replace('    "rcd",\n', "")
    put(tmp_path / LOADER, loader)
    shared = {k: expected[0][k] for k in ("COMPONENT_TYPE", "DATA_SOURCE")}
    variants = [
        {k: v for k, v in row.items() if v and k not in shared} for row in expected
    ]
    family = {"common": shared, "variants": variants}
    if prefix == "RJ-21-10-PUP":
        del variants[0]["WEIGHT_AIR_KIPS"]
        family["scale"] = {"WEIGHT_AIR_KIPS": {"by": "LENGTH_FT", "factor": "0.30"}}
    replay(tmp_path, RISER, {"riser_components": [family]}, expected)
    assert read(tmp_path / LOADER).count('    "rcd",') == 1


def test_inventory_full(tmp_path):
    put(tmp_path / DOC, read(ROOT / DOC))
    put(tmp_path / INVENTORY, read(ROOT / INVENTORY))
    run_twice(tmp_path, "inventory")
    assert read(tmp_path / DOC) == read(ROOT / DOC)


@pytest.mark.parametrize(
    "ids, counts, marker, latest, summary",
    [
        (
            ["bsee_safety_alerts", "bsee_incs"],
            "1 in full and 1 in part",
            "51872 (u)",
            "2026-12-07",
            ("19 December 2026", "2 have monthly refreshes", "0 await"),
        ),
        (
            ["uk_hse_offshore_statistics", "ntsb_marine"],
            "1 in full and 0 in part",
            "100 | 2025 |",
            "2026-12-21",
            ("21 December 2026", "1 needs a manual download", "1 awaits"),
        ),
    ],
)
def test_inventory_sources(tmp_path, ids, counts, marker, latest, summary):
    doc = read(ROOT / DOC)
    put(tmp_path / DOC, doc)
    data = yaml.safe_load(read(ROOT / INVENTORY))
    data["sources"] = [s for s in data["sources"] if s["id"] in ids]
    put(tmp_path / INVENTORY, yaml.safe_dump(data))
    run_twice(tmp_path, "inventory")
    actual = read(tmp_path / DOC)
    assert "covers 2 sources" in actual and counts in actual
    assert marker in actual and latest in actual
    assert all(part in actual.split("## Revision history")[0] for part in summary)
    assert "bsee_incident_investigations" not in actual
    assert (
        actual.split("## Revision history")[1].split("## Sources")[0]
        == doc.split("## Revision history")[1].split("## Sources")[0]
    )
    assert actual.split("## Gaps")[1] == doc.split("## Gaps")[1]


def rejected(root, args, capsys):
    before = snapshot(root)
    assert data_batches.main([*args, "--root", str(root)]) != 0
    assert capsys.readouterr().err
    assert snapshot(root) == before


@pytest.mark.parametrize(
    "problem", ["duplicate", "unverified", "decision", "date", "template"]
)
def test_bad_inventory(tmp_path, capsys, problem):
    data = yaml.safe_load(read(ROOT / INVENTORY))
    doc = read(ROOT / DOC)
    first = data["sources"][0]
    if problem == "duplicate":
        data["sources"].append(first.copy())
    elif problem == "unverified":
        del first["held_records_status"]
    elif problem == "decision":
        first["decision"] = "waived"
    elif problem == "date":
        first["last_run"] = "2026-02-30"
    else:
        doc = doc.replace("## Sources", "## Missing")
    put(tmp_path / DOC, doc)
    put(tmp_path / INVENTORY, yaml.safe_dump(data))
    rejected(tmp_path, ["inventory"], capsys)


@pytest.mark.parametrize(
    "change",
    [
        "reviewed: false",
        "waiver: true",
        "batch: ../unsafe",
        "reviewed: true\nreviewed: true",
        "OD_IN: .nan",
        "OD_IN: true",
        "COMPONENT_ID: RJ-21-75-BARE",
        "COMPONENT_TYPE: 'bad()'",
    ],
)
def test_unsafe_or_conflicting_batch(tmp_path, capsys, change):
    for path in (RISER, LOADER):
        put(tmp_path / path, read(ROOT / path))
    variant = dict(
        COMPONENT_ID="001",
        OD_IN="21.00",
        COMPONENT_TYPE="riser_joint",
        NOTES="Reviewed",
        DATA_SOURCE="API Spec 16F",
    )
    data = dict(
        batch="test",
        reviewed=True,
        riser_components=[{"common": {}, "variants": [variant]}],
    )
    key, value = change.split(": ", 1)
    if key in variant:
        variant[key] = value
    else:
        data[key] = value
    source = tmp_path / "components.yml"
    text = yaml.safe_dump(data)
    if "\n" in change:
        text = yaml.safe_dump(dict(data, reviewed=True)) + "reviewed: true\n"
    put(source, text)
    rejected(tmp_path, ["build", str(source)], capsys)


def test_missing_file(tmp_path, capsys):
    rejected(tmp_path, ["build", str(tmp_path / "missing.yml")], capsys)


def observation_payload(expected):
    fields = ("source_url", "retrieved_on", "source_document", "confidence")
    source = {k: expected[0][k] for k in fields}
    config = {
        "equipment_class": expected[0]["equipment_class"],
        "readings": [
            {k: v for k, v in r.items() if k not in source and k != "equipment_class"}
            for r in expected
        ],
    }
    return {
        "observations": [{"source": source, "configurations": [config]}],
        "revision": {
            "id": "Replay",
            "date": source["retrieved_on"],
            "note": "Replay the reviewed batch.",
        },
    }


@pytest.mark.parametrize(
    "problem", ["gap", "source", "duplicate", "revision", "unit", "test"]
)
def test_reject_bad_observations(tmp_path, capsys, problem):
    expected = remove_batch(tmp_path, OBS, "BOP-MASS-GAP")
    doc = OBS.with_suffix(".md")
    put(tmp_path / doc, read(ROOT / doc))
    payload = observation_payload(expected)
    group = payload["observations"][0]
    readings = group["configurations"][0]["readings"]
    if problem == "gap":
        readings[0]["value"] = "0"
    elif problem == "source":
        group["source"]["source_url"] = "file:///missing"
    elif problem == "duplicate":
        readings.append(readings[0].copy())
    elif problem == "revision":
        payload["revision"]["id"] = "A"
    elif problem == "unit":
        del readings[0]["unit"]
    else:
        put(tmp_path / CHECKS / "test_data_batch_replay.py", "# existing test\n")
    source = tmp_path / "observations.yml"
    put(source, yaml.safe_dump(dict(reviewed=True, batch="replay", **payload)))
    rejected(tmp_path, ["build", str(source)], capsys)


def test_preserve_literal_id_and_precision(tmp_path):
    for path in (RISER, LOADER):
        put(tmp_path / path, read(ROOT / path))
    source = tmp_path / "riser_components.yml"
    put(
        source,
        """reviewed: true
batch: literal
riser_components:
  - common: {COMPONENT_TYPE: riser_joint, DATA_SOURCE: API Spec 16F, NOTES: Reviewed}
    variants:
      - {COMPONENT_ID: 001, OD_IN: 21.00}
""",
    )
    run_twice(tmp_path, "build", str(source))
    with (tmp_path / RISER).open(encoding="utf-8") as result:
        row = list(csv.DictReader(result))[-1]
    assert (row["COMPONENT_ID"], row["OD_IN"], row["ID_IN"]) == ("001", "21.00", "")


# Follow-up to #2867 (after-merge read).


def riser_batch(root, slug, identifier):
    source = root / f"{slug}.yml"
    put(
        source,
        f"""reviewed: true
batch: {slug}
riser_components:
  - common: {{COMPONENT_TYPE: riser_joint, DATA_SOURCE: API Spec 16F}}
    variants:
      - {{COMPONENT_ID: {identifier}, OD_IN: 21.00, NOTES: Reviewed}}
""",
    )
    return yaml.load(read(source), Loader=data_batches.ReviewedLoader)


def test_overlapping_builds_keep_every_addition(tmp_path, capsys):
    """Point 1: a build made before another write must not replace it."""
    for path in (RISER, LOADER):
        put(tmp_path / path, read(ROOT / path))
    first = data_batches.build(tmp_path, riser_batch(tmp_path, "first", "X-ONE"))
    second = data_batches.build(tmp_path, riser_batch(tmp_path, "second", "X-TWO"))
    data_batches.write(tmp_path, first, dry=False)
    after_first = snapshot(tmp_path)
    with pytest.raises(ValueError, match="changed since"):
        data_batches.write(tmp_path, second, dry=False)
    assert snapshot(tmp_path) == after_first
    # Rebuilding from the current catalog keeps both additions.
    run_twice(tmp_path, "build", str(tmp_path / "second.yml"))
    with (tmp_path / RISER).open(encoding="utf-8", newline="") as stream:
        ids = [row["COMPONENT_ID"] for row in csv.DictReader(stream)]
    assert ids[-2:] == ["X-ONE", "X-TWO"]
    assert {p.name for p in (tmp_path / CHECKS).glob("test_*.py")} == {
        "test_data_batch_first.py",
        "test_data_batch_second.py",
    }


def test_concurrent_write_before_first_replace(tmp_path, monkeypatch):
    for path in (RISER, LOADER):
        put(tmp_path / path, read(ROOT / path))
    first = data_batches.build(tmp_path, riser_batch(tmp_path, "first", "X-ONE"))
    second = data_batches.build(tmp_path, riser_batch(tmp_path, "second", "X-TWO"))
    link = Path.hardlink_to

    def interleave(target, temp):
        if target.name == "test_data_batch_first.py":
            monkeypatch.setattr(Path, "hardlink_to", link)
            with pytest.raises(FileExistsError):
                data_batches.write(tmp_path, second, dry=False)
        return link(target, temp)

    monkeypatch.setattr(Path, "hardlink_to", interleave)
    data_batches.write(tmp_path, first, dry=False)
    assert "X-ONE" in read(tmp_path / RISER)
    assert not (tmp_path / CHECKS / "test_data_batch_second.py").exists()
    run_twice(tmp_path, "build", str(tmp_path / "second.yml"))
    assert "X-ONE" in read(tmp_path / RISER) and "X-TWO" in read(tmp_path / RISER)


def test_identical_batch_after_provisional_test_rolls_back(tmp_path, monkeypatch):
    for path in (RISER, LOADER):
        put(tmp_path / path, read(ROOT / path))
    batch = riser_batch(tmp_path, "first", "X-ONE")
    first = data_batches.build(tmp_path, batch)
    second = data_batches.build(tmp_path, batch)
    test = tmp_path / CHECKS / "test_data_batch_first.py"
    lock = tmp_path / ".data_batches.lock"
    lock.mkdir()
    put(test, first[test][1])
    mkdir = Path.mkdir

    def finish_rollback(path, *args, **kwargs):
        if path == lock:
            # The first writer failed on the catalog just before we got the lock.
            test.rename(tmp_path / "rolled-back-test")
            lock.rmdir()
        mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", finish_rollback)
    data_batches.write(tmp_path, second, dry=False)
    assert "X-ONE" in read(tmp_path / RISER)
    assert test.read_bytes() == second[test][1].encode()
    assert not lock.exists()


def test_build_reads_provisional_catalog_before_loader_failure(tmp_path, monkeypatch):
    for path in (RISER, LOADER):
        put(tmp_path / path, read(ROOT / path))
    catalog = tmp_path / RISER
    loader = tmp_path / LOADER
    test = tmp_path / CHECKS / "test_data_batch_first.py"
    batch = riser_batch(tmp_path, "first", "X-ONE")
    batch["riser_components"][0]["common"]["COMPONENT_TYPE"] = "new_type"
    first = data_batches.build(tmp_path, batch)
    link = Path.hardlink_to
    read_file = data_batches.read

    def fail_loader(target, staged):
        if target == loader:
            # The second build read the catalog here, then paused until rollback.
            provisional = read_file(catalog)
            assert "X-ONE" in provisional and test.exists()
            monkeypatch.setattr(
                data_batches,
                "read",
                lambda p: provisional if p == catalog else read_file(p),
            )
            raise OSError("loader failed")
        link(target, staged)

    monkeypatch.setattr(Path, "hardlink_to", fail_loader)
    with pytest.raises(OSError, match="loader failed"):
        data_batches.write(tmp_path, first, dry=False)
    second = data_batches.build(tmp_path, batch)
    monkeypatch.undo()
    with pytest.raises(ValueError, match="changed since"):
        data_batches.write(tmp_path, second, dry=False)
    assert not test.exists()
    assert "X-ONE" not in read(catalog)
    assert "new_type" not in read(loader)
    data_batches.write(tmp_path, data_batches.build(tmp_path, batch), dry=False)
    assert test.exists() and "X-ONE" in read(catalog) and "new_type" in read(loader)


@pytest.mark.parametrize("moment", ["staging", "publication"])
def test_edit_to_existing_test_stops_catalog_update(tmp_path, monkeypatch, moment):
    for path in (RISER, LOADER):
        put(tmp_path / path, read(ROOT / path))
    batch = riser_batch(tmp_path, "first", "X-ONE")
    test = tmp_path / CHECKS / "test_data_batch_first.py"
    put(test, data_batches.build(tmp_path, batch)[test][1])
    outputs = data_batches.build(tmp_path, batch)
    catalog = tmp_path / RISER
    original = catalog.read_bytes()
    manual = b"def test_manual(): pass\n"
    stage = data_batches.NamedTemporaryFile
    link = Path.hardlink_to

    def edit_during_staging(**kwargs):
        test.write_bytes(manual)
        return stage(**kwargs)

    def edit_after_link(target, staged):
        link(target, staged)
        if target == catalog:
            test.write_bytes(manual)

    if moment == "staging":
        monkeypatch.setattr(data_batches, "NamedTemporaryFile", edit_during_staging)
    else:
        monkeypatch.setattr(Path, "hardlink_to", edit_after_link)
    with pytest.raises(ValueError, match=test.name):
        data_batches.write(tmp_path, outputs, dry=False)
    assert test.read_bytes() == manual
    assert catalog.read_bytes() == original
    if moment == "staging":
        assert not list(catalog.parent.glob(f"{catalog.name}.*"))
    assert not (tmp_path / ".data_batches.lock").exists()


def test_edited_linked_test_stops_catalog_publication(tmp_path, monkeypatch):
    for path in (RISER, LOADER):
        put(tmp_path / path, read(ROOT / path))
    outputs = data_batches.build(tmp_path, riser_batch(tmp_path, "first", "X-ONE"))
    test = tmp_path / CHECKS / "test_data_batch_first.py"
    catalog = tmp_path / RISER
    original = catalog.read_bytes()
    link = Path.hardlink_to

    def edit_test(target, staged):
        link(target, staged)
        if target == test:
            target.write_bytes(b"def test_manual(): pass\n")

    monkeypatch.setattr(Path, "hardlink_to", edit_test)
    with pytest.raises(ValueError, match="changed during publication"):
        data_batches.write(tmp_path, outputs, dry=False)
    assert test.read_bytes() == b"def test_manual(): pass\n"
    assert catalog.read_bytes() == original
    assert not (tmp_path / ".data_batches.lock").exists()


def test_manual_test_created_after_absence_check(tmp_path, monkeypatch):
    for path in (RISER, LOADER):
        put(tmp_path / path, read(ROOT / path))
    test = tmp_path / CHECKS / "test_data_batch_first.py"
    exists = Path.exists

    def create_after_check(path):
        present = exists(path)
        if path == test and not present:
            put(test, "def test_manual(): pass\n")
        return present

    monkeypatch.setattr(Path, "exists", create_after_check)
    outputs = data_batches.build(tmp_path, riser_batch(tmp_path, "first", "X-ONE"))
    with pytest.raises(ValueError, match="changed since"):
        data_batches.write(tmp_path, outputs, dry=False)
    assert read(test) == "def test_manual(): pass\n"
    assert "X-ONE" not in read(tmp_path / RISER)


@pytest.mark.parametrize("catalog_first", [False, True])
def test_manual_test_created_during_locked_check(tmp_path, monkeypatch, catalog_first):
    for path in (RISER, LOADER):
        put(tmp_path / path, read(ROOT / path))
    outputs = data_batches.build(tmp_path, riser_batch(tmp_path, "first", "X-ONE"))
    if catalog_first:
        outputs = dict(reversed(outputs.items()))
    test = tmp_path / CHECKS / "test_data_batch_first.py"
    lock = tmp_path / ".data_batches.lock"
    test.parent.mkdir(parents=True)
    before = snapshot(tmp_path)
    manual = b"def test_manual(): pass\n"
    exists = Path.exists

    def create_after_locked_check(path):
        present = exists(path)
        if path == test and not present and lock.is_dir():
            test.write_bytes(manual)
        return present

    monkeypatch.setattr(Path, "exists", create_after_locked_check)
    with pytest.raises(FileExistsError):
        data_batches.write(tmp_path, outputs, dry=False)
    assert snapshot(tmp_path) == {**before, test: manual}
    assert not lock.exists()


@pytest.mark.parametrize("catalog_first", [False, True])
def test_preview_rechecks_observed_absence(
    tmp_path, monkeypatch, capsys, catalog_first
):
    """Round 7 point 1: a preview fails if an observed absence ends early."""
    for path in (RISER, LOADER):
        put(tmp_path / path, read(ROOT / path))
    outputs = data_batches.build(tmp_path, riser_batch(tmp_path, "first", "X-ONE"))
    if catalog_first:
        outputs = dict(reversed(outputs.items()))
    test = tmp_path / CHECKS / "test_data_batch_first.py"
    catalog = tmp_path / RISER
    lock = tmp_path / ".data_batches.lock"
    planned = outputs[catalog][1]
    exists = Path.exists
    done = []

    def save_both_after_locked_check(path):
        present = exists(path)
        if path == test and not present and lock.is_dir() and not done:
            done.append(path)
            put(test, "def test_manual(): pass\n")
            put(catalog, planned)
        return present

    monkeypatch.setattr(Path, "exists", save_both_after_locked_check)
    capsys.readouterr()
    with pytest.raises(ValueError, match="changed during the preview"):
        data_batches.write(tmp_path, outputs, dry=True)
    assert capsys.readouterr().out == ""
    assert read(test) == "def test_manual(): pass\n"
    assert not lock.exists()
    # An unchanged checkout still previews cleanly and writes nothing.
    monkeypatch.undo()
    put(catalog, read(ROOT / RISER))
    test.unlink()
    before = snapshot(tmp_path)
    data_batches.write(tmp_path, outputs, dry=True)
    assert "+++ " in capsys.readouterr().out
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("moment", ["after test", "after move", "into moved copy"])
def test_independent_catalog_save_during_publication(tmp_path, monkeypatch, moment):
    """Round 3 point 1: a catalog saved during publication is never lost."""
    for path in (RISER, LOADER):
        put(tmp_path / path, read(ROOT / path))
    outputs = data_batches.build(tmp_path, riser_batch(tmp_path, "first", "X-ONE"))
    manual = data_batches.build(tmp_path, riser_batch(tmp_path, "manual", "X-MANUAL"))
    catalog = tmp_path / RISER
    saved = manual[catalog][1].encode("utf-8")
    test = tmp_path / CHECKS / "test_data_batch_first.py"
    lock = tmp_path / ".data_batches.lock"
    before = snapshot(tmp_path)
    replace, link = os.replace, Path.hardlink_to

    def save_after_move(source, target):
        replace(source, target)
        if moment == "after move" and Path(source) == catalog:
            catalog.write_bytes(saved)

    def save_after_link(target, temp):
        link(target, temp)
        assert lock.is_dir()
        if moment == "after test" and target == test:
            catalog.write_bytes(saved)
        if moment == "into moved copy" and target == catalog:
            (moved,) = catalog.parent.glob(f"{catalog.name}.displaced-*")
            moved.write_bytes(saved)

    monkeypatch.setattr(os, "replace", save_after_move)
    monkeypatch.setattr(Path, "hardlink_to", save_after_link)
    with pytest.raises((ValueError, FileExistsError)):
        data_batches.write(tmp_path, outputs, dry=False)
    monkeypatch.undo()
    (rolled_back,) = test.parent.glob(f"{test.name}.rollback-*")
    (moved,) = catalog.parent.glob(f"{catalog.name}.displaced-*")
    expected = {
        **before,
        catalog: saved,
        rolled_back: outputs[test][1].encode(),
        moved: saved,
    }
    if moment == "after move":
        expected[moved] = before[catalog]
    else:
        assert moved.samefile(catalog)
    if moment == "into moved copy":
        (published,) = catalog.parent.glob(f"{catalog.name}.rollback-*")
        expected[published] = outputs[catalog][1].encode()
    assert snapshot(tmp_path) == expected
    assert b"X-MANUAL" in saved and b"X-ONE" not in saved
    assert not lock.exists() and not test.exists()


def test_two_intervening_catalog_saves_are_both_kept(tmp_path, monkeypatch):
    for path in (RISER, LOADER):
        put(tmp_path / path, read(ROOT / path))
    outputs = data_batches.build(tmp_path, riser_batch(tmp_path, "first", "X-ONE"))
    catalog = tmp_path / RISER
    late, new = b"late save into the moved catalog\n", b"new catalog save\n"
    replace = os.replace

    def two_saves(source, target):
        replace(source, target)
        if Path(source) == catalog:
            Path(target).write_bytes(late)
            catalog.write_bytes(new)

    monkeypatch.setattr(os, "replace", two_saves)
    with pytest.raises(ValueError, match="earlier save kept as") as error:
        data_batches.write(tmp_path, outputs, dry=False)
    monkeypatch.undo()
    (moved,) = catalog.parent.glob(f"{catalog.name}.displaced-*")
    assert moved.name in str(error.value)
    assert catalog.read_bytes() == new and moved.read_bytes() == late
    assert not (tmp_path / CHECKS / "test_data_batch_first.py").exists()


def test_rollback_keeps_in_place_test_edit(tmp_path, monkeypatch):
    test = tmp_path / "test_generated.py"
    catalog = tmp_path / "catalog.csv"
    put(catalog, "original")
    outputs = {test: (None, "pass"), catalog: ("original", "updated")}
    link = Path.hardlink_to

    def fail_catalog(target, staged):
        if target == catalog:
            put(test, "def test_manual(): pass")
            raise PermissionError("catalog denied")
        link(target, staged)

    monkeypatch.setattr(Path, "hardlink_to", fail_catalog)
    with pytest.raises(PermissionError, match="catalog denied"):
        data_batches.write(tmp_path, outputs, dry=False)
    assert read(test) == "def test_manual(): pass"
    assert read(catalog) == "original"
    assert not (tmp_path / ".data_batches.lock").exists()


def test_rollback_failure_still_restores_catalog(tmp_path, monkeypatch):
    test, catalog = tmp_path / "test_generated.py", tmp_path / "catalog.csv"
    put(catalog, "original")
    link, rename = Path.hardlink_to, Path.rename

    def fail_catalog(target, staged):
        if target == catalog:
            raise PermissionError("catalog denied")
        link(target, staged)

    def deny_rollback(path, dest):
        if path == test:
            raise PermissionError("rollback denied")
        return rename(path, dest)

    monkeypatch.setattr(Path, "hardlink_to", fail_catalog)
    monkeypatch.setattr(Path, "rename", deny_rollback)
    with pytest.raises((ValueError, PermissionError), match="denied"):
        data_batches.write(
            tmp_path,
            {test: (None, "pass"), catalog: ("original", "updated")},
            dry=False,
        )
    assert read(catalog) == "original"
    assert read(test) == "pass"


def test_publish_refuses_invalid_staging(tmp_path):
    from scripts.reusable._publication import publish

    test, temp = tmp_path / "test.py", tmp_path / "stage"
    put(temp, "pass")
    for value in unusual():
        for staged in [value, {test: value}, {test: (value, None)}]:
            with pytest.raises(ValueError, match="staged"):
                publish(staged)
        if value is not None and not isinstance(value, bytes):
            with pytest.raises(ValueError, match="staged"):
                publish({test: (temp, value)})
    assert not test.exists()


def test_catalog_handle_survives_final_read(tmp_path, monkeypatch):
    catalog = tmp_path / "catalog.csv"
    put(catalog, "original")
    read_bytes = Path.read_bytes
    # A handle on the target name itself can block the rename on Windows.
    alias = tmp_path / "open-catalog"
    alias.hardlink_to(catalog)
    with alias.open("ab") as held:

        def late_save(path):
            result = read_bytes(path)
            if (
                path != catalog
                and catalog.exists()
                and read_bytes(catalog) == b"updated"
            ):
                held.write(b",X-MANUAL")
                held.flush()
            return result

        monkeypatch.setattr(Path, "read_bytes", late_save)
        data_batches.write(tmp_path, {catalog: ("original", "updated")}, dry=False)
        monkeypatch.undo()
        held.write(b",more")
    assert catalog.read_bytes() == b"updated"
    (kept,) = tmp_path.glob(f"{catalog.name}.displaced-*")
    assert kept.samefile(alias)
    assert kept.read_bytes() == b"original,X-MANUAL,more"


def test_help_describes_yaml_cell_conversions(capsys):
    data = yaml.load(
        """riser_components:
  - common: {CASING_SHEAR_RAM: true}
    variants: [{COMPONENT_ID: 2026-12-27}]
""",
        Loader=data_batches.ReviewedLoader,
    )
    row = next(data_batches.components(data))
    assert row["COMPONENT_ID"] == "2026-12-27"
    assert row["CASING_SHEAR_RAM"] == "True"
    with pytest.raises(SystemExit):
        data_batches.main(["--help"])
    help_text = capsys.readouterr().out
    assert "dates as text" in help_text
    assert "CASING_SHEAR_RAM booleans" in help_text


@pytest.mark.parametrize("marker", [".nan", "'#N/A'", "NA", "'<NA>'", "-nan", "None"])
def test_reject_missing_observation_provenance(tmp_path, capsys, marker):
    """Point 2: a pandas or YAML missing-value marker is not a source document."""
    expected = remove_batch(tmp_path, OBS, "MODULAR-HEIGHT")
    doc = OBS.with_suffix(".md")
    put(tmp_path / doc, read(ROOT / doc))
    payload = observation_payload(expected)
    payload["observations"][0]["source"]["source_document"] = "SENTINEL"
    text = yaml.safe_dump(dict(reviewed=True, batch="replay", **payload))
    source = tmp_path / "observations.yml"
    put(source, text.replace("SENTINEL", marker))
    rejected(tmp_path, ["build", str(source)], capsys)


@pytest.mark.parametrize("field", ["DATA_SOURCE", "NOTES", "MANUFACTURER"])
@pytest.mark.parametrize("marker", ["'#N/A'", "'#NA'", "'<NA>'", "NULL", ".NaN"])
def test_reject_missing_riser_provenance(tmp_path, capsys, field, marker):
    for path in (RISER, LOADER):
        put(tmp_path / path, read(ROOT / path))
    cells = dict(COMPONENT_ID="X-NEW", OD_IN="21.00", NOTES="Reviewed")
    cells = {"DATA_SOURCE": "API Spec 16F", **cells, field: marker}
    variant = ", ".join(f"{k}: {v}" for k, v in cells.items())
    source = tmp_path / "riser.yml"
    put(
        source,
        f"""reviewed: true
batch: missing
riser_components:
  - common: {{COMPONENT_TYPE: riser_joint}}
    variants:
      - {{{variant}}}
""",
    )
    rejected(tmp_path, ["build", str(source)], capsys)


def test_missing_markers_cover_pandas_defaults():
    """The refused text includes every default pandas missing-value marker."""
    from pandas._libs.parsers import STR_NA_VALUES

    assert set(STR_NA_VALUES) - {""} <= data_batches.MISSING


@pytest.mark.parametrize("value", ["0 ft 0 in", "00 ft 00 in", "1 ft 12 in"])
def test_reject_zero_or_malformed_feet_and_inches(tmp_path, capsys, value):
    """Point 3: 0 ft 0 in is not a reported dimension; inches stay below 12."""
    expected = remove_batch(tmp_path, OBS, "MODULAR-HEIGHT")
    doc = OBS.with_suffix(".md")
    put(tmp_path / doc, read(ROOT / doc))
    payload = observation_payload(expected)
    (reading,) = payload["observations"][0]["configurations"][0]["readings"]
    assert (reading["value"], reading["unit"]) == ("15 ft 9 in", "ft_in")
    reading["observation_id"] = "MODULAR-HEIGHT-ZERO"
    reading["value"] = value
    source = tmp_path / "observations.yml"
    put(source, yaml.safe_dump(dict(reviewed=True, batch="zero", **payload)))
    rejected(tmp_path, ["build", str(source)], capsys)


def valid_observation():
    with (ROOT / OBS).open(encoding="utf-8", newline="") as stream:
        return next(r for r in csv.DictReader(stream) if r["unit"] == "ft_in")


def valid_component():
    with (ROOT / RISER).open(encoding="utf-8", newline="") as stream:
        return next(r for r in csv.DictReader(stream) if r["COMPONENT_ID"])


@pytest.mark.parametrize(
    "value", ["0 ft 1 in", "1 ft 0 in", "15 ft 9 in", "10 ft 11 in"]
)
def test_accept_positive_feet_and_inches(value):
    data_batches.check_observation(dict(valid_observation(), value=value))


def unusual():
    import datetime

    import numpy as np

    return [
        None,
        True,
        np.bool_(True),
        np.int64(1),
        np.timedelta64(1, "D"),
        np.datetime64("2026-01-01"),
        np.ma.masked,
        float("nan"),
        np.float64("nan"),
        1,
        1.5,
        1 + 2j,
        datetime.timedelta(days=1),
        datetime.date(2026, 1, 1),
        b"bytes",
        " padded",
        "line\nbreak",
        "nan",
        "#N/A",
    ]


@pytest.mark.parametrize("value", unusual(), ids=repr)
@pytest.mark.parametrize("key", ["source_document", "value", "observation_id", "unit"])
def test_check_observation_refuses_unusual_values(key, value):
    with pytest.raises(ValueError):
        data_batches.check_observation(dict(valid_observation(), **{key: value}))


@pytest.mark.parametrize("value", unusual(), ids=repr)
@pytest.mark.parametrize("key", ["DATA_SOURCE", "NOTES", "COMPONENT_ID", "OD_IN"])
def test_check_component_refuses_unusual_values(key, value):
    with pytest.raises(ValueError):
        data_batches.check_component(dict(valid_component(), **{key: value}))


@pytest.mark.parametrize("check", ["observation", "component"])
def test_checks_refuse_a_missing_column(check):
    if check == "observation":
        row, func, column = valid_observation(), data_batches.check_observation, "unit"
    else:
        row, func, column = valid_component(), data_batches.check_component, "GRADE"
    func(dict(row))
    del row[column]
    with pytest.raises(ValueError, match="missing fields"):
        func(row)


@pytest.mark.parametrize("value", unusual(), ids=repr)
def test_cell_refuses_unusual_values(value):
    with pytest.raises(ValueError):
        data_batches.cell(value, "field")


@pytest.mark.parametrize("argument", ["root", "dry"])
def test_write_refuses_invalid_argument(tmp_path, argument):
    import datetime

    import numpy as np

    for value in [*unusual(), np.int32(0), datetime.datetime(2026, 1, 1)]:
        if argument == "dry" and isinstance(value, bool):
            continue
        args = {"root": tmp_path, "dry": False, argument: value}
        with pytest.raises(ValueError, match=argument):
            data_batches.write(outputs={}, **args)


def test_write_refuses_unchanged_path_outside_checkout(tmp_path):
    root = tmp_path / "checkout"
    root.mkdir()
    path = tmp_path / "manual.py"
    put(path, "pass\n")
    with pytest.raises(ValueError, match="unsafe output path"):
        data_batches.write(root, {path: ("pass\n", "pass\n")}, dry=False)


@pytest.mark.parametrize("field", ["base", "content"])
def test_write_refuses_malformed_file_text(tmp_path, field):
    path = tmp_path / "test_generated.py"
    put(path, "pass\n")
    for bad in ("", " \n", "NaN", "pass\0", "\ud800"):
        pair = (bad, "pass\n") if field == "base" else ("pass\n", bad)
        with pytest.raises(ValueError, match=field):
            data_batches.write(tmp_path, {path: pair}, dry=True)


def test_build_refuses_invalid_arguments(tmp_path):
    import datetime

    import numpy as np

    batch = riser_batch(tmp_path, "first", "X-ONE")
    for value in [*unusual(), np.int32(1), datetime.datetime(2026, 1, 1)]:
        with pytest.raises(ValueError, match="root"):
            data_batches.build(value, batch)
        with pytest.raises(ValueError, match="mapping"):
            data_batches.build(tmp_path, value)


def test_publish_refuses_invalid_unchanged_files(tmp_path):
    import datetime

    import numpy as np

    from scripts.reusable._publication import publish

    test = tmp_path / "test.py"
    put(test, "pass")
    for value in [*unusual(), np.int32(0), datetime.datetime(2026, 1, 1)]:
        with pytest.raises(ValueError, match="unchanged"):
            publish({}, unchanged=value)
        if not isinstance(value, bytes):
            with pytest.raises(ValueError, match="unchanged"):
                publish({}, unchanged={test: value})
        if value is not np.ma.masked:
            with pytest.raises(ValueError, match="unchanged"):
                publish({}, unchanged={value: b"pass"})
    with pytest.raises(ValueError, match="unchanged"):
        publish({test: (tmp_path / "stage", None)}, unchanged={test: b"pass"})
