"""The nightly full suite caps xdist workers by available memory."""

import pytest

from scripts.ci import xdist_workers

GIB = 1024**3


def test_large_runner_is_capped_by_memory():
    # 32 CPUs and 28 GiB free used to start 32 workers of about 0.9 GB each.
    assert xdist_workers.worker_count(32, 28 * GIB, 2.0) == 14


def test_decimal_budget_at_memory_boundary():
    assert xdist_workers.worker_count(32, 22 * GIB - 4096, 2.2) == 9
    assert xdist_workers.worker_count(32, 22 * GIB, 2.2) == 10


@pytest.mark.parametrize("budget", ["", "bad", "1__0", "NaN", "inf", "0", "-1"])
@pytest.mark.parametrize("available", [4 * GIB, None])
def test_invalid_budget_exits_without_worker_count(
    monkeypatch, capsys, budget, available
):
    monkeypatch.setenv("WED_XDIST_GB_PER_WORKER", budget)
    monkeypatch.setattr(xdist_workers, "available_memory_bytes", lambda: available)
    assert xdist_workers.main() == 2
    assert capsys.readouterr().out == ""


def test_small_runner_keeps_one_worker_per_cpu():
    assert xdist_workers.worker_count(8, 30 * GIB, 2.0) == 8


def test_never_below_one_worker():
    assert xdist_workers.worker_count(16, GIB // 2, 2.0) == 1
    assert xdist_workers.worker_count(0, None, 2.0) == 1


def test_unknown_memory_falls_back_to_cpus():
    assert xdist_workers.worker_count(6, None, 2.0) == 6


def test_reads_mem_available(tmp_path):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text(
        "MemTotal:       32000000 kB\nMemAvailable:   20971520 kB\n",
        encoding="ascii",
    )
    assert xdist_workers.available_memory_bytes(meminfo) == 20 * GIB
    assert xdist_workers.available_memory_bytes(tmp_path / "absent") is None
