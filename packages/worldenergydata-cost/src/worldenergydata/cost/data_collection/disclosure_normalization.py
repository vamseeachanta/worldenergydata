"""Additive, reproducible monetary comparability for annual disclosures.

FX is applied before price rebasing. An explicit annual escalation assumption
is required; none is borrowed from the sanction-point predictor. Successful
normalization establishes only the caller-declared monetary/economic basis.
It does not authenticate that basis or approve a project benchmark.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import (
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DecimalException,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    Underflow,
    localcontext,
)
from hashlib import sha256
from json import dumps
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StrictInt,
    ValidationError,
    model_validator,
)

from worldenergydata.cost.data_collection.fx_policy_v1 import (
    BASELINE_FX_TABLE,
    FxTable,
    is_currency_code,
)

# Financial short-scale definitions. Powers match NIST SP 330 (2019),
# Table 7 (kilo, mega, giga): https://doi.org/10.6028/NIST.SP.330-2019 .
# "units" is the multiplicative identity; no SI status is claimed for money.
_SCALES = {
    "units": Decimal(1),
    "thousand": Decimal(1000),
    "million": Decimal(1000000),
    "billion": Decimal(1000000000),
}
_METHOD = "fx_then_base_year_adjustment_v1"


class DisclosureMoney(BaseModel):
    """As-reported monetary fields plus explicit eligibility metadata.

    Optional fields preserve incomplete evidence for a NOT_EVALUATED result.
    Unit must repeat the currency code; scale is separate, never inferred from
    a currency symbol or a suffix. ``comparison_basis`` is a caller-attested
    description of accounting perimeter, cash/accrual and gross/net interest.
    Provenance can retain JSON-compatible source metadata and its citation.
    Frozen fields prevent reassignment; nested provenance remains mutable.
    """

    model_config = ConfigDict(
        frozen=True, extra="forbid", allow_inf_nan=False, revalidate_instances="always"
    )

    amount: Decimal | None = None
    currency: str | None = None
    unit: str | None = None
    magnitude_scale: str | None = None
    fiscal_year: StrictInt | None = Field(default=None, gt=0)
    as_reported_metric_name: str | None = None
    metric_name_normalized: str | None = None
    scope: str | None = None
    comparison_basis: str | None = None
    period_basis: str | None = None
    price_basis: str | None = None
    provenance: dict[str, JsonValue] = Field(default_factory=dict)


def _canonical_decimal(value: Decimal) -> str:
    """Remove representational trailing zeros without context-dependent rounding."""
    sign, digits, exponent = value.as_tuple()
    digits = list(digits)
    while digits and digits[-1] == 0:
        digits.pop()
        exponent += 1
    if not digits:
        return "0"
    coefficient = "".join(str(digit) for digit in digits)
    return f"{'-' if sign else ''}{coefficient}e{exponent}"


class NormalizationPolicy(BaseModel):
    """Versioned, caller-supplied price assumption and a static annual FX table.

    The rate and its evidence are required arguments, but may explicitly be
    None to record a missing assumption. Such a policy never produces a value.
    All policy fields, including the identifier, define the comparison boundary.
    Decimal representations are canonicalized without rounding before hashing.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    policy_id: str = Field(min_length=1)
    # Target year from the repository issue-336 plan (2026-04-22), Scope Boundaries.
    base_year: StrictInt = Field(default=2020, gt=0)
    # Equation 3-13 requires 1+r > 0 for a positive, invertible price ratio.
    # The <1 ceiling is an input screen for percent/fraction entry errors,
    # not an empirical inflation bound supplied by that equation.
    annual_escalation_rate: Decimal | None = Field(gt=Decimal(-1), lt=Decimal(1))
    escalation_source: str | None
    fx_table: FxTable = BASELINE_FX_TABLE

    @property
    def fingerprint(self) -> str:
        canonical = dumps(
            self.model_dump(),
            default=_canonical_decimal,
            sort_keys=True,
            separators=(",", ":"),
        )
        return sha256(canonical.encode("utf-8")).hexdigest()


def _comparison_key(
    record: DisclosureMoney,
    currency: str | None,
    base_year: int | None,
    method: str,
    policy_fingerprint: str,
) -> tuple[str | None, ...]:
    return (
        record.metric_name_normalized,
        record.scope,
        record.comparison_basis,
        currency,
        str(base_year),
        method,
        policy_fingerprint,
    )


