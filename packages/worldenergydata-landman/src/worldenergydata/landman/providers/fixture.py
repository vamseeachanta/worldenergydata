"""Offline ownership search over the packaged synthetic county records (#924).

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
from ..models import InterestType, MineralOwnershipRecord
from ..validators import LandmanDataValidator

_TEXT = ("record_id", "state", "county", "legal_description", "owner_name")


def _county_key(county: str) -> str:
    key = county.strip().upper()
    return key[: -len(" COUNTY")] if key.endswith(" COUNTY") else key


class FixtureProvider:
    """Search ownership in a fixture-only JSON file; other operations refuse."""

    name = "fixture"
    operations = ("ownership",)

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

    def _criterion(self, criteria: Dict[str, Any], key: str, required: bool):
        value = criteria.get(key)
        if value is None and not required:
            return None
        checks = {
            "state": self.validator.validate_state_code,
            "county": self.validator.validate_county_name,
            "owner_name": self.validator.validate_owner_name,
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
                message=f"Provider 'fixture' cannot {name}: it holds ownership only",
                error_code="PROVIDER_OPERATION_UNSUPPORTED",
                details={
                    "provider": self.name,
                    "operation": name.removeprefix("search_"),
                    "supported": list(self.operations),
                },
            )

        return unsupported
