"""Configured Mexico source addresses match the working bulk client (issue #720)."""

from pathlib import Path

import yaml

from worldenergydata.mexico_cnh.bulk import LISTING_URL

ROOT = Path(__file__).resolve().parents[3]
DEAD_HOSTS = ("sih.hidrocarburos.gob.mx", "datos.gob.mx")


def _load(name):
    return yaml.safe_load((ROOT / "config" / name).read_text(encoding="utf-8"))


def test_config_names_the_working_listing_and_marks_dead_endpoints():
    config = _load("mexico_cnh.yml")
    assert config["bulk_statistics"]["listing_url"] == LISTING_URL
    assert config["bulk_statistics"]["status"] == "working"
    assert config["bulk_statistics"]["requires_selenium"] is False
    assert config["sih"]["status"] == "unreachable"
    assert config["open_data"]["status"] == "unreachable"


def test_freshness_register_lists_only_the_working_address():
    register = _load("source_freshness_register.yml")
    (mexico,) = [s for s in register["sources"] if s["name"].startswith("Mexico")]
    assert mexico["urls"] == [LISTING_URL]
    assert not any(host in url for url in mexico["urls"] for host in DEAD_HOSTS)
