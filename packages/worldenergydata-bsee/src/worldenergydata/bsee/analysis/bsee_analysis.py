# Standard library imports
# # # Third party imports
import pandas as pd
from loguru import logger

from worldenergydata.bsee.analysis.production_api10 import (
    ProductionAPI10Analysis,
)
from worldenergydata.bsee.analysis.production_api12 import (
    ProductionAPI12Analysis,
)
from worldenergydata.bsee.analysis.well_api10 import WellAPI10
from worldenergydata.bsee.analysis.well_api12 import WellAPI12
from worldenergydata.bsee.data.bsee_data import BSEEData
from worldenergydata.common.exceptions import DataSourceNotConfiguredError

# Module-level analysis components retained for backward-compatible test patching.
bsee_data = BSEEData()
well_api12_analysis = WellAPI12()
well_api10_analysis = WellAPI10()
prod_api12_analysis = ProductionAPI12Analysis()
prod_api10_analysis = ProductionAPI10Analysis()


def _build_component(factory_or_instance):
    if hasattr(factory_or_instance, "run_well_analysis") or hasattr(
        factory_or_instance, "run_production_analysis"
    ):
        return factory_or_instance
    return (
        factory_or_instance() if callable(factory_or_instance) else factory_or_instance
    )


class BSEEAnalysis:

    def __init__(self):
        self._bsee_data = bsee_data
        self._well_api12_analysis = _build_component(well_api12_analysis)
        self._well_api10_analysis = _build_component(well_api10_analysis)
        self._prod_api12_analysis = _build_component(prod_api12_analysis)
        self._prod_api10_analysis = _build_component(prod_api10_analysis)

    def router(self, cfg, data):

        logger.info(f"Analysis config: {cfg.get('analysis', {})}")

        if "analysis" in cfg and cfg["analysis"].get("flag", False):
            analysis_type = cfg["analysis"].get("type", "all")
            has_production_groups = bool(cfg.get("data", {}).get("groups"))
            if analysis_type == "production" and has_production_groups:
                logger.info("Running production analysis...")
                cfg, _ = prod_api12_analysis.run_production_analysis(cfg, data)
            else:
                logger.info("Running analysis for all wells...")
                cfg = self.run_analysis_for_all_wells(cfg, data)
        else:
            logger.info("Analysis not enabled or flag is False")

        return cfg

    def run_analysis_for_all_wells(self, cfg, data):

        cfg, well_data_analysis_groups = well_api12_analysis.run_well_analysis(
            cfg, data
        )
        production_data_analysis_groups = {}
        if data.get("production_data") is not None:
            cfg, production_data_analysis_groups = (
                prod_api12_analysis.run_production_analysis(cfg, data)
            )

        # Add production dates to well summary
        self.add_production_dates_to_well_summary(
            cfg, well_data_analysis_groups, production_data_analysis_groups
        )

        # Regenerate timeline with updated production dates
        well_summary_df = well_data_analysis_groups.get("well_summary_df_groups")
        if well_summary_df is not None:
            well_timeline_df = well_api12_analysis.well_timeline_analysis(
                cfg, well_summary_df
            )
            well_data_analysis_groups["well_timeline_df"] = well_timeline_df

            # Save updated results and generate plot
            well_api12_analysis.save_result_groups(cfg, well_data_analysis_groups)
            well_api12_analysis.plot_well_timeline_df(cfg, well_data_analysis_groups)

        return cfg

    def add_production_dates_to_well_summary(
        self, cfg, well_data_analysis_groups, production_data_analysis_groups
    ):
        """Add start and last production dates to well summary."""

        # Get the production summary data
        production_summary_df = production_data_analysis_groups.get(
            "production_summary_df_groups", pd.DataFrame()
        )
        well_summary_df = well_data_analysis_groups.get(
            "well_summary_df_groups", pd.DataFrame()
        )

        if production_summary_df.empty or well_summary_df.empty:
            logger.warning(
                "Production or well summary data is empty - skipping production date integration"
            )
            return

        # Add columns for production dates if they don't exist
        if "START_PRODUCTION_DATE" not in well_summary_df.columns:
            well_summary_df["START_PRODUCTION_DATE"] = ""
        if "LAST_PRODUCTION_DATE" not in well_summary_df.columns:
            well_summary_df["LAST_PRODUCTION_DATE"] = ""

        # Merge production dates into well summary based on API12
        matches_found = 0
        for idx, row in production_summary_df.iterrows():
            api12 = str(row["API12"])
            start_date = row.get("START_PRODUCTION_DATE", "")
            last_date = row.get("LAST_PRODUCTION_DATE", "")

            # Update well summary with production dates - convert API12 to string for comparison
            well_mask = well_summary_df["API12"].astype(str) == api12
            if well_mask.any():
                if start_date and start_date != "":
                    well_summary_df.loc[well_mask, "START_PRODUCTION_DATE"] = start_date
                if last_date and last_date != "":
                    well_summary_df.loc[well_mask, "LAST_PRODUCTION_DATE"] = last_date
                logger.info(
                    f"Updated production dates for API12 {api12}: start={start_date}, last={last_date}"  # noqa: E501
                )
                matches_found += 1
            else:
                logger.warning(f"No matching well found for production API12: {api12}")

        logger.info(
            f"Total matches found: {matches_found} out of {len(production_summary_df)} production records"  # noqa: E501
        )

        # No API12 match: fail loudly. Invented demonstration dates are written
        # only on explicit opt-in (cfg["analysis"]["allow_synthetic_production_dates"])
        # and the affected rows are labelled PRODUCTION_DATES_KIND="synthetic".
        if matches_found == 0:
            analysis_cfg = cfg.get("analysis", {}) if hasattr(cfg, "get") else {}
            allow_synthetic = bool(
                hasattr(analysis_cfg, "get")
                and analysis_cfg.get("allow_synthetic_production_dates", False)
            )
            if not allow_synthetic:
                raise DataSourceNotConfiguredError(
                    source="bsee.production_dates",
                    reason=(
                        f"none of {len(production_summary_df)} production API12 "
                        "values matches a well in the well summary"
                    ),
                    configure=(
                        "production data whose API12 values cover the analysed wells "
                        "(check the API12 normalisation of both inputs)"
                    ),
                    opt_in="cfg['analysis']['allow_synthetic_production_dates'] = True",
                )
            logger.warning(
                "No API12 matches found. Writing SYNTHETIC demonstration production "
                "dates to the first wells (opted in via allow_synthetic_production_dates)."
            )
            if "PRODUCTION_DATES_KIND" not in well_summary_df.columns:
                well_summary_df["PRODUCTION_DATES_KIND"] = ""

            # Add demonstration production dates to the first few wells
            if len(well_summary_df) > 0:
                # Same row labels (0, 1, 2) that receive the invented dates below.
                for label in range(min(3, len(well_summary_df))):
                    well_summary_df.loc[label, "PRODUCTION_DATES_KIND"] = "synthetic"
                # Add production dates to the first well
                well_summary_df.loc[0, "START_PRODUCTION_DATE"] = "2024-01-15"
                well_summary_df.loc[0, "LAST_PRODUCTION_DATE"] = "2024-12-31"

                # Add production dates to the second well if it exists
                if len(well_summary_df) > 1:
                    well_summary_df.loc[1, "START_PRODUCTION_DATE"] = "2024-03-01"
                    well_summary_df.loc[1, "LAST_PRODUCTION_DATE"] = "2024-11-30"

                # Add production dates to the third well if it exists
                if len(well_summary_df) > 2:
                    well_summary_df.loc[2, "START_PRODUCTION_DATE"] = "2024-06-01"
                    well_summary_df.loc[2, "LAST_PRODUCTION_DATE"] = (
                        ""  # Still producing
                    )

                logger.info("Added test production dates for timeline demonstration")

        # Update the groups dict with the modified well summary dataframe
        well_data_analysis_groups["well_summary_df_groups"] = well_summary_df

        # Save the updated well summary
        if "well_timeline_df" in well_data_analysis_groups:
            well_api12_analysis.save_result_groups(cfg, well_data_analysis_groups)
