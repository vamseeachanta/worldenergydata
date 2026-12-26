# ABOUTME: Main Landman module router implementation following established patterns
# ABOUTME: Orchestrates mineral ownership and lease data collection from multiple providers

"""
Main Landman module router implementation.

This module follows the established architectural pattern to provide a consistent
interface for mineral ownership and lease data collection within the WorldEnergyData framework.
"""

import logging
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from .exceptions import LandmanError
from .exceptions import ProviderError as LandmanProviderError
from .models import LeaseRecord, OwnerSearchResult, TitleRecord
from .validators import US_STATE_CODES, LandmanDataValidator


class LandmanValidationError(LandmanError):
    """Validation error for Landman module."""

    default_code = "LANDMAN_VALIDATION_ERROR"

    @classmethod
    def invalid_state_code(cls, state_code: str) -> "LandmanValidationError":
        """Create error for invalid state code."""
        return cls(
            message=f"Invalid state code: {state_code}",
            error_code="LANDMAN_INVALID_STATE",
            details={"state_code": state_code},
        )

    @classmethod
    def invalid_legal_description(
        cls, legal_description: str, reason: str = ""
    ) -> "LandmanValidationError":
        """Create error for invalid legal description."""
        msg = f"Invalid legal description: {legal_description}"
        if reason:
            msg += f" - {reason}"
        return cls(
            message=msg,
            error_code="LANDMAN_INVALID_LEGAL_DESC",
            details={"legal_description": legal_description},
        )


logger = logging.getLogger(__name__)


