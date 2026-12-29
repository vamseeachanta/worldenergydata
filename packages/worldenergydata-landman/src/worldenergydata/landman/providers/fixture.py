"""Offline ownership, lease and title search over packaged synthetic records.

(#924)

The records are synthetic examples, not county records or title conclusions.
The provider runs only when asked for by name; "auto" never picks it.
"""

import json
from dataclasses import replace
from datetime import date
from importlib.resources import files
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..exceptions import ProviderError
from ..models import (
    InterestType,
    LeaseRecord,
    LeaseStatus,
    MineralOwnershipRecord,
    RecordType,
    TitleRecord,
)
from ..validators import LandmanDataValidator

_TEXT = ("record_id", "state", "county", "legal_description", "owner_name")
_LEASE_TEXT = ("lease_id", "state", "county", "legal_description", "lessor", "lessee")
_LEASE_FIELDS = _LEASE_TEXT + (
    "effective_date",
    "expiration_date",
    "primary_term_years",
    "royalty_rate",
    "gross_acres",
    "status",
    "instrument_number",
    "recorded_date",
    "notes",
)
_TITLE_TEXT = (
    "document_id",
    "state",
    "county",
    "legal_description",
    "grantor",
    "grantee",
)
_TITLE_OPTIONAL = ("instrument_number", "book", "page", "reservations", "notes")
_TITLE_DATES = ("execution_date", "recorded_date")
_TITLE_FIELDS = (
    _TITLE_TEXT + _TITLE_OPTIONAL + _TITLE_DATES + ("record_type", "minerals_included")
)


def _county_key(county: str) -> str:
    key = county.strip().upper()
    return key[: -len(" COUNTY")] if key.endswith(" COUNTY") else key


