"""
Validation rules engine for energy data.
"""

import calendar
import math
import re
from datetime import date, datetime
from decimal import Decimal
from types import EllipsisType
from typing import Any, Callable, Dict, List, Optional, Union

import pandas as pd

from .base import ValidationResult
from .exceptions import (
    ConsistencyError,
    CrossFieldValidationError,
    DataTypeError,
    DateFormatError,
    RangeValidationError,
    RequiredFieldError,
    ValidationError,
)
from .schema import DataType, DateFormat

# Keep fixed widths: strptime alone accepts single-digit months and days.
_DATE_FORMATS = {
    DateFormat.YYYYMM: (r"\d{6}", "%Y%m"),
    DateFormat.YYYY_MM_DD: (r"\d{4}-\d{2}-\d{2}", "%Y-%m-%d"),
    DateFormat.MM_DD_YYYY: (r"\d{2}/\d{2}/\d{4}", "%m/%d/%Y"),
    DateFormat.DD_MM_YYYY: (r"\d{2}/\d{2}/\d{4}", "%d/%m/%Y"),
    DateFormat.YYYYMMDD: (r"\d{8}", "%Y%m%d"),
}


def _date_format(fmt: DateFormat | str) -> DateFormat:
    """Resolve the two schema enums and their string layouts."""
    if not isinstance(fmt, str):
        return DateFormat[fmt.name]
    for kind, (_, layout) in _DATE_FORMATS.items():
        if fmt in (kind.name, layout):
            return kind
    return DateFormat(fmt)


def _calendar_dates(value: str, fmt: Optional[DateFormat] = None) -> set[datetime]:
    """Return all valid readings, since slash dates may have two."""
    dates = set()
    for kind, (pattern, layout) in _DATE_FORMATS.items():
        if fmt is not None and fmt != kind:
            continue
        if re.fullmatch(pattern, value):
            try:
                parsed = datetime.strptime(value, layout)
            except ValueError:
                continue
            if kind != DateFormat.YYYYMM or 1900 <= parsed.year <= 2100:
                dates.add(parsed)
    return dates


