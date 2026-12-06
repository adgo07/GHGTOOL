"""Input and result models for the GB/T 32151.34 carbon-material calculator."""

from __future__ import annotations

from dataclasses import dataclass, field, fields as dataclass_fields, is_dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING

from packages.core.decimal_policy import DecimalPolicy
from packages.core.errors import DomainValidationError, ValidationProblem, contains_errors
from packages.core.models import (
    AccountingInput,
    AccountingPeriod,
    AccountingRecord,
    ActivityDataSource,
    ActivitySourceLevel,
    CalculationResult,
    ParameterSnapshot,
)
from packages.core.parameter_resolution_models import ElectricityConsumptionDetail

from .carbon_material_external_co2 import ExternalCO2Input
from .carbon_material_input_policy import FUEL_QUANTITIES, InputOrigin
from .carbon_material_normalization import MaterialInputLine
from .steam_if97 import SteamKind

if TYPE_CHECKING:
    from .carbon_material_fume_segments import FumeMonitoringSegment


STANDARD_ID = "gbt_32151_34_2024"
STANDARD_VERSION = "2024"
ALGORITHM_VERSION = "CAR-SM01-2026-12-02-NCSC.2"
CO2_ID = "GEN-GAS-CO2"
SOURCE_FUEL = "CAR-SRC-FUEL-001"
SOURCE_CALCINATION = "CAR-SRC-CALCINATION-001"
SOURCE_BAKING = "CAR-SRC-BAKING-001"
SOURCE_GRAPHITIZATION = "CAR-SRC-GRAPHITIZATION-001"
SOURCE_FUME = "CAR-SRC-FUME-INCINERATION-001"
SOURCE_FGD = "CAR-SRC-FGD-001"
SOURCE_PURCHASED_ELECTRICITY = "CAR-SRC-PURCHASED-ELECTRICITY-001"
SOURCE_PURCHASED_HEAT = "CAR-SRC-PURCHASED-HEAT-001"
SOURCE_EXPORTED_ELECTRICITY = "CAR-SRC-EXPORTED-ELECTRICITY-001"
SOURCE_EXPORTED_HEAT = "CAR-SRC-EXPORTED-HEAT-001"

EVIDENCE_SOURCE_ID = "EVID-CAR-PDF-2024-LOCAL"
MAPPING_VERSION = "SM01-2026-09-13-R6"


class EmissionSourceStatus(str, Enum):
    INVOLVED = "INVOLVED"
    NOT_INVOLVED = "NOT_INVOLVED"
    UNCONFIRMED = "UNCONFIRMED"


class FuelPath(str, Enum):
    VOLUME = "VOLUME"
    MASS = "MASS"
    HEAT = "HEAT"


class FuelType(str, Enum):
    DIESEL = "DIESEL"
    NATURAL_GAS = "NATURAL_GAS"
    COKE_OVEN_GAS = "COKE_OVEN_GAS"
    COAL = "COAL"
    OTHER = "OTHER"
    ANTHRACITE = "ANTHRACITE"
    BITUMINOUS_COAL = "BITUMINOUS_COAL"
    LIGNITE = "LIGNITE"
    CLEANED_COAL = "CLEANED_COAL"
    OTHER_CLEANED_COAL = "OTHER_CLEANED_COAL"
    BRIQUETTE = "BRIQUETTE"
    OTHER_COAL_PRODUCTS = "OTHER_COAL_PRODUCTS"
    COKE = "COKE"
    PETROLEUM_COKE = "PETROLEUM_COKE"
    CRUDE_OIL = "CRUDE_OIL"
    FUEL_OIL = "FUEL_OIL"
    GASOLINE = "GASOLINE"
    KEROSENE = "KEROSENE"
    LIQUEFIED_NATURAL_GAS = "LIQUEFIED_NATURAL_GAS"
    LIQUEFIED_PETROLEUM_GAS = "LIQUEFIED_PETROLEUM_GAS"
    NAPHTHA = "NAPHTHA"
    TAR = "TAR"
    CRUDE_BENZENE = "CRUDE_BENZENE"
    OTHER_PETROLEUM_PRODUCTS = "OTHER_PETROLEUM_PRODUCTS"
    BLAST_FURNACE_GAS = "BLAST_FURNACE_GAS"
    CONVERTER_GAS = "CONVERTER_GAS"
    REFINERY_DRY_GAS = "REFINERY_DRY_GAS"
    OTHER_GAS = "OTHER_GAS"


class MaterialBasis(str, Enum):
    RECEIVED = "RECEIVED"
    DRY = "DRY"
    OTHER_DOCUMENTED = "OTHER_DOCUMENTED"
    UNKNOWN = "UNKNOWN"


class MaterialComponentKind(str, Enum):
    FIXED_CARBON = "FIXED_CARBON"
    VOLATILE_MATTER = "VOLATILE_MATTER"
    TOTAL_CARBON = "TOTAL_CARBON"
    UNKNOWN = "UNKNOWN"


class HeatFactorMode(str, Enum):
    STANDARD_DEFAULT = "STANDARD_DEFAULT"
    MEASURED = "MEASURED"


class ParameterSourceKind(str, Enum):
    STANDARD_DEFAULT = "STANDARD_DEFAULT"
    STANDARD_SPECIFIED = "STANDARD_SPECIFIED"
    MEASURED = "MEASURED"
    CALCULATED = "CALCULATED"
    OFFICIAL_PUBLISHED = "OFFICIAL_PUBLISHED"
    USER_DEFINED = "USER_DEFINED"
    PROJECT_SPECIFIED = "PROJECT_SPECIFIED"


