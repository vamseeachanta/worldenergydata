"""Read-only cache audit on synthetic bytes; no download and no unpickling."""

import hashlib
import importlib.util
import json
import pickle
import socket
from pathlib import Path
from types import SimpleNamespace

import pytest

from worldenergydata.bsee.data.refresh.url_registry import get_all_specs

SCRIPT = Path(__file__).resolve().parents[3] / "scripts/bsee/audit_registry_cache.py"
_SPEC = importlib.util.spec_from_file_location("audit_registry_cache", SCRIPT)
cache = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(cache)

POINTER = b"version https://git-lfs.github.com/spec/v1\noid sha256:0\nsize 1\n"


def spec(folder, *names):
    return SimpleNamespace(bin_dir=folder, expected_bins=names)


def sha(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture(autouse=True)
def no_network_or_unpickling(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the audit must only read bytes")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(pickle, "load", refuse)
    monkeypatch.setattr(pickle, "loads", refuse)


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / "cache"
    (folder / "war").mkdir(parents=True)
    return folder


def write_digests(tmp_path, text):
    path = tmp_path / "digests.json"
    path.write_text(text if isinstance(text, str) else json.dumps(text), "utf-8")
    return path


def test_each_state_is_reported_once_and_nothing_changes(root, tmp_path):
    content = {
        "good.bin": b"good",
        "changed.bin": b"changed",
        "present.bin": b"present",
        "empty.bin": b"",
        "pointer.bin": POINTER,
    }
    for name, data in content.items():
        (root / "war" / name).write_bytes(data)
    (root / "war" / "folder.bin").mkdir()
    trusted = {"war/good.bin": sha(b"good"), "war/changed.bin": sha(b"original")}
    specs = [spec("war", "present.bin", "good.bin", "absent.bin", "folder.bin")]
    specs += [spec("war", "pointer.bin", "empty.bin", "changed.bin")]

    report = cache.audit(specs, root, write_digests(tmp_path, trusted))

    states = {item["path"]: item["state"] for item in report["files"]}
    assert states == {
        "war/absent.bin": "MISSING",
        "war/changed.bin": "MISMATCH",
        "war/empty.bin": "EMPTY",
        "war/folder.bin": "UNREADABLE",
        "war/good.bin": "MATCH",
        "war/pointer.bin": "LFS_POINTER",
        "war/present.bin": "UNVERIFIED",
    }
    assert list(states) == sorted(states)
    assert (report["dataset_count"], report["file_count"]) == (2, 7)
    assert sum(report["states"].values()) == 7
    assert report["all_files_match"] is False
    assert str(tmp_path) not in json.dumps(report)
    for name, data in content.items():
        assert (root / "war" / name).read_bytes() == data


def test_a_local_digest_alone_is_not_verification(root):
    (root / "war/a.bin").write_bytes(b"data")
    report = cache.audit([spec("war", "a.bin")], root)
    assert report["files"][0] == {
        "path": "war/a.bin",
        "state": "UNVERIFIED",
        "size_bytes": 4,
        "sha256": sha(b"data"),
    }


def test_file_changed_while_read_is_unstable(root, monkeypatch):
    target = root / "war/a.bin"
    target.write_bytes(b"data")
    original = Path.open

    def grow(path, *args, **kwargs):
        with original(path, "ab") as stream:
            stream.write(b"more")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", grow)
    assert cache.inspect_file(root.resolve(), "war/a.bin", None)["state"] == "UNSTABLE"


def test_link_out_of_the_cache_is_not_followed(root, tmp_path):
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"secret")
    try:
        (root / "war/a.bin").symlink_to(outside)
    except OSError:
        pytest.skip("this account cannot create links")
    item = cache.inspect_file(root.resolve(), "war/a.bin", sha(b"secret"))
    assert item["state"] == "UNREADABLE" and "sha256" not in item


@pytest.mark.parametrize("name", ["../x.bin", "/x.bin", "C:/x.bin", "a\\b.bin", ""])
def test_registry_names_cannot_leave_the_cache(name):
    with pytest.raises(ValueError, match="plain relative path"):
        cache._relative(name)


def test_repeated_registry_path_is_an_error():
    with pytest.raises(ValueError, match="more than once"):
        cache.registry_paths([spec("war", "a.bin"), spec("war", "a.bin")])


@pytest.mark.parametrize(
    "text, message",
    [
        ("{}", "nonempty"),
        ("[]", "nonempty"),
        ('{"war/a.bin": "ABC"}', "not a lowercase SHA-256"),
        ('{"war/other.bin": "%s"}' % ("0" * 64), "unregistered"),
        ('{"war/a.bin": "x", "war/a.bin": "y"}', "repeats"),
    ],
)
def test_bad_digest_file_is_an_error(tmp_path, text, message):
    with pytest.raises(ValueError, match=message):
        cache.load_digests(write_digests(tmp_path, text), ["war/a.bin"])


def test_exit_status_and_json(root, tmp_path, monkeypatch, capsys):
    (root / "war/a.bin").write_bytes(b"data")
    monkeypatch.setattr(cache, "_registry", lambda folder: [spec("war", "a.bin")])
    good = write_digests(tmp_path, {"war/a.bin": sha(b"data")})
    base = ["--cache-root", str(root)]
    assert cache.main([*base, "--digests", str(good)]) == 0
    assert json.loads(capsys.readouterr().out)["all_files_match"] is True
    assert cache.main(base) == 1
    assert json.loads(capsys.readouterr().out)["states"]["UNVERIFIED"] == 1
    assert cache.main(["--cache-root", str(root / "absent")]) == 2
    captured = capsys.readouterr()
    assert not captured.out and "cache root is not a folder" in captured.err


def test_current_registry_is_covered_file_by_file(root):
    specs = get_all_specs()
    report = cache.audit(specs, root)
    expected = {f"{s.bin_dir}/{name}" for s in specs for name in s.expected_bins}
    assert {item["path"] for item in report["files"]} == expected
    assert report["states"]["MISSING"] == report["file_count"] == len(expected)
