"""second_copy.py: copy, checksum check, free-space floor, never deletes (real rsync, made-up files)."""

import shutil

import pytest

from scripts.reusable import second_copy as sc

needs_rsync = pytest.mark.skipif(
    shutil.which("rsync") is None or shutil.which("ionice") is None,
    reason="needs rsync and ionice",
)


@pytest.fixture
def sets(tmp_path):
    src = tmp_path / "src" / "alpha"
    (src / "sub").mkdir(parents=True)
    (src / "a.csv").write_text("x,y\n1,2\n")
    (src / "sub" / "b.bin").write_bytes(b"\0" * 1000)
    one = tmp_path / "src" / "single.zip"
    one.write_bytes(b"PK" * 50)
    lst = tmp_path / "list.tsv"
    lst.write_text(f"alpha\t{src}\n# comment\nsingle\t{one}\n")
    dest = tmp_path / "vault"
    dest.mkdir()
    return src, one, lst, dest, tmp_path / "record.tsv"


def run_copy(lst, dest, rec, *extra):
    return sc.main(
        [
            "copy",
            "--list",
            str(lst),
            "--dest-root",
            str(dest),
            "--record",
            str(rec),
            "--machine",
            "m1",
            "--min-free-gb",
            "0",
            *extra,
        ]
    )


@needs_rsync
def test_copy_records_ok_and_files_match(sets):
    src, one, lst, dest, rec = sets
    assert run_copy(lst, dest, rec) == 0
    lines = [x.split("\t") for x in rec.read_text().splitlines()]
    assert [(x[0], x[1], x[5], x[6]) for x in lines] == [
        ("alpha", "m1", "checksum", "ok"),
        ("single", "m1", "checksum", "ok"),
    ]
    assert (dest / "alpha" / "sub" / "b.bin").read_bytes() == b"\0" * 1000
    assert (dest / "single" / "single.zip").read_bytes() == b"PK" * 50


