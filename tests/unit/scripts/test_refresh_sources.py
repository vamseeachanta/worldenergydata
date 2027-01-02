"""Exercise the whole refresh loop with local HTTP replies and small tables."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests

NOW = datetime(2026, 12, 29, tzinfo=timezone.utc)
PROJECT = Path(__file__).resolve().parents[3]


@pytest.fixture
def command():
    from scripts import refresh_sources

    return refresh_sources


def table(count=100, columns="a,b", value=1):
    return (columns + "\n" + f"{value},2\n" * count).encode()


def project(root, names=("alpha",), *, count=100, interval=7):
    (root / "data").mkdir()
    rows = {
        name: dict(
            record_count=count,
            last_refresh="2026-12-18",
            freshness_status="fresh",
            refresh_interval_days=interval,
        )
        for name in names
    }
    (root / "data/freshness-scorecard.json").write_text(json.dumps({"modules": rows}))


def adapter(stage, fetch):
    (stage / "data.csv").write_bytes(fetch("https://example.org/table"))
    return ["data.csv"]


def replies(monkeypatch, *responses):
    pending = iter(responses)
    calls = []

    def get(url, *, headers, timeout):
        calls.append(headers)
        status, body, extra = next(pending)
        reply = requests.Response()
        reply.status_code = status
        reply._content = body
        reply.headers.update(extra)
        return reply

    monkeypatch.setattr(requests, "get", get)
    return calls


def test_dry_uses_age_and_importers_without_creating_output(command, tmp_path, capsys):
    project(tmp_path, ("alpha", "beta", "gamma"))
    (tmp_path / "src").mkdir()
    (tmp_path / "src/use.py").write_text("from worldenergydata.beta import x\n")
    root = tmp_path / "store"
    assert command.run(tmp_path, root, dry=True, now=NOW) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in lines] == ["beta", "alpha", "gamma"]
    assert not root.exists()


def test_catalogue_covers_timed_sources_and_fixed_references(command):
    card = command.read_scorecard(PROJECT, now=NOW)
    rows = card["modules"]
    timed = {k for k, v in rows.items() if v["refresh_interval_days"] is not None}
    assert timed == set(command.ADAPTERS)
    assert {"bsee", "hse", "sodir", "metocean", "eia_us", "ukcs"} <= timed
    assert {"wind", "oil_price", "cost"} <= timed
    assert all(card["refresh_reasons"][name] for name in timed)
    for name in ("marine_safety", "vessel_fleet", "lng_terminals"):
        assert name not in timed and card["fixed_references"][name]


@pytest.mark.parametrize(
    "header,conditional",
    [("ETag", "If-None-Match"), ("Last-Modified", "If-Modified-Since"), (None, None)],
)
def test_check_unchanged_advances_clock_without_replacing_data(
    command, tmp_path, monkeypatch, header, conditional
):
    project(tmp_path)
    root = tmp_path / "store"
    monkeypatch.setitem(command.ADAPTERS, "alpha", adapter)
    calls = replies(
        monkeypatch,
        (200, table(), {header: "v1"} if header else {}),
        (304, b"", {}) if header else (200, table(), {}),
    )
    assert command.run(tmp_path, root, now=NOW) == 0
    live = root / "modules/alpha/data.csv"
    inode = live.stat().st_ino
    assert command.run(tmp_path, root, now=NOW + timedelta(days=8)) == 0
    assert command.run(tmp_path, root, now=NOW + timedelta(days=9)) == 0
    assert len(calls) == 2
    if conditional:
        assert calls[1][conditional] == "v1"
    assert live.stat().st_ino == inode
    assert [r["status"] for r in log(root)] == ["updated", "unchanged"]


def log(root):
    return [
        json.loads(line) for line in (root / "refresh.jsonl").read_text().splitlines()
    ]


@pytest.mark.parametrize(
    "bad", [table(94), table(columns="b,a"), table(0), b"<html>error</html>"]
)
def test_refusal_preserves_every_file_and_validators_then_retries(
    command, tmp_path, monkeypatch, bad
):
    project(tmp_path)
    root = tmp_path / "store"
    now = NOW + timedelta(days=8)
    monkeypatch.setitem(command.ADAPTERS, "alpha", adapter)
    calls = replies(
        monkeypatch,
        (200, table(), {"ETag": "good"}),
        (200, bad, {"ETag": "bad"}),
        (200, table(95), {}),
    )
    assert command.run(tmp_path, root, now=NOW) == 0
    folder = root / "modules/alpha"
    held = {p.name: p.read_bytes() for p in folder.iterdir()}
    assert command.run(tmp_path, root, now=now) == 1
    assert held == {p.name: p.read_bytes() for p in folder.iterdir()}
    assert command.run(tmp_path, root, now=now) == 0
    assert calls[2]["If-None-Match"] == "good"
    assert (folder / "data.csv").read_bytes() == table(95)
    assert [(r["status"], r["after"]) for r in log(root)] == [
        ("updated", 100),
        ("failed", 100),
        ("updated", 95),
    ]


def test_cold_start_checks_total_and_continues_after_failure(
    command, tmp_path, monkeypatch
):
    project(tmp_path, ("alpha", "beta"))
    root = tmp_path / "store"
    monkeypatch.setitem(command.ADAPTERS, "alpha", adapter)
    monkeypatch.setitem(command.ADAPTERS, "beta", adapter)
    replies(monkeypatch, (200, table(94), {}), (200, table(105), {}))
    assert command.run(tmp_path, root, now=NOW) == 1
    assert not (root / "modules/alpha/data.csv").exists()
    assert [(r["source"], r["before"], r["after"]) for r in log(root)] == [
        ("alpha", 100, 100),
        ("beta", 100, 105),
    ]
    assert log(root)[1]["new_schemas"] == ["data.csv"]


def test_small_table_loss_is_not_hidden_by_large_table_growth(
    command, tmp_path, monkeypatch
):
    project(tmp_path)
    root = tmp_path / "store"
    folder = root / "modules/alpha"
    folder.mkdir(parents=True)
    (folder / "small.csv").write_bytes(table(10))
    (folder / "large.csv").write_bytes(table(90))

    def prepare(stage, fetch):
        (stage / "large.csv").write_bytes(table(150))
        (stage / "small.csv").write_bytes(table(9))
        return ["large.csv", "small.csv"]

    monkeypatch.setitem(command.ADAPTERS, "alpha", prepare)
    assert command.run(tmp_path, root, now=NOW) == 1
    assert (folder / "large.csv").read_bytes() == table(90)
    assert "small.csv" in log(root)[0]["error"]


def test_network_error_cannot_mark_a_source_fresh(command, tmp_path, monkeypatch):
    project(tmp_path)
    root = tmp_path / "store"
    monkeypatch.setitem(command.ADAPTERS, "alpha", adapter)
    replies(monkeypatch, (503, b"", {}))
    assert command.run(tmp_path, root, now=NOW) == 1
    assert "503" in log(root)[0]["error"]
    assert not (root / "modules/alpha/manifest.json").exists()


def test_external_volume_install_and_rollback(command, tmp_path, monkeypatch):
    import errno

    work = tmp_path / "stage"
    work.mkdir()
    live = tmp_path / "held"
    live.write_bytes(b"old")
    candidate = work / "candidate"
    candidate.write_bytes(b"new")

    def cross_device(*args):
        raise OSError(errno.EXDEV, "different mounts")

    monkeypatch.setattr(Path, "replace", cross_device)
    command.publish([(candidate, live)], work)
    assert live.read_bytes() == b"new"
    candidate.write_bytes(b"next")
    with pytest.raises(OSError):
        command.publish(
            [(candidate, live), (work / "absent", tmp_path / "other")], work
        )
    assert live.read_bytes() == b"new"


def test_failed_cross_volume_copy_never_truncates_live_file(
    command, tmp_path, monkeypatch
):
    import errno

    candidate = tmp_path / "candidate"
    candidate.write_bytes(b"new contents")
    live = tmp_path / "table"
    live.write_bytes(b"original")

    def cross_device(*args):
        raise OSError(errno.EXDEV, "different mounts")

    def interrupted_copy(source, target):
        Path(target).write_bytes(b"new")
        raise OSError("disk full")

    monkeypatch.setattr(Path, "replace", cross_device)
    monkeypatch.setattr(command.shutil, "copyfile", interrupted_copy)
    with pytest.raises(OSError, match="disk full"):
        command.install(candidate, live)
    assert live.read_bytes() == b"original"
    assert set(tmp_path.iterdir()) == {candidate, live}


@pytest.mark.parametrize("hard_links", [True, False])
def test_recovery_survives_when_no_more_copies_can_be_made(
    command, tmp_path, monkeypatch, hard_links
):
    import os
    from tempfile import TemporaryDirectory

    first, second, third, manifest = live = [
        tmp_path / name for name in ("a", "b", "c", "manifest.json")
    ]
    install = command.install

    def blocked(*args, **kwargs):
        raise PermissionError("no more storage")

    def locked(source, dest):
        if dest == manifest:
            monkeypatch.setattr(command.shutil, "copy2", blocked)
            monkeypatch.setattr(Path, "rename", blocked)
            raise PermissionError("locked manifest")
        if dest == third and source.read_bytes() == b"old":
            raise ValueError("restore rejected")
        if dest == second and source.read_bytes() == b"old":
            raise PermissionError("locked table")
        install(source, dest)

    if not hard_links:
        monkeypatch.setattr(os, "link", blocked)
    monkeypatch.setattr(command, "install", locked)
    with TemporaryDirectory(dir=tmp_path) as directory:
        work = Path(directory)
        files = []
        for dest in live:
            dest.write_bytes(b"old")
            source = work / dest.name
            source.write_bytes(b"new")
            files.append((source, dest))
        with pytest.raises(OSError, match="locked manifest") as error:
            command.publish(files, work)
    assert first.read_bytes() == manifest.read_bytes() == b"old"
    for dest in (second, third):
        (backup,) = tmp_path.glob(f"{dest.name}.*.recovery")
        assert backup.read_bytes() == b"old"
        assert str(backup) in str(error.value)
    assert len(list(tmp_path.glob("*.recovery"))) == 2


@pytest.mark.parametrize("target", ["digest", "install", "publish", "wind"])
def test_file_arguments_are_checked_before_writing(command, tmp_path, target):
    import numpy as np

    def unexpected(*args):
        pytest.fail("invalid arguments reached the transport")

    work = tmp_path / "stage"
    work.mkdir()
    candidate = work / "table"
    candidate.write_bytes(b"new")
    live = tmp_path / "held"
    live.write_bytes(b"old")
    for bad in (
        True,
        np.bool_(False),
        np.ma.masked,
        np.ma.array(1, mask=True),
        float("nan"),
        None,
        timedelta(days=1),
        np.timedelta64(1, "D"),
        NOW,
        np.datetime64("2026"),
        1j,
        "../bad",
    ):
        if target == "digest":
            with pytest.raises((TypeError, ValueError)):
                command.digest(bad)
        elif target == "install":
            for pair in ((bad, live), (candidate, bad)):
                with pytest.raises((TypeError, ValueError)):
                    command.install(*pair)
        elif target == "publish":
            for files, scratch in (
                (bad, work),
                ([(candidate, live)], bad),
                ([(candidate, live), (bad, live)], work),
                ([(candidate, live), (candidate, bad)], work),
            ):
                with pytest.raises((TypeError, ValueError)):
                    command.publish(files, scratch)
        else:
            for folder, fetch, store in (
                (bad, unexpected, tmp_path),
                (work, bad, tmp_path),
                (work, unexpected, bad),
            ):
                with pytest.raises((TypeError, ValueError)):
                    command.ADAPTERS["wind"](folder, fetch, live=store)
        assert candidate.read_bytes() == b"new"
        assert live.read_bytes() == b"old"
        assert list(work.iterdir()) == [candidate]


def test_refuse_missing_table_in_fresh_checkout(command, tmp_path, monkeypatch):
    project(tmp_path)
    path = tmp_path / "data/freshness-scorecard.json"
    card = json.loads(path.read_text())
    card["column_signatures"] = {
        "alpha": {"data.csv": "previous", "other.csv": "previous"}
    }
    path.write_text(json.dumps(card))
    root = tmp_path / "store"
    monkeypatch.setitem(command.ADAPTERS, "alpha", adapter)
    replies(monkeypatch, (200, table(200), {}))
    assert command.run(tmp_path, root, now=NOW) == 1
    assert "other.csv" in log(root)[0]["error"]


@pytest.mark.slow
def test_ukcs_uses_conditional_transport_for_every_page(command, tmp_path):
    import numpy as np
    import pandas as pd

    offsets = []

    def page(url, params):
        offset = params["resultOffset"]
        offsets.append(offset)
        attrs = dict(FIELDNAME="TEST", PERIODYR="2027", PERIODMNTH=f"0{1 + offset}")
        if offset:
            attrs["AGASPROKSM"] = 0
        return json.dumps(
            {"features": [{"attributes": attrs}], "exceededTransferLimit": offset == 0}
        ).encode()

    (name,) = command.ADAPTERS["ukcs"](tmp_path, page, year=np.int32(2027))
    assert offsets == [0, 1]
    assert command.shape(tmp_path / name)[0] == 2
    frame = pd.read_parquet(tmp_path / name)
    assert frame["oil_bbl"].isna().all()
    assert frame["associated_gas_mcf"].iloc[1] == 0


@pytest.mark.parametrize(
    "change",
    [
        {},
        {"OILPRODMAS": None},
        {"OILPRODMAS": float("nan")},
        {"OILPRODMAS": float("inf")},
        {"OILPRODMAS": True},
        {"OILPRODMAS": "bad"},
        {"GASINJVOL": 10},
        {"OILPRODMAS": 10, "PERIODYR": 2026},
        {"OILPRODMAS": 10, "PERIODYR": 2027.5},
        {"OILPRODMAS": 10, "Year": 2026},
        {"OilProduction (Thousand Tonnes)": True},
        {"OILPRODMAS": 10, "PERIODMNTH": True},
        {"OILPRODMAS": 10, "FIELDNAME": " "},
    ],
)
def test_ukcs_refuses_unusable_or_misdated_replacement(
    command, tmp_path, monkeypatch, change
):
    project(tmp_path, ("ukcs",))
    root = tmp_path / "store"
    jan = datetime(2027, 1, 18, tzinfo=timezone.utc)
    keys = [dict(FIELDNAME=f"F{i}", PERIODYR=2027, PERIODMNTH=1) for i in range(250)]

    def response(attrs):
        body = {"features": [{"attributes": {**key, **attrs}} for key in keys]}
        return 200, json.dumps(body).encode(), {}

    calls = replies(
        monkeypatch,
        response({"OILPRODMAS": 10}),
        production_page(range(100), year=2026),
        response(change),
    )
    assert command.run(tmp_path, root, now=jan) == 0
    assert len(calls) == 2
    held = published_files(root)
    later = jan + timedelta(days=8)
    assert command.run(tmp_path, root, now=later) == 1
    assert log(root)[-1]["after"] == 250
    assert all(p.read_bytes() == data for p, data in held.items())
    row = command.read_scorecard(tmp_path, root, later)["modules"]["ukcs"]
    assert (row["last_refresh"], row["freshness_status"]) == (jan.isoformat(), "stale")


def test_ukcs_rejects_one_wrong_year_on_a_later_page(command, tmp_path):
    def page(url, params):
        first = params["resultOffset"] == 0
        attrs = dict(
            FIELDNAME="TEST",
            PERIODYR="2027" if first else "2026",
            PERIODMNTH=1,
            OILPRODMAS=10,
        )
        return json.dumps(
            {"features": [{"attributes": attrs}], "exceededTransferLimit": first}
        ).encode()

    with pytest.raises(ValueError, match="year"):
        command.ADAPTERS["ukcs"](tmp_path, page, year=2027)


@pytest.mark.slow
def test_partial_scheduler_cannot_lower_forecast_minimum(
    command, tmp_path, monkeypatch
):
    from worldenergydata.metocean.clients.open_meteo_client import OpenMeteoClient
    from worldenergydata.scheduler.jobs.base import write_success_manifest
    from worldenergydata.scheduler.jobs.metocean_refresh import MetoceanRefreshJob

    root = tmp_path / "store"
    live = root / "modules/metocean"
    project(tmp_path, ("metocean",))
    path = tmp_path / "data/freshness-scorecard.json"
    card = json.loads(path.read_text())
    card["modules"]["metocean"].update(record_count=48, refresh_interval_days=1)
    path.write_text(json.dumps(card))

    def forecast(hours):
        hourly = {name: [1] * hours for name in OpenMeteoClient.ALL_HOURLY_VARS}
        hourly["time"] = [f"2026-12-29T{i:02}:00" for i in range(hours)]
        return {"hourly": hourly}

    responses = iter((forecast(24), {}))
    monkeypatch.setattr(OpenMeteoClient, "_get_json", lambda *a, **kw: next(responses))
    result = MetoceanRefreshJob().run(
        dict(
            output_dir=live,
            locations=[
                dict(name="GOM", lat=28.5, lon=-88.5),
                dict(name="NCS", lat=60, lon=2),
            ],
        )
    )
    assert result.error_msg == "Partial metocean refresh failures: NCS"
    result.start_time = result.end_time = NOW
    write_success_manifest(result.job_name, live, result, "daily")
    later = NOW + timedelta(days=2)
    replies(
        monkeypatch,
        *((200, json.dumps(forecast(n)).encode(), {}) for n in (24, 1, 24, 22)),
    )
    assert command.run(tmp_path, root, now=later) == 1
    failed = log(root)[-1]
    assert (failed["before"], failed["after"]) == (48, 48)
    assert "48 -> 25" in failed["error"]
    assert not (live / "open_meteo_ncs.parquet").exists()
    assert command.run(tmp_path, root, now=later) == 0
    assert log(root)[-1]["after"] == 46


@pytest.mark.slow
def test_forecast_check_ignores_only_retrieval_time(command, tmp_path, monkeypatch):
    from worldenergydata.metocean.clients.open_meteo_client import OpenMeteoClient

    project(tmp_path, ("metocean",))
    path = tmp_path / "data/freshness-scorecard.json"
    card = json.loads(path.read_text())
    card["modules"]["metocean"]["record_count"] = 48
    path.write_text(json.dumps(card))
    root = tmp_path / "store"
    hourly = {name: [1] * 24 for name in OpenMeteoClient.ALL_HOURLY_VARS}
    hourly["time"] = [f"2026-12-29T{i:02}:00" for i in range(24)]
    response = (200, json.dumps({"hourly": hourly}).encode(), {})
    replies(monkeypatch, *([response] * 4))
    assert command.run(tmp_path, root, now=NOW) == 0
    assert command.run(tmp_path, root, now=NOW + timedelta(days=8)) == 0
    assert log(root)[1]["status"] == "unchanged"
    del hourly["wave_height"]
    replies(monkeypatch, (200, json.dumps({"hourly": hourly}).encode(), {}))
    assert command.run(tmp_path, root, now=NOW + timedelta(days=16)) == 1
    assert "columns" in log(root)[2]["error"]


def test_saved_columns_guard_a_checkout_without_the_old_file(
    command, tmp_path, monkeypatch
):
    project(tmp_path)
    root = tmp_path / "store"
    monkeypatch.setitem(command.ADAPTERS, "alpha", adapter)
    replies(monkeypatch, (200, table(), {}), (200, table(columns="a,c"), {}))
    assert command.run(tmp_path, root, now=NOW) == 0
    snapshot = command.read_scorecard(tmp_path, data_root=root, now=NOW)
    (tmp_path / "data/freshness-scorecard.json").write_text(json.dumps(snapshot))
    new = tmp_path / "new"
    assert command.run(tmp_path, new, now=NOW + timedelta(days=8)) == 1
    assert "columns" in log(new)[0]["error"]
    assert not (new / "modules/alpha/data.csv").exists()


def test_rolling_month_names_use_the_previous_columns(command, tmp_path, monkeypatch):
    project(tmp_path)
    root = tmp_path / "store"
    months = iter(["01", "02", "03"])
    bodies = iter([table(), table(value=3), table(columns="a,c")])

    def prepare(stage, fetch):
        name = f"anp_production_2026_{next(months)}.parquet"
        import io

        import pandas as pd

        pd.read_csv(io.BytesIO(next(bodies))).to_parquet(stage / name, index=False)
        return [name]

    monkeypatch.setitem(command.ADAPTERS, "alpha", prepare)
    assert command.run(tmp_path, root, now=NOW) == 0
    assert command.run(tmp_path, root, now=NOW + timedelta(days=8)) == 0
    assert command.run(tmp_path, root, now=NOW + timedelta(days=16)) == 1
    assert "columns" in log(root)[2]["error"]


def test_public_price_adapter_reads_both_frequencies(command, tmp_path):
    import io
    import zipfile

    payload = io.BytesIO()
    records = [
        dict(
            series_id="PET.F000000__3." + freq,
            units="Dollars per Barrel",
            data=[[period, 55.5]],
        )
        for freq, period in (("M", "202604"), ("A", "2025"))
    ]
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr("PET.txt", "\n".join(map(json.dumps, records)))
    (name,) = command.ADAPTERS["oil_price"](tmp_path, lambda url: payload.getvalue())
    assert (tmp_path / name).read_text().splitlines()[1:] == [
        "annual,2025,55.50",
        "monthly,2026-04,55.50",
    ]


@pytest.mark.parametrize("blocked_restore", [False, True])
def test_locked_manifest_restores_other_files(
    command, tmp_path, monkeypatch, blocked_restore
):
    project(tmp_path)
    root = tmp_path / "store"
    monkeypatch.setitem(command.ADAPTERS, "alpha", adapter)
    replies(monkeypatch, (200, table(), {}), (200, table(110), {}))
    assert command.run(tmp_path, root, now=NOW) == 0
    live = root / "modules/alpha"
    originals = {
        p: p.read_bytes()
        for p in root.rglob("*")
        if p.is_file() and p.name != "refresh.jsonl"
    }
    install = command.install

    def locked(source, dest):
        if dest.name == "manifest.json" or (
            blocked_restore
            and dest.name == "_metadata.json"
            and source.read_bytes() == originals[dest]
        ):
            raise PermissionError("locked")
        install(source, dest)

    monkeypatch.setattr(command, "install", locked)
    assert command.run(tmp_path, root, now=NOW + timedelta(days=8)) == 1
    for path, data in originals.items():
        if blocked_restore and path.name == "_metadata.json":
            (backup,) = live.glob("_metadata.json.*.recovery")
            assert backup.read_bytes() == data
            assert backup.name in log(root)[-1]["error"]
        else:
            assert path.read_bytes() == data
    assert "locked" in log(root)[-1]["error"]


def test_wind_refuses_rollback_after_an_upgrade(command, tmp_path, monkeypatch):
    import io
    import zipfile

    from scripts.wind import refresh_uswtdb

    project(tmp_path, ("wind",))
    root = tmp_path / "store"
    checkout = tmp_path / "data/modules/wind"
    checkout.mkdir(parents=True)
    monkeypatch.setattr(refresh_uswtdb, "WIND", checkout)
    monkeypatch.setattr(command, "ROOT", tmp_path)
    archives = []
    for release in ("9_1_20260928", "10_0_20270101"):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr(
                f"uswtdb_v{release}.csv",
                "case_id,faa_ors,faa_asn,usgs_pr_id,eia_id,t_cap,t_hh,t_rd,t_rsa,t_ttlh,xlong,ylat\n"
                + "".join(
                    f"{i},,,,,2000,80,90,6361.73,125,-100.25,40.5\n"
                    for i in range(1, 101)
                ),
            )
        archives.append(stream.getvalue())
    old, new = archives
    (checkout / refresh_uswtdb.ARCHIVE).write_bytes(old)
    replies(monkeypatch, (200, new, {}), (200, old, {}))
    assert command.run(tmp_path, root, now=NOW) == 0
    assert command.run(tmp_path, root, now=NOW + timedelta(days=8)) == 1
    assert "older" in log(root)[-1]["error"]
    assert (root / "modules/wind" / refresh_uswtdb.ARCHIVE).read_bytes() == new


@pytest.mark.slow
def test_forecast_requires_a_real_measurement_at_each_location(command, tmp_path):
    from worldenergydata.metocean.clients.open_meteo_client import OpenMeteoClient

    hourly = {name: [None] * 24 for name in OpenMeteoClient.ALL_HOURLY_VARS}
    hourly["time"] = [f"2026-12-29T{i:02}:00" for i in range(24)]
    hourly["wave_height"][0] = 0
    good = json.dumps({"hourly": hourly}).encode()
    tables = command.ADAPTERS["metocean"](tmp_path, lambda *args: good)
    assert sum(command.shape(tmp_path / t)[0] for t in tables) == 48
    for bad in (None, True, float("nan"), float("inf"), "bad", "1.5"):
        hourly["wave_height"][0] = bad
        bodies = iter((good, json.dumps({"hourly": hourly}).encode()))
        with pytest.raises(ValueError, match="forecast"):
            command.ADAPTERS["metocean"](tmp_path, lambda *args: next(bodies))


def test_ukcs_rejects_undated_inventory(command, tmp_path):
    from scripts.audit.data_freshness_scorecard import _apply_run

    row = dict(record_count=100, refresh_interval_days=30, last_refresh="2026-12-18")
    manifest = dict(last_success_ts="2027-01-18", tables={"ukcs_monthly": dict(rows=1)})
    with pytest.raises(ValueError, match="filename"):
        _apply_run("ukcs", row.copy(), {}, manifest, NOW)
    with pytest.raises(ValueError, match="filename"):
        command.refresh(
            "ukcs", row, tmp_path, "modules/ukcs", NOW, {"ukcs_monthly": "abc"}
        )


def test_ukcs_guards_held_count_even_after_a_missed_year(
    command, tmp_path, monkeypatch
):
    project(tmp_path, ("ukcs",), count=2782, interval=30)
    root = tmp_path / "store"
    jan = datetime(2028, 1, 18, tzinfo=timezone.utc)
    replies(
        monkeypatch,
        production_page([]),
        production_page(range(1000)),
        production_page(range(2642), year=2026),
    )
    assert command.run(tmp_path, root, now=jan) == 1
    assert "2782 -> 2642" in log(root)[-1]["error"]
    assert not (root / "modules/ukcs").exists()


def test_ukcs_updates_held_year_while_new_year_is_empty(command, tmp_path, monkeypatch):
    project(tmp_path, ("ukcs",), count=2782, interval=30)
    root = tmp_path / "store"
    jan = datetime(2027, 1, 18, tzinfo=timezone.utc)
    replies(
        monkeypatch,
        production_page([]),
        production_page(range(3097), year=2026),
    )
    assert command.run(tmp_path, root, now=jan) == 0
    result = log(root)[-1]
    assert (result["status"], result["before"], result["after"]) == (
        "updated",
        2782,
        3097,
    )
    name = "ukcs_production_2026_monthly.parquet"
    assert result["changed"] == [name]
    assert not (root / "modules/ukcs/raw/nsta_production_2027_monthly.csv").exists()
    assert command.shape(root / "modules/ukcs" / name)[0] == 3097
    card = command.read_scorecard(tmp_path, root, jan)
    assert card["modules"]["ukcs"]["record_count"] == 3097
    assert list(card["column_signatures"]["ukcs"]) == [name]


def test_ukcs_waits_for_new_year_then_guards_like_years(command, tmp_path, monkeypatch):
    from scripts.audit.data_freshness_scorecard import build_scorecard

    project(tmp_path, ("ukcs",))
    root = tmp_path / "store"
    live = root / "modules/ukcs"
    jan = datetime(2027, 1, 18, tzinfo=timezone.utc)
    feb = jan + timedelta(days=31)
    years = []

    def page(url, *, headers, timeout):
        from urllib.parse import parse_qs, urlsplit

        year = int(parse_qs(urlsplit(url).query)["where"][0].split("'")[1])
        years.append(year)
        response = requests.Response()
        response.status_code, response._content, _ = production_page(
            range(batch[year]), year=year
        )
        return response

    monkeypatch.setattr(requests, "get", page)
    for now, current, prior, status in (
        (NOW, 100, 0, "updated"),
        (jan, 0, 0, "waiting"),
        (jan, 20, 110, "updated"),
        (feb, 18, 150, "failed"),  # Growth cannot hide a short January.
        (feb, 0, 150, "failed"),  # An accepted year cannot disappear.
        (feb, 50, 0, "failed"),  # Keep the prior year in the inventory.
        (feb, 50, 104, "failed"),  # 95% of 110 requires 105 rows.
        (feb, 19, 120, "updated"),
    ):
        batch = {now.year: current, now.year - 1: prior}
        years.clear()
        held = published_files(root)
        assert command.run(tmp_path, root, now=now) == int(status == "failed")
        assert years == list(batch)
        result = log(root)[-1]
        assert result["status"] == status
        if status != "updated":
            assert published_files(root) == held
            continue
        assert result["after"] == batch[now.year]
        for year, count in batch.items():
            if count:
                path = live / f"ukcs_production_{year}_monthly.parquet"
                assert command.shape(path)[0] == count
        for card in (
            command.read_scorecard(tmp_path, root, now),
            build_scorecard(tmp_path, now.date().isoformat(), root),
        ):
            assert card["modules"]["ukcs"]["record_count"] == batch[now.year]


def test_digest_without_file_digest(command, tmp_path, monkeypatch):
    import hashlib

    monkeypatch.delattr(hashlib, "file_digest", raising=False)
    data = b"ab" * 1_000_001
    path = tmp_path / "table"
    path.write_bytes(data)
    assert command.digest(path) == hashlib.sha256(data).hexdigest()


def test_count_guard_accepts_numpy_integers_but_rejects_invalid_inputs(command):
    import numpy as np

    command.check_count("table", np.int32(2782), np.int32(2643))
    with pytest.raises(ValueError):
        command.check_count("table", np.int32(2782), np.int32(2642))
    for bad in (
        True,
        np.bool_(True),
        np.ma.masked,
        np.ma.array(1, mask=True),
        float("nan"),
        None,
        timedelta(days=1),
        np.timedelta64(1),
        NOW,
        np.datetime64("2026"),
        1j,
        "bad",
        -1,
    ):
        for args in ((bad, 1), (1, bad)):
            with pytest.raises((TypeError, ValueError)):
                command.check_count("table", *args)


def test_timeout_log_includes_message(command, tmp_path, monkeypatch):
    project(tmp_path)
    root = tmp_path / "store"

    def timeout(stage, fetch):
        raise requests.ConnectTimeout("connection timed out")

    monkeypatch.setitem(command.ADAPTERS, "alpha", timeout)
    assert command.run(tmp_path, root, now=NOW) == 1
    assert "connection timed out" in log(root)[0]["error"]


def test_ukcs_rejects_invalid_inputs_before_request(command, tmp_path):
    import numpy as np

    def unexpected(*args):
        pytest.fail("requested data with an invalid input")

    for bad in (
        True,
        np.bool_(True),
        np.ma.masked,
        np.ma.array(2027, mask=True),
        float("nan"),
        None,
        timedelta(days=1),
        np.timedelta64(2027),
        NOW,
        np.datetime64("2027"),
        1j,
        "bad",
        0,
    ):
        for stage, fetch, year in (
            (tmp_path, unexpected, bad),
            (bad, unexpected, 2027),
            (tmp_path, bad, 2027),
        ):
            with pytest.raises((TypeError, ValueError)):
                command.ADAPTERS["ukcs"](stage, fetch, year=year)


def test_ukcs_empty_new_year_in_a_clean_store(command, tmp_path, monkeypatch):
    project(tmp_path, ("ukcs",))
    root = tmp_path / "store"
    calls = replies(
        monkeypatch,
        production_page([]),
        production_page([]),
        (200, b'{"features":[{}]}', {}),
    )
    jan = datetime(2027, 1, 18, tzinfo=timezone.utc)
    assert command.run(tmp_path, root, now=jan) == 0
    assert log(root)[-1]["status"] == "waiting"
    assert len(calls) == 2
    assert command.run(tmp_path, root, now=jan) == 1
    assert not (root / "modules/ukcs").exists()


def test_invalid_timestamp_cannot_supply_only_measurement(command, tmp_path):
    from worldenergydata.metocean.clients.open_meteo_client import OpenMeteoClient

    hourly = {name: [None, None] for name in OpenMeteoClient.ALL_HOURLY_VARS}
    hourly["time"] = ["bad", "2026-12-29T01:00"]
    hourly["wave_height"][0] = 1
    reply = json.dumps({"hourly": hourly}).encode()
    with pytest.raises(ValueError, match="forecast"):
        command.ADAPTERS["metocean"](tmp_path, lambda *args: reply)


def forecast_payload(hours):
    from worldenergydata.metocean.clients.open_meteo_client import OpenMeteoClient

    hourly = {name: [0] * len(hours) for name in OpenMeteoClient.ALL_HOURLY_VARS}
    hourly["time"] = [f"2026-12-29T{i:02}:00" for i in hours]
    return {"hourly": hourly}


@pytest.mark.slow
@pytest.mark.parametrize("accepted", [False, True])
def test_short_scheduler_forecast_without_warning_keeps_coverage(
    command, tmp_path, monkeypatch, accepted
):
    from scripts.audit.data_freshness_scorecard import build_scorecard
    from worldenergydata.metocean.clients.open_meteo_client import OpenMeteoClient
    from worldenergydata.scheduler.jobs.base import write_success_manifest
    from worldenergydata.scheduler.jobs.metocean_refresh import MetoceanRefreshJob

    project(tmp_path, ("metocean",), count=48, interval=1)
    root = tmp_path / "store"
    live = root / "modules/metocean"
    if accepted:
        full = (200, json.dumps(forecast_payload(range(24))).encode(), {})
        replies(monkeypatch, full, full)
        assert command.run(tmp_path, root, now=NOW) == 0
    scheduled = NOW + timedelta(days=2)
    saved = command.read_scorecard(tmp_path, root, scheduled)
    responses = iter(forecast_payload(range(n)) for n in (24, 1))
    monkeypatch.setattr(OpenMeteoClient, "_get_json", lambda *a, **kw: next(responses))
    result = MetoceanRefreshJob().run(
        dict(
            output_dir=live,
            locations=[
                dict(name="GOM", lat=28.5, lon=-88.5),
                dict(name="NCS", lat=60, lon=2),
            ],
        )
    )
    assert (result.status, result.records_updated, result.error_msg) == (
        "success",
        25,
        None,
    )
    result.start_time = result.end_time = scheduled
    write_success_manifest(result.job_name, live, result, "daily")
    for card in (
        command.read_scorecard(tmp_path, root, scheduled),
        build_scorecard(tmp_path, scheduled.date().isoformat(), root),
    ):
        row = card["modules"]["metocean"]
        assert (row["record_count"], row["freshness_status"]) == (48, "stale")
        assert row["last_refresh"] == saved["modules"]["metocean"]["last_refresh"]
        assert card.get("column_signatures") == saved.get("column_signatures")

    later = scheduled + timedelta(days=2)
    replies(
        monkeypatch,
        *(
            (200, json.dumps(forecast_payload(range(n))).encode(), {})
            for n in (23, 1, 24, 22, 23, 23)
        ),
    )
    assert command.run(tmp_path, root, now=later) == 1
    failed = log(root)[-1]
    assert (failed["before"], failed["after"]) == (48, 48)
    if accepted:
        # A previously verified location needs 23 of its 24 hours even if
        # the scheduler has overwritten its live table with just one hour.
        assert command.run(tmp_path, root, now=later) == 1
        assert "24 -> 22" in log(root)[-1]["error"]
    assert command.run(tmp_path, root, now=later) == 0
    assert log(root)[-1]["after"] == 46


@pytest.mark.slow
def test_short_scheduler_sodir_without_warning_keeps_coverage(
    command, tmp_path, monkeypatch
):
    from scripts.audit.data_freshness_scorecard import build_scorecard
    from worldenergydata.scheduler.jobs.base import write_success_manifest
    from worldenergydata.scheduler.jobs.sodir_refresh import SodirRefreshJob
    from worldenergydata.sodir.api_client import SodirAPIClient

    def layer(count):
        return {"features": [{"attributes": {"OBJECTID": i}} for i in range(count)]}

    # The accepted run must take precedence over both the snapshot and the job.
    project(tmp_path, ("sodir",), count=240, interval=1)
    root = tmp_path / "store"
    live = root / "modules/sodir"
    candidates = [(100, 100, 100), (10, 10, 10), (94, 96, 95), (95, 95, 95)]
    replies(
        monkeypatch,
        *(
            (200, json.dumps(layer(n)).encode(), {})
            for counts in candidates
            for n in counts
        ),
    )
    assert command.run(tmp_path, root, now=NOW) == 0
    saved = command.read_scorecard(tmp_path, root, NOW)
    scheduled = NOW + timedelta(days=2)
    monkeypatch.setattr(SodirAPIClient, "get", lambda *a, **kw: layer(10))
    result = SodirRefreshJob().run(dict(output_dir=live))
    assert (result.status, result.records_updated, result.error_msg) == (
        "success",
        30,
        None,
    )
    result.start_time = result.end_time = scheduled
    write_success_manifest(result.job_name, live, result, "daily")
    for card in (
        command.read_scorecard(tmp_path, root, scheduled),
        build_scorecard(tmp_path, scheduled.date().isoformat(), root),
    ):
        row = card["modules"]["sodir"]
        assert (row["record_count"], row["freshness_status"]) == (300, "stale")
        assert (
            row["last_refresh"] == row["scheduler_last_success_ts"] == NOW.isoformat()
        )
        assert card["column_signatures"] == saved["column_signatures"]

    held = published_files(root)
    later = scheduled + timedelta(days=2)
    assert command.run(tmp_path, root, now=later) == 1
    failed = log(root)[-1]
    assert (failed["before"], failed["after"]) == (300, 300)
    assert "300 -> 30" in failed["error"]
    # 94 + 96 + 95 meets the total minimum but loses too many blocks.
    assert command.run(tmp_path, root, now=later) == 1
    assert "sodir_blocks.parquet rejected 100 -> 94" in log(root)[-1]["error"]
    assert published_files(root) == held
    assert command.run(tmp_path, root, now=later) == 0
    assert log(root)[-1]["after"] == 285
    updated = command.read_scorecard(tmp_path, root, later)["modules"]["sodir"]
    assert (updated["record_count"], updated["freshness_status"]) == (285, "fresh")


def production_page(ids, more=False, *, year=2027):
    features = [
        dict(
            attributes=dict(
                OBJECTID=i,
                FIELDNAME=f"F{i}",
                PERIODYR=year,
                PERIODMNTH=1,
                OILPRODMAS=10,
            )
        )
        for i in ids
    ]
    body = json.dumps(dict(features=features, exceededTransferLimit=more)).encode()
    return 200, body, {}


def empty_ukcs_scheduler(monkeypatch, live):
    from worldenergydata.scheduler.jobs.ukcs_refresh import UkcsRefreshJob

    empty = requests.Response()
    empty.status_code = 200
    empty._content = b'{"features":[]}'
    monkeypatch.setattr(requests, "get", lambda *a, **kw: empty)
    return UkcsRefreshJob().run(dict(output_dir=live, year=2027, force_refresh=True))


@pytest.mark.slow
def test_empty_scheduler_cannot_erase_accepted_ukcs_year(
    command, tmp_path, monkeypatch
):
    from scripts.audit.data_freshness_scorecard import build_scorecard
    from worldenergydata.scheduler.jobs.base import write_success_manifest

    project(tmp_path, ("ukcs",), interval=30)
    root = tmp_path / "store"
    live = root / "modules/ukcs"
    jan = datetime(2027, 1, 18, tzinfo=timezone.utc)
    feb = jan + timedelta(days=31)
    calls = replies(
        monkeypatch, production_page(range(250)), production_page(range(100), year=2026)
    )
    assert command.run(tmp_path, root, now=jan) == 0
    assert len(calls) == 2
    saved = command.read_scorecard(tmp_path, root, jan)
    result = empty_ukcs_scheduler(monkeypatch, live)
    assert (result.status, result.records_updated) == ("success", 0)
    result.start_time = result.end_time = feb
    write_success_manifest(result.job_name, live, result, "monthly")
    for card in (
        command.read_scorecard(tmp_path, root, feb),
        build_scorecard(tmp_path, feb.date().isoformat(), root),
    ):
        row = card["modules"]["ukcs"]
        assert (row["record_count"], row["freshness_status"]) == (250, "stale")
        assert (
            row["last_refresh"] == row["scheduler_last_success_ts"] == jan.isoformat()
        )
        assert card["column_signatures"] == saved["column_signatures"]

    replies(
        monkeypatch,
        *(
            page
            for n in (1, 237, 238)
            for page in (
                production_page(range(n)),
                production_page(range(100), year=2026),
            )
        ),
    )
    assert command.run(tmp_path, root, now=feb) == 1
    assert "250 -> 1" in log(root)[-1]["error"]
    later = feb + timedelta(days=31)
    assert command.run(tmp_path, root, now=later) == 1
    assert "250 -> 237" in log(root)[-1]["error"]
    assert command.run(tmp_path, root, now=later) == 0
    assert log(root)[-1]["after"] == 238


def published_files(root):
    return {
        p: p.read_bytes()
        for p in root.rglob("*")
        if p.is_file() and p.name != "refresh.jsonl"
    }


def test_overlapping_ukcs_pages_cannot_replace_production(
    command, tmp_path, monkeypatch
):
    project(tmp_path, ("ukcs",))
    root = tmp_path / "store"
    jan = datetime(2027, 1, 18, tzinfo=timezone.utc)
    calls = replies(
        monkeypatch,
        production_page(range(1, 251)),
        production_page(range(100), year=2026),
        production_page(range(1, 201), more=True),
        production_page(range(181, 231)),
    )
    assert command.run(tmp_path, root, now=jan) == 0
    assert len(calls) == 2
    held = published_files(root)
    assert command.run(tmp_path, root, now=jan + timedelta(days=8)) == 1
    assert "20 repeated UKCS" in log(root)[-1]["error"]
    assert published_files(root) == held


def ukcs_pages(*pages):
    """Return a transport that serves each attribute list as one page."""

    def fetch(url, params):
        index = [0, *(len(p) for p in pages)]
        offset = params["resultOffset"]
        number = [sum(index[: i + 1]) for i in range(len(pages))].index(offset)
        body = dict(
            features=[dict(attributes=a) for a in pages[number]],
            exceededTransferLimit=number < len(pages) - 1,
        )
        return json.dumps(body).encode()

    return fetch


def two_unit_records(start=1):
    # As in the live NSTA layer: one field, two reporting units, one month.
    return [
        dict(
            OBJECTID=start + i,
            FIELDNAME="HATFIELD",
            UNITNAME=unit,
            PERIODYR=2027,
            PERIODMNTH=1,
            AGASPROKSM=value,
        )
        for i, (unit, value) in enumerate(
            (("HATFIELD MOOR GAS STORAGE INJECTION", 5), ("HATFIELD MOORS", 7))
        )
    ]


def test_ukcs_accepts_two_units_of_one_field_in_one_month(command, tmp_path):
    import pandas as pd

    records = two_unit_records()
    (name,) = command.ADAPTERS["ukcs"](
        tmp_path, ukcs_pages(records[:1], records[1:]), year=2027
    )
    frame = pd.read_parquet(tmp_path / name)
    # Both units are kept: 5 and 7 thousand cubic metres, not one dropped.
    assert len(frame) == 2
    assert (frame["field"] == "HATFIELD").all()
    assert sorted(frame["month"]) == [1, 1]
    raw = pd.read_parquet(tmp_path / "raw/nsta_production_2027_monthly.parquet")
    assert sorted(raw["UNITNAME"]) == [r["UNITNAME"] for r in records]


@pytest.mark.parametrize(
    "second",
    [
        # Same OBJECTID served again on the next page.
        lambda r: [r[1]],
        # No OBJECTID: same field, unit and month after case and space changes.
        lambda r: [
            {
                **r[1],
                "OBJECTID": None,
                "FIELDNAME": " hatfield ",
                "UNITNAME": "hatfield moors ",
                "PERIODMNTH": "01",
            }
        ],
    ],
)
def test_ukcs_refuses_a_record_repeated_across_pages(command, tmp_path, second):
    records = two_unit_records()
    with pytest.raises(ValueError, match="1 repeated UKCS record"):
        command.ADAPTERS["ukcs"](
            tmp_path, ukcs_pages(records, second(records)), year=2027
        )


def test_ukcs_refuses_null_unit_before_requesting_another_page(command, tmp_path):
    records = two_unit_records()
    records[0]["UNITNAME"] = None
    with pytest.raises(ValueError, match="UNITNAME"):
        command.ADAPTERS["ukcs"](tmp_path, ukcs_pages(records[:1], [{}]), year=2027)


def test_ukcs_refuses_bad_record_identity(command, tmp_path):
    import numpy as np

    for field, bad in [
        ("OBJECTID", value)
        for value in (
            True,
            np.bool_(True),
            1.5,
            float("nan"),
            "1",
            1j,
            np.timedelta64(1),
            timedelta(1),
            datetime(2027, 1, 1),
        )
    ] + [
        ("UNITNAME", value)
        for value in (True, np.bool_(False), " ", float("nan"), 3, np.int32(3))
    ]:
        records = two_unit_records()
        records[0][field] = bad
        with pytest.raises((TypeError, ValueError)):
            command.ADAPTERS["ukcs"](tmp_path, ukcs_pages(records), year=2027)


@pytest.mark.slow
@pytest.mark.parametrize("both", [True, False])
def test_repeated_forecast_hour_cannot_replace_distinct_hours(
    command, tmp_path, monkeypatch, both
):
    project(tmp_path, ("metocean",), count=48, interval=1)
    root = tmp_path / "store"
    full = (200, json.dumps(forecast_payload(range(24))).encode(), {})
    repeated = (200, json.dumps(forecast_payload(list(range(12)) * 2)).encode(), {})
    replies(monkeypatch, full, full, repeated if both else full, repeated)
    assert command.run(tmp_path, root, now=NOW) == 0
    held = published_files(root)
    later = NOW + timedelta(days=8)
    assert command.run(tmp_path, root, now=later) == 1
    assert "duplicate forecast hour" in log(root)[-1]["error"]
    assert published_files(root) == held
    row = command.read_scorecard(tmp_path, root, later)["modules"]["metocean"]
    assert (row["record_count"], row["freshness_status"]) == (48, "stale")


def test_adapter_and_refresh_refuse_bad_arguments_before_fetch(
    command, tmp_path, monkeypatch
):
    import numpy as np

    def unexpected(*args, **kwargs):
        pytest.fail("invalid inputs reached the transport")

    monkeypatch.setattr(requests, "get", unexpected)
    monkeypatch.setitem(command.ADAPTERS, "alpha", unexpected)
    row = dict(record_count=np.int32(10), refresh_interval_days=np.int32(1))
    for bad in (
        True,
        np.bool_(False),
        np.ma.masked,
        np.ma.array(1, mask=True),
        float("nan"),
        None,
        timedelta(days=1),
        np.timedelta64(1),
        datetime(2027, 1, 1),
        np.datetime64("2027"),
        1j,
        "../bad",
    ):
        with pytest.raises((TypeError, ValueError)):
            command.ADAPTERS["metocean"](bad, unexpected)
        with pytest.raises((TypeError, ValueError)):
            command.ADAPTERS["metocean"](tmp_path, bad)
        for index in range(6):
            args = ["alpha", row, tmp_path, "modules/alpha", NOW, {}]
            args[index] = bad
            with pytest.raises((TypeError, ValueError)):
                command.refresh(*args)
        for field in row:
            with pytest.raises((TypeError, ValueError)):
                command.refresh(
                    "alpha", {**row, field: bad}, tmp_path, "modules/alpha", NOW, {}
                )


def test_refresh_accepts_int32_counts_and_interval(command, tmp_path, monkeypatch):
    import numpy as np

    monkeypatch.setitem(command.ADAPTERS, "alpha", adapter)
    replies(monkeypatch, (200, table(95), {}))
    row = dict(record_count=np.int32(100), refresh_interval_days=np.int32(1))
    result = command.refresh("alpha", row, tmp_path, "modules/alpha", NOW, {})
    assert result["after"] == 95
    manifest = json.loads((tmp_path / "modules/alpha/manifest.json").read_text())
    assert manifest["refresh_interval_days"] == 1


def test_empty_scheduler_file_does_not_start_a_ukcs_year(
    command, tmp_path, monkeypatch
):
    project(tmp_path, ("ukcs",))
    root = tmp_path / "store"
    live = root / "modules/ukcs"
    result = empty_ukcs_scheduler(monkeypatch, live)
    assert result.status == "success"
    jan = datetime(2027, 1, 18, tzinfo=timezone.utc)
    calls = replies(
        monkeypatch,
        production_page([]),
        production_page([]),
        production_page([1]),
        production_page(range(100), year=2026),
    )
    assert command.run(tmp_path, root, now=jan) == 0
    assert log(root)[-1]["status"] == "waiting"
    assert len(calls) == 2
    assert command.run(tmp_path, root, now=jan) == 0
    assert log(root)[-1]["after"] == 1


def test_forecast_rejects_subhourly_padding(command, tmp_path):
    payload = forecast_payload([0, 1])
    payload["hourly"]["time"][1] = "2026-12-29T00:30"
    with pytest.raises(ValueError, match="forecast"):
        command.ADAPTERS["metocean"](
            tmp_path, lambda *args: json.dumps(payload).encode()
        )
