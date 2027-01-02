"""Literal full-mode and PR goldens, independent of the checkout's fast APIs."""

import importlib.util
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def load():
    spec = importlib.util.spec_from_file_location(
        "explain_selection", REPO / "scripts/ci/explain_selection.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def tree(tmp_path):
    for path in (
        "tests/unit/alpha/test_a.py",
        "tests/unit/beta/test_b.py",
        "tests/contracts/test_c.py",
    ):
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("", encoding="utf-8", newline="\n")
    return tmp_path


# Hand calculation: contracts is always-on. A module/package adds its unit home.
# Core selects top-level contracts + unit and the two sequential targets even
# when absent; the full matrix only emits directories present in this fixture.
# A rename selects its destination; the source is context only. Deletion selects its old path.
GOLDENS = [
    (
        "M\tsrc/worldenergydata/engine.py\n",
        (
            "M src/worldenergydata/engine.py -> core\n"
            "  scope=full; targets=tests/contracts tests/unit tests/integration tests/performance\n"
            "scope=full\nxdist=tests/contracts tests/unit\nseq=tests/integration tests/performance\n"
            "shards:\n  unit-alpha [xdist]: tests/unit/alpha\n"
            "  unit-beta [xdist]: tests/unit/beta\n  contracts [xdist]: tests/contracts\n"
        ),
    ),
    (
        "config/repo_structure.yml\n",
        (
            "M config/repo_structure.yml -> selector route\n"
            "  scope=modules; targets=tests/contracts\n"
            "scope=modules\nxdist=tests/contracts\nseq=\n"
            "shards:\n  _always [xdist]: tests/contracts\n"
        ),
    ),
    (
        "D\tsrc/worldenergydata/alpha/removed.py\n",
        (
            "D src/worldenergydata/alpha/removed.py -> selector route\n"
            "  scope=modules; targets=tests/contracts tests/unit/alpha\n"
            "scope=modules\nxdist=tests/contracts tests/unit/alpha\nseq=\n"
            "shards:\n  _always [xdist]: tests/contracts\n  unit-alpha [xdist]: tests/unit/alpha\n"
        ),
    ),
    (
        (
            "R100\tpackages/worldenergydata-alpha/src/worldenergydata/alpha/api.py\t"
            "packages/worldenergydata-beta/src/worldenergydata/beta/api.py\n"
        ),
        (
            "R100 packages/worldenergydata-alpha/src/worldenergydata/alpha/api.py -> selector route (context only)\n"
            "  scope=modules; targets=tests/contracts tests/unit/alpha\n"
            "R100 packages/worldenergydata-beta/src/worldenergydata/beta/api.py -> selector route\n"
            "  scope=modules; targets=tests/contracts tests/unit/beta\n"
            "scope=modules\nxdist=tests/contracts tests/unit/beta\nseq=\n"
            "shards:\n  _always [xdist]: tests/contracts\n  unit-beta [xdist]: tests/unit/beta\n"
        ),
    ),
    (
        "docs/guide.md\n",
        (
            "M docs/guide.md -> ignored\n  scope=skip; targets=tests/contracts\n"
            "scope=skip\nxdist=tests/contracts\nseq=\n"
            "shards:\n  _always [xdist]: tests/contracts\n"
        ),
    ),
]


@pytest.mark.parametrize("diff,expected", GOLDENS)
def test_golden_diffs(tree, diff, expected):
    """Expected output is literal: no expected value is calculated by the selector."""
    script = load()
    assert (
        script.render(script.explain(script.parse_lines(diff), tree, mode="full"))
        == "mode=full\n" + expected
    )


@pytest.fixture
def git(tree):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def git(*args):
        return subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args],
            cwd=tree,
            env=env,
            check=True,
            capture_output=True,
        ).stdout

    git("init", "--template=")
    git("add", ".")
    git("commit", "-m", "base")
    return git


def test_pr_rename_selects_both_modules(tree, git):
    git("mv", "tests/unit/alpha/test_a.py", "tests/unit/beta/test_moved.py")
    git("commit", "-m", "move")
    script = load()
    for changes in (
        script.git_changes(tree, "HEAD^", "HEAD"),
        script.parse_lines(
            "R100\ttests/unit/alpha/test_a.py\ttests/unit/beta/test_moved.py"
        ),
    ):
        result = script.explain(changes, tree)
        assert [row["name"] for row in result["matrix"]["include"]] == [
            "_always",
            "unit-alpha",
            "unit-beta",
        ]