class Landman:
    """
    Main Landman module class implementing the router pattern.

    This class orchestrates mineral ownership and lease data collection from
    multiple providers including public county records and commercial services.
    """

    # Valid data types for Landman module
    VALID_DATA_TYPES = [
        "ownership",
        "leases",
        "title",
        "deeds",
        "mortgages",
        "assignments",
        "all",
    ]

    # Provider names the configuration accepts. A name here is not a working
    # provider: see IMPLEMENTED_PROVIDERS.
    VALID_PROVIDERS = [
        "county_records",  # Public county clerk records
        "drillinginfo",  # Enverus/DrillingInfo (subscription)
        "txdir",  # Texas Direct (subscription)
        "ogorgs",  # Oil & Gas OGS
        "fixture",  # Packaged synthetic records, ownership and leases, offline
        "auto",  # Auto-select best available
    ]

    # Providers that can search ownership, lease and title records. There are
    # none yet (#924). "auto" picks the first one listed here.
    IMPLEMENTED_PROVIDERS: List[str] = []

    # Providers that serve only packaged synthetic records. "auto" never picks
    # one; they run only when named.
    FIXTURE_PROVIDERS = ["fixture"]

    # Package sources that are not search providers (#924). reference_only:
    # embedded county clerk details, shown by 'county-info'. configured_only:
    # listed in config/landman.yml, but 'search' cannot route to them.
    SOURCE_STATUS = {
        "county_reference": "reference_only",
        "blm": "configured_only",
        "state_gis": "configured_only",
    }

    def __init__(self):
        """Initialize Landman module."""
        self.module_name = "landman"
        self.validator = LandmanDataValidator()
        self._providers: Dict[str, Any] = {}
        self._initialize_components()

    def _initialize_components(self):
        """Initialize provider components lazily."""
        # Providers will be imported when needed to avoid circular imports
        pass

    def router(self, cfg: Dict[str, Any]) -> Dict[str, Any]:
        """
        Main router method following established pattern.

        Args:
            cfg: Configuration dictionary containing:
                - module: Module name (should be 'landman')
                - data_types: List of data types to collect
                - state: State code for search
                - county: County name for search
                - provider: Provider to use (default: 'auto')
                - search: Search criteria (owner_name, legal_description, etc.)
                - output: Output configuration (directory, format)

        Returns:
            Updated configuration dictionary with results

        Raises:
            LandmanValidationError: If configuration is invalid
            LandmanProviderError: If provider fails
        """
        # Validate configuration first
        self._validate_config(cfg)

        try:
            # Initialize module section in config
            if "basename" not in cfg:
                cfg["basename"] = self.module_name

            cfg[cfg["basename"]] = {}
            cfg[cfg["basename"]].update({"data": cfg.get("data", {}).copy()})
            cfg[cfg["basename"]].update({"search": cfg.get("search", {}).copy()})

            # Get provider instance
            provider_name = cfg.get("provider", "auto")
            provider = self._get_provider(provider_name, cfg)

            # Route to data collection
            logger.info(
                f"Starting Landman data collection for types: {cfg.get('data_types', ['all'])}"
            )

            data = self._collect_data(cfg, provider)

            # Store results. A failed data type leaves "<type>_error" text, which
            # is not a record and must not look like a completed search.
            collected = [key for key in data if not key.endswith("_error")]
            if len(collected) == len(data):
                status = "completed"
            else:
                status = "partial" if collected else "error"
            cfg[cfg["basename"]]["status"] = status
            cfg[cfg["basename"]]["data_collected"] = collected
            cfg[cfg["basename"]]["record_count"] = sum(
                len(data[key]) if isinstance(data[key], list) else 1
                for key in collected
            )

            # Add results to config
            if data:
                cfg[cfg["basename"]]["results"] = data

            logger.info("Landman module processing finished: %s", status)
            return cfg

        except LandmanError:
            raise
        except Exception as e:
            logger.error(f"Error in Landman router: {str(e)}")
            if "basename" in cfg and cfg["basename"] in cfg:
                cfg[cfg["basename"]]["status"] = "error"
                cfg[cfg["basename"]]["error"] = str(e)
            raise LandmanError(
                message=f"Landman router failed: {str(e)}",
                error_code="LANDMAN_ROUTER_ERROR",
                cause=e,
            )

    def _validate_config(self, cfg: Dict[str, Any]) -> None:
        """
        Validate configuration dictionary.

        Args:
            cfg: Configuration dictionary to validate

        Raises:
            LandmanValidationError: If configuration is invalid
        """
        if not cfg:
            raise LandmanValidationError(
                message="Configuration cannot be empty",
                error_code="LANDMAN_CONFIG_EMPTY",
            )

        # Validate module name if specified
        if "module" in cfg and cfg["module"] != self.module_name:
            logger.warning(
                f"Module mismatch: expected '{self.module_name}', got '{cfg['module']}'"
            )

        # Validate data types if specified
        # Accepted: a list or tuple whose entries are text in VALID_DATA_TYPES.
        # Anything else (None, a bare string, NaN, bools, NumPy scalars,
        # masked entries, dates, timedeltas, complex) is refused here.
        if "data_types" in cfg:
            if not isinstance(cfg["data_types"], (list, tuple)):
                raise LandmanValidationError(
                    message=(
                        f"data_types must be a list of {self.VALID_DATA_TYPES}, "
                        f"not {type(cfg['data_types']).__name__}"
                    ),
                    error_code="LANDMAN_INVALID_DATA_TYPES",
                    details={"invalid_types": [cfg["data_types"]]},
                )
            invalid_types = [
                dt
                for dt in cfg["data_types"]
                if not isinstance(dt, str) or dt not in self.VALID_DATA_TYPES
            ]
            if invalid_types:
                raise LandmanValidationError(
                    message=f"Invalid data types: {invalid_types}. Valid types: {self.VALID_DATA_TYPES}",  # noqa: E501
                    error_code="LANDMAN_INVALID_DATA_TYPES",
                    details={"invalid_types": invalid_types},
                )

        # Validate provider if specified
        if "provider" in cfg and cfg["provider"] not in self.VALID_PROVIDERS:
            raise LandmanValidationError(
                message=f"Invalid provider: {cfg['provider']}. Valid providers: {self.VALID_PROVIDERS}",  # noqa: E501
                error_code="LANDMAN_INVALID_PROVIDER",
                details={"provider": cfg["provider"]},
            )

        # Validate state if specified
        if "state" in cfg:
            is_valid, error = self.validator.validate_state_code(cfg["state"])
            if not is_valid:
                raise LandmanValidationError.invalid_state_code(cfg["state"])

        # Validate search criteria if specified
        if "search" in cfg:
            search = cfg["search"]
            if "legal_description" in search:
                is_valid, error = self.validator.validate_legal_description(
                    search["legal_description"]
                )
                if not is_valid:
                    raise LandmanValidationError.invalid_legal_description(
                        search["legal_description"], error or ""
                    )

            if "owner_name" in search:
                is_valid, error = self.validator.validate_owner_name(
                    search["owner_name"]
                )
                if not is_valid:
                    raise LandmanValidationError(
                        message=f"Invalid owner name: {error}",
                        error_code="LANDMAN_INVALID_OWNER_NAME",
                    )

        logger.debug("Configuration validated successfully")

    def _get_provider(self, provider_name: str, cfg: Dict[str, Any]) -> Any:
        """
        Get or create provider instance.

        Args:
            provider_name: Name of the provider
            cfg: Configuration dictionary

        Returns:
            Provider instance

        Raises:
            LandmanProviderError: If provider cannot be initialized
        """
        if provider_name == "auto":
            # Select best available provider based on state and configuration
            provider_name = self._select_best_provider(cfg)

        if (
            provider_name in self.FIXTURE_PROVIDERS
            and provider_name not in self._providers
        ):
            from .providers.fixture import FixtureProvider

            self._providers[provider_name] = FixtureProvider()

        if provider_name not in self._providers:
            # An implemented provider is created here when one is added.
            raise LandmanProviderError.unavailable(
                provider_name,
                "record search is not implemented yet. Use 'worldenergydata "
                "landman county-info' to find the county clerk's own search",
            )

        return self._providers[provider_name]

    def _select_best_provider(self, cfg: Dict[str, Any]) -> str:
        """
        Select the best available provider based on configuration.

        Args:
            cfg: Configuration dictionary

        Returns:
            Provider name to use
        """
        return self.IMPLEMENTED_PROVIDERS[0] if self.IMPLEMENTED_PROVIDERS else "auto"

    def _collect_data(self, cfg: Dict[str, Any], provider: Any) -> Dict[str, Any]:
        """
        Collect data using the specified provider.

        Args:
            cfg: Configuration dictionary
            provider: Provider instance to use

        Returns:
            Dictionary of collected data
        """
        data: Dict[str, Any] = {}
        data_types = cfg.get("data_types", ["all"])

        supported = getattr(provider, "operations", None)
        # Refuse every named type the provider lacks before expanding "all",
        # so ["all", "leases"] cannot drop "leases" without a word.
        for data_type in data_types:
            if (
                data_type != "all"
                and supported is not None
                and data_type not in supported
            ):
                # Ask for the operation so the provider raises its own error.
                getattr(provider, f"search_{data_type}")(cfg.get("search", {}))
        if "all" in data_types:
            expanded = [
                kind
                for kind in ("ownership", "leases", "title")
                if supported is None or kind in supported
            ]
            # "all" means every type that can apply each search key: a type
            # that ignores a key (ownership has no lessee) would count records
            # the search excludes, so it is left out (#2830). A key whose
            # value is None is not given, as in the providers.
            keys = getattr(provider, "search_keys", None)
            if keys is not None:
                search = cfg.get("search", {})
                pairs = search.items() if isinstance(search, dict) else ()
                given = {key for key, value in pairs if value is not None}
                expanded = [k for k in expanded if given <= set(keys.get(k, ()))]
                named = [k for k in data_types if k != "all"]
                if not expanded and not named:
                    shown = sorted(given, key=str)
                    raise LandmanValidationError(
                        message=f"No record type takes every search key {shown}",
                        error_code="LANDMAN_INVALID_SEARCH",
                        details={"search_keys": shown},
                    )
            # A type named next to "all" stays, so the provider refuses a key
            # it cannot apply as "<type>_error" instead of dropping the type.
            data_types = list(
                dict.fromkeys(expanded + [k for k in data_types if k != "all"])
            )

        for data_type in data_types:
            try:
                if data_type == "ownership":
                    data["ownership"] = provider.search_ownership(cfg.get("search", {}))
                elif data_type == "leases":
                    data["leases"] = provider.search_leases(cfg.get("search", {}))
                elif data_type == "title":
                    data["title"] = provider.search_title(cfg.get("search", {}))
                elif data_type == "deeds":
                    data["deeds"] = provider.search_deeds(cfg.get("search", {}))
                elif data_type == "mortgages":
                    data["mortgages"] = provider.search_mortgages(cfg.get("search", {}))
                elif data_type == "assignments":
                    data["assignments"] = provider.search_assignments(
                        cfg.get("search", {})
                    )
            except Exception as e:
                logger.warning(f"Failed to collect {data_type} data: {str(e)}")
                data[f"{data_type}_error"] = str(e)

        return data

    def _criteria(self, state: Any, county: Any, **given: Any) -> Dict[str, str]:
        """Check wrapper input and return the search criteria.

        state is a code in US_STATE_CODES and county a name of 2 to 100
        characters, both text; each other key is None (not given) or text its
        validator accepts. An empty string is refused, not dropped, and so is
        anything that is not text (NaN, bools, numbers, dates, masked values).
        """
        if not self.validator.validate_state_code(state)[0]:
            raise LandmanValidationError.invalid_state_code(state)
        ok, error = self.validator.validate_county_name(county, state)
        if not ok:
            raise LandmanValidationError(
                message=f"Invalid county: {error}",
                error_code="LANDMAN_INVALID_COUNTY",
            )
        checks = {
            "legal_description": self.validator.validate_legal_description,
            "owner_name": self.validator.validate_owner_name,
            "lessee": self.validator.validate_owner_name,
            "grantor": self.validator.validate_owner_name,
            "grantee": self.validator.validate_owner_name,
            "document_number": self.validator.validate_document_number,
        }
        criteria = {"state": state, "county": county}
        for key, value in given.items():
            if value is None:
                continue
            ok, error = checks[key](value)
            if not ok and key == "legal_description":
                raise LandmanValidationError.invalid_legal_description(
                    value, error or ""
                )
            if not ok:
                raise LandmanValidationError(
                    message=f"Invalid {key}: {error}",
                    error_code="LANDMAN_INVALID_SEARCH",
                    details={key: repr(value)},
                )
            criteria[key] = value
        return criteria

    def search_ownership(
        self,
        state: str,
        county: str,
        legal_description: Optional[str] = None,
        owner_name: Optional[str] = None,
        provider: str = "auto",
    ) -> OwnerSearchResult:
        """
        Search for mineral ownership records.

        Args:
            state: 2-letter state code
            county: County name
            legal_description: Legal description to search
            owner_name: Owner name to search
            provider: Provider to use

        Returns:
            OwnerSearchResult with found records
        """
        start_time = datetime.now()
        search_id = str(uuid.uuid4())

        search_criteria = self._criteria(
            state, county, legal_description=legal_description, owner_name=owner_name
        )

        cfg = {
            "state": state,
            "county": county,
            "provider": provider,
            "search": search_criteria,
        }

        try:
            provider_instance = self._get_provider(provider, cfg)
            ownership_records = provider_instance.search_ownership(search_criteria)

            elapsed_ms = int((datetime.now() - start_time).total_seconds() * 1000)

            return OwnerSearchResult(
                search_id=search_id,
                search_criteria=search_criteria,
                state=state,
                county=county,
                owner_name=owner_name,
                legal_description=legal_description,
                ownership_records=ownership_records,
                provider=provider,
                search_duration_ms=elapsed_ms,
            )

        except LandmanError:
            raise
        except Exception as e:
            elapsed_ms = int((datetime.now() - start_time).total_seconds() * 1000)
            result = OwnerSearchResult(
                search_id=search_id,
                search_criteria=search_criteria,
                state=state,
                county=county,
                owner_name=owner_name,
                legal_description=legal_description,
                provider=provider,
                search_duration_ms=elapsed_ms,
            )
            result.add_error(f"Search failed: {str(e)}")
            return result

    def get_lease_records(
        self,
        state: str,
        county: str,
        owner_name: Optional[str] = None,
        legal_description: Optional[str] = None,
        lessee: Optional[str] = None,
        provider: str = "auto",
    ) -> List[LeaseRecord]:
        """
        Get lease records for specified criteria.

        Args:
            state: 2-letter state code
            county: County name
            owner_name: Lessor/owner name to search
            legal_description: Legal description to search
            lessee: Lessee/operator name to search
            provider: Provider to use

        Returns:
            List of LeaseRecord objects
        """
        search_criteria = self._criteria(
            state,
            county,
            owner_name=owner_name,
            legal_description=legal_description,
            lessee=lessee,
        )

        cfg = {
            "state": state,
            "county": county,
            "provider": provider,
            "search": search_criteria,
        }

        provider_instance = self._get_provider(provider, cfg)
        return provider_instance.search_leases(search_criteria)

    def get_title_records(
        self,
        state: str,
        county: str,
        grantor: Optional[str] = None,
        grantee: Optional[str] = None,
        legal_description: Optional[str] = None,
        document_number: Optional[str] = None,
        provider: str = "auto",
    ) -> List[TitleRecord]:
        """
        Get title/deed records for specified criteria.

        Args:
            state: 2-letter state code
            county: County name
            grantor: Grantor/seller name to search
            grantee: Grantee/buyer name to search
            legal_description: Legal description to search
            document_number: Specific document number
            provider: Provider to use

        Returns:
            List of TitleRecord objects
        """
        search_criteria = self._criteria(
            state,
            county,
            grantor=grantor,
            grantee=grantee,
            legal_description=legal_description,
            document_number=document_number,
        )

        cfg = {
            "state": state,
            "county": county,
            "provider": provider,
            "search": search_criteria,
        }

        provider_instance = self._get_provider(provider, cfg)
        return provider_instance.search_title(search_criteria)

    def get_valid_data_types(self) -> List[str]:
        """Return list of valid data types."""
        return self.VALID_DATA_TYPES.copy()

    def get_valid_providers(self) -> List[str]:
        """Return the provider names the configuration accepts."""
        return self.VALID_PROVIDERS.copy()

    def get_provider_status(self) -> Dict[str, str]:
        """Return 'implemented', 'fixture_only' or 'not_implemented' per name."""
        ready = set(self.IMPLEMENTED_PROVIDERS)
        if ready:
            ready.add("auto")
        return {
            name: (
                "implemented"
                if name in ready
                else (
                    "fixture_only"
                    if name in self.FIXTURE_PROVIDERS
                    else "not_implemented"
                )
            )
            for name in self.VALID_PROVIDERS
        }

    def get_source_status(self) -> Dict[str, str]:
        """Return 'reference_only' or 'configured_only' per package source."""
        return dict(self.SOURCE_STATUS)

    def get_valid_states(self) -> Dict[str, str]:
        """Return dictionary of valid US state codes."""
        return US_STATE_CODES.copy()