class NormalizedDisclosureMoney(BaseModel):
    """Separate normalized fields; raw money is a deep-copied snapshot.

    Amounts are base-year USD in individual units. Decimal values serialize as
    strings in JSON, avoiding binary-float rounding. No presentation rounding
    is performed. The comparison key is opaque and includes the entire policy.
    """

    model_config = ConfigDict(
        frozen=True, extra="forbid", allow_inf_nan=False, revalidate_instances="always"
    )

    as_reported: DisclosureMoney
    normalization_status: Literal["NORMALIZED", "NOT_EVALUATED"]
    comparability_status: Literal["comparable", "not_comparable"]
    reasons: tuple[str, ...] = ()
    normalized_amount: Decimal | None = None
    normalized_currency: Literal["USD"] | None = None
    normalized_unit: Literal["USD"] | None = None
    normalized_magnitude_scale: Literal["units"] | None = None
    normalized_base_year: StrictInt | None = Field(default=None, gt=0)
    normalization_method: str = _METHOD
    policy_id: str = Field(min_length=1)
    policy_fingerprint: str = Field(min_length=1)
    fx_table_version: str = Field(min_length=1)
    fx_rate: Decimal | None = Field(default=None, gt=0)
    fx_source: str | None = None
    annual_escalation_rate: Decimal | None = Field(gt=Decimal(-1), lt=Decimal(1))
    escalation_source: str | None
    comparison_key: tuple[str, ...] | None = None

    @model_validator(mode="after")
    def consistent_status(self) -> NormalizedDisclosureMoney:
        values = (
            self.normalized_amount,
            self.normalized_currency,
            self.normalized_unit,
            self.normalized_magnitude_scale,
            self.normalized_base_year,
            self.fx_rate,
            self.fx_source,
            self.comparison_key,
        )
        if self.normalization_status == "NORMALIZED":
            if (
                self.comparability_status != "comparable"
                or self.reasons
                or any(value is None for value in values)
            ):
                raise ValueError(
                    "normalized results require complete comparable fields"
                )
            if self.comparison_key != self._derived_comparison_key():
                raise ValueError("comparison key does not match normalized metadata")
            if (
                _eligibility_reasons(
                    self.as_reported,
                    self.annual_escalation_rate,
                    self.escalation_source,
                )
                or _blank(self.fx_source)
                or (self.as_reported.currency == "USD" and self.fx_rate != 1)
                or self.normalization_method != _METHOD
            ):
                raise ValueError("ineligible normalization inputs")
            if self.normalized_amount != _normalized_amount(
                self.as_reported,
                self.fx_rate,
                self.annual_escalation_rate,
                self.normalized_base_year,
            ):
                raise ValueError("normalized amount does not match recorded inputs")
        elif (
            self.comparability_status != "not_comparable"
            or not self.reasons
            or any(value is not None for value in values)
        ):
            raise ValueError(
                "NOT_EVALUATED results require reasons and no normalized fields"
            )
        return self

    def _derived_comparison_key(self) -> tuple[str | None, ...]:
        return _comparison_key(
            self.as_reported,
            self.normalized_currency,
            self.normalized_base_year,
            self.normalization_method,
            self.policy_fingerprint,
        )


def _blank(value: str | None) -> bool:
    return value is None or not value.strip()


def _eligibility_reasons(
    record: DisclosureMoney, rate: Decimal | None, source: str | None
) -> list[str]:
    reasons: list[str] = []
    if record.amount is None:
        reasons.append("missing_amount")
    for field, reason in (
        ("currency", "missing_currency"),
        ("unit", "missing_unit"),
        ("magnitude_scale", "missing_scale"),
        ("as_reported_metric_name", "missing_reported_metric"),
        ("metric_name_normalized", "missing_normalized_metric"),
        ("scope", "missing_scope"),
        ("comparison_basis", "missing_comparison_basis"),
    ):
        if _blank(getattr(record, field)):
            reasons.append(reason)
    if record.fiscal_year is None:
        reasons.append("missing_fiscal_year")
    if record.currency and not is_currency_code(record.currency):
        reasons.append("unsupported_currency")
    if record.unit and not is_currency_code(record.unit):
        reasons.append("unsupported_unit")
    if record.currency and record.unit and record.unit != record.currency:
        reasons.append("currency_unit_mismatch")
    if record.magnitude_scale and record.magnitude_scale not in _SCALES:
        reasons.append("unsupported_scale")
    if record.scope and record.scope not in {
        "operator",
        "project",
        "corporate",
        "segment",
    }:
        reasons.append("unsupported_scope")
    if _blank(record.period_basis):
        reasons.append("missing_period_basis")
    elif record.period_basis != "calendar_year_flow":
        reasons.append("unsupported_period_basis")
    if _blank(record.price_basis):
        reasons.append("missing_price_basis")
    elif record.price_basis != "nominal":
        reasons.append("unsupported_price_basis")
    if rate is None or _blank(source):
        reasons.append("missing_escalation_evidence")
    return reasons


