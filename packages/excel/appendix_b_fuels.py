"""Table B.2 fuel workbook input."""
from __future__ import annotations

from decimal import Decimal

from packages.standards.carbon_material import (
    FuelInput,
    FuelPath,
    FuelType,
    InputValue,
    ParameterSourceKind,
    SOURCE_FUEL,
)
from packages.standards.carbon_material_business_policy import fuel_source_context
from packages.standards.carbon_material_input_policy import (
    InputOrigin,
    fuel_input_policy,
    CALCULATED,
    MEASURED,
    validate_parameter_source_policy,
)

from .ingress import ImportMessage
from .templates import template_capabilities
from .appendix_b_common import (
    _SOURCE_LABEL_KINDS,
    _adopt_exact_default,
    _adopt_user_parameter,
    _factor_value,
    _has_value,
    _is_appendix_footer_row,
    _stable_id,
    _user_parameter,
    _validate_source_choice,
    _warn_missing_source,
)


def _fuel_option(label, *, queries):
    if queries is None:
        return None
    from packages.standards.carbon_material_input_policy import match_fuel_option
    return match_fuel_option(queries.fuel_options(), label)


def _fuel_defaults(option, period, *, queries):
    if queries is None or option is None:
        return None, None, None
    try:
        defaults = queries.fuel_defaults(option.subject_id, period)
    except (AttributeError, TypeError, ValueError):
        return None, None, None
    return tuple(
        item.factor if item else None for item in (
            defaults.lower_heating_value,
            defaults.carbon_content_per_heat,
            defaults.oxidation_rate,
        )
    )


def _fuel_path(label, row, default_lhv, context, errors):
    location = f"B.2!B{row}"
    override = context.fuel_path_overrides.get(location)
    if override is FuelPath.HEAT:
        errors.append(ImportMessage(
            "EXB01_FUEL_PATH_UNSUPPORTED",
            f"“{label}”的消耗量单位栏只支持吨或万立方米，不支持热量路径。",
            location, f"燃料“{label}”的消耗量单位",
        ))
        return None
    if override is not None:
        return override
    unit = getattr(default_lhv, "unit", None)
    if unit == "GJ/t":
        return FuelPath.MASS
    if unit == "GJ/10⁴Nm³":
        return FuelPath.VOLUME
    errors.append(ImportMessage(
        "EXB01_FUEL_PATH_REQUIRED",
        f"“{label}”第 {row} 行的消耗量单位无法从工作簿唯一确定；请明确选择吨或万立方米。",
        location, f"燃料“{label}”的消耗量单位",
    ))
    return None


def _parameter_with_source(value, source_label, default_factor, parameter_id, unit,
                           value_location, source_location, errors, warnings, label, percent=False,
                           allow_user_defined=True, *, policy, adopt_factor):
    allowed_sources = {"缺省值", "计算值", "实测值"}
    if allow_user_defined:
        allowed_sources.add("填写值")
    if source_label is not None and source_label not in allowed_sources:
        errors.append(ImportMessage("EXB01_PARAMETER_SOURCE_INVALID", "来源只能选择“缺省值”“计算值”或“实测值”。", source_location, label))
        return None
    if source_label == "缺省值":
        if value is None:
            return adopt_factor(default_factor, "采用当前期间 Resolver 核验的标准缺省参数。") if default_factor else None
        normalized = policy.divide(value, Decimal("100")) if percent else value
        if default_factor is None or normalized != _factor_value(default_factor):
            errors.append(ImportMessage(
                "EXB01_DEFAULT_PARAMETER_MISMATCH",
                "选择“缺省值”时请清空数值，或确保其与当前期间核验值完全一致；其他数值请改选“实测值”。",
                value_location, label,
            ))
            return adopt_factor(default_factor, "采用当前期间 Resolver 核验的标准缺省参数。") if default_factor else None
        return adopt_factor(default_factor, "数值与当前期间 Resolver 核验值完全一致。")
    if source_label in {"计算值", "实测值", "填写值"}:
        if value is None:
            errors.append(ImportMessage("EXB01_EXPLICIT_PARAMETER_REQUIRED", f"选择“{source_label}”后必须填写参数。", value_location, label))
            return None
        normalized = policy.divide(value, Decimal("100")) if percent else value
        _warn_missing_source(warnings, value_location, label)
        source_kind = {
            "计算值": ParameterSourceKind.CALCULATED,
            "实测值": ParameterSourceKind.MEASURED,
            "填写值": ParameterSourceKind.USER_DEFINED,
        }[source_label]
        return _user_parameter(normalized, parameter_id, unit, value_location, source_kind)
    if value is None:
        warnings.append(ImportMessage("EXB01_PARAMETER_SOURCE_UNSPECIFIED", "来源选择为空；此提醒不阻断计算。", source_location, label))
        return adopt_factor(default_factor, "来源栏为空，采用当前期间 Resolver 核验的标准缺省参数。") if default_factor else None
    normalized = policy.divide(value, Decimal("100")) if percent else value
    if default_factor is not None and normalized == _factor_value(default_factor):
        warnings.append(ImportMessage("EXB01_PARAMETER_SOURCE_UNSPECIFIED", "来源选择为空；数值与已核验缺省值一致，已绑定该目录参数。", source_location, label))
        return adopt_factor(default_factor, "数值与当前期间 Resolver 核验值完全一致。")
    _warn_missing_source(warnings, value_location, label)
    return _user_parameter(normalized, parameter_id, unit, value_location)


