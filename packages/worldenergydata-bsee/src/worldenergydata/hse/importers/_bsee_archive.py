"""Read only the primary BSEE table, preserving identifier text and row order."""

import hashlib
import json
from csv import DictReader
from io import BytesIO, TextIOWrapper
from pathlib import PurePosixPath
from zipfile import ZipFile

import pandas as pd


class ArchiveProcessor:
    """Adapt a raw BSEE table mapper to the URL importers' in-memory interface."""

    def __init__(self, member, required, map_row, use_optimized, *, identity_fields):
        """Bind a primary member, required headers, row mapper and ordered key columns."""
        self.identity_fields = identity_fields
        self.member = member
        self.required = required
        self.map_row = map_row
        self.use_optimized = use_optimized

    def process_zip_in_memory(self, zip_data: bytes):
        """Read ZIP bytes containing one Windows-1252 CSV with the configured headers.

        Keep source order for callers. Only identity columns, in declared order,
        contribute to the mapper's numeric suffix. The date, lease or operator
        code and INC category remain visible in the composite ID.
        """
        if not isinstance(zip_data, bytes):
            raise TypeError("Expected BSEE ZIP bytes")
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
                    TextIOWrapper(stream, encoding="cp1252"), strict=True
                )
                fields = [key.strip() for key in reader.fieldnames or []]
                if len(fields) != len(set(fields)) or not self.required.issubset(
                    fields
                ):
                    raise ValueError(f"Invalid columns in {self.member}")
                reader.fieldnames = fields
                records = []
                for row in reader:
                    if None in row or None in row.values():
                        raise ValueError(f"Invalid row width in {self.member}")
                    row = {k: v.strip() for k, v in row.items()}
                    # Preserve the original byte-for-byte Latin-1 identity even
                    # when a Windows punctuation byte now renders as an en dash.
                    key = [
                        row.get(field, "").encode("cp1252").decode("latin-1")
                        for field in self.identity_fields
                    ]
                    # Seven bytes need at most 17 decimal digits, keeping even
                    # COMP_SHUTIN IDs within the 50-character database column.
                    digest = hashlib.sha256(json.dumps(key).encode()).digest()
                    suffix = int.from_bytes(digest[:7], "big")
                    records.extend(self.map_row(row, suffix))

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