STANDARD_PARAMETER_SOURCE_KINDS = {
    ParameterSourceKind.STANDARD_DEFAULT,
    ParameterSourceKind.STANDARD_SPECIFIED,
}


@dataclass(frozen=True, slots=True)
class EmissionSourceState:
    source_id: str
    status: EmissionSourceStatus

    def __post_init__(self) -> None:
        if not isinstance(self.source_id, str) or not self.source_id.strip():
            raise DomainValidationError("source_id is required")
        if not isinstance(self.status, EmissionSourceStatus):
            raise DomainValidationError("status must be an EmissionSourceStatus")


@dataclass(frozen=True, slots=True)
class InputValue:
    value: str | Decimal | int
    unit: str
    source_type: ActivityDataSource = ActivityDataSource.MANUAL
    source_level: ActivitySourceLevel = ActivitySourceLevel.PRIMARY
    source_reference: str | None = None
    evidence_ref_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        policy = DecimalPolicy()
        object.__setattr__(self, "value", policy.parse(self.value))
        if not isinstance(self.unit, str) or not self.unit.strip():
            raise DomainValidationError("input unit is required")
        if not isinstance(self.source_type, ActivityDataSource):
            raise DomainValidationError("source_type must be an ActivityDataSource")
        if not isinstance(self.source_level, ActivitySourceLevel):
            raise DomainValidationError("source_level must be an ActivitySourceLevel")
        if self.source_reference is not None and not self.source_reference.strip():
            raise DomainValidationError("source_reference cannot be blank")
        evidence_ids = tuple(self.evidence_ref_ids)
        if any(not isinstance(item, str) or not item.strip() for item in evidence_ids):
            raise DomainValidationError("evidence_ref_ids must contain nonblank identifiers")
        object.__setattr__(self, "evidence_ref_ids", evidence_ids)
        object.__setattr__(self, "unit", self.unit.strip())


@dataclass(frozen=True, slots=True)
class ParameterValue:
    parameter_id: str
    value: str | Decimal | int
    unit: str
    source_kind: ParameterSourceKind = ParameterSourceKind.STANDARD_DEFAULT
    source_id: str | None = EVIDENCE_SOURCE_ID
    source_version: str | None = MAPPING_VERSION
    source_location: str | None = None
    selection_reason: str = "按 GB/T 32151.34-2024 映射采用。"
    factor_id: str | None = None
    factor_year: int | None = None
    evidence_ref_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.parameter_id, str) or not self.parameter_id.strip():
            raise DomainValidationError("parameter_id is required")
        object.__setattr__(self, "value", DecimalPolicy().parse(self.value))
        if not isinstance(self.unit, str) or not self.unit.strip():
            raise DomainValidationError("parameter unit is required")
        if not isinstance(self.source_kind, ParameterSourceKind):
            raise DomainValidationError("source_kind must be a ParameterSourceKind")
        if self.source_id is not None and not self.source_id.strip():
            raise DomainValidationError("source_id cannot be blank")
        if self.source_version is not None and not self.source_version.strip():
            raise DomainValidationError("source_version cannot be blank")
        if not self.selection_reason.strip():
            raise DomainValidationError("selection_reason is required")
        if self.factor_year is not None and self.factor_year < 1:
            raise DomainValidationError("factor_year must be positive")
        evidence_ids = tuple(self.evidence_ref_ids)
        if any(not isinstance(item, str) or not item.strip() for item in evidence_ids):
            raise DomainValidationError("evidence_ref_ids must contain nonblank identifiers")
        object.__setattr__(self, "evidence_ref_ids", evidence_ids)
        object.__setattr__(self, "unit", self.unit.strip())


@dataclass(frozen=True, slots=True)
class ActivityDataEvidence:
    """Reusable, standard-specific evidence for activity-data provenance."""

    evidence_id: str
    applies_to: str
    source_ids: tuple[str, ...] = ()
    source_reference: str | None = None
    monitoring_location: str | None = None
    monitoring_method: str | None = None
    instrument: str | None = None
    accuracy: str | None = None
    recording_frequency: str | None = None
    acquisition_time: str | None = None
    note: str | None = None

    def __post_init__(self) -> None:
        _validate_instance_id(self.evidence_id)
        if not self.applies_to.strip():
            raise DomainValidationError("activity evidence scope is required")
        source_ids = tuple(self.source_ids)
        for source_id in source_ids:
            _validate_instance_id(source_id)
        if len(source_ids) != len(set(source_ids)):
            raise DomainValidationError("activity evidence source IDs must be unique")
        object.__setattr__(self, "source_ids", source_ids)


@dataclass(frozen=True, slots=True)
class MeasuredFactorEvidence:
    """Reusable sampling/testing evidence for measured or user-defined factors."""

    evidence_id: str
    applies_to: str
    source_ids: tuple[str, ...] = ()
    source_reference: str | None = None
    sampling_method: str | None = None
    sampling_frequency: str | None = None
    testing_method: str | None = None
    testing_frequency: str | None = None
    referenced_standard: str | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        _validate_instance_id(self.evidence_id)
        if not self.applies_to.strip():
            raise DomainValidationError("measured factor evidence scope is required")
        source_ids = tuple(self.source_ids)
        for source_id in source_ids:
            _validate_instance_id(source_id)
        if len(source_ids) != len(set(source_ids)):
            raise DomainValidationError("measured factor evidence source IDs must be unique")
        object.__setattr__(self, "source_ids", source_ids)