def _normalized_amount(
    record: DisclosureMoney, fx_rate: Decimal, rate: Decimal, base_year: int
) -> Decimal | None:
    try:
        # Python decimal.Context default precision/rounding (Library Reference,
        # decimal, Python 3.10): 28 significant digits, ROUND_HALF_EVEN.
        # https://docs.python.org/3.10/library/decimal.html#decimal.Context
        # Specify every parameter: omitted values inherit mutable DefaultContext.
        # Underflow is trapped to avoid silently losing a nonzero amount.
        context = Context(
            prec=28,
            rounding=ROUND_HALF_EVEN,
            Emin=-999999,
            Emax=999999,
            capitals=1,
            clamp=0,
            flags=[],
            traps=[InvalidOperation, DivisionByZero, Overflow, Underflow],
        )
        with localcontext(context):
            nominal_usd = record.amount * _SCALES[record.magnitude_scale] * fx_rate
            return nominal_usd * (
                (Decimal(1) + rate) ** (base_year - record.fiscal_year)
            )
    except DecimalException:
        return None


def normalize_disclosure_money(
    record: DisclosureMoney,
    policy: NormalizationPolicy,
) -> NormalizedDisclosureMoney:
    """Normalize one row or preserve it with explicit reasons for ineligibility.

    C_base = amount * magnitude * USD_per_currency * (1+r)^(base_year-year).
    FX direction: Federal Reserve G.5A (2021 revision), starred currency note.
    Price adjustment: NIST HB 135 (2020), section 3.3.3.1, equation 3-13,
    https://doi.org/10.6028/NIST.HB.135-2020 . This is price escalation,
    not investment discounting or purchasing-power-parity conversion.
    """
    metadata = {
        "as_reported": record.model_copy(deep=True),
        "policy_id": policy.policy_id,
        "policy_fingerprint": policy.fingerprint,
        "fx_table_version": policy.fx_table.version,
        "annual_escalation_rate": policy.annual_escalation_rate,
        "escalation_source": policy.escalation_source,
    }
    reasons = _eligibility_reasons(
        record, policy.annual_escalation_rate, policy.escalation_source
    )

    def unevaluated() -> NormalizedDisclosureMoney:
        return NormalizedDisclosureMoney(
            **metadata,
            normalization_status="NOT_EVALUATED",
            comparability_status="not_comparable",
            reasons=tuple(reasons),
        )

    if reasons:
        return unevaluated()

    if record.currency == "USD":
        fx_rate = Decimal(1)  # USD/USD identity, by definition, in every year.
        fx_source = "USD/USD identity; no exchange conversion"
    else:
        observation = next(
            (
                rate
                for rate in policy.fx_table.rates
                if (rate.currency, rate.fiscal_year)
                == (record.currency, record.fiscal_year)
            ),
            None,
        )
        if observation is None:
            reasons.append("missing_fx_rate")
            return unevaluated()
        fx_rate, fx_source = observation.usd_per_currency, observation.source

    normalized = _normalized_amount(
        record, fx_rate, policy.annual_escalation_rate, policy.base_year
    )
    if normalized is None:
        reasons.append("decimal_calculation_failed")
        return unevaluated()

    key = _comparison_key(
        record,
        "USD",
        policy.base_year,
        _METHOD,
        policy.fingerprint,
    )
    return NormalizedDisclosureMoney(
        **metadata,
        normalization_status="NORMALIZED",
        comparability_status="comparable",
        normalized_amount=normalized,
        normalized_currency="USD",
        normalized_unit="USD",
        normalized_magnitude_scale="units",
        normalized_base_year=policy.base_year,
        fx_rate=fx_rate,
        fx_source=fx_source,
        comparison_key=key,
    )


def normalize_disclosure_money_rows(
    records: Iterable[DisclosureMoney],
    policy: NormalizationPolicy,
) -> list[NormalizedDisclosureMoney]:
    """Derived batch view, preserving input order and one output per input."""
    return [normalize_disclosure_money(record, policy) for record in records]


def money_values_are_comparable(
    left: NormalizedDisclosureMoney,
    right: NormalizedDisclosureMoney,
) -> bool:
    """Compare two strictly validated, normalized results on the same basis.

    A policy has one FX rate per reported currency and fiscal year. Different
    observations may use different rates. Invalid or incomplete inputs return False.
    """
    # model_copy(update=...) bypasses validation, including on nested records.
    try:
        left = NormalizedDisclosureMoney.model_validate(left, strict=True)
        right = NormalizedDisclosureMoney.model_validate(right, strict=True)
    except ValidationError:
        return False
    return (
        left.normalization_status == right.normalization_status == "NORMALIZED"
        and left.annual_escalation_rate == right.annual_escalation_rate
        and left.escalation_source == right.escalation_source
        and left.fx_table_version == right.fx_table_version
        and left.policy_id == right.policy_id
        and left.comparison_key == right.comparison_key
        and (
            left.as_reported.currency != right.as_reported.currency
            or left.as_reported.fiscal_year != right.as_reported.fiscal_year
            or left.fx_rate == right.fx_rate
        )
    )
