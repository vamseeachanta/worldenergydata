"""Record search says it is not implemented instead of failing oddly (#924)."""

import json

import pytest
from typer.testing import CliRunner

from worldenergydata.cli.commands.landman import app
from worldenergydata.landman.exceptions import ProviderError
from worldenergydata.landman.landman import Landman

_UNBUILT = [p for p in Landman.VALID_PROVIDERS if p not in Landman.FIXTURE_PROVIDERS]


@pytest.mark.parametrize("provider", _UNBUILT)
@pytest.mark.parametrize(
    "search", ["search_ownership", "get_lease_records", "get_title_records", "router"]
)
def test_every_search_reports_the_missing_provider(provider, search):
    landman = Landman()
    with pytest.raises(ProviderError) as caught:
        if search == "router":
            landman.router({"provider": provider, "state": "NM"})
        else:
            getattr(landman, search)("NM", "LEA", provider=provider)
    assert caught.value.error_code == "PROVIDER_UNAVAILABLE"
    assert caught.value.details["provider"] == provider
    assert "not implemented yet" in caught.value.message


def test_search_command_fails_with_the_reason():
    result = CliRunner().invoke(app, ["search", "--state", "NM", "--county", "LEA"])
    assert result.exit_code == 1
    assert "not implemented" in " ".join(result.output.split())
    assert "has no attribute" not in result.output
    assert "Total records found" not in result.output


@pytest.mark.parametrize("command", [["providers"], ["status"], ["status", "-v"]])
def test_tables_do_not_call_a_missing_provider_available(command):
    result = CliRunner().invoke(app, command)
    assert result.exit_code == 0, result.output
    assert "Not implemented" in result.output
    for claim in ("Ready", "Subscription Required", "Requires API Key"):
        assert claim not in result.output


def test_provider_json_states_each_status():
    result = CliRunner().invoke(app, ["providers", "--format", "json"])
    # A progress line follows the JSON document on the same stream.
    start = result.output.index("{")
    payload, _ = json.JSONDecoder().raw_decode(result.output, start)
    assert payload["providers"] == Landman.VALID_PROVIDERS
    assert payload["provider_status"].pop("fixture") == "fixture_only"
    assert set(payload["provider_status"].values()) == {"not_implemented"}


def test_auto_uses_the_first_implemented_provider(monkeypatch):
    landman = Landman()
    provider = object()
    monkeypatch.setattr(Landman, "IMPLEMENTED_PROVIDERS", ["county_records"])
    landman._providers["county_records"] = provider
    assert landman._get_provider("auto", {}) is provider
    status = landman.get_provider_status()
    assert status["auto"] == status["county_records"] == "implemented"
    assert status["drillinginfo"] == "not_implemented"


class _Provider:
    """Synthetic provider: ownership has two records, the rest as configured."""

    def __init__(self, failing):
        self.failing = failing

    def _search(self, kind, records):
        if kind in self.failing:
            raise RuntimeError(f"synthetic {kind} failure")
        return records

    def search_ownership(self, criteria):
        return self._search("ownership", ["a", "b"])

    def search_leases(self, criteria):
        return self._search("leases", [])

    def search_title(self, criteria):
        return self._search("title", ["c"])


@pytest.mark.parametrize(
    ("failing", "status", "collected", "count"),
    [
        (set(), "completed", ["ownership", "leases", "title"], 3),
        ({"leases"}, "partial", ["ownership", "title"], 3),
        ({"ownership", "leases", "title"}, "error", [], 0),
    ],
)
def test_failed_data_types_are_not_records(
    monkeypatch, failing, status, collected, count
):
    landman = Landman()
    monkeypatch.setattr(landman, "_get_provider", lambda *args: _Provider(failing))
    outcome = landman.router({"state": "NM"})["landman"]
    assert outcome["status"] == status
    assert outcome["data_collected"] == collected
    assert outcome["record_count"] == count
    for kind in failing:
        assert outcome["results"][f"{kind}_error"] == f"synthetic {kind} failure"