PURCHASED_GREEN_REPORT_FIELDS = frozenset({"purchased_green_usage", "purchased_green_mwh"})


@dataclass(frozen=True, slots=True)
class CarbonReportingData:
    """Optional report-oriented information fixed in each new record snapshot."""

    organization_nature: str | None = None
    industry: str | None = None
    social_credit_code: str | None = None
    legal_representative: str | None = None
    preparer_name: str | None = None
    preparer_contact: str | None = None
    boundary_description: str | None = None
    products_and_process: str | None = None
    emission_source_identification: str | None = None
    other_report_information: str | None = None
    activity_evidence: tuple[ActivityDataEvidence, ...] = ()
    measured_factor_evidence: tuple[MeasuredFactorEvidence, ...] = ()
    purchased_green_usage: str | None = None
    purchased_green_mwh: Decimal | str | None = None

    def __post_init__(self) -> None:
        for name in (
            "organization_nature", "industry", "social_credit_code", "legal_representative",
            "preparer_name", "preparer_contact", "boundary_description", "products_and_process",
            "emission_source_identification", "other_report_information", "purchased_green_usage",
        ):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise DomainValidationError(f"{name} must be text")
        if self.purchased_green_usage is not None:
            object.__setattr__(self, "purchased_green_usage", self.purchased_green_usage.strip() or None)
        if self.purchased_green_mwh is not None:
            try:
                quantity = DecimalPolicy().parse(self.purchased_green_mwh)
            except ValueError as exc:
                raise DomainValidationError("外购绿电使用量应填写非负十进制数值（MWh）。") from exc
            if quantity < 0:
                raise DomainValidationError("外购绿电使用量应填写非负十进制数值（MWh）。")
            object.__setattr__(self, "purchased_green_mwh", quantity)
        activity = tuple(self.activity_evidence)
        factors = tuple(self.measured_factor_evidence)
        if any(not isinstance(item, ActivityDataEvidence) for item in activity):
            raise DomainValidationError("activity_evidence must contain ActivityDataEvidence values")
        if any(not isinstance(item, MeasuredFactorEvidence) for item in factors):
            raise DomainValidationError("measured_factor_evidence must contain MeasuredFactorEvidence values")
        ids = tuple(item.evidence_id for item in (*activity, *factors))
        if len(ids) != len(set(ids)):
            raise DomainValidationError("evidence IDs must be unique within reporting data")
        object.__setattr__(self, "activity_evidence", activity)
        object.__setattr__(self, "measured_factor_evidence", factors)

    def _factor_evidence_ids_for(self, source_id: str) -> tuple[str, ...]:
        return tuple(
            item.evidence_id for item in self.measured_factor_evidence
            if source_id in item.source_ids and any((
                item.source_reference, item.sampling_method, item.sampling_frequency,
                item.testing_method, item.testing_frequency, item.referenced_standard, item.reason,
            ))
        )


def _attach_evidence_references(
    value: object,
    activity_ids: tuple[str, ...],
    factor_ids: tuple[str, ...],
    specific_factor_ids: tuple[str, ...] = (),
) -> object:
    """Copy shared evidence unless a parameter already has specific evidence."""
    if isinstance(value, InputValue) and activity_ids:
        return replace(value, evidence_ref_ids=tuple(dict.fromkeys((*value.evidence_ref_ids, *activity_ids))))
    if isinstance(value, ParameterValue) and value.source_kind in {
        ParameterSourceKind.MEASURED, ParameterSourceKind.USER_DEFINED,
    } and factor_ids:
        if any(evidence_id in specific_factor_ids for evidence_id in value.evidence_ref_ids):
            return value
        return replace(value, evidence_ref_ids=tuple(dict.fromkeys((*value.evidence_ref_ids, *factor_ids))))
    if isinstance(value, tuple):
        return tuple(_attach_evidence_references(item, activity_ids, factor_ids, specific_factor_ids) for item in value)
    if isinstance(value, list):
        return [_attach_evidence_references(item, activity_ids, factor_ids, specific_factor_ids) for item in value]
    if isinstance(value, dict):
        return {key: _attach_evidence_references(item, activity_ids, factor_ids, specific_factor_ids) for key, item in value.items()}
    if is_dataclass(value) and not isinstance(value, type):
        updates = {
            item.name: _attach_evidence_references(getattr(value, item.name), activity_ids, factor_ids, specific_factor_ids)
            for item in dataclass_fields(value)
        }
        if any(updates[item.name] is not getattr(value, item.name) for item in dataclass_fields(value)):
            return replace(value, **updates)
    return value


def _coerce_input(value: object, default_unit: str) -> InputValue | None:
    if value is None:
        return None
    if isinstance(value, InputValue):
        return value
    if isinstance(value, ParameterValue):
        return InputValue(value.value, value.unit, evidence_ref_ids=value.evidence_ref_ids)
    return InputValue(value, default_unit)  # type: ignore[arg-type]


def _validate_instance_id(value: str) -> None:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 128
        or not value.isascii()
        or not all(char.isalnum() or char in "_.:-" for char in value)
    ):
        raise DomainValidationError("instance_id must be a stable ASCII token")


