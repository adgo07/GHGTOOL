"""Assemble source-qualified carbon desulfurization parameters."""

from __future__ import annotations

from decimal import Decimal

from packages.application.carbon_material_input_sources import parameter_value_from_factor
from packages.core.decimal_policy import DecimalPolicy
from packages.core.errors import DomainValidationError
from packages.core.models import Factor
from packages.standards.carbon_material import ParameterSourceKind, ParameterValue
from packages.standards.catalog import FactorCatalogRecord


def resolve_fgd_emission_factor(
    *,
    factor_mode: str | None,
    ef_text: str | None,
    source_ref: str | None,
    catalog_carbonate: bool,
    actual_factor: Factor | FactorCatalogRecord | None,
    saved_factor_id: str | None,
) -> ParameterValue | None:
    if factor_mode == "STANDARD_DEFAULT":
        if not catalog_carbonate or actual_factor is None:
            raise DomainValidationError(
                "已保存的脱硫剂标准排放因子无法匹配当前目录项；请重新选择碳酸盐目录项，"
                "或确认适用的实测来源并填写。"
            )
        if saved_factor_id != actual_factor.factor_id:
            raise DomainValidationError(
                "已保存的脱硫剂标准排放因子目录身份与当前目录项不一致；请重新选择碳酸盐目录项，"
                "或确认适用的实测来源并填写。"
            )
        current_factor_value = Decimal(str(actual_factor.value))
        if ef_text is not None and Decimal(str(ef_text)) != current_factor_value:
            raise DomainValidationError(
                f"脱硫剂碳酸盐标准排放因子保存值 {ef_text} tCO₂/t 与当前目录值 "
                f"{current_factor_value} tCO₂/t 不一致；请重新选择碳酸盐目录项确认，"
                "或确认适用的实测来源并填写。"
            )
        factor_value = parameter_value_from_factor(actual_factor, "按同次Resolver核验的精确C.2来源采用。")
    elif factor_mode in {"CALCULATED", "MEASURED", "USER_DEFINED"} and ef_text is not None:
        source_kind = {
            "MEASURED": ParameterSourceKind.MEASURED,
            "USER_DEFINED": ParameterSourceKind.USER_DEFINED,
            "CALCULATED": ParameterSourceKind.CALCULATED,
        }.get(str(factor_mode), ParameterSourceKind.USER_DEFINED)
        factor_value = ParameterValue(
            parameter_id="fgd_carbonate_emission_factor_user",
            value=ef_text,
            unit="tCO2/t",
            source_kind=source_kind,
            source_id=None,
            source_version=None,
            source_location=f"参数来源：{source_ref}" if source_ref else None,
            selection_reason=(
                "采用用户按化学组成计算的碳酸盐排放因子。"
                if source_kind is ParameterSourceKind.CALCULATED
                else "采用企业实测碳酸盐排放因子并保留真实来源类型。"
            ),
        )
    else:
        if ef_text is not None and factor_mode is None:
            raise DomainValidationError("请确认碳酸盐名称：目录项使用标准因子，未登记组分填写实测因子。")
        factor_value = None

    return factor_value


def resolve_fgd_ratio_parameter(
    *,
    field: str,
    parameter_id: str,
    raw: str | None,
    mode: str | None,
    source_ref: str | None,
    default_allowed: bool,
    factor: Factor | FactorCatalogRecord | None,
    policy: DecimalPolicy,
) -> ParameterValue | None:
    if mode == "STANDARD_DEFAULT" and default_allowed:
        if factor is not None and raw is not None:
            current_default = Decimal(str(factor.value))
            if Decimal(str(raw)) != current_default:
                shown_value = policy.multiply(Decimal(str(raw)), 100)
                current_shown_value = policy.multiply(current_default, 100)
                label = "碳酸盐含量" if field == "i" else "转化率"
                raise DomainValidationError(
                    f"脱硫剂{label}标准缺省保存值 {shown_value}% 与当前目录值 "
                    f"{current_shown_value}% 不一致；请重新选择碳酸盐目录项确认，"
                    "或确认适用的实测来源并填写。"
                )
        if raw is None:
            return None
        return parameter_value_from_factor(
            factor, "采用当前核算期间 Resolver 核验的标准缺省参数。"
        ) if factor is not None else None
    if mode == "STANDARD_DEFAULT":
        raise DomainValidationError("多组分碳酸盐含量不能沿用单组分缺省值，请确认实测来源并填写。")
    if raw is None:
        return None
    source_kind = {
        "CALCULATED": ParameterSourceKind.CALCULATED,
        "MEASURED": ParameterSourceKind.MEASURED,
        "USER_DEFINED": ParameterSourceKind.USER_DEFINED,
    }.get(str(mode))
    if source_kind is None:
        raise DomainValidationError(f"请为碳酸盐{('含量' if field == 'i' else '转化率')}选择适用的标准缺省或实测值来源。")
    return ParameterValue(
        parameter_id=parameter_id,
        value=Decimal(str(raw)),
        unit="ratio",
        source_kind=source_kind,
        source_id=None,
        source_version=None,
        source_location=f"参数来源说明：{source_ref}" if source_ref else None,
        selection_reason=(
            "采用企业实测比例参数。" if source_kind is ParameterSourceKind.MEASURED
            else "采用按资料计算的比例参数。" if source_kind is ParameterSourceKind.CALCULATED
            else "保留旧项目中已保存的用户填写比例来源。"
        ),
    )
