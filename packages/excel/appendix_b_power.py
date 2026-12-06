"""Table B.8 electricity workbook input."""
from __future__ import annotations

from decimal import Decimal

from packages.core.models import AccountingPeriod, ElectricityAcquisitionMode, ElectricityAttribute
from packages.core.parameter_resolution import (
    ElectricityConsumptionDetail,
    NATIONAL_ELECTRICITY_PARAMETER_ID,
    PROVINCIAL_ELECTRICITY_PARAMETER_ID,
    REGIONAL_ELECTRICITY_PARAMETER_ID,
    UserProvidedParameterValue,
)
from packages.standards.carbon_material import (
    STANDARD_ID,
    ElectricityOutputLine,
    InputValue,
    SOURCE_EXPORTED_ELECTRICITY,
    SOURCE_PURCHASED_ELECTRICITY,
)
from packages.standards.carbon_material_national_defaults import CarbonMaterialParameterResolver

from .ingress import ImportMessage
from .appendix_b_common import (
    _factor_value,
    _has_value,
    _is_appendix_footer_row,
    _stable_id,
    _user_parameter,
)


def _warn_power_applicability(warnings, location):
    warnings.append(ImportMessage(
        "EXB01_ELECTRICITY_APPLICABILITY_REVIEW",
        "请核对所用电力因子的适用范围与年份；来源说明可补充，此提醒不阻断核算。",
        location, "电力排放因子",
    ))


def _electricity_geography_level(region: str | None, period: AccountingPeriod, *, queries, direction: str) -> str:
    if region in (None, "", "全国") or queries is None:
        return "全国" if region in (None, "", "全国") else "省级"
    choices = queries.electricity_regions_by_level(period, direction=direction)
    if region in choices.get("区域", ()):
        return "区域"
    return "省级"


def _electricity_catalog_matches(region: str | None, period: AccountingPeriod, value: Decimal, *, queries, direction: str):
    """Match an entered B.8 factor to one unique, Resolver-approved source basis."""
    if queries is None:
        return ()
    options = list(queries.electricity_catalog_options("全国", None, period, direction=direction)) if region in (None, "全国") else []
    choices = queries.electricity_regions_by_level(period, direction=direction)
    if region in choices.get("区域", ()):
        options.extend(queries.electricity_catalog_options("区域", region, period, direction=direction))
    elif region in choices.get("省级", ()):
        options.extend(queries.electricity_catalog_options("省级", region, period, direction=direction))
    matches = tuple(item for item in options if value == _factor_value(item.factor))
    return matches


def _parameter_unit(parameter_id, fallback, *, parameters):
    # Resolver overrides are validated in the Catalog's declared canonical unit.
    parameter = parameters.get(parameter_id.lower())
    return str(getattr(parameter, "canonical_unit", getattr(parameter, "default_unit", fallback))) if parameter else fallback


