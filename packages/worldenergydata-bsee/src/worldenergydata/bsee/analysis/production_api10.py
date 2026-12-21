# Standard library imports

# # # Third party imports
import pandas as pd

from worldenergydata.bsee.data.bsee_data import BSEEData
from worldenergydata.common.legacy.data import DateTimeUtility


class ProductionAPI10Analysis:

    def __init__(self):
        self._bsee_data = BSEEData()
        self._dtu = DateTimeUtility()

    def router(self, cfg, api12_production_data):
        self.prepare_production_data(cfg, api12_production_data)

        # api12_analysis.sort_values(by=['O_PROD_STATUS', 'WELL_LABEL'],
        #                                     ascending=[False, True],
        #                                     inplace=True)
        # api12_analysis.reset_index(inplace=True, drop=True)

    def prepare_production_data(self, cfg, api12_production_data):
        # Guard: if DataFrame is empty or None, return early without iterating.
        if api12_production_data is None or api12_production_data.empty:
            return
        if "COMPLETION_NAME" not in api12_production_data.columns:
            raise ValueError("api12_production_data missing COMPLETION_NAME column")

        # Iterate over completions in the provided production data and build
        # per-completion field-production summaries. Mirrors the legacy
        # ong_fd_components.prepare_production_data loop: for each completion
        # name, slice the DataFrame and feed it to the per-field aggregators.
        completion_name_list = api12_production_data.COMPLETION_NAME.unique()
        for completion_name in completion_name_list:
            df_temp = api12_production_data[
                api12_production_data.COMPLETION_NAME == completion_name
            ].copy()
            self.prepare_field_production_rate(df_temp, completion_name)
            self.prepare_field_production(df_temp, completion_name)

    def add_production_from_all_wells(self):
        # Third party imports
        import pandas as pd

        columns = self.output_data_field_production_rate_df.columns.tolist()
        columns.remove("PRODUCTION_DATETIME")
        self.output_data_field_production_rate_df[
            "TOTAL_DAILY_PRODUCTION_rate_BOPD"
        ] = self.output_data_field_production_rate_df[columns].sum(axis=1)

        columns = self.output_data_field_production_df.columns.tolist()
        columns.remove("PRODUCTION_DATETIME")
        self.output_data_field_production_df["Total_MONTLY_PRODUCTION_MMbbl"] = (
            self.output_data_field_production_df[columns].sum(axis=1) / 1000 / 1000
        )
        self.output_data_field_production_df["CUMULATIVE_MONTLY_PRODUCTION_MMbbl"] = (
            self.output_data_field_production_df[
                "Total_MONTLY_PRODUCTION_MMbbl"
            ].cumsum()
        )

        self.field_summary["Cummulative Production, MMbbls"] = {
            "PRODUCTION_DATETIME": self.output_data_field_production_df[
                "PRODUCTION_DATETIME"
            ].tolist(),
            "CUMULATIVE_MONTLY_PRODUCTION_MMbbl": self.output_data_field_production_df[
                "CUMULATIVE_MONTLY_PRODUCTION_MMbbl"
            ].tolist(),
        }

        self.production_summary_df = pd.DataFrame()
        self.production_summary_df["PRODUCTION_DATETIME"] = (
            self.output_data_field_production_rate_df["PRODUCTION_DATETIME"]
        )
        self.production_summary_df["Field NickName"] = self.cfg["custom_parameters"][
            "field_nickname"
        ]
        self.production_summary_df["BOEM_FIELDS"] = self.cfg["custom_parameters"][
            "boem_fields"
        ]
        self.production_summary_df["Production Rate, BOPD"] = (
            self.output_data_field_production_rate_df[
                "TOTAL_DAILY_PRODUCTION_rate_BOPD"
            ]
        )
        self.production_summary_df["CUMULATIVE_MONTLY_PRODUCTION_MMbbl"] = (
            self.output_data_field_production_df["CUMULATIVE_MONTLY_PRODUCTION_MMbbl"]
        )

    def prepare_field_production_rate(self, df_temp, df_column_label):
        self.output_data_field_production_rate_df = pd.DataFrame(
            columns=["PRODUCTION_DATETIME"]
        )

        field_production_rate_df = pd.DataFrame()
        field_production_rate_df["PRODUCTION_DATETIME"] = df_temp[
            "PRODUCTION_DATETIME"
        ].copy()
        field_production_rate_df[df_column_label] = df_temp["O_PROD_RATE_BOPD"].copy()
        self.output_data_field_production_rate_df = pd.merge(
            left=self.output_data_field_production_rate_df,
            right=field_production_rate_df,
            how="outer",
            left_on="PRODUCTION_DATETIME",
            right_on="PRODUCTION_DATETIME",
        )
        self.output_data_field_production_rate_df.sort_values(
            by=["PRODUCTION_DATETIME"], inplace=True
        )

    def prepare_field_production(self, df_temp, df_column_label):
        self.output_data_field_production_df = pd.DataFrame(
            columns=["PRODUCTION_DATETIME"]
        )

        field_production_df = pd.DataFrame()
        field_production_df["PRODUCTION_DATETIME"] = df_temp[
            "PRODUCTION_DATETIME"
        ].copy()
        field_production_df[df_column_label] = df_temp["MON_O_PROD_VOL"].copy()
        # Two wellbores can report under one completion name in the same month.
        # Sum them per month: dropping duplicate (month, volume) rows lost one
        # of two equal volumes.
        field_production_df = field_production_df.groupby(
            "PRODUCTION_DATETIME", as_index=False, sort=True
        )[df_column_label].sum(min_count=1)
        self.output_data_field_production_df = pd.merge(
            left=self.output_data_field_production_df,
            right=field_production_df,
            how="outer",
            left_on="PRODUCTION_DATETIME",
            right_on="PRODUCTION_DATETIME",
        )
        self.output_data_field_production_df.sort_values(
            by=["PRODUCTION_DATETIME"], inplace=True
        )