def _timestamp(value: str) -> datetime:
    """Parse date and time text through seconds, with optional Z or ±HH:MM.

    Accept a space or T separator and at most six fractional second digits.
    """
    # fromisoformat truncates submicroseconds and normalizes offsets like +00:60.
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d{1,6})?"
        r"(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)?",
        value,
        re.ASCII,
    ):
        raise ValueError(
            "Expected a timestamp through microseconds with a valid UTC offset"
        )
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class ValidationRules:
    """Core validation rules for data quality checks."""

    @staticmethod
    def is_missing(value: Any) -> bool:
        return pd.api.types.is_scalar(value) and pd.isna(value)

    @staticmethod
    def validate_required(value: Any, field_name: str, required: bool) -> bool:
        """Validate required field."""
        if required and (
            ValidationRules.is_missing(value)
            or (isinstance(value, str) and value == "")
        ):
            raise RequiredFieldError("Required field is missing", field=field_name)
        return True

    @staticmethod
    def validate_data_type(value: Any, field_name: str, data_type: DataType) -> bool:
        """Check a non-null value against either schema's type for a named field.

        Integers include NumPy integers and decimal digit strings. Floating and
        decimal fields accept finite numbers or numeric text. Dates and timestamps
        require text. DataValidator handles nullable fields before this check.
        """
        if not isinstance(field_name, str) or not field_name.strip():
            raise DataTypeError("Expected a nonempty field name")

        type_validators = {
            DataType.STRING.value: lambda v: isinstance(v, str),
            DataType.INTEGER.value: lambda v: pd.api.types.is_integer(v)
            or (isinstance(v, str) and v.isdecimal()),
            DataType.FLOAT.value: ValidationRules._is_numeric_string,
            DataType.DECIMAL.value: ValidationRules._is_numeric_string,
            DataType.BOOLEAN.value: lambda v: isinstance(v, bool)
            or (
                isinstance(v, str) and v in ["true", "false", "True", "False", "0", "1"]
            ),
            DataType.DATE.value: lambda v: ValidationRules._is_date_string(v),
            DataType.DATETIME.value: lambda v: ValidationRules._is_datetime_string(v),
            DataType.ARRAY.value: lambda v: isinstance(v, (list, tuple)),
            DataType.OBJECT.value: lambda v: isinstance(v, dict),
        }

        kind = getattr(data_type, "value", None)
        if not isinstance(kind, str) or kind not in type_validators:
            raise DataTypeError("Unknown data type", field=field_name)
        if not type_validators[kind](value):
            raise DataTypeError(
                "Invalid data type",
                field=field_name,
                value=value,
                rule=f"Expected {kind}",
            )

        return True

    @staticmethod
    def validate_range(
        value: Any,
        field_name: str,
        min_value: float | EllipsisType = ...,
        max_value: float | EllipsisType = ...,
    ) -> bool:
        """Check a finite number or numeric text for a nonblank field name.

        Omit unused limits. Each supplied limit must be a finite numeric scalar.
        Both endpoints are inclusive.
        """
        if not isinstance(field_name, str) or not field_name.strip():
            raise RangeValidationError("Expected a nonempty field name")

        numeric_value = ValidationRules._to_numeric(value)
        if numeric_value is None:
            raise RangeValidationError(
                "Value must be a finite number", field=field_name, value=value
            )

        for name, limit in (("Minimum", min_value), ("Maximum", max_value)):
            if limit is not ... and (
                isinstance(limit, str) or not ValidationRules._is_numeric_string(limit)
            ):
                raise RangeValidationError(
                    f"{name} must be a finite number", field=field_name, value=limit
                )

        if min_value is not ... and numeric_value < min_value:
            raise RangeValidationError(
                "Value below minimum",
                field=field_name,
                value=numeric_value,
                rule=f"Minimum: {min_value}",
            )

        if max_value is not ... and numeric_value > max_value:
            raise RangeValidationError(
                "Value above maximum",
                field=field_name,
                value=numeric_value,
                rule=f"Maximum: {max_value}",
            )

        return True

    @staticmethod
    def validate_length(
        value: Any,
        field_name: str,
        min_length: Optional[int] = None,
        max_length: Optional[int] = None,
    ) -> bool:
        """Validate string length."""
        if value is None:
            return True

        if not isinstance(value, str):
            value = str(value)

        length = len(value)

        if min_length is not None and length < min_length:
            raise ValidationError(
                "String too short",
                field=field_name,
                value=value,
                rule=f"Minimum length: {min_length}",
            )

        if max_length is not None and length > max_length:
            raise ValidationError(
                "String too long",
                field=field_name,
                value=value,
                rule=f"Maximum length: {max_length}",
            )

        return True

    @staticmethod
    def validate_pattern(value: Any, field_name: str, pattern: Optional[str]) -> bool:
        """Validate against regex pattern."""
        if pattern is None or value is None:
            return True

        if not isinstance(value, str):
            value = str(value)

        if not re.match(pattern, value):
            raise ValidationError(
                "Pattern mismatch",
                field=field_name,
                value=value,
                rule=f"Pattern: {pattern}",
            )

        return True

    @staticmethod
    def validate_allowed_values(
        value: Any, field_name: str, allowed_values: Optional[List[Any]]
    ) -> bool:
        """Validate against allowed values list."""
        if allowed_values is None or value is None:
            return True

        if value not in allowed_values:
            raise ValidationError(
                "Value not in allowed list",
                field=field_name,
                value=value,
                rule=f"Allowed: {allowed_values}",
            )

        return True

    @staticmethod
    def validate_date_format(
        value: Any, field_name: str, date_format: Optional[DateFormat]
    ) -> bool:
        """Validate date format."""
        if date_format is None or value is None:
            return True

        if not isinstance(value, str):
            value = str(value)

        try:
            fmt = _date_format(date_format)
        except ValueError as exc:
            raise DateFormatError("Unsupported date format", field=field_name) from exc
        if fmt == DateFormat.ISO8601:
            valid = "T" in value and ValidationRules._is_datetime_string(value)
        else:
            valid = bool(_calendar_dates(value, fmt))
        if not valid:
            raise DateFormatError(
                "Invalid date format",
                field=field_name,
                value=value,
                rule=f"Expected format: {fmt.value}",
            )
        return True

    @staticmethod
    def _is_numeric_string(value: Any) -> bool:
        """Accept finite numbers and numeric strings, excluding booleans."""
        return ValidationRules._to_numeric(value) is not None

    @staticmethod
    def _to_numeric(value: Any) -> Optional[float]:
        """Convert integer, float, Decimal or decimal text to a finite float."""
        # pandas excludes booleans and timedelta64 from its integer predicate.
        if isinstance(value, str):
            if "_" in value:
                return None
        elif not (
            pd.api.types.is_integer(value)
            or pd.api.types.is_float(value)
            or isinstance(value, Decimal)
        ):
            return None
        try:
            number = float(value)
        except (ValueError, TypeError, OverflowError):
            return None
        return number if math.isfinite(number) else None

    @staticmethod
    def _is_date_string(value: Any) -> bool:
        """Check if value is a valid date string."""
        if not isinstance(value, str):
            return False

        return bool(_calendar_dates(value))

    @staticmethod
    def _is_datetime_string(value: Any) -> bool:
        """Check calendar and clock values as well as the timestamp shape."""
        if not isinstance(value, str):
            return False
        try:
            _timestamp(value)
            return True
        except ValueError:
            return False


