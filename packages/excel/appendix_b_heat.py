"""Table B.9 heat workbook input, including previous template layouts."""
from __future__ import annotations

from functools import lru_cache
from types import MappingProxyType

from packages.standards.carbon_material import (
    HeatFactorMode,
    HeatInput,
    InputValue,
    ParameterSourceKind,
    SteamKind,
    SOURCE_EXPORTED_HEAT,
    SOURCE_PURCHASED_HEAT,
)
from packages.standards.carbon_material_input_policy import STEAM_KIND_LABELS

from .ingress import ImportMessage, WorkbookFatalError, read_worksheet_numeric_lexemes
from .templates import read_registered_template, template_capabilities
from .appendix_b_common import (
    _factor_value,
    _has_value,
    _is_appendix_footer_row,
    _stable_id,
    _user_parameter,
    _warn_missing_source,
)


def _parse_heat_v28(workbook, context, reader, errors, warnings, purchased, exported, involved, unit_id):
    ws = workbook["B.9"]
    stop = next((r for r in range(3, ws.max_row+1) if _is_appendix_footer_row(ws,r)), ws.max_row+1)
    for row in range(3,stop):
        if not any(_has_value(ws[f"{col}{row}"]) for col in "BCDEFGHIJKL"):
            continue
        def text(col,label,required=False):
            return reader.text(workbook,"B.9",f"{col}{row}",errors,required=required,field_label=label)
        def number(col,label,required=False):
            return reader.number(workbook,"B.9",f"{col}{row}",errors,required=required,field_label=label)
        direction = text("A","热力方向",True)
        boundary_label = text("J","热源所在边界",direction == "购入")
        accounted_label = text("K","供热燃料是否已计入本企业")
        boundary = {"边界外":"OUTSIDE_ENTERPRISE", "边界内":"INSIDE_ENTERPRISE", "待核实":"UNCONFIRMED", None:"UNCONFIRMED"}.get(boundary_label)
        accounted = {"已计入":True,"未计入":False,"待核实":None,None:None}.get(accounted_label)
        if direction not in {"购入","输出"} or boundary is None or accounted_label not in {"已计入","未计入","待核实",None}:
            errors.append(ImportMessage("EXB01_HEAT_CONTEXT_INVALID","热力方向或边界/燃料声明无效，请使用明确选项。",f"B.9!A{row}","热力资格"))
            continue
        internal = direction == "购入" and boundary == "INSIDE_ENTERPRISE" and accounted is True
        amount = number("C","蒸汽量",not internal)
        if internal:
            for col in "BDEFGHIL":
                reader.observe_unused(workbook,"B.9",f"{col}{row}",warnings,field_label="内部供热辅助草稿",reason="供热燃料已计，不重复计购入热力，辅助输入不参与。")
            line = HeatInput(_stable_id("heat",unit_id,row), InputValue(amount,"t",source_reference=f"B.9!C{row}") if amount is not None else None,
                             unit="t",source_boundary=boundary,fuel_emissions_accounted=accounted)
        else:
            kind = text("B","蒸汽类别",True)
            method = text("H","焓值方式",True)
            factor_source = text("I","因子来源",True)
            if kind not in STEAM_KIND_LABELS:
                errors.append(ImportMessage("EXB01_HEAT_KIND_UNSUPPORTED","当前正式模型只支持饱和蒸汽或过热蒸汽。",f"B.9!B{row}","热力类别"))
                continue
            if method not in {"已知焓","自动物性"} or factor_source not in {"缺省值","实测值"}:
                errors.append(ImportMessage("EXB01_HEAT_SELECTION_INVALID","请明确选择蒸汽类别、焓值方式及因子来源。",f"B.9!H{row}","热力输入方式"))
                continue
            known = method == "已知焓"
            if known:
                enthalpy = number("F","已知焓值",True)
                pressure = temperature = None
                for col in "DE":reader.observe_unused(workbook,"B.9",f"{col}{row}",warnings,field_label="辅助蒸汽状态",reason="已知焓独立，不消费自动状态或旧表。")
            else:
                pressure = number("D","蒸汽压力（绝压）",True)
                temperature = number("E","过热蒸汽温度",True) if kind == "过热蒸汽" else None
                if kind == "饱和蒸汽":
                    reader.observe_unused(workbook,"B.9",f"E{row}",warnings,field_label="未采用的辅助温度",reason="干饱和自动焓按绝压与Q=1，不消费额外温度定义。")
                enthalpy = None
                reader.observe_unused(workbook,"B.9",f"F{row}",warnings,field_label="未选已知焓",reason="自动路径不借用手填焓值回退。")
            source_note = text("L","来源说明")
            if factor_source == "实测值":
                factor_value = number("G","实测热力因子",True)
                factor = _user_parameter(factor_value,"heat_emission_factor_measured","tCO2/GJ",source_note or f"B.9!G{row}",
                    ParameterSourceKind.MEASURED) if factor_value is not None else None
                mode = HeatFactorMode.MEASURED
                if factor is not None and not source_note:_warn_missing_source(warnings,f"B.9!G{row}","热力排放因子")
            else:
                reader.observe_unused(workbook,"B.9",f"G{row}",warnings,field_label="未采用的因子草稿",reason="明确选择缺省值，只由同次Resolver核验真实来源并取值，不按G列数值猜来源。")
                factor, mode = None, HeatFactorMode.STANDARD_DEFAULT
            line = HeatInput(_stable_id("heat",unit_id,row),InputValue(amount,"t",source_reference=f"B.9!C{row}") if amount is not None else None,
                enthalpy=InputValue(enthalpy,"kJ/kg",source_reference=f"B.9!F{row}") if enthalpy is not None else None,
                factor=factor,unit="t",steam_kind=SteamKind(STEAM_KIND_LABELS[kind]),
                pressure_mpa=pressure,temperature_c=temperature,manual_enthalpy=known,
                factor_mode=mode,factor_source_note=source_note,source_boundary=boundary,fuel_emissions_accounted=accounted)
        if direction == "购入":
            purchased.append(line);involved.add(SOURCE_PURCHASED_HEAT)
        else:
            exported.append(line);involved.add(SOURCE_EXPORTED_HEAT)


