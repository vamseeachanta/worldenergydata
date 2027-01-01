"""Unit tests for the BSEE full-refresh orchestrator script."""

import io
import json
import pickle
import sys
import zipfile
from pathlib import Path
from unittest.mock import Mock

import pandas as pd
import pytest

from scripts.refresh_bsee_all import (
    BSEERefreshOrchestrator,
    RefreshResult,
    is_lfs_stub,
)
from worldenergydata.bsee.data.refresh.url_registry import (
    DatasetSpec,
    get_all_specs,
    get_specs_for_dir,
)


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    def unexpected_request(*args, **kwargs):
        pytest.fail("offline refresh test attempted a network request")

    monkeypatch.setattr("requests.sessions.Session.request", unexpected_request)


# -- helpers -----------------------------------------------------------------


def _make_lfs_stub(path: Path) -> None:
    """Write a realistic Git LFS pointer stub to *path*."""
    path.write_bytes(
        b"version https://git-lfs.github.com/spec/v1\n"
        b"oid sha256:abc123def456\n"
        b"size 12345\n"
    )


def _make_real_bin(path: Path, data: dict | None = None) -> bytes:
    """Pickle *data* (default ``{"test": 1}``) into *path* and return raw bytes."""
    payload = pickle.dumps(data or {"test": 1})
    path.write_bytes(payload)
    return payload


