from worldenergydata.bsee.analysis.bsee_analysis import BSEEAnalysis
from worldenergydata.bsee.data.bsee_data import BSEEData
from worldenergydata.common.config_keys import META_KEYS, refuse_unknown_keys

# Keys of the offline (``data.source: csv``) workflow file; the engine checks
# the top level before it merges configuration and command-line options
# (#2506). Other bsee inputs (zip, bin, benchmark) are not checked.
TOP_LEVEL_KEYS = {
    "basename",
    "meta",
    "file_management",
    "default",
    "data",
    "analysis",
    "bsee",
}
# ``meta.mode: enhanced`` selects the enhanced data refresh.
CSV_META_KEYS = META_KEYS | {"mode"}
# ``apm`` and ``production`` are read when ``refresh`` is true; ``by_bin`` by
# the block loader.
_CSV_DATA = {
    "source",
    "refresh",
    "apm",
    "production",
    "well_data",
    "block_data",
    "lease_data",
    "production_data",
    "by_bin",
    "groups",
}
_CSV_GROUP = {"label", "api12", "bottom_block", "bottom_lease", "production"}
# allow_synthetic_production_dates: the labelled demonstration-date opt-in that
# BSEEAnalysis.add_production_dates_to_well_summary reads (review note on #2514).
_CSV_ANALYSIS = {"flag", "type", "allow_synthetic_production_dates"}

bsee_data = BSEEData()
bsee_analysis = BSEEAnalysis()


class bsee:
    def __init__(self):
        self._bsee_data = bsee_data
        self._bsee_analysis = bsee_analysis

    @staticmethod
    def _check_csv_keys(cfg):
        """Refuse a key the offline csv workflow does not read (#2506).

        The ``data`` and ``analysis`` sections are copied whole into the saved
        configuration, so a misspelled key appeared there and nowhere else.
        """
        data = cfg.get("data") or {}
        if data.get("source") != "csv":
            return
        refuse_unknown_keys(data, _CSV_DATA, "bsee data")
        for index, group in enumerate(data.get("groups") or []):
            refuse_unknown_keys(group, _CSV_GROUP, f"bsee data.groups[{index}]")
        refuse_unknown_keys(cfg.get("analysis"), _CSV_ANALYSIS, "bsee analysis")
        # The offline production analysis reads only the group production
        # files. ``production_data: false`` left nothing to analyse and stopped
        # with "TypeError: 'NoneType' object is not iterable" (#2506).
        analysis = cfg.get("analysis") or {}
        if (
            analysis.get("flag")
            and analysis.get("type") == "production"
            and not data.get("production_data", False)
        ):
            raise ValueError(
                "bsee data.production_data is false (or missing), but the csv "
                "production analysis reads the group production files; set "
                "data.production_data to true"
            )

    def router(self, cfg):
        self._check_csv_keys(cfg)
        basename = cfg["basename"]

        cfg[basename] = {}
        cfg[basename].update({"data": cfg.get("data", {}).copy()})
        cfg[basename].update({"analysis": cfg.get("analysis", {}).copy()})

        # The well-benchmark analytic self-loads its BSEE data (OGOR-A / WAR /
        # drilling) through the Lower-Tertiary orchestrator, so it bypasses the
        # generic per-group data router (which expects explicit well groups).
        analysis = cfg.get("analysis", {})
        if analysis.get("flag", False) and analysis.get("type") == "well_benchmark":
            return self._run_well_benchmark(cfg)

        if analysis.get("flag") and analysis.get("type") == "well_access_calibration":
            return self._run_well_access_calibration(cfg)

        cfg, data = bsee_data.router(cfg)
        cfg = bsee_analysis.router(cfg, data)

        return cfg

    def _run_well_benchmark(self, cfg):
        """Engine route for the saved LT well-benchmark analytic (#499)."""
        from worldenergydata.lower_tertiary.well_benchmark import (
            BenchmarkConfig,
            run_well_benchmark,
        )

        bench_cfg = BenchmarkConfig.from_mapping(cfg.get("benchmark", {}))
        df = run_well_benchmark(bench_cfg)
        cfg[cfg["basename"]]["well_benchmark"] = df
        return cfg

    def _run_well_access_calibration(self, cfg):
        """Build an evidence-qualified calibration before per-group routing."""
        from worldenergydata.bsee.analysis.well_access_calibration import (
            run_calibration,
        )

        result = run_calibration(cfg.get("well_access_calibration", {}))
        cfg[cfg["basename"]]["well_access_calibration"] = result
        return cfg
