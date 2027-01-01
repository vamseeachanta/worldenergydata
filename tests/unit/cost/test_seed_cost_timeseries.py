"""Offline reseeding must preserve hand-curated records and corrections."""

from shutil import copyfile

from scripts.cost import seed_cost_timeseries as seed
from worldenergydata.cost.timeseries.dataset import read_timeseries_csv


def test_seed_preserves_curated_files(tmp_path, monkeypatch):
    curated = seed.curated_dir(seed.PROJECT_ROOT)
    for name in (seed.TIMESERIES_CSV, seed.SANCTIONED_CSV):
        copyfile(curated / name, tmp_path / name)
    rows = read_timeseries_csv(tmp_path / seed.TIMESERIES_CSV)
    held = [
        r
        for r in rows
        if (r.source_url or "").startswith("https://fred.stlouisfed.org/series/")
    ]
    assert held
    monkeypatch.setattr(seed, "curated_dir", lambda root: tmp_path)
    monkeypatch.setattr(seed, "build_reference_observations", lambda **kwargs: held)
    assert seed.main() == 0
    for name in (seed.TIMESERIES_CSV, seed.SANCTIONED_CSV):
        assert (tmp_path / name).read_bytes() == (curated / name).read_bytes()