def _coerce_parameter(
    value: object,
    parameter_id: str,
    default_unit: str,
    *,
    source_location: str | None = None,
) -> ParameterValue | None:
    if value is None:
        return None
    if isinstance(value, ParameterValue):
        return value
    if isinstance(value, InputValue):
        return ParameterValue(
            parameter_id,
            value.value,
            value.unit,
            ParameterSourceKind.MEASURED,
            source_id=value.source_reference,
            source_version=MAPPING_VERSION,
            source_location=source_location,
            selection_reason="采用企业输入的实测/活动数据参数。",
            evidence_ref_ids=value.evidence_ref_ids,
        )
    return ParameterValue(parameter_id, value, default_unit, source_location=source_location)  # type: ignore[arg-type]


@dataclass(frozen=True, slots=True)
class FuelInput:
    fuel_id: str
    path: FuelPath
    activity: object | None = None
    carbon_content: object | None = None
    oxidation_rate: object | None = None
    lower_heating_value: object | None = None
    electricity_detail_id: str | None = None
    fuel_type: FuelType | None = None
    fuel_label: str | None = None
    origin: InputOrigin | None = None
    catalog_subject_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.fuel_id, str) or not self.fuel_id.strip():
            raise DomainValidationError("fuel_id is required")
        if not isinstance(self.path, FuelPath):
            raise DomainValidationError("path must be a FuelPath")
        if self.fuel_type is not None and not isinstance(self.fuel_type, FuelType):
            raise DomainValidationError("fuel_type must be a FuelType")
        if self.fuel_label is not None and (
            not isinstance(self.fuel_label, str) or not self.fuel_label.strip()
        ):
            raise DomainValidationError("fuel_label must be a non-blank string when supplied")
        if self.origin is not None and not isinstance(self.origin, InputOrigin):
            raise DomainValidationError("origin must be a InputOrigin")
        if self.catalog_subject_id is not None and not self.catalog_subject_id.strip():
            raise DomainValidationError("catalog_subject_id cannot be blank")
        units = FUEL_QUANTITIES[self.path.value]
        object.__setattr__(self, "activity", _coerce_input(self.activity, units.activity_unit))
        object.__setattr__(self, "carbon_content", _coerce_parameter(self.carbon_content, f"CAR-PAR-{self.fuel_id}-CARBON", units.direct_carbon_unit, source_location="附录C.1；第5.2.1条"))
        object.__setattr__(self, "oxidation_rate", _coerce_parameter(self.oxidation_rate, f"CAR-PAR-{self.fuel_id}-OXIDATION", "ratio", source_location="附录C.1；第5.2.1条"))
        object.__setattr__(self, "lower_heating_value", _coerce_parameter(self.lower_heating_value, f"CAR-PAR-{self.fuel_id}-LHV", units.lhv_unit, source_location="附录C.1；第5.2.1条"))
        if self.electricity_detail_id is not None and not self.electricity_detail_id.strip():
            raise DomainValidationError("electricity_detail_id cannot be blank")

    @classmethod
    def volume(cls, fuel_id: str, afv: object, fcv: object, fox: object) -> "FuelInput":
        return cls(fuel_id, FuelPath.VOLUME, afv, fcv, fox)

    @classmethod
    def mass(cls, fuel_id: str, afm: object, fcm: object, fox: object) -> "FuelInput":
        return cls(fuel_id, FuelPath.MASS, afm, fcm, fox)

    @classmethod
    def heat(cls, fuel_id: str, afh: object, fch: object, fox: object) -> "FuelInput":
        return cls(fuel_id, FuelPath.HEAT, afh, fch, fox)


_CALCINATION_FIELDS = (
    ("gc", "t"), ("wfc", "ratio"), ("cc", "t"), ("ucc", "t"),
    ("du", "t"), ("wfc_c", "ratio"), ("wvar", "ratio"), ("wvar_c", "ratio"),
)
_BAKING_FIELDS = (
    ("bpm", "t"), ("bpmfc", "ratio"), ("bg", "t"), ("bgfc", "ratio"),
    ("bwt", "tC"), ("bp", "t"), ("bpfc", "ratio"), ("bpmvar", "ratio"),
    ("bgvar", "ratio"),
)
_GRAPHITIZATION_FIELDS = (
    ("gpm", "t"), ("gpmfc", "ratio"), ("gta", "t"), ("gtafc", "ratio"),
    ("gwt", "tC"), ("gp", "t"), ("gpfc", "ratio"), ("gpmvar", "ratio"),
)


@dataclass(frozen=True, slots=True)
class CalcinationInput:
    gc: object | None = None
    wfc: object | None = None
    cc: object | None = None
    ucc: object | None = None
    du: object | None = None
    wfc_c: object | None = None
    wvar: object | None = None
    wvar_c: object | None = None
    k1: object | None = None
    mass_basis: MaterialBasis = MaterialBasis.RECEIVED
    composition_basis: MaterialBasis = MaterialBasis.RECEIVED
    normalized_basis: MaterialBasis | None = MaterialBasis.RECEIVED
    component_kind: MaterialComponentKind = MaterialComponentKind.FIXED_CARBON
    moisture_evidence: bool = False
    conversion_evidence: bool = False
    carbon_output_included_in_input: bool = False
    fixed_carbon_component_kind: MaterialComponentKind | None = None
    volatile_matter_component_kind: MaterialComponentKind | None = None
    instance_id: str = "calcination-1"
    material_rows: tuple[MaterialInputLine, ...] | None = None
    instance_name: str | None = None

    def __post_init__(self) -> None:
        _validate_material_process_input(self, _CALCINATION_FIELDS, "k1", "第5.2.2条；一般取0.35")