class FixtureProvider:
    """Search ownership, leases and titles in a fixture-only JSON file.

    Other operations refuse. A file offers leases only with a "leases" list
    and title only with a "titles" list.
    """

    name = "fixture"

    def __init__(self, path: Optional[Path] = None):
        self.validator = LandmanDataValidator()
        source = path or files("worldenergydata.landman.fixtures").joinpath(
            "county_records_v1.json"
        )
        example = json.loads(source.read_bytes())
        if not isinstance(example, dict) or example.get("mode") != "fixture-only":
            raise ValueError("Not a fixture-only file")
        rows = example.get("records")
        if not isinstance(rows, list) or not rows:
            raise ValueError("Fixture file has no records")
        try:
            self._records = [self._record(self._checked(row)) for row in rows]
        except TypeError as exc:  # a field the record model does not have
            raise ValueError(f"Bad fixture record: {exc}") from exc
        leases, titles = example.get("leases"), example.get("titles")
        for kind, rows in (("leases", leases), ("titles", titles)):
            if rows is not None and not isinstance(rows, list):
                raise ValueError(f"Fixture {kind} must be a list")
        self.operations = ("ownership",) + ("leases",) * (leases is not None)
        self.operations += ("title",) * (titles is not None)
        self._leases = [self._lease(self._checked_lease(row)) for row in leases or []]
        self._titles = [self._title(row) for row in titles or []]

    def _checked(self, row: Any) -> Dict[str, Any]:
        if not isinstance(row, dict):
            raise ValueError("Fixture record is not an object")
        for key in _TEXT:
            if not isinstance(row.get(key), str):
                raise ValueError(f"Fixture record needs text '{key}'")
        ok, errors = self.validator.validate_ownership_record(row)
        ok_gross, error = self.validator.validate_acreage(row.get("gross_acres"))
        if not (ok and ok_gross):
            raise ValueError(
                f"Bad fixture record {row['record_id']}: {errors or error}"
            )
        return row

    def _checked_lease(self, row: Any) -> Dict[str, Any]:
        """Accept a lease of text fields, a decimal royalty 0 to 0.5 (0.1875 is
        3/16), whole term years 1 to 99, acres above 0 to 1,000,000, a known
        status and ISO dates (null means no date); booleans, other non-text
        dates and unknown fields are refused."""
        if not isinstance(row, dict) or set(row) - set(_LEASE_FIELDS):
            raise ValueError(f"Bad fixture lease fields: {row!r}")
        for key in _LEASE_TEXT:
            if not isinstance(row.get(key), str) or not row[key].strip():
                raise ValueError(f"Fixture lease needs text '{key}'")
        errors = [
            f"{key} must be text"
            for key in ("instrument_number", "notes")
            if key in row and not isinstance(row[key], str)
        ]
        limits = (("royalty_rate", 1), ("primary_term_years", 99), ("gross_acres", 1e6))
        for key, top in limits:
            value = row.get(key, 0)  # a percentage royalty (18.75) is refused
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                errors.append(f"{key} must be a number")
            elif value > top:
                errors.append(f"{key} {value} is above {top}")
        errors += self.validator.validate_lease_record(row)[1]
        for key, check in (
            ("county", self.validator.validate_county_name),
            ("gross_acres", self.validator.validate_acreage),
        ):
            ok, error = check(row.get(key))
            errors += [] if ok else [f"{key}: {error}"]
        if errors:
            raise ValueError(f"Bad fixture lease {row['lease_id']}: {errors}")
        return row

    def _criterion(self, criteria: Dict[str, Any], key: str, required: bool):
        value = criteria.get(key)
        if value is None and not required:
            return None
        checks = {
            "state": self.validator.validate_state_code,
            "county": self.validator.validate_county_name,
            "owner_name": self.validator.validate_owner_name,
            "lessee": self.validator.validate_owner_name,
            "grantor": self.validator.validate_owner_name,
            "grantee": self.validator.validate_owner_name,
            "document_number": self.validator.validate_document_number,
            "legal_description": self.validator.validate_legal_description,
        }
        ok, error = (
            checks[key](value) if isinstance(value, str) else (False, "not text")
        )
        if not ok:
            raise ValueError(f"Search {key} {value!r} refused: {error}")
        return " ".join(value.upper().split())

    def search_ownership(
        self, criteria: Dict[str, Any]
    ) -> List[MineralOwnershipRecord]:
        """Return records matching state and county, owner text, legal description.

        state and county are required text; owner_name (contained in the owner)
        and legal_description (equal ignoring case and spacing) are optional
        text; None means not given.
        """
        if not isinstance(criteria, dict):
            raise ValueError("Search criteria must be a dict")
        state = self._criterion(criteria, "state", True)
        county = _county_key(self._criterion(criteria, "county", True))
        owner = self._criterion(criteria, "owner_name", False)
        legal = self._criterion(criteria, "legal_description", False)
        found = []
        for rec in self._records:
            if (rec.state.upper(), _county_key(rec.county)) != (state, county):
                continue
            if owner and owner not in rec.owner_name.upper():
                continue
            if legal and legal != " ".join(rec.legal_description.upper().split()):
                continue
            found.append(replace(rec, raw_data=dict(rec.raw_data)))
        return found

    def search_leases(self, criteria: Dict[str, Any]) -> List[LeaseRecord]:
        """Return leases matching state and county, lessor, lessee, legal text.

        state and county are required text; owner_name (contained in the
        lessor), lessee (contained in the lessee) and legal_description (equal
        ignoring case and spacing) are optional text; None means not given.
        """
        if "leases" not in self.operations:
            return self.__getattr__("search_leases")(criteria)
        if not isinstance(criteria, dict):
            raise ValueError("Search criteria must be a dict")
        state = self._criterion(criteria, "state", True)
        county = _county_key(self._criterion(criteria, "county", True))
        lessor = self._criterion(criteria, "owner_name", False)
        lessee = self._criterion(criteria, "lessee", False)
        legal = self._criterion(criteria, "legal_description", False)
        found = []
        for lease in self._leases:
            if (lease.state.upper(), _county_key(lease.county)) != (state, county):
                continue
            if lessor and lessor not in lease.lessor.upper():
                continue
            if lessee and lessee not in lease.lessee.upper():
                continue
            if legal and legal != " ".join(lease.legal_description.upper().split()):
                continue
            found.append(replace(lease, raw_data=dict(lease.raw_data)))
        return found

    def search_title(self, criteria: Dict[str, Any]) -> List[TitleRecord]:
        """Return deeds matching state and county, owner, grantor, grantee,
        legal text and document number.

        state and county are required text; owner_name (contained in the
        grantor or the grantee), grantor and grantee (contained in the name),
        legal_description (equal ignoring case and spacing) and
        document_number (equal to document_id or instrument_number, ignoring
        case) are optional text; None means not given.
        """
        if "title" not in self.operations:
            return self.__getattr__("search_title")(criteria)
        if not isinstance(criteria, dict):
            raise ValueError("Search criteria must be a dict")
        state = self._criterion(criteria, "state", True)
        county = _county_key(self._criterion(criteria, "county", True))
        owner = self._criterion(criteria, "owner_name", False)
        grantor = self._criterion(criteria, "grantor", False)
        grantee = self._criterion(criteria, "grantee", False)
        legal = self._criterion(criteria, "legal_description", False)
        number = self._criterion(criteria, "document_number", False)
        found = []
        for deed in self._titles:
            numbers = (deed.document_id.upper(), (deed.instrument_number or "").upper())
            if (deed.state.upper(), _county_key(deed.county)) != (state, county):
                continue
            parties = (deed.grantor.upper(), deed.grantee.upper())
            if owner and not any(owner in party for party in parties):
                continue
            if grantor and grantor not in deed.grantor.upper():
                continue
            if grantee and grantee not in deed.grantee.upper():
                continue
            if legal and legal != " ".join(deed.legal_description.upper().split()):
                continue
            if number and number not in numbers:
                continue
            found.append(replace(deed, raw_data=dict(deed.raw_data)))
        return found

    def _title(self, row: Any) -> TitleRecord:
        """Accept a deed of text fields, a known record_type, a true/false
        minerals_included and ISO dates from 1800 (null means no date), recorded
        on or after execution; consideration (no currency basis), other
        non-text values and unknown fields are refused."""
        if not isinstance(row, dict) or set(row) - set(_TITLE_FIELDS):
            raise ValueError(f"Bad fixture title fields: {row!r}")
        for key in _TITLE_TEXT:
            if not isinstance(row.get(key), str) or not row[key].strip():
                raise ValueError(f"Fixture title needs text '{key}'")
        fields = dict(row, provider=self.name, raw_data=dict(row))
        try:
            ok, error = self.validator.validate_county_name(row["county"])
            if not ok:
                raise ValueError(f"county: {error}")
            for key in _TITLE_OPTIONAL:
                if key in row and not isinstance(row[key], str):
                    raise ValueError(f"{key} must be text")
            if not isinstance(row.get("minerals_included", True), bool):
                raise ValueError("minerals_included must be true or false")
            fields["record_type"] = RecordType(row.get("record_type"))
            for key in _TITLE_DATES:
                if row.get(key) is not None:  # only null means no date
                    fields[key] = date.fromisoformat(row[key])
                    ok, error = self.validator.validate_date_range(row[key])
                    if not ok or len(row[key]) != 10:
                        raise ValueError(f"{key}: {error or 'not YYYY-MM-DD'}")
            executed, recorded = (fields.get(key) for key in _TITLE_DATES)
            if executed and recorded and recorded < executed:
                raise ValueError("recorded_date is before execution_date")
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Bad fixture title {row['document_id']}: {exc}") from exc
        return TitleRecord(**fields)

    def _lease(self, row: Dict[str, Any]) -> LeaseRecord:
        fields = dict(row, provider=self.name, raw_data=dict(row))
        try:
            fields["status"] = LeaseStatus(row.get("status", "unknown"))
            for key in ("effective_date", "expiration_date", "recorded_date"):
                if row.get(key) is not None:  # only null means no date
                    fields[key] = date.fromisoformat(row[key])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Bad fixture lease {row['lease_id']}: {exc}") from exc
        return LeaseRecord(**fields)

    def _record(self, row: Dict[str, Any]) -> MineralOwnershipRecord:
        fields = dict(row, provider=self.name, raw_data=dict(row))
        fields["interest_type"] = InterestType(row.get("interest_type", "unknown"))
        for key in ("effective_date", "recorded_date"):
            if row.get(key):
                fields[key] = date.fromisoformat(row[key])
        return MineralOwnershipRecord(**fields)

    def __getattr__(self, name: str):
        if not name.startswith("search_"):
            raise AttributeError(name)

        def unsupported(*args, **kwargs):
            raise ProviderError(
                message=(
                    f"Provider 'fixture' cannot {name}: it holds "
                    f"{' and '.join(self.operations)} only"
                ),
                error_code="PROVIDER_OPERATION_UNSUPPORTED",
                details={
                    "provider": self.name,
                    "operation": name.removeprefix("search_"),
                    "supported": list(self.operations),
                },
            )

        return unsupported