def test_git_quoted_name_status_routes_module(tree):
    script = load()
    changes = script.parse_lines('M\t"tests/unit/beta/test_qu\\303\\251bec.py"\n')
    result = script.explain(changes, tree)
    assert result["paths"][0]["path"] == "tests/unit/beta/test_québec.py"
    assert result["selection"]["scope"] == "modules"
    assert "tests/unit/beta" in result["selection"]["xdist"]


def test_git_quoted_gate_input_routes_module(tree, capsys, monkeypatch):
    paths = tree / "changed.txt"
    paths.write_text('"tests/unit/beta/test_qu\\303\\251bec.py"\n', encoding="utf-8")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    selector = load()._selector()
    selector.main(["--root", str(tree), "--files-from", str(paths), "--emit-matrix"])
    assert "unit-beta" in capsys.readouterr().out


def test_non_utf8_git_path_preserves_mixed_selection(tree, capsys, monkeypatch):
    text = 'tests/unit/alpha/test_a.py\n"data/qu\\351bec.csv"\n'
    paths = tree / "changed.txt"
    paths.write_text(text, encoding="ascii")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    script = load()
    args = ["--root", str(tree), "--files-from", str(paths)]
    assert script._selector().main([*args, "--emit-matrix"]) == 0
    matrix = json.loads(capsys.readouterr().out.split("matrix=")[1])
    assert [row["name"] for row in matrix["include"]] == ["_always", "unit-alpha"]

    changes = script.parse_lines(text)
    path = changes[1]["paths"][0]
    assert path.encode("utf-8", "surrogateescape") == b"data/qu\xe9bec.csv"
    assert script.explain(changes, tree)["matrix"]["include"] == matrix["include"]
    assert script.main(args) == 0
    assert r'"data/qu\udce9bec.csv"' in capsys.readouterr().out


@pytest.mark.parametrize("source", ["stdin", "file"])
@pytest.mark.parametrize("reader", ["select_test_targets", "explain_selection"])
def test_mixed_git_quoted_paths(tree, reader, source):
    """With core.quotePath=false Git still escapes the quote in the data path."""
    data = (
        b'tests/unit/alpha/test_a.py\n"data/qu\xe9bec_6\\".csv"\r\n'
        + '"data/6\\" line\u0085next\u2028survey\u2029end.csv"\n'.encode("utf-8")
    )
    path = tree / "changes.txt"
    if source == "file":
        path.write_bytes(data)
    command = [
        sys.executable,
        str(REPO / f"scripts/ci/{reader}.py"),
        "--root",
        str(tree),
        "--files-from",
        str(path) if source == "file" else "-",
    ]
    if reader == "select_test_targets":
        command.append("--emit-matrix")
    result = subprocess.run(
        command,
        input=data if source == "stdin" else b"",
        capture_output=True,
        env={
            **os.environ,
            "GITHUB_EVENT_NAME": "pull_request",
            "PYTHONIOENCODING": "utf-8:surrogateescape",
        },
    )
    assert result.returncode == 0, result.stderr
    output = result.stdout.decode("utf-8")
    if reader == "select_test_targets":
        matrix = json.loads(output.split("matrix=")[1])
        assert [s["name"] for s in matrix["include"]] == ["_always", "unit-alpha"]
    else:
        assert r'M "data/qu\udce9bec_6\".csv" -> ignored' in output
        assert 'M data/6" line\u0085next\u2028survey\u2029end.csv -> ignored' in output
        assert "  _always [xdist]: tests/contracts\n" in output
        assert "  unit-alpha [xdist]: tests/unit/alpha\n" in output


@pytest.mark.parametrize(
    "quoted,expected",
    [(rb"qu\303\251bec", "québec"), (rb"\346\265\267", "海")],
)
def test_redirected_explanation_is_utf8(tree, quoted, expected):
    path = tree / "changes.txt"
    path.write_bytes(b'"tests/unit/beta/test_' + quoted + b'.py"\n')
    result = subprocess.run(
        [
            sys.executable,
            str(REPO / "scripts/ci/explain_selection.py"),
            "--root",
            str(tree),
            "--files-from",
            str(path),
        ],
        capture_output=True,
        env={**os.environ, "PYTHONUTF8": "0", "PYTHONIOENCODING": "cp1252"},
    )
    assert result.returncode == 0, result.stderr
    assert f"M tests/unit/beta/test_{expected}.py".encode("utf-8") in result.stdout
    assert b"unit-beta [xdist]: tests/unit/beta" in result.stdout


