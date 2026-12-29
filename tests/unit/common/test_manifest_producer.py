"""Local Git fixtures for deterministic manifest producer identity."""

import hashlib
import json
import subprocess

import pytest

from worldenergydata.common.artifact_snapshot import build_artifacts
from worldenergydata.common.input_snapshot import InputIntegrityError, freeze_inputs
from worldenergydata.common.manifest_producer import verified_producer

CODE = {"build.py": b"import helper\n", "helper.py": b"value = 1\n"}


def _git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "Test")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "core.autocrlf", "false")
    for path, content in CODE.items():
        (root / path).write_bytes(content)
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "producer")
    return root, _git(root, "rev-parse", "HEAD")


def _build(root, commit, *, after_render=None):
    def render(inputs, stage):
        producer = verified_producer(root, commit, inputs, CODE)
        stage.write("report", inputs.bytes["helper.py"])
        if after_render:
            after_render()
        manifest = {"producer": producer, "outputs": dict(stage.sha256)}
        stage.write("manifest", json.dumps(manifest, sort_keys=True).encode())

    return build_artifacts(
        {path: root / path for path in CODE}, ("report", "manifest"), render
    )


def test_artifact_commit_does_not_change_producer_or_manifest(repo):
    root, commit = repo
    original = _build(root, commit).bytes["manifest"]
    assert json.loads(original)["producer"] == {
        "commit": commit,
        "executable_sha256": {
            path: hashlib.sha256(raw).hexdigest() for path, raw in CODE.items()
        },
    }
    (root / "manifest.json").write_bytes(original)
    _git(root, "add", "manifest.json")
    _git(root, "commit", "-qm", "artifact")
    assert _git(root, "rev-parse", "HEAD") != commit
    assert _build(root, commit).bytes["manifest"] == original


def test_dirty_helper_and_mid_build_change_both_fail(repo):
    root, commit = repo

    def change_helper():
        (root / "helper.py").write_bytes(b"value = 2\n")

    with pytest.raises(InputIntegrityError, match="input changed"):
        _build(root, commit, after_render=change_helper)
    with pytest.raises(ValueError, match="helper.py"):
        _build(root, commit)


def test_unrelated_commit_with_identical_code_is_rejected(repo):
    root, commit = repo
    _git(root, "checkout", "-qb", "other")
    _git(root, "commit", "-q", "--allow-empty", "-m", "other producer")
    unrelated = _git(root, "rev-parse", "HEAD")
    _git(root, "checkout", "-q", "--detach", commit)
    with pytest.raises(ValueError, match="ancestor"):
        _build(root, unrelated)


def test_shallow_build_requires_explicit_history_hydration(repo, tmp_path):
    root, commit = repo
    _git(root, "commit", "-q", "--allow-empty", "-m", "artifact")
    shallow = tmp_path / "shallow"
    _git(tmp_path, "clone", "-q", "--depth=1", root.as_uri(), "shallow")
    with pytest.raises(ValueError, match="producer commit"):
        _build(shallow, commit)
    assert _git(shallow, "rev-parse", "--is-shallow-repository") == "true"
    _git(shallow, "fetch", "-q", "--unshallow", "origin")
    assert _build(shallow, commit).bytes == _build(root, commit).bytes


def test_short_missing_and_non_commit_identities_are_rejected(repo):
    root, commit = repo
    blob = _git(root, "rev-parse", "HEAD:build.py")
    for invalid in (commit[:8], "0" * 40, blob):
        with pytest.raises(ValueError, match="producer commit"):
            _build(root, invalid)


def test_producer_requires_an_explicit_frozen_code_set(repo):
    root, commit = repo
    with freeze_inputs({"build.py": root / "build.py"}) as inputs:
        with pytest.raises(ValueError, match="at least one executable"):
            verified_producer(root, commit, inputs, [])
        with pytest.raises(ValueError, match="frozen.*helper.py"):
            verified_producer(root, commit, inputs, CODE)


def test_untracked_code_cannot_enter_producer_record(repo):
    root, commit = repo
    extra = root / "extra.py"
    extra.write_bytes(b"")
    with freeze_inputs({"extra.py": extra}) as inputs:
        with pytest.raises(ValueError, match="missing producer blob"):
            verified_producer(root, commit, inputs, ["extra.py"])