@dataclass(frozen=True, slots=True)
class BakingInput:
    bpm: object | None = None
    bpmfc: object | None = None
    bg: object | None = None
    bgfc: object | None = None
    bwt: object | None = None
    bp: object | None = None
    bpfc: object | None = None
    bpmvar: object | None = None
    bgvar: object | None = None
    k2: object | None = None
    mass_basis: MaterialBasis = MaterialBasis.RECEIVED
    composition_basis: MaterialBasis = MaterialBasis.RECEIVED
    normalized_basis: MaterialBasis | None = MaterialBasis.RECEIVED
    component_kind: MaterialComponentKind = MaterialComponentKind.FIXED_CARBON
    moisture_evidence: bool = False
    conversion_evidence: bool = False
    carbon_output_included_in_input: bool = False
    fixed_carbon_component_kind: MaterialComponentKind | None = None
    volatile_matter_component_kind: MaterialComponentKind | None = None
    instance_id: str = "baking-1"
    material_rows: tuple[MaterialInputLine, ...] | None = None
    instance_name: str | None = None

    def __post_init__(self) -> None:
        _validate_material_process_input(self, _BAKING_FIELDS, "k2", "第5.2.3条；一般取0.35")


@dataclass(frozen=True, slots=True)
class GraphitizationInput:
    gpm: object | None = None
    gpmfc: object | None = None
    gta: object | None = None
    gtafc: object | None = None
    gwt: object | None = None
    gp: object | None = None
    gpfc: object | None = None
    gpmvar: object | None = None
    k3: object | None = None
    mass_basis: MaterialBasis = MaterialBasis.RECEIVED
    composition_basis: MaterialBasis = MaterialBasis.RECEIVED
    normalized_basis: MaterialBasis | None = MaterialBasis.RECEIVED
    component_kind: MaterialComponentKind = MaterialComponentKind.FIXED_CARBON
    moisture_evidence: bool = False
    conversion_evidence: bool = False
    furnace_loss_included: bool = False
    fixed_carbon_component_kind: MaterialComponentKind | None = None
    volatile_matter_component_kind: MaterialComponentKind | None = None
    instance_id: str = "graphitization-1"
    material_rows: tuple[MaterialInputLine, ...] | None = None
    instance_name: str | None = None

    def __post_init__(self) -> None:
        _validate_material_process_input(self, _GRAPHITIZATION_FIELDS, "k3", "第5.2.4条；一般取0.35")


_MaterialProcessInput = CalcinationInput | BakingInput | GraphitizationInput
_PROCESS_FIELDS = {
    CalcinationInput: (_CALCINATION_FIELDS, "k1"),
    BakingInput: (_BAKING_FIELDS, "k2"),
    GraphitizationInput: (_GRAPHITIZATION_FIELDS, "k3"),
}


def _validate_material_process_input(
    item: _MaterialProcessInput, fields: tuple[tuple[str, str], ...],
    coefficient: str, coefficient_source: str,
) -> None:
    _validate_instance_id(item.instance_id)
    if item.instance_name is not None and (not isinstance(item.instance_name, str) or not item.instance_name.strip()):
        raise DomainValidationError("instance_name must be nonblank text")
    for field in ("mass_basis", "composition_basis"):
        if not isinstance(getattr(item, field), MaterialBasis):
            raise DomainValidationError(f"{field} must be a MaterialBasis")
    if item.normalized_basis is not None and not isinstance(item.normalized_basis, MaterialBasis):
        raise DomainValidationError("normalized_basis must be a MaterialBasis")
    if not isinstance(item.component_kind, MaterialComponentKind):
        raise DomainValidationError("component_kind must be a MaterialComponentKind")
    fixed_kind = item.fixed_carbon_component_kind if item.fixed_carbon_component_kind is not None else item.component_kind
    volatile_kind = item.volatile_matter_component_kind if item.volatile_matter_component_kind is not None else MaterialComponentKind.VOLATILE_MATTER
    if not isinstance(fixed_kind, MaterialComponentKind):
        raise DomainValidationError("fixed_carbon_component_kind must be a MaterialComponentKind")
    if not isinstance(volatile_kind, MaterialComponentKind):
        raise DomainValidationError("volatile_matter_component_kind must be a MaterialComponentKind")
    object.__setattr__(item, "fixed_carbon_component_kind", fixed_kind)
    object.__setattr__(item, "volatile_matter_component_kind", volatile_kind)
    # Keep quantity validation ahead of ratio validation, as in older input versions.
    for unit in ("t", "tC", "ratio"):
        for name, expected_unit in fields:
            if expected_unit == unit:
                object.__setattr__(item, name, _coerce_input(getattr(item, name), unit))
    object.__setattr__(item, coefficient, _coerce_parameter(
        getattr(item, coefficient), f"CAR-PAR-{coefficient.upper()}", "ratio",
        source_location=coefficient_source,
    ))
    if item.material_rows is not None:
        rows = tuple(item.material_rows)
        if any(not isinstance(row, MaterialInputLine) for row in rows):
            raise DomainValidationError("material_rows must contain MaterialInputLine values")
        object.__setattr__(item, "material_rows", rows)


