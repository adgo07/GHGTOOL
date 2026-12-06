"""Convert energy line selections into canonical inputs without desktop controls."""

from __future__ import annotations

from packages.application.carbon_material_input_sources import parameter_value_from_factor
from packages.application.catalog_parameter_queries import CatalogFactorOption
from packages.core.errors import DomainValidationError
from packages.core.models import ElectricityAcquisitionMode, ElectricityAttribute
from packages.core.parameter_resolution import (
    NATIONAL_ELECTRICITY_PARAMETER_ID,
    PROVINCIAL_ELECTRICITY_PARAMETER_ID,
    REGIONAL_ELECTRICITY_PARAMETER_ID,
    UserProvidedParameterValue,
)
from packages.standards.carbon_material import (
    HeatFactorMode,
    HeatInput,
    InputValue,
    ParameterSourceKind,
    ParameterValue,
    SteamKind,
)
from packages.standards.catalog import CatalogRepository


def electricity_parameter_unit(
    repository: CatalogRepository,
    region: str | None,
    geographic_level: str | None = None,
) -> tuple[str, str]:
    level = geographic_level or ("省级" if region else "全国")
    parameter_id = {
        "全国": NATIONAL_ELECTRICITY_PARAMETER_ID,
        "区域": REGIONAL_ELECTRICITY_PARAMETER_ID,
        "省级": PROVINCIAL_ELECTRICITY_PARAMETER_ID,
    }.get(level, NATIONAL_ELECTRICITY_PARAMETER_ID if region is None else PROVINCIAL_ELECTRICITY_PARAMETER_ID)
    for parameter in repository.list_parameters():
        if parameter.parameter_id == parameter_id:
            return parameter_id, str(getattr(parameter, "canonical_unit", getattr(parameter, "default_unit", "tCO2/MWh")))
    return parameter_id, "tCO2/MWh"


def purchased_electricity_source(
    repository: CatalogRepository,
    *,
    acquisition: ElectricityAcquisitionMode,
    attribute: ElectricityAttribute,
    region: str | None,
    geographic_level: str,
    manual: bool,
    manual_factor: str,
    reference: str | None,
    option: CatalogFactorOption | None,
) -> tuple[str | None, str | None, str | None, UserProvidedParameterValue | None]:
    if acquisition is not ElectricityAcquisitionMode.PURCHASED or attribute is not ElectricityAttribute.ORDINARY:
        return None, None, None, None
    if geographic_level != "全国" and region is None:
        raise DomainValidationError("请选择具体区域或省级地区，再填写该地区的购电输入。")
    if manual:
        if not manual_factor:
            raise DomainValidationError("请填写本条普通购入电力的手动排放因子，或切换为参数库候选。")
        _, unit = electricity_parameter_unit(repository, region, geographic_level)
        return region, None, None, UserProvidedParameterValue(
            value=manual_factor,
            unit=unit,
            source_reference=reference,
            selection_reason="在统一本次购电明细中手动填写并采用电力因子。",
        )
    factor = getattr(option, "factor", None)
    if factor is None:
        raise DomainValidationError("请明确选择当前期间与地区适用的电力因子口径；原选因子不会自动替换。")
    return region, factor.factor_id, option.selection_reason, None


def exported_electricity_factor(
    repository: CatalogRepository,
    *,
    region: str | None,
    geographic_level: str,
    manual: bool,
    manual_factor: str,
    source_reference: str,
    option: CatalogFactorOption | None,
    legacy_measured_factor: bool,
) -> ParameterValue:
    if geographic_level != "全国" and region is None:
        raise DomainValidationError("请选择具体区域或省级地区，再填写该地区的输出电力输入。")
    if not manual:
        factor = getattr(option, "factor", None)
        if factor is None:
            raise DomainValidationError("请明确选择当前期间与地区适用的输出电力因子口径；原选因子不会自动替换。")
        return parameter_value_from_factor(factor, option.selection_reason)
    if not manual_factor:
        raise DomainValidationError("请填写本条输出电力的手动排放因子，或切换为参数库候选。")
    if legacy_measured_factor:
        return ParameterValue(
            parameter_id="electricity_emission_factor_measured",
            value=manual_factor,
            unit="tCO2/MWh",
            source_kind=ParameterSourceKind.MEASURED,
            source_id="USER-EXPORTED-ELECTRICITY-SOURCE" if source_reference else None,
            source_version="user-input" if source_reference else None,
            source_location=f"企业实测/检测资料编号：{source_reference}" if source_reference else None,
            selection_reason=f"逐来源实测排放因子；来源编号：{source_reference or '未提供'}。",
        )
    parameter_id, unit = electricity_parameter_unit(repository, region, geographic_level)
    return ParameterValue(
        parameter_id=parameter_id,
        value=manual_factor,
        unit=unit.replace("₂", "2").replace("³", "3").replace("⁴", "4"),
        source_kind=ParameterSourceKind.USER_DEFINED,
        source_id=None,
        source_version=None,
        source_location=source_reference or None,
        selection_reason="用户手动填写并采用本条输出电力因子。",
    )


def build_heat_input(
    *,
    line_id: str,
    purchased: bool,
    amount: str | None,
    enthalpy: str | None,
    pressure: str | None,
    temperature: str | None,
    measured_factor: str | None,
    factor_mode: str | HeatFactorMode,
    source_note: str | None,
    steam_kind: str | SteamKind,
    manual_enthalpy: bool,
    source_boundary: str,
    fuel_emissions_accounted: bool | None,
) -> HeatInput | None:
    if purchased and source_boundary == "INSIDE_ENTERPRISE" and fuel_emissions_accounted is True:
        return HeatInput(
            line_id=line_id, amount=amount, unit="t",
            source_boundary="INSIDE_ENTERPRISE", fuel_emissions_accounted=True,
        )
    if amount is None:
        # Empty current and historical rows have different default boundaries.
        boundary = (source_boundary, fuel_emissions_accounted)
        if (any((enthalpy, pressure, temperature, measured_factor, source_note))
                or boundary not in (("UNCONFIRMED", None), ("OUTSIDE_ENTERPRISE", False))
                or manual_enthalpy or HeatFactorMode(factor_mode) is HeatFactorMode.MEASURED):
            raise DomainValidationError("热力明细尚未填写蒸汽量，请补全该条输入后再核算。")
        return None
    mode = HeatFactorMode(factor_mode)
    factor = None
    if mode is HeatFactorMode.MEASURED:
        if not measured_factor:
            raise DomainValidationError("请填写本条热力来源的实测排放因子，或选择适用的国家因子库缺省值。")
        factor = ParameterValue(
            "heat_emission_factor_measured",
            measured_factor,
            "tCO2/GJ",
            ParameterSourceKind.MEASURED,
            source_id=None,
            source_version=None,
            source_location=f"实测来源说明：{source_note}" if source_note else None,
            selection_reason="用户为本条热力来源填写实测排放因子。",
        )
    kind = SteamKind(steam_kind)
    return HeatInput(
        line_id=line_id,
        amount=amount,
        enthalpy=enthalpy if manual_enthalpy else None,
        factor=factor,
        unit="t",
        steam_kind=kind,
        pressure_mpa=pressure if not manual_enthalpy else None,
        temperature_c=temperature if kind is SteamKind.SUPERHEATED and not manual_enthalpy else None,
        manual_enthalpy=manual_enthalpy,
        factor_mode=mode,
        factor_source_note=source_note,
        steam_amount_t=InputValue(amount, "t"),
        source_boundary=source_boundary,
        fuel_emissions_accounted=fuel_emissions_accounted,
    )
