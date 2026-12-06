"""GB/T 32151.34-2024 calculation domain for G06.

The module is deliberately platform independent.  It contains the frozen SM01
formula paths, standard-specific input contracts, validation and immutable
calculation evidence. Record persistence and adapters live outside this module.
"""

from __future__ import annotations

from packages.standards.carbon_material_business_policy import (
    fuel_source_context, electricity_source_context, evaluate_fuel_power_field, fuel_power_policy_identity, material_policy_identity, fgd_policy_identity, resolve_fgd_field, heat_policy_identity, evaluate_heat_factor,
)

from packages.standards.carbon_material_input_policy import (
    FUEL_QUANTITIES,
    InputOrigin,
    carbonate_c2_identity,
    infer_fuel_origin,
    parameter_source_policy,
    validate_parameter_source_policy,
)
from packages.standards.carbon_material_national_defaults import (
    PROCESS_DEFAULTS, CarbonMaterialParameterResolver, national_binding_for,
)

from contextvars import ContextVar
from dataclasses import dataclass, field, fields as dataclass_fields, is_dataclass, replace
from .steam_if97 import SteamKind
from ._numeric_authority import _declared_d as _d, _declared_mul as _mul, with_declared_numeric_profile
from .carbon_material_external_co2 import ExternalCO2Input, evaluate_external_co2_supplement
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal, DecimalException
from enum import Enum
import hashlib
import json
from typing import TYPE_CHECKING, Callable, Mapping, Sequence

if TYPE_CHECKING:
    from .carbon_material_fume_segments import FumeMonitoringSegment, FumeSegmentsResult

from packages.core.decimal_policy import DecimalPolicy
from packages.core.errors import DomainValidationError, IssueLevel, ValidationProblem, contains_errors
from packages.core.models import (
    AccountingInput,
    AccountingPeriod,
    AccountingRecord,
    ActivityDataSource,
    ActivitySourceLevel,
    CalculationLine,
    CalculationResult,
    ElectricityAcquisitionMode,
    ElectricityAttribute,
    ElectricityProofStatus,
    EmissionSourceSelection,
    ParameterSelectionMethod,
    ParameterSnapshot,
    ParameterType,
    PeriodType,
    ValueType,
)
from packages.core.parameter_resolution import (
    ElectricityConsumptionDetail,
    NATIONAL_ELECTRICITY_PARAMETER_ID,
    OFFICIAL_ELECTRICITY_PARAMETER_IDS,
    PROVINCIAL_ELECTRICITY_PARAMETER_ID,
    ElectricityResolutionRoute,
    ParameterResolutionContext,
    ParameterResolver,
    accounting_local_date,
)
from packages.core.repositories import ParameterRepository
from packages.core.xml_text import unsupported_xml_character
from packages.standards.carbon_material_normalization import (
    MATERIAL_NORMALIZATION_VERSION,
    MaterialInputLine,
    normalize_material_inputs,
)
from packages.core.units import UnitError, UnitService, UnitDefinition
from .carbon_material_models import (
    ALGORITHM_VERSION,
    ActivityDataEvidence,
    BakingInput,
    CO2_ID,
    CalcinationInput,
    CalculationTrace,
    CarbonMaterialCalculationEvidence,
    CarbonMaterialCalculationOutcome,
    CarbonMaterialInput,
    CarbonReportingData,
    CarbonateComponent,
    EVIDENCE_SOURCE_ID,
    ElectricityOutputLine,
    EmissionSourceState,
    EmissionSourceStatus,
    FGDInput,
    FuelInput,
    FuelPath,
    FuelType,
    FumeIncinerationInput,
    GraphitizationInput,
    HeatFactorMode,
    HeatInput,
    InputValue,
    MAPPING_VERSION,
    MaterialBasis,
    MaterialComponentKind,
    MeasuredFactorEvidence,
    PURCHASED_GREEN_REPORT_FIELDS,
    ParameterSourceKind,
    ParameterValue,
    ReportQualification,
    SOURCE_BAKING,
    SOURCE_CALCINATION,
    SOURCE_EXPORTED_ELECTRICITY,
    SOURCE_EXPORTED_HEAT,
    SOURCE_FGD,
    SOURCE_FUEL,
    SOURCE_FUME,
    SOURCE_GRAPHITIZATION,
    SOURCE_PURCHASED_ELECTRICITY,
    SOURCE_PURCHASED_HEAT,
    STANDARD_ID,
    STANDARD_PARAMETER_SOURCE_KINDS,
    STANDARD_VERSION,
    SteamEnthalpyEvaluation,
    _MaterialProcessInput,
    _PROCESS_FIELDS,
)


def _trace_variable(name: str, value: object) -> tuple[str, Decimal, str] | None:
    if isinstance(value, (InputValue, ParameterValue)):
        return name, value.value, value.unit
    if isinstance(value, (Decimal, int, str)) and not isinstance(value, bool):
        try:
            return name, DecimalPolicy().parse(value), ""
        except ValueError:
            return None
    return None


_INPUT_TEXT_LABELS = {
    "input_id": "核算输入编号", "enterprise_id": "企业编号", "enterprise_name": "企业名称",
    "boundary_component_ids": "核算边界", "source_states": "排放源确认", "fuel_inputs": "化石燃料",
    "calcination": "原料煅烧", "calcinations": "原料煅烧", "baking": "焙烧或炭化", "bakings": "焙烧或炭化",
    "graphitization": "石墨化", "graphitizations": "石墨化", "fume_incineration": "烟气焚烧",
    "fume_incinerations": "烟气焚烧", "fume_segments": "烟气监测分段", "fgd": "烟气脱硫", "fgd_units": "烟气脱硫",
    "electricity_details": "用电明细", "exported_electricity": "输出电力", "purchased_heat": "购入热力",
    "exported_heat": "输出热力", "reporting_data": "报告信息", "external_co2": "外部二氧化碳补充",
    "material_rows": "物料明细", "fuel_label": "燃料名称", "source_reference": "来源说明", "source_note": "来源说明",
    "factor_source_note": "因子来源说明", "organization_nature": "企业性质", "industry": "所属行业",
    "social_credit_code": "统一社会信用代码", "legal_representative": "法定代表人", "preparer_name": "编制人",
    "preparer_contact": "联系电话", "boundary_description": "核算边界", "products_and_process": "主要产品及工艺",

    "emission_source_identification": "排放源识别说明", "other_report_information": "其他报告说明",
    "purchased_green_usage": "外购绿电使用情况", "purchased_green_mwh": "外购绿电使用量",
    "activity_evidence": "活动数据证据", "measured_factor_evidence": "实测因子证据",
    "applies_to": "适用业务", "note": "说明", "reason": "依据", "monitoring_location": "监测位置",
    "monitoring_method": "监测方法", "instrument": "仪器", "accuracy": "准确度", "recording_frequency": "记录频次",
    "acquisition_time": "采集时间", "sampling_method": "采样方法", "sampling_frequency": "采样频次",
    "testing_method": "检测方法", "testing_frequency": "检测频次", "referenced_standard": "引用标准",
}


def _incompatible_input_text(value: object, location: str = "核算输入") -> tuple[str, str] | None:
    if character := unsupported_xml_character(value):
        return location, character
    if is_dataclass(value):
        for field in dataclass_fields(value):
            label = _INPUT_TEXT_LABELS.get(field.name)
            position = f"{location}／{label}" if label else location
            if unsupported := _incompatible_input_text(getattr(value, field.name), position):
                return unsupported
    elif isinstance(value, (tuple, list)):
        for index, item in enumerate(value, 1):
            if unsupported := _incompatible_input_text(item, f"{location}第 {index} 项"):
                return unsupported
    return None


def _snapshot_value(value: object) -> object:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (Decimal, date, datetime)):
        return str(value) if isinstance(value, Decimal) else value.isoformat()
    if is_dataclass(value) and not isinstance(value, type):
        return {
            item.name: _snapshot_value(getattr(value, item.name))
            for item in dataclass_fields(value)
            if not (isinstance(value, CarbonReportingData) and item.name in PURCHASED_GREEN_REPORT_FIELDS
                    and getattr(value, item.name) is None)
        }
    if isinstance(value, dict):
        return {str(key): _snapshot_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_snapshot_value(item) for item in value]
    return value


_TRACE_LOCATIONS = {
    "CAR-FML-FUEL-001": ("第5.2.1条；附录C.1；附录B.2", "SM01-2026-09-13-R6 §7.2、§8、§9.2、§13.1"),
    "CAR-FML-CALCINATION-001": ("第5.2.2条；附录B.3", "SM01-2026-09-13-R6 §7.2、§8、§13.1"),
    "CAR-FML-BAKING-001": ("第5.2.3条；附录B.4", "SM01-2026-09-13-R6 §7.2、§8、§13.1"),
    "CAR-FML-GRAPHITIZATION-001": ("第5.2.4条；附录B.5", "SM01-2026-09-13-R6 §7.2、§8、§13.1"),
    "CAR-FML-FUME-INCINERATION-001": ("第5.2.5.1条；附录B.6", "SM01-2026-09-13-R6 §7.2、§8、§13.1"),
    "CAR-FML-FGD-001": ("第5.2.5.2条；附录C.2；附录B.7", "SM01-2026-09-13-R6 §7.2、§8、§9.3、§13.1"),
    "CAR-FML-GAS-CONTROL-TOTAL-001": ("第5.2.5.3条", "SM01-2026-09-13-R6 §7.2、§11"),
    "CAR-FML-PURCHASED-ELECTRICITY-001": ("第5.2.6.1条；附录B.8", "SM01-2026-09-13-R6 §7.2、§8、§13.1"),
    "CAR-FML-EXPORTED-ELECTRICITY-001": ("第5.2.6.1条；附录B.8", "SM01-2026-09-13-R6 §7.2、§8、§13.1"),
    "CAR-FML-PURCHASED-HEAT-001": ("第5.2.6.2条；附录C.4/C.5；附录B.9", "SM01-2026-09-13-R6 §7.2、§8、§9.4–§9.6、§13.1"),
    "CAR-FML-EXPORTED-HEAT-001": ("第5.2.6.2条；附录C.4/C.5；附录B.9", "SM01-2026-09-13-R6 §7.2、§8、§9.4–§9.6、§13.1"),
    "CAR-FML-DIRECT-001": ("第5.2.7.1条；附录B.1", "SM01-2026-09-13-R6 §7.2、§11、§13.1"),
    "CAR-FML-INDIRECT-001": ("第5.2.7.2条；附录B.1", "SM01-2026-09-13-R6 §7.2、§11、§13.1"),
    "CAR-FML-TOTAL-001": ("第5.2.7.3条；附录B.1", "SM01-2026-09-13-R6 §7.2、§11、§13.1"),
}


def verify_record_aggregation(trace_snapshot: Mapping[str, object], calculation_snapshot: Mapping[str, object]) -> tuple[str, ...]:
    """Check saved arithmetic closure using only persisted Record values."""
    if trace_snapshot.get("trace_schema_version") != 1:
        return ("unsupported or missing trace schema version",)
    source = trace_snapshot.get("source_subtotals")
    aggregate = trace_snapshot.get("aggregations")
    if not isinstance(source, Mapping) or not isinstance(aggregate, Mapping):
        return ("saved source subtotals or aggregates are missing",)
    policy = DecimalPolicy()
    try:
        lines = calculation_snapshot.get("lines")
        if not isinstance(lines, list):
            return ("saved calculation lines are missing",)
        by_source: dict[str, Decimal] = {}
        for item in lines:
            if not isinstance(item, Mapping):
                continue
            source_id = str(item.get("emission_source_id", ""))
            by_source[source_id] = policy.add(by_source.get(source_id, Decimal("0")), str(item.get("amount")))
        line_subtotals = {
            "fuel": by_source.get(SOURCE_FUEL, Decimal("0")),
            "calcination": by_source.get(SOURCE_CALCINATION, Decimal("0")),
            "baking": by_source.get(SOURCE_BAKING, Decimal("0")),
            "graphitization": by_source.get(SOURCE_GRAPHITIZATION, Decimal("0")),
            "gas_control": policy.add(by_source.get(SOURCE_FUME, Decimal("0")), by_source.get(SOURCE_FGD, Decimal("0"))),
            "purchased_electricity": by_source.get(SOURCE_PURCHASED_ELECTRICITY, Decimal("0")),
            "purchased_heat": by_source.get(SOURCE_PURCHASED_HEAT, Decimal("0")),
            "exported_electricity": by_source.get(SOURCE_EXPORTED_ELECTRICITY, Decimal("0")),
            "exported_heat": by_source.get(SOURCE_EXPORTED_HEAT, Decimal("0")),
        }
        for key, amount in line_subtotals.items():
            if Decimal(str(source.get(key))) != amount:
                return (f"saved source subtotal {key} differs from persisted calculation lines",)
        es = Decimal("0")
        for key in ("fuel", "calcination", "baking", "graphitization", "gas_control"):
            es = policy.add(es, str(source[key]))
        ei = policy.subtract(
            policy.add(str(source["purchased_electricity"]), str(source["purchased_heat"])),
            policy.add(str(source["exported_electricity"]), str(source["exported_heat"])),
        )
        et = policy.add(es, ei)
        expected = {"ES": es, "EI": ei, "ET": et}
        for name, amount in expected.items():
            if Decimal(str(aggregate.get(name))) != amount:
                return (f"saved trace aggregate {name} does not close",)
        by_id = {str(item.get("line_id")): Decimal(str(item.get("amount"))) for item in lines if isinstance(item, Mapping)}
        stored = {
            "ES": by_id.get("CAR-FLD-DIRECT-RESULT"),
            "EI": by_id.get("CAR-FLD-INDIRECT-RESULT"),
            "ET": by_id.get("CAR-FLD-TOTAL-RESULT"),
        }
        for name, amount in expected.items():
            if stored[name] != amount:
                return (f"saved calculation result {name} differs from persisted aggregation",)
        if Decimal(str(calculation_snapshot.get("total_amount"))) != et:
            return ("saved calculation total differs from persisted ET",)
    except (KeyError, ValueError, ArithmeticError) as exc:
        return (f"saved trace contains invalid arithmetic values: {exc}",)
    return ()


def fuel_volume_emission(afv: str | Decimal | int, fcv: str | Decimal | int, fox: str | Decimal | int) -> Decimal:
    return _mul(afv, fcv, fox, Decimal(44) / Decimal(12))


def fuel_mass_emission(afm: str | Decimal | int, fcm: str | Decimal | int, fox: str | Decimal | int) -> Decimal:
    return _mul(afm, fcm, fox, Decimal(44) / Decimal(12))


def fuel_heat_emission(afh: str | Decimal | int, fch: str | Decimal | int, fox: str | Decimal | int) -> Decimal:
    return _mul(afh, fch, fox, Decimal(44) / Decimal(12))


def fuel_energy_from_volume(afv: str | Decimal | int, hv: str | Decimal | int) -> Decimal:
    return _mul(afv, hv)


def fuel_energy_from_mass(afm: str | Decimal | int, hm: str | Decimal | int) -> Decimal:
    return _mul(afm, hm)


def calcination_emission(gc: object, wfc: object, cc: object, ucc: object, du: object, wfc_c: object, wvar: object, wvar_c: object, k1: object) -> Decimal:
    fixed = (_d(gc) * _d(wfc) - (_d(cc) + _d(ucc) + _d(du)) * _d(wfc_c)) * Decimal(44) / Decimal(12)
    methane_carbon = (_d(gc) * _d(wvar) - _d(cc) * _d(wvar_c)) * _d(k1) * Decimal(44) / Decimal(16)
    return fixed + methane_carbon


