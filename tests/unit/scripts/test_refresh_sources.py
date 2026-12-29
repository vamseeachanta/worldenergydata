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


def project(root, names=("alpha",)):
    (root / "data").mkdir()
    rows = {
        name: dict(
            record_count=100,
            last_refresh="2026-12-18",
            freshness_status="fresh",
            refresh_interval_days=7,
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


def test_ukcs_uses_conditional_transport_for_every_page(command, tmp_path):
    offsets = []

    def page(url, params):
        offset = params["resultOffset"]
        offsets.append(offset)
        attrs = dict(
            FIELDNAME="TEST", PERIODYR=2026, PERIODMNTH=1 + offset, OILPRODMAS=1
        )
        return json.dumps(
            {"features": [{"attributes": attrs}], "exceededTransferLimit": offset == 0}
        ).encode()

    (name,) = command.ADAPTERS["ukcs"](tmp_path, page)
    assert offsets == [0, 1]
    assert command.shape(tmp_path / name)[0] == 2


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