@lru_cache(maxsize=1)
def _legacy_heat_seeds(content: bytes):
    return MappingProxyType(read_worksheet_numeric_lexemes(content))


def parse_heat(workbook, context, reader, errors, warnings, purchased, exported, involved, unit_id, *, resolve_default, template_version="1.0.0"):
    if template_capabilities(template_version).heat_sources:
        return _parse_heat_v28(workbook, context, reader, errors, warnings, purchased, exported, involved, unit_id)
    # v2-v9 share the original B.9 seeds; v10 deliberately has no numerical seed.
    # Compare the protected historical master's lexical cell, never a live factor's value.
    try:
        historical_master = read_registered_template("2.7.0")
    except ValueError as exc:
        raise WorkbookFatalError("历史热力母版校验失败，不能安全识别预置展示值。") from exc
    historical_seeds = _legacy_heat_seeds(historical_master)
    ws = workbook["B.9"]
    stop = next((r for r in range(3, ws.max_row + 1)
                 if _is_appendix_footer_row(ws, r)), ws.max_row + 1)
    for row in range(3, stop):
        if _has_value(ws[f"F{row}"]):
            reader.observe_unused(workbook, "B.9", f"F{row}", warnings, field_label="蒸汽焓值", reason="焓值为模板只读/自动路径；工作簿内容不作为正式焓值。")
        factor_is_template_seed = (historical_seeds.get(("B.9", f"G{row}")) is not None
                                   and reader.numeric_lexemes.get(("B.9", f"G{row}")) == historical_seeds[("B.9", f"G{row}")])
        active = any(_has_value(ws[f"{col}{row}"]) for col in "BCDE") or (
            _has_value(ws[f"G{row}"]) and not factor_is_template_seed
        )
        if not active:
            continue

        direction = reader.text(workbook, "B.9", f"A{row}", errors, required=True, field_label="热力方向")
        kind_label = reader.text(workbook, "B.9", f"B{row}", errors, required=True, field_label="热力类别")
        if direction not in {"购入", "输出"}:
            if direction is not None:
                errors.append(ImportMessage("EXB01_HEAT_DIRECTION_INVALID", "热力方向只能是“购入”或“输出”。", f"B.9!A{row}", "热力方向"))
            for col, label in (("C", "动力总量"), ("D", "蒸汽压力"), ("E", "蒸汽温度"), ("G", "热力排放因子")):
                reader.observe_unused(workbook, "B.9", f"{col}{row}", warnings, field_label=label)
            continue
        if kind_label not in STEAM_KIND_LABELS:
            if kind_label is not None:
                errors.append(ImportMessage("EXB01_HEAT_KIND_UNSUPPORTED", "当前正式模型只支持饱和蒸汽或过热蒸汽；热水及其他热力需要另行核验口径。", f"B.9!B{row}", "热力类别"))
            for col, label in (("C", "动力总量"), ("D", "蒸汽压力"), ("E", "蒸汽温度"), ("G", "热力排放因子")):
                reader.observe_unused(workbook, "B.9", f"{col}{row}", warnings, field_label=label)
            continue

        amount = reader.number(workbook, "B.9", f"C{row}", errors, required=True, field_label="动力总量")
        pressure = reader.number(workbook, "B.9", f"D{row}", errors, required=True, field_label="蒸汽压力")
        if kind_label == "饱和蒸汽":
            reader.observe_unused(workbook, "B.9", f"E{row}", warnings, field_label="蒸汽温度", reason="饱和蒸汽自动焓值路径不采用温度；原始内容仅保留为证据。")
            temperature = None
            steam_kind = SteamKind.SATURATED
        else:
            temperature = reader.number(workbook, "B.9", f"E{row}", errors, required=True, field_label="蒸汽温度")
            steam_kind = SteamKind.SUPERHEATED
        if factor_is_template_seed:
            reader.observe_unused(workbook, "B.9", f"G{row}", warnings, field_label="热力排放因子", reason="模板预置展示值不是来源凭证；正式缺省因子由 Resolver 按核算期间和方向核验。")
            factor_value = None
        else:
            factor_value = reader.number(workbook, "B.9", f"G{row}", errors, field_label="热力排放因子")
        if amount is None:
            continue

        direction_token = "purchased_heat" if direction == "购入" else "exported_heat"
        default = resolve_default("heat_emission_factor_default", context.period, direction=direction_token)
        source_confirmed = f"B.9!G{row}" in context.factor_source_overrides
        if factor_value is not None and not source_confirmed and default is not None and factor_value == _factor_value(default):
            # Keep the line on the Calculator's Resolver path so it can bind
            # the factor for this exact heat direction.
            factor = None
            factor_mode = HeatFactorMode.STANDARD_DEFAULT
        elif factor_value is not None:
            if not source_confirmed:
                errors.append(ImportMessage(
                    "EXB01_HEAT_SOURCE_RECONFIRM",
                    "旧表没有热力因子来源选项。只有供热单位实测值才能在此明确确认后采用。",
                    f"B.9!G{row}", "热力排放因子",
                ))
                continue
            factor = _user_parameter(
                factor_value, "heat_emission_factor_measured", "tCO2/GJ", f"B.9!G{row}",
                ParameterSourceKind.MEASURED, selection_reason="填报人已确认采用供热单位实测热力因子。",
            )
            factor_mode = HeatFactorMode.MEASURED
        else:
            factor = None
            factor_mode = HeatFactorMode.STANDARD_DEFAULT

        heat = HeatInput(
            line_id=_stable_id("heat", unit_id, row),
            amount=InputValue(amount, "t", source_reference=f"B.9!C{row}"),
            enthalpy=None, factor=factor, unit="t", steam_kind=steam_kind,
            pressure_mpa=pressure, temperature_c=temperature, manual_enthalpy=False,
            factor_mode=factor_mode,
        )
        if direction == "购入":
            purchased.append(heat)
            involved.add(SOURCE_PURCHASED_HEAT)
        else:
            exported.append(heat)
            involved.add(SOURCE_EXPORTED_HEAT)
