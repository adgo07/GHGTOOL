"""Resolve carbon accounting input sources and canonical fuel values."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Sequence

from packages.application.catalog_parameter_queries import CatalogFuelOption
from packages.core.errors import DomainValidationError
from packages.core.models import Factor, ParameterType, ValueType
from packages.core.parameter_resolution import ParameterResolutionContext, ParameterResolver
from packages.standards.carbon_material import (
    STANDARD_ID, FuelInput, FuelPath, FuelType, ParameterSourceKind, ParameterValue,
)
from packages.standards.carbon_material_input_policy import FUEL_QUANTITIES, InputOrigin, match_fuel_option
from packages.standards.carbon_material_national_defaults import PROCESS_DEFAULTS, national_binding_for
from packages.standards.catalog import FactorCatalogRecord


def resolve_bound_default_factor(
    resolver: ParameterResolver,
    parameter_id: str,
    heat_context: ParameterResolutionContext,
) -> Factor | None:
    """Return a current default only when its recommended factor has a national binding."""
    parameter_id = parameter_id.lower()
    context = heat_context
    if parameter_id in PROCESS_DEFAULTS:
        context = ParameterResolutionContext(
            parameter_id=parameter_id,
            standard_id=STANDARD_ID,
            accounting_period=heat_context.accounting_period,
            subject_id=PROCESS_DEFAULTS[parameter_id][1],
            parameter_type=ParameterType.PROCESS_DEFAULT_PARAMETER,
        )
    resolution = resolver.resolve(context)
    if resolution.recommended is None or national_binding_for(resolver, resolution) is None:
        return None
    return resolution.recommended.factor


def confirmed_fuel_option(
    options: Sequence[CatalogFuelOption],
    confirmed_name: str,
    *,
    legacy_custom_identity: bool,
) -> CatalogFuelOption | None:
    if legacy_custom_identity or not confirmed_name:
        return None
    return match_fuel_option(options, confirmed_name)


def fuel_lhv_uses_path(unit: str, path: FuelPath) -> bool:
    """Match the selected path against the catalog heating-value unit."""
    aliases = str.maketrans({"₂": "2", "³": "3", "⁴": "4"})
    expected = FUEL_QUANTITIES[path.value].lhv_unit
    return unit.translate(aliases) == expected.translate(aliases)


def _parameter_source_kind(value_type: ValueType) -> ParameterSourceKind:
    return {
        ValueType.STANDARD_SPECIFIED: ParameterSourceKind.STANDARD_SPECIFIED,
        ValueType.STANDARD_DEFAULT: ParameterSourceKind.STANDARD_DEFAULT,
        ValueType.GOVERNMENT_PUBLISHED: ParameterSourceKind.OFFICIAL_PUBLISHED,
        ValueType.MEASURED: ParameterSourceKind.MEASURED,
        ValueType.DERIVED: ParameterSourceKind.CALCULATED,
        # ParameterSourceKind deliberately has no SYSTEM_CONSTANT member;
        # catalog system constants are surfaced as a project-specified source
        # while retaining the original ValueType in the selector metadata.
        ValueType.SYSTEM_CONSTANT: ParameterSourceKind.PROJECT_SPECIFIED,
    }.get(value_type, ParameterSourceKind.PROJECT_SPECIFIED)


def parameter_value_from_factor(factor: Factor | FactorCatalogRecord, reason: str) -> ParameterValue:
    return ParameterValue(
        factor.parameter_id,
        factor.value,
        factor.unit,
        _parameter_source_kind(factor.value_type),
        factor.source_id,
        getattr(factor, "version", str(factor.factor_year)),
        factor.source_location,
        reason,
        factor.factor_id,
        factor.factor_year,
    )


def resolve_fuel_parameter(
    *,
    fuel_id: str,
    fuel_name: str,
    row_key: str,
    reference: str,
    suffix: str,
    unit: str,
    value: str | Decimal | None,
    source_kind: str | None,
    factor: Factor | FactorCatalogRecord | None,
    default_reason: str | None,
) -> ParameterValue | None:
    """Keep saved defaults distinct from current defaults and preserve source evidence."""
    if source_kind == "STANDARD_DEFAULT":
        if factor is not None:
            try:
                consistent = value is not None and Decimal(str(value)) == Decimal(str(factor.value))
            except (InvalidOperation, TypeError, ValueError):
                consistent = False
            if not consistent:
                name = {"lhv": "低位发热量", "carbon": "单位热值含碳量", "oxidation": "碳氧化率"}.get(suffix, suffix)
                raise DomainValidationError(
                    f"燃料“{fuel_name}”保存的{name}与当前缺省值不一致；"
                    "请重新确认燃料以采用当前缺省值，或选择真实的计算值/实测值来源。原保存值仍保留。"
                )
        reason = default_reason or (
            "采用当前核算期适用的低位发热量。" if suffix == "lhv"
            else "采用当前核算期适用的国家因子库燃料参数。"
        )
        return parameter_value_from_factor(factor, reason) if factor is not None else None
    if source_kind not in {"CALCULATED", "MEASURED", "USER_DEFINED"} or value is None:
        return None
    kind = {
        "CALCULATED": ParameterSourceKind.CALCULATED,
        "MEASURED": ParameterSourceKind.MEASURED,
        "USER_DEFINED": ParameterSourceKind.USER_DEFINED,
    }[str(source_kind)]
    source_name = {
        ParameterSourceKind.CALCULATED: "计算依据",
        ParameterSourceKind.MEASURED: "实测/检测资料",
        ParameterSourceKind.USER_DEFINED: "用户指定来源",
    }[kind]
    evidence_ref_ids = (
        (f"evidence.factor.{fuel_id}.oxidation",)
        if suffix == "oxidation" and kind is ParameterSourceKind.MEASURED and reference
        else ()
    )
    return ParameterValue(
        parameter_id=f"enterprise_fuel_{row_key}_{suffix}",
        value=value,
        unit=unit,
        source_kind=kind,
        source_id=None,
        source_version=None,
        source_location=f"{source_name}：{reference}" if reference else None,
        selection_reason=f"用户选择{source_name}参数；来源编号：{reference or '未提供'}。",
        evidence_ref_ids=evidence_ref_ids,
    )


def build_fuel_input(
    *,
    row_key: str,
    fuel_id: str,
    visible_name: str,
    legacy_name: str,
    selected_option: CatalogFuelOption | None,
    path: FuelPath,
    activity: str,
    carbon_content: ParameterValue | None,
    oxidation_rate: ParameterValue | None,
    lower_heating_value: ParameterValue | None,
) -> FuelInput:
    if selected_option is None:
        fuel_type = FuelType.OTHER if visible_name or legacy_name else None
        fuel_label = visible_name or legacy_name or None
    else:
        fuel_type = selected_option.fuel_type
        fuel_label = selected_option.label if fuel_type is None else None
    return FuelInput(
        fuel_id=fuel_id or f"fuel-{row_key}",
        path=path,
        activity=activity or None,
        carbon_content=carbon_content,
        oxidation_rate=oxidation_rate,
        lower_heating_value=lower_heating_value,
        fuel_type=fuel_type,
        fuel_label=fuel_label,
        origin=InputOrigin.CATALOG if selected_option else InputOrigin.CUSTOM,
        catalog_subject_id=selected_option.subject_id if selected_option else None,
    )
