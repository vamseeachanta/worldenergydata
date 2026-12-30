# Standard library imports
import os
import re
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

# Third party imports
import pandas as pd
from assetutilities.common.yml_utilities import WorkingWithYAML  # noqa
from assetutilities.modules.zip_utilities.zip_files_to_dataframe import ZipFilestoDf
from loguru import logger

from worldenergydata.bsee.analysis.annual_duration_summary import _label
from worldenergydata.bsee.data.ogor import (
    OGOR_COLUMN_NAMES,
    read_ogor_records,
    read_ogor_table,
)
from worldenergydata.bsee.data.production_duplicates import (
    OGOR_RECORD_KEY,
    check_production_duplicates,
)
from worldenergydata.bsee.data.scrapers.bsee_web import BSEEWebScraper
from worldenergydata.bsee.data.utils.api_well_normalizer import (
    normalize_api_well_number,
    select_by_api,
)
from worldenergydata.common.validation.rules import CommonRules


class GetProdDataFromZip:
    def __init__(self):
        self._wwy = WorkingWithYAML()
        self._zip_files_to_df = ZipFilestoDf()

    def router(self, cfg):
        """Orchestrate the production data pipeline: download → extract → convert.

        Steps:
          1. Download ZIP from BSEE (if zip dir is empty or force_download set)
          2. Convert ZIP contents to binary (.bin) pickle files

        Args:
            cfg: Configuration dict with parameters.filepath.production.{zip,bin}

        Returns:
            dict with pipeline status and file counts
        """
        zip_dir = self._resolve_path(cfg, "zip")
        bin_dir = self._resolve_path(cfg, "bin")

        # Download if zip dir is empty or force_download is set
        force = cfg.get("force_download", False)
        zip_files = (
            [f for f in os.listdir(zip_dir) if f.endswith(".zip")]
            if os.path.exists(zip_dir)
            else []
        )
        if not zip_files or force:
            logger.info("Downloading production data from BSEE...")
            zip_bytes = self.download_zip_data(cfg)
            if zip_bytes:
                zip_files = [f for f in os.listdir(zip_dir) if f.endswith(".zip")]
            else:
                logger.error("Download failed — no ZIP data received")
                return {"status": "error", "reason": "download_failed"}

        # Convert ZIP → binary
        logger.info("Converting ZIP data to binary format...")
        self.save_zip_data_to_binary(cfg)

        bin_files = [f for f in os.listdir(bin_dir) if f.endswith(".bin")]
        logger.info(
            "Pipeline complete: %d ZIP → %d BIN files", len(zip_files), len(bin_files)
        )
        return {
            "status": "complete",
            "zip_count": len(zip_files),
            "bin_count": len(bin_files),
            "bin_dir": bin_dir,
        }

    def download_zip_data(self, cfg):
        """Download production ZIP from BSEE into memory and save to zip dir.

        Uses BSEEWebScraper for streaming download with retry logic.

        Args:
            cfg: Configuration dict with parameters.filepath.production.zip

        Returns:
            bytes of the ZIP file, or None if download failed
        """
        scraper = BSEEWebScraper()
        zip_bytes = scraper.download_zip_to_memory(
            url=BSEEWebScraper.URLS["production"],
            data_type="production",
        )
        if not zip_bytes:
            return None

        # Save to configured zip directory
        zip_dir = self._resolve_path(cfg, "zip")
        os.makedirs(zip_dir, exist_ok=True)
        output_path = os.path.join(zip_dir, "ProductionRawData.zip")
        with open(output_path, "wb") as f:
            f.write(zip_bytes)
        logger.info("ZIP saved to %s (%d bytes)", output_path, len(zip_bytes))

        return zip_bytes

    def _resolve_path(self, cfg, key):
        """Resolve a production zip or bin directory (Path or nonblank text)."""
        raw_path = cfg["parameters"]["filepath"]["production"][key]
        if not isinstance(raw_path, Path):
            _label(raw_path, key)
        # If path already exists as-is (direct path), use it
        if os.path.exists(raw_path):
            return raw_path
        # Otherwise try library resolution
        try:
            library_file_cfg = {
                "filepath": raw_path,
                "library_name": "worldenergydata",
            }
            resolved = self._wwy.get_library_filepath(
                library_file_cfg, src_relative_location_flag=False
            )
            return resolved
        except Exception:
            return raw_path

    def save_zip_data_to_binary(self, cfg):
        """Convert a batch of local OGOR-A ZIPs with no conflicting records.

        cfg is a mapping with parameters.filepath.production.zip and .bin
        directories (Path or nonblank path text). Read OGOR-A text members
        and trusted local binaries with read_ogor_records. Annual archives
        must contain only their named year. Rolling files may span years.
        Rebuild overlapping files together if a numeric legacy key could
        represent a text identifier in another row.
        """
        source = Path(self._resolve_path(cfg, "zip"))
        if not source.is_dir():
            raise FileNotFoundError(f"The folder '{source}' does not exist.")
        target = Path(self._resolve_path(cfg, "bin"))
        target.mkdir(parents=True, exist_ok=True)

        # Validate the entire batch before replacing any previous year's data.
        # Stage on the destination filesystem for atomic replacement per file.
        with TemporaryDirectory(dir=target) as staging:
            staged = {}
            months_by_path = {}
            for archive in sorted(source.iterdir()):
                if archive.suffix.lower() != ".zip":
                    continue
                if archive.stem.lower() == "mv_productiondata":
                    raise ValueError("Lease production is not OGOR-A well production")
                with ZipFile(archive) as zf:
                    parts = [
                        read_ogor_records(zf.read(member))
                        for member in zf.infolist()
                        if member.filename.lower().endswith((".txt", ".csv"))
                    ]
                if not parts:
                    raise ValueError(f"No OGOR-A text members in {archive.name}")
                frame = check_production_duplicates(
                    pd.concat(parts, ignore_index=True),
                    OGOR_RECORD_KEY,
                    source=archive.name,
                )
                months = set(frame["PRODUCTION_DATE"].unique())
                annual = re.fullmatch(r"ogora([0-9]{4})delimit", archive.stem.lower())
                if annual and any(month // 100 != int(annual[1]) for month in months):
                    raise ValueError(f"Wrong production year in {archive.name}")
                path = Path(staging) / (archive.stem + ".bin")
                frame.to_pickle(path)
                staged[target / path.name] = path
                months_by_path[path] = months

            if not staged:
                return

            # Compare the files a query will see, excluding superseded versions.
            # Keep only shared months in memory across files. The historical
            # loader's positional reads do not normalize API and measure types.
            for path in target.glob("*.bin"):
                if path in staged or path.name.lower() == "mv_productiondata.bin":
                    continue
                frame = check_production_duplicates(
                    read_ogor_records(path), source=f"OGOR-A cache {path.name}"
                )
                months_by_path[path] = set(frame["PRODUCTION_DATE"].unique())

            counts = Counter(m for months in months_by_path.values() for m in months)
            shared = {m for m, count in counts.items() if count > 1}
            if shared:
                overlap = []
                for path, months in months_by_path.items():
                    if months & shared:
                        frame = read_ogor_table(path)
                        overlap.append(frame.loc[frame["PRODUCTION_DATE"].isin(shared)])
                check_production_duplicates(
                    read_ogor_records(pd.concat(overlap, ignore_index=True)),
                    source="OGOR-A cache",
                )
            for destination, path in staged.items():
                path.replace(destination)

    def get_production_data_by_wellapi12(self, cfg, api12):
        try:
            folder_path = self._resolve_folder_path(cfg)
            api12_dataframes = self._process_zip_files(folder_path, api12)

            output_file = os.path.join(
                cfg["Analysis"]["result_folder"], "Data", f"prod_raw_api12_{api12}.csv"
            )
            for api12, df in api12_dataframes.items():
                try:
                    df.to_csv(output_file, index=False)
                    logger.info(f"API {api12} Matched rows written to {output_file}.")
                except Exception as e:
                    logger.error(f"Error writing to output file {output_file}: {e}")

            dataframe = pd.DataFrame()
            if len(api12_dataframes) == 1:
                dataframe = next(iter(api12_dataframes.values()))

            logger.info(f"Getting production data for API12: {api12} ... COMPLETE")
            return dataframe

        except KeyError as ke:
            logger.error(f"Missing key in configuration: {ke}")
            raise
        except FileNotFoundError as fnfe:
            logger.error(f"File not found: {fnfe}")
            raise
        except Exception as e:
            logger.error(f"An unexpected error occurred: {e}")
            raise

    def _resolve_folder_path(self, cfg):
        folder_path = self._resolve_path(cfg, "zip")
        if not os.path.exists(folder_path):
            raise FileNotFoundError(f"The folder '{folder_path}' does not exist.")
        return folder_path

    def _process_zip_files(self, folder_path, api12):
        api12_dataframes = {}
        for file_name in os.listdir(folder_path):
            file_path = os.path.join(folder_path, file_name)
            df = self._load_dataframe_from_zip(file_path, OGOR_COLUMN_NAMES)

            if "API_WELL_NUMBER" not in df.columns:
                logger.warning(
                    f"Skipping {file_name}: 'API_WELL_NUMBER' column not found."
                )
                continue

            matching_rows = select_by_api(df, api12)

            if not matching_rows.empty:
                columns = ["API_WELL_NUMBER"] + [
                    col for col in matching_rows.columns if col != "API_WELL_NUMBER"
                ]
                matching_rows = matching_rows[columns]

                if api12 not in api12_dataframes:
                    api12_dataframes[api12] = matching_rows
                else:
                    api12_dataframes[api12] = pd.concat(
                        [api12_dataframes[api12], matching_rows], ignore_index=True
                    )

                logger.debug(
                    f"Production data found for API {api12} in file {file_name}."
                )
            else:
                logger.debug(
                    f"Production data NOT found for API {api12} in file {file_name}."
                )

        # PRO-140: exact copies across archives are dropped and counted;
        # the same record key with different values raises.
        return {
            api: check_production_duplicates(
                frame, OGOR_RECORD_KEY, source=f"OGOR-A zip rows for API {api}"
            )
            for api, frame in api12_dataframes.items()
        }

    def _load_dataframe_from_zip(self, file_path, column_names):
        cfg_zip_utilities = {
            "zip_utilities": {
                "technique": "zip_files_to_df",
                "file_name": file_path,
                "column_names": column_names,
                "nrows": None,
            }
        }
        df_dict = self._zip_files_to_df.zip_file_to_dataframe(cfg_zip_utilities)
        _, df = list(df_dict.items())[0]
        return df

    def get_data_by_api12_array(self, cfg, api12_array):
        """Read trusted well bins for a nonempty sequence of API12 identifiers.

        cfg supplies parameters.filepath.production.bin as a Path or nonblank
        path text. Accept 12-digit text or equivalent integral numbers.
        Reject ambiguous legacy keys before returning any matching records.
        """
        if not pd.api.types.is_list_like(api12_array):
            raise ValueError("Expected a sequence of production APIs")
        api12_array = list(api12_array)
        wanted = normalize_api_well_number(pd.Series(api12_array, dtype=object))
        if (
            wanted.empty
            or not wanted.str.fullmatch(
                CommonRules.api_number_12().pattern, na=False
            ).all()
        ):
            raise ValueError("Expected 12-digit production APIs")

        folder = Path(self._resolve_path(cfg, "bin"))
        matches = []
        for path in sorted(folder.glob("*.bin")):
            if path.name.lower() == "mv_productiondata.bin":
                continue
            df = read_ogor_table(path)
            matches.append(df.loc[df["API_WELL_NUMBER"].isin(wanted)])
        if not matches:
            raise FileNotFoundError(f"No OGOR-A well production binaries in {folder}")
        df_api12_array = pd.concat(matches, ignore_index=True)

        # PRO-140: a record repeated across the yearly bins would be summed
        # twice; exact copies are dropped and counted, conflicts raise.
        if not df_api12_array.empty:
            df_api12_array = check_production_duplicates(
                read_ogor_records(df_api12_array),
                OGOR_RECORD_KEY,
                source="OGOR-A bin rows",
            )

        # Filter the DataFrame based on the API12 value
        api12_dataframes = {}
        for api12 in api12_array:
            df_api12 = select_by_api(df_api12_array, api12).copy()
            api12_dataframes[api12] = df_api12

        return api12_dataframes