@needs_rsync
def test_check_finds_a_changed_byte_of_same_size_and_time(sets):
    src, one, lst, dest, rec = sets
    run_copy(lst, dest, rec)
    copy = dest / "alpha" / "a.csv"
    st = copy.stat()
    copy.write_text("x,y\n1,3\n")
    import os

    os.utime(copy, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert sc.main(["check", "--record", str(rec), "--machine", "m1"]) == 1
    last = {x.split("\t")[0]: x.split("\t")[6] for x in rec.read_text().splitlines()}
    assert last["alpha"] == "FAILED rc=0 check=0 differ=1"
    assert last["single"] == "ok"


@needs_rsync
def test_copy_never_deletes_extra_files_in_the_copy_or_source(sets):
    src, one, lst, dest, rec = sets
    run_copy(lst, dest, rec)
    (dest / "alpha" / "kept.txt").write_text("older file")
    (src / "a.csv").unlink()
    run_copy(lst, dest, rec)
    assert (dest / "alpha" / "kept.txt").exists()
    assert (dest / "alpha" / "a.csv").exists()
    assert (src / "sub" / "b.bin").exists()


@needs_rsync
def test_free_space_floor_stops_before_copying(sets, monkeypatch, capsys):
    src, one, lst, dest, rec = sets
    monkeypatch.setattr(sc, "free_bytes", lambda p: 600 * 10**9 + 500)
    rc = sc.main(
        [
            "copy",
            "--list",
            str(lst),
            "--dest-root",
            str(dest),
            "--record",
            str(rec),
            "--machine",
            "m1",
            "--min-free-gb",
            "600",
        ]
    )
    assert rc == 3
    assert not rec.exists() and not (dest / "alpha").exists()
    assert "STOP before alpha" in capsys.readouterr().out


def test_bad_set_name_is_refused(tmp_path):
    lst = tmp_path / "l.tsv"
    lst.write_text("../up\t/x\n")
    with pytest.raises(ValueError):
        sc.read_list(lst)


def _check(rec, *extra):
    return sc.main(["check", "--record", str(rec), "--machine", "m1", *extra])


def _one_record(tmp_path):
    src, dst = tmp_path / "s", tmp_path / "d"
    src.mkdir()
    dst.mkdir()
    rec = tmp_path / "record.tsv"
    sc.record(rec, "alpha", "m1", src, dst, "ok")
    return rec


@pytest.mark.parametrize(
    "extra", [["--machine", "typo"], ["--only", "nosuch"]], ids=["machine", "only"]
)
def test_check_that_checks_nothing_fails(extra, tmp_path, capsys):
    """Review round 3, point 3: a mistyped name must not report success."""
    rec = _one_record(tmp_path)
    if extra[0] == "--machine":
        args = ["check", "--record", str(rec), *extra]
    else:
        args = ["check", "--record", str(rec), "--machine", "m1", *extra]
    before = rec.read_text()
    assert sc.main(args) == 2
    assert rec.read_text() == before
    assert "no " in capsys.readouterr().out


def test_check_on_empty_or_missing_record_fails(tmp_path):
    rec = tmp_path / "record.tsv"
    assert _check(rec) == 2
    rec.write_text("")
    assert _check(rec) == 2


def test_dry_run_check_of_a_known_set_passes(tmp_path):
    rec = _one_record(tmp_path)
    assert _check(rec, "--dry-run", "--only", "alpha") == 0


@pytest.mark.parametrize("line", ["alpha\t\n", "alpha\t   \n", "alpha /x\n"])
def test_empty_source_or_missing_tab_is_refused(line, tmp_path):
    """Review round 3, point 3: an empty source would copy the current folder."""
    lst = tmp_path / "l.tsv"
    lst.write_text(line)
    with pytest.raises(ValueError, match="empty source|no tab"):
        sc.read_list(lst)


@pytest.mark.parametrize(
    "suffix", ["alpha\t/other", "beta\t/b\textra", "  \t/b", "beta\t/b\0"]
)
def test_invalid_list_rejected_before_first_copy(sets, suffix, monkeypatch):
    src, _, lst, dest, rec = sets
    lst.write_text(f"alpha\t{src}\n{suffix}\n")
    monkeypatch.setattr(sc, "rsync_copy", lambda *_: pytest.fail("started copying"))
    with pytest.raises(ValueError):
        run_copy(lst, dest, rec)
    assert not rec.exists()


def test_only_requires_a_name(tmp_path):
    rec = _one_record(tmp_path)
    with pytest.raises(SystemExit) as err:
        _check(rec, "--dry-run", "--only")
    assert err.value.code == 2


def test_repeated_only_does_not_drop_an_unknown_set(tmp_path):
    rec = _one_record(tmp_path)
    assert _check(rec, "--dry-run", "--only", "missing", "--only", "alpha") == 2


@pytest.mark.parametrize("value", ["nan", "-1", "inf"])
def test_invalid_space_limit_fails_before_copy(sets, value):
    _, _, lst, dest, rec = sets
    with pytest.raises(SystemExit) as err:
        run_copy(lst, dest, rec, "--min-free-gb", value, "--dry-run")
    assert err.value.code == 2


@pytest.mark.parametrize("value", ["", " ", "bad\0name", "a\tb", True, None, 1j])
def test_invalid_cli_fields_refused_before_backup(tmp_path, value):
    rec = _one_record(tmp_path)
    with pytest.raises(SystemExit) as err:
        _check(rec, "--dry-run", "--only", value)
    assert err.value.code == 2


@pytest.mark.parametrize("text", ["", "# only a comment\n\n"])
def test_empty_list_fails_without_copying(sets, text, monkeypatch, capsys):
    """r4-2: an emptied list must not report a successful backup."""
    _, _, lst, dest, rec = sets
    lst.write_text(text)
    monkeypatch.setattr(sc, "rsync_copy", lambda *_: pytest.fail("started copying"))
    assert run_copy(lst, dest, rec) == 2
    assert not rec.exists()
    assert "no sets" in capsys.readouterr().out


@pytest.mark.parametrize("how", ["same", "alias", "inside", "holds"])
def test_copy_onto_its_own_source_is_refused(tmp_path, how, monkeypatch):
    """r4-3: a copy that is (or overlaps) its source is no second copy."""
    data = tmp_path / "data"
    src = data / "alpha"
    src.mkdir(parents=True)
    (src / "a.csv").write_text("x\n1\n")
    dest = (
        {"same": data, "inside": src, "holds": tmp_path}[how]
        if how != "alias"
        else tmp_path / "link"
    )
    name = {"same": "alpha", "alias": "alpha", "inside": "sub", "holds": "data"}[how]
    if how == "alias":
        dest.symlink_to(data)
    lst = tmp_path / "l.tsv"
    lst.write_text(f"{name}\t{src}\n")
    rec = tmp_path / "r.tsv"
    monkeypatch.setattr(sc, "rsync_copy", lambda *_: pytest.fail("started copying"))
    monkeypatch.setattr(sc, "differences", lambda *_: pytest.fail("started checking"))
    for extra in ((), ("--dry-run",)):
        assert run_copy(lst, dest, rec, *extra) == 2
    assert not rec.exists()


def test_check_of_a_copy_that_is_its_source_fails(tmp_path, monkeypatch):
    """r4-3: a record naming the source as its copy fails the check."""
    src = tmp_path / "alpha"
    src.mkdir()
    rec = tmp_path / "r.tsv"
    rec.write_text(f"alpha\tm1\t{src}\t{src}\t2026-12-31T00:00:00Z\tchecksum\tok\n")
    monkeypatch.setattr(sc, "differences", lambda *_: (0, []))
    assert sc.main(["check", "--record", str(rec), "--machine", "m1"]) == 1
    assert rec.read_text().splitlines()[-1].endswith("FAILED copy is the source")


def test_new_nested_destination_measures_nearest_parent(sets, capsys):
    """r4-5: a destination two levels deep that does not exist yet is measured, not a crash."""
    _, _, lst, dest, rec = sets
    target = dest / "new" / "vault"
    assert run_copy(lst, target, rec, "--dry-run") == 0
    assert "alpha: would copy" in capsys.readouterr().out
    assert not (dest / "new").exists()


@pytest.mark.parametrize("conflict", ["source", "nested", "same-copy", "nested-copy"])
def test_preflight_compares_sets_before_copying(sets, conflict, monkeypatch):
    src, one, lst, dest, rec = sets
    first = dest / "alpha"
    first.mkdir()
    if conflict in {"source", "nested"}:
        other = first if conflict == "source" else first / "sub"
        other.mkdir(exist_ok=True)
        lst.write_text(f"alpha\t{src}\nbeta\t{other}\n")
    else:
        (dest / "single").symlink_to(
            first if conflict == "same-copy" else first / "sub"
        )
    monkeypatch.setattr(sc, "rsync_copy", lambda *_: pytest.fail("started copying"))
    for extra in (("--dry-run",), ()):
        assert run_copy(lst, dest, rec, *extra) == 2
    assert not rec.exists()


def test_check_keeps_original_paths_after_chdir(sets, tmp_path, monkeypatch):
    src, _, lst, dest, rec = sets
    monkeypatch.chdir(tmp_path)
    lst.write_text("alpha\tsrc/alpha\n")
    monkeypatch.setattr(sc, "rsync_copy", lambda *_: 0)
    monkeypatch.setattr(sc, "differences", lambda *_: (0, []))
    assert run_copy(lst, "vault", rec) == 0
    # The original copy is missing. An unrelated pair exists in the new cwd.
    other = tmp_path / "other"
    (other / "src/alpha").mkdir(parents=True)
    (other / "vault/alpha").mkdir(parents=True)
    monkeypatch.chdir(other)
    assert _check(rec) == 1
    assert sc.newest(rec, "m1")["alpha"] == (src.resolve(), (dest / "alpha").resolve())


def test_check_rejects_legacy_relative_record(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rec = _one_record(tmp_path)
    rec.write_text("alpha\tm1\ts\td\t2026-12-31T00:00:00Z\tchecksum\tok\n")
    monkeypatch.setattr(sc, "differences", lambda *_: (0, []))
    assert _check(rec) == 2


@pytest.mark.parametrize(
    "option", ["--dest-root=", "--dest-root=  ", "--machine=", "--record=", "--list="]
)
def test_parsed_blank_option_is_refused(sets, option):
    _, _, lst, dest, rec = sets
    with pytest.raises(SystemExit) as error:
        run_copy(lst, dest, rec, option, "--dry-run")
    assert error.value.code == 2


@pytest.mark.parametrize("linked", [True, False])
def test_space_floor_uses_each_destination_disk(sets, linked, monkeypatch):
    from types import SimpleNamespace

    _, _, lst, dest, rec = sets
    target = dest / "alpha"
    if linked:
        target = dest.parent / "mounted"
        (dest / "alpha").symlink_to(target)
    target.mkdir()
    monkeypatch.setattr(
        sc.shutil,
        "disk_usage",
        lambda path: SimpleNamespace(free=(100 if path == target else 600) * 10**9),
    )
    assert run_copy(lst, dest, rec, "--min-free-gb", "500", "--dry-run") == 3


def test_file_link_cannot_be_backed_up_or_verified_as_data(sets, monkeypatch):
    src, one, lst, dest, rec = sets
    link = src.parent / "latest.zip"
    link.symlink_to(one)
    lst.write_text(f"alpha\t{src}\nsingle\t{link}\n")
    monkeypatch.setattr(sc, "rsync_copy", lambda *_: pytest.fail("started copying"))
    monkeypatch.setattr(sc, "differences", lambda *_: (0, []))
    for extra in (("--dry-run",), ()):
        assert run_copy(lst, dest, rec, *extra) == 2
    sc.record(rec, "single", "m1", link, dest, "ok")
    assert _check(rec) == 1


def test_argv_requires_text_fields_even_with_equals(sets):
    from datetime import datetime, timedelta

    import numpy as np

    _, _, lst, dest, rec = sets
    for bad in [
        "--dest-root=   ",
        None,
        True,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        np.int32(3),
        np.timedelta64(1, "D"),
        np.datetime64("2026-12-31"),
        timedelta(days=1),
        datetime(2026, 12, 31),
        1j,
        "bad\0path",
    ]:
        with pytest.raises(SystemExit) as error:
            run_copy(lst, dest, rec, "--dry-run", bad)
        assert error.value.code == 2


@pytest.mark.parametrize("place", ["source", "copy", "link", "hardlink", "missing"])
def test_record_must_be_outside_every_set(sets, place, monkeypatch):
    src, one, lst, dest, rec = sets
    (dest / "single").mkdir()
    if place == "source":
        rec = src / "a.csv"
    elif place == "copy":
        rec = dest / "single" / one.name
        rec.write_bytes(one.read_bytes())
    elif place == "link":
        rec.symlink_to(src / "sub/record")
    elif place == "hardlink":
        rec.hardlink_to(src / "a.csv")
    else:
        rec = dest / "alpha" / "a.csv"
    monkeypatch.setattr(sc, "rsync_copy", lambda *_: pytest.fail("started copying"))
    for extra in (("--dry-run",), ()):
        assert run_copy(lst, dest, rec, *extra) == 2
    assert (src / "a.csv").read_text() == "x,y\n1,2\n"


@pytest.mark.parametrize("where", ["source", "copy", "alias", "hardlink"])
def test_check_preflights_record_before_first_comparison(sets, where, monkeypatch):
    src, one, _, dest, rec = sets
    target = dest / "alpha"
    target.mkdir()
    if where == "alias":
        rec.symlink_to(target / "report")
    elif where == "hardlink":
        (src / "report").touch()
        rec.hardlink_to(src / "report")
    else:
        rec = (src if where == "source" else target) / "report"
    sc.record(rec, "single", "m1", one, dest / "single", "ok")
    sc.record(rec, "alpha", "m1", src, target, "ok")
    before = rec.read_bytes()
    monkeypatch.setattr(sc, "differences", lambda *_: pytest.fail("compared data"))
    for extra in (("--dry-run",), ("--only", "single"), ()):
        assert _check(rec, *extra) == 2
    assert rec.read_bytes() == before


@pytest.mark.parametrize("kind", ["single", "directory"])
def test_backup_payload_must_be_independent(sets, kind, monkeypatch):
    src, one, lst, dest, rec = sets
    source = one if kind == "single" else src
    original = one if kind == "single" else src / "sub/b.bin"
    target = dest / kind
    payload = target / (one.name if kind == "single" else "sub/b.bin")
    payload.parent.mkdir(parents=True)
    payload.hardlink_to(original)
    lst.write_text(f"{kind}\t{source}\n")
    monkeypatch.setattr(sc, "rsync_copy", lambda *_: 0)
    monkeypatch.setattr(sc, "differences", lambda *_: (0, []))
    sc.record(rec, kind, "m1", source, target, "ok")
    assert _check(rec) == 1
    assert rec.read_text().splitlines()[-1].split("\t")[-1].startswith("FAILED")
    assert run_copy(lst, dest, rec) == 2
    assert run_copy(lst, dest, rec, "--dry-run") == 2


def test_copy_rechecks_independence_after_transfer(sets, monkeypatch):
    _, one, lst, dest, rec = sets
    lst.write_text(f"single\t{one}\n")

    def link_instead(src, dst):
        dst.mkdir()
        (dst / src.name).hardlink_to(src)
        return 0

    monkeypatch.setattr(sc, "rsync_copy", link_instead)
    monkeypatch.setattr(sc, "differences", lambda *_: (0, []))
    assert run_copy(lst, dest, rec) == 1
    assert "FAILED" in rec.read_text()


@pytest.mark.parametrize("place", ["record", "alias", "destination", "linked-list"])
def test_copy_protects_input_list_before_first_transfer(sets, place, monkeypatch):
    src, one, lst, dest, rec = sets
    if place == "record":
        rec = lst
    elif place == "alias":
        rec.symlink_to(lst)
    else:
        (dest / "alpha").mkdir()
        inside = dest / "alpha/sets.tsv"
        lst.rename(inside)
        if place == "linked-list":
            lst.symlink_to(inside)
        else:
            lst = inside
        (src / "sets.tsv").write_text("unrelated")
    lst.write_text(f"single\t{one}\nalpha\t{src}\n")
    before = lst.read_bytes()
    monkeypatch.setattr(sc, "rsync_copy", lambda *_: pytest.fail("started copying"))
    for extra in (("--dry-run",), ()):
        assert run_copy(lst, dest, rec, *extra) == 2
        assert lst.read_bytes() == before


def test_backup_paths_reject_non_path_scalars(tmp_path):
    from datetime import datetime, timedelta

    import numpy as np

    for bad in [
        True,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        None,
        1j,
        np.timedelta64(1, "s"),
        np.datetime64("2026-12-31"),
        datetime.now(),
        timedelta(days=1),
        np.int32(1),
        "bad\0path",
    ]:
        with pytest.raises(ValueError):
            sc.overlaps(bad, tmp_path)
        with pytest.raises(ValueError):
            sc.overlaps(tmp_path, bad)
        with pytest.raises(ValueError):
            sc.cmd_copy(bad)


@needs_rsync
@pytest.mark.parametrize("command", ["copy", "check"])
@pytest.mark.parametrize(
    "case", ["empty", "file-link", "dir-link", "dangling", "renamed"]
)
def test_unsafe_backup_tree(sets, command, case):
    src, one, lst, dest, rec = sets
    target = dest / "alpha"
    if case == "empty":
        src = src / "sub/mount"
        (src / "empty").mkdir(parents=True)
    elif case == "renamed":
        # Make the rsync quick check pass while sharing a different source file.
        shutil.copy2(src / "a.csv", src / "sub/old.csv")
    else:
        other = one.parent / "other" if case == "dir-link" else one
        if case == "dir-link":
            other.mkdir()
            (other / "data").touch()
        if case == "dangling":
            other = one.parent / "missing"
        (src / "sub/link").symlink_to(other)
    lst.write_text(f"alpha\t{src}\n")
    if case == "renamed":
        target.mkdir()
        (target / "a.csv").hardlink_to(src / "sub/old.csv")
        shutil.copytree(src / "sub", target / "sub")
    elif command == "check":
        shutil.copytree(src, target, symlinks=True)
    if command == "copy":
        assert run_copy(lst, dest, rec) == 2
        assert not rec.exists()
    else:
        sc.record(rec, "alpha", "m1", src, target, "ok")
        assert _check(rec) == 1
        assert "FAILED" in rec.read_text().splitlines()[-1]
