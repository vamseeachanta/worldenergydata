"""Read only the primary BSEE table, preserving identifier text and row order."""

from csv import DictReader
from io import BytesIO, TextIOWrapper
from pathlib import PurePosixPath
from zipfile import ZipFile

import pandas as pd


class ArchiveProcessor:
    """Adapt a raw BSEE table mapper to the URL importers' in-memory interface."""

    def __init__(self, member, required, map_row, use_optimized):
        self.member = member
        self.required = required
        self.map_row = map_row
        self.use_optimized = use_optimized

    def process_zip_in_memory(self, zip_data):
        with ZipFile(BytesIO(zip_data)) as archive:
            matches = [
                name
                for name in archive.namelist()
                if PurePosixPath(name).name == self.member
            ]
            if len(matches) != 1:
                raise ValueError(f"Expected exactly one {self.member}")
            with archive.open(matches[0]) as stream:
                reader = DictReader(
                    TextIOWrapper(stream, encoding="latin-1"), strict=True
                )
                fields = [key.strip() for key in reader.fieldnames or []]
                if len(fields) != len(set(fields)) or not self.required.issubset(
                    fields
                ):
                    raise ValueError(f"Invalid columns in {self.member}")
                reader.fieldnames = fields
                records = []
                for index, row in enumerate(reader):
                    if None in row or None in row.values():
                        raise ValueError(f"Invalid row width in {self.member}")
                    records.extend(
                        self.map_row({k: v.strip() for k, v in row.items()}, index)
                    )

        # The parent CSV importers expect these names before normalization.
        frame = pd.DataFrame.from_records(records).rename(
            columns={
                "bsee_incident_id": "incident_id",
                "operator": "operator_name",
                "lease_number": "lease",
                "block_number": "block",
            }
        )
        return {self.member: frame}
