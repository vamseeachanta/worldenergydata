"""Tests for the recently-closed-issue claimed-vs-shipped drift verifier (#368).

Parsing tests use injected checkers; filesystem tests use temporary trees.
No test makes live ``gh`` calls. Symlink expectations follow issue #368's
``test -L`` requirement: the link itself must exist, including dangling links.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "hygiene"))

from verify_recent_closures import (  # noqa: E402
    COMMENT_MARKER,
    DEFAULT_SINCE_DAYS,
    IssueRef,
    analyze_issue,
    cli_words,
    extract_cli_claims,
    extract_referenced_paths,
    fetch_recent_closed_issues,
    find_checked_acceptance_boxes,
    find_unchecked_acceptance_boxes,
    finding_digest,
    make_cli_checker,
    make_repo_path_checker,
    post_drift_comments,
    render_issue_comment,
    render_report,
)

# --------------------------------------------------------------------------- #
# Checkbox parsing
# --------------------------------------------------------------------------- #


def test_unchecked_boxes_detected():
    body = (
        "## Acceptance criteria\n"
        "- [ ] Script exists\n"
        "- [x] Tests added\n"
        "- [ ] Wired into cron\n"
    )
    assert find_unchecked_acceptance_boxes(body) == [
        "Script exists",
        "Wired into cron",
    ]
    assert find_checked_acceptance_boxes(body) == ["Tests added"]


def test_all_checked_means_no_unchecked():
    body = "- [x] one\n- [X] two\n"
    assert find_unchecked_acceptance_boxes(body) == []
    assert find_checked_acceptance_boxes(body) == ["one", "two"]


def test_asterisk_bullets_and_empty_body():
    assert find_unchecked_acceptance_boxes("* [ ] todo item") == ["todo item"]
    assert find_unchecked_acceptance_boxes("") == []
    assert find_unchecked_acceptance_boxes(None) == []  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# Path extraction
# --------------------------------------------------------------------------- #


def test_backtick_path_extraction():
    body = (
        "Created `scripts/hygiene/verify_recent_closures.py` and "
        "tests at `tests/unit/hygiene/test_verify.py`. "
        "See also `src/worldenergydata/foo.py`."
    )
    assert extract_referenced_paths(body) == [
        "scripts/hygiene/verify_recent_closures.py",
        "tests/unit/hygiene/test_verify.py",
        "src/worldenergydata/foo.py",
    ]


def test_path_extraction_ignores_non_paths_and_dedupes():
    body = (
        "Run `gh issue list` and visit `https://example.com/x.py`. "
        "Glob `data/*.csv` is not testable. "
        "Touch `data/catalog/data-catalog.yml` twice: "
        "`data/catalog/data-catalog.yml`. Also bare word `README`."
    )
    paths = extract_referenced_paths(body)
    assert "data/catalog/data-catalog.yml" in paths
    assert paths.count("data/catalog/data-catalog.yml") == 1  # de-duped
    assert "gh issue list" not in paths  # has spaces
    assert all("*" not in p for p in paths)  # globs excluded
    assert all(not p.startswith("http") for p in paths)  # urls excluded


def test_path_extraction_strips_leading_dotslash_and_trailing_punct():
    body = "see `./scripts/hygiene/x.py`, and `tests/unit/y.py`."
    assert extract_referenced_paths(body) == [
        "scripts/hygiene/x.py",
        "tests/unit/y.py",
    ]


# --------------------------------------------------------------------------- #
# analyze_issue (injected path checker)
# --------------------------------------------------------------------------- #


def _checker(existing: set[str]):
    return lambda p: p in existing


def test_unchecked_boxes_flagged():
    issue = IssueRef(
        number=1,
        title="do a thing",
        body="- [ ] not done yet\n- [x] done",
        url="u",
    )
    finding = analyze_issue(issue, _checker(set()))
    assert finding.has_drift
    assert finding.unchecked_boxes == ("not done yet",)
    assert finding.missing_paths == ()


def test_all_checked_and_existing_files_is_clean():
    issue = IssueRef(
        number=2,
        title="shipped",
        body="- [x] file made: `scripts/hygiene/x.py`\n- [x] tested",
        url="u",
    )
    finding = analyze_issue(issue, _checker({"scripts/hygiene/x.py"}))
    assert not finding.has_drift
    assert finding.unchecked_boxes == ()
    assert finding.missing_paths == ()


def test_referenced_but_missing_file_flagged():
    issue = IssueRef(
        number=3,
        title="claims a file",
        body="- [x] all good\nDelivered `scripts/hygiene/ghost.py`.",
        url="u",
    )
    finding = analyze_issue(issue, _checker({"scripts/hygiene/real.py"}))
    assert finding.has_drift
    assert finding.unchecked_boxes == ()
    assert finding.missing_paths == ("scripts/hygiene/ghost.py",)


def test_both_drift_types_at_once():
    issue = IssueRef(
        number=4,
        title="messy",
        body="- [ ] still open box\nMade `tests/unit/missing.py`.",
        url="u",
    )
    finding = analyze_issue(issue, _checker(set()))
    assert finding.unchecked_boxes == ("still open box",)
    assert finding.missing_paths == ("tests/unit/missing.py",)
    assert finding.has_drift


# --------------------------------------------------------------------------- #
# Real path checker (uses a tmp tree, not the repo)
# --------------------------------------------------------------------------- #


def test_make_repo_path_checker(tmp_path: Path):
    (tmp_path / "scripts" / "hygiene").mkdir(parents=True)
    (tmp_path / "scripts" / "hygiene" / "x.py").write_text(
        "# hi", encoding="utf-8", newline="\n"
    )
    checker = make_repo_path_checker(tmp_path)
    assert checker("scripts/hygiene/x.py") is True
    assert checker("scripts/hygiene/nope.py") is False
    # path traversal escape is treated as not-found
    assert checker("../../../etc/passwd") is False


def _symlink_issue(body: str) -> IssueRef:
    return IssueRef(number=368, title="Symlink presence", body=body)


@pytest.mark.parametrize(
    "claim",
    ["Symlinks `data/link` are present", "Symbolic links `data/link` exist"],
)
def test_plural_symlink_claims_remain_unverified(tmp_path: Path, claim: str):
    from verify_recent_closures import make_repo_link_checker

    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "link").write_text(
        "regular file", encoding="utf-8", newline="\n"
    )
    finding = analyze_issue(
        _symlink_issue(f"- [x] {claim}"),
        make_repo_path_checker(tmp_path),
        make_repo_link_checker(tmp_path),
    )
    assert finding.unverified_symlink_claims == (claim,)
    assert finding.missing_paths == ()
    assert finding.missing_symlinks == ()
    assert finding.has_drift


@pytest.mark.parametrize(
    "claim, path",
    [
        ("Created `data/symlink`", "data/symlink"),
        ("Created `data/result` using `symbolic link`", "data/result"),
    ],
)
@pytest.mark.parametrize("present", [True, False])
def test_inline_code_terms_preserve_generic_path_checks(
    tmp_path: Path, claim: str, path: str, present: bool
):
    from verify_recent_closures import make_repo_link_checker

    (tmp_path / "data").mkdir()
    if present:
        (tmp_path / path).write_text("regular file", encoding="utf-8", newline="\n")
    finding = analyze_issue(
        _symlink_issue(f"- [x] {claim}"),
        make_repo_path_checker(tmp_path),
        make_repo_link_checker(tmp_path),
    )
    assert finding.unverified_symlink_claims == ()
    assert finding.missing_paths == (() if present else (path,))
    assert finding.missing_symlinks == ()
    assert finding.has_drift is not present


def test_link_checker_recognizes_platform_junction(tmp_path: Path, monkeypatch):
    from verify_recent_closures import make_repo_link_checker

    (tmp_path / "data").mkdir()
    junction = tmp_path / "data" / "link"
    junction.mkdir()
    (tmp_path / "data" / "regular").mkdir()
    # Exercise the platform predicate without requiring Windows privileges.
    monkeypatch.setattr(
        Path, "is_junction", lambda path: path == junction, raising=False
    )
    checker = make_repo_link_checker(tmp_path)
    assert checker("data/link") is True
    assert checker("data/regular") is False


def test_symlink_claim_distinguishes_regular_and_dangling_paths(tmp_path: Path):
    from verify_recent_closures import make_repo_link_checker

    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "regular").write_text(
        "present", encoding="utf-8", newline="\n"
    )
    (tmp_path / "data" / "valid").symlink_to("regular")
    (tmp_path / "data" / "dangling").symlink_to("absent")
    exists = make_repo_path_checker(tmp_path)
    is_link = make_repo_link_checker(tmp_path)
    # Independent truth table from #368's test -L semantics, not path existence.
    cases = {"valid": True, "dangling": True, "regular": False, "missing": False}
    for name, expected in cases.items():
        path = f"data/{name}"
        finding = analyze_issue(
            _symlink_issue(f"- [x] Symlink `{path}` is present."), exists, is_link
        )
        assert is_link(path) is expected
        assert finding.missing_symlinks == (() if expected else (path,))
        assert finding.missing_paths == ()
        assert finding.has_drift is not expected


def test_symlink_claim_rejects_parent_escape(tmp_path: Path, monkeypatch):
    from verify_recent_closures import make_repo_link_checker

    repo = tmp_path / "repo"
    outside = tmp_path / "outside"
    repo.mkdir()
    outside.mkdir()
    (outside / "link").symlink_to("absent")
    (repo / "data").symlink_to(outside, target_is_directory=True)
    inspected = []
    original = Path.is_symlink

    def record_inspection(path):
        inspected.append(path)
        return original(path)

    monkeypatch.setattr(Path, "is_symlink", record_inspection)
    checker = make_repo_link_checker(repo)
    assert checker("data/link") is False
    assert inspected == []  # Reject the parent before inspecting an external link.
    finding = analyze_issue(
        _symlink_issue("- [x] Symlink present: `data/link`"),
        make_repo_path_checker(repo),
        checker,
    )
    assert finding.missing_symlinks == ("data/link",)
    assert inspected == []


def test_link_checker_rejects_traversal_and_absolute_paths(tmp_path: Path):
    from verify_recent_closures import make_repo_link_checker

    repo = tmp_path / "repo"
    repo.mkdir()
    (tmp_path / "link").symlink_to("absent")
    checker = make_repo_link_checker(repo)
    assert checker("../link") is False
    assert checker("data/../../link") is False
    assert checker(str(tmp_path / "link")) is False
    assert checker("") is False
    assert checker(".") is False


def test_link_checker_resolves_only_parent_and_handles_parent_loop(tmp_path: Path):
    from verify_recent_closures import make_repo_link_checker

    repo = tmp_path / "repo"
    (repo / "data").mkdir(parents=True)
    (repo / "alias").symlink_to("data", target_is_directory=True)
    (repo / "data" / "link").symlink_to(tmp_path / "external-target")
    (repo / "loop").symlink_to("loop")
    checker = make_repo_link_checker(repo)
    assert checker("alias/link") is True
    assert checker("loop/link") is False


def test_symlink_claims_use_injected_checker_and_preserve_generic_mentions():
    calls = []

    def is_link(path):
        calls.append(path)
        return True

    finding = analyze_issue(
        _symlink_issue(
            "- [X] Symbolic link `./data/link` exists\n"
            "- [x] Symlink present: `data/link`\n"
            "Delivered `data/link`.\n"
        ),
        _checker(set()),
        is_link,
    )
    assert calls == ["data/link"]  # Duplicate claims need one presence check.
    assert finding.missing_symlinks == ()
    assert finding.missing_paths == ("data/link",)


def test_unrecognized_symlink_prose_remains_unverified():
    claims = (
        "Symlink `data/link` might be generated by `touch data/link`",
        "Symlink `../link` exists",
        "Symlink `data/link` is present and executable",
    )

    def unexpected_check(path):
        raise AssertionError("Unrecognized claims must not be checked")

    finding = analyze_issue(
        _symlink_issue("\n".join(f"- [x] {claim}" for claim in claims)),
        unexpected_check,
        unexpected_check,
    )
    assert finding.unverified_symlink_claims == claims
    assert finding.missing_paths == ()
    assert finding.has_drift


def test_symlink_claim_without_checker_is_unverified():
    claim = "Symlink `data/link` exists"
    finding = analyze_issue(_symlink_issue(f"- [x] {claim}"), _checker(set()))
    assert finding.unverified_symlink_claims == (claim,)
    assert finding.missing_symlinks == ()
    assert finding.missing_paths == ()


def test_unchecked_symlink_claim_is_still_incomplete():
    claim = "Symlink present: `link`"
    finding = analyze_issue(
        _symlink_issue(f"- [ ] {claim}"), _checker(set()), _checker({"link"})
    )
    assert finding.unchecked_boxes == (claim,)
    assert finding.missing_symlinks == ()
    assert finding.has_drift


def test_symlink_findings_render_in_existing_report():
    findings = [
        analyze_issue(
            _symlink_issue("- [x] Symlink `data/link` exists"),
            _checker(set()),
            _checker(set()),
        ),
        analyze_issue(
            _symlink_issue("- [x] Symlink `data/other` might exist"),
            _checker(set()),
            _checker(set()),
        ),
    ]
    report = render_report(
        findings,
        owner_repo="o/r",
        since_days=DEFAULT_SINCE_DAYS,
        scanned=len(findings),
    )
    assert "Claimed symlink missing or not a symlink" in report
    assert "`data/link`" in report
    assert "Symlink claims unverified" in report
    assert "Symlink `data/other` might exist" in report


def test_main_injects_link_checker_without_live_github(
    tmp_path: Path, monkeypatch, capsys
):
    import verify_recent_closures as verifier

    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "link").symlink_to("absent")
    monkeypatch.setattr(
        verifier,
        "fetch_recent_closed_issues",
        lambda *args: [_symlink_issue("- [x] Symlink `data/link` exists")],
    )
    # CLI status values follow its existing clean/drift contract.
    assert verifier.main(["--repo-root", str(tmp_path), "--no-report"]) == 0
    assert "No claimed-vs-shipped drift detected" in capsys.readouterr().out
    monkeypatch.setattr(
        verifier,
        "fetch_recent_closed_issues",
        lambda *args: [_symlink_issue("- [x] Symlink `data/missing` exists")],
    )
    assert verifier.main(["--repo-root", str(tmp_path), "--no-report"]) == 1
    assert "Claimed symlink missing or not a symlink" in capsys.readouterr().out


def test_report_write_uses_utf8_and_explicit_lf(tmp_path: Path, monkeypatch, capsys):
    import verify_recent_closures as verifier

    original_write = Path.write_text

    def windows_default_write(path, text, **kwargs):
        # Emulate Windows newline translation when the caller omits its policy.
        kwargs.setdefault("newline", "\r\n")
        return original_write(path, text, **kwargs)

    monkeypatch.setattr(Path, "write_text", windows_default_write)
    monkeypatch.setattr(verifier, "fetch_recent_closed_issues", lambda *args: [])
    reports = tmp_path / "reports"
    assert (
        verifier.main(
            ["--repo-root", tmp_path.as_posix(), "--report-dir", reports.as_posix()]
        )
        == 0
    )
    output = next(reports.glob("*.md")).read_bytes()
    assert b"\r\n" not in output
    assert output.decode("utf-8") + "\n" == capsys.readouterr().out


def test_report_diagnostic_uses_posix_path(tmp_path: Path, monkeypatch, capsys):
    import verify_recent_closures as verifier

    original_as_posix = Path.as_posix

    def display_path(path):
        return "reports/closure.md" if path.suffix == ".md" else original_as_posix(path)

    monkeypatch.setattr(Path, "as_posix", display_path)
    monkeypatch.setattr(verifier, "fetch_recent_closed_issues", lambda *args: [])
    assert (
        verifier.main(
            [
                "--repo-root",
                tmp_path.as_posix(),
                "--report-dir",
                (tmp_path / "reports").as_posix(),
            ]
        )
        == 0
    )
    assert capsys.readouterr().err == "Report written to reports/closure.md\n"


# --------------------------------------------------------------------------- #
# Report rendering + gh fetch parsing (injected runner)
# --------------------------------------------------------------------------- #


def test_render_report_clean_and_drifted():
    clean = render_report(
        [],
        owner_repo="o/r",
        since_days=30,
        scanned=5,
        today="2026-06-20",
    )
    assert "No claimed-vs-shipped drift detected" in clean
    assert "Issues scanned: 5" in clean

    from verify_recent_closures import IssueFinding

    drifted = render_report(
        [
            IssueFinding(
                number=7,
                title="bad",
                url="http://x/7",
                unchecked_boxes=("box one",),
                missing_paths=("scripts/ghost.py",),
            )
        ],
        owner_repo="o/r",
        since_days=30,
        scanned=1,
        today="2026-06-20",
    )
    assert "#7 — bad" in drifted
    assert "scripts/ghost.py" in drifted
    assert "box one" in drifted


def test_fetch_recent_closed_issues_with_injected_runner():
    payload = (
        '[{"number": 10, "title": "t", "body": "- [ ] x", '
        '"closed_at": "2026-06-01T00:00:00Z", "html_url": "http://x/10"}]'
    )
    calls = []

    def runner(cmd):
        calls.append(cmd)
        return payload

    issues = fetch_recent_closed_issues(
        "o/r", 30, 40, runner=runner, now=datetime(2026, 6, 20, tzinfo=timezone.utc)
    )
    assert len(issues) == 1
    assert issues[0].number == 10
    assert issues[0].body == "- [ ] x"
    assert issues[0].url == "http://x/10"
    # REST endpoint named in the issue, not the GraphQL-backed ``gh issue list``.
    assert calls[0][:5] == ["gh", "api", "-X", "GET", "repos/o/r/issues"]
    assert "state=closed" in calls[0]
    assert "since=2026-05-21T00:00:00Z" in calls[0]


def test_fetch_skips_pull_requests_and_issues_closed_before_window():
    items = [
        {
            "number": 1,
            "title": "pr",
            "closed_at": "2026-06-10T00:00:00Z",
            "pull_request": {"url": "x"},
        },
        {"number": 2, "title": "old", "closed_at": "2026-01-01T00:00:00Z"},
        {"number": 3, "title": "new", "closed_at": "2026-06-10T00:00:00Z"},
    ]
    issues = fetch_recent_closed_issues(
        "o/r",
        30,
        40,
        runner=lambda cmd: json.dumps(items),
        now=datetime(2026, 6, 20, tzinfo=timezone.utc),
    )
    assert [i.number for i in issues] == [3]


def test_default_report_includes_drift_past_first_page(monkeypatch, capsys):
    import verify_recent_closures as verifier

    closed = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    first = [{"number": n, "closed_at": closed} for n in range(1, 101)]
    last = {"number": 101, "closed_at": closed, "body": "- [ ] missing"}

    def runner(cmd):
        assert "GET" in cmd
        return json.dumps({"page=1": first, "page=2": [last]}[cmd[-1]])

    monkeypatch.setattr(verifier, "_default_gh_runner", runner)
    assert verifier.main(["--no-report"]) == 1
    report = capsys.readouterr().out
    assert "Issues scanned: 101" in report
    assert "## #101 " in report

    assert verifier.main(["--no-report", "--max-issues", "40"]) == 0
    assert "Issues scanned: 40" in capsys.readouterr().out

    assert verifier.main(["--no-report", "--comment"]) == 0
    assert "Issues scanned: 40" in capsys.readouterr().out


@pytest.mark.parametrize("limit", ["0", "-1"])
def test_invalid_limit_cannot_report_clean(limit):
    import verify_recent_closures as verifier

    with pytest.raises(SystemExit) as exc:
        verifier.main(["--no-report", "--max-issues", limit])
    assert exc.value.code == 2


def test_fetch_pages_until_short_page_and_stops_at_max():
    def page(n, start):
        return [
            {"number": start + k, "title": "t", "closed_at": "2026-06-10T00:00:00Z"}
            for k in range(n)
        ]

    pages = {1: page(100, 0), 2: page(5, 100)}
    seen = []

    def runner(cmd):
        number = int(next(a for a in cmd if a.startswith("page=")).split("=")[1])
        seen.append(number)
        return json.dumps(pages.get(number, []))

    now = datetime(2026, 6, 20, tzinfo=timezone.utc)
    issues = fetch_recent_closed_issues("o/r", 30, 500, runner=runner, now=now)
    assert len(issues) == 105 and seen == [1, 2]
    seen.clear()
    issues = fetch_recent_closed_issues("o/r", 30, 40, runner=runner, now=now)
    assert len(issues) == 40 and seen == [1]


def test_path_extraction_checks_file_of_node_ids_and_pinned_refs():
    body = (
        "`tests/unit/x/test_a.py::TestA::test_b[p-1]` and "
        "`src/worldenergydata/cli@b1394197a66f` and "
        "`tests/unit/x/test_a.py::test_c` and "
        "`src/a/b.py:119-125` and `src/a/c.py:30` and `tests/pytest.ini\\`"
    )
    assert extract_referenced_paths(body) == [
        "tests/unit/x/test_a.py",
        "src/worldenergydata/cli",
        "src/a/b.py",
        "src/a/c.py",
        "tests/pytest.ini",
    ]


# --------------------------------------------------------------------------- #
# CLI command claims (--cli)
# --------------------------------------------------------------------------- #


def test_cli_claims_only_from_checkboxes():
    body = (
        "Run `worldenergydata bsee refresh` in prose.\n"
        "- [x] `worldenergydata bsee  production --lease 1` works\n"
        "- [ ] `worldenergydata fieldecon npv` and `worldenergydata` respond\n"
        "- [x] `worldenergydata bsee production` again\n"
    )
    assert extract_cli_claims(body) == [
        "worldenergydata bsee production --lease 1",
        "worldenergydata fieldecon npv",
        "worldenergydata",
        "worldenergydata bsee production",
    ]


@pytest.mark.parametrize(
    "command,words",
    [
        ("worldenergydata", ()),
        ("worldenergydata bsee production --lease 1", ("bsee", "production")),
        ("worldenergydata fieldecon calculate-mirr", ("fieldecon", "calculate-mirr")),
        # Positional arguments end the command path (docs/CLI.md examples).
        ("worldenergydata fieldecon classify 5000", ("fieldecon", "classify")),
        ("worldenergydata bsee lease-history MC 252", ("bsee", "lease-history")),
        ("worldenergydata a b c d", ("a", "b", "c")),
        # Shell metacharacters make the claim invalid; nothing is run.
        ("worldenergydata bsee; rm -rf x", None),
        ("worldenergydata $(id)", None),
        ("worldenergydata bsee x|y", None),
        ("other bsee", None),
    ],
)
def test_cli_words_keeps_the_command_path_and_drops_arguments(command, words):
    assert cli_words(command) == words


def test_cli_claims_checked_with_injected_checker():
    issue = IssueRef(
        number=5,
        title="cli",
        body=(
            "- [x] `worldenergydata good` works\n"
            "- [x] `worldenergydata bad --flag` works\n"
            "- [x] `worldenergydata x|y` works\n"
        ),
    )
    calls = []

    def checker(words):
        calls.append(words)
        return "ok" if words == ("good",) else "failed"

    finding = analyze_issue(issue, lambda p: True, cli_checker=checker)
    assert calls == [("good",), ("bad",)]
    assert finding.cli_results == (
        ("worldenergydata good", "ok"),
        ("worldenergydata bad --flag", "failed"),
        ("worldenergydata x|y", "invalid_claim"),
    )
    assert finding.has_drift
    clean = analyze_issue(
        IssueRef(1, "t", "- [x] `worldenergydata good` works"),
        lambda p: True,
        cli_checker=checker,
    )
    assert not clean.has_drift
    # Without --cli the claim is not examined at all.
    assert analyze_issue(issue, lambda p: True).cli_results == ()


def test_make_cli_checker_runs_help_without_shell_and_caches():
    calls = []

    def runner(cmd):
        calls.append(list(cmd))
        return 0 if cmd[1] == "ok" else 2

    check = make_cli_checker(executable="/bin/wed", runner=runner)
    assert check(("ok",)) == "ok"
    assert check(("ok",)) == "ok"
    assert check(("nope", "sub")) == "failed"
    assert calls == [
        ["/bin/wed", "ok", "--help"],
        ["/bin/wed", "nope", "sub", "--help"],
    ]


def test_make_cli_checker_timeout_fails_and_missing_executable_is_unverified(
    monkeypatch,
):
    import verify_recent_closures as verifier

    def slow(cmd):
        raise subprocess.TimeoutExpired(cmd, 1)

    assert make_cli_checker(executable="/bin/wed", runner=slow)(("x",)) == "failed"
    monkeypatch.setattr(verifier.shutil, "which", lambda name: None)
    assert make_cli_checker(runner=lambda cmd: 0)(("x",)) == "unverified"


def test_cli_results_render_in_report():
    from verify_recent_closures import IssueFinding

    report = render_report(
        [IssueFinding(3, "t", "", cli_results=(("worldenergydata x", "failed"),))],
        owner_repo="o/r",
        since_days=30,
        scanned=1,
        today="2026-12-19",
    )
    assert "CLI command claims" in report
    assert "`worldenergydata x`: failed" in report


# --------------------------------------------------------------------------- #
# Drift comments (--comment)
# --------------------------------------------------------------------------- #


def _drifted(number=9):
    from verify_recent_closures import IssueFinding

    return IssueFinding(number, "t", "", missing_paths=("scripts/ghost.py",))


def test_comment_posted_once_then_unchanged():
    finding = _drifted()
    posts = []
    existing: list[dict] = [{"body": "unrelated"}]

    def runner(cmd):
        if "POST" in cmd:
            body = next(a for a in cmd if a.startswith("body="))[5:]
            posts.append((cmd[4], body))
            existing.append({"body": body})
            return "{}"
        return json.dumps(existing)

    clean = _drifted(10).__class__(10, "clean", "")
    assert post_drift_comments([finding, clean], "o/r", runner=runner) == [
        (9, "posted")
    ]
    assert posts[0][0] == "repos/o/r/issues/9/comments"
    assert "scripts/ghost.py" in posts[0][1]
    assert posts[0][1].startswith(
        f"{COMMENT_MARKER} sha256={finding_digest(finding)} -->"
    )
    assert post_drift_comments([finding], "o/r", runner=runner) == [(9, "unchanged")]
    assert len(posts) == 1


def test_comment_reposted_when_findings_change():
    from verify_recent_closures import IssueFinding

    old = render_issue_comment(_drifted(), today="2026-12-01")
    changed = IssueFinding(9, "t", "", missing_paths=("scripts/other.py",))
    posts = []

    def runner(cmd):
        if "POST" in cmd:
            posts.append(cmd)
            return "{}"
        return json.dumps([{"body": old}])

    assert post_drift_comments([changed], "o/r", runner=runner) == [(9, "posted")]
    assert all("reopen" not in " ".join(c[:5]) for c in posts)


def test_main_without_comment_never_writes(monkeypatch, tmp_path: Path):
    import verify_recent_closures as verifier

    monkeypatch.setattr(
        verifier,
        "fetch_recent_closed_issues",
        lambda *args: [IssueRef(1, "t", "- [ ] open box")],
    )

    def boom(*args, **kwargs):
        raise AssertionError("comments must be opt-in")

    monkeypatch.setattr(verifier, "post_drift_comments", boom)
    assert verifier.main(["--repo-root", str(tmp_path), "--no-report"]) == 1


def test_fetch_handles_empty_output():
    issues = fetch_recent_closed_issues("o/r", 30, 40, runner=lambda cmd: "")
    assert issues == []
