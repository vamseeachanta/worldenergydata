# ABOUTME: Verify the monthly BOEM lease scheduler adapter with an injected fetcher.
# ABOUTME: Cover explicit destinations, member row totals and failure classes.

from pathlib import Path

from worldenergydata.scheduler.jobs.boem_lease_refresh import BoemLeaseRefreshJob


def test_skipped_without_output_dir() -> None:
    for config in ({}, {"output_dir": None}, {"output_dir": ""}):
        assert BoemLeaseRefreshJob().run(config).status == "skipped"


def test_success_counts_member_rows(tmp_path: Path) -> None:
    calls = []

    def fetch(destination: Path) -> dict:
        calls.append(destination)
        return {
            "archives": {
                "A": {"members": {"a.txt": {"data_rows": 2}}},
                "B": {
                    "members": {"b.txt": {"data_rows": 3}, "c.txt": {"data_rows": 4}}
                },
            }
        }

    job = BoemLeaseRefreshJob()
    job._runner = lambda: fetch
    result = job.run({"output_dir": str(tmp_path)})
    assert result.status == "success"
    assert result.records_updated == 9
    assert calls == [tmp_path]


def test_refused_access_is_not_retried(tmp_path: Path) -> None:
    def fetch(destination: Path) -> dict:
        raise PermissionError("HTTP 403")

    job = BoemLeaseRefreshJob()
    job._runner = lambda: fetch
    result = job.run({"output_dir": str(tmp_path)})
    assert result.status == "failure"
    assert result.retryable is False
    assert "403" in result.error_msg


def test_other_failures_stay_retryable(tmp_path: Path) -> None:
    def fetch(destination: Path) -> dict:
        raise ValueError("header changed")

    job = BoemLeaseRefreshJob()
    job._runner = lambda: fetch
    result = job.run({"output_dir": str(tmp_path)})
    assert result.status == "failure"
    assert result.retryable is True


def test_registered_and_exported() -> None:
    from worldenergydata.scheduler.cli import ALL_JOBS
    from worldenergydata.scheduler.jobs import BoemLeaseRefreshJob as exported

    assert exported is BoemLeaseRefreshJob
    assert "boem_lease_refresh" in {job.name for job in ALL_JOBS}
