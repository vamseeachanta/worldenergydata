# Standard library imports
import os
import tempfile
import zipfile
from urllib.parse import urlparse

import pandas as pd

# Third party imports
import requests

from worldenergydata.common.logging import get_logger

logger = get_logger(__name__)

CHUNK_BYTES = 1024 * 1024
# A guard against a wrong or endless response, not a BSEE limit. BSEE archives
# are over 100 MB.
MAX_ARCHIVE_BYTES = 1024 * 1024 * 1024


class ArchiveTooLargeError(ValueError):
    """The download is larger than the size cap."""


def _stream_to_file(response, target, url, max_bytes):
    """Copy the response body to ``target`` in chunks, up to ``max_bytes``."""
    received = 0
    for chunk in response.iter_content(chunk_size=CHUNK_BYTES):
        received += len(chunk)
        if received > max_bytes:
            raise ArchiveTooLargeError(
                f"Download from {url} is over the cap of {max_bytes} bytes"
            )
        target.write(chunk)
    target.seek(0)


class DownloadFromZipUrl:
    """
    A Focused Module for downloading raw data (delimit files) from zip urls.
    """

    def __init__(self):
        pass

    def router(self, cfg):

        urls = cfg["input"]["urls"]

        for url in urls:
            self.download_and_process_zip_url_data(url, cfg)

        return cfg

    def download_and_process_zip_url_data(self, url, cfg):

        # Extract the name from the URL
        base_name = os.path.basename(urlparse(url).path).replace(".zip", "")

        # The temporary file has no lasting name and is gone when the block ends,
        # whether it succeeds or fails.
        with tempfile.TemporaryFile() as archive:
            try:
                with requests.get(url, timeout=60, stream=True) as r:
                    r.raise_for_status()  # Check if the download was successful
                    _stream_to_file(r, archive, url, MAX_ARCHIVE_BYTES)
                z = zipfile.ZipFile(archive)
            except requests.exceptions.RequestException as e:
                logger.info(f"Request failed: {e}")
                return
            except zipfile.BadZipFile as e:
                logger.info(f"Failed to unzip file: {e}")
                return
            with z:
                self._write_members_as_csv(z, base_name, cfg)

    def _write_members_as_csv(self, z, base_name, cfg):
        result_folder = os.path.join(
            cfg["Analysis"]["result_folder"],
            "Data",
            "online_query_raw_data",
        )
        os.makedirs(result_folder, exist_ok=True)

        for member in z.namelist():
            if member.endswith("/"):
                continue
            csv_filename = (
                f"{base_name}_{os.path.splitext(os.path.basename(member))[0]}" + ".csv"
            )
            with z.open(member) as file:
                try:
                    df = pd.read_csv(
                        file, sep=",", encoding="ISO-8859-1", low_memory=False
                    )
                except Exception as e:
                    logger.info(f"Could not read {member} as CSV: {e}")
                    continue

                df.to_csv(os.path.join(result_folder, csv_filename), index=False)
