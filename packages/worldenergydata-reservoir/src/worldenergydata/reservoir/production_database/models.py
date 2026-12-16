"""Source-scoped identifiers and evidence for the production database.

Source IDs retain the catalog identities in data/data-source-catalog.yml;
regions follow production.unified.adapters. These are adapter-output mappings,
not assertions about regulator-native columns or dataset reuse rights.
"""

from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType

REGULATORS = MappingProxyType(
    {
        "bsee": ("bsee-data-center", "gom"),
        "eia": ("eia-api-v2", "eia_us"),
        "sodir": ("sodir-factpages", "ncs"),
        "nsta": ("uk-nsta-opendata", "ukcs"),
        "anp": ("brazil-anp-bdep", "brazil"),
        "cnh": ("mexico-cnh-sih", "mexico"),
        "rrc": ("texas-rrc", "texas"),
    }
)


def text_value(value: str, name: str) -> None:
    """Require substantive text without control characters."""
    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or any(ord(char) < 32 for char in value)
    ):
        raise ValueError(f"{name} must be nonempty text without controls")


@dataclass(frozen=True)
class Evidence:
    """Caller-supplied source snapshot; no status establishes engineering readiness.

    The digest identifies the caller's retained input bytes. This store does not
    retrieve those bytes or independently verify their rights or freshness.
    """

    source_id: str
    version: str
    sha256: str
    retrieved_at: str
    locator: str
    status: str

    def __post_init__(self):
        for name in ("source_id", "version", "sha256", "retrieved_at", "locator"):
            text_value(getattr(self, name), name)
        if self.source_id not in {source for source, _ in REGULATORS.values()}:
            raise ValueError("unknown source_id")
        # SHA-256 hexadecimal encoding has 64 characters; this is not a limit
        # on production data or an engineering acceptance criterion.
        if len(self.sha256) != 64 or any(
            char not in "0123456789abcdef" for char in self.sha256
        ):
            raise ValueError("sha256 must be 64 lowercase hexadecimal characters")
        timestamp = datetime.fromisoformat(self.retrieved_at.replace("Z", "+00:00"))
        if timestamp.tzinfo is None:
            raise ValueError("retrieved_at must include a timezone")
        if self.status not in {"synthetic", "unverified", "reported"}:
            raise ValueError("invalid evidence status")


@dataclass(frozen=True)
class Entity:
    """An explicitly identified field, facility, basin or play."""

    entity_id: str
    name: str
    kind: str

    def __post_init__(self):
        text_value(self.entity_id, "entity_id")
        text_value(self.name, "name")
        if self.kind not in {"field", "facility", "basin", "play"}:
            raise ValueError("invalid entity kind")
