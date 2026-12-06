"""Immutable, presentation-independent report structure built from saved records."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
import re
from typing import Any, Mapping, Sequence

from packages.core.decimal_policy import DecimalPolicy
from packages.core.models import AccountingRecord
from packages.standards.carbon_material import (
    SOURCE_BAKING,
    SOURCE_CALCINATION,
    SOURCE_EXPORTED_ELECTRICITY,
    SOURCE_EXPORTED_HEAT,
    SOURCE_FGD,
    SOURCE_FUME,
    SOURCE_FUEL,
    SOURCE_GRAPHITIZATION,
    SOURCE_PURCHASED_ELECTRICITY,
    SOURCE_PURCHASED_HEAT,
)

from .supplementary import export_evidence_sections, supplementary_defaults
from .types import REPORT_SCHEMA_VERSION,ReportCell,ReportRow,ReportTable,ReportSection,ReportModel


_SOURCE_NAMES = {
    "STANDARD_DEFAULT": "标准缺省值",
    "STANDARD_SPECIFIED": "标准规定值",
    "STANDARD_REQUIRED": "标准规定值",
    "OFFICIAL_PUBLISHED": "官方发布值",
    "ENTERPRISE_MEASURED": "企业实测值",
    "MEASURED": "实测值",
    "MANUAL_OVERRIDE": "用户手动填写",
    "USER_SELECTED_LIBRARY_VALUE": "从标准参数库选择",
    "SYSTEM_RECOMMENDED": "软件按标准推荐",
    "INTERPOLATED": "标准表内插值",
    "DERIVED": "依据输入数据计算",
    "CALCULATED": "计算值",
    "USER_DEFINED": "用户提供值",
    "USER_PROVIDED": "用户提供值",
    "CHEMICAL_CALCULATION": "化学计算",
    "METER": "计量器具",
    "PRODUCTION_LEDGER": "生产台账",
    "ENERGY_BILL": "能源账单",
    "TEST_REPORT": "检测报告",
    "STATEMENT": "结算单",
    "MANUAL": "手工录入",
    "OTHER": "其他来源",
}

_FUEL_NAMES = {
    "ANTHRACITE": "无烟煤", "BITUMINOUS_COAL": "烟煤", "LIGNITE": "褐煤",
    "CLEANED_COAL": "洗精煤", "OTHER_CLEANED_COAL": "其他洗煤", "BRIQUETTE": "型煤",
    "OTHER_COAL_PRODUCTS": "其他煤制品", "COKE": "焦炭", "PETROLEUM_COKE": "石油焦",
    "CRUDE_OIL": "原油", "FUEL_OIL": "燃料油", "GASOLINE": "汽油", "DIESEL": "柴油",
    "KEROSENE": "一般煤油", "LIQUEFIED_NATURAL_GAS": "液化天然气", "LIQUEFIED_PETROLEUM_GAS": "液化石油气",
    "NAPHTHA": "石脑油", "TAR": "焦油", "CRUDE_BENZENE": "粗苯", "NATURAL_GAS": "天然气",
    "BLAST_FURNACE_GAS": "高炉煤气", "CONVERTER_GAS": "转炉煤气", "COKE_OVEN_GAS": "焦炉煤气",
    "REFINERY_DRY_GAS": "炼厂干气", "OTHER_GAS": "其他煤气", "OTHER_PETROLEUM_PRODUCTS": "其他石油制品", "COAL": "具体煤种",
    "OTHER": "其他燃料",
}

_BUSINESS_SOURCE_NAMES = {
    SOURCE_FUEL: "化石燃料燃烧", SOURCE_CALCINATION: "原料煅烧", SOURCE_BAKING: "焙烧/炭化",
    SOURCE_GRAPHITIZATION: "石墨化", SOURCE_FUME: "烟气焚烧", SOURCE_FGD: "烟气脱硫",
    SOURCE_PURCHASED_ELECTRICITY: "购入电力", SOURCE_EXPORTED_ELECTRICITY: "输出电力",
    SOURCE_PURCHASED_HEAT: "购入热力", SOURCE_EXPORTED_HEAT: "输出热力",
}


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _entries(raw: object, key: str, legacy: str | None = None) -> tuple[Mapping[str, Any], ...]:
    data = _mapping(raw)
    value = data.get(key)
    if not isinstance(value, (list, tuple)) and legacy:
        item = data.get(legacy)
        value = (item,) if isinstance(item, Mapping) else ()
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(item for item in value if isinstance(item, Mapping))


def _text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, Mapping):
        return _text(value.get("value"))
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, bool):
        return "是" if value else "否"
    return str(value)


def _display_amount(value: object) -> str:
    """Round a frozen result for presentation without changing its saved Decimal."""

    if value in (None, ""):
        return ""
    try:
        return DecimalPolicy().format_for_display(value if isinstance(value, Decimal) else str(value))
    except (InvalidOperation, ValueError):
        return _text(value)


def _enum(value: object, names: Mapping[str, str]) -> str:
    text = _text(value)
    if text in names:
        return names[text]
    if re.fullmatch(r"[A-Z][A-Z0-9_]*", text):
        return "其他"
    return text


def _source_label(value: object) -> str:
    text = _text(value)
    return {"user-input": "用户录入", "gbt_32151_34_2024": "GB/T 32151.34—2024"}.get(text, text)


def _snapshot_audit_detail(snapshot: Mapping[str, Any] | None) -> str | None:
    """Keep frozen provenance on the report cell; renderers choose a short label."""
    if not snapshot:
        return None
    pieces = ["选择方式："+_enum(snapshot.get("selection_method"),_SOURCE_NAMES)]
    if snapshot.get("source_type"):
        pieces.append("来源类型："+_enum(snapshot.get("source_type"),_SOURCE_NAMES))
    labels={"source_location":"来源定位","source_version":"来源版本","factor_year":"因子年度"}
    for field,label in labels.items():
        value=snapshot.get(field)
        if value not in (None,""):
            pieces.append(label+"："+_source_label(value))
    return "；".join(pieces)


def _parameter_cell(raw_value: object, snapshots: Mapping[str, Mapping[str, Any]], detail_id: str) -> ReportCell:
    snapshot = snapshots.get(detail_id)
    if snapshot is not None:
        return ReportCell(
            _text(snapshot.get("value_used")),
            _text(snapshot.get("unit_used")) or None,
            source_detail=_snapshot_audit_detail(snapshot),
        )
    parameter = _mapping(raw_value)
    source_kind = _enum(parameter.get("source_kind"), _SOURCE_NAMES)
    source_parts = [source_kind, _text(parameter.get("source_location")), _source_label(parameter.get("source_version"))]
    return ReportCell(
        _text(parameter.get("value")),
        _text(parameter.get("unit")) or None,
        source_detail="；".join(item for item in source_parts if item) or None,
    )


def _trace_steps(trace: object) -> tuple[Mapping[str, Any], ...]:
    values = _mapping(trace).get("formula_steps", ())
    return tuple(item for item in values if isinstance(item, Mapping)) if isinstance(values, (tuple, list)) else ()


def _step_for_instance(trace: object, source_id: str, instance_id: object) -> Mapping[str, Any] | None:
    target = _text(instance_id)
    return next((step for step in _trace_steps(trace) if step.get("emission_source_id") == source_id and _text(step.get("process_instance_id")) == target), None)


def _step_result(step: Mapping[str, Any] | None) -> str:
    return _display_amount(step.get("intermediate_result")) if step else ""


def _table(table_id: str, title: str, columns: Sequence[str], values: Sequence[Sequence[ReportCell | str]], *, landscape: bool = False) -> ReportTable:
    unit_names = {
        "ten_thousand_Nm3": "10⁴ Nm³", "tCO2": "tCO₂", "tCO2/GJ": "tCO₂/GJ", "tCO2/t": "tCO₂/t",
        "tC/10^4Nm3": "tC/10⁴ Nm³", "tC/t": "tC/t", "tCO2/MWh": "tCO₂/MWh",
        "GJ/GJ": "GJ/GJ", "Nm3/h": "Nm³/h", "mg/Nm3": "mg/Nm³", "C": "℃", "ratio": "比例值",
    }

    def cell(value: ReportCell | str) -> ReportCell:
        result = value if isinstance(value, ReportCell) else ReportCell(str(value))
        unit = unit_names.get(result.unit, result.unit) if result.unit else None
        return ReportCell(result.value, unit, result.source, result.source_detail)

    rows = tuple(ReportRow(tuple(cell(value) for value in row)) for row in values)
    return ReportTable(table_id, title, tuple(columns), rows, landscape)


def _activity_source(value: object) -> str | None:
    activity = _mapping(value)
    parts = [
        _enum(activity.get("source_type"), _SOURCE_NAMES),
        _text(activity.get("source_reference")),
    ]
    return "；".join(part for part in parts if part) or None


def frozen_totals(record: AccountingRecord, trace: object) -> dict[str, str]:
    """Display the recorded ES/EI/ET; never derive a missing historical total."""
    aggregate = _mapping(_mapping(trace).get("aggregations"))
    lines = {line.line_id: line.amount for line in record.calculation_result.lines}
    result = {}
    for key, identifier in (("ES", "CAR-FLD-DIRECT-RESULT"), ("EI", "CAR-FLD-INDIRECT-RESULT"), ("ET", "CAR-FLD-TOTAL-RESULT")):
        value = aggregate.get(key)
        if value is None:
            value = lines.get(identifier)
        if value is None and key == "ET":
            value = record.calculation_result.total_amount
        result[key] = _display_amount(value)
    return result


def _snapshot_mapping(item) -> dict[str, Any]:
    return {
        "value_used": item.value_used, "unit_used": item.unit_used,
        "selection_method": item.selection_method.value, "source_location": item.source_location,
        "source_version": item.source_version, "source_id": item.source_id,
        "factor_year": item.factor_year,
    }


def parameter_name(detail_id, parameter_id):
    """Translate identities carried by the selected carbon record."""
    detail = detail_id or ""
    if parameter_id == "heat_emission_factor_default" or detail.startswith("CAR-FLD-HEAT-") and detail.endswith("-EF3"):
        return "热力排放因子"
    if parameter_id.startswith("electricity_emission_factor_") or detail.startswith("CAR-FLD-POWER-EXPORTED-EF."):
        return "电力排放因子"
    names = {"LHV": "低位发热量", "CARBON": "燃料含碳量", "FOX": "碳氧化率", "FCH": "单位热值含碳量",
             "I": "碳酸盐含量", "TR": "碳酸盐转化率", "EF1": "碳酸盐排放因子", "EF3": "热力排放因子",
             "K1": "煅烧挥发分折算系数", "K2": "焙烧挥发分折算系数", "K3": "石墨化挥发分折算系数"}
    return names.get(detail.rsplit("-", 1)[-1].upper(), "核算参数") if detail.startswith("CAR-FLD-") else "核算参数"


def saved_parameter_value(item):
    unit = item.unit_used.replace("CO2", "CO₂").replace("ten_thousand_Nm3", "10⁴ Nm³").replace("10^4Nm3", "10⁴ Nm³")
    if unit == "ratio":
        sign, digits, exponent = Decimal(item.value_used).as_tuple()
        percent = Decimal((sign, digits, exponent + 2))
        return f"{percent:f}%（比例 {item.value_used}）"
    return f"{item.value_used} {unit}"


def frozen_parameter_notice(problem, record):
    """Read the actual adoption and its source exclusively from this record."""
    explanations = {
        "GEN-PAR-MEASURED-FALLBACK": "实测优先，核算时未提供合格实测值。",
        "CAR-VAL-FACTOR-SOURCE": "当时按录入值计算，来源或版本信息不完整。",
        "GEN-VAL-CUSTOM-FACTOR": "核算时采用用户自定义值。",
    }
    explanation = explanations.get(problem.code)
    if explanation is None:
        return None
    key = problem.field_id
    entries = tuple(enumerate(record.parameter_snapshots, 1))
    # Resolver warnings identify a parameter; entered-value warnings identify a detail.
    fields = ("parameter_id", "detail_id") if problem.code == "GEN-PAR-MEASURED-FALLBACK" else ("detail_id", "parameter_id")
    matches = []
    for field in fields:
        matches = [(n, s) for n, s in entries if key and getattr(s, field) == key]
        if matches:
            break
    if not matches:
        name = parameter_name(key, key or "")
        return f"{name}：{explanation}此记录未保存可与提醒对应的采用值、单位和出处。", ()
    if len(matches) > 1:
        explanation += "该提醒对应多个参数条目，记录未指明其中哪一条触发提醒。"
    lines = []
    for index, item in matches:
        name = parameter_name(item.detail_id, item.parameter_id)
        source = item.source_location or (item.national_factor.source_url if item.national_factor else None)
        location = f"记录出处：{source}" if source else "该条目的出处未记录"
        lines.append(f"{name}采用 {saved_parameter_value(item)}；{location}（参数依据第 {index} 项）。")
    return "\n".join((*lines, explanation)), tuple(index for index, _ in matches)


def _parameter_sources(record):
    rows = []
    seen = set()
    for item in record.parameter_snapshots:
        name = parameter_name(item.detail_id, item.parameter_id)
        location = item.source_location or "来源定位未记录"
        if item.national_factor and item.national_factor.source_url:
            location += "\n" + item.national_factor.source_url
        years = []
        if item.source_version:
            years.append("版本 " + _source_label(item.source_version))
        if item.factor_year:
            if str(item.factor_year) == item.source_version:
                years = [f"版本与因子年度 {item.factor_year}"]
            else:
                years.append(f"因子年度 {item.factor_year}")
        row = (name, saved_parameter_value(item), location, "；".join(years) or "—")
        key = (item.parameter_id, row)
        if key not in seen:
            rows.append(row)
            seen.add(key)
    return rows


def _report_warning(problem,record):
    message=str(problem.message)
    identifier=problem.field_id
    if identifier:
        suffix=identifier.rsplit("-",1)[-1]
        label={"CARBON":"燃料含碳量","FOX":"碳氧化率","FCH":"单位热值含碳量","I":"碳酸盐含量","TR":"碳酸盐转化率","EF3":"热力排放因子"}.get(suffix,"相关参数")
        snapshot=next((item for item in record.parameter_snapshots if item.detail_id==identifier),None)
        if snapshot is not None and snapshot.source_location and snapshot.source_location.startswith("B."):
            label+="（"+snapshot.source_location+"）"
        message=message.replace(identifier,label)
    return re.sub(r"\b(?:CAR|GEN|STD)-[A-Za-z0-9_.-]+\b","相关输入项",message)


def _build_carbon_material_report_model(
    record: AccountingRecord,
    raw_input_snapshot: object,
    trace_snapshot: object,
    provenance_snapshot: object,
    reporting_snapshot: object,
    report_qualification: object,
    *,
    supplementary_info: Mapping[str, object] | None = None,
    snapshot_schema_version: int = 1,
    today: date | None = None,
    carbon_cover: bool = False,
    current_presentation: bool = False,
) -> ReportModel:
    """Build a report solely from the selected immutable record and its snapshots."""

    reporting = _mapping(reporting_snapshot)
    supplementary = supplementary_defaults(record, reporting, (today or date.today()).isoformat())
    supplementary.update(supplementary_info or {})
    raw = _mapping(raw_input_snapshot)
    trace = _mapping(trace_snapshot)
    parameter_snapshots: dict[str, Mapping[str, Any]] = {}
    for item in record.parameter_snapshots:
        if item.detail_id:
            parameter_snapshots[item.detail_id] = {**_snapshot_mapping(item),"source_type":_mapping(trace.get("parameter_source_types")).get(item.detail_id+"|"+item.unit_used)}
    period = record.input_snapshot.period
    period_text = f"{period.start.isoformat()} 至 {period.end.isoformat()}"
    def chosen(key):
        return _text(supplementary[key])

    enterprise_name = chosen("enterprise_name")
    prepared_on = chosen("prepared_on")
    # Historical reproduction without export edits retains its approved layout.
    reviewed_export = current_presentation or carbon_cover or supplementary_info is not None
    boundary = chosen("boundary_description") or ("—" if reviewed_export else "按本次核算记录保存的边界确认")
    basic_rows = (
        ("报告主体", enterprise_name),
        ("企业名称", enterprise_name),
        ("统一社会信用代码", chosen("social_credit_code")),
        ("地址", chosen("address")),
        ("企业性质", chosen("organization_nature")),
        ("所属行业", chosen("industry")),
        ("法定代表人", chosen("legal_representative")),
        ("联系人", chosen("contact_person")),
        ("编制人", chosen("preparer_name")),
        ("联系电话", chosen("phone")),
        ("核算期间", period_text),
        ("核算边界", boundary),
        ("主要产品及工艺", chosen("products_and_process")),
        ("排放源识别说明", chosen("emission_source_identification")),
        ("核算依据", "GB/T 32151.34—2024"),
        ("编制日期", prepared_on),
        ("其他说明", chosen("supplementary_note")),
    )

    from .appendix_b import build_appendix_b_sections, APPROVED_TEMPLATE_SHA256, LAYOUT_ID

    sections: list[ReportSection] = [
        ReportSection("basic", "企业及核算基本情况", (_table("basic-info", "报告基本信息", ("项目", "内容"), basic_rows),)),
        *build_appendix_b_sections(record, raw, trace, parameter_snapshots, enterprise_name=enterprise_name, reviewed=reviewed_export),
    ]

    from .software_supplement import software_supplement_display, frozen_software_supplement
    supplement_display = software_supplement_display(trace)
    if supplement_display is not None:
        supplement_rows, supplement_notes = supplement_display
        sections.insert(2, ReportSection('software-supplement', '外部CO₂软件补充（非标准表）',
            (_table('software-supplement', '外部量与软件补充合计', ('项目','冻结值／状态'), supplement_rows),), supplement_notes))

    evidence_rows: list[Sequence[ReportCell | str]] = []
    for evidence_type, collection in (("活动数据", "activity_evidence"), ("实测因子", "measured_factor_evidence")):
        for item in _entries(reporting, collection):
            source_names = "、".join(
                _BUSINESS_SOURCE_NAMES[source_id]
                for source_id in item.get("source_ids", ())
                if source_id in _BUSINESS_SOURCE_NAMES
            )
            applies_to = _text(item.get("applies_to"))
            if applies_to.startswith(("CAR-", "EVID-")):
                applies_to = ""
            details = (
                ("监测位置", "monitoring_location"), ("监测方法", "monitoring_method"),
                ("仪器", "instrument"), ("准确度", "accuracy"),
                ("记录频次", "recording_frequency"), ("采集时间", "acquisition_time"),
                ("采样方法", "sampling_method"), ("采样频次", "sampling_frequency"),
                ("检测方法", "testing_method"), ("检测频次", "testing_frequency"),
                ("引用标准", "referenced_standard"),
            )
            detail_text = "；".join(f"{label}：{_source_label(item[key]) if key == 'referenced_standard' else _text(item[key])}" for label, key in details if item.get(key) not in (None, ""))
            evidence_rows.append((
                ReportCell(evidence_type), ReportCell("；".join(value for value in (source_names, applies_to) if value)),
                ReportCell(_text(item.get("source_reference"))), ReportCell(detail_text),
                ReportCell(_text(item.get("note") or item.get("reason"))),
            ))
    if evidence_rows:
        sections.append(ReportSection("evidence", "数据来源及支撑信息", (_table(
            "evidence-register", "记录内保存的数据来源信息", ("信息类型", "适用业务", "来源/编号", "方法与质量信息", "说明"), evidence_rows, landscape=True,
        ),), ("本节内容来自该核算记录保存的报告信息快照。",)))

    green_usage = _text(reporting.get("purchased_green_usage")).strip()
    green_mwh = _display_amount(reporting.get("purchased_green_mwh"))
    green_rows = tuple((label, value, unit) for label, value, unit in (
        ("使用情况", green_usage, ""), ("本期外购绿电使用量", green_mwh, "MWh"),
    ) if value != "")
    if green_rows:
        sections.append(ReportSection("purchased-green-power", "外购绿色电力使用情况",
                                      (_table("purchased-green-power", "第 7.6 节报告信息",
                                              ("项目", "内容或数值", "单位"), green_rows),)))

    qualification = _mapping(report_qualification)
    notices: list[str] = []
    notice_parameter_positions = []
    for problem in (*record.problems, *record.calculation_result.problems):
        if (reviewed_export and qualification.get("eligible") and problem.code == "CAR-VAL-STANDARD-IMPLEMENTATION-PERIOD"
                and dict(problem.details).get("period_relation") == "CROSSES"):
            continue
        if getattr(getattr(problem, "level", None), "value", "") == "WARNING" and getattr(problem, "message", ""):
            notice = frozen_parameter_notice(problem, record) if current_presentation else None
            message, positions = notice or (_report_warning(problem, record), ())
            if message not in notices:
                if notice:
                    notice_parameter_positions.append((len(notices), positions))
                notices.append(message)
    if snapshot_schema_version == 0 or not raw:
        notices.append("本历史记录生成时未保存完整业务输入快照；本报告仅列出该记录已冻结的核算结果和可取得的信息。")
    if qualification and not qualification.get("eligible", True):
        notices.append(_text(qualification.get("message")) or "该核算期间不满足年度报告资格要求。")
    if _mapping(provenance_snapshot) == {}:
        notices.append("历史来源快照不完整；报告未使用当前参数库补齐历史值。")
    # Input identity belongs to this Record, never to the current template registry.
    # workbook.sha256 is the filled workbook hash, not an approved master hash.
    ingress = _mapping(raw.get("ingress_provenance"))
    workbook_evidence = _mapping(ingress.get("workbook"))
    excel_ingress = ingress.get("source") in {"EXCEL_APPENDIX_B", "EXCEL_R2"}
    input_template_version = str(workbook_evidence.get("template_version") or "") if excel_ingress else ""
    input_template_sha256 = str(workbook_evidence.get("template_master_sha256") or "") if excel_ingress else ""
    cover_fields = ()
    if carbon_cover and qualification.get("eligible"):
        cover_fields = (("报告主体（盖章）", enterprise_name), ("报告年度", str(period.start.year)), ("编制日期", prepared_on))
        sections.extend((
            ReportSection("activity-source-notes", "活动数据及来源说明", (), (
                "参见表 B.2 至 B.9 及本报告所列来源信息。监测计划和未随核算记录保存的原始凭证由编制人补充。",
                "附表中的“未涉及”表示本次记录已明确排除该排放源。未记录的排放源状态需要查验原始填报资料。",
            )),
            ReportSection("factor-source-notes", "排放因子数据及来源说明", (), (
                "参见附表所列取值及来源。取样、检测方法及未随核算记录保存的支撑说明由编制人补充。",
            )),
        ))
        total = f"{frozen_totals(record, trace)['ET']} tCO₂"
        sections.append(ReportSection("conclusion", "核算结论", (), (
            f"本次核算记录的排放总量为 {total}。报告期间、分项及未覆盖的监测时段以本报告的核算信息为准。",
        )))
        sections.append(ReportSection("signature", "报告签署（由报告主体确认）", (), (
            "本企业承诺对本报告的真实性负责。",
            "编制人签字 ________________　审核人签字 ________________",
            "批准人签字 ________________",
            "法定代表人或授权代表签字 ________________",
            "日期 ______ 年 ____ 月 ____ 日",
        )))
    sections.extend(export_evidence_sections(supplementary))
    if reviewed_export:
        sources = _parameter_sources(record)
        if sources:
            sections.append(ReportSection("parameter-sources", "数据来源清单", (
                _table("parameter-sources", "核算采用的参数及出处", ("参数", "采用值", "来源定位", "来源版本及年度"), sources),
            )))
    return ReportModel(
        schema_version=REPORT_SCHEMA_VERSION if frozen_software_supplement(trace) is not None else "3.0.0",
        record_id=record.record_id,
        standard_name="GB/T 32151.34—2024 炭素材料生产企业温室气体排放核算报告",
        standard_version=record.standard_version or "未记录",
        period_text=period_text,
        prepared_on=prepared_on,
        basic_information=basic_rows,
        sections=tuple(sections),
        notices=tuple(notices),
        supplementary_note=_text((supplementary_info or {}).get("supplementary_note")) or None,
        template_sha256=APPROVED_TEMPLATE_SHA256,
        input_template_sha256=input_template_sha256,
        input_template_version=input_template_version,
        layout_id=LAYOUT_ID,
        cover_fields=cover_fields,
        include_contents=bool(cover_fields),
        notice_parameter_positions=tuple(notice_parameter_positions),
    )


