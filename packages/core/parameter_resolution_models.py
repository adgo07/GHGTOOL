"""Immutable parameter resolution inputs, values, and evidence."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum

from .decimal_policy import DecimalPolicy, DecimalPolicyError
from .errors import DomainValidationError, IssueLevel, ValidationProblem
from .models import (
    AccountingPeriod,
    ElectricityAcquisitionMode,
    ElectricityAttribute,
    ElectricityProofStatus,
    ElectricityProofType,
    Factor,
    NationalFactorSnapshot,
    ParameterSelectionMethod,
    ParameterSnapshot,
    ParameterType,
    PeriodType,
)
from .rules import EffectiveRuleSet, RuleContext


class FactorSourceMode(str, Enum):
    MEASURED = "MEASURED"
    CALCULATED = "CALCULATED"
    REFERENCE = "REFERENCE"
    STANDARD_DEFAULT = "STANDARD_DEFAULT"
    OFFICIAL_PUBLISHED = "OFFICIAL_PUBLISHED"
    USER_DEFINED = "USER_DEFINED"
    PROJECT_SPECIFIED = "PROJECT_SPECIFIED"
    SYSTEM_CONSTANT = "SYSTEM_CONSTANT"


class ParameterValueCategory(str, Enum):
    RECOMMENDED = "RECOMMENDED"
    OTHER_APPLICABLE = "OTHER_APPLICABLE"
    HISTORICAL = "HISTORICAL"
    ENTERPRISE_MEASURED = "ENTERPRISE_MEASURED"
    USER_PROVIDED = "USER_PROVIDED"


class FactorRelationType(str, Enum):
    SUPERSEDES = "SUPERSEDES"
    SUPERSEDED_BY = "SUPERSEDED_BY"
    DERIVED_FROM = "DERIVED_FROM"
    ALTERNATIVE_TO = "ALTERNATIVE_TO"
    REFERENCED_BY = "REFERENCED_BY"
    SAME_VALUE_DIFFERENT_SOURCE = "SAME_VALUE_DIFFERENT_SOURCE"
    CONFLICTS_WITH = "CONFLICTS_WITH"


def _require_id(value: str, field_name: str) -> str:
    """Preserve the resolution context IDs accepted by saved inputs."""
    if not isinstance(value, str) or not value or any(char.isspace() for char in value):
        raise DomainValidationError(f"{field_name} must be a stable identifier")
    return value

NATIONAL_ELECTRICITY_PARAMETER_ID = "electricity_emission_factor_national"
REGIONAL_ELECTRICITY_PARAMETER_ID = "electricity_emission_factor_regional_average"
PROVINCIAL_ELECTRICITY_PARAMETER_ID = "electricity_emission_factor_provincial_average"
NATIONAL_ELECTRICITY_EXCLUDING_MARKET_NONFOSSIL_PARAMETER_ID = "electricity_emission_factor_national_average_excluding_market_nonfossil"
NATIONAL_FOSSIL_ELECTRICITY_PARAMETER_ID = "electricity_emission_factor_national_fossil"
NONFOSSIL_ELECTRICITY_PARAMETER_ID = "electricity_emission_factor_nonfossil"
NONFOSSIL_ZERO_FACTOR_ID = "electricity_nonfossil_zero_gbt32151_34_2024"

OFFICIAL_ELECTRICITY_PARAMETER_IDS = (
    NATIONAL_ELECTRICITY_PARAMETER_ID,
    REGIONAL_ELECTRICITY_PARAMETER_ID,
    PROVINCIAL_ELECTRICITY_PARAMETER_ID,
    NATIONAL_ELECTRICITY_EXCLUDING_MARKET_NONFOSSIL_PARAMETER_ID,
    NATIONAL_FOSSIL_ELECTRICITY_PARAMETER_ID,
)


@dataclass(frozen=True, slots=True)
class FactorApplicability:
    """Structured factor applicability metadata used by the resolver."""

    factor_id: str
    standard_id: str | None = None
    framework: str | None = None
    industry: str | None = None
    region: str | None = None
    subject_id: str | None = None
    parameter_type: ParameterType | None = None
    emission_source_type: str | None = None
    greenhouse_gas: str | None = None
    applicable_period_from: date | None = None
    applicable_period_to: date | None = None
    priority: int = 0
    conditions: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        _require_id(self.factor_id, "factor_id")
        for name in (
            "standard_id",
            "framework",
            "subject_id",
            "emission_source_type",
            "greenhouse_gas",
        ):
            value = getattr(self, name)
            if value is not None:
                _require_id(value, name)
        if self.parameter_type is not None and not isinstance(self.parameter_type, ParameterType):
            raise DomainValidationError("parameter_type must be a ParameterType")
        if self.applicable_period_from and self.applicable_period_to and self.applicable_period_to < self.applicable_period_from:
            raise DomainValidationError("factor applicability dates are out of order")
        if not isinstance(self.priority, int):
            raise DomainValidationError("factor applicability priority must be an integer")
        normalized = tuple(self.conditions)
        if len({key for key, _ in normalized}) != len(normalized):
            raise DomainValidationError("factor applicability condition keys must be unique")
        object.__setattr__(self, "conditions", normalized)

    def matches(self, context: "ParameterResolutionContext") -> bool:
        if self.standard_id and self.standard_id != context.standard_id:
            return False
        if self.framework and self.framework != context.reporting_framework:
            return False
        if self.industry and self.industry != context.industry:
            return False
        if self.region and self.region != context.region:
            return False
        if self.subject_id and self.subject_id != context.subject_id:
            return False
        if self.parameter_type and self.parameter_type is not context.parameter_type:
            return False
        if self.emission_source_type and self.emission_source_type != context.emission_source_type:
            return False
        if self.greenhouse_gas and self.greenhouse_gas != context.greenhouse_gas:
            return False
        period = context.accounting_period
        if period and period.period_type is PeriodType.CUSTOM:
            if self.applicable_period_from and period.start < self.applicable_period_from:
                return False
            if self.applicable_period_to and period.end > self.applicable_period_to:
                return False
        else:
            if self.applicable_period_from and (period is None or period.end < self.applicable_period_from):
                return False
            if self.applicable_period_to and (period is None or period.start > self.applicable_period_to):
                return False
        values = dict(context.extra_context)
        return all(values.get(key) == value for key, value in self.conditions)


@dataclass(frozen=True, slots=True)
class ReferenceBindingEvidence:
    """Verified, immutable catalog association supplied by the composition layer.

    It contains no UI field IDs or storage adapter. A factor may have several
    bindings; association is resolved only for the actual Resolver selection.
    """

    binding_id: str
    factor_id: str
    parameter_id: str
    subject_id: str
    source_id: str
    source_table_id: str
    table_number: str
    applicable_standard_ids: tuple[str, ...] = ()
    valid_from: date | None = None
    valid_to: date | None = None
    region: str | None = None
    source_version: str | None = None
    national_factor: NationalFactorSnapshot | None = None

    def matches(self, context: "ParameterResolutionContext", factor: Factor) -> bool:
        return (
            self.factor_id == factor.factor_id
            and self.parameter_id == factor.parameter_id == context.parameter_id
            and self.subject_id == factor.subject_id
            and (context.subject_id is None or context.subject_id == self.subject_id)
            and self.source_id == factor.source_id
            and (not self.applicable_standard_ids or context.standard_id in self.applicable_standard_ids)
            and FactorApplicability(
                self.factor_id, region=self.region, subject_id=self.subject_id,
                applicable_period_from=self.valid_from, applicable_period_to=self.valid_to,
            ).matches(context)
        )


@dataclass(frozen=True, slots=True)
class ReferenceBindingResolution:
    status: str
    bindings: tuple[ReferenceBindingEvidence, ...] = ()

    @property
    def binding(self) -> ReferenceBindingEvidence | None:
        return self.bindings[0] if self.status == "VERIFIED" and len(self.bindings) == 1 else None


@dataclass(frozen=True, slots=True)
class FactorRelation:
    left_factor_id: str
    relation: FactorRelationType
    right_factor_id: str
    reason: str

    def __post_init__(self) -> None:
        _require_id(self.left_factor_id, "left_factor_id")
        _require_id(self.right_factor_id, "right_factor_id")
        if not isinstance(self.relation, FactorRelationType):
            raise DomainValidationError("relation must be a FactorRelationType")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise DomainValidationError("factor relation reason is required")


@dataclass(frozen=True, slots=True)
class UserProvidedResolvedFactor:
    """Ephemeral resolver result for a manually entered, non-catalog value."""

    factor_id: str | None
    parameter_id: str
    subject_id: str
    parameter_type: ParameterType
    value: Decimal
    unit: str
    source_id: str | None = None
    version: str | None = None
    source_location: str | None = None


@dataclass(frozen=True, slots=True)
class UserProvidedParameterValue:
    """An explicit user-entered parameter value with honest, optional provenance."""

    value: str | Decimal | int
    unit: str
    source_reference: str | None = None
    selection_reason: str = "用户手动修改并采用本次电力因子。"

    def __post_init__(self) -> None:
        try:
            parsed = DecimalPolicy().parse(self.value)
        except ValueError as exc:
            raise DomainValidationError("user-provided parameter value is invalid") from exc
        if parsed < 0:
            raise DomainValidationError("user-provided emission factor cannot be negative")
        object.__setattr__(self, "value", parsed)
        if not isinstance(self.unit, str) or not self.unit.strip() or "\n" in self.unit or "\r" in self.unit:
            raise DomainValidationError("user-provided parameter unit is required")
        object.__setattr__(self, "unit", self.unit.strip())
        if self.source_reference is not None:
            if not isinstance(self.source_reference, str) or not self.source_reference.strip():
                raise DomainValidationError("source_reference cannot be blank")
            object.__setattr__(self, "source_reference", self.source_reference.strip())
        if not isinstance(self.selection_reason, str) or not self.selection_reason.strip():
            raise DomainValidationError("selection_reason is required")
        object.__setattr__(self, "selection_reason", self.selection_reason.strip())


def _legacy_electricity_dimensions(electricity_type: str | None, accounting_mode: str | None) -> tuple[ElectricityAcquisitionMode | None, ElectricityAttribute | None]:
    """Translate legacy aliases only at the per-detail context boundary."""
    if electricity_type is None:
        return None, None
    aliases = {
        "ordinary_purchase": (ElectricityAcquisitionMode.PURCHASED, ElectricityAttribute.ORDINARY),
        "marketized_green": (ElectricityAcquisitionMode.PURCHASED, ElectricityAttribute.NONFOSSIL),
        "marketized_nonfossil": (ElectricityAcquisitionMode.PURCHASED, ElectricityAttribute.NONFOSSIL),
        "self_consumed_green": (ElectricityAcquisitionMode.SELF_CONSUMED, ElectricityAttribute.NONFOSSIL),
        "self_consumed_nonfossil": (ElectricityAcquisitionMode.SELF_CONSUMED, ElectricityAttribute.NONFOSSIL),
        "self_consumed_fossil": (ElectricityAcquisitionMode.SELF_CONSUMED, ElectricityAttribute.FOSSIL),
        "self_consumed_ordinary": (ElectricityAcquisitionMode.SELF_CONSUMED, ElectricityAttribute.ORDINARY),
        "nonfossil": (None, ElectricityAttribute.NONFOSSIL),
    }
    if electricity_type not in aliases:
        raise DomainValidationError("electricity_type must use a registered electricity alias")
    mode, attribute = aliases[electricity_type]
    if accounting_mode is not None:
        mode_aliases = {"marketized": ElectricityAcquisitionMode.PURCHASED, "self_consumed": ElectricityAcquisitionMode.SELF_CONSUMED}
        if accounting_mode not in mode_aliases:
            raise DomainValidationError("electricity_accounting_mode must use a registered value")
        mode = mode_aliases[accounting_mode]
    return mode, attribute

def accounting_local_date(timestamp: datetime | None = None) -> date:
    """Get the domestic accounting date for a calculation or current query."""
    business_zone = timezone(timedelta(hours=8))
    if timestamp is None:
        return datetime.now(business_zone).date()
    return (timestamp.astimezone(business_zone) if timestamp.tzinfo is not None else timestamp).date()


@dataclass(frozen=True, slots=True)
class ParameterResolutionContext:
    """All context fields that may affect a recommended value."""

    parameter_id: str
    standard_id: str | None = None
    accounting_period: AccountingPeriod | None = None
    region: str | None = None
    industry: str | None = None
    subject_id: str | None = None
    parameter_type: ParameterType | None = None
    emission_source_type: str | None = None
    greenhouse_gas: str | None = None
    electricity_type: str | None = None
    electricity_accounting_mode: str | None = None
    electricity_acquisition_mode: ElectricityAcquisitionMode | None = None
    electricity_attribute: ElectricityAttribute | None = None
    reporting_framework: str | None = None
    required_source_mode: FactorSourceMode | None = None
    required_factor_version: str | None = None
    measured_value_available: bool = False
    measured_evidence_available: bool = False
    measured_factor: Factor | None = None
    confirmed_factor_id: str | None = None
    confirmation_reason: str | None = None
    user_provided_value: UserProvidedParameterValue | None = None
    extra_context: tuple[tuple[str, str], ...] = ()
    as_of: date | None = None

    def __post_init__(self) -> None:
        _require_id(self.parameter_id, "parameter_id")
        if self.standard_id is not None:
            _require_id(self.standard_id, "standard_id")
        if self.subject_id is not None:
            _require_id(self.subject_id, "subject_id")
        if self.parameter_type is not None and not isinstance(self.parameter_type, ParameterType):
            raise DomainValidationError("parameter_type must be a ParameterType")
        if self.electricity_acquisition_mode is not None and not isinstance(self.electricity_acquisition_mode, ElectricityAcquisitionMode):
            raise DomainValidationError("electricity_acquisition_mode must be an ElectricityAcquisitionMode")
        if self.electricity_attribute is not None and not isinstance(self.electricity_attribute, ElectricityAttribute):
            raise DomainValidationError("electricity_attribute must be an ElectricityAttribute")
        legacy_mode, legacy_attribute = _legacy_electricity_dimensions(self.electricity_type, self.electricity_accounting_mode)
        if self.electricity_acquisition_mode is not None and legacy_mode is not None and self.electricity_acquisition_mode is not legacy_mode:
            raise DomainValidationError("electricity acquisition mode conflicts with legacy electricity context")
        if self.electricity_attribute is not None and legacy_attribute is not None and self.electricity_attribute is not legacy_attribute:
            raise DomainValidationError("electricity attribute conflicts with legacy electricity context")
        if self.electricity_acquisition_mode is None:
            object.__setattr__(self, "electricity_acquisition_mode", legacy_mode)
        if self.electricity_attribute is None:
            object.__setattr__(self, "electricity_attribute", legacy_attribute)
        if self.required_source_mode is not None and not isinstance(self.required_source_mode, FactorSourceMode):
            raise DomainValidationError("required_source_mode must be a FactorSourceMode")
        if self.required_factor_version is not None:
            _require_id(self.required_factor_version, "required_factor_version")
        if self.confirmed_factor_id is not None:
            _require_id(self.confirmed_factor_id, "confirmed_factor_id")
        if self.confirmation_reason is not None and not self.confirmation_reason.strip():
            raise DomainValidationError("confirmation_reason cannot be blank")
        if self.user_provided_value is not None and not isinstance(self.user_provided_value, UserProvidedParameterValue):
            raise DomainValidationError("user_provided_value must be a UserProvidedParameterValue")
        if self.user_provided_value is not None and self.confirmed_factor_id is not None:
            raise DomainValidationError("a user-entered value and a selected catalog factor are mutually exclusive")
        object.__setattr__(self, "extra_context", tuple(self.extra_context))

    def to_rule_context(self) -> RuleContext:
        return RuleContext(
            standard_id=self.standard_id,
            accounting_period=self.accounting_period,
            region=self.region,
            industry=self.industry,
            subject_id=self.subject_id,
            parameter_type=self.parameter_type,
            emission_source_type=self.emission_source_type,
            greenhouse_gas=self.greenhouse_gas,
            electricity_type=self.electricity_type,
            electricity_accounting_mode=self.electricity_accounting_mode,
            electricity_acquisition_mode=self.electricity_acquisition_mode,
            electricity_attribute=self.electricity_attribute,
            reporting_framework=self.reporting_framework,
            extra_context=self.extra_context,
        )


@dataclass(frozen=True, slots=True)
class ResolvedParameterValue:
    factor: Factor | UserProvidedResolvedFactor
    category: ParameterValueCategory
    priority: int
    match_reasons: tuple[str, ...] = ()
    evidence_requirements: tuple[str, ...] = ()

    @property
    def factor_id(self) -> str | None:
        return self.factor.factor_id

    @property
    def source_id(self) -> str | None:
        return self.factor.source_id


@dataclass(frozen=True, slots=True)
class ParameterResolution:
    context: ParameterResolutionContext
    recommended: ResolvedParameterValue | None
    alternatives: tuple[ResolvedParameterValue, ...]
    historical: tuple[ResolvedParameterValue, ...]
    selection_method: ParameterSelectionMethod | None
    selection_reason: str
    warnings: tuple[ValidationProblem, ...]
    effective_rules: EffectiveRuleSet
    requires_confirmation: bool = False
    user_provided_value: UserProvidedParameterValue | None = None

    @property
    def blocked(self) -> bool:
        return any(problem.level is IssueLevel.ERROR for problem in self.warnings)

    def to_snapshot(self, snapshot_id: str, snapshot_at: datetime, *, detail_id: str | None = None) -> ParameterSnapshot:
        if self.blocked:
            first = next(problem for problem in self.warnings if problem.level is IssueLevel.ERROR)
            raise DomainValidationError(
                f"blocked parameter resolution cannot be snapshotted: {first.code}"
            )
        if self.recommended is None or self.selection_method is None:
            raise DomainValidationError("a parameter resolution without a recommendation cannot be snapshotted")
        factor = self.recommended.factor
        if self.context.standard_id is None:
            raise DomainValidationError("snapshot requires a standard_id in the resolution context")
        override = self.user_provided_value
        return ParameterSnapshot(
            snapshot_id=snapshot_id,
            parameter_id=factor.parameter_id,
            factor_id=None if override is not None else factor.factor_id,
            value_used=override.value if override is not None else factor.value,
            unit_used=override.unit if override is not None else factor.unit,
            source_id=None if override is not None else factor.source_id,
            source_version=None if override is not None else factor.version,
            selection_method=self.selection_method,
            selection_reason=self.selection_reason,
            standard_id=self.context.standard_id,
            snapshot_at=snapshot_at,
            factor_version=None if override is not None else factor.version,
            source_location=override.source_reference if override is not None else factor.source_location,
            factor_year=None if override is not None else factor.factor_year,
            detail_id=detail_id,
        )


class ElectricityResolutionRoute(str, Enum):
    """G05 routing result for one immutable electricity detail."""

    PURCHASED_ELECTRICITY = "PURCHASED_ELECTRICITY"
    SELF_CONSUMED_NONFOSSIL = "SELF_CONSUMED_NONFOSSIL"
    DELEGATE_DIRECT_FUEL_PATH = "DELEGATE_DIRECT_FUEL_PATH"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True, slots=True)
class ElectricityConsumptionDetail:
    """One electricity line; acquisition and attribute are independent enums."""

    detail_id: str
    enterprise_id: str
    standard_id: str
    accounting_period: AccountingPeriod
    electricity_amount: str | Decimal | int
    electricity_unit: str
    acquisition_mode: ElectricityAcquisitionMode
    attribute: ElectricityAttribute
    proof_type: ElectricityProofType = ElectricityProofType.NONE
    proof_status: ElectricityProofStatus = ElectricityProofStatus.NOT_PROVIDED
    region: str | None = None
    selected_factor_id: str | None = None
    factor_selection_reason: str | None = None
    factor_override: UserProvidedParameterValue | None = None

    def __post_init__(self) -> None:
        _require_id(self.detail_id, "detail_id")
        _require_id(self.enterprise_id, "enterprise_id")
        _require_id(self.standard_id, "standard_id")
        if not isinstance(self.accounting_period, AccountingPeriod):
            raise DomainValidationError("accounting_period must be an AccountingPeriod")
        if not isinstance(self.acquisition_mode, ElectricityAcquisitionMode):
            raise DomainValidationError("acquisition_mode must be an ElectricityAcquisitionMode")
        if not isinstance(self.attribute, ElectricityAttribute):
            raise DomainValidationError("attribute must be an ElectricityAttribute")
        if not isinstance(self.proof_type, ElectricityProofType):
            raise DomainValidationError("proof_type must be an ElectricityProofType")
        if not isinstance(self.proof_status, ElectricityProofStatus):
            raise DomainValidationError("proof_status must be an ElectricityProofStatus")
        if not isinstance(self.electricity_unit, str) or not self.electricity_unit.strip() or "\n" in self.electricity_unit or "\r" in self.electricity_unit:
            raise DomainValidationError("electricity_unit is required")
        try:
            amount = DecimalPolicy().parse(self.electricity_amount)
        except DecimalPolicyError as exc:
            raise DomainValidationError("electricity_amount is not a valid decimal") from exc
        if amount < 0:
            raise DomainValidationError("electricity_amount cannot be negative")
        object.__setattr__(self, "electricity_amount", amount)
        object.__setattr__(self, "electricity_unit", self.electricity_unit.strip())
        if self.region is not None:
            if not isinstance(self.region, str):
                raise DomainValidationError("region must be text")
            normalized_region = self.region.strip()
            object.__setattr__(self, "region", normalized_region or None)
        if self.selected_factor_id is not None:
            _require_id(self.selected_factor_id, "selected_factor_id")
        if self.factor_selection_reason is not None:
            if not isinstance(self.factor_selection_reason, str) or not self.factor_selection_reason.strip():
                raise DomainValidationError("factor_selection_reason cannot be blank")
            object.__setattr__(self, "factor_selection_reason", self.factor_selection_reason.strip())
        if self.factor_override is not None and not isinstance(self.factor_override, UserProvidedParameterValue):
            raise DomainValidationError("factor_override must be a UserProvidedParameterValue")
        if self.selected_factor_id is not None and self.factor_override is not None:
            raise DomainValidationError("a catalog factor and a manually entered factor are mutually exclusive")
        if self.selected_factor_id is not None or self.factor_override is not None:
            if self.acquisition_mode is not ElectricityAcquisitionMode.PURCHASED or self.attribute is not ElectricityAttribute.ORDINARY:
                raise DomainValidationError("factor selection and manual factor overrides apply only to ordinary purchased electricity")

    @property
    def electricity_acquisition_mode(self) -> ElectricityAcquisitionMode:
        return self.acquisition_mode

    @property
    def electricity_attribute(self) -> ElectricityAttribute:
        return self.attribute

    @property
    def parameter_id(self) -> str | None:
        if self.attribute is ElectricityAttribute.NONFOSSIL:
            return NONFOSSIL_ELECTRICITY_PARAMETER_ID
        if self.attribute is ElectricityAttribute.ORDINARY and self.acquisition_mode is ElectricityAcquisitionMode.PURCHASED:
            return PROVINCIAL_ELECTRICITY_PARAMETER_ID if self.region is not None else NATIONAL_ELECTRICITY_PARAMETER_ID
        return None

    @property
    def nonfossil_proof_value(self) -> str:
        if self.attribute is not ElectricityAttribute.NONFOSSIL or self.proof_status is not ElectricityProofStatus.VALID:
            return "missing"
        if self.acquisition_mode is ElectricityAcquisitionMode.PURCHASED:
            if self.proof_type is ElectricityProofType.CONTRACT_AND_SETTLEMENT:
                return "contract_and_settlement"
            if self.proof_type is ElectricityProofType.GEC:
                return "gec"
        if self.acquisition_mode is ElectricityAcquisitionMode.SELF_CONSUMED and self.proof_type is ElectricityProofType.MONTHLY_ORIGINAL_RECORD:
            return "self_consumption_monthly_record"
        return "missing"

    def to_parameter_context(self) -> ParameterResolutionContext:
        parameter_id = self.parameter_id
        if parameter_id is None:
            raise DomainValidationError("this electricity detail does not enter a purchased-electricity parameter path")
        parameter_type = ParameterType.ELECTRICITY_EMISSION_FACTOR
        return ParameterResolutionContext(
            parameter_id=parameter_id,
            standard_id=self.standard_id,
            accounting_period=self.accounting_period,
            region=self.region,
            subject_id="purchased_electricity",
            parameter_type=parameter_type,
            electricity_acquisition_mode=self.acquisition_mode,
            electricity_attribute=self.attribute,
            confirmed_factor_id=self.selected_factor_id,
            confirmation_reason=(
                self.factor_selection_reason or "用户选择了目录中的其他适用电力因子。"
                if self.selected_factor_id is not None else None
            ),
            user_provided_value=self.factor_override,
            extra_context=(
                ("electricity_detail_id", self.detail_id),
                ("nonfossil_proof", self.nonfossil_proof_value),
                ("proof_type", self.proof_type.value),
                ("proof_status", self.proof_status.value),
            ),
        )


@dataclass(frozen=True, slots=True)
class ElectricityDetailResolution:
    """Independent rule result and optional immutable snapshot for one detail."""

    detail: ElectricityConsumptionDetail
    parameter_resolution: ParameterResolution | None
    snapshot: ParameterSnapshot | None
    route: ElectricityResolutionRoute
    problems: tuple[ValidationProblem, ...] = ()

    @property
    def result(self) -> ParameterResolution | None:
        return self.parameter_resolution

    @property
    def blocked(self) -> bool:
        return any(problem.level is IssueLevel.ERROR for problem in self.problems) or self.parameter_resolution is not None and self.parameter_resolution.blocked
