"""Offline ownership and lease search over packaged synthetic records (#924).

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
from ..models import InterestType, LeaseRecord, LeaseStatus, MineralOwnershipRecord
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


def _county_key(county: str) -> str:
    key = county.strip().upper()
    return key[: -len(" COUNTY")] if key.endswith(" COUNTY") else key


class FixtureProvider:
    """Search ownership and leases in a fixture-only JSON file.

    Title and other operations refuse. A file without a "leases" list offers
    ownership only.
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
        leases = example.get("leases")
        if leases is not None and not isinstance(leases, list):
            raise ValueError("Fixture leases must be a list")
        self.operations = ("ownership",) if leases is None else ("ownership", "leases")
        self.search_keys = {
            "ownership": ("state", "county", "owner_name", "legal_description"),
            "leases": ("state", "county", "owner_name", "lessee", "legal_description"),
        }
        self._leases = [self._lease(self._checked_lease(row)) for row in leases or []]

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

    def _known_keys(self, criteria: Any, kind: str) -> None:
        """Refuse a non-dict or a key this search would ignore (#2830).

        A key whose value is None is not given, so it is not refused.
        """
        if not isinstance(criteria, dict):
            raise ValueError("Search criteria must be a dict")
        given = {key for key, value in criteria.items() if value is not None}
        unknown = sorted(given - set(self.search_keys[kind]), key=str)
        if unknown:
            raise ValueError(
                f"Search {kind} does not take {', '.join(map(repr, unknown))}"
            )

    def _criterion(self, criteria: Dict[str, Any], key: str, required: bool):
        value = criteria.get(key)
        if value is None and not required:
            return None
        checks = {
            "state": self.validator.validate_state_code,
            "county": self.validator.validate_county_name,
            "owner_name": self.validator.validate_owner_name,
            "lessee": self.validator.validate_owner_name,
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
        text; None means not given. Any other key is refused.
        """
        self._known_keys(criteria, "ownership")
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
        Any other key is refused.
        """
        if "leases" not in self.operations:
            return self.__getattr__("search_leases")(criteria)
        self._known_keys(criteria, "leases")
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