def test_redirected_flat_targets_are_utf8(tree):
    catalog = "tests/modules/field_development/test_catalog_海.py"
    integration = "tests/integration/modules/Québec"
    (tree / catalog).parent.mkdir(parents=True)
    (tree / catalog).touch()
    (tree / integration).mkdir(parents=True)
    changes = tree / "changed.txt"
    changes.write_bytes(
        b'"tests/modules/field_development/test_catalog_\\346\\265\\267.py"\n'
        b'"tests/integration/modules/Qu\\303\\251bec/test_a.py"\n'
    )
    output = tree / "targets.txt"
    with output.open("wb") as stdout:
        result = subprocess.run(
            [
                sys.executable,
                str(REPO / "scripts/ci/select_test_targets.py"),
                "--root",
                str(tree),
                "--files-from",
                str(changes),
            ],
            stdout=stdout,
            stderr=subprocess.PIPE,
            env={**os.environ, "PYTHONUTF8": "0", "PYTHONIOENCODING": "cp1252"},
        )
    assert result.returncode == 0, result.stderr
    expected = (
        "scope=modules\n"
        f"xdist_targets=tests/contracts {catalog}\n"
        f"seq_targets={integration}\n"
    )
    assert output.read_bytes() == expected.encode("utf-8")


@pytest.mark.parametrize(
    "record,target,mode",
    [
        (
            r'"tests/modules/field_development/test_catalog_\346\265\267.py"',
            "tests/modules/field_development/test_catalog_海.py",
            "xdist",
        ),
        (
            r'"tests/integration/modules/Qu\303\251bec/test_a.py"',
            "tests/integration/modules/Québec",
            "seq",
        ),
        (
            r'"tests/integration/modules/Qu\303\251bec Nord/test_a.py"',
            "tests/integration/modules",
            "seq",
        ),
    ],
)
def test_pr_shards_pass_workflow_validator(
    tree, monkeypatch, capsys, record, target, mode
):
    selector = load()._selector()
    changed = tree / "changed.txt"
    changed.write_text(record + "\n", encoding="ascii")
    path = tree / selector.decode_git_path(record)
    path.parent.mkdir(parents=True)
    path.touch()
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    selector.main(["--root", str(tree), "--files-from", str(changed), "--emit-matrix"])
    output = capsys.readouterr().out

    # Exercise the hosted contract, including advisory failures reporting size zero.
    workflow = (REPO / ".github/workflows/domain-matrix.yml").read_text(
        encoding="utf-8"
    )
    validator = workflow.split(
        "validate_selector_output.py\" <<'DOMAIN_MATRIX_SCRIPT'\n", 1
    )[1]
    validator = textwrap.dedent(validator.split("DOMAIN_MATRIX_SCRIPT", 1)[0])
    results = tree / "output"
    results.write_text(output, encoding="utf-8")
    subprocess.run(
        [
            sys.executable,
            "-c",
            validator,
            str(results),
            "--github-output",
            str(results),
            "--advisory",
        ],
        check=True,
    )
    assert results.read_text(encoding="utf-8").splitlines()[-1] == "matrix-size=2"
    always, selected = json.loads(output.split("matrix=")[1])["include"]
    assert always["name"] == "_always"
    assert (selected["targets"], selected["mode"]) == (target, mode)