class CrossFieldRules:
    """Cross-field validation rules."""

    @staticmethod
    def validate_date_consistency(
        data: Dict[str, Any],
        start_field: str,
        end_field: str,
        date_formats: Optional[Dict[str, DateFormat]] = None,
    ) -> bool:
        """Validate that the end date is no earlier than the start."""
        if any(
            ValidationRules.is_missing(data.get(f)) for f in (start_field, end_field)
        ):
            return True

        def parse(field: str) -> date:
            value = data[field]
            if isinstance(value, date):
                return value
            if not isinstance(value, str):
                raise ValueError("Expected a date")
            fmt = (date_formats or {}).get(field)
            dates = _calendar_dates(value, _date_format(fmt) if fmt else None)
            if not dates:
                return _timestamp(value)
            if len(dates) > 1:
                raise ValueError("Ambiguous slash date without a declared format")
            return dates.pop()

        try:
            reversed_dates = parse(end_field) < parse(start_field)
        except (ValueError, TypeError) as exc:
            raise CrossFieldValidationError(
                "Cannot compare supplied dates",
                fields=[start_field, end_field],
                rule="date_consistency",
            ) from exc
        if reversed_dates:
            raise CrossFieldValidationError(
                "End date must be after start date",
                fields=[start_field, end_field],
                rule="date_consistency",
            )
        return True

    @staticmethod
    def validate_production_consistency(data: Dict[str, Any]) -> bool:
        """Validate production data consistency."""
        days = CrossFieldRules._measurement(data, "DAYS_ON_PROD")
        month = data.get("PRODUCTION_DATE")
        if month is not None:
            month = str(month)
            ValidationRules.validate_date_format(
                month, "PRODUCTION_DATE", DateFormat.YYYYMM
            )
            limit = calendar.monthrange(int(month[:4]), int(month[4:]))[1]
            if days > limit:
                raise ConsistencyError(
                    f"Production days exceed the {limit} days in {month}",
                    field="DAYS_ON_PROD",
                    rule="production_consistency",
                )

        volumes = ("MON_O_PROD_VOL", "MON_G_PROD_VOL", "MON_W_PROD_VOL")
        if days == 0 and any(
            CrossFieldRules._measurement(data, field) != 0
            for field in volumes
            if not ValidationRules.is_missing(data.get(field))
        ):
            raise ConsistencyError(
                "Production volumes should be zero when days on production is zero",
                field="DAYS_ON_PROD",
                rule="production_consistency",
            )
        return True

    @staticmethod
    def _measurement(data: Dict[str, Any], field: str) -> float:
        """Read a named finite number or numeric text from a record."""
        value = ValidationRules._to_numeric(data.get(field))
        if value is None:
            raise ConsistencyError("Expected a finite number", field=field)
        return value

    @staticmethod
    def validate_sum_consistency(
        data: Dict[str, Any],
        component_fields: List[str],
        total_field: str,
        tolerance: float = 0.01,
    ) -> bool:
        """Validate that component fields sum to total field."""
        calculated_total = sum(
            CrossFieldRules._measurement(data, f) for f in component_fields
        )
        total = CrossFieldRules._measurement(data, total_field)

        if abs(calculated_total - total) > tolerance:
            raise ConsistencyError(
                f"Sum of components ({calculated_total}) does not match total ({total})",
                field=total_field,
                rule="sum_consistency",
            )

        return True

    @staticmethod
    def validate_percentage_sum(
        data: Dict[str, Any], percentage_fields: List[str], tolerance: float = 0.01
    ) -> bool:
        """Validate that percentage fields sum to 100."""
        total_percentage = sum(
            CrossFieldRules._measurement(data, f) for f in percentage_fields
        )

        if abs(total_percentage - 100.0) > tolerance:
            raise ConsistencyError(
                f"Percentages sum to {total_percentage}, expected 100",
                rule="percentage_sum",
            )

        return True