@dataclass(frozen=True, slots=True)
class FumeIncinerationInput:
    q: object | None = None
    qvar: object | None = None
    hm: object | None = None
    fch: object | None = None
    fox: object | None = None
    duration: object | None = None
    instance_id: str = "fume-1"
    source_name: str | None = None
    boundary_name: str | None = None

    def __post_init__(self) -> None:
        _validate_instance_id(self.instance_id)
        object.__setattr__(self, "q", _coerce_input(self.q, "Nm3/h"))
        object.__setattr__(self, "qvar", _coerce_input(self.qvar, "mg/Nm3"))
        object.__setattr__(self, "hm", _coerce_input(self.hm, "GJ/t"))
        object.__setattr__(self, "fch", _coerce_parameter(self.fch, "CAR-PAR-P04A-FCH", "tC/GJ", source_location="第5.2.5.1条"))
        object.__setattr__(self, "fox", _coerce_input(self.fox, "ratio"))
        object.__setattr__(self, "duration", _coerce_input(self.duration, "d"))


@dataclass(frozen=True, slots=True)
class CarbonateComponent:
    amount: object
    carbonate_fraction: object
    emission_factor: object | None
    conversion_rate: object = 1
    carbonate_type: str | None = None
    origin: InputOrigin | None = None
    component_id: str | None = None

    def __post_init__(self) -> None:
        if self.component_id is not None:
            _validate_instance_id(self.component_id)
        object.__setattr__(self, "amount", _coerce_input(self.amount, "t"))
        if not isinstance(self.carbonate_fraction, ParameterValue):
            object.__setattr__(self, "carbonate_fraction", _coerce_input(self.carbonate_fraction, "ratio"))
        object.__setattr__(self, "emission_factor", _coerce_parameter(self.emission_factor, "CAR-PAR-P04B-EF1", "tCO2/t", source_location="第5.2.5.2条、附录C.2"))
        if not isinstance(self.conversion_rate, ParameterValue):
            object.__setattr__(self, "conversion_rate", _coerce_input(self.conversion_rate, "ratio"))
        if self.origin is not None and not isinstance(self.origin, InputOrigin):
            raise DomainValidationError("origin must be an InputOrigin")
        if self.carbonate_type is not None and not self.carbonate_type.strip():
            raise DomainValidationError("carbonate_type cannot be blank")


@dataclass(frozen=True, slots=True)
class FGDInput:
    components: tuple[CarbonateComponent, ...] = ()
    cal: object | None = None
    i: object | None = None
    ef1: object | None = None
    tr: object | None = None
    carbonate_type: str | None = None
    instance_id: str = "fgd-1"
    reagent_name: str | None = None
    facility_id: str | None = None
    facility_name: str | None = None
    batch_id: str | None = None
    execution_version: str = "FGD_V1"

    def __post_init__(self) -> None:
        _validate_instance_id(self.instance_id)
        for identifier in (self.facility_id, self.batch_id):
            if identifier is not None:
                _validate_instance_id(identifier)
        if self.facility_name is not None and not isinstance(self.facility_name, str):
            raise DomainValidationError("facility_name must be text")
        object.__setattr__(self, "facility_name", self.facility_name.strip() or None if self.facility_name is not None else None)
        components = tuple(self.components)
        if any(not isinstance(item, CarbonateComponent) for item in components):
            raise DomainValidationError("components must contain CarbonateComponent values")
        if not components and self.cal is not None:
            components = (
                CarbonateComponent(
                    self.cal,
                    self.i,
                    self.ef1,
                    self.tr,
                    self.carbonate_type,
                ),
            )
        object.__setattr__(self, "components", components)
        if self.reagent_name is not None and not isinstance(self.reagent_name, str):
            raise DomainValidationError("reagent_name must be text")
        reagent_name = self.reagent_name.strip() if self.reagent_name is not None else None
        object.__setattr__(self, "reagent_name", reagent_name or None)


@dataclass(frozen=True, slots=True)
class ElectricityOutputLine:
    line_id: str
    amount: object
    factor: ParameterValue | None = None
    unit: str = "MWh"
    region: str | None = None

    def __post_init__(self) -> None:
        if not self.line_id.strip():
            raise DomainValidationError("line_id is required")
        object.__setattr__(self, "amount", _coerce_input(self.amount, self.unit))
        if self.region is not None:
            if not isinstance(self.region, str):
                raise DomainValidationError("region must be text")
            normalized_region = self.region.strip()
            object.__setattr__(self, "region", normalized_region or None)