def test_matrix_reserves_valid_names_before_replacing_collisions(tree):
    # The unit directory and a top-level suite both produce "unit-alpha".
    for directory in ("unit-alpha", "shard-1", "海"):
        suite = tree / "tests" / directory
        suite.mkdir()
        (suite / "test_a.py").touch()
    matrix = load()._selector().to_matrix(["pyproject.toml"], tree)
    names = {s["targets"]: s["name"] for s in matrix["include"]}
    assert names["tests/unit/alpha"] == "unit-alpha"
    assert names["tests/shard-1"] == "shard-1"
    assert names["tests/unit-alpha"] == "shard-2"
    assert names["tests/海"] == "shard-3"


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX filenames")
@pytest.mark.parametrize("matrix", [False, True], ids=["flat", "matrix"])
def test_runner_collects_quoted_targets(tree, git, monkeypatch, capsys, matrix):
    catalog = "tests/modules/field_development"
    integration = "tests/integration/modules"
    names = (
        f"{catalog}/test_catalog_Québec Nord.py",
        f"{catalog}/test_catalog_qu\nbec.py",
        f"{catalog}/test_catalog_regular.py",
        f"{integration}/a\tb/test_tab.py",
        "tests/unit/north\u2028sea/test_unit.py",
    )
    for name in names:
        path = tree / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("def test_ok(): pass\n", encoding="utf-8")
    changes = tree / "changes.txt"
    changes.write_bytes(
        git("-c", "core.quotePath=true", "ls-files", "--others", "tests")
    )
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    args = ["--root", str(tree), "--files-from", str(changes)]
    load()._selector().main(args + (["--emit-matrix"] if matrix else []))
    output = capsys.readouterr().out
    if not matrix:
        assert output == (
            "scope=modules\n"
            f"xdist_targets=tests/contracts tests/unit {catalog}\n"
            f"seq_targets={integration}\n"
        )
        return

    shards = json.loads(output.split("matrix=")[1])["include"]
    # scripts/test_changed.sh splits each shard before invoking pytest.
    targets = [arg for shard in shards for arg in shard["targets"].split()]
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", *targets],
        cwd=tree,
        env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTEST_ADDOPTS": ""},
        capture_output=True,
    )
    assert run.returncode == 0, run.stderr
    assert f"{len(names)} passed".encode() in run.stdout


def test_target_inputs_require_relative_paths_and_directory(tree):
    from datetime import datetime, timedelta

    import numpy as np

    existing = load()._selector()._existing_unique
    for value in (
        True,
        np.bool_(False),
        np.int32(1),
        np.ma.masked,
        np.nan,
        None,
        np.timedelta64(1, "D"),
        np.datetime64("2026-01-01"),
        timedelta(days=1),
        datetime(2026, 1, 1),
        1j,
        "",
        "tests/../tests",
        "tests//unit",
        "/tests",
        "tests/\0",
    ):
        with pytest.raises((TypeError, ValueError)):
            existing([value], tree)
        with pytest.raises((TypeError, ValueError)):
            existing(value, tree)
        with pytest.raises((TypeError, ValueError)):
            existing([], value)
    with pytest.raises(ValueError):
        existing([], tree / "missing")


def test_git_readers_preserve_unquoted_whitespace(tree):
    import argparse

    name = "\u2028 data/notes.csv \u0085"
    paths = tree / "changes.txt"
    paths.write_bytes(f"{name}\r\n".encode("utf-8"))
    script = load()
    args = argparse.Namespace(files_from=str(paths))
    assert script._selector()._read_changed(args) == [name]
    assert script.parse_lines(f"M\t{name}\r\n") == [{"status": "M", "paths": [name]}]


def test_change_readers_require_text_and_a_boolean_json_flag():
    import argparse
    from datetime import datetime, timedelta

    import numpy as np

    script = load()
    selector = script._selector()
    for value in (
        True,
        np.bool_(True),
        np.int32(1),
        np.ma.masked,
        np.nan,
        None,
        np.timedelta64(1, "D"),
        np.datetime64("2026-01-01"),
        timedelta(days=1),
        datetime(2026, 1, 1),
        1j,
    ):
        with pytest.raises(TypeError):
            script.parse_lines(value)
        if not isinstance(value, bool):
            with pytest.raises(TypeError):
                script.parse_lines("[]", json_input=value)
        with pytest.raises(TypeError):
            selector._read_changed(argparse.Namespace(files_from=None, files=[value]))
        with pytest.raises(TypeError):
            script.main(["--files-from", value])
        if value is not None:
            with pytest.raises(TypeError):
                selector._read_changed(argparse.Namespace(files_from=value))