class CustomValidators:
    """Custom validators for specific business rules."""

    @staticmethod
    def validate_api_well_number(value: str) -> bool:
        """Validate API well number format."""
        if not value:
            return True

        # API well number should be 12 digits
        if not re.match(r"^\d{12}$", value):
            raise ValidationError(
                "Invalid API well number format",
                value=value,
                rule="12-digit API number",
            )

        # Additional checks could include state/county codes
        state_code = value[:2]
        if state_code not in [
            "17",
            "22",
            "48",
        ]:  # Example: Louisiana, Texas offshore codes
            # This could be a warning rather than error
            pass

        return True

    @staticmethod
    def validate_lease_number(value: str) -> bool:
        """Validate BSEE lease number format."""
        if not value:
            return True

        # Lease numbers are typically alphanumeric
        if not re.match(r"^[A-Z0-9]+$", value):
            raise ValidationError(
                "Invalid lease number format",
                value=value,
                rule="Alphanumeric lease number",
            )

        return True

    @staticmethod
    def validate_production_date(value: str) -> bool:
        """Validate BSEE production date format (YYYYMM)."""
        if not value:
            return True

        if not re.match(r"^\d{6}$", value):
            raise DateFormatError(
                "Invalid production date format",
                value=value,
                rule="YYYYMM format required",
            )

        year = int(value[:4])
        month = int(value[4:6])

        current_year = datetime.now().year
        if not (1900 <= year <= current_year + 1):
            raise DateFormatError(
                "Invalid year in production date",
                value=value,
                rule=f"Year must be between 1900 and {current_year + 1}",
            )

        if not (1 <= month <= 12):
            raise DateFormatError(
                "Invalid month in production date",
                value=value,
                rule="Month must be between 1 and 12",
            )

        return True


# ============================================================================
# WRAPPER RULE CLASSES - TDD Step 3 Implementation
# These classes wrap the static validation methods to provide instantiable
# rule objects that can be added to field validators.
# ============================================================================


class APINumberRule:
    """Wrapper for API well number validation."""

    def validate(self, data: pd.Series) -> ValidationResult:
        """Validate API well numbers in a pandas Series."""
        result = ValidationResult()
        for idx, value in data.items():
            try:
                CustomValidators.validate_api_well_number(
                    str(value) if pd.notna(value) else ""
                )
            except ValidationError as e:
                result.add_error(str(idx), str(e), rule="api_number")
        return result


class DataTypeRule:
    """Wrapper for data type validation."""

    def __init__(self, allowed_types: Union[type, List[type]], allow_null: bool = True):
        """Initialize with allowed type(s)."""
        self.allowed_types = (
            allowed_types
            if isinstance(allowed_types, (list, tuple))
            else [allowed_types]
        )
        self.allow_null = allow_null

    def validate(self, data: pd.Series) -> ValidationResult:
        """Validate data types in a pandas Series."""
        result = ValidationResult()
        for idx, value in data.items():
            if pd.isna(value):
                if not self.allow_null:
                    result.add_error(
                        str(idx), "Null value not allowed", rule="data_type"
                    )
            elif not isinstance(value, tuple(self.allowed_types)):
                result.add_error(
                    str(idx), f"Invalid type: {type(value)}", rule="data_type"
                )
        return result


class DateFormatRule:
    """Wrapper for date format validation."""

    def __init__(
        self,
        formats: List[str],
        min_date: Optional[datetime] = None,
        max_date: Optional[datetime] = None,
    ):
        """Initialize with allowed date formats and optional bounds."""
        self.formats = formats
        self.min_date = min_date
        self.max_date = max_date

    def validate(self, data: pd.Series) -> ValidationResult:
        """Validate date formats in a pandas Series."""
        result = ValidationResult()
        for idx, value in data.items():
            self._validate_single_value(idx, value, result)
        return result

    def _validate_single_value(
        self, idx: Any, value: Any, result: ValidationResult
    ) -> None:
        """Validate a single date value and add errors to result."""
        if self._is_empty_value(value):
            return

        parsed_date = self._try_parse_date(value)
        if parsed_date is None:
            result.add_error(
                str(idx),
                self._format_parse_error(value),
                rule="date_format",
            )
            return

        self._validate_date_bounds(idx, parsed_date, result)

    def _is_empty_value(self, value: Any) -> bool:
        """Check if value is empty or null."""
        return pd.isna(value)

    def _try_parse_date(self, value: Any) -> Optional[datetime]:
        """Attempt to parse value with configured formats."""
        str_value = str(value)
        for fmt in self.formats:
            parsed = self._try_single_format(str_value, fmt)
            if parsed is not None:
                return parsed
        return None

    def _try_single_format(self, value: str, fmt: str) -> Optional[datetime]:
        """Try to parse a date string with a single format."""
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            return None

    def _validate_date_bounds(
        self, idx: Any, parsed_date: datetime, result: ValidationResult
    ) -> None:
        """Check if parsed date is within configured bounds."""
        if self.min_date and parsed_date < self.min_date:
            result.add_error(
                str(idx),
                self._format_min_date_error(),
                rule="date_format",
            )

        if self.max_date and parsed_date > self.max_date:
            result.add_error(
                str(idx),
                self._format_max_date_error(),
                rule="date_format",
            )

    def _format_parse_error(self, value: Any) -> str:
        """Build error message for unparseable date."""
        return f"Could not parse date: {value}"

    def _format_min_date_error(self) -> str:
        """Build error message for date below minimum."""
        return f"Date before minimum: {self.min_date}"

    def _format_max_date_error(self) -> str:
        """Build error message for date above maximum."""
        return f"Date after maximum: {self.max_date}"


