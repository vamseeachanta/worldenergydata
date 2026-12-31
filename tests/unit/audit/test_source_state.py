"""source_state.py classes each source by what is on disk, not by a run's report."""

import importlib.util
import json
import subprocess
from pathlib import Path

import pandas as pd

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "audit" / "source_state.py"


def _module():
    spec = importlib.util.spec_from_file_location("source_state", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    return repo


def _specs():
    return [
        {
            "id": "a",
            "name": "A",
            "loaded": "modules/a/loaded",
            "raw": ["modules/a/raw"],
            "run_18dec": 100,
        },
        {
            "id": "b",
            "name": "B",
            "loaded": "modules/b/loaded",
            "raw": ["modules/b/raw"],
        },
        {"id": "c", "name": "C", "repo": ["data/c.csv"]},
        {"id": "d", "name": "D", "repo": ["data/missing.csv"]},
        {"id": "e", "name": "E", "repo": ["data/c.csv"], "repo_full": True},
    ]


def _fixture(tmp_path):
    data = tmp_path / "data"
    loaded = data / "modules/a/loaded"
    loaded.mkdir(parents=True)
    pd.DataFrame({"x": range(98)}).to_parquet(loaded / "t.parquet")
    (loaded / "manifest.json").write_text(
        json.dumps({"status": "success", "last_success_ts": "2026-12-30T04:00:00Z"})
    )
    # A retained run copy must not be counted twice.
    (loaded / "runs" / "r1").mkdir(parents=True)
    pd.DataFrame({"x": range(98)}).to_parquet(loaded / "runs" / "r1" / "t.parquet")
    # The job's own download copy below loaded/raw is not a second table.
    (loaded / "raw").mkdir()
    pd.DataFrame({"x": range(98)}).to_parquet(loaded / "raw" / "download.parquet")
    (loaded / "raw" / "download.csv").write_text("h\n1\n")
    (data / "modules/a/raw").mkdir(parents=True)
    (data / "modules/a/raw/f.zip").write_bytes(b"zip")
    (data / "modules/b/raw").mkdir(parents=True)
    (data / "modules/b/raw/f.zip").write_bytes(b"zip")
    repo = _repo(tmp_path)
    (repo / "data").mkdir()
    (repo / "data/c.csv").write_text("h\n1\n2\n3\n")
    return data, repo


def test_states_counts_and_change(tmp_path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "SOURCES", _specs())
    data, repo = _fixture(tmp_path)
    state = module.build(data, repo, "2026-12-30")
    rows = {r["id"]: r for r in state["sources"]}
    assert rows["a"]["state"] == "loaded"
    assert rows["a"]["records"] == 98
    assert rows["a"]["date"] == "2026-12-30"
    assert rows["a"]["folder"] == "$WORLDENERGYDATA_DATA_DIR/modules/a/loaded"
    assert rows["a"]["change_vs_18dec_pct"] == -2.0
    assert rows["b"]["state"] == "raw only"
    assert rows["c"]["state"] == "sample" and rows["c"]["records"] == 3
    assert rows["d"]["state"] == "planned"
    assert rows["e"]["state"] == "loaded" and rows["e"]["records"] == 3
    assert state["counts"] == {"loaded": 2, "raw only": 1, "sample": 1, "planned": 1}


def test_failed_refresh_is_not_loaded(tmp_path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "SOURCES", _specs()[:1])
    data, repo = _fixture(tmp_path)
    (data / "modules/a/loaded/manifest.json").write_text(
        json.dumps({"status": "failure"})
    )
    row = module.build(data, repo, "2026-12-30")["sources"][0]
    assert row["state"] == "raw only"


def test_main_writes_json_and_page_without_local_paths(tmp_path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "SOURCES", _specs())
    data, repo = _fixture(tmp_path)
    out_json, out_md = tmp_path / "s.json", tmp_path / "s.md"
    assert (
        module.main(
            [
                "--data-dir",
                str(data),
                "--repo-root",
                str(repo),
                "--date",
                "2026-12-30",
                "--json-output",
                str(out_json),
                "--md-output",
                str(out_md),
            ]
        )
        == 0
    )
    text = out_json.read_text() + out_md.read_text()
    assert str(tmp_path) not in text
    assert json.loads(out_json.read_text())["counts"]["loaded"] == 2
    assert "| A | loaded | 98 | 2026-12-30 |" in out_md.read_text()


def test_refresh_with_only_empty_tables_is_not_loaded(tmp_path, monkeypatch):
    """Review round 3, point 4: a 0-row table is not the full table."""
    module = _module()
    monkeypatch.setattr(module, "SOURCES", _specs()[:1])
    data, repo = _fixture(tmp_path)
    pd.DataFrame({"x": pd.Series([], dtype="int64")}).to_parquet(
        data / "modules/a/loaded/t.parquet"
    )
    row = module.build(data, repo, "2026-12-30")["sources"][0]
    assert row["state"] == "raw only"
    assert "change_vs_18dec_pct" not in row


def test_git_date_is_the_utc_date(tmp_path):
    """Review round 3, point 5: 23:52 at -06:00 on 30 Dec is 31 Dec in UTC."""
    module = _module()
    repo = _repo(tmp_path)
    (repo / "f.csv").write_text("h\n1\n")
    env = {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_AUTHOR_DATE": "2026-12-30T23:52:34-06:00",
        "GIT_COMMITTER_DATE": "2026-12-30T23:52:34-06:00",
        "PATH": __import__("os").environ["PATH"],
    }
    subprocess.run(["git", "-C", str(repo), "add", "f.csv"], check=True, env=env)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "commit.gpgsign=false", "commit", "-qm", "x"],
        check=True,
        env=env,
    )
    assert module.git_date(repo, ["f.csv"]) == "2026-12-31"
    assert module.git_date(repo, ["nosuch.csv"]) is None