@dataclass(frozen=True, slots=True)
class HeatInput:
    line_id: str
    amount: object
    enthalpy: object | None = None
    factor: ParameterValue | None = None
    unit: str = "kg"
    steam_kind: SteamKind = SteamKind.SATURATED
    pressure_mpa: object | None = None
    temperature_c: object | None = None
    manual_enthalpy: bool | None = None
    factor_mode: HeatFactorMode | None = None
    factor_source_note: str | None = None
    steam_amount_t: object | None = None
    source_boundary: str = "UNCONFIRMED"
    fuel_emissions_accounted: bool | None = None

    def __post_init__(self) -> None:
        if not self.line_id.strip():
            raise DomainValidationError("line_id is required")
        if not isinstance(self.steam_kind, SteamKind):
            raise DomainValidationError("steam_kind must be a SteamKind")
        manual = self.enthalpy is not None if self.manual_enthalpy is None else self.manual_enthalpy
        if not isinstance(manual, bool):
            raise DomainValidationError("manual_enthalpy must be a boolean")
        if not manual and self.enthalpy is not None:
            raise DomainValidationError("automatic enthalpy mode cannot include a manual enthalpy value")
        if self.factor_mode is not None and not isinstance(self.factor_mode, HeatFactorMode):
            raise DomainValidationError("factor_mode must be a HeatFactorMode")
        if self.factor_source_note is not None and not isinstance(self.factor_source_note, str):
            raise DomainValidationError("factor_source_note must be text")
        if self.factor_source_note is not None and not self.factor_source_note.strip():
            object.__setattr__(self, "factor_source_note", None)
        if not isinstance(self.source_boundary, str) or self.source_boundary not in {"OUTSIDE_ENTERPRISE", "INSIDE_ENTERPRISE", "UNCONFIRMED"}:
            raise DomainValidationError("热源边界必须明确或保留待核实")
        if self.fuel_emissions_accounted is not None and type(self.fuel_emissions_accounted) is not bool:
            raise DomainValidationError("供热燃料是否已计必须为布尔值或待核实")
        object.__setattr__(self, "manual_enthalpy", manual)
        object.__setattr__(self, "amount", _coerce_input(self.amount, self.unit))
        object.__setattr__(self, "enthalpy", _coerce_input(self.enthalpy, "kJ/kg"))
        object.__setattr__(self, "pressure_mpa", _coerce_input(self.pressure_mpa, "MPa"))
        object.__setattr__(self, "temperature_c", _coerce_input(self.temperature_c, "C"))
        object.__setattr__(self, "steam_amount_t", _coerce_input(self.steam_amount_t, "t"))


