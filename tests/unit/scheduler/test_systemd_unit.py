"""The shipped service unit must pass the data-folder guard (review round 3, point 2)."""

from pathlib import Path

from worldenergydata.scheduler.output import DATA_DIR_VARIABLE, require_data_dir

UNIT = Path(__file__).resolve().parents[3] / "systemd/worldenergydata-scheduler.service"


def _settings():
    out = {}
    for line in UNIT.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith(("#", "[")) and "=" in line:
            key, value = line.split("=", 1)
            out.setdefault(key.strip(), []).append(value.strip())
    return out


def test_unit_sets_a_data_folder_outside_the_checkout_and_may_write_it():
    settings = _settings()
    env = dict(v.split("=", 1) for v in settings.get("Environment", []))
    assert DATA_DIR_VARIABLE in env
    data = env[DATA_DIR_VARIABLE]
    checkout = Path(settings["WorkingDirectory"][0])
    got = require_data_dir(repo_root=checkout, environ={DATA_DIR_VARIABLE: data})
    assert checkout not in got.parents and got != checkout
    writable = " ".join(settings["ReadWritePaths"]).split()
    assert data in writable
    assert str(checkout / "data") in writable
    spain = "packages/worldenergydata-spain/src/worldenergydata/spain/data/cores"
    assert str(checkout / spain) in writable


def test_install_creates_writable_directories_missing_from_git():
    settings = _settings()
    checkout = Path(settings["WorkingDirectory"][0])
    install = [line for line in UNIT.read_text().splitlines() if "install -d" in line]
    for folder in (checkout / "logs", Path("/var/lib/worldenergydata")):
        assert any(str(folder) in line.split() for line in install)