def _explicit_fch(sheet, row, origin, source_label, value, factor, *, parameter_id,
                  adopted_column, alternate_column, policy_source_schema, source_valid,
                  adopt_factor, errors, warnings):
    if policy_source_schema and not source_valid:
        return None
    adopted_coordinate = f"{adopted_column}{row}"
    alternate_coordinate = f"{alternate_column}{row}"
    adopted = f"B.2!{adopted_coordinate}"
    alternate = f"B.2!{alternate_coordinate}"
    label = "单位热值含碳量"
    alternate_label = label if policy_source_schema else "其他来源FCh填写值"
    if source_label == "缺省值":
        if origin is InputOrigin.CUSTOM and not policy_source_schema:
            errors.append(ImportMessage(
                "EXB01_CUSTOM_FUEL_DEFAULT_FORBIDDEN",
                "自定义燃料不适用缺省FCh；请选择计算值或实测值并填写L列。",
                f"B.2!N{row}", "单位热值含碳量来源",
            ))
            return None
        if _has_value(sheet[alternate_coordinate]):
            message = (
                "选择缺省值时请清空L列填写值。" if policy_source_schema
                else "选择缺省值时请清空L列，填写的显式FCh不能按缺省值处理。"
            )
            errors.append(ImportMessage("EXB01_FCH_SOURCE_VALUE_CONFLICT", message, alternate, alternate_label))
            return None
        if factor is None:
            errors.append(ImportMessage(
                "EXB01_CATALOG_FCH_UNRESOLVED", "本期没有适用于该燃料的已核验国家因子库单位热值含碳量。",
                adopted, label,
            ))
            return None
        mismatch = (
            "选择缺省值时，H列必须留空或与当前期间 Resolver 核验值完全一致。" if policy_source_schema
            else "选择缺省值时，H列必须留空或与当前期间Resolver核验值完全一致。"
        )
        return _adopt_exact_default(
            value, factor, adopt_factor, "采用本期适用的已核验国家因子库单位热值含碳量。",
            errors, ImportMessage("EXB01_DEFAULT_PARAMETER_MISMATCH", mismatch, adopted, label),
        )
    if source_label not in {"计算值", "实测值"}:
        return None
    if _has_value(sheet[adopted_coordinate]):
        message = (
            "选择计算值或实测值时请清空H列，并在L列填写FCh。" if policy_source_schema
            else "选择计算值或实测值时请清空H列，并在L列填写该来源的FCh。"
        )
        errors.append(ImportMessage(
            "EXB01_FCH_SOURCE_VALUE_CONFLICT", message, adopted,
            label if policy_source_schema else "目录采用值",
        ))
    if value is None:
        errors.append(ImportMessage(
            "EXB01_FCH_EXPLICIT_VALUE_REQUIRED", "已选择FCh来源，必须在L列填写参数值。",
            alternate, alternate_label,
        ))
        return None
    return _adopt_user_parameter(
        value, parameter_id, "tC/GJ", alternate, ParameterSourceKind(_SOURCE_LABEL_KINDS[source_label]),
        warnings, label, selection_reason=f"按B.2明确选择的{source_label}来源采用单位热值含碳量。",
    )


