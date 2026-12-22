"""Path-only report moves, constructed in a disposable Git object database."""

import hashlib
import subprocess
from dataclasses import replace

import pytest

from scripts.maintenance.report_rename_evidence import Approval, verify_rename
from scripts.maintenance.verify_repo_structure import (
    WorktreeStatusEntry,
    load_contract,
    validate_worktree_status_entries,
)


@pytest.fixture
def history(tmp_path, monkeypatch):
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Fixture")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "fixture@example.org")

    def git(*args, data=b""):
        return (
            subprocess.check_output(["git", *args], cwd=tmp_path, input=data)
            .strip()
            .decode()
        )

    git("init", "-q", "--bare")

    def revision(entries):
        lines = []
        for name, content in entries.items():
            oid = git("hash-object", "-w", "--stdin", data=content)
            lines.append(f"100644 blob {oid}\t{name}\n")
        reports = git("mktree", data="".join(lines).encode())
        tree = git("mktree", data=f"040000 tree {reports}\treports\n".encode())
        return git("commit-tree", tree, "-m", "fixture")

    return revision


def evidence(history, entries):
    return Approval(
        history({"prior.html": b"example\r\n"}),
        history(entries),
        "reports/prior.html",
        "reports/anchor_field_demo_report.html",
        hashlib.sha256(b"example\r\n").hexdigest(),
        "https://github.com/vamseeachanta/worldenergydata/pull/123#pullrequestreview-456",
        "reviewer",
    )


def check(root, item, **changes):
    contract = load_contract("config/repo_structure.yml")
    verify_rename(root, item.base, item.head, replace(item, **changes), contract)


def test_approved_move_preserves_bytes_and_does_not_change_policy(history, tmp_path):
    item = evidence(history, {"anchor_field_demo_report.html": b"example\r\n"})
    check(tmp_path, item)
    violations = validate_worktree_status_entries(
        [WorktreeStatusEntry("R ", item.destination, item.source)],
        load_contract("config/repo_structure.yml"),
    )
    assert violations[0].code == "generated-artifact-deletion-or-relocation"


@pytest.mark.parametrize(
    "entries",
    [
        {},
        {"anchor_field_demo_report.html": b"example\n"},
        {"prior.html": b"example\r\n", "anchor_field_demo_report.html": b"example\r\n"},
        {"other.html": b"example\r\n"},
    ],
)
def test_deletion_edit_copy_or_wrong_target_is_not_a_rename(history, tmp_path, entries):
    with pytest.raises(ValueError):
        check(tmp_path, evidence(history, entries))


@pytest.mark.parametrize(
    "change",
    [
        {"sha256": "0" * 64},
        {"review": ""},
        {"reviewer": " "},
        {"head": "a" * 40},
        {"base": "0" * 40},
        {"source": "reports/../prior.html"},
        {"review": "https://github.com/example/other/pull/123#pullrequestreview-456"},
    ],
)
def test_stale_or_unattributed_evidence(history, tmp_path, change):
    item = evidence(history, {"anchor_field_demo_report.html": b"example\r\n"})
    with pytest.raises(ValueError):
        check(tmp_path, item, **change)