class RangeRule:
    """Wrapper for numeric range validation."""

    def __init__(
        self, min_value: Optional[float] = None, max_value: Optional[float] = None
    ):
        """Initialize with optional min and max values."""
        self.min_value = min_value
        self.max_value = max_value

    def validate(self, data: pd.Series) -> ValidationResult:
        """Validate numeric ranges in a pandas Series."""
        result = ValidationResult()
        for idx, value in data.items():
            if pd.isna(value):
                continue

            try:
                numeric_value = float(value)
            except (ValueError, TypeError):
                result.add_error(
                    str(idx), f"Could not convert to number: {value}", rule="range"
                )
                continue

            if self.min_value is not None and numeric_value < self.min_value:
                result.add_error(
                    str(idx), f"Value below minimum: {self.min_value}", rule="range"
                )
            if self.max_value is not None and numeric_value > self.max_value:
                result.add_error(
                    str(idx), f"Value above maximum: {self.max_value}", rule="range"
                )

        return result


class PatternRule:
    """Wrapper for regex pattern validation."""

    def __init__(self, pattern: str, message: str = ""):
        """Initialize with regex pattern and optional error message."""
        self.pattern = pattern
        self.message = message

    def validate(self, data: pd.Series) -> ValidationResult:
        """Validate regex patterns in a pandas Series."""
        result = ValidationResult()
        for idx, value in data.items():
            if pd.isna(value):
                continue

            if not re.match(self.pattern, str(value)):
                error_msg = (
                    self.message or f"Value does not match pattern: {self.pattern}"
                )
                result.add_error(str(idx), error_msg, rule="pattern")

        return result


class UniqueRule:
    """Wrapper for field uniqueness validation."""

    def validate(self, data: pd.Series) -> ValidationResult:
        """Validate that values are unique in a pandas Series."""
        result = ValidationResult()
        duplicates = data[data.duplicated(keep=False)]

        for idx, value in duplicates.items():
            result.add_error(str(idx), f"Duplicate value found: {value}", rule="unique")

        return result


class RequiredFieldRule:
    """Wrapper for required field validation."""

    def __init__(self, required_fields: List[str]):
        """Initialize with list of required field names."""
        self.required_fields = required_fields

    def validate(self, data: pd.DataFrame) -> ValidationResult:
        """Validate that required fields exist in a DataFrame."""
        result = ValidationResult()

        for field in self.required_fields:
            if field not in data.columns:
                result.add_error(
                    field, f"Required field missing: {field}", rule="required_field"
                )
            else:
                # Check for missing values in required field
                missing_count = data[field].isna().sum()
                if missing_count > 0:
                    result.add_error(
                        field,
                        f"Required field has {missing_count} missing values",
                        rule="required_field",
                    )

        return result


class CrossFieldRule:
    """Wrapper for cross-field validation."""

    def __init__(
        self,
        validation_func: Callable[[pd.DataFrame], List[str]],
        dependent_fields: List[str],
    ):
        """Initialize with validation function and list of dependent fields."""
        self.validation_func = validation_func
        self.dependent_fields = dependent_fields

    def validate(self, data: pd.DataFrame) -> ValidationResult:
        """Execute custom cross-field validation function."""
        result = ValidationResult()

        # Call validation function
        errors = self.validation_func(data)

        # Add errors to result
        for error_msg in errors:
            result.add_error("cross_field", error_msg, rule="cross_field")

        return result