def baking_emission(bpm: object, bpmfc: object, bg: object, bgfc: object, bwt: object, bp: object, bpfc: object, bpmvar: object, bgvar: object, k2: object) -> Decimal:
    fixed = (_d(bpm) * _d(bpmfc) + _d(bg) * _d(bgfc) - _d(bwt) - _d(bp) * _d(bpfc)) * Decimal(44) / Decimal(12)
    methane_carbon = (_d(bpm) * _d(bpmvar) + _d(bg) * _d(bgvar)) * _d(k2) * Decimal(44) / Decimal(16)
    return fixed + methane_carbon


def graphitization_emission(gpm: object, gpmfc: object, gta: object, gtafc: object, gwt: object, gp: object, gpfc: object, gpmvar: object, k3: object) -> Decimal:
    fixed = (_d(gpm) * _d(gpmfc) + _d(gta) * _d(gtafc) - _d(gwt) - _d(gp) * _d(gpfc)) * Decimal(44) / Decimal(12)
    methane_carbon = _d(gpm) * _d(gpmvar) * _d(k3) * Decimal(44) / Decimal(16)
    return fixed + methane_carbon


def fume_incineration_emission(q: object, qvar: object, hm: object, fch: object, fox: object, duration: object) -> Decimal:
    return _mul(q, qvar, hm, fch, fox, duration, 24, Decimal(44) / Decimal(12), Decimal("1e-9"))


def fgd_emission(components: Sequence[CarbonateComponent] | Sequence[tuple[object, object, object, object]]) -> Decimal:
    total = Decimal("0")
    for component in components:
        if isinstance(component, CarbonateComponent):
            values = (component.amount, component.carbonate_fraction, component.emission_factor, component.conversion_rate)
        else:
            values = component
        total += _mul(values[0].value if isinstance(values[0], InputValue) else values[0], values[1].value if isinstance(values[1], InputValue) else values[1], values[2].value if isinstance(values[2], ParameterValue) else values[2], values[3].value if isinstance(values[3], InputValue) else values[3])
    return total


def purchased_electricity_emission(quantity_mwh: object, factor: object) -> Decimal:
    return _mul(quantity_mwh, factor)


def purchased_heat_emission(quantity_kg: object, enthalpy_kj_per_kg: object, factor_tco2_per_gj: object) -> Decimal:
    return _mul(quantity_kg, enthalpy_kj_per_kg, factor_tco2_per_gj, Decimal("1e-6"))


def direct_emission(fuel: object, calcination: object, baking: object, graphitization: object, gas_control: object) -> Decimal:
    return _d(fuel) + _d(calcination) + _d(baking) + _d(graphitization) + _d(gas_control)


def indirect_emission(purchased_electricity: object, purchased_heat: object, exported_electricity: object, exported_heat: object) -> Decimal:
    return _d(purchased_electricity) + _d(purchased_heat) - _d(exported_electricity) - _d(exported_heat)


def total_emission(direct: object, indirect: object) -> Decimal:
    return _d(direct) + _d(indirect)


def superheated_steam_enthalpy(
    pressure_mpa: object,
    temperature_c: object,
    *,
    policy: DecimalPolicy | None = None,
) -> tuple[Decimal, bool, tuple[Decimal, Decimal]]:
    """Reproduce historical C.5 lookup results for existing callers."""
    from .carbon_material_legacy_steam import superheated_steam_enthalpy as lookup

    return lookup(pressure_mpa, temperature_c, policy=policy)


def saturated_steam_enthalpy(
    pressure_mpa: object,
    *,
    policy: DecimalPolicy | None = None,
) -> tuple[Decimal, bool, tuple[Decimal, Decimal]]:
    """Reproduce historical C.4 lookup results for existing callers."""
    from .carbon_material_legacy_steam import saturated_steam_enthalpy as lookup

    return lookup(pressure_mpa, policy=policy)


def steam_reference_table_rows(table_id: str) -> tuple[tuple[Decimal, ...], ...]:
    """Return a read-only projection of a historical C.4/C.5 reference table."""
    from .carbon_material_legacy_steam import steam_reference_table_rows as project_rows

    return project_rows(table_id)


def _problem(code: str, level: IssueLevel, message: str, field_id: str | None = None, details: tuple[tuple[str, str], ...] = ()) -> ValidationProblem:
    return ValidationProblem(code, level, message, field_id, details)


def _purchased_electricity_scope_problems(input_value: CarbonMaterialInput) -> tuple[ValidationProblem, ...]:
    problems = []
    purchases = (detail for detail in input_value.electricity_details
                 if detail.acquisition_mode is ElectricityAcquisitionMode.PURCHASED)
    for index, detail in enumerate(purchases, 1):
        mismatches = []
        if detail.enterprise_id != input_value.enterprise_id:
            mismatches.append("主体")
        if detail.accounting_period != input_value.period:
            mismatches.append("期间")
        if mismatches:
            problems.append(_problem(
                "CAR-VAL-PURCHASED-ELECTRICITY-SCOPE", IssueLevel.ERROR,
                f"第 {index} 条购电明细的核算{'、'.join(mismatches)}与本次核算不一致。"
                "请核对原始购电资料和项目的主体、期间，修正明细。表格导入项目可修正后重新导入。",
                detail.detail_id,
            ))
    return tuple(problems)


def _parameter_method(source_kind: ParameterSourceKind) -> ParameterSelectionMethod:
    return {
        ParameterSourceKind.STANDARD_DEFAULT: ParameterSelectionMethod.STANDARD_REQUIRED,
        ParameterSourceKind.STANDARD_SPECIFIED: ParameterSelectionMethod.STANDARD_REQUIRED,
        ParameterSourceKind.MEASURED: ParameterSelectionMethod.ENTERPRISE_MEASURED,
        ParameterSourceKind.CALCULATED: ParameterSelectionMethod.DERIVED,
        ParameterSourceKind.OFFICIAL_PUBLISHED: ParameterSelectionMethod.SYSTEM_RECOMMENDED,
        ParameterSourceKind.USER_DEFINED: ParameterSelectionMethod.MANUAL_OVERRIDE,
        ParameterSourceKind.PROJECT_SPECIFIED: ParameterSelectionMethod.MANUAL_OVERRIDE,
    }[source_kind]


def _unconfirmed_legacy_workbook_power(selection_reason: str | None) -> bool:
    return bool(selection_reason and selection_reason.startswith((
        "附录B提供未核验来源",
        "附录B数值匹配多个目录因子口径",
    )))


@dataclass(frozen=True)
class _CalculationState:
    snapshot_at: datetime
    problems: list[ValidationProblem] = field(default_factory=list)
    snapshots: list[ParameterSnapshot] = field(default_factory=list)
    traces: list[CalculationTrace] = field(default_factory=list)
    lines: list[CalculationLine] = field(default_factory=list)


