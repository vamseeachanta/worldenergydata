import pandas as pd

from worldenergydata.bsee.data.bsee_data import BSEEData
from worldenergydata.bsee.data.utils.api_well_normalizer import (
    normalize_api_well_number,
)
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

        # Start a fresh pair of tables once per input, not once per completion.
        self.output_data_field_production_rate_df = pd.DataFrame()
        self.output_data_field_production_df = pd.DataFrame()
        data = api12_production_data
        api = next(
            (name for name in ("API_WELL_NUMBER", "API12") if name in data), None
        )
        if api:
            data = data.copy()
            data[api] = normalize_api_well_number(data[api])
            if data[api].isna().any() or data[api].eq("").any():
                raise ValueError(f"missing {api}: well identity not established")
            groups = data.groupby([api, "COMPLETION_NAME"], sort=False, dropna=False)
        else:
            groups = data.groupby("COMPLETION_NAME", sort=False, dropna=False)
        for key, rows in groups:
            label = f"{key[0]} / {key[1]}" if api else key
            self.prepare_field_production_rate(rows, label)
            self.prepare_field_production(rows, label)

    def add_production_from_all_wells(self):
        columns = self.output_data_field_production_rate_df.columns.tolist()
        columns.remove("PRODUCTION_DATETIME")
        self.output_data_field_production_rate_df[
            "TOTAL_DAILY_PRODUCTION_rate_BOPD"
        ] = self.output_data_field_production_rate_df[columns].sum(axis=1, skipna=False)

        columns = self.output_data_field_production_df.columns.tolist()
        columns.remove("PRODUCTION_DATETIME")
        self.output_data_field_production_df["Total_MONTLY_PRODUCTION_MMbbl"] = (
            self.output_data_field_production_df[columns].sum(axis=1, skipna=False)
            / 1000
            / 1000
        )
        self.output_data_field_production_df["CUMULATIVE_MONTLY_PRODUCTION_MMbbl"] = (
            self.output_data_field_production_df[
                "Total_MONTLY_PRODUCTION_MMbbl"
            ].cumsum(skipna=False)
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

    @staticmethod
    def _add_monthly_column(table, rows, source, label):
        """Collapse intervals before joining to prevent a many-to-many month join."""
        date = "PRODUCTION_DATETIME"
        monthly = rows.groupby(date, sort=True, dropna=False)[source].agg(
            lambda values: values.sum(skipna=False)
        )
        column = monthly.rename(label).reset_index()
        if table is None or table.empty:
            return column
        return table.merge(
            column, on=date, how="outer", sort=True, validate="one_to_one"
        )

    def prepare_field_production_rate(self, df_temp, df_column_label):
        self.output_data_field_production_rate_df = self._add_monthly_column(
            getattr(self, "output_data_field_production_rate_df", None),
            df_temp,
            "O_PROD_RATE_BOPD",
            df_column_label,
        )

    def prepare_field_production(self, df_temp, df_column_label):
        self.output_data_field_production_df = self._add_monthly_column(
            getattr(self, "output_data_field_production_df", None),
            df_temp,
            "MON_O_PROD_VOL",
            df_column_label,
        )