@pytest.mark.skipif(os.name != "posix", reason="requires byte filenames")
@pytest.mark.parametrize(
    "path,target",
    [
        (
            b"tests/modules/field_development/test_catalog_qu\xe9bec.py",
            r"tests/modules/field_development/test_catalog_qu\udce9bec.py",
        ),
        (
            b"tests/unit/qu\xe9bec/test_a.py",
            r"tests/unit/qu\udce9bec",
        ),
    ],
)
def test_non_utf8_selected_target_renders_as_utf8(tree, path, target):
    file = tree / os.fsdecode(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.touch()
    script = load()
    quoted = '"' + path.replace(b"\xe9", b"\\351").decode("ascii") + '"'
    result = script.explain(script.parse_lines(quoted), tree)

    rendered = script.render(result)
    rendered.encode("utf-8")
    assert f"targets=tests/contracts {target}\n" in rendered
    assert f"xdist=tests/contracts {target}\n" in rendered
    assert f"  shard-1 [xdist]: {target}\n" in rendered


def test_render_requires_explanation_dict():
    import numpy as np

    script = load()
    for value in (
        np.int32(1),
        True,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        None,
        np.timedelta64(1, "D"),
        np.datetime64("2026-01-01"),
        1j,
        "invalid",
    ):
        with pytest.raises(TypeError):
            script.render(value)


@pytest.mark.skipif(os.name != "posix", reason="requires byte filenames")
def test_non_utf8_git_refs_match_quoted_diff(tree, git):
    path = b"tests/unit/beta/test_qu\xe9bec.py"
    (tree / os.fsdecode(path)).touch()
    git("add", ".")
    git("commit", "-m", "add byte filename")
    script = load()
    quoted = git("-c", "core.quotePath=true", "diff", "--name-status", "HEAD^", "HEAD")
    changes = script.git_changes(tree, "HEAD^", "HEAD")
    assert changes == script.parse_lines(quoted.decode("ascii"))
    assert changes[0]["paths"][0].encode("utf-8", "surrogateescape") == path


@pytest.mark.parametrize("path", ["", '""', '"bad', r'"bad\q"', r'"a\400"', r'"\000"'])
def test_invalid_git_path_is_rejected(path):
    with pytest.raises(ValueError):
        load()._selector().decode_git_path(path)


@pytest.mark.parametrize("field", ["root", "base", "head"])
def test_git_changes_rejects_missing_arguments(tree, field):
    args = {"root": tree, "base": "HEAD", "head": "HEAD"}
    args[field] = None if field == "root" else ""
    with pytest.raises((ValueError, TypeError)):
        load().git_changes(**args)


def test_git_no_renames_protocol(tree, monkeypatch):
    """Git -z output places status and paths in separate tokens; a move yields D and A."""
    from types import SimpleNamespace

    script = load()
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(stdout="D\0old name.py\0A\0new name.py\0D\0gone.py\0")

    monkeypatch.setattr(script.subprocess, "run", run)
    assert script.git_changes(tree, "base", "head") == [
        {"status": "D", "paths": ["old name.py"]},
        {"status": "A", "paths": ["new name.py"]},
        {"status": "D", "paths": ["gone.py"]},
    ]
    assert calls[0][0] == [
        "git",
        "diff",
        "--name-status",
        "-z",
        "--no-renames",
        "--end-of-options",
        "base...head",
        "--",
    ]
    assert calls[0][1]["cwd"] == tree


def test_files_cli_and_missing_refs(tree, capsys):
    """Read-only file input exits successfully and argparse rejects incomplete ref pairs."""
    script = load()
    changes = tree / "changes.txt"
    changes.write_text("docs/guide.md\n", encoding="utf-8", newline="\n")
    assert (
        script.main(
            ["--root", str(tree), "--files-from", str(changes), "--mode", "full"]
        )
        == 0
    )
    assert capsys.readouterr().out == "mode=full\n" + GOLDENS[-1][1]
    with pytest.raises(SystemExit):
        script.main(["--root", str(tree), "--base", "base"])


def test_json_input_preserves_unusual_filenames(tree):
    """A JSON change list can represent tabs and newlines without ambiguous line splitting."""
    script = load()
    changes = [{"status": "M", "paths": ["docs/a\tb\nc.md"]}]
    assert script.parse_lines(json.dumps(changes), json_input=True) == changes
    rendered = script.render(script.explain(changes, tree, mode="full"))
    assert '"docs/a\\tb\\nc.md" -> ignored' in rendered


def test_mixed_core_and_module_show_individual_and_combined_rules(tree):
    """A module still explains its local route, while a sibling core edit dominates scope."""
    script = load()
    result = script.explain(
        script.parse_lines(
            "src/worldenergydata/engine.py\nsrc/worldenergydata/alpha/api.py"
        ),
        tree,
        mode="full",
    )
    assert [r["rule"] for r in result["paths"]] == ["core", "selector route"]
    assert result["selection"]["scope"] == "full"


def test_workflow_and_integration_rules(tree):
    """Registry is an always-on contract; integration is a sequential module route."""
    script = load()
    changes = script.parse_lines(
        "docs/registry/api.md\ntests/integration/modules/alpha/test_api.py"
    )
    assert [r["rule"] for r in script.explain(changes, tree, mode="full")["paths"]] == [
        "selector route",
        "selector route",
    ]


@pytest.mark.parametrize(
    "text,json_input",
    [
        ("R100\tonly-one-path", False),
        ("D\t", False),
        ("[]garbage", True),
        ('[{"status":"M","paths":[]}]', True),
    ],
)
def test_malformed_input_is_rejected(tree, text, json_input):
    """Malformed changes are rejected instead of silently explaining another diff."""
    with pytest.raises(ValueError):
        load().parse_lines(text, json_input=json_input)


def test_bracket_prefixed_name_is_not_json(tree):
    """A name-only path beginning with a bracket remains a literal path."""
    assert load().parse_lines("[draft]/notes.md\n") == [
        {"status": "M", "paths": ["[draft]/notes.md"]}
    ]


def test_json_cli_requires_explicit_flag(tree, capsys):
    """The flag selects JSON; the same unflagged content remains a literal path."""
    script = load()
    path = tree / "changes.txt"
    path.write_text(
        '[{"status":"D","paths":["docs/guide.md"]}]', encoding="utf-8", newline="\n"
    )
    assert (
        script.main(
            ["--root", str(tree), "--files-from", str(path), "--json", "--mode", "full"]
        )
        == 0
    )
    assert "D docs/guide.md -> ignored" in capsys.readouterr().out
    assert (
        script.main(["--root", str(tree), "--files-from", str(path), "--mode", "full"])
        == 0
    )
    assert 'M [{"status"' in capsys.readouterr().out
    with pytest.raises(SystemExit) as error:
        script.main(["--root", str(tree), "--json"])
    assert error.value.code == 2


@pytest.fixture
def fast_selector():
    """Hand-enumerated public API fixture; PR behavior runs even on older trees."""
    from types import SimpleNamespace

    routes = {
        "scripts/ci/check.py": ("full", "tests/ci", "ci"),
        "src/worldenergydata/engine.py": ("full", None, None),
        "tests/repo_structure/test_layout.py": (
            "modules",
            "tests/repo_structure",
            "repo_structure",
        ),
        "tests/modules/field_development/test_catalog_evidence.py": (
            "modules",
            "tests/modules/field_development/test_catalog_evidence.py",
            "modules-field_development-test_catalog_evidence.py",
        ),
    }

    def select(changed, root):
        return {"scope": routes[changed[0]][0], "xdist": [], "seq": []}

    def select_fast(changed, root):
        target = routes[changed[0]][1]
        return {
            "scope": "modules",
            "xdist": ["tests/contracts"] + ([target] if target else []),
            "seq": [],
        }

    def to_matrix(changed, root, *, fast=False):
        assert fast is True
        _, target, name = routes[changed[0]]
        shards = [{"name": "_always", "mode": "xdist", "targets": "tests/contracts"}]
        if target:
            shards.append({"name": name, "mode": "xdist", "targets": target})
        return {"include": shards}

    return SimpleNamespace(select=select, select_fast=select_fast, to_matrix=to_matrix)


@pytest.mark.parametrize(
    "path,expected",
    [
        (
            "scripts/ci/check.py",
            (
                "mode=pr\nM scripts/ci/check.py -> core (fast gate)\n"
                "  scope=modules; targets=tests/contracts tests/ci\n"
                "scope=modules\nxdist=tests/contracts tests/ci\nseq=\nshards:\n"
                "  _always [xdist]: tests/contracts\n  ci [xdist]: tests/ci\n"
            ),
        ),
        (
            "src/worldenergydata/engine.py",
            (
                "mode=pr\nM src/worldenergydata/engine.py -> core (fast gate)\n"
                "  scope=modules; targets=tests/contracts\n"
                "scope=modules\nxdist=tests/contracts\nseq=\nshards:\n"
                "  _always [xdist]: tests/contracts\n"
            ),
        ),
        (
            "tests/repo_structure/test_layout.py",
            (
                "mode=pr\nM tests/repo_structure/test_layout.py -> selector route\n"
                "  scope=modules; targets=tests/contracts tests/repo_structure\n"
                "scope=modules\nxdist=tests/contracts tests/repo_structure\nseq=\nshards:\n"
                "  _always [xdist]: tests/contracts\n  repo_structure [xdist]: tests/repo_structure\n"
            ),
        ),
        (
            "tests/modules/field_development/test_catalog_evidence.py",
            (
                "mode=pr\nM tests/modules/field_development/test_catalog_evidence.py -> selector route\n"
                "  scope=modules; targets=tests/contracts tests/modules/field_development/test_catalog_evidence.py\n"
                "scope=modules\nxdist=tests/contracts tests/modules/field_development/test_catalog_evidence.py\nseq=\nshards:\n"
                "  _always [xdist]: tests/contracts\n"
                "  modules-field_development-test_catalog_evidence.py [xdist]: tests/modules/field_development/test_catalog_evidence.py\n"
            ),
        ),
    ],
)
def test_pr_goldens(tree, path, expected, fast_selector, monkeypatch):
    """All four fast-mode explanations execute, regardless of selector revision."""
    script = load()
    if not callable(getattr(script._selector(), "select_fast", None)):
        monkeypatch.setattr(script, "_selector", lambda: fast_selector)
    for name in (
        "tests/ci/test_check.py",
        "tests/repo_structure/test_layout.py",
        "tests/modules/field_development/test_catalog_evidence.py",
    ):
        file = tree / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("", encoding="utf-8", newline="\n")
    changes = [{"status": "M", "paths": [path]}]
    assert script.render(script.explain(changes, tree)) == expected


def test_unsupported_fast_api_fails_closed(tree, monkeypatch):
    """An old selector cannot silently stand in for PR fast selection."""
    script = load()
    selector = script._selector()
    monkeypatch.delattr(selector, "select_fast", raising=False)
    monkeypatch.setattr(script, "_selector", lambda: selector)
    with pytest.raises(ValueError, match="PR mode requires.*fast"):
        script.explain([{"status": "M", "paths": ["docs/guide.md"]}], tree)


def test_unsupported_fast_matrix_fails_closed(tree, monkeypatch):
    """Both fast APIs must be available before reporting PR selection."""
    script = load()
    selector = script._selector()
    monkeypatch.setattr(selector, "select_fast", selector.select, raising=False)
    monkeypatch.setattr(selector, "to_matrix", lambda changed, root: {})
    monkeypatch.setattr(script, "_selector", lambda: selector)
    with pytest.raises(ValueError, match="PR mode requires.*fast"):
        script.explain([{"status": "M", "paths": ["docs/guide.md"]}], tree)


def test_malformed_cli_input_reports_usage_error(tree, capsys):
    """Bad line input exits through argparse rather than leaking a traceback."""
    path = tree / "changes.txt"
    path.write_text("R100\tonly-one-path\n", encoding="utf-8", newline="\n")
    with pytest.raises(SystemExit) as error:
        load().main(["--root", str(tree), "--files-from", str(path), "--mode", "full"])
    assert error.value.code == 2
    assert "wrong path count" in capsys.readouterr().err


def test_unavailable_input_reports_usage_error(tree, capsys):
    """Missing files exit through argparse without exposing a traceback."""
    with pytest.raises(SystemExit) as error:
        load().main(["--files-from", str(tree / "absent.txt"), "--mode", "full"])
    assert error.value.code == 2
    assert "input or Git executable unavailable" in capsys.readouterr().err


def test_git_failure_retains_its_reason(tree, capsys, monkeypatch):
    """A failed ref query retains Git's captured diagnostic."""
    script = load()

    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(
            128, ["git", "diff"], stderr="revision is unavailable"
        )

    monkeypatch.setattr(script.subprocess, "run", fail)
    with pytest.raises(SystemExit) as error:
        script.main(["--root", str(tree), "--base", "absent", "--head", "HEAD"])
    assert error.value.code == 2
    assert "revision is unavailable" in capsys.readouterr().err