def _make_csv_zip(csv_name: str, csv_content: str) -> bytes:
    """Return in-memory ZIP bytes containing one CSV file."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(csv_name, csv_content)
    return buf.getvalue()


def _make_project_tree(tmp_path: Path, bin_dir_name: str) -> Path:
    """Create the expected ``data/modules/bsee/bin/<bin_dir_name>`` tree
    under *tmp_path* (acting as project root) and return the bin_dir path."""
    bin_dir = tmp_path / "data" / "modules" / "bsee" / "bin" / bin_dir_name
    bin_dir.mkdir(parents=True, exist_ok=True)
    return bin_dir


# -- LFS stub detection ------------------------------------------------------


class TestIsLfsStub:
    def test_is_lfs_stub_true(self, tmp_path: Path):
        stub = tmp_path / "stub.bin"
        _make_lfs_stub(stub)
        assert is_lfs_stub(stub) is True

    def test_is_lfs_stub_false(self, tmp_path: Path):
        real = tmp_path / "real.bin"
        _make_real_bin(real)
        assert is_lfs_stub(real) is False

    def test_is_lfs_stub_missing_file(self, tmp_path: Path):
        missing = tmp_path / "no_such_file.bin"
        assert is_lfs_stub(missing) is False


# -- ZIP-to-bin processing ---------------------------------------------------


class TestProcessZipToBins:
    def test_process_zip_to_bins(self, tmp_path: Path):
        csv_text = "col1,col2\n1,2\n3,4\n"
        zip_bytes = _make_csv_zip("test_data.txt", csv_text)

        bin_dir = _make_project_tree(tmp_path, "target_bins")
        stub_bin = bin_dir / "test_data.bin"
        _make_lfs_stub(stub_bin)

        spec = DatasetSpec(
            bin_dir="target_bins",
            zip_url="https://example.com/fake.zip",
            expected_bins=["test_data.bin"],
        )

        orch = BSEERefreshOrchestrator(project_root=tmp_path)
        result = orch._process_zip_to_bins(zip_bytes, spec)

        assert result.status == "success"
        assert result.bins_written >= 1

        df = pickle.loads(stub_bin.read_bytes())
        assert isinstance(df, pd.DataFrame)
        assert len(df) == 2

    def test_yearly_ogor_keeps_first_record(self, tmp_path):
        spec = get_specs_for_dir("historical_production_yearly")[0]
        target = _make_project_tree(tmp_path, spec.bin_dir) / spec.expected_bins[0]
        row = "G12345,A,199601,31,O,1,0,0,608114001200,08,MC759,1,ABC,MC759,0,S01,,,\n"
        archive = _make_csv_zip(target.stem + ".txt", row)
        result = BSEERefreshOrchestrator(tmp_path)._process_zip_to_bins(archive, spec)
        assert result.status == "success", result.error
        assert pd.read_pickle(target)["API_WELL_NUMBER"].astype(str).tolist() == [
            "608114001200"
        ]

    def test_skip_real_files(self, tmp_path: Path):
        csv_text = "a,b\n10,20\n"
        zip_bytes = _make_csv_zip("keep_me.txt", csv_text)

        bin_dir = _make_project_tree(tmp_path, "keep_dir")
        real_bin = bin_dir / "keep_me.bin"
        original_bytes = _make_real_bin(real_bin, {"keep": True})

        spec = DatasetSpec(
            bin_dir="keep_dir",
            zip_url="https://example.com/fake.zip",
            expected_bins=["keep_me.bin"],
        )

        orch = BSEERefreshOrchestrator(project_root=tmp_path)
        orch._process_zip_to_bins(zip_bytes, spec)

        assert real_bin.read_bytes() == original_bytes


@pytest.fixture
def war_refresh(tmp_path):
    (spec,) = get_specs_for_dir("war")
    return BSEERefreshOrchestrator(tmp_path), spec, _make_project_tree(tmp_path, "war")


def _war_zip(property_text="SN_WAR,WELL_ACTIVITY_CD\n000123,DRL\n000124,PND\n"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr(
            "nested/main/mv_war_main.txt",
            "SN_WAR,API_WELL_NUMBER,WAR_START_DT,WAR_END_DT\n"
            "000123,123456789012,2005-01-01,2005-01-07\n"
            "000124,123456789012,2005-01-08,2005-01-14\n",
        )
        if property_text is not None:
            archive.writestr("nested/property/mv_war_main_prop.csv", property_text)
    return buf.getvalue()


def test_war_nested_members_preserve_join_keys_and_activity(war_refresh, monkeypatch):
    orch, spec, bin_dir = war_refresh
    monkeypatch.setattr(orch, "_download_zip", lambda *_: _war_zip())

    result = orch.refresh_single(spec)

    assert result.status == "success"
    assert result.bins_written == 2
    assert result.rows_total == 4
    main = pd.read_pickle(bin_dir / "mv_war_main.bin")
    prop = pd.read_pickle(bin_dir / "mv_war_main_prop.bin")
    assert main["SN_WAR"].tolist() == ["000123", "000124"]
    assert prop["SN_WAR"].tolist() == ["000123", "000124"]
    joined = main.merge(prop, on="SN_WAR", validate="one_to_one")
    assert joined["WELL_ACTIVITY_CD"].tolist() == ["DRL", "PND"]


def test_borehole_refresh_writes_milestones_to_loader_path(tmp_path, monkeypatch):
    (spec,) = get_specs_for_dir("borehole")
    orch = BSEERefreshOrchestrator(tmp_path)

    def download(url, timeout_s):
        assert url == "https://www.data.bsee.gov/Well/Files/BoreholeRawData.zip"
        return _make_csv_zip(
            "BoreholeRawData/mv_boreholes_all.txt",
            "API_WELL_NUMBER,WELL_SPUD_DATE,TOTAL_DEPTH_DATE,BOREHOLE_STAT_CD\n"
            "123456789012,2005-01-01,2005-01-12,COM\n",
        )

    monkeypatch.setattr(orch, "_download_zip", download)
    assert orch.refresh_single(spec).status == "success"
    table = pd.read_pickle(orch.bin_root / "borehole" / "mv_boreholes_all.bin")
    assert table.iloc[0].tolist() == [
        123456789012,
        "2005-01-01",
        "2005-01-12",
        "COM",
    ]


# Independent consumer contracts: the WAR join and borehole milestone inputs.
REQUIRED_TABLES = [
    (
        "borehole",
        "mv_boreholes_all",
        "API_WELL_NUMBER,WELL_SPUD_DATE,TOTAL_DEPTH_DATE,BOREHOLE_STAT_CD",
        "123456789012,2005-01-01,2005-01-12,COM",
    ),
    (
        "war",
        "mv_war_main",
        "SN_WAR,API_WELL_NUMBER,WAR_START_DT,WAR_END_DT",
        "000123,123456789012,2005-01-01,2005-01-07",
    ),
    ("war", "mv_war_main_prop", "SN_WAR,WELL_ACTIVITY_CD", "000123,DRL"),
]

INVALID_TABLES = []
for directory, stem, header, row in REQUIRED_TABLES:
    INVALID_TABLES.append((directory, stem, header + "\n", "no rows"))
    INVALID_TABLES.append((directory, stem, "Maintenance in progress\n", "no rows"))
    for index, column in enumerate(header.split(",")):
        incomplete_header = header.split(",")
        incomplete_row = row.split(",")
        del incomplete_header[index]
        del incomplete_row[index]
        text = ",".join(incomplete_header) + "\n" + ",".join(incomplete_row) + "\n"
        INVALID_TABLES.append((directory, stem, text, column))


@pytest.mark.parametrize("directory,stem,text,error", INVALID_TABLES)
def test_required_table_rejects_invalid_contents(
    tmp_path, directory, stem, text, error
):
    bin_dir = _make_project_tree(tmp_path, directory)
    target = bin_dir / f"{stem}.bin"
    _make_lfs_stub(target)
    original = target.read_bytes()
    spec = DatasetSpec(directory, "https://example.com/data.zip", [target.name])
    orch = BSEERefreshOrchestrator(tmp_path)

    result = orch._process_zip_to_bins(_make_csv_zip(f"{stem}.txt", text), spec)

    assert result.status == "failed"
    assert target.name in result.error
    assert error in result.error
    assert result.bins_written == 0
    assert result.rows_total == 0
    assert target.read_bytes() == original
    assert not list(bin_dir.glob("*.bak-*"))


@pytest.mark.parametrize("directory,stem,header,row", REQUIRED_TABLES)
def test_required_pipe_table_is_parsed(tmp_path, directory, stem, header, row):
    spec = DatasetSpec(directory, "https://example.com/data.zip", [f"{stem}.bin"])
    orch = BSEERefreshOrchestrator(tmp_path)
    text = header.replace(",", "|") + "\n" + row.replace(",", "|") + "\n"

    result = orch._process_zip_to_bins(_make_csv_zip(f"{stem}.txt", text), spec)

    assert result.status == "success"
    assert result.rows_total == 1
    frame = pd.read_pickle(orch.bin_root / directory / f"{stem}.bin")
    assert frame.columns.tolist() == header.split(",")
    if "SN_WAR" in frame:
        assert frame["SN_WAR"].tolist() == ["000123"]


def test_invalid_refresh_can_retry_without_force(tmp_path, monkeypatch):
    directory, stem, header, row = REQUIRED_TABLES[0]
    (spec,) = get_specs_for_dir(directory)
    orch = BSEERefreshOrchestrator(tmp_path)
    archives = iter(
        _make_csv_zip(f"{stem}.txt", text)
        for text in (header + "\n", header + "\n" + row + "\n")
    )
    monkeypatch.setattr(orch, "_download_zip", lambda *_: next(archives))

    assert orch.refresh_single(spec).status == "failed"
    assert not (orch.bin_root / directory / f"{stem}.bin").exists()
    assert orch.refresh_single(spec).status == "success"


def test_invalid_force_refresh_preserves_old_table(war_refresh):
    orch, spec, bin_dir = war_refresh
    orch.force = True
    target = bin_dir / "mv_war_main_prop.bin"
    original = _make_real_bin(target)

    result = orch._process_zip_to_bins(_war_zip("SN_WAR,WELL_ACTIVITY_CD\n"), spec)

    assert result.status == "failed"
    assert target.read_bytes() == original
    assert not list(bin_dir.glob(f"{target.name}.bak-*"))


def test_force_missing_property_cannot_use_old_output(war_refresh):
    orch, spec, bin_dir = war_refresh
    orch.force = True
    target = bin_dir / "mv_war_main_prop.bin"
    original = _make_real_bin(target)

    result = orch._process_zip_to_bins(_war_zip(property_text=None), spec)

    assert result.status == "failed"
    assert "not rewritten" in result.error
    assert target.name in result.error
    assert result.bins_written == 1
    assert target.read_bytes() == original


@pytest.mark.parametrize("existing", [False, True])
def test_interrupted_pickle_never_replaces_final_output(
    tmp_path, monkeypatch, existing
):
    bin_dir = _make_project_tree(tmp_path, "atomic")
    target = bin_dir / "table.bin"
    original = _make_real_bin(target) if existing else None
    spec = DatasetSpec("atomic", "https://example.com/data.zip", [target.name])
    orch = BSEERefreshOrchestrator(tmp_path, force=True)
    archive = _make_csv_zip("table.txt", "a,b\n1,2\n")
    real_dump = pickle.dump

    def interrupted_dump(frame, stream):
        stream.write(b"partial pickle")
        raise OSError("interrupted write")

    monkeypatch.setattr(pickle, "dump", interrupted_dump)
    with pytest.raises(OSError, match="interrupted write"):
        orch._process_zip_to_bins(archive, spec)

    if existing:
        assert target.read_bytes() == original
    else:
        assert not target.exists()
    assert not list(bin_dir.glob("*.bak-*"))
    monkeypatch.setattr(pickle, "dump", real_dump)
    assert orch._process_zip_to_bins(archive, spec).status == "success"
    assert len(pd.read_pickle(target)) == 1


@pytest.mark.parametrize("existing_property", [False, True], ids=["absent", "stub"])
def test_war_missing_property_reports_partial_failure(
    war_refresh, monkeypatch, existing_property
):
    orch, spec, bin_dir = war_refresh
    prop = bin_dir / "mv_war_main_prop.bin"
    if existing_property:
        _make_lfs_stub(prop)
        original = prop.read_bytes()
    archive = _war_zip(property_text=None)
    monkeypatch.setattr(orch, "_download_zip", lambda *_: archive)

    result = orch.refresh_single(spec)

    assert result.status == "failed"
    assert "mv_war_main_prop.bin" in result.error
    assert result.bins_written == 1
    assert result.rows_total == 2
    assert result.bytes_downloaded == len(archive)
    assert (bin_dir / "mv_war_main.bin").is_file()
    if existing_property:
        assert prop.read_bytes() == original
    else:
        assert not prop.exists()


def test_war_unparseable_property_is_not_success(war_refresh, monkeypatch):
    orch, spec, _ = war_refresh
    monkeypatch.setattr(orch, "_download_zip", lambda *_: _war_zip(property_text=""))

    result = orch.refresh_single(spec)

    assert result.status == "failed"
    assert "mv_war_main_prop.bin" in result.error
    assert result.bins_written == 1


def test_war_refresh_preserves_existing_real_bin(war_refresh, monkeypatch):
    orch, spec, bin_dir = war_refresh
    real = bin_dir / "mv_war_main.bin"
    original = _make_real_bin(real, {"retained": True})
    monkeypatch.setattr(orch, "_download_zip", lambda *_: _war_zip())

    result = orch.refresh_single(spec)

    assert result.status == "success"
    assert result.bins_written == 1
    assert real.read_bytes() == original
    assert len(pd.read_pickle(bin_dir / "mv_war_main_prop.bin")) == 2
    assert list(bin_dir.glob("*.bak-*")) == []


def test_war_existing_property_satisfies_required_output(war_refresh, monkeypatch):
    orch, spec, bin_dir = war_refresh
    prop = bin_dir / "mv_war_main_prop.bin"
    original = _make_real_bin(prop, {"retained": True})
    monkeypatch.setattr(orch, "_download_zip", lambda *_: _war_zip(property_text=None))

    result = orch.refresh_single(spec)

    assert result.status == "success"
    assert result.bins_written == 1
    assert prop.read_bytes() == original


def test_war_force_retains_backups(war_refresh, monkeypatch):
    orch, spec, bin_dir = war_refresh
    orch.force = True
    originals = {name: _make_real_bin(bin_dir / name) for name in spec.expected_bins}
    monkeypatch.setattr(orch, "_download_zip", lambda *_: _war_zip())

    result = orch.refresh_single(spec)

    assert result.status == "success"
    assert result.bins_written == 2
    for name, original in originals.items():
        assert (bin_dir / f"{name}.bak-{orch.run_tag}").read_bytes() == original
        assert len(pd.read_pickle(bin_dir / name)) == 2


def test_missing_output_check_applies_to_other_specs(war_refresh):
    orch, _, _ = war_refresh
    spec = DatasetSpec("synthetic", "https://example.com/data.zip", ["required.bin"])

    result = orch._process_zip_to_bins(_make_csv_zip("other.csv", "a,b\n1,2\n"), spec)

    assert result.status == "failed"
    assert "required.bin" in result.error
    assert result.bins_written == 1


# -- dry-run mode ------------------------------------------------------------


class TestDryRun:
    def test_dry_run_no_files_written(self, tmp_path: Path):
        bin_dir = _make_project_tree(tmp_path, "dry_bins")
        stub = bin_dir / "some.bin"
        _make_lfs_stub(stub)
        original = stub.read_bytes()

        spec = DatasetSpec(
            bin_dir="dry_bins",
            zip_url="https://example.com/fake.zip",
            expected_bins=["some.bin"],
        )

        orch = BSEERefreshOrchestrator(project_root=tmp_path, dry_run=True)
        result = orch.refresh_single(spec)

        assert result.status == "skipped"
        assert stub.read_bytes() == original


# -- RefreshResult summary ----------------------------------------------------


class TestRefreshResultSummary:
    def test_refresh_result_summary(self):
        results = [
            RefreshResult(bin_dir="a", status="success", bins_written=3),
            RefreshResult(bin_dir="b", status="success", bins_written=2),
            RefreshResult(bin_dir="c", status="failed", bins_written=0),
            RefreshResult(bin_dir="d", status="skipped", bins_written=0),
        ]

        success_count = sum(1 for r in results if r.status == "success")
        failed_count = sum(1 for r in results if r.status == "failed")
        total_bins = sum(r.bins_written for r in results)

        assert success_count == 2
        assert failed_count == 1
        assert total_bins == 5


def test_refresh_digest_audits_only_registered_tables_written_this_run(
    tmp_path, monkeypatch
):
    from scripts.bsee.audit_registry_cache import audit

    folder = _make_project_tree(tmp_path, "sample")
    _make_real_bin(folder / "old.bin")
    spec = DatasetSpec("sample", "https://example.com/test.zip", ["new.bin", "old.bin"])
    orch = BSEERefreshOrchestrator(tmp_path)
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as zf:
        for name in ("old", "new", "extra"):
            zf.writestr(f"{name}.csv", "id,value\n1,2\n")
    monkeypatch.setattr(orch, "_download_zip", lambda *_: archive.getvalue())
    output = tmp_path / "digests.json"
    orch.refresh_all([spec], digest_path=output)
    report = audit([spec], orch.bin_root, output)
    assert [(row["path"], row["state"]) for row in report["files"]] == [
        ("sample/new.bin", "MATCH"),
        ("sample/old.bin", "UNVERIFIED"),
    ]
    (folder / "new.bin").write_bytes(b"changed")
    assert audit([spec], orch.bin_root, output)["states"]["MISMATCH"] == 1
    with pytest.raises(FileExistsError):
        orch.refresh_all([spec], digest_path=output)


@pytest.mark.parametrize("mode", ["dry", "failed", "skipped", "changed"])
def test_no_digest_for_incomplete_or_changed_refresh(tmp_path, monkeypatch, mode):
    folder = _make_project_tree(tmp_path, "sample")
    spec = DatasetSpec("sample", "https://example.com/test.zip", ["new.bin"])
    orch = BSEERefreshOrchestrator(tmp_path, dry_run=mode == "dry")
    if mode == "skipped":
        _make_real_bin(folder / "new.bin")
    archive = _make_csv_zip("new.csv", "id,value\n1,2\n")
    monkeypatch.setattr(
        orch, "_download_zip", lambda *_: None if mode == "failed" else archive
    )
    output = tmp_path / "digests.json"
    if mode == "changed":
        original = orch.refresh_single

        def change_after_write(spec):
            result = original(spec)
            (folder / "new.bin").write_bytes(b"changed")
            return result

        monkeypatch.setattr(orch, "refresh_single", change_after_write)
        with pytest.raises(ValueError, match="changed"):
            orch.refresh_all([spec], digest_path=output)
    else:
        orch.refresh_all([spec], digest_path=output)
    assert not output.exists()


def test_refuse_digest_inside_the_cache_before_download(tmp_path):
    orch = BSEERefreshOrchestrator(tmp_path)
    with pytest.raises(ValueError, match="outside the cache"):
        orch.refresh_all([], digest_path=orch.bin_root / "digests.json")


def test_empty_bin_is_refreshed_and_auditable(tmp_path, monkeypatch):
    from scripts.bsee.audit_registry_cache import audit

    folder = _make_project_tree(tmp_path, "sample")
    target = folder / "new.bin"
    target.touch()
    spec = DatasetSpec("sample", "https://example.com/test.zip", ["new.bin"])
    orch = BSEERefreshOrchestrator(tmp_path)
    archive = _make_csv_zip("new.csv", "id,value\n1,2\n")
    monkeypatch.setattr(orch, "_download_zip", lambda *_: archive)
    output = tmp_path / "digests.json"
    (result,) = orch.refresh_all([spec], digest_path=output)
    assert result.status == "success"
    assert result.bins_written == 1
    assert pd.read_pickle(target).to_dict("records") == [{"id": 1, "value": 2}]
    assert audit([spec], orch.bin_root, output)["states"]["MATCH"] == 1


def test_empty_required_bin_cannot_cover_for_missing_zip_member(war_refresh):
    orch, spec, folder = war_refresh
    (folder / "mv_war_main_prop.bin").touch()
    result = orch._process_zip_to_bins(_war_zip(property_text=None), spec)
    assert result.status == "failed"
    assert "mv_war_main_prop.bin" in result.error


def test_directory_at_bin_path_is_reported_and_preserved(war_refresh, monkeypatch):
    orch, spec, folder = war_refresh
    target = folder / "mv_war_main_prop.bin"
    target.mkdir()
    _make_real_bin(folder / "mv_war_main.bin")
    monkeypatch.setattr(orch, "_download_zip", lambda *_: _war_zip())
    result = orch.refresh_single(spec)
    assert result.status == "failed"
    assert target.name in result.error
    assert target.is_dir()


@pytest.mark.parametrize(
    "make_bad", [Path.mkdir, Path.touch], ids=["directory", "empty"]
)
def test_dry_run_counts_non_cache_bin_beside_valid_bin(war_refresh, caplog, make_bad):
    # Two expected war bins: one valid pickle, one directory or 0-byte file.
    # Only the bad one needs a download, so the plan count is 1 (base: 0).
    orch, spec, folder = war_refresh
    _make_real_bin(folder / "mv_war_main.bin")
    make_bad(folder / "mv_war_main_prop.bin")
    orch.dry_run = True
    with caplog.at_level("INFO", logger="bsee-refresh"):
        result = orch.refresh_single(spec)
    assert result.status == "skipped"
    assert "→ 1 missing, empty or stub bins" in caplog.text


@pytest.fixture
def refresh_cli(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3] / "scripts"))
    import refresh_bsee_all

    monkeypatch.setattr(refresh_bsee_all, "_find_project_root", lambda: tmp_path)

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["refresh_bsee_all.py", *map(str, args)])
        refresh_bsee_all.main()

    return run


def test_cli_refresh_then_verify_without_download_or_unpickling(
    refresh_cli, tmp_path, monkeypatch, capsys
):
    response = Mock()
    response.iter_content.return_value = [_war_zip()]
    request = Mock(return_value=response)
    monkeypatch.setattr("requests.sessions.Session.request", request)
    baseline = tmp_path / "war.json"
    refresh_cli("--dir", "war", "--write-digests", baseline)
    request.assert_called_once()
    capsys.readouterr()

    def forbidden(*args, **kwargs):
        pytest.fail("verification must only read bytes")

    monkeypatch.setattr("requests.Session", forbidden)
    monkeypatch.setattr(pickle, "load", forbidden)
    monkeypatch.setattr(pickle, "loads", forbidden)
    refresh_cli("--dir", "war", "--verify", baseline)
    report = json.loads(capsys.readouterr().out)
    assert report["all_files_match"]
    assert report["states"]["MATCH"] == 2

    folder = tmp_path / BSEERefreshOrchestrator.BIN_ROOT / "war"
    (folder / "mv_war_main.bin").write_bytes(b"changed")
    (folder / "mv_war_main_prop.bin").unlink()
    with pytest.raises(SystemExit) as exc:
        refresh_cli("--dir", "war", "--verify", baseline)
    assert exc.value.code == 1
    report = json.loads(capsys.readouterr().out)
    assert {item["path"]: item["state"] for item in report["files"]} == {
        "war/mv_war_main.bin": "MISMATCH",
        "war/mv_war_main_prop.bin": "MISSING",
    }
    assert (folder / "mv_war_main.bin").read_bytes() == b"changed"
    assert not (folder / "mv_war_main_prop.bin").exists()


@pytest.mark.parametrize(
    "options", [("--force",), ("--dry-run",), ("--write-digests", "new.json")]
)
def test_cli_verify_rejects_refresh_flags(refresh_cli, options, capsys):
    with pytest.raises(SystemExit) as exc:
        refresh_cli("--verify", "baseline.json", *options)
    assert exc.value.code == 2
    assert "--verify cannot be combined" in capsys.readouterr().err


def test_cli_verify_rejects_an_unknown_directory(refresh_cli, capsys):
    with pytest.raises(SystemExit) as exc:
        refresh_cli("--dir", "unknown", "--verify", "baseline.json")
    assert exc.value.code == 2
    assert "No specs found for directory 'unknown'" in capsys.readouterr().err


def test_cli_preview_counts_only_archives_needed_for_registered_bins(
    refresh_cli, tmp_path, caplog, capsys
):
    (master,) = get_specs_for_dir("fieldreserves_master")
    folder = _make_project_tree(tmp_path, master.bin_dir)
    _make_real_bin(folder / master.expected_bins[0])
    war = _make_project_tree(tmp_path, "war")
    _make_real_bin(war / "mv_war_main.bin")
    _make_lfs_stub(war / "mv_war_main_prop.bin")

    with caplog.at_level("INFO", logger="bsee-refresh"):
        refresh_cli("--dry-run")

    specs = get_all_specs()
    expected = sum(len(spec.expected_bins) for spec in specs)
    planned = [line for line in caplog.messages if "would download" in line]
    assert len(planned) == len(specs) - 1
    assert all(master.zip_url not in line for line in planned)
    assert any("mv_war_main_prop.bin" in line for line in planned)
    output = capsys.readouterr().out
    assert f"Planned downloads: {len(specs) - 1}/{len(specs)}" in output
    assert f"Registered bins to write: {expected - 2}" in output

    refresh_cli("--dir", master.bin_dir, "--dry-run", "--force")
    output = capsys.readouterr().out
    assert "Planned downloads: 1/1" in output
    assert "Registered bins to write: 1" in output
