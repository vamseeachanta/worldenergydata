from contextlib import contextmanager

from worldenergydata.bsee.data.loaders.api.well import WellData
from worldenergydata.bsee.data.loaders.block.router import BlockRouter
from worldenergydata.bsee.data.loaders.lease.router import LeaseRouter
from worldenergydata.bsee.data.production.router import ProductionRouter
from worldenergydata.bsee.data.refresh.data_refresh import DataRefresh


@contextmanager
def _name_switch(key):
    """Name the ``data.<key>`` switch when its input file is missing (#2506).

    ``well_data: true`` stopped with an empty ``FileNotFoundError`` and
    ``block_data: true`` with a bin folder path; neither named the switch.
    The BSEE binary data are not in git (``scripts/refresh_bsee_all.py``).
    """
    try:
        yield
    except FileNotFoundError as exc:
        detail = str(exc) or (repr(exc.filename) if exc.filename else "")
        raise FileNotFoundError(
            f"bsee data.{key} is true, but its input is missing"
            f"{': ' + detail if detail else ''}. Run scripts/refresh_bsee_all.py "
            f"or set data.{key} to false"
        ) from exc


class BSEEData:
    def __init__(self):
        self._production = ProductionRouter()
        self._block = BlockRouter()
        self._lease = LeaseRouter()
        self._well = WellData()
        self._data_refresh = DataRefresh()

    def router(self, cfg):
        cfg, _ = self._data_refresh.router(cfg)

        data_cfg = cfg.get("data", {})

        if data_cfg.get("block_data", True):
            with _name_switch("block_data"):
                cfg = self._block.router(cfg)

        well_data = []
        if data_cfg.get("well_data", True):
            with _name_switch("well_data"):
                cfg, well_data = self._well.router(cfg)

        cfg, production_data = self._production.router(cfg)

        if data_cfg.get("lease_data", True):
            cfg = self._lease.router(cfg)

        data = {"well_data": well_data, "production_data": production_data}

        return cfg, data