class CarbonMaterialCalculator:
    """Calculate the frozen ten-source GB/T 32151.34 model in memory."""

    def __init__(
        self,
        *,
        parameter_resolver: ParameterResolver | None = None,
        standard_version: str = STANDARD_VERSION,
        standard_implementation_date: date | None = None,
        policy: DecimalPolicy | None = None,
        unit_service: UnitService | None = None,
        reference_data_identity_provider: Callable[[], Mapping[str, object]] | None = None,
    ) -> None:
        self.policy = policy or DecimalPolicy()
        self.numeric_profile_id = ("GHGTOOL_CARBON_DECIMAL40_CURRENT" if self.policy.precision == 40 and self.policy.rounding == "ROUND_HALF_UP"
                                   else f"GHGTOOL_CARBON_EXPLICIT_P{self.policy.precision}_{self.policy.rounding}")
        self.units = unit_service or UnitService(self.policy)
        self.parameter_resolver = parameter_resolver
        self.standard_version = standard_version
        if standard_implementation_date is not None and not isinstance(standard_implementation_date, date):
            raise DomainValidationError("standard_implementation_date must be a date when supplied")
        self.standard_implementation_date = standard_implementation_date
        self.reference_data_identity_provider = reference_data_identity_provider
        self._calculation_rule_ids: ContextVar[set[str]] = ContextVar("carbon_material_rule_ids")

    @property
    def _effective_rule_ids(self) -> set[str]:
        return self._calculation_rule_ids.get()

    @staticmethod
    def _report_qualification(period: AccountingPeriod) -> ReportQualification:
        if period.period_type is PeriodType.ANNUAL:
            return ReportQualification(
                "CAR-VAL-ANNUAL-REPORT-PERIOD", True, "INFO", None,
                "核算期间为完整年度，可进入年度标准报告资格检查。",
            )
        return ReportQualification(
            "CAR-VAL-ANNUAL-REPORT-PERIOD", False, "ERROR",
            "CAR-VAL-ANNUAL-REPORT-PERIOD",
            "月度或自定义期间可以核算和保存记录，但不符合标准年度报告周期。",
        )

    def _standard_implementation_period_warning(self, period: AccountingPeriod) -> ValidationProblem | None:
        implementation_date = self.standard_implementation_date
        if implementation_date is None:
            return None
        if period.end < implementation_date:
            relation = "BEFORE"
            period_description = "完全早于"
        elif period.start < implementation_date:
            relation = "CROSSES"
            period_description = "跨越"
        else:
            relation = "AFTER"
            period_description = "晚于"
        return _problem(
            "CAR-VAL-STANDARD-IMPLEMENTATION-PERIOD",
            IssueLevel.WARNING,
            f"核算期间{period_description}所选标准的实施日期（{implementation_date.isoformat()}）；系统仍按您选择的 GB/T 32151.34—2024 继续核算。此提醒不阻断核算。",
            details=(
                ("standard_id", STANDARD_ID),
                ("implementation_date", implementation_date.isoformat()),
                ("period_relation", relation),
            ),
        )

    def _effective_rule_snapshot(self) -> dict[str, object]:
        configured = getattr(self.parameter_resolver, "rule_definitions", ()) if self.parameter_resolver else ()
        selected = tuple(rule for rule in configured if rule.rule_id in self._effective_rule_ids)
        body = {
            "rule_ids": tuple(sorted(self._effective_rule_ids)),
            "rules": _snapshot_value(selected),
        }
        stable = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return body | {"snapshot_identity": hashlib.sha256(stable.encode("utf-8")).hexdigest()}

    def _reference_data_snapshot(self, parameter_snapshots: Sequence[ParameterSnapshot]) -> dict[str, object]:
        if self.reference_data_identity_provider is None:
            resolved = _snapshot_value(tuple(parameter_snapshots))
            serialized = json.dumps(resolved, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            return {
                "status": "CAPTURED" if parameter_snapshots else "NO_REFERENCED_PARAMETERS",
                "identity_scope": "resolved_record_parameter_snapshots",
                "content_sha256": hashlib.sha256(serialized.encode("utf-8")).hexdigest(),
            }
        try:
            return {"status": "CAPTURED", **dict(self.reference_data_identity_provider())}
        except Exception as exc:  # a missing optional catalog must not hide calculator outcomes
            resolved = _snapshot_value(tuple(parameter_snapshots))
            serialized = json.dumps(resolved, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            return {
                "status": "FALLBACK_TO_RESOLVED_PARAMETERS",
                "identity_scope": "resolved_record_parameter_snapshots",
                "content_sha256": hashlib.sha256(serialized.encode("utf-8")).hexdigest(),
                "reason": type(exc).__name__,
            }

    def _provenance_snapshot(
        self,
        rule_snapshot: dict[str, object],
        parameter_snapshots: Sequence[ParameterSnapshot],
    ) -> dict[str, object]:
        return {
            "provenance_schema_version": 1,
            "standard": {"standard_id": STANDARD_ID, "version": self.standard_version},
            "mapping": {"version": MAPPING_VERSION, "status": "FROZEN"},
            "calculator": {"algorithm_version": ALGORITHM_VERSION},
            "adopted_business_policy": fuel_power_policy_identity(),
            "adopted_material_policy": material_policy_identity(),
            "adopted_fgd_policy": fgd_policy_identity(),
            "adopted_heat_policy": heat_policy_identity(),
            "effective_rule_set": rule_snapshot,
            "reference_data": self._reference_data_snapshot(parameter_snapshots),
            "numeric_provenance": {
                "contract": "Qingzhou Numeric Contract v1 (project compatibility/adoption)",
                "profile_id": self.numeric_profile_id,
                "precision": self.policy.precision,
                "rounding": self.policy.rounding,
                "display_places": self.policy.display_places,
                "formal_comparison": "full-value exact comparison",
                "business_epsilon": None,
            },
        }

    def _trace_snapshot(
        self,
        calculation_result: CalculationResult,
        traces: Sequence[CalculationTrace],
        parameter_snapshots: Sequence[ParameterSnapshot],
        source_subtotals: Mapping[str, Decimal],
    ) -> dict[str, object]:
        steps: list[dict[str, object]] = []
        configured_rules = getattr(self.parameter_resolver, "rule_definitions", ()) if self.parameter_resolver else ()
        rule_definitions = {rule.rule_id: rule for rule in configured_rules}
        for trace in traces:
            standard_location, mapping_location = _TRACE_LOCATIONS.get(
                trace.formula_id, (trace.standard_location or "", trace.mapping_location or "")
            )
            instance_id = trace.instance_id
            related_parameters = [
                item for item in parameter_snapshots
                if self._parameter_belongs_to_trace(item.detail_id, trace.formula_id, trace.trace_id, instance_id)
            ]
            rule_ids = [trace.source_id] if trace.source_id.startswith("CAR-RULE-") else sorted(self._effective_rule_ids)
            rule_references = [
                {
                    "rule_id": rule_id,
                    "source_location": (
                        rule_definitions[rule_id].source_location
                        if rule_id in rule_definitions
                        else standard_location
                    ),
                    "mapping_location": mapping_location,
                }
                for rule_id in rule_ids
            ]
            steps.append({
                "trace_id": trace.trace_id,
                "process_instance_id": instance_id,
                "formula_id": trace.formula_id,
                "emission_source_id": trace.source_id,
                "input_variables": [
                    {"name": name, "value": str(value), "unit": unit}
                    for name, value, unit in trace.variables
                ],
                "parameter_references": _snapshot_value(tuple(related_parameters)),
                "rule_references": rule_references,
                "intermediate_result": str(trace.amount),
                "unit": trace.unit,
                "calculation_step": trace.substitution,
                "calculation_provenance": dict(trace.provenance),
                "standard_location": trace.standard_location or standard_location,
                "mapping_location": trace.mapping_location or mapping_location,
            })
        # New display evidence uses the exact adopted parameters and the declared
        # profile. It does not alter any emission formula or its operation order.
        by_detail = {item.detail_id:item for item in parameter_snapshots}
        derived_display = {}
        for lhv in parameter_snapshots:
            if not lhv.detail_id.startswith("CAR-FLD-F01-") or not lhv.detail_id.endswith("-LHV"):
                continue
            prefix = lhv.detail_id[:-4]
            carbon = by_detail.get(prefix+"-CARBON")
            if carbon is None or carbon.unit_used != "tC/GJ":
                continue
            unit = "tC/10^4Nm3" if lhv.unit_used in {"GJ/10⁴Nm³","GJ/10^4Nm3"} else "tC/t"
            derived_display[prefix] = {"value":str(self.policy.multiply(lhv.value_used,carbon.value_used)),
                "unit":unit,"source_kind":"CALCULATED","parameter_detail_ids":[lhv.detail_id,carbon.detail_id]}
        source_types = {}
        read_factor = getattr(self.parameter_resolver,"get_factor",None)
        for parameter in parameter_snapshots:
            factor = read_factor(parameter.factor_id) if callable(read_factor) and parameter.factor_id else None
            if factor is not None and parameter.detail_id:
                source_types[parameter.detail_id+"|"+parameter.unit_used] = factor.value_type.value
        direct = Decimal("0")
        for key in ("fuel", "calcination", "baking", "graphitization", "gas_control"):
            direct = self.policy.add(direct, source_subtotals[key])
        indirect = self.policy.subtract(
            self.policy.add(source_subtotals["purchased_electricity"], source_subtotals["purchased_heat"]),
            self.policy.add(source_subtotals["exported_electricity"], source_subtotals["exported_heat"]),
        )
        total = self.policy.add(direct, indirect)
        return {
            "trace_schema_version": 1,
            "standard_id": STANDARD_ID,
            "standard_version": self.standard_version,
            "mapping_version": MAPPING_VERSION,
            "calculated_at": calculation_result.calculated_at.isoformat(),
            "formula_steps": steps,
            "display_evidence_schema_version": 1,
            "derived_display_evidence": derived_display,
            "parameter_source_types": source_types,
            "parameter_snapshots": _snapshot_value(tuple(parameter_snapshots)),
            "effective_rule_ids": sorted(self._effective_rule_ids),
            "source_subtotals": {key: str(value) for key, value in source_subtotals.items()},
            "aggregations": {"ES": str(direct), "EI": str(indirect), "ET": str(total)},
            "calculation_lines": _snapshot_value(calculation_result.lines),
        }

    @staticmethod
    def _parameter_belongs_to_trace(
        detail_id: str | None,
        formula_id: str,
        trace_id: str,
        instance_id: str | None,
    ) -> bool:
        """Associate snapshots by their full detail identity, never a substring."""

        if not detail_id:
            return False
        if detail_id == trace_id:
            return True
        if instance_id is None:
            return False
        exact_prefixes = {
            "CAR-FML-FUEL-001": (f"CAR-FLD-F01-{instance_id}-",),
            "CAR-FML-CALCINATION-001": (f"CAR-FLD-P01-RESULT-{instance_id}-",),
            "CAR-FML-BAKING-001": (f"CAR-FLD-P02-RESULT-{instance_id}-",),
            "CAR-FML-GRAPHITIZATION-001": (f"CAR-FLD-P03-RESULT-{instance_id}-",),
            "CAR-FML-FUME-INCINERATION-001": (f"CAR-FLD-P04A-{instance_id}-",),
            "CAR-FML-FGD-001": (f"CAR-FLD-P04B-{instance_id}-",),
            "CAR-FML-EXPORTED-ELECTRICITY-001": (f"CAR-FLD-POWER-EXPORTED-EF.{instance_id}",),
            "CAR-FML-PURCHASED-HEAT-001": (f"CAR-FLD-HEAT-{instance_id}-",),
            "CAR-FML-EXPORTED-HEAT-001": (f"CAR-FLD-HEAT-{instance_id}-",),
        }.get(formula_id, ())
        if formula_id == "CAR-FML-EXPORTED-ELECTRICITY-001":
            prefix = exact_prefixes[0]
            return detail_id == prefix or detail_id.startswith(prefix + "-")
        return any(detail_id.startswith(prefix) for prefix in exact_prefixes)

    def _quantity(self, value: InputValue | None, expected_unit: str, field_id: str, problems: list[ValidationProblem], *, nonnegative: bool = True) -> Decimal | None:
        if value is None:
            problems.append(_problem("GEN-VAL-REQUIRED-MISSING", IssueLevel.ERROR, f"缺少必填字段 {field_id}。", field_id))
            return None
        try:
            if nonnegative and value.value < 0:
                problems.append(_problem("CAR-VAL-NONNEGATIVE", IssueLevel.ERROR, f"字段 {field_id} 不得为负数。", field_id))
            if value.unit != expected_unit:
                converted = self.units.convert(value.value, value.unit, expected_unit)
            else:
                converted = value.value
            if value.source_level is ActivitySourceLevel.PROXY:
                problems.append(_problem("GEN-VAL-PROXY-DATA", IssueLevel.WARNING, f"字段 {field_id} 使用替代数据。", field_id))
            return converted
        except (UnitError, ValueError) as exc:
            problems.append(_problem("GEN-VAL-UNIT-INCOMPATIBLE", IssueLevel.ERROR, f"字段 {field_id} 单位 {value.unit} 无法转换为 {expected_unit}：{exc}", field_id))
            return None

    def _ratio(self, value: InputValue | None, field_id: str, problems: list[ValidationProblem], *, required: bool = True) -> Decimal | None:
        if value is None:
            if required:
                problems.append(_problem("GEN-VAL-REQUIRED-MISSING", IssueLevel.ERROR, f"缺少百分比/比例字段 {field_id}。", field_id))
            return None
        try:
            converted = self.units.convert(value.value, value.unit, "ratio") if value.unit != "ratio" else value.value
        except (UnitError, ValueError) as exc:
            problems.append(_problem("GEN-VAL-UNIT-INCOMPATIBLE", IssueLevel.ERROR, f"字段 {field_id} 不是可识别的比例：{exc}", field_id))
            return None
        if not Decimal("0") <= converted <= Decimal("1"):
            problems.append(_problem("CAR-VAL-PERCENT-RANGE", IssueLevel.ERROR, f"字段 {field_id} 必须处于 0% 到 100% 范围内。", field_id))
        return converted

    @staticmethod
    def _check_parameter_semantics(value: Decimal, expected_unit: str, field_id: str, problems: list[ValidationProblem]) -> None:
        """Apply the one Domain gate for numeric ParameterValues, regardless of provenance."""
        if expected_unit == "ratio":
            if not Decimal("0") <= value <= Decimal("1"):
                problems.append(_problem("CAR-VAL-PARAMETER-RATIO-RANGE", IssueLevel.ERROR, f"参数 {field_id} 必须处于 0 到 1 之间。", field_id))
            return
        nonnegative_units = {
            "tC/GJ", "tC/t", "tC/10^4Nm3", "tCO2/GJ", "tCO₂/GJ", "tCO2/t",
            "tCO2/MWh", "tCO₂/MWh", "GJ", "GJ/t", "GJ/10⁴Nm³", "GJ/GJ", "kJ/kg",
        }
        if expected_unit in nonnegative_units and value < 0:
            problems.append(_problem("CAR-VAL-PARAMETER-NONNEGATIVE", IssueLevel.ERROR, f"参数 {field_id} 不得为负数。", field_id))

    def _parameter(self, value: ParameterValue | None, expected_unit: str, field_id: str, snapshots: list[ParameterSnapshot], problems: list[ValidationProblem], snapshot_at: datetime, *, required: bool = True) -> Decimal | None:
        if value is None:
            if required:
                problems.append(_problem("GEN-VAL-REQUIRED-MISSING", IssueLevel.ERROR, f"缺少参数 {field_id}。", field_id))
            return None
        try:
            converted = self.units.convert(value.value, value.unit, expected_unit) if value.unit != expected_unit else value.value
        except (UnitError, ValueError) as exc:
            problems.append(_problem("GEN-VAL-UNIT-INCOMPATIBLE", IssueLevel.ERROR, f"参数 {field_id} 单位 {value.unit} 无法转换为 {expected_unit}：{exc}", field_id))
            return None
        try:
            self._check_parameter_semantics(converted, expected_unit, field_id, problems)
            source_incomplete = value.source_id is None or value.source_version is None or value.source_location is None
            if source_incomplete:
                if value.source_kind in {
                    ParameterSourceKind.MEASURED,
                    ParameterSourceKind.CALCULATED,
                    ParameterSourceKind.USER_DEFINED,
                    ParameterSourceKind.PROJECT_SPECIFIED,
                }:
                    problems.append(_problem(
                        "CAR-VAL-FACTOR-SOURCE", IssueLevel.WARNING,
                        f"参数 {field_id} 的来源未关联目录来源编号或版本；本次仍按录入数值计算。", field_id,
                    ))
                else:
                    problems.append(_problem("CAR-VAL-FACTOR-SOURCE", IssueLevel.ERROR, f"参数 {field_id} 缺少来源、版本或定位。", field_id))
            snapshot_id = f"{field_id}.parameter-snapshot"
            snapshots.append(
                ParameterSnapshot(
                    snapshot_id=snapshot_id,
                    parameter_id=value.parameter_id,
                    factor_id=value.factor_id,
                    value_used=converted,
                    unit_used=expected_unit,
                    source_id=value.source_id,
                    source_version=value.source_version,
                    selection_method=_parameter_method(value.source_kind),
                    selection_reason=value.selection_reason,
                    standard_id=STANDARD_ID,
                    snapshot_at=snapshot_at,
                    factor_version=value.source_version,
                    source_location=value.source_location,
                    factor_year=value.factor_year,
                    detail_id=field_id,
                    evidence_ref_ids=value.evidence_ref_ids,
                )
            )
            if value.source_kind is ParameterSourceKind.USER_DEFINED:
                problems.append(_problem("GEN-VAL-CUSTOM-FACTOR", IssueLevel.WARNING, f"参数 {field_id} 使用用户自定义值。", field_id))
            return converted
        except DomainValidationError as exc:
            problems.append(_problem("GEN-VAL-FACTOR-SOURCE", IssueLevel.ERROR, f"参数 {field_id} 无法形成快照：{exc}", field_id))
            return None

    def _basis(self, item: _MaterialProcessInput, field_id: str, problems: list[ValidationProblem]) -> None:
        mass_basis = item.mass_basis
        composition_basis = item.composition_basis
        normalized = item.normalized_basis
        fixed_kind = item.fixed_carbon_component_kind
        volatile_kind = item.volatile_matter_component_kind
        if fixed_kind is not MaterialComponentKind.FIXED_CARBON:
            problems.append(_problem("CAR-VAL-MATERIAL-COMPONENT-KIND", IssueLevel.ERROR, f"{field_id} 的固定碳字段性质必须为 FIXED_CARBON。", f"{field_id}.fixed-carbon"))
        if volatile_kind is not MaterialComponentKind.VOLATILE_MATTER:
            problems.append(_problem("CAR-VAL-MATERIAL-COMPONENT-KIND", IssueLevel.ERROR, f"{field_id} 的挥发分字段性质必须为 VOLATILE_MATTER。", f"{field_id}.volatile-matter"))
        if mass_basis is MaterialBasis.UNKNOWN or composition_basis is MaterialBasis.UNKNOWN or mass_basis is not composition_basis:
            problems.append(_problem("CAR-VAL-MATERIAL-BASIS-CONSISTENCY", IssueLevel.ERROR, f"{field_id} 的物料和成分基准未知或不一致。", field_id))
        elif mass_basis is not MaterialBasis.RECEIVED:
            if not item.conversion_evidence or normalized is not MaterialBasis.RECEIVED:
                problems.append(_problem("CAR-VAL-MATERIAL-BASIS-CONVERSION", IssueLevel.ERROR, f"{field_id} 非收到基数据尚未确认已换算为收到基。", field_id))

    def _process_default(self, value: ParameterValue | None, parameter_id: str, field_id: str,
                         snapshots: list[ParameterSnapshot], problems: list[ValidationProblem],
                         snapshot_at: datetime, accounting_period: AccountingPeriod) -> Decimal | None:
        subject_id = PROCESS_DEFAULTS[parameter_id][1]
        if not isinstance(self.parameter_resolver, CarbonMaterialParameterResolver):
            problems.append(_problem("CAR-VAL-NATIONAL-DEFAULT-UNAVAILABLE", IssueLevel.ERROR,
                "缺少本工序适用的国家因子库挥发分折算系数。", field_id))
            return None
        context = ParameterResolutionContext(
            parameter_id=parameter_id, standard_id=STANDARD_ID, subject_id=subject_id,
            parameter_type=ParameterType.PROCESS_DEFAULT_PARAMETER, accounting_period=accounting_period,
            confirmed_factor_id=value.factor_id if value else None,
            confirmation_reason="核对草稿原采用的挥发分折算系数" if value and value.factor_id else None,
        )
        resolution = self.parameter_resolver.resolve(context)
        if national_binding_for(self.parameter_resolver, resolution) is None:
            problems.append(_problem("CAR-VAL-NATIONAL-DEFAULT-UNAVAILABLE", IssueLevel.ERROR,
                "本工序缺少适用的国家因子库挥发分折算系数。原草稿值可查看，请重新确认采用依据。", field_id))
            return None
        if value is not None and not self._factor_value_matches(value, resolution.recommended.factor):
            problems.append(_problem("CAR-VAL-PARAMETER-BINDING-MISMATCH", IssueLevel.ERROR,
                "草稿的挥发分折算系数与当前适用的国家因子库条目不一致。请重新确认采用依据。", field_id))
            return None
        return self._resolve_parameter(context, snapshots, problems, snapshot_at,
                                       detail_id=field_id, resolved=resolution)

    def _resolve_parameter(self, context: ParameterResolutionContext, snapshots: list[ParameterSnapshot], problems: list[ValidationProblem], snapshot_at: datetime, *, detail_id: str | None = None, resolved=None) -> Decimal | None:
        if self.parameter_resolver is None:
            problems.append(_problem("CAR-VAL-PARAMETER-RESOLVER-MISSING", IssueLevel.ERROR, f"参数 {context.parameter_id} 没有接入 G05 参数解析服务。", context.parameter_id))
            return None
        resolution = resolved if resolved is not None else self.parameter_resolver.resolve(context)
        if resolution.context != context:
            raise DomainValidationError("已解析参数与当前核算上下文不一致。")
        self._effective_rule_ids.update(resolution.effective_rules.rule_ids)
        problems.extend(resolution.warnings)
        if resolution.blocked or resolution.recommended is None or resolution.selection_method is None:
            return None
        try:
            snapshot = resolution.to_snapshot(f"{detail_id or context.parameter_id}.parameter-snapshot", snapshot_at, detail_id=detail_id)
            national_binding = national_binding_for(self.parameter_resolver, resolution)
            if national_binding is not None:
                snapshot = replace(snapshot, source_version=national_binding.source_version,
                                   national_factor=national_binding.national_factor)
            snapshots.append(snapshot)
        except DomainValidationError as exc:
            problems.append(_problem("GEN-VAL-FACTOR-SOURCE", IssueLevel.ERROR, f"参数 {context.parameter_id} 无法形成快照：{exc}", context.parameter_id))
            return None
        factor = resolution.recommended.factor
        self._check_parameter_semantics(factor.value, factor.unit, context.parameter_id, problems)
        return factor.value

    def _source_check(self, input_value: CarbonMaterialInput, source_id: str, payload_present: bool, problems: list[ValidationProblem]) -> EmissionSourceStatus:
        status = input_value.status_for(source_id, payload_present)
        if status is EmissionSourceStatus.UNCONFIRMED:
            problems.append(_problem("GEN-VAL-SOURCE-UNCONFIRMED", IssueLevel.ERROR, f"排放源 {source_id} 尚未确认是否涉及。", source_id))
        if status is EmissionSourceStatus.NOT_INVOLVED and payload_present:
            problems.append(_problem("CAR-VAL-SOURCE-CONFLICT", IssueLevel.ERROR, f"排放源 {source_id} 标记为不涉及但仍有输入。", source_id))
        if status is EmissionSourceStatus.INVOLVED and not payload_present:
            problems.append(_problem("GEN-VAL-REQUIRED-MISSING", IssueLevel.ERROR, f"排放源 {source_id} 已标记涉及但缺少输入。", source_id))
        return status

    def _electricity_source_policy_invalid(self, resolution, *, direction, attribute,
                                          problems, field_id, other=False) -> bool:
        if national_binding_for(self.parameter_resolver, resolution) is not None:
            return False
        if not other and attribute != "NONFOSSIL":
            problems.append(_problem(
                "CAR-VAL-NATIONAL-DEFAULT-UNAVAILABLE", IssueLevel.ERROR,
                "当前电力缺省值缺少适用的国家因子库来源。请重新确认地区、期间或因子来源。",
                field_id,
            ))
            return True
        if other:
            context = {"source_path": "ARBITRARY_OVERRIDE", "direction": direction,
                       "attribute": attribute, "business_source": "OTHER"}
        elif self.parameter_resolver is None or resolution is None:
            context = {"origin": "CATALOG", "binding_status": "PENDING",
                       "direction": direction, "attribute": attribute}
        else:
            context = electricity_source_context(self.parameter_resolver, resolution,
                                                 direction=direction, attribute=attribute)
            context["business_source"] = "STANDARD_DEFAULT"
        outcome = evaluate_fuel_power_field("electricity.factor", context)
        if outcome["status"] == "READY":
            return False
        problems.append(_problem(
            "CAR-VAL-ELECTRICITY-SOURCE-POLICY", IssueLevel.ERROR,
            "所选电力因子的来源身份、方向、属性或适用绑定尚未核实，请重新选择；不自动改用其他因子。",
            field_id,
        ))
        return True

    def _fuel_default_binding(
        self,
        value: ParameterValue | None,
        subject_id: str | None,
        parameter_type: ParameterType,
        accounting_period: AccountingPeriod,
    ):
        if value is None or not subject_id or self.parameter_resolver is None:
            return None
        field_id = {
            ParameterType.LOWER_HEATING_VALUE: "fuel.lhv",
            ParameterType.CARBON_CONTENT_PER_HEAT: "fuel.fch",
            ParameterType.OXIDATION_RATE: "fuel.oxidation",
        }[parameter_type]
        context = fuel_source_context(
            field_id, resolver=self.parameter_resolver, origin=InputOrigin.CATALOG,
            subject_id=subject_id, accounting_period=accounting_period,
            selected_factor_id=value.factor_id,
        )
        if context.get("binding_status") != "VERIFIED" or context.get("parameter_id") != value.parameter_id:
            return None
        resolution = self.parameter_resolver.resolve(ParameterResolutionContext(
            parameter_id=value.parameter_id, standard_id=STANDARD_ID, accounting_period=accounting_period,
            subject_id=subject_id, parameter_type=parameter_type, confirmed_factor_id=value.factor_id,
            confirmation_reason="核对燃料当前明确选择" if value.factor_id else None,
        ))
        self._effective_rule_ids.update(resolution.effective_rules.rule_ids)
        return resolution if not resolution.blocked and resolution.recommended is not None else None

    def _factor_value_matches(self, value: ParameterValue, factor: object) -> bool:
        expected_source_kind = {
            ValueType.STANDARD_SPECIFIED: ParameterSourceKind.STANDARD_SPECIFIED,
            ValueType.STANDARD_DEFAULT: ParameterSourceKind.STANDARD_DEFAULT,
            ValueType.GOVERNMENT_PUBLISHED: ParameterSourceKind.OFFICIAL_PUBLISHED,
            ValueType.SCIENTIFIC_REFERENCE: ParameterSourceKind.USER_DEFINED,
            ValueType.MEASURED: ParameterSourceKind.MEASURED,
            ValueType.DERIVED: ParameterSourceKind.CALCULATED,
            ValueType.SYSTEM_CONSTANT: ParameterSourceKind.CALCULATED,
            ValueType.HISTORICAL: ParameterSourceKind.USER_DEFINED,
        }.get(getattr(factor, "value_type", None))
        if (
            value.factor_id != getattr(factor, "factor_id", None)
            or value.parameter_id != getattr(factor, "parameter_id", None)
            or value.source_kind is not expected_source_kind
            or value.source_id != getattr(factor, "source_id", None)
            or value.source_version != getattr(factor, "version", None)
            or value.source_location != getattr(factor, "source_location", None)
            or value.factor_year != getattr(factor, "factor_year", None)
        ):
            return False
        try:
            normalized = self.units.convert(value.value, value.unit, factor.unit) if value.unit != factor.unit else value.value
        except (UnitError, ValueError):
            return False
        return normalized == factor.value

    def _registered_factor_value_matches(self, value: ParameterValue) -> bool:
        if self.parameter_resolver is None or value.factor_id is None:
            return False
        factor = self.parameter_resolver.repository.get_factor(value.factor_id)
        return factor is not None and self._factor_value_matches(value, factor)

    @staticmethod
    def _source_kind_for_policy(value: object | None) -> str | None:
        if value is None:
            return None
        if isinstance(value, ParameterValue):
            return value.source_kind.value
        return "UNSPECIFIED"

    def _append_source_policy_problem(
        self,
        field_id: str,
        value: object | None,
        problems: list[ValidationProblem],
        *,
        origin: InputOrigin | None = None,
        has_resolver_binding: bool = False,
        carbonate_component_count: int = 1,
        input_basis: str | None = None,
        problem_field_id: str | None = None,
        resolved_context: Mapping[str, str] | None = None,
    ) -> bool:
        issue = validate_parameter_source_policy(
            field_id,
            self._source_kind_for_policy(value),
            origin=origin,
            has_resolver_binding=has_resolver_binding,
            carbonate_component_count=carbonate_component_count,
            input_basis=input_basis,
            resolved_context=resolved_context,
        )
        if issue is None:
            return False
        _policy_field, code, message = issue
        problems.append(_problem(code, IssueLevel.ERROR, message, problem_field_id or field_id))
        return True

    def _fuel(self, item: FuelInput, snapshots: list[ParameterSnapshot], problems: list[ValidationProblem], snapshot_at: datetime, *, accounting_period: AccountingPeriod) -> Decimal | None:
        if item.path is FuelPath.HEAT and item.lower_heating_value is not None:
            problems.append(_problem(
                "CAR-VAL-FUEL-LHV-NOT-APPLICABLE",
                IssueLevel.ERROR,
                "热量路径的活动量已经是热量，不应再填写低位发热量；请清空该字段。",
                f"CAR-FLD-F01-{item.fuel_id}-LHV",
            ))
            return None
        origin = infer_fuel_origin(item.fuel_type.value if item.fuel_type else None, item.origin)
        direct = item.lower_heating_value is None and item.path is not FuelPath.HEAT
        binding_by_field = {
            "fuel.lhv": self._fuel_default_binding(
                item.lower_heating_value, item.catalog_subject_id, ParameterType.LOWER_HEATING_VALUE, accounting_period,
            ) if origin is InputOrigin.CATALOG and isinstance(item.lower_heating_value, ParameterValue) and (item.lower_heating_value.source_kind in STANDARD_PARAMETER_SOURCE_KINDS or item.lower_heating_value.factor_id is not None) else None,
            "fuel.fch": self._fuel_default_binding(
                item.carbon_content, item.catalog_subject_id, ParameterType.CARBON_CONTENT_PER_HEAT, accounting_period,
            ) if origin is InputOrigin.CATALOG and not direct and isinstance(item.carbon_content, ParameterValue) and (item.carbon_content.source_kind in STANDARD_PARAMETER_SOURCE_KINDS or item.carbon_content.factor_id is not None) else None,
            "fuel.oxidation": self._fuel_default_binding(
                item.oxidation_rate, item.catalog_subject_id, ParameterType.OXIDATION_RATE, accounting_period,
            ) if origin is InputOrigin.CATALOG and isinstance(item.oxidation_rate, ParameterValue) and (item.oxidation_rate.source_kind in STANDARD_PARAMETER_SOURCE_KINDS or item.oxidation_rate.factor_id is not None) else None,
        }
        policy_fields = []
        if direct:
            policy_fields.append(("fuel.direct_carbon", item.carbon_content, False, "CARBON"))
        else:
            if item.lower_heating_value is not None:
                policy_fields.append(("fuel.lhv", item.lower_heating_value, binding_by_field["fuel.lhv"] is not None, "LHV"))
            policy_fields.append(("fuel.fch", item.carbon_content, binding_by_field["fuel.fch"] is not None, "CARBON"))
        policy_fields.append(("fuel.oxidation", item.oxidation_rate, binding_by_field["fuel.oxidation"] is not None, "FOX"))
        source_contexts = {
            field: fuel_source_context(
                field, resolver=self.parameter_resolver, origin=origin,
                subject_id=item.catalog_subject_id, accounting_period=accounting_period,
                selected_factor_id=getattr(value, "factor_id", None),
            ) for field, value, _bound, _suffix in policy_fields
        }
        policy_invalid = False
        for policy_field, value, is_bound, suffix in policy_fields:
            row_field_id = f"CAR-FLD-F01-{item.fuel_id}-{suffix}"
            policy_invalid |= self._append_source_policy_problem(
                policy_field, value, problems, origin=origin, has_resolver_binding=is_bound,
                input_basis="DIRECT" if policy_field == "fuel.direct_carbon" else "HEAT_CONTENT" if policy_field in {"fuel.lhv", "fuel.fch"} else None,
                problem_field_id=row_field_id,
                resolved_context=source_contexts[policy_field],
            )
        if policy_invalid:
            return None
        for policy_field, value, is_bound, suffix in policy_fields:
            if value is None or not isinstance(value, ParameterValue):
                continue
            bound = binding_by_field.get(policy_field)
            candidate = bound.recommended.factor if bound is not None else None
            has_factor_identity = value.factor_id is not None
            if value.source_kind in STANDARD_PARAMETER_SOURCE_KINDS or value.source_kind is ParameterSourceKind.OFFICIAL_PUBLISHED:
                matches = candidate is not None and self._factor_value_matches(value, candidate)
                if policy_field in {"fuel.fch", "fuel.oxidation"}:
                    matches = matches and national_binding_for(self.parameter_resolver, bound) is not None
            elif has_factor_identity:
                matches = self._registered_factor_value_matches(value)
            else:
                continue
            if not matches:
                label = parameter_source_policy(
                    policy_field, origin=origin, has_resolver_binding=is_bound,
                    resolved_context=source_contexts[policy_field],
                    input_basis="DIRECT" if policy_field == "fuel.direct_carbon" else "HEAT_CONTENT" if policy_field in {"fuel.lhv", "fuel.fch"} else None,
                ).short_label
                problems.append(_problem(
                    "CAR-VAL-PARAMETER-BINDING-MISMATCH", IssueLevel.ERROR,
                    f"{label}与当前核验的参数来源信息不一致，请重新选择适用来源。",
                    f"CAR-FLD-F01-{item.fuel_id}-{suffix}",
                ))
                return None
        units = FUEL_QUANTITIES[item.path.value]
        activity = self._quantity(item.activity, units.activity_unit, f"CAR-FLD-F01-{item.fuel_id}-ACTIVITY", problems)
        if item.lower_heating_value is not None:
            lhv = self._parameter(item.lower_heating_value, units.lhv_unit, f"CAR-FLD-F01-{item.fuel_id}-LHV", snapshots, problems, snapshot_at)
        else:
            lhv = None
        carbon_unit = "tC/GJ" if lhv is not None else units.direct_carbon_unit
        def adopted(meaning, value, unit, suffix):
            field_id = f"CAR-FLD-F01-{item.fuel_id}-{suffix}"
            resolution = binding_by_field.get(meaning)
            if national_binding_for(self.parameter_resolver, resolution) is not None:
                return self._resolve_parameter(resolution.context, snapshots, problems, snapshot_at,
                                               detail_id=field_id, resolved=resolution)
            return self._parameter(value, unit, field_id, snapshots, problems, snapshot_at)

        carbon = adopted("fuel.fch", item.carbon_content, carbon_unit, "CARBON")
        fox = adopted("fuel.oxidation", item.oxidation_rate, "ratio", "FOX")
        if activity is None or carbon is None or fox is None:
            return None
        if lhv is not None:
            energy = fuel_energy_from_volume(activity, lhv) if item.path is FuelPath.VOLUME else fuel_energy_from_mass(activity, lhv)
            return fuel_heat_emission(energy, carbon, fox)
        formula = {
            FuelPath.VOLUME: fuel_volume_emission,
            FuelPath.MASS: fuel_mass_emission,
            FuelPath.HEAT: fuel_heat_emission,
        }[item.path]
        return formula(activity, carbon, fox)

    def _heat_factor(self, line: HeatInput, snapshots: list[ParameterSnapshot], problems: list[ValidationProblem], snapshot_at: datetime, *, energy_direction: str, accounting_period: AccountingPeriod) -> Decimal | None:
        explicit = line.factor
        measured = line.factor_mode is HeatFactorMode.MEASURED or (
            line.factor_mode is None and explicit is not None and explicit.source_kind is ParameterSourceKind.MEASURED)
        field_id = f"CAR-FLD-HEAT-{line.line_id}-EF3"
        if explicit is not None:
            self._check_parameter_semantics(explicit.value, "tCO2/GJ", field_id, problems)
        if measured:
            if explicit is None:
                problems.append(_problem("CAR-VAL-HEAT-FACTOR-MISSING", IssueLevel.ERROR,
                    "您选择了使用实测热力因子，请填写因子数值。", field_id))
                return None
            if explicit.source_kind is not ParameterSourceKind.MEASURED:
                problems.append(_problem("CAR-VAL-HEAT-SOURCE-POLICY", IssueLevel.ERROR,
                    "已选择实测热力因子，但数值来源身份不一致。", field_id))
                return None
            if evaluate_heat_factor({"origin": "CUSTOM", "binding_status": "ABSENT", "business_source": "MEASURED"})["status"] != "READY":
                raise DomainValidationError("实测热力规则资源不允许当前选择")
            factor = self._parameter(explicit, "tCO2/GJ", field_id, snapshots, problems, snapshot_at)
            if line.factor_source_note is None and explicit.source_location is not None:
                problems.append(_problem("CAR-VAL-FACTOR-SOURCE", IssueLevel.WARNING,
                    "实测热力因子未填写来源说明；本次仍按您提供的数值计算。", field_id))
            return factor
        if explicit is not None and (explicit.source_kind not in {ParameterSourceKind.STANDARD_DEFAULT, ParameterSourceKind.OFFICIAL_PUBLISHED} or not explicit.factor_id):
            problems.append(_problem("CAR-VAL-HEAT-SOURCE-POLICY", IssueLevel.ERROR,
                "热力缺省数值缺少可核验的目录身份，或与所选来源不一致；请重新明确选择，不按数值猜测来源。", field_id))
            return None
        if self.parameter_resolver is None:
            problems.append(_problem("CAR-VAL-HEAT-FACTOR-DEFAULT", IssueLevel.ERROR,
                "当前无法从标准参数目录读取热力排放因子；请检查目录，或明确提供有依据的实测因子。", field_id))
            return None
        context = ParameterResolutionContext(
            parameter_id="heat_emission_factor_default", standard_id=STANDARD_ID,
            parameter_type=ParameterType.HEAT_EMISSION_FACTOR, subject_id="purchased_heat",
            accounting_period=accounting_period, emission_source_type=energy_direction,
            extra_context=(("energy_direction", energy_direction),),
            confirmed_factor_id=explicit.factor_id if explicit is not None else None,
            confirmation_reason="保留明确选择的热力目录因子" if explicit is not None else None,
        )
        actual_resolution = self.parameter_resolver.resolve(context)
        if national_binding_for(self.parameter_resolver, actual_resolution) is not None:
            if explicit is not None and not self._factor_value_matches(explicit, actual_resolution.recommended.factor):
                problems.append(_problem("CAR-VAL-PARAMETER-BINDING-MISMATCH", IssueLevel.ERROR,
                    "草稿的热力因子与当前适用的国家因子库条目不一致，请重新确认来源。", field_id))
                return None
            return self._resolve_parameter(context, snapshots, problems, snapshot_at,
                                           detail_id=field_id, resolved=actual_resolution)
        self._effective_rule_ids.update(actual_resolution.effective_rules.rule_ids)
        problems.append(_problem("CAR-VAL-HEAT-SOURCE-POLICY", IssueLevel.ERROR,
            "本期没有适用的已核验国家因子库热力缺省值，或原选来源已失效。请重新确认来源或采用供热单位实测值。",
            field_id))
        return None

    def _enthalpy(self, line: HeatInput, problems: list[ValidationProblem]) -> SteamEnthalpyEvaluation | None:
        from .carbon_material_heat import evaluate_known_enthalpy
        field_id = f"CAR-FLD-HEAT-{line.line_id}-HM"
        if not line.manual_enthalpy:
            from .carbon_material_steam_if97 import evaluate_if97_steam
            if line.pressure_mpa is None:
                problems.append(_problem("CAR-VAL-STEAM-STATE", IssueLevel.ERROR,
                    "自动蒸汽焓需要填写蒸汽压力（绝压）。", f"CAR-FLD-HEAT-{line.line_id}-PRESSURE"))
                return None
            try:
                pressure_units = UnitService(self.policy, (
                    UnitDefinition("heat_pressure_mpa", "MPa", "pressure", Decimal("1")),
                    UnitDefinition("heat_pressure_kpa", "kPa", "pressure", Decimal("0.001")),
                    UnitDefinition("heat_pressure_pa", "Pa", "pressure", Decimal("0.000001")),
                    UnitDefinition("heat_pressure_bar", "bar", "pressure", Decimal("0.1")),
                ))
                pressure = pressure_units.convert(self.policy.parse(line.pressure_mpa.value), line.pressure_mpa.unit, "MPa")
                temperature = None
                if line.steam_kind is SteamKind.SUPERHEATED:
                    if line.temperature_c is None:
                        raise DomainValidationError("自动过热蒸汽焓需要填写蒸汽温度。")
                    raw_temperature = self.policy.parse(line.temperature_c.value)
                    if line.temperature_c.unit in {"C", "°C", "℃", "degC"}:
                        temperature = raw_temperature
                    elif line.temperature_c.unit == "K":
                        if not Decimal("273.15") <= raw_temperature <= Decimal("2273.15"):
                            raise DomainValidationError("自动过热蒸汽温度超出IF97有效域。")
                        temperature = self.policy.subtract(raw_temperature, Decimal("273.15"))
                    else:
                        raise DomainValidationError("自动蒸汽温度仅接受摄氏度或K，不猜测其他单位。")
                automatic = evaluate_if97_steam(steam_kind=line.steam_kind, pressure_mpa=pressure,
                    temperature_c=temperature, policy=self.policy, numeric_profile_id=self.numeric_profile_id)
                metadata = (
                    ("enthalpy_method_version", automatic.method_version),
                    ("property_numeric_profile_id", automatic.numeric_profile_id),
                    ("property_representation", "IEEE-754 binary64; not Decimal40 property accuracy"),
                    ("property_implementation", automatic.implementation),
                    ("property_implementation_version", automatic.implementation_version),
                    ("property_implementation_revision", automatic.implementation_revision),
                    ("property_dependency_versions", json.dumps(dict(automatic.dependency_versions), sort_keys=True)),
                    ("declared_steam_state", automatic.declared_state),
                    ("actual_phase", automatic.actual_phase),
                    ("normalized_pressure_mpa_lexeme", automatic.input_pressure_lexeme),
                    ("normalized_temperature_c_lexeme", automatic.input_temperature_lexeme or ""),
                    ("property_output_kj_per_kg_lexeme", automatic.output_enthalpy_lexeme),
                    ("property_working_pressure_pa_lexeme", automatic.working_pressure_pa_lexeme),
                    ("property_working_temperature_k_lexeme", automatic.working_temperature_k_lexeme or ""),
                    ("property_library_output_j_per_kg_lexeme", automatic.library_output_j_per_kg_lexeme),
                    ("property_quality_lexeme", automatic.quality_lexeme or ""),
                    ("raw_pressure_value", str(line.pressure_mpa.value)), ("raw_pressure_unit", line.pressure_mpa.unit),
                    ("raw_temperature_value", str(line.temperature_c.value) if line.temperature_c is not None else ""),
                    ("raw_temperature_unit", line.temperature_c.unit if line.temperature_c is not None else ""),
                )
                return SteamEnthalpyEvaluation(automatic.enthalpy_kj_per_kg, None, "IF97", None, False,
                                              method_provenance=metadata)
            except (DomainValidationError, UnitError, ValueError, ArithmeticError) as exc:
                problems.append(_problem("CAR-VAL-STEAM-STATE", IssueLevel.ERROR, str(exc),
                    f"CAR-FLD-HEAT-{line.line_id}-TEMPERATURE" if line.steam_kind is SteamKind.SUPERHEATED else f"CAR-FLD-HEAT-{line.line_id}-PRESSURE"))
                return None
        try:
            evaluation = evaluate_known_enthalpy(line, policy=self.policy, numeric_profile_id=self.numeric_profile_id)
        except DomainValidationError as exc:
            problems.append(_problem("CAR-VAL-STEAM-ENTHALPY-MISSING" if line.enthalpy is None else "CAR-VAL-STEAM-ENTHALPY-INVALID",
                                     IssueLevel.ERROR, str(exc), field_id))
            return None
        if evaluation.value <= 0:
            problems.append(_problem("CAR-VAL-STEAM-MANUAL-RANGE", IssueLevel.WARNING,
                "已知蒸汽焓值不大于0，请确认；本次仍按您填写的数值计算。", field_id))
        if line.enthalpy.source_level is ActivitySourceLevel.PROXY:
            problems.append(_problem("GEN-VAL-PROXY-DATA", IssueLevel.WARNING, "蒸汽焓值使用替代数据，请确认。", field_id))
        return evaluation

    def _steam_trace_provenance(self, line: HeatInput, evaluation: SteamEnthalpyEvaluation) -> tuple[tuple[str, str], ...]:
        from .carbon_material_heat import KNOWN_ENTHALPY_METHOD_VERSION
        entries: list[tuple[str, str]] = [
            ("enthalpy_method_version", dict(evaluation.method_provenance).get("enthalpy_method_version", KNOWN_ENTHALPY_METHOD_VERSION)),
            ("numeric_profile_id", self.numeric_profile_id),
            ("source_boundary", line.source_boundary),
            ("fuel_emissions_accounted", str(line.fuel_emissions_accounted)),
            ("enthalpy_source", "用户手动填写" if evaluation.source == "USER_MANUAL" else "IAPWS-IF97自动物性"),
            ("standard", "GB/T 32151.34—2024"),
            ("table", evaluation.table_id or ""),
            ("pressure_basis", "绝压（MPa）"),
            ("enthalpy_used_kj_per_kg", str(evaluation.value)),
        ]
        if evaluation.reference_value is not None:
            entries.append(("automatic_reference_enthalpy_kj_per_kg", str(evaluation.reference_value)))
        if line.steam_amount_t is not None:
            entries.append(("input_steam_amount_t", str(line.steam_amount_t.value)))
        if line.factor_mode is not None:
            entries.append(("heat_factor_source", "企业实测值" if line.factor_mode is HeatFactorMode.MEASURED else "国家因子库缺省值"))
        if line.factor_source_note:
            entries.append(("heat_factor_source_note", line.factor_source_note))
        if evaluation.pressure_bounds is not None:
            entries.extend((
                ("pressure_lower_node_mpa", str(evaluation.pressure_bounds[0])),
                ("pressure_upper_node_mpa", str(evaluation.pressure_bounds[1])),
            ))
        if evaluation.temperature_bounds is not None:
            entries.extend((
                ("temperature_lower_node_c", str(evaluation.temperature_bounds[0])),
                ("temperature_upper_node_c", str(evaluation.temperature_bounds[1])),
            ))
        if evaluation.interpolated:
            entries.append(("interpolation", "线性内插；" + ALGORITHM_VERSION))
        entries.extend((key,value) for key,value in evaluation.method_provenance if key not in dict(entries))
        return tuple(entries)

    @with_declared_numeric_profile
    def calculate(self, input_value: CarbonMaterialInput, *, calculated_at: datetime | None = None) -> CarbonMaterialCalculationOutcome:
        if not isinstance(input_value, CarbonMaterialInput):
            raise DomainValidationError("input_value must be a CarbonMaterialInput")
        snapshot_at = calculated_at or datetime.now(timezone.utc)
        if snapshot_at.tzinfo is None:
            raise DomainValidationError("calculated_at must be timezone-aware")
        token = self._calculation_rule_ids.set(set())
        try:
            return self._calculate(input_value, snapshot_at)
        except DecimalException:
            problem = _problem("CAR-VAL-NUMBER", IssueLevel.ERROR, "输入数值超出计算范围，请检查数量、单位及参数。")
            return CarbonMaterialCalculationOutcome(input_value, None, (problem,), (), ())
        finally:
            self._calculation_rule_ids.reset(token)

    def _calculate(self, input_value: CarbonMaterialInput, snapshot_at: datetime) -> CarbonMaterialCalculationOutcome:
        if unsupported := _incompatible_input_text(input_value):
            location, character = unsupported
            problem = _problem("CAR-VAL-INPUT-TEXT", IssueLevel.ERROR,
                               f"{location}含不支持的字符 {character}，请删除该字符后重试。")
            return CarbonMaterialCalculationOutcome(input_value, None, (problem,), (), ())
        if scope_problems := _purchased_electricity_scope_problems(input_value):
            return CarbonMaterialCalculationOutcome(input_value, None, scope_problems, (), ())
        calculation = _CalculationState(snapshot_at)
        problems = calculation.problems
        implementation_period_warning = self._standard_implementation_period_warning(input_value.period)
        if implementation_period_warning is not None:
            problems.append(implementation_period_warning)
        report_qualification = self._report_qualification(input_value.period)
        if not input_value.boundary_confirmed:
            problems.append(_problem("CAR-VAL-BOUNDARY-UNCONFIRMED", IssueLevel.ERROR, "必须确认本次核算边界。", "CAR-RULE-BOUNDARY-001"))
        if input_value.other_activity_present or input_value.transport_present:
            problems.append(_problem("CAR-VAL-OTHER-STANDARD", IssueLevel.WARNING, "其他行业活动或运输应按适用标准另行核算；声明不阻断炭素部分，范围外运输不混入，软件不自动求外部量。", "CAR-RULE-OTHER-ACTIVITY-001"))

        fuel_total = self._fuel_emissions(input_value, calculation)
        calc_total = self._process_emissions(
            input_value, calculation, SOURCE_CALCINATION, input_value.calcinations,
            calcination_emission, "CAR-FML-CALCINATION-001", "CAR-FLD-P01-RESULT",
        )
        bake_total = self._process_emissions(
            input_value, calculation, SOURCE_BAKING, input_value.bakings,
            baking_emission, "CAR-FML-BAKING-001", "CAR-FLD-P02-RESULT",
        )
        for item in input_value.graphitizations:
            if item.furnace_loss_included:
                problems.append(_problem("CAR-VAL-GRAPHITIZATION-FURNACE-LOSS", IssueLevel.ERROR, "石墨化炉本身炭质材料氧化烧损不得计入石墨化排放。", f"{SOURCE_GRAPHITIZATION}.{item.instance_id}"))
        graph_total = self._process_emissions(
            input_value, calculation, SOURCE_GRAPHITIZATION, input_value.graphitizations,
            graphitization_emission, "CAR-FML-GRAPHITIZATION-001", "CAR-FLD-P03-RESULT",
        )
        gas_total, fume_coverage = self._gas_control_emissions(input_value, calculation)
        purchased_power_total = self._purchased_electricity(input_value, calculation)
        exported_power_total = self._exported_electricity(input_value, calculation)
        purchased_heat_total = self._heat_emissions(input_value, calculation, purchased=True)
        exported_heat_total = self._heat_emissions(input_value, calculation, purchased=False)
        source_subtotals = {
            "fuel": fuel_total,
            "calcination": calc_total,
            "baking": bake_total,
            "graphitization": graph_total,
            "gas_control": gas_total,
            "purchased_electricity": purchased_power_total,
            "purchased_heat": purchased_heat_total,
            "exported_electricity": exported_power_total,
            "exported_heat": exported_heat_total,
        }
        return self._finalize_outcome(
            input_value, calculation, source_subtotals, report_qualification, fume_coverage,
        )

    def _fuel_emissions(self, input_value: CarbonMaterialInput, calculation: _CalculationState) -> Decimal:
        problems = calculation.problems
        snapshots = calculation.snapshots
        traces = calculation.traces
        lines = calculation.lines
        snapshot_at = calculation.snapshot_at
        fuel_status = self._source_check(input_value, SOURCE_FUEL, bool(input_value.fuel_inputs), problems)
        fuel_total = Decimal("0")
        if fuel_status is EmissionSourceStatus.INVOLVED:
            seen_paths: dict[str, FuelPath] = {}
            for fuel in input_value.fuel_inputs:
                if fuel.fuel_type in {FuelType.COAL, FuelType.OTHER} and not fuel.fuel_label:
                    problems.append(_problem(
                        "GEN-VAL-REQUIRED-MISSING",
                        IssueLevel.ERROR,
                        "请填写燃料名称或具体煤种。",
                        f"CAR-FLD-F01-{fuel.fuel_id}-FUEL-NAME",
                    ))
                if fuel.fuel_id in seen_paths:
                    problems.append(_problem("CAR-VAL-FUEL-PATH-DUPLICATE", IssueLevel.ERROR, f"燃料 {fuel.fuel_id} 按多个路径重复计入。", fuel.fuel_id))
                seen_paths[fuel.fuel_id] = fuel.path
                amount = self._fuel(fuel, snapshots, problems, snapshot_at, accounting_period=input_value.period)
                if amount is not None:
                    fuel_total += amount
                    lines.append(CalculationLine(f"{SOURCE_FUEL}.{fuel.fuel_id}", SOURCE_FUEL, CO2_ID, amount, "tCO2"))
                    fuel_variables = tuple(
                        item for name, value in (
                            ("activity", fuel.activity), ("lower_heating_value", fuel.lower_heating_value),
                            ("carbon_content", fuel.carbon_content), ("oxidation_rate", fuel.oxidation_rate),
                        ) if (item := _trace_variable(name, value)) is not None
                    )
                    traces.append(CalculationTrace(
                        fuel.fuel_id, "CAR-FML-FUEL-001", SOURCE_FUEL, fuel_variables,
                        f"EFu = 单条燃料活动量和参数的排放结果；燃料 {fuel.fuel_id}", amount,
                        instance_id=fuel.fuel_id,
                    ))
            if input_value.fuel_inputs:
                traces.append(CalculationTrace("CAR-F01", "CAR-FML-FUEL-001", SOURCE_FUEL, (("fuel_total", fuel_total, "tCO2"),), "EFu = sum(EFu(f))", fuel_total))
        return fuel_total

    def _process_emissions(
        self, input_value: CarbonMaterialInput, calculation: _CalculationState,
        source_id: str, payloads: Sequence[_MaterialProcessInput],
        fn: Callable[..., Decimal], formula_id: str, line_id: str,
    ) -> Decimal:
        problems = calculation.problems
        snapshots = calculation.snapshots
        traces = calculation.traces
        lines = calculation.lines
        snapshot_at = calculation.snapshot_at
        status = self._source_check(input_value, source_id, bool(payloads), problems)
        if status is not EmissionSourceStatus.INVOLVED:
            return Decimal("0")
        total = Decimal("0")
        for payload in payloads:
            fields, parameter_name = _PROCESS_FIELDS[type(payload)]
            instance_id = payload.instance_id
            field_line_prefix = f"{line_id}-{instance_id}"
            instance_line_id = line_id if len(payloads) == 1 else f"{line_id}.{instance_id}"
            problem_count = len(problems)
            material_provenance: tuple[tuple[str, str], ...] = ()
            role_output_carbon = None
            if input_value.material_execution_version not in {"MATERIAL_V1", "MATERIAL_V2"}:
                problems.append(_problem("CAR-VAL-MATERIAL-VERSION", IssueLevel.ERROR,
                    "此项目的材料执行版本尚不支持，可查看原输入；请明确升级后核算。", field_line_prefix))
                continue
            if payload.material_rows is not None:
                normalization = normalize_material_inputs(
                    "calcination" if isinstance(payload, CalcinationInput)
                    else "baking" if isinstance(payload, BakingInput)
                    else "graphitization",
                    payload.material_rows,
                    policy=self.policy,
                )
                if input_value.material_execution_version == "MATERIAL_V1" and any(
                    getattr(row, "mass_basis", "RECEIVED") != "RECEIVED" or
                    getattr(row, "composition_basis", "RECEIVED") != "RECEIVED" or
                    row.fixed_carbon_source.value != "MEASURED" or row.volatile_matter_source.value != "MEASURED"
                    for row in payload.material_rows):
                    problems.append(_problem("CAR-VAL-MATERIAL-VERSION", IssueLevel.ERROR,
                        "旧材料执行组合仅支持原收到基实测输入；请明确升级以使用基准换算。", field_line_prefix))
                if isinstance(payload, CalcinationInput) and input_value.material_execution_version == "MATERIAL_V2":
                    role_output_carbon = normalization.value("output_carbon_total")
                for issue in normalization.problems:
                    suffix = issue.field_id
                    field_id = f"{field_line_prefix}-material-{suffix}"
                    problems.append(_problem(issue.code, IssueLevel.ERROR, issue.message, field_id))
                material_provenance = (("material.normalization_version", MATERIAL_NORMALIZATION_VERSION),) + tuple(
                    entry
                    for material in normalization.included_lines
                    for entry in (
                        (f"material.{material.line_id}.role", material.role.value),
                        (f"material.{material.line_id}.name", material.name),
                        (f"material.{material.line_id}.mass_t", "" if material.mass_t is None else str(material.mass_t)),
                        (f"material.{material.line_id}.fixed_carbon_percent", "" if material.fixed_carbon_percent is None else str(material.fixed_carbon_percent)),
                        (f"material.{material.line_id}.fixed_carbon_source", material.fixed_carbon_source.value),
                        (f"material.{material.line_id}.volatile_matter_percent", "" if material.volatile_matter_percent is None else str(material.volatile_matter_percent)),
                        (f"material.{material.line_id}.volatile_matter_source", material.volatile_matter_source.value),
                    )
                )
                if any(problem.level is IssueLevel.ERROR for problem in problems[problem_count:]):
                    continue
                material_provenance += (("material.execution_version", input_value.material_execution_version),) + tuple(
                    (f"material.{row.line_id}.adopted.{name}", "" if getattr(row, name) is None else str(getattr(row, name)))
                    for row in normalization.normalized_lines
                    for name in ("mass_t", "fixed_carbon_percent", "volatile_matter_percent")
                ) + tuple(
                    (f"material.{row.line_id}.original.{name}", str(getattr(row, name)))
                    for row in normalization.included_lines
                    for name in ("mass_basis", "composition_basis", "moisture_received_percent",
                                 "conversion_method", "fixed_carbon_unit", "volatile_matter_unit")
                )
                normalized_units = dict(fields)
                payload = replace(
                    payload,
                    **{
                        name: InputValue(value, normalized_units[name])
                        for name, value in normalization.values if name in normalized_units
                    },
                )
            self._basis(payload, f"{source_id}.{instance_id}", problems)
            values: dict[str, Decimal] = {}
            for attr, unit in fields:
                raw = getattr(payload, attr)
                field_id = f"{field_line_prefix}-{attr}"
                if unit == "ratio":
                    value = self._ratio(raw, field_id, problems)
                else:
                    value = self._quantity(raw, unit, field_id, problems)
                if value is not None:
                    values[attr] = value
            coefficient = self._process_default(
                getattr(payload, parameter_name), f"car-par-{parameter_name}",
                f"{field_line_prefix}-{parameter_name}", snapshots, problems, snapshot_at, input_value.period,
            )
            if coefficient is not None:
                values[parameter_name] = coefficient
            if len(values) < len(fields) + 1 or any(problem.level is IssueLevel.ERROR for problem in problems[problem_count:]):
                continue
            if role_output_carbon is not None:
                # Issue018: direct role carbon sum; no cross-role average roundtrip.
                fixed_term = self.policy.divide(self.policy.multiply(self.policy.subtract(
                    self.policy.multiply(values["gc"], values["wfc"]), role_output_carbon), "44"), "12")
                volatile_term = self.policy.divide(self.policy.multiply(self.policy.multiply(self.policy.subtract(
                    self.policy.multiply(values["gc"], values["wvar"]),
                    self.policy.multiply(values["cc"], values["wvar_c"])), values["k1"]), "44"), "16")
                amount = self.policy.add(fixed_term, volatile_term)
                values.update({name: value for name, value in normalization.values
                               if name.startswith("output_carbon") or name.startswith("wfc_c_")})
            else:
                amount = fn(**values)
            if amount < 0:
                problems.append(_problem("CAR-VAL-MATERIAL-BALANCE-NEGATIVE", IssueLevel.ERROR, f"{source_id} 物料平衡结果为负。", f"{source_id}.{instance_id}"))
            if getattr(payload, "carbon_output_included_in_input", False):
                problems.append(_problem("CAR-VAL-CARBON-OUTPUT-DUPLICATE", IssueLevel.ERROR, f"{source_id} 的碳输出已在输入/产量中重复使用。", f"{source_id}.{instance_id}"))
            lines.append(CalculationLine(instance_line_id, source_id, CO2_ID, amount, "tCO2"))
            traces.append(CalculationTrace(instance_line_id, formula_id, source_id, tuple((key, value, "tC" if key.startswith("output_carbon") else "ratio" if key.startswith("w") or key.startswith("b") and key.endswith(("fc", "var")) else "") for key, value in values.items()), f"{formula_id} 按映射变量代入；实例 {instance_id}", amount, instance_id=instance_id, provenance=material_provenance))
            total += amount
        return total

    def _gas_control_emissions(
        self, input_value: CarbonMaterialInput, calculation: _CalculationState,
    ) -> tuple[Decimal, FumeSegmentsResult | None]:
        traces = calculation.traces
        lines = calculation.lines
        fume_total, fume_status, fume_coverage = self._fume_emissions(input_value, calculation)
        fgd_total, fgd_status = self._fgd_emissions(input_value, calculation)
        gas_total = fume_total + fgd_total
        if fume_status is EmissionSourceStatus.INVOLVED or fgd_status is EmissionSourceStatus.INVOLVED:
            lines.append(CalculationLine("CAR-FLD-GAS-CONTROL-RESULT", "CAR-SRC-GAS-CONTROL-001", CO2_ID, gas_total, "tCO2"))
            traces.append(CalculationTrace("CAR-P04", "CAR-FML-GAS-CONTROL-TOTAL-001", "CAR-SRC-GAS-CONTROL-001", (("ER subtotal", fume_total, "tCO2"), ("ED subtotal", fgd_total, "tCO2")), "EP = sum(ER) + sum(ED)", gas_total))
        return gas_total, fume_coverage

    def _fume_emissions(
        self, input_value: CarbonMaterialInput, calculation: _CalculationState,
    ) -> tuple[Decimal, EmissionSourceStatus, FumeSegmentsResult | None]:
        problems = calculation.problems
        snapshots = calculation.snapshots
        traces = calculation.traces
        lines = calculation.lines
        snapshot_at = calculation.snapshot_at
        fume_status = self._source_check(input_value, SOURCE_FUME, bool(input_value.fume_incinerations or input_value.fume_segments), problems)
        fume_total = Decimal("0")
        fume_coverage = None
        if input_value.fume_segments and input_value.fume_execution_version != "FUME_V2":
            problems.append(_problem("CAR-VAL-FUME-VERSION", IssueLevel.ERROR, "监测段须明确采用分段核算，不能由旧路径忽略。", SOURCE_FUME))
        if fume_status is EmissionSourceStatus.INVOLVED and input_value.fume_execution_version == "FUME_V2":
            from .carbon_material_fume_segments import FumeReportingWindow, evaluate_fume_segments
            if not input_value.fume_segments or input_value.fume_incinerations:
                problems.append(_problem("CAR-VAL-FUME-SEGMENTS", IssueLevel.ERROR, "烟气须填写有效监测段；旧输入请明确升级并补齐区间，不可与监测段混用。", SOURCE_FUME))
            resolved_segments = []
            segment_errors = len(problems)
            for segment in input_value.fume_segments:
                item = segment.measurements
                iid = "fume-"+hashlib.sha256(json.dumps([segment.source_instance_id,segment.metering_boundary_id,segment.segment_id]).encode()).hexdigest()[:32]
                detail = f"CAR-FLD-P04A-{iid}"
                # The authoritative gate resolves qualification, adopted value and
                # snapshot once. The segment helper consumes that same value.
                fch = self._parameter(item.fch, "tC/GJ", detail+"-FCH", snapshots, problems, snapshot_at)
                if fch is not None:
                    resolved_segments.append(replace(segment, measurements=replace(item, fch=replace(item.fch, value=fch, unit="tC/GJ"))))
            if not any(p.level is IssueLevel.ERROR for p in problems[segment_errors:]) and input_value.fume_segments and not input_value.fume_incinerations:
                windows = tuple(FumeReportingWindow(source, boundary,
                    datetime.combine(input_value.period.start, datetime.min.time()),
                    datetime.combine(input_value.period.end+timedelta(days=1), datetime.min.time()))
                    for source, boundary in dict.fromkeys((x.source_instance_id, x.metering_boundary_id) for x in input_value.fume_segments))
                try:
                    fume_coverage = evaluate_fume_segments(resolved_segments, windows,
                        policy=self.policy, numeric_profile_id=self.numeric_profile_id)
                except DomainValidationError as exc:
                    problems.append(_problem("CAR-VAL-FUME-SEGMENT", IssueLevel.ERROR, str(exc), SOURCE_FUME))
                else:
                    fume_total = fume_coverage.covered_amount_tco2
                    for coverage in fume_coverage.coverage:
                        source = coverage.reporting_window.source_instance_id
                        boundary = coverage.reporting_window.metering_boundary_id
                        if not coverage.complete:
                            gaps = "；".join(f"{a.isoformat(sep=' ')} 至 {b.isoformat(sep=' ')}" for a,b in coverage.uncovered_intervals)
                            problems.append(_problem("CAR-WARN-FUME-COVERAGE", IssueLevel.WARNING,
                                f"烟气监测覆盖不完整，仅为已覆盖段合计；未覆盖区间：{gaps}。不补零、不年化，总量不代表完整期间排放。", SOURCE_FUME))
                        for result in coverage.segments:
                            segment = result.segment
                            iid = "fume-"+hashlib.sha256(json.dumps([source,boundary,segment.segment_id]).encode()).hexdigest()[:32]
                            lid = "CAR-FLD-P04A-RESULT."+iid
                            lines.append(CalculationLine(lid, SOURCE_FUME, CO2_ID, result.amount_tco2, "tCO2"))
                            variables = (("Q",result.q,"Nm3/h"),("QVar",result.qvar,"mg/Nm3"),("HM",result.hm,"GJ/t"),("FCh",result.fch,"tC/GJ"),("FOx",result.fox,"ratio"),("T",result.duration_days,"d"))
                            provenance = (("fume.source_instance_id",source),("fume.metering_boundary_id",boundary),
                                ("fume.segment_id",segment.segment_id),("fume.start",segment.start.isoformat()),("fume.end",segment.end.isoformat()),
                                ("fume.complete",str(coverage.complete)),("fume.calculator_version",fume_coverage.calculator_version),
                                ("fume.standard_issue_id",fume_coverage.standard_issue_id))
                            traces.append(CalculationTrace(lid,"CAR-FML-FUME-INCINERATION-001",SOURCE_FUME,variables,
                                "本监测段 ER = Q×QVar×HM×FCh×FOx×T×24×44/12×10⁻⁹",result.amount_tco2,instance_id=iid,provenance=provenance,mapping_location="SM01-2026-10-17-R11-CANDIDATE §7.2、§8、§12；Issue020 Owner软件决定"))
        elif fume_status is EmissionSourceStatus.INVOLVED:
            problems.append(_problem("CAR-WARN-FUME-LEGACY-COVERAGE", IssueLevel.WARNING,
                "旧烟气输入未保存监测区间，仅按原组合计算；不能证明完整期间覆盖。可保存原项目，确认升级后自行补齐真实监测区间。", SOURCE_FUME))
            for item in input_value.fume_incinerations:
                prefix = f"CAR-FLD-P04A-{item.instance_id}"
                problem_count = len(problems)
                q = self._quantity(item.q, "Nm3/h", f"{prefix}-Q", problems)
                qvar = self._quantity(item.qvar, "mg/Nm3", f"{prefix}-QVAR", problems)
                hm = self._quantity(item.hm, "GJ/t", f"{prefix}-HM", problems)
                fch = self._parameter(item.fch, "tC/GJ", f"{prefix}-FCH", snapshots, problems, snapshot_at)
                fox = self._ratio(item.fox, f"{prefix}-FOX", problems)
                duration = self._quantity(item.duration, "d", f"{prefix}-T", problems)
                if None in (q, qvar, hm, fch, fox, duration) or any(problem.level is IssueLevel.ERROR for problem in problems[problem_count:]):
                    continue
                amount = fume_incineration_emission(q, qvar, hm, fch, fox, duration)
                line_id = "CAR-FLD-P04A-RESULT" if len(input_value.fume_incinerations) == 1 else f"CAR-FLD-P04A-RESULT.{item.instance_id}"
                lines.append(CalculationLine(line_id, SOURCE_FUME, CO2_ID, amount, "tCO2"))
                fume_variables = tuple(
                    item_value for name, value in (("Q", q), ("QVar", qvar), ("HM", hm), ("FCh", fch), ("FOx", fox), ("T", duration))
                    if (item_value := _trace_variable(name, value)) is not None
                )
                traces.append(CalculationTrace(line_id, "CAR-FML-FUME-INCINERATION-001", SOURCE_FUME, fume_variables, f"ER = Q×QVar×HM×FCh×FOx×T×24×44/12×10⁻⁹；实例 {item.instance_id}", amount, instance_id=item.instance_id))
                fume_total += amount
        return fume_total, fume_status, fume_coverage

    def _fgd_emissions(
        self, input_value: CarbonMaterialInput, calculation: _CalculationState,
    ) -> tuple[Decimal, EmissionSourceStatus]:
        problems = calculation.problems
        snapshots = calculation.snapshots
        traces = calculation.traces
        lines = calculation.lines
        snapshot_at = calculation.snapshot_at
        fgd_status = self._source_check(input_value, SOURCE_FGD, bool(input_value.fgd_units), problems)
        fgd_total = Decimal("0")
        batch_keys = [(unit.facility_id, unit.batch_id) for unit in input_value.fgd_units if unit.execution_version == "FGD_V2"]
        if len(set(batch_keys)) != len(batch_keys):
            problems.append(_problem("CAR-VAL-FGD-BATCH-DUPLICATE", IssueLevel.ERROR, "同一设施的脱硫批次身份重复，不能重复计入。", SOURCE_FGD))
        if fgd_status is EmissionSourceStatus.INVOLVED:
            for unit in input_value.fgd_units:
                if not unit.components:
                    problems.append(_problem("GEN-VAL-REQUIRED-MISSING", IssueLevel.ERROR, "脱硫净化缺少至少一条碳酸盐组分。", f"{SOURCE_FGD}.{unit.instance_id}"))
                    continue
                problem_count = len(problems)
                if unit.execution_version not in {"FGD_V1", "FGD_V2"}:
                    problems.append(_problem("CAR-VAL-FGD-VERSION", IssueLevel.ERROR, "脱硫输入版本尚未确认。", unit.instance_id))
                if unit.execution_version == "FGD_V2":
                    ids = [component.component_id for component in unit.components]
                    if not unit.batch_id or not unit.facility_id or any(not item for item in ids) or len(set(ids)) != len(ids):
                        problems.append(_problem("CAR-VAL-FGD-IDENTITY", IssueLevel.ERROR, "脱硫设施、批次或组分身份不完整或重复，请确认后核算。", unit.instance_id))
                # A legacy FGD_V1 group has the same whole-reagent denominator;
                # compatibility reading must not bypass this business constraint.
                amounts = [self._quantity(component.amount, "t", f"{unit.instance_id}-CAL", problems) for component in unit.components]
                if len(set(amounts)) != 1:
                    problems.append(_problem("CAR-VAL-FGD-BATCH-AMOUNT", IssueLevel.ERROR, "同一批次的全部组分须共用同一整剂净耗量。", unit.instance_id))
                fractions = Decimal("0")
                validated: list[CarbonateComponent] = []
                for index, component in enumerate(unit.components):
                    component_prefix = f"CAR-FLD-P04B-{unit.instance_id}-{component.component_id if unit.execution_version == 'FGD_V2' else index}"
                    resolved_fields = {
                        field: resolve_fgd_field(field, resolver=self.parameter_resolver,
                            origin=component.origin, carbonate_type=component.carbonate_type,
                            accounting_period=input_value.period, component_count=len(unit.components),
                            selected_factor_id=value.factor_id if isinstance(value, ParameterValue) and value.source_kind in STANDARD_PARAMETER_SOURCE_KINDS else None)
                        for field, value in (("fgd.ratio", component.carbonate_fraction),
                            ("fgd.factor", component.emission_factor), ("fgd.conversion", component.conversion_rate))
                    }
                    fraction_binding = resolved_fields["fgd.ratio"].factor
                    factor_binding = resolved_fields["fgd.factor"].factor
                    conversion_binding = resolved_fields["fgd.conversion"].factor
                    for resolved in resolved_fields.values():
                        if resolved.resolution is not None:
                            self._effective_rule_ids.update(resolved.resolution.effective_rules.rule_ids)
                    for policy_field, value, bound, suffix in (
                        ("fgd.ratio", component.carbonate_fraction, fraction_binding is not None, "I"),
                        ("fgd.factor", component.emission_factor, factor_binding is not None, "EF1"),
                        ("fgd.conversion", component.conversion_rate, conversion_binding is not None, "TR"),
                    ):
                        row_field_id = f"{component_prefix}-{suffix}"
                        policy_invalid = self._append_source_policy_problem(
                            policy_field, value, problems,
                            origin=component.origin,
                            has_resolver_binding=bound,
                            carbonate_component_count=len(unit.components),
                            resolved_context=resolved_fields[policy_field].context,
                            problem_field_id=row_field_id,
                        )
                        if not policy_invalid and isinstance(value, ParameterValue):
                            candidate = {
                                "fgd.ratio": fraction_binding,
                                "fgd.factor": factor_binding,
                                "fgd.conversion": conversion_binding,
                            }[policy_field]
                            if value.source_kind in STANDARD_PARAMETER_SOURCE_KINDS:
                                matches = candidate is not None and self._factor_value_matches(value, candidate)
                            elif value.factor_id is not None:
                                matches = self._registered_factor_value_matches(value)
                            else:
                                continue
                            if not matches:
                                label = parameter_source_policy(
                                    policy_field, origin=component.origin,
                                    has_resolver_binding=bound,
                                    carbonate_component_count=len(unit.components),
                                    resolved_context=resolved_fields[policy_field].context,
                                ).short_label
                                problems.append(_problem(
                                    "CAR-VAL-PARAMETER-BINDING-MISMATCH", IssueLevel.ERROR,
                                    f"{label}与当前核验的参数来源信息不一致，请重新选择适用来源。",
                                    row_field_id,
                                ))
                    amount = self._quantity(component.amount, "t", f"{component_prefix}-CAL", problems)
                    fraction_field = f"{component_prefix}-I"
                    if isinstance(component.carbonate_fraction, ParameterValue):
                        fraction = self._parameter(component.carbonate_fraction, "ratio", fraction_field, snapshots, problems, snapshot_at)
                    else:
                        fraction = self._ratio(component.carbonate_fraction, fraction_field, problems)
                    if isinstance(component.emission_factor, ParameterValue):
                        factor = self._parameter(component.emission_factor, "tCO2/t", f"{component_prefix}-EF1", snapshots, problems, snapshot_at)
                    else:
                        factor = None
                        problems.append(_problem("CAR-VAL-CARBONATE-FACTOR-MISSING", IssueLevel.ERROR, "请选择脱硫剂中的碳酸盐种类，或提供可追溯的排放因子。", f"{component_prefix}-EF1"))
                    conversion_field = f"{component_prefix}-TR"
                    if isinstance(component.conversion_rate, ParameterValue):
                        conversion = self._parameter(component.conversion_rate, "ratio", conversion_field, snapshots, problems, snapshot_at)
                    else:
                        conversion = self._ratio(component.conversion_rate, conversion_field, problems)
                    if None not in (amount, fraction, factor, conversion):
                        validated.append(CarbonateComponent(amount, fraction, factor, conversion, component.carbonate_type))
                        fractions += fraction
                if fractions > Decimal("1"):
                    problems.append(_problem("CAR-VAL-CARBONATE-SUM", IssueLevel.ERROR, "同一批次脱硫剂的碳酸盐组分含量合计不得超过100%。", f"{SOURCE_FGD}.{unit.instance_id}"))
                if any(problem.level is IssueLevel.ERROR for problem in problems[problem_count:]):
                    continue
                amount = fgd_emission(validated)
                line_id = "CAR-FLD-P04B-RESULT" if len(input_value.fgd_units) == 1 else f"CAR-FLD-P04B-RESULT.{unit.instance_id}"
                lines.append(CalculationLine(line_id, SOURCE_FGD, CO2_ID, amount, "tCO2"))
                component_variables = tuple(
                    item_value
                    for index, component in enumerate(validated, 1)
                    for name, value in (
                        (f"CAL[{index}]", component.amount), (f"I[{index}]", component.carbonate_fraction),
                        (f"EF1[{index}]", component.emission_factor), (f"TR[{index}]", component.conversion_rate),
                    )
                    if (item_value := _trace_variable(name, value)) is not None
                )
                traces.append(CalculationTrace(line_id, "CAR-FML-FGD-001", SOURCE_FGD, component_variables, "ED = sum(CAL×I×EF1×TR)；同批整剂净耗量与各组分含量分别采用，批次独立汇总", amount, instance_id=unit.instance_id))
                fgd_total += amount
        return fgd_total, fgd_status

    def _purchased_electricity(self, input_value: CarbonMaterialInput, calculation: _CalculationState) -> Decimal:
        problems = calculation.problems
        snapshots = calculation.snapshots
        traces = calculation.traces
        lines = calculation.lines
        snapshot_at = calculation.snapshot_at
        linked_fossil_details = {
            fuel.electricity_detail_id
            for fuel in input_value.fuel_inputs
            if fuel.electricity_detail_id
        }
        self_fossil_details = [
            detail
            for detail in input_value.electricity_details
            if detail.acquisition_mode is ElectricityAcquisitionMode.SELF_CONSUMED
            and detail.attribute is ElectricityAttribute.FOSSIL
        ]
        for detail in self_fossil_details:
            if detail.detail_id not in linked_fossil_details:
                problems.append(
                    _problem(
                        "GEN-VAL-SELF-CONSUMED-FOSSIL-ROUTE",
                        IssueLevel.ERROR,
                        f"自发自用化石能源电力明细 {detail.detail_id} 必须转交燃料直接排放路径；本阶段不在购入电力路径重复计算。",
                        detail.detail_id,
                    )
                )
            else:
                problems.append(
                    _problem(
                        "CAR-ROUTE-SELF-CONSUMED-FOSSIL",
                        IssueLevel.INFO,
                        f"电力明细 {detail.detail_id} 已转交燃料直接排放路径，未进入间接排放。",
                        detail.detail_id,
                    )
                )
        power_payload = any(
            not (
                detail.acquisition_mode is ElectricityAcquisitionMode.SELF_CONSUMED
                and detail.attribute is ElectricityAttribute.FOSSIL
            )
            for detail in input_value.electricity_details
        )
        power_status = self._source_check(input_value, SOURCE_PURCHASED_ELECTRICITY, power_payload, problems)
        purchased_power_total = Decimal("0")
        eligible_green_quantities = []
        if power_status is EmissionSourceStatus.INVOLVED:
            power_evidence_ids = input_value.reporting_data._factor_evidence_ids_for(SOURCE_PURCHASED_ELECTRICITY)
            if self.parameter_resolver is None:
                problems.append(_problem("CAR-VAL-PARAMETER-RESOLVER-MISSING", IssueLevel.ERROR, "购入电力需要接入 G05 参数解析服务。", SOURCE_PURCHASED_ELECTRICITY))
            else:
                for detail in input_value.electricity_details:
                    if (detail.factor_override is not None and _unconfirmed_legacy_workbook_power(
                            detail.factor_override.selection_reason)):
                        problems.append(_problem(
                            "CAR-VAL-ELECTRICITY-SOURCE-RECONFIRM", IssueLevel.ERROR,
                            "旧附录 B 的购电因子未确认来源。请重新导入工作簿并确认，或重新选择当前适用因子。",
                            detail.detail_id,
                        ))
                        continue
                    if detail.acquisition_mode is ElectricityAcquisitionMode.SELF_CONSUMED and detail.attribute is ElectricityAttribute.ORDINARY:
                        problems.append(_problem("CAR-VAL-ELECTRICITY-ATTRIBUTE", IssueLevel.ERROR, "自发自用常规电力不能进入购入电力路径；如属燃料燃烧产生，应转交直接燃料路径。", detail.detail_id))
                        continue
                    resolution = self.parameter_resolver.resolve_electricity_details((detail,), snapshot_at=snapshot_at)[0]
                    if resolution.parameter_resolution is not None:
                        self._effective_rule_ids.update(resolution.parameter_resolution.effective_rules.rule_ids)
                    if resolution.route is ElectricityResolutionRoute.DELEGATE_DIRECT_FUEL_PATH:
                        continue
                    problems.extend(resolution.problems)
                    if resolution.blocked or resolution.snapshot is None or resolution.result is None or resolution.result.recommended is None:
                        continue
                    if detail.acquisition_mode is ElectricityAcquisitionMode.PURCHASED:
                        attribute = "NONFOSSIL" if detail.attribute is ElectricityAttribute.NONFOSSIL else "FOSSIL" if detail.attribute is ElectricityAttribute.FOSSIL else "CONVENTIONAL"
                        if self._electricity_source_policy_invalid(
                            resolution.parameter_resolution, direction="PURCHASED", attribute=attribute,
                            problems=problems, field_id=detail.detail_id, other=detail.factor_override is not None,
                        ):
                            continue
                    national_binding = national_binding_for(self.parameter_resolver, resolution.parameter_resolution)
                    snapshot = resolution.snapshot
                    if national_binding is not None:
                        snapshot = replace(snapshot, source_version=national_binding.source_version,
                                           national_factor=national_binding.national_factor)
                    if not snapshot.evidence_ref_ids and snapshot.selection_method in {
                        ParameterSelectionMethod.ENTERPRISE_MEASURED, ParameterSelectionMethod.MANUAL_OVERRIDE,
                    } and power_evidence_ids:
                        snapshot = replace(snapshot, evidence_ref_ids=power_evidence_ids)
                    snapshots.append(snapshot)
                    quantity = self._quantity(InputValue(detail.electricity_amount, detail.electricity_unit), "MWh", detail.detail_id, problems)
                    if quantity is None:
                        continue
                    if (detail.acquisition_mode is ElectricityAcquisitionMode.PURCHASED
                            and detail.attribute is ElectricityAttribute.NONFOSSIL):
                        eligible_green_quantities.append(quantity)
                    amount = purchased_electricity_emission(quantity, resolution.result.recommended.factor.value)
                    purchased_power_total += amount
                    lines.append(CalculationLine(f"CAR-FLD-PWR-PURCHASED-RESULT.{detail.detail_id}", SOURCE_PURCHASED_ELECTRICITY, CO2_ID, amount, "tCO2"))
                    traces.append(CalculationTrace(detail.detail_id, "CAR-FML-PURCHASED-ELECTRICITY-001", SOURCE_PURCHASED_ELECTRICITY, (("QGe", quantity, "MWh"), ("EF2", resolution.result.recommended.factor.value, resolution.result.recommended.factor.unit)), "EGe = QGe × EF2", amount, instance_id=detail.detail_id))

        green_usage = input_value.reporting_data.purchased_green_mwh
        if green_usage is not None and green_usage > sum(eligible_green_quantities, Decimal(0)):
            problems.append(_problem(
                "CAR-VAL-REPORT-GREEN-POWER", IssueLevel.ERROR,
                "外购绿电使用量超过本期对应的外购非化石电量，请核对购电明细及报告用量。",
                "purchased_green_mwh",
            ))
        return purchased_power_total

    def _exported_electricity(self, input_value: CarbonMaterialInput, calculation: _CalculationState) -> Decimal:
        problems = calculation.problems
        snapshots = calculation.snapshots
        traces = calculation.traces
        lines = calculation.lines
        snapshot_at = calculation.snapshot_at
        exported_power_status = self._source_check(input_value, SOURCE_EXPORTED_ELECTRICITY, bool(input_value.exported_electricity), problems)
        exported_power_total = Decimal("0")
        if exported_power_status is EmissionSourceStatus.INVOLVED:
            for line in input_value.exported_electricity:
                quantity = self._quantity(line.amount, "MWh", line.line_id, problems)
                factor = line.factor
                if (factor is not None and factor.factor_id is None
                        and _unconfirmed_legacy_workbook_power(factor.selection_reason)):
                    problems.append(_problem(
                        "CAR-VAL-ELECTRICITY-SOURCE-RECONFIRM", IssueLevel.ERROR,
                        "旧附录 B 的输出电力因子未确认来源。请重新导入工作簿并确认，或重新选择当前适用因子。",
                        line.line_id,
                    ))
                    continue
                parameter_id = (
                    factor.parameter_id
                    if factor is not None and factor.parameter_id in OFFICIAL_ELECTRICITY_PARAMETER_IDS
                    else PROVINCIAL_ELECTRICITY_PARAMETER_ID
                    if line.region not in (None, "全国")
                    else NATIONAL_ELECTRICITY_PARAMETER_ID
                )
                parameter_context = ParameterResolutionContext(
                    parameter_id=parameter_id,
                    standard_id=STANDARD_ID,
                    accounting_period=input_value.period,
                    parameter_type=ParameterType.ELECTRICITY_EMISSION_FACTOR,
                    subject_id="purchased_electricity",
                    region=line.region,
                    electricity_acquisition_mode=ElectricityAcquisitionMode.PURCHASED,
                    electricity_attribute=ElectricityAttribute.ORDINARY,
                    extra_context=(("energy_direction", "exported"),),
                    as_of=accounting_local_date(snapshot_at),
                )
                if factor is not None and factor.factor_id is None:
                    # An absent ID is not permission to reinterpret a claimed
                    # catalogue default as an independent user-provided source.
                    if factor.source_kind not in {
                        ParameterSourceKind.USER_DEFINED, ParameterSourceKind.MEASURED,
                        ParameterSourceKind.CALCULATED, ParameterSourceKind.PROJECT_SPECIFIED,
                    }:
                        problems.append(_problem(
                            "CAR-VAL-ELECTRICITY-SOURCE-MISMATCH", IssueLevel.ERROR,
                            "输出电力的目录来源缺少明确因子身份；请重新选择目录因子或明确选择其他来源。",
                            line.line_id,
                        ))
                        continue
                    if self._electricity_source_policy_invalid(
                        None, direction="EXPORTED", attribute="CONVENTIONAL",
                        problems=problems, field_id=line.line_id, other=True,
                    ):
                        continue
                    factor_value = self._parameter(
                        factor, "tCO2/MWh", f"CAR-FLD-POWER-EXPORTED-EF.{line.line_id}",
                        snapshots, problems, snapshot_at,
                    )
                    problems.append(_problem(
                        "GEN-VAL-USER-OVERRIDE-REVIEW", IssueLevel.WARNING,
                        "请核实其他来源电力因子的适用性与有效年份；来源说明选填，本次按填写值计算。",
                        line.line_id,
                    ))
                else:
                    if self.parameter_resolver is None:
                        problems.append(_problem(
                            "CAR-VAL-PARAMETER-RESOLVER-MISSING", IssueLevel.ERROR,
                            "输出电力目录因子没有接入参数解析服务。", line.line_id,
                        ))
                        continue
                    selected_context = replace(
                        parameter_context, confirmed_factor_id=factor.factor_id,
                        confirmation_reason=factor.selection_reason,
                    ) if factor is not None else parameter_context
                    actual_resolution = self.parameter_resolver.resolve(selected_context)
                    if actual_resolution.blocked or actual_resolution.recommended is None:
                        self._resolve_parameter(selected_context, snapshots, problems, snapshot_at,
                                                detail_id=line.line_id, resolved=actual_resolution)
                        continue
                    selected_factor = actual_resolution.recommended.factor
                    association = self.parameter_resolver.reference_binding_for(actual_resolution)
                    # Source edition and factor year are distinct. The existing
                    # bridge used Factor.version; Excel already keeps the real
                    # Source edition. Accept only these actually verified forms.
                    source_versions = {selected_factor.version}
                    if association.binding is not None and association.binding.source_version is not None:
                        source_versions.add(association.binding.source_version)
                    comparable_factor = replace(
                        factor, unit=selected_factor.unit, source_version=selected_factor.version,
                    ) if (
                        factor is not None and factor.unit.replace("₂", "2") == selected_factor.unit.replace("₂", "2")
                        and factor.source_version in source_versions
                    ) else factor
                    if comparable_factor is not None and not self._factor_value_matches(
                        comparable_factor, selected_factor,
                    ):
                        problems.append(_problem(
                            "CAR-VAL-ELECTRICITY-SOURCE-MISMATCH", IssueLevel.ERROR,
                            "输出电力的采用值、单位或来源与所选目录因子不一致；保留原输入，请重新确认来源。",
                            line.line_id,
                        ))
                        continue
                    if self._electricity_source_policy_invalid(
                        actual_resolution, direction="EXPORTED", attribute="CONVENTIONAL",
                        problems=problems, field_id=line.line_id,
                    ):
                        continue
                    # The very same resolution supplies qualification, arithmetic
                    # and the immutable snapshot. Do not resolve it a second time.
                    factor_value = self._resolve_parameter(
                        selected_context, snapshots, problems, snapshot_at,
                        detail_id=line.line_id, resolved=actual_resolution,
                    )
                    # The original Source edition remains frozen in raw_input;
                    # keep the existing stable Factor-version snapshot contract.
                if quantity is not None and factor_value is not None:
                    amount = purchased_electricity_emission(quantity, factor_value)
                    exported_power_total += amount
                    lines.append(CalculationLine(f"CAR-FLD-POWER-EXPORTED-RESULT.{line.line_id}", SOURCE_EXPORTED_ELECTRICITY, CO2_ID, amount, "tCO2"))
                    traces.append(CalculationTrace(line.line_id, "CAR-FML-EXPORTED-ELECTRICITY-001", SOURCE_EXPORTED_ELECTRICITY, (("QSe", quantity, "MWh"), ("EF2", factor_value, "tCO2/MWh")), "ESe = QSe × EF2", amount, instance_id=line.line_id))
        return exported_power_total

    def _heat_emissions(
        self, input_value: CarbonMaterialInput, calculation: _CalculationState, *, purchased: bool,
    ) -> Decimal:
        problems = calculation.problems
        snapshots = calculation.snapshots
        traces = calculation.traces
        lines = calculation.lines
        snapshot_at = calculation.snapshot_at
        if purchased:
            heat_lines = input_value.purchased_heat
            source_id = SOURCE_PURCHASED_HEAT
            direction = "purchased_heat"
            result_id = "CAR-FLD-HEAT-PURCHASED-RESULT"
            formula_id = "CAR-FML-PURCHASED-HEAT-001"
            symbol = "BGd"
            formula = "EGd = BGd × HM × EF3 / 10⁶"
        else:
            heat_lines = input_value.exported_heat
            source_id = SOURCE_EXPORTED_HEAT
            direction = "exported_heat"
            result_id = "CAR-FLD-HEAT-EXPORTED-RESULT"
            formula_id = "CAR-FML-EXPORTED-HEAT-001"
            symbol = "BSd"
            formula = "ESd = BSd × HM × EF3 / 10⁶"
        heat_status = self._source_check(input_value, source_id, bool(heat_lines), problems)
        heat_total = Decimal("0")
        if heat_status is EmissionSourceStatus.INVOLVED:
            for line in heat_lines:
                if purchased:
                    from .carbon_material_heat import classify_heat_boundary
                    try:
                        boundary_route = classify_heat_boundary(energy_direction="purchased_heat",
                            source_boundary=line.source_boundary, fuel_emissions_accounted=line.fuel_emissions_accounted)
                    except DomainValidationError as exc:
                        problems.append(_problem("CAR-VAL-HEAT-BOUNDARY", IssueLevel.ERROR, str(exc), line.line_id))
                        continue
                    if boundary_route == "INTERNAL_ALREADY_ACCOUNTED":
                        problems.append(_problem("CAR-VAL-HEAT-INTERNAL-ACCOUNTED", IssueLevel.INFO,
                            "同一企业边界内供热燃料已计入燃料排放，本条不重复计购入热力；原燃料排放保持。", line.line_id))
                        continue
                quantity = self._quantity(line.amount, "kg", line.line_id, problems)
                enthalpy = self._enthalpy(line, problems)
                factor = self._heat_factor(
                    line, snapshots, problems, snapshot_at, energy_direction=direction,
                    accounting_period=input_value.period,
                )
                if None not in (quantity, enthalpy, factor):
                    amount = purchased_heat_emission(quantity, enthalpy.value, factor)
                    heat_total += amount
                    lines.append(CalculationLine(f"{result_id}.{line.line_id}", source_id, CO2_ID, amount, "tCO2"))
                    variables = [(symbol, quantity, "kg"), ("HM", enthalpy.value, "kJ/kg"), ("EF3", factor, "tCO2/GJ")]
                    if line.steam_amount_t is not None:
                        variables.append(("steam_quantity_input", line.steam_amount_t.value, "t"))
                    if enthalpy.reference_value is not None and enthalpy.source == "USER_MANUAL":
                        variables.append(("HM_reference", enthalpy.reference_value, "kJ/kg"))
                    enthalpy_source = "用户手动填写" if enthalpy.source == "USER_MANUAL" else "IAPWS-IF97自动物性"
                    traces.append(CalculationTrace(
                        line.line_id, formula_id, source_id, tuple(variables),
                        f"{formula}；焓值来源：{enthalpy_source}", amount,
                        instance_id=line.line_id,
                        provenance=self._steam_trace_provenance(line, enthalpy),
                    ))
        return heat_total

    def _finalize_outcome(
        self, input_value: CarbonMaterialInput, calculation: _CalculationState,
        source_subtotals: dict[str, Decimal], report_qualification: ReportQualification,
        fume_coverage: FumeSegmentsResult | None,
    ) -> CarbonMaterialCalculationOutcome:
        problems = calculation.problems
        snapshots = calculation.snapshots
        traces = calculation.traces
        lines = calculation.lines
        snapshot_at = calculation.snapshot_at
        calculation_result: CalculationResult | None = None
        evidence: CarbonMaterialCalculationEvidence | None = None
        if not contains_errors(problems):
            fuel_total = source_subtotals["fuel"]
            calc_total = source_subtotals["calcination"]
            bake_total = source_subtotals["baking"]
            graph_total = source_subtotals["graphitization"]
            gas_total = source_subtotals["gas_control"]
            purchased_power_total = source_subtotals["purchased_electricity"]
            purchased_heat_total = source_subtotals["purchased_heat"]
            exported_power_total = source_subtotals["exported_electricity"]
            exported_heat_total = source_subtotals["exported_heat"]
            direct_total = direct_emission(fuel_total, calc_total, bake_total, graph_total, gas_total)
            indirect_total = indirect_emission(purchased_power_total, purchased_heat_total, exported_power_total, exported_heat_total)
            grand_total = total_emission(direct_total, indirect_total)
            try:
                software_supplement = evaluate_external_co2_supplement(input_value.external_co2,
                    carbon_total_tco2=grand_total, carbon_complete=(fume_coverage is None or fume_coverage.complete) and not (input_value.fume_incinerations and input_value.fume_execution_version == "FUME_V1"),
                    policy=self.policy, numeric_profile_id=self.numeric_profile_id)
            except DomainValidationError as exc:
                problems.append(_problem('CAR-VAL-EXTERNAL-CO2-INPUT', IssueLevel.ERROR, str(exc), 'external_co2'))
                return CarbonMaterialCalculationOutcome(input_value, None, tuple(problems), tuple(snapshots), tuple(traces))
            if software_supplement['status']=='PENDING':
                problems.append(_problem('CAR-VAL-EXTERNAL-CO2-PENDING', IssueLevel.WARNING,
                    '外部补充值待填，原标准结果仍有效；软件补充合计未形成，不把空白当作0。', 'external_co2'))
            lines.extend((
                CalculationLine("CAR-FLD-DIRECT-RESULT", "CAR-RULE-TOTAL-001", CO2_ID, direct_total, "tCO2"),
                CalculationLine("CAR-FLD-INDIRECT-RESULT", "CAR-RULE-TOTAL-001", CO2_ID, indirect_total, "tCO2"),
                CalculationLine("CAR-FLD-TOTAL-RESULT", "CAR-RULE-TOTAL-001", CO2_ID, grand_total, "tCO2"),
            ))
            traces.extend((
                CalculationTrace("CAR-DIRECT", "CAR-FML-DIRECT-001", "CAR-RULE-TOTAL-001", (("EFu", fuel_total, "tCO2"), ("EC", calc_total, "tCO2"), ("EB", bake_total, "tCO2"), ("EG", graph_total, "tCO2"), ("EP", gas_total, "tCO2")), "ES = EFu + EC + EB + EG + EP", direct_total),
                CalculationTrace("CAR-INDIRECT", "CAR-FML-INDIRECT-001", "CAR-RULE-TOTAL-001", (("EGe", purchased_power_total, "tCO2"), ("EGd", purchased_heat_total, "tCO2"), ("ESe", exported_power_total, "tCO2"), ("ESd", exported_heat_total, "tCO2")), "EI = EGe + EGd - ESe - ESd", indirect_total),
                CalculationTrace("CAR-TOTAL", "CAR-FML-TOTAL-001", "CAR-RULE-TOTAL-001", (("ES", direct_total, "tCO2"), ("EI", indirect_total, "tCO2")), "ET = ES + EI", grand_total),
            ))
            calculation_result = CalculationResult("result." + input_value.input_id, STANDARD_ID, ALGORITHM_VERSION, tuple(lines), grand_total, "tCO2", snapshot_at, tuple(problems))
            generic_input = AccountingInput(
                input_id=input_value.input_id,
                standard_id=STANDARD_ID,
                period=input_value.period,
                enterprise_name=input_value.enterprise_name,
                boundary_component_ids=input_value.boundary_component_ids,
                emission_sources=tuple(EmissionSourceSelection(item.source_id, item.status is EmissionSourceStatus.INVOLVED) for item in input_value.source_states),
            )
            rule_snapshot = self._effective_rule_snapshot()
            trace_snapshot = self._trace_snapshot(calculation_result, traces, snapshots, source_subtotals)
            provenance_snapshot = self._provenance_snapshot(rule_snapshot, snapshots)
            trace_snapshot["software_supplement"] = software_supplement
            provenance_snapshot["software_supplement_method"] = {"business_id":"CAR-SUP-OTHER-ACTIVITY-CO2", "method_version":software_supplement["method_version"], "issue_id":"GHG-STD-32151-34-016", "standard_formula":False}
            if fume_coverage is not None:
                trace_snapshot["fume_monitoring"] = _snapshot_value(fume_coverage)
                trace_snapshot["fume_monitoring"]["complete"] = fume_coverage.complete
                for frozen, coverage in zip(trace_snapshot["fume_monitoring"]["coverage"], fume_coverage.coverage):
                    frozen["complete"] = coverage.complete
                provenance_snapshot["adopted_fume_method"] = {"version": fume_coverage.calculator_version, "issue_id": fume_coverage.standard_issue_id, "execution_version": input_value.fume_execution_version, "mapping_version": "SM01-2026-10-17-R11-CANDIDATE", "decision_status": "OWNER_APPROVED_SOFTWARE_DECISION_NOT_FROZEN"}

            def freeze_snapshot(value: object) -> str:
                return json.dumps(_snapshot_value(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))

            evidence = CarbonMaterialCalculationEvidence(
                input_snapshot=generic_input,
                standard_version=self.standard_version,
                effective_rule_ids=tuple(sorted(self._effective_rule_ids)),
                raw_input_snapshot_json=freeze_snapshot(input_value),
                trace_snapshot_json=freeze_snapshot(trace_snapshot),
                provenance_snapshot_json=freeze_snapshot(provenance_snapshot),
                reporting_snapshot_json=freeze_snapshot(input_value.reporting_data),
                report_qualification_json=freeze_snapshot(report_qualification),
            )

        return CarbonMaterialCalculationOutcome(input_value, calculation_result, tuple(problems), tuple(snapshots), tuple(traces), ALGORITHM_VERSION, None, report_qualification, evidence)


__all__ = [
    "ExternalCO2Input", "ALGORITHM_VERSION", "MAPPING_VERSION", "STANDARD_ID", "STANDARD_VERSION", "ActivityDataEvidence", "CarbonReportingData", "MeasuredFactorEvidence", "ReportQualification", "verify_record_aggregation", "CarbonMaterialCalculationEvidence", "CarbonMaterialCalculationOutcome", "CarbonMaterialCalculator", "CarbonMaterialInput", "CarbonateComponent", "CalcinationInput", "BakingInput", "GraphitizationInput", "FumeIncinerationInput", "FGDInput", "FuelInput", "FuelPath", "FuelType", "HeatFactorMode", "HeatInput", "ElectricityOutputLine", "EmissionSourceState", "EmissionSourceStatus", "InputValue", "MaterialBasis", "MaterialComponentKind", "ParameterSourceKind", "ParameterValue", "SteamEnthalpyEvaluation", "SteamKind", "baking_emission", "calcination_emission", "direct_emission", "fgd_emission", "fuel_energy_from_mass", "fuel_energy_from_volume", "fuel_heat_emission", "fuel_mass_emission", "fuel_volume_emission", "fume_incineration_emission", "graphitization_emission", "indirect_emission", "purchased_electricity_emission", "purchased_heat_emission", "saturated_steam_enthalpy", "steam_reference_table_rows", "superheated_steam_enthalpy", "total_emission",
]