@dataclass(frozen=True, slots=True)
class CarbonMaterialInput:
    input_id: str
    enterprise_id: str
    enterprise_name: str | None
    period: AccountingPeriod
    boundary_confirmed: bool = False
    boundary_component_ids: tuple[str, ...] = ()
    source_states: tuple[EmissionSourceState, ...] = ()
    fuel_inputs: tuple[FuelInput, ...] = ()
    calcination: CalcinationInput | None = None
    baking: BakingInput | None = None
    graphitization: GraphitizationInput | None = None
    fume_incineration: FumeIncinerationInput | None = None
    fgd: FGDInput | None = None
    electricity_details: tuple[ElectricityConsumptionDetail, ...] = ()
    exported_electricity: tuple[ElectricityOutputLine, ...] = ()
    purchased_heat: tuple[HeatInput, ...] = ()
    exported_heat: tuple[HeatInput, ...] = ()
    other_activity_present: bool = False
    transport_present: bool = False
    calcinations: tuple[CalcinationInput, ...] = ()
    bakings: tuple[BakingInput, ...] = ()
    graphitizations: tuple[GraphitizationInput, ...] = ()
    fume_incinerations: tuple[FumeIncinerationInput, ...] = ()
    fgd_units: tuple[FGDInput, ...] = ()
    reporting_data: CarbonReportingData = CarbonReportingData()
    material_execution_version: str = "MATERIAL_V2"
    fume_segments: tuple[FumeMonitoringSegment, ...] = ()
    fume_execution_version: str = "FUME_V1"
    external_co2: ExternalCO2Input | None = field(default_factory=ExternalCO2Input)

    def __post_init__(self) -> None:
        for field in ("input_id", "enterprise_id"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise DomainValidationError(f"{field} is required")
        if self.enterprise_name is not None and (
            not isinstance(self.enterprise_name, str) or not self.enterprise_name.strip()
        ):
            raise DomainValidationError("enterprise_name must be a non-blank string when supplied")
        if not isinstance(self.period, AccountingPeriod):
            raise DomainValidationError("period must be an AccountingPeriod")
        if not isinstance(self.reporting_data, CarbonReportingData):
            raise DomainValidationError("reporting_data must be CarbonReportingData")
        if self.external_co2 is not None and not isinstance(self.external_co2, ExternalCO2Input):
            raise DomainValidationError("external_co2 must be registered input or historical None")
        if not isinstance(self.boundary_confirmed, bool):
            raise DomainValidationError("boundary_confirmed must be bool")
        object.__setattr__(self, "boundary_component_ids", tuple(self.boundary_component_ids))
        states = tuple(self.source_states)
        if any(not isinstance(item, EmissionSourceState) for item in states):
            raise DomainValidationError("source_states must contain EmissionSourceState values")
        if len({item.source_id for item in states}) != len(states):
            raise DomainValidationError("source state IDs must be unique")
        object.__setattr__(self, "source_states", states)
        for name in ("fuel_inputs", "electricity_details", "exported_electricity", "purchased_heat", "exported_heat"):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        for plural_name, legacy_name, expected_type in (
            ("calcinations", "calcination", CalcinationInput),
            ("bakings", "baking", BakingInput),
            ("graphitizations", "graphitization", GraphitizationInput),
            ("fume_incinerations", "fume_incineration", FumeIncinerationInput),
            ("fgd_units", "fgd", FGDInput),
        ):
            items = tuple(getattr(self, plural_name))
            legacy_item = getattr(self, legacy_name)
            if legacy_item is not None:
                if not isinstance(legacy_item, expected_type):
                    raise DomainValidationError(f"{legacy_name} must be a {expected_type.__name__}")
                if items and legacy_item not in items:
                    raise DomainValidationError(f"supply {plural_name} or {legacy_name}, not conflicting values")
                if not items:
                    items = (legacy_item,)
            if any(not isinstance(item, expected_type) for item in items):
                raise DomainValidationError(f"{plural_name} must contain {expected_type.__name__} values")
            instance_ids = tuple(item.instance_id for item in items)
            if len(set(instance_ids)) != len(instance_ids):
                raise DomainValidationError(f"{plural_name} instance IDs must be unique")
            object.__setattr__(self, plural_name, items)
            object.__setattr__(self, legacy_name, items[0] if items else None)
        if len({item.fuel_id for item in self.fuel_inputs}) != len(self.fuel_inputs):
            raise DomainValidationError("fuel IDs must be unique")
        if len({item.detail_id for item in self.electricity_details}) != len(self.electricity_details):
            raise DomainValidationError("electricity detail IDs must be unique")
        if len({item.line_id for item in (*self.exported_electricity, *self.purchased_heat, *self.exported_heat)}) != len((*self.exported_electricity, *self.purchased_heat, *self.exported_heat)):
            raise DomainValidationError("energy line IDs must be unique")
        from .carbon_material_fume_segments import FumeMonitoringSegment
        segments = tuple(self.fume_segments)
        if any(not isinstance(item, FumeMonitoringSegment) for item in segments):
            raise DomainValidationError("fume_segments must contain FumeMonitoringSegment")
        object.__setattr__(self, "fume_segments", segments)
        if self.fume_execution_version not in {"FUME_V1", "FUME_V2"}:
            raise DomainValidationError("unsupported fume execution version")
        input_sources = {
            "fuel_inputs": SOURCE_FUEL,
            "calcinations": SOURCE_CALCINATION,
            "bakings": SOURCE_BAKING,
            "graphitizations": SOURCE_GRAPHITIZATION,
            "fume_incinerations": SOURCE_FUME,
            "fume_segments": SOURCE_FUME,
            "fgd_units": SOURCE_FGD,
            "electricity_details": SOURCE_PURCHASED_ELECTRICITY,
            "exported_electricity": SOURCE_EXPORTED_ELECTRICITY,
            "purchased_heat": SOURCE_PURCHASED_HEAT,
            "exported_heat": SOURCE_EXPORTED_HEAT,
        }
        specific_factor_ids = tuple(
            item.evidence_id for item in self.reporting_data.measured_factor_evidence
            if not item.source_ids
        )
        for name, source_id in input_sources.items():
            activity_ids = tuple(
                item.evidence_id for item in self.reporting_data.activity_evidence
                if source_id in item.source_ids and any((item.source_reference, item.monitoring_location,
                    item.monitoring_method, item.instrument, item.accuracy, item.recording_frequency,
                    item.acquisition_time, item.note))
            )
            factor_ids = self.reporting_data._factor_evidence_ids_for(source_id)
            object.__setattr__(
                self,
                name,
                _attach_evidence_references(
                    getattr(self, name), activity_ids, factor_ids, specific_factor_ids,
                ),
            )
        for plural_name, legacy_name in (
            ("calcinations", "calcination"), ("bakings", "baking"),
            ("graphitizations", "graphitization"), ("fume_incinerations", "fume_incineration"),
            ("fgd_units", "fgd"),
        ):
            items = getattr(self, plural_name)
            object.__setattr__(self, legacy_name, items[0] if items else None)

    def status_for(self, source_id: str, payload_present: bool) -> EmissionSourceStatus:
        explicit = next((item.status for item in self.source_states if item.source_id == source_id), None)
        if explicit is not None:
            return explicit
        return EmissionSourceStatus.INVOLVED if payload_present else EmissionSourceStatus.NOT_INVOLVED


@dataclass(frozen=True, slots=True)
class CalculationTrace:
    trace_id: str
    formula_id: str
    source_id: str
    variables: tuple[tuple[str, Decimal, str], ...]
    substitution: str
    amount: Decimal
    unit: str = "tCO2"
    instance_id: str | None = None
    standard_location: str | None = None
    mapping_location: str | None = None
    provenance: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class SteamEnthalpyEvaluation:
    value: Decimal
    reference_value: Decimal | None
    source: str
    table_id: str | None
    interpolated: bool
    pressure_bounds: tuple[Decimal, Decimal] | None = None
    temperature_bounds: tuple[Decimal, Decimal] | None = None
    method_provenance: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class ReportQualification:
    rule_id: str
    eligible: bool
    level: str
    code: str | None
    message: str
    scope: str = "annual_period_only"


@dataclass(frozen=True, slots=True)
class CarbonMaterialCalculationEvidence:
    """Frozen calculation facts consumed by Application, without a Record ID.

    JSON text freezes nested evidence before the calculator is reused. Decimal
    values remain lexical text, matching the existing persisted snapshots.
    This is a module-internal value object, not a public platform contract.
    """

    input_snapshot: AccountingInput
    standard_version: str
    effective_rule_ids: tuple[str, ...]
    raw_input_snapshot_json: str
    trace_snapshot_json: str
    provenance_snapshot_json: str
    reporting_snapshot_json: str
    report_qualification_json: str


@dataclass(frozen=True, slots=True)
class CarbonMaterialCalculationOutcome:
    input: CarbonMaterialInput
    result: CalculationResult | None
    problems: tuple[ValidationProblem, ...]
    parameter_snapshots: tuple[ParameterSnapshot, ...]
    traces: tuple[CalculationTrace, ...]
    algorithm_version: str = ALGORITHM_VERSION
    record: AccountingRecord | None = None
    report_qualification: ReportQualification | None = None
    evidence: CarbonMaterialCalculationEvidence | None = None

    @property
    def blocked(self) -> bool:
        return contains_errors(self.problems)

    @property
    def successful(self) -> bool:
        return not self.blocked and self.result is not None