def parse_power(workbook, context, reader, errors, warnings, purchased, exported, involved, unit_id, enterprise_id, *, queries, parameters, resolver, resolve_default, adopt_factor):
    ws = workbook["B.8"]
    stop = next((r for r in range(3, ws.max_row + 1)
                 if _is_appendix_footer_row(ws, r)), ws.max_row + 1)
    for row in range(3, stop):
        if not any(_has_value(ws[f"{col}{row}"]) for col in "BCD"):
            continue
        direction = reader.text(workbook, "B.8", f"A{row}", errors, required=True, field_label="电力方向")
        label = reader.text(
            workbook, "B.8", f"B{row}", errors,
            required=direction == "购入", field_label="电力属性",
        )
        valid_direction = direction in {"购入", "输出"}
        valid_label = (
            label in {"电网电力", "非化石电力"}
            if direction == "购入"
            else label is None or label in {"电网电力", "非化石电力"}
        )
        if not valid_direction and direction is not None:
            errors.append(ImportMessage("EXB01_ELECTRICITY_DIRECTION_INVALID", "电力方向只能是“购入”或“输出”。", f"B.8!A{row}", "电力方向"))
        if valid_direction and not valid_label and label is not None:
            errors.append(ImportMessage("EXB01_ELECTRICITY_ATTRIBUTE_INVALID", "电力属性只能选择“电网电力”或“非化石电力”；输出行可留空。", f"B.8!B{row}", "电力属性"))
        if direction == "输出" and label is not None and valid_label:
            warnings.append(ImportMessage(
                "EXB01_OUTPUT_ATTRIBUTE_NOT_APPLICABLE",
                f"输出电力不适用购入电力属性；B列原文“{label}”仅作为填报证据保留，不用于选择输出因子。",
                f"B.8!B{row}", "电力属性",
            ))
        if not valid_direction or not valid_label:
            reader.observe_unused(workbook, "B.8", f"C{row}", warnings, field_label="电量")
            reader.observe_unused(workbook, "B.8", f"D{row}", warnings, field_label="电力排放因子")
            continue
        amount = reader.number(workbook, "B.8", f"C{row}", errors, required=True, field_label="电量")
        if amount is None:
            reader.observe_unused(workbook, "B.8", f"D{row}", warnings, field_label="电力排放因子")
            continue
        factor_value = reader.number(workbook, "B.8", f"D{row}", errors, field_label="电力排放因子")

        nonfossil_purchase = direction == "购入" and label == "非化石电力"
        region = (
            None if context.region == "全国" else context.region
        ) if direction == "输出" or label == "电网电力" else None
        direction_token = "purchased" if direction == "购入" else "exported"
        geography_level = _electricity_geography_level(region, context.period, direction=direction_token, queries=queries)
        parameter_id = "electricity_emission_factor_nonfossil" if nonfossil_purchase else {
            "全国": NATIONAL_ELECTRICITY_PARAMETER_ID,
            "区域": REGIONAL_ELECTRICITY_PARAMETER_ID,
            "省级": PROVINCIAL_ELECTRICITY_PARAMETER_ID,
        }[geography_level]
        if not nonfossil_purchase and queries is not None:
            candidates = queries.electricity_options(region, context.period, direction=direction_token)
            default = candidates[0].factor if candidates else None
        else:
            default = resolve_default(
                parameter_id,
                context.period,
                region=region,
                direction=direction_token,
                electricity_attribute=(
                    ElectricityAttribute.NONFOSSIL if nonfossil_purchase
                    else ElectricityAttribute.ORDINARY
                ),
                electricity_acquisition_mode=ElectricityAcquisitionMode.PURCHASED,
            )
        resolver_unit = _parameter_unit(parameter_id, "tCO₂/MWh", parameters=parameters)

        if nonfossil_purchase:
            if default is None:
                errors.append(ImportMessage(
                    "EXB01_NONFOSSIL_FACTOR_UNRESOLVED",
                    "当前 Resolver 没有可用的非化石电力零因子；请核验目录，不回退到普通电网因子。",
                    f"B.8!D{row}", "电力排放因子",
                ))
            elif factor_value is not None and factor_value != _factor_value(default):
                errors.append(ImportMessage(
                    "EXB01_NONFOSSIL_FACTOR_MISMATCH",
                    "非化石电力排放因子只能采用当前 Resolver 核验值；此单元格数值与核验值不一致。",
                    f"B.8!D{row}", "电力排放因子",
                ))
            purchased.append(ElectricityConsumptionDetail(
                detail_id=_stable_id("power", unit_id, row), enterprise_id=enterprise_id,
                standard_id=STANDARD_ID, accounting_period=context.period,
                electricity_amount=amount, electricity_unit="MWh",
                acquisition_mode=ElectricityAcquisitionMode.PURCHASED,
                attribute=ElectricityAttribute.NONFOSSIL, region=None,
            ))
            involved.add(SOURCE_PURCHASED_ELECTRICITY)
            continue

        factor_cell = f"B.8!D{row}"
        source_reference = context.factor_source_references.get(factor_cell)
        source_confirmed = factor_cell in context.factor_source_overrides and bool(source_reference)
        matched_options = _electricity_catalog_matches(
            context.region, context.period, factor_value, queries=queries, direction=direction_token,
        ) if factor_value is not None and not source_confirmed else ()
        selected_option = matched_options[0] if len(matched_options) == 1 else None
        if len(matched_options) > 1:
            choices = "、".join(dict.fromkeys(
                f"{item.table_number}（{item.source_document_name or item.factor.source_id}）"
                for item in matched_options
            ))
            warnings.append(ImportMessage(
                "EXB01_ELECTRICITY_FACTOR_BASIS_AMBIGUOUS",
                f"该数值与多个已核验电力因子口径一致（{choices}）。请核对来源。",
                factor_cell, "电力排放因子",
            ))
        if (factor_value is not None and isinstance(resolver, CarbonMaterialParameterResolver)
                and not source_confirmed):
            candidate_id = selected_option.factor.factor_id if selected_option is not None else None
            if candidate_id is None or context.factor_library_confirmations.get(factor_cell) != candidate_id:
                message = "请确认按其他合法来源采用并填写依据，或将该格留空后重新预览适用缺省值。"
                if selected_option is not None:
                    candidate = selected_option.factor
                    message = (
                        f"本次国家库候选为 {selected_option.label}（{candidate.value} {candidate.unit}，"
                        f"{candidate.source_location}）。请明确选择是否采用，或确认其他合法来源并填写依据。"
                    )
                errors.append(ImportMessage(
                    "EXB01_ELECTRICITY_SOURCE_RECONFIRM", message, factor_cell, "电力排放因子", candidate_id,
                ))
                continue

        if direction == "购入":
            selected_id = (
                selected_option.factor.factor_id if selected_option is not None
                else default.factor_id if factor_value is None and default is not None
                else None
            )
            if selected_option is not None:
                region = selected_option.region
                parameter_id = selected_option.factor.parameter_id
                basis = f"{selected_option.table_number}（{selected_option.label}）"
                source_name = selected_option.source_document_name or selected_option.factor.source_id
                source_location = selected_option.factor.source_location or "来源位置未记录"
                selection_reason = (
                    f"采用本次核验的{basis}。来源{source_name}，{source_location}。"
                    "填报人在预览中确认采用该国家库候选。"
                )
            elif selected_id is not None:
                selection_reason = "采用当前 Resolver 推荐的核验电力因子。"
            else:
                selection_reason = None
            override = None
            if factor_value is not None and selected_id is None:
                override = UserProvidedParameterValue(
                    factor_value, resolver_unit, source_reference=source_reference if source_confirmed else None,
                    selection_reason=(
                        "填报人已确认按其他来源采用本行电力因子。"
                        if source_confirmed else
                        "附录B数值匹配多个目录因子口径，未自动绑定；请核对来源，暂作为用户提供参数。"
                        if len(matched_options) > 1
                        else "附录B提供未核验来源的电力排放因子。"
                    ),
                )
                if len(matched_options) <= 1:
                    _warn_power_applicability(warnings, f"B.8!D{row}")
            elif factor_value is None and default is None:
                errors.append(ImportMessage("EXB01_ELECTRICITY_FACTOR_UNRESOLVED", "当前期间和地区没有可用的核验电力因子；请补充地区或更正核算期间。", f"B.8!D{row}", "电力排放因子"))
            purchased.append(ElectricityConsumptionDetail(
                detail_id=_stable_id("power", unit_id, row), enterprise_id=enterprise_id,
                standard_id=STANDARD_ID, accounting_period=context.period,
                electricity_amount=amount, electricity_unit="MWh",
                acquisition_mode=ElectricityAcquisitionMode.PURCHASED,
                attribute=ElectricityAttribute.ORDINARY, region=region,
                selected_factor_id=selected_id,
                factor_selection_reason=selection_reason,
                factor_override=override,
            ))
            involved.add(SOURCE_PURCHASED_ELECTRICITY)
            continue

        output_attribute_note = (
            f"；B列原文“{label}”按 PR37 作为不适用购入属性的填报证据保留"
            if label is not None else ""
        )
        if selected_option is not None:
            region = selected_option.region
            parameter_id = selected_option.factor.parameter_id
            basis = selected_option.label
            source_name = selected_option.source_document_name or selected_option.factor.source_id
            source_location = selected_option.factor.source_location or "来源位置未记录"
            parameter = adopt_factor(
                selected_option.factor,
                f"采用本次核验的{basis}。来源{source_name}，{source_location}。"
                f"填报人在预览中确认采用该国家库候选{output_attribute_note}。",
                unit="tCO2/MWh",
            )
        elif len(matched_options) > 1:
            parameter = _user_parameter(
                factor_value, parameter_id, "tCO2/MWh", f"B.8!D{row}",
                selection_reason=(
                    "附录B数值匹配多个目录因子口径，未自动绑定；请核对来源，暂作为用户提供参数。"
                    + output_attribute_note
                ),
            )
        elif factor_value is None:
            parameter = adopt_factor(
                default, f"采用当前 Resolver 核验的输出电力适用因子{output_attribute_note}。"
            ) if default is not None else None
            if parameter is None:
                errors.append(ImportMessage("EXB01_ELECTRICITY_FACTOR_UNRESOLVED", "当前期间和地区没有可用的核验输出电力因子；请填写可追溯的因子值。", f"B.8!D{row}", "电力排放因子"))
        elif not source_confirmed and default is not None and factor_value == _factor_value(default):
            parameter = adopt_factor(
                default, f"数值与当前 Resolver 核验的输出电力因子完全一致{output_attribute_note}。"
            )
        else:
            _warn_power_applicability(warnings, f"B.8!D{row}")
            parameter = _user_parameter(
                factor_value, parameter_id, "tCO2/MWh",
                f"{factor_cell}（取值依据：{source_reference}）" if source_confirmed else factor_cell,
                selection_reason=(
                    ("填报人已确认本行输出电力因子的其他来源" if source_confirmed
                     else "附录B提供未核验来源的输出电力排放因子") + output_attribute_note + "。"
                ),
            )
        exported.append(ElectricityOutputLine(
            line_id=_stable_id("power-export", unit_id, row),
            amount=InputValue(amount, "MWh", source_reference=f"B.8!C{row}"),
            factor=parameter, unit="MWh", region=region,
        ))
        involved.add(SOURCE_EXPORTED_ELECTRICITY)