def parse_fuels(workbook, context, reader, errors, warnings, output, involved, unit_id, *, queries, decimal_policy, adopt_factor, template_version="1.0.0"):
    sheet = workbook["B.2"]
    from packages.standards.carbon_material_input_policy import FUEL_QUANTITIES
    current = template_capabilities(template_version).structured_processes
    explicit_source_schema = template_capabilities(template_version).explicit_fuel_sources
    policy_source_schema = template_capabilities(template_version).fuel_source_policy
    def column(legacy_column):
        return chr(ord(legacy_column)+1) if current and legacy_column >= "C" else legacy_column

    stop = next(
        (r for r in range(4, sheet.max_row + 1) if _is_appendix_footer_row(sheet, r)),
        sheet.max_row + 1,
    )
    for row in range(4, stop):
        if not any(_has_value(sheet[f"{column(col)}{row}"]) for col in ("BCEGHK" if current else "BCEGH")):
            continue
        label = reader.text(workbook, "B.2", f"{column('A')}{row}", errors, required=True, field_label="燃料品种")
        if not label:
            continue
        name_mode = reader.text(workbook,"B.2",f"{column('L')}{row}",errors,required=current,field_label="燃料名称类型") if current else None
        if current and name_mode not in {"目录","自定义"}:
            errors.append(ImportMessage("EXB01_FUEL_IDENTITY_REQUIRED","请选择目录燃料或自定义燃料。",f"B.2!{column('L')}{row}","名称类型"))
            continue
        option = None if name_mode == "自定义" else _fuel_option(label, queries=queries)
        if current and name_mode == "目录" and option is None:
            errors.append(ImportMessage("EXB01_FUEL_CATALOG_UNRESOLVED","目录中未找到该燃料；自行填写参数请选择自定义。",f"B.2!{column('L')}{row}","名称类型"))
            continue
        fuel_type = (option.fuel_type or FuelType.OTHER) if option else FuelType.OTHER
        origin = InputOrigin.CATALOG if option else InputOrigin.CUSTOM
        default_lhv, default_carbon, default_oxidation = _fuel_defaults(option, context.period, queries=queries)
        if current:
            unit_label = reader.text(workbook,"B.2",f"C{row}",errors,required=True,field_label="消耗量单位")
            from packages.standards.carbon_material_input_policy import fuel_path_for_unit
            unit_path = fuel_path_for_unit(unit_label)
            path = FuelPath(unit_path) if unit_path is not None else None
            if unit_label is not None and path is None:
                errors.append(ImportMessage("EXB01_FUEL_UNIT_INVALID","消耗量单位请选择t或10⁴Nm³。",f"B.2!C{row}","消耗量单位"))
        else:
            path = _fuel_path(label, row, default_lhv, context, errors)
        activity = reader.number(workbook, "B.2", f"{column('B')}{row}", errors, required=True, field_label=f"燃料“{label}”消耗量")
        if path is None:
            continue
        route = reader.text(workbook, "B.2", f"{column('D')}{row}", errors, required=True, field_label=f"燃料“{label}”碳含量路径")
        if route not in ({"计算值", "实测值", "直接计算值"} if template_capabilities(template_version).direct_calculated_fuel else {"计算值", "实测值"}):
            if route is not None:
                errors.append(ImportMessage("EXB01_FUEL_CARBON_ROUTE_INVALID", "碳含量路径只能是“计算值”或“实测值”。", f"B.2!{column('D')}{row}", "碳含量路径"))
            route = None
        lhv_cell = f"B.2!{column('E')}{row}"
        direct_cell = f"B.2!{column('C')}{row}"
        lhv_source = reader.text(workbook, "B.2", f"{column('F')}{row}", errors, field_label="低位发热量来源")
        oxidation_source = reader.text(workbook, "B.2", f"{column('I')}{row}", errors, field_label="碳氧化率来源")
        fch_source_label = (
            reader.text(workbook, "B.2", f"N{row}", errors, field_label="单位热值含碳量来源")
            if explicit_source_schema else None
        )
        lhv_source_valid = True
        fch_source_valid = True
        oxidation_source_valid = True
        if policy_source_schema:
            if route == "计算值":
                if lhv_source is None:
                    errors.append(ImportMessage("EXB01_PARAMETER_SOURCE_REQUIRED", "请确认低位发热量来源。", f"B.2!{column('F')}{row}", "低位发热量来源"))
                    lhv_source_valid = False
                elif lhv_source not in _SOURCE_LABEL_KINDS:
                    errors.append(ImportMessage("EXB01_PARAMETER_SOURCE_INVALID", "低位发热量来源选择无效。", f"B.2!{column('F')}{row}", "低位发热量来源"))
                    lhv_source_valid = False
                else:
                    lhv_source_valid = _validate_source_choice(
                        "fuel.lhv", lhv_source, origin=origin,
                        has_resolver_binding=default_lhv is not None, errors=errors,
                        resolved_context=fuel_source_context("fuel.lhv", resolver=getattr(queries, "resolver", None), origin=origin, subject_id=option.subject_id if option else None, accounting_period=context.period),
                        location=f"B.2!{column('F')}{row}", field_label="低位发热量来源",
                    )
                if fch_source_label is None:
                    errors.append(ImportMessage("EXB01_FCH_SOURCE_REQUIRED", "请确认单位热值含碳量来源。", f"B.2!N{row}", "单位热值含碳量来源"))
                    fch_source_valid = False
                elif fch_source_label not in _SOURCE_LABEL_KINDS:
                    errors.append(ImportMessage("EXB01_FCH_SOURCE_INVALID", "单位热值含碳量来源选择无效。", f"B.2!N{row}", "单位热值含碳量来源"))
                    fch_source_valid = False
                else:
                    fch_source_valid = _validate_source_choice(
                        "fuel.fch", fch_source_label, origin=origin,
                        has_resolver_binding=default_carbon is not None, errors=errors,
                        resolved_context=fuel_source_context("fuel.fch", resolver=getattr(queries, "resolver", None), origin=origin, subject_id=option.subject_id if option else None, accounting_period=context.period),
                        location=f"B.2!N{row}", field_label="单位热值含碳量来源",
                    )
            if oxidation_source is None:
                errors.append(ImportMessage("EXB01_PARAMETER_SOURCE_REQUIRED", "请确认碳氧化率来源。", f"B.2!{column('I')}{row}", "碳氧化率来源"))
                oxidation_source_valid = False
            elif oxidation_source not in _SOURCE_LABEL_KINDS:
                errors.append(ImportMessage("EXB01_PARAMETER_SOURCE_INVALID", "碳氧化率来源选择无效。", f"B.2!{column('I')}{row}", "碳氧化率来源"))
                oxidation_source_valid = False
            else:
                oxidation_source_valid = _validate_source_choice(
                    "fuel.oxidation", oxidation_source, origin=origin,
                    has_resolver_binding=default_oxidation is not None, errors=errors,
                    resolved_context=fuel_source_context("fuel.oxidation", resolver=getattr(queries, "resolver", None), origin=origin, subject_id=option.subject_id if option else None, accounting_period=context.period),
                    location=f"B.2!{column('I')}{row}", field_label="碳氧化率来源",
                )
        if explicit_source_schema and not policy_source_schema and route == "计算值":
            source_location = f"B.2!N{row}"
            if fch_source_label is None:
                errors.append(ImportMessage(
                    "EXB01_FCH_SOURCE_REQUIRED", "请确认单位热值含碳量来源并选择缺省值、计算值或实测值。",
                    source_location, "单位热值含碳量来源",
                ))
            elif fch_source_label not in {"缺省值", "计算值", "实测值"}:
                errors.append(ImportMessage(
                    "EXB01_FCH_SOURCE_INVALID", "来源只能选择“缺省值”“计算值”或“实测值”。",
                    source_location, "单位热值含碳量来源",
                ))
            if route == "计算值" and lhv_source is None:
                errors.append(ImportMessage(
                    "EXB01_PARAMETER_SOURCE_REQUIRED", "请确认低位发热量来源并选择缺省值、计算值或实测值。",
                    f"B.2!{column('G')}{row}", "低位发热量来源",
                ))
        if explicit_source_schema and not policy_source_schema and oxidation_source is None:
            errors.append(ImportMessage(
                "EXB01_PARAMETER_SOURCE_REQUIRED", "请确认碳氧化率来源并选择缺省值、计算值或实测值。",
                f"B.2!{column('J')}{row}", "碳氧化率来源",
            ))
        carbon_column = column(
            "K" if (
                explicit_source_schema and fch_source_label in {"计算值", "实测值"}
                or not explicit_source_schema and current and origin is InputOrigin.CUSTOM
            ) else "G"
        )
        carbon_cell = f"B.2!{carbon_column}{row}"
        if current and not explicit_source_schema and origin is InputOrigin.CATALOG and _has_value(sheet[f"{column('K')}{row}"]):
            errors.append(ImportMessage("EXB01_CATALOG_FCH_CUSTOM_CELL","目录燃料不能使用自定义FCh填写格。",f"B.2!{column('K')}{row}","自定义单位热值含碳量"))
        if current and not explicit_source_schema and origin is InputOrigin.CUSTOM and _has_value(sheet[f"{column('G')}{row}"]):
            errors.append(ImportMessage("EXB01_CUSTOM_FCH_ADOPTED_CELL","自定义燃料不采用目录FCh，请清空H列并填写L列。",f"B.2!{column('G')}{row}","目录采用值"))

        if route in {"实测值", "直接计算值"}:
            direct = reader.number(workbook, "B.2", f"{column('C')}{row}", errors, required=True, field_label="直接含碳量")
            reader.observe_unused(workbook, "B.2", f"{column('E')}{row}", warnings, field_label="低位发热量", reason="实测直接含碳路径不采用低位发热量；原始数值保留为证据。")
            reader.observe_unused(workbook, "B.2", f"{column('G')}{row}", warnings, field_label="单位热值含碳量", reason="实测直接含碳路径不采用单位热值含碳量；原始数值保留为证据。")
            if current:
                reader.observe_unused(workbook,"B.2",f"{column('K')}{row}",warnings,field_label="其他来源FCh填写值",reason="直接含碳量路径不采用FCh。")
            if explicit_source_schema:
                reader.observe_unused(workbook,"B.2",f"N{row}",warnings,field_label="单位热值含碳量来源",reason="直接含碳量路径不采用FCh来源选择。")
            if template_capabilities(template_version).direct_calculated_fuel and route == "直接计算值":
                for coordinate, name in ((f"{column('E')}{row}", "低位发热量"), (f"{column('G')}{row}", "FCh目录值"), (f"{column('K')}{row}", "FCh填写值")):
                    if _has_value(sheet[coordinate]):
                        errors.append(ImportMessage("EXB01_DIRECT_PATH_VALUE_CONFLICT", "直接计算含碳量路径不采用热值或FCh，请清空冲突数值。", f"B.2!{coordinate}", name))
            lhv_parameter = None
            direct_source_valid = True
            if policy_source_schema and direct is not None:
                issue = validate_parameter_source_policy(
                    "fuel.direct_carbon", CALCULATED if route == "直接计算值" else MEASURED, origin=origin,
                )
                if issue is not None:
                    errors.append(ImportMessage(issue[1], issue[2], direct_cell, "直接含碳量"))
                    direct_source_valid = False
            carbon_parameter = (
                _user_parameter(direct, f"enterprise_fuel_{unit_id}_{row}_carbon", FUEL_QUANTITIES[path.value].direct_carbon_unit, direct_cell, ParameterSourceKind.CALCULATED if route == "直接计算值" else ParameterSourceKind.MEASURED)
                if direct is not None and direct_source_valid else None
            )
            if direct is not None:
                _warn_missing_source(warnings, direct_cell, f"燃料“{label}”直接含碳量")
        elif route == "计算值":
            reader.observe_unused(workbook, "B.2", f"{column('C')}{row}", warnings, field_label="直接含碳量", reason="计算路径不采用直接含碳量；原始数值保留为证据。")
            lhv_value = reader.number(workbook, "B.2", f"{column('E')}{row}", errors, field_label="低位发热量")
            carbon_value = reader.number(workbook, "B.2", f"{carbon_column}{row}", errors, field_label="单位热值含碳量")
            lhv_unit = FUEL_QUANTITIES[path.value].lhv_unit if path else "GJ/t"
            lhv_parameter = None if explicit_source_schema and (lhv_source is None or (policy_source_schema and not lhv_source_valid)) else _parameter_with_source(
                lhv_value, lhv_source, default_lhv,
                option.subject_id + "_lhv" if option else f"enterprise_fuel_{unit_id}_{row}_lhv",
                lhv_unit, lhv_cell, f"B.2!{column('F')}{row}", errors, warnings, "低位发热量",
                allow_user_defined=not explicit_source_schema, policy=decimal_policy, adopt_factor=adopt_factor,
            )
            source_kind_by_label = {
                "缺省值": "STANDARD_DEFAULT",
                "计算值": "CALCULATED",
                "实测值": "MEASURED",
            }
            policy = fuel_input_policy(
                origin, direct_carbon=False,
                carbon_source_kind=source_kind_by_label.get(fch_source_label),
            )
            if explicit_source_schema:
                carbon_parameter = _explicit_fch(
                    sheet, row, origin, fch_source_label, carbon_value, default_carbon,
                    parameter_id=f"enterprise_fuel_{unit_id}_{row}_carbon",
                    adopted_column=column("G"), alternate_column=column("K"),
                    policy_source_schema=policy_source_schema, source_valid=fch_source_valid,
                    adopt_factor=adopt_factor, errors=errors, warnings=warnings,
                )
            elif policy.fch_editable:
                carbon_parameter = _user_parameter(
                    carbon_value, f"enterprise_fuel_{unit_id}_{row}_carbon", "tC/GJ", carbon_cell,
                ) if carbon_value is not None else None
                if carbon_value is not None:
                    _warn_missing_source(warnings, carbon_cell, "自定义燃料单位热值含碳量")
            elif carbon_value is not None and default_carbon is not None and carbon_value != _factor_value(default_carbon):
                errors.append(ImportMessage(
                    "EXB01_CATALOG_FCH_READONLY",
                    "目录燃料单位热值含碳量只采用当前期间核验缺省值；2.0及更早模板的显式数值仅可作为旧证据读取。",
                    carbon_cell, "单位热值含碳量",
                ))
                carbon_parameter = None
            else:
                carbon_parameter = adopt_factor(
                    default_carbon, "采用本期适用的已核验国家因子库单位热值含碳量。"
                ) if default_carbon else None
        else:
            continue

        if path is None or activity is None:
            continue
        oxidation_value = reader.number(workbook, "B.2", f"{column('H')}{row}", errors, field_label="碳氧化率")
        oxidation_parameter = None if explicit_source_schema and (oxidation_source is None or (policy_source_schema and not oxidation_source_valid)) else _parameter_with_source(
            oxidation_value, oxidation_source, default_oxidation,
            option.subject_id + "_oxidation_rate" if option else f"enterprise_fuel_{unit_id}_{row}_oxidation",
            "ratio", f"B.2!{column('H')}{row}", f"B.2!{column('I')}{row}", errors, warnings, "碳氧化率",
            percent=True, allow_user_defined=not explicit_source_schema, policy=decimal_policy, adopt_factor=adopt_factor,
        )
        if route == "计算值" and lhv_parameter is not None:
            expected_unit = {FuelPath.MASS: "GJ/t", FuelPath.VOLUME: "GJ/10⁴Nm³", FuelPath.HEAT: "GJ/GJ"}[path]
            if lhv_parameter.unit != expected_unit:
                errors.append(ImportMessage("EXB01_FUEL_PATH_PARAMETER_UNIT_MISMATCH", "低位发热量目录单位与消耗量单位不一致；请更正单位，或选择实测参数路径。", f"B.2!{column('B')}{row}", "消耗量单位"))
        if route == "计算值" and lhv_parameter is None and (not policy_source_schema or lhv_source_valid):
            errors.append(ImportMessage("EXB01_FUEL_LHV_REQUIRED", "计算路径缺少低位发热量；请填写实测值或使用可核验的目录缺省值。", lhv_cell, "低位发热量"))
        if carbon_parameter is None:
            errors.append(ImportMessage("EXB01_FUEL_CARBON_REQUIRED", "当前路径缺少所需含碳量。", carbon_cell if route == "计算值" else direct_cell, "含碳量"))
        if oxidation_parameter is None and (not policy_source_schema or oxidation_source_valid):
            errors.append(ImportMessage("EXB01_FUEL_OXIDATION_REQUIRED", "缺少碳氧化率；请填写数值或确认当前期间的目录缺省值。", f"B.2!{column('H')}{row}", "碳氧化率"))
        output.append(FuelInput(
            fuel_id=_stable_id("fuel", unit_id, row),
            path=path,
            activity=InputValue(activity, FUEL_QUANTITIES[path.value].activity_unit, source_reference=f"B.2!{column('B')}{row}"),
            carbon_content=carbon_parameter,
            oxidation_rate=oxidation_parameter,
            lower_heating_value=lhv_parameter,
            fuel_type=fuel_type,
            fuel_label=label if fuel_type is FuelType.OTHER else None,
            origin=origin,
            catalog_subject_id=option.subject_id if option else None,
        ))
        involved.add(SOURCE_FUEL)
