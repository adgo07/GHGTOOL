"""Carbon-material record layout and industry-specific historical input labels."""
from __future__ import annotations

from typing import Any

from .record_experience import (
    REPORT_FIELD_LABELS,
    build_activity_evidence_view,
    build_calculation_basis_view,
    build_frozen_activity_view,
    annual_report_qualification,
    build_parameter_view,
    build_quality_view,
    business_choice_label,
    business_source_text,
    evidence_names_for,
)
from .record_presentation import SnapshotState


_SNAPSHOT_LABELS = {
    "input_id": "输入编号",
    "enterprise_id": "企业编号",
    "enterprise_name": "企业名称",
    "period": "核算期间",
    "accounting_period": "核算期间",
    "period_type": "期间类型",
    "start": "开始日期",
    "end": "结束日期",
    "boundary_confirmed": "核算边界确认",
    "boundary_component_ids": "边界范围",
    "source_states": "排放源状态",
    "emission_sources": "排放源状态",
    "source_judgment": "排放源判断",
    "status": "状态",
    "fuel_inputs": "燃料活动数据",
    "calcination": "煅烧活动数据",
    "baking": "焙烧/炭化活动数据",
    "graphitization": "石墨化活动数据",
    "fume_incineration": "烟气焚烧治理活动数据",
    "fgd": "烟气脱硫净化活动数据",
    "electricity_details": "电力明细",
    "exported_electricity": "输出电力",
    "purchased_heat": "外购热力",
    "exported_heat": "输出热力",
    "other_activity_present": "其他行业活动",
    "transport_present": "上下游运输",
    "fuel_id": "燃料编号",
    "path": "燃料路径",
    "activity": "活动量",
    "activity_amount": "活动量",
    "carbon_content": "含碳量",
    "oxidation_rate": "氧化率",
    "lower_heating_value": "低位发热量",
    "electricity_detail_id": "关联电力明细",
    "detail_id": "明细编号",
    "electricity_amount": "用电量",
    "amount": "数量",
    "electricity_unit": "用电量单位",
    "unit": "单位",
    "activities": "已保存的活动数据",
    "activity_id": "活动编号",
    "included": "参与核算",
    "fuel_type": "燃料种类",
    "acquisition_mode": "取得方式",
    "attribute": "电力属性",
    "proof_type": "证明类型",
    "proof_status": "证明状态",
    "proof": "证明材料",
    "proof_reference": "证明编号/定位",
    "evidence": "证明材料",
    "evidence_reference": "证明编号/定位",
    "mass_basis": "质量基准",
    "composition_basis": "成分基准",
    "normalized_basis": "折算基准",
    "component_kind": "成分性质",
    "fixed_carbon_component_kind": "固定碳成分性质",
    "volatile_matter_component_kind": "挥发分成分性质",
    "moisture_evidence": "水分修正证明",
    "conversion_evidence": "换算证明",
    "carbon_output_included_in_input": "碳产品是否计入投入",
    "furnace_loss_included": "炉损是否计入",
    "value": "数值",
    "source_type": "数据来源类型",
    "source_level": "数据来源级别",
    "source_reference": "数据来源说明",
    "parameter_id": "参数编号",
    "source_kind": "参数来源类型",
    "source_id": "来源编号",
    "source_version": "来源版本",
    "source_location": "来源定位",
    "selection_reason": "选择理由",
    "factor_id": "因子编号",
    "factor_year": "因子年份",
    "line_id": "明细编号",
    "enthalpy": "焓值",
    "steam_kind": "蒸汽类型",
    "pressure_mpa": "压力",
    "temperature_c": "温度",
    "components": "碳酸盐组分",
    "cal": "碳酸盐用量",
    "i": "碳酸盐含量",
    "ef1": "排放因子",
    "tr": "转化率",
    "reporting_data": "报告信息与数据来源",
    "organization_nature": "单位性质",
    "industry": "所属行业",
    "social_credit_code": "统一社会信用代码",
    "legal_representative": "法定代表人",
    "preparer_name": "填报负责人",
    "preparer_contact": "负责人联系方式",
    "boundary_description": "核算边界说明",
    "products_and_process": "主要产品/工艺流程",
    "emission_source_identification": "排放源识别说明",
    "other_report_information": "其他报告说明",
    "purchased_green_usage": "外购绿电使用情况",
    "purchased_green_mwh": "外购绿电使用量（MWh）",
    "activity_evidence": "活动数据来源证据",
    "measured_factor_evidence": "实测因子证据",
    "applies_to": "适用范围",
    "monitoring_location": "监测地点",
    "monitoring_method": "获取/监测方法",
    "instrument": "仪器/计量设备",
    "accuracy": "设备精度",
    "recording_frequency": "记录频次",
    "acquisition_time": "数据取得时间",
    "sampling_method": "取样方法",
    "sampling_frequency": "取样频次",
    "testing_method": "检测方法",
    "testing_frequency": "检测频次",
    "referenced_standard": "依据标准",
    "reason": "采用理由/说明",
}

_SNAPSHOT_VALUE_LABELS = {
    "ANNUAL": "年度",
    "MONTHLY": "月度",
    "PRIMARY": "原始数据",
    "SECONDARY": "次级数据",
    "PROXY": "替代数据",
    "MANUAL": "手工录入",
    "METER": "计量数据",
    "INVOLVED": "涉及",
    "NOT_INVOLVED": "不涉及",
    "UNCONFIRMED": "未确认",
    "PURCHASED": "外购",
    "SELF_CONSUMED": "自发自用",
    "ORDINARY": "常规电力",
    "NONFOSSIL": "非化石能源电力",
    "FOSSIL": "化石能源电力",
    "NONE": "无证明",
    "CONTRACT_AND_SETTLEMENT": "合同及结算凭证",
    "GEC": "绿证",
    "MONTHLY_ORIGINAL_RECORD": "月度原始记录",
    "NOT_PROVIDED": "未提供",
    "VALID": "有效",
    "INVALID": "无效",
    "RECEIVED": "收到基",
    "DRY": "干基",
    "OTHER_DOCUMENTED": "其他有证明基准",
    "UNKNOWN": "未确认",
    "FIXED_CARBON": "固定碳",
    "VOLATILE_MATTER": "挥发分",
    "TOTAL_CARBON": "总碳",
    "SATURATED": "饱和蒸汽",
    "SUPERHEATED": "过热蒸汽",
    "STANDARD_DEFAULT": "标准缺省值",
    "STANDARD_SPECIFIED": "标准规定值",
    "MEASURED": "实测值",
    "CALCULATED": "计算值",
    "OFFICIAL_PUBLISHED": "官方发布值",
    "USER_DEFINED": "用户指定值",
    "PROJECT_SPECIFIED": "项目指定值",
}

# These formatters are used only by the historical record presentation.
_SNAPSHOT_LABELS.update(REPORT_FIELD_LABELS)
_SNAPSHOT_LABELS.update({
    "calcinations": "原料煅烧过程", "bakings": "焙烧/炭化过程",
    "graphitizations": "石墨化过程", "fume_incinerations": "烟气焚烧设施",
    "fgd_units": "烟气脱硫设施", "materials": "物料明细", "name": "物料名称",
    "role": "物料用途", "mass_t": "质量（t）", "fixed_carbon_pct": "固定碳含量（%）",
    "volatile_matter_pct": "挥发分含量（%）",
})
_SNAPSHOT_VALUE_LABELS["ratio"] = "比例（0～1）"

_SNAPSHOT_ACTIVITY_KEYS = (
    "activity_amount",
    "fuel_inputs",
    "calcination",
    "baking",
    "graphitization",
    "fume_incineration",
    "fgd",
    "purchased_heat",
    "exported_heat",
    "exported_electricity",
)
_SNAPSHOT_SOURCE_KEYS = ("source_states", "emission_sources", "source_judgment")
_SNAPSHOT_ELECTRICITY_KEYS = ("electricity_details",)
_SNAPSHOT_PROOF_KEYS = frozenset(
    {"proof", "proof_type", "proof_status", "proof_reference", "evidence", "evidence_reference"}
)
_SNAPSHOT_INTERNAL_EVIDENCE_KEYS = frozenset({
    "evidence_id", "source_ids", "evidence_ref_ids", "input_id", "enterprise_id",
    "instance_id", "detail_id", "line_id", "parameter_id", "factor_id",
    "source_id", "ingress_provenance", "activity_id", "boundary_component_ids",
    "snapshot_id", "record_id", "result_id", "algorithm_version", "schema_version",
})


def _snapshot_label(key: object) -> str:
    key_text = str(key)
    if key_text.endswith("电力明细证明"):
        return key_text
    return _SNAPSHOT_LABELS.get(key_text, "其他已保存输入")


def _snapshot_scalar(value: Any, field_name: str | None = None) -> str:
    if value is None:
        return "未填写"
    if isinstance(value, bool):
        return "是" if value else "否"
    text = str(value)
    free_text_fields = {"name", "enterprise_name", "source_reference", "source_location", "source_version",
                        "selection_reason", "proof", "proof_reference", "evidence", "evidence_reference",
                        "reason", "note", "boundary_description", "products_and_process",
                        "emission_source_identification", "other_report_information"}
    if field_name in free_text_fields:
        return text
    return _SNAPSHOT_VALUE_LABELS.get(text, business_choice_label(text, field_name=field_name))


def _snapshot_measurement(value: dict[str, Any]) -> str:
    amount = _snapshot_scalar(value.get("value"))
    unit = value.get("unit")
    text = f"{amount} {unit}".strip() if unit else amount
    extras = []
    for key in (
        "source_type",
        "source_level",
        "source_reference",
        "source_kind",
        "source_version",
        "source_location",
        "selection_reason",
        "factor_year",
    ):
        if value.get(key) not in (None, "", [], {}):
            extras.append(f"{_snapshot_label(key)}：{_snapshot_scalar(value[key], key)}")
    return "；".join((text, *extras))


def _snapshot_lines(
    value: Any,
    *,
    indent: str = "",
    excluded_keys: frozenset[str] = _SNAPSHOT_INTERNAL_EVIDENCE_KEYS,
) -> list[str]:
    if isinstance(value, dict):
        if "value" in value and "unit" in value:
            return [f"{indent}{_snapshot_measurement(value)}"]
        lines: list[str] = []
        paired_keys: set[str] = set()
        for amount_key, unit_key, label in (
            ("electricity_amount", "electricity_unit", "用电量"),
            ("amount", "unit", "数量"),
        ):
            if value.get(amount_key) not in (None, "", [], {}) and value.get(unit_key) not in (None, "", [], {}):
                lines.append(
                    f"{indent}{label}：{_snapshot_scalar(value[amount_key])} {_snapshot_scalar(value[unit_key])}"
                )
                paired_keys.update((amount_key, unit_key))
        for key, item in value.items():
            if str(key) in excluded_keys or str(key) in paired_keys or item in (None, "", [], {}):
                continue
            label = _snapshot_label(key)
            if isinstance(item, (dict, list)):
                lines.append(f"{indent}{label}：")
                lines.extend(_snapshot_lines(item, indent=indent + "  ", excluded_keys=excluded_keys))
            else:
                lines.append(f"{indent}{label}：{_snapshot_scalar(item, str(key))}")
        return lines or [f"{indent}未记录"]
    if isinstance(value, list):
        lines = []
        for index, item in enumerate(value, 1):
            lines.append(f"{indent}第{index}项：")
            lines.extend(_snapshot_lines(item, indent=indent + "  ", excluded_keys=excluded_keys))
        return lines or [f"{indent}未记录"]
    return [f"{indent}{_snapshot_scalar(value)}"]


def _format_business_snapshot(raw_snapshot: object) -> str:
    """Render the immutable raw snapshot as business-oriented read-only sections."""

    if not isinstance(raw_snapshot, dict):
        return "无法读取历史输入快照。"

    lines: list[str] = []
    activity = {key: raw_snapshot[key] for key in _SNAPSHOT_ACTIVITY_KEYS if key in raw_snapshot}
    sources = {key: raw_snapshot[key] for key in _SNAPSHOT_SOURCE_KEYS if key in raw_snapshot}
    electricity = {key: raw_snapshot[key] for key in _SNAPSHOT_ELECTRICITY_KEYS if key in raw_snapshot}
    proof = {key: raw_snapshot[key] for key in raw_snapshot if key in _SNAPSHOT_PROOF_KEYS}
    for index, detail in enumerate(raw_snapshot.get("electricity_details") or (), 1):
        if isinstance(detail, dict):
            detail_proof = {key: detail[key] for key in detail if key in _SNAPSHOT_PROOF_KEYS}
            if detail_proof:
                proof[f"第{index}条电力明细证明"] = detail_proof

    consumed = set(activity) | set(sources) | set(electricity) | set(proof) | {"reporting_data"}
    other = {key: value for key, value in raw_snapshot.items() if key not in consumed}
    sections = (
        ("活动数据", activity),
        ("排放源", sources),
        ("电力明细", electricity),
        ("证明状态", proof),
        ("其他输入", other),
    )
    for title, section in sections:
        lines.append(f"【{title}】")
        if title == "电力明细":
            lines.extend(_snapshot_lines(section, indent="  ", excluded_keys=_SNAPSHOT_PROOF_KEYS | _SNAPSHOT_INTERNAL_EVIDENCE_KEYS))
        else:
            lines.extend(_snapshot_lines(section, indent="  "))
    return "\n".join(lines)


def _format_reporting_snapshot(reporting_snapshot: object) -> str:
    if not isinstance(reporting_snapshot, dict) or not reporting_snapshot:
        return "历史记录未保存该信息。"
    return "\n".join(
        _snapshot_lines(reporting_snapshot, excluded_keys=_SNAPSHOT_INTERNAL_EVIDENCE_KEYS)
    )



class CarbonMaterialRecordPresentation:
    total_caption = "本标准核算的排放总量（含电力、热力）"
    qualification_caption = staticmethod(annual_report_qualification)
    summary_sections = frozenset({"basic", "b1"})
    source_tooltip = staticmethod(business_source_text)

    @staticmethod
    def source_summary(record, parent):
        from .carbon_result_sources import CarbonResultSources
        widget = CarbonResultSources(parent)
        widget.set_record(record)
        return widget

    @staticmethod
    def parameter_notice_actions(model, record, parent):
        from functools import partial
        from .record_factor_details import show_notice_parameter_basis

        from packages.application.reporting.carbon_material_model import parameter_name

        actions = {}
        for index, positions in model.notice_parameter_positions:
            if positions:
                entries = tuple((n, record.parameter_snapshots[n - 1]) for n in positions)
                names = tuple(dict.fromkeys(parameter_name(item.detail_id, item.parameter_id) for _, item in entries))
                label = "、".join("含碳量" if name == "燃料含碳量" else name for name in names)
                actions[index] = (f"查{label}依据", partial(show_notice_parameter_basis, parent, entries))
        return actions

    @staticmethod
    def detail_notice(states, detail_sections):
        if any(section.section_id == "evidence" for section in detail_sections):
            return ""
        if states["reporting"] is SnapshotState.LEGACY:
            return "该历史记录生成时未保存报告信息快照，独立来源证据不可用。"
        if states["reporting"] is SnapshotState.CORRUPT:
            return "无法读取该记录的报告信息快照，独立来源证据不可用。"
        return "该记录未保存独立来源证据条目；已记录的活动数据和参数来源见 B.2—B.9。"

    @staticmethod
    def business_sections(record, values, states, schema_available):
        raw = values["raw"] if states["raw"] is SnapshotState.PRESENT else None
        reporting = values["reporting"] if states["reporting"] is SnapshotState.PRESENT else None
        activity = build_activity_evidence_view(raw, reporting, states["reporting"])
        parameter_state = (
            SnapshotState.PRESENT if record.parameter_snapshots else
            SnapshotState.EMPTY if schema_available else SnapshotState.LEGACY
        )
        parameters = build_parameter_view(record, evidence_names_for(reporting), parameter_state)
        quality = build_quality_view(record, values["qualification"], states["qualification"])
        trace = values.get("trace")
        comparison = trace.get("same_period_comparison") if isinstance(trace, dict) else None
        if isinstance(comparison, dict) and isinstance(comparison.get("summary"), str):
            quality += "\n\n" + "\n".join((comparison["summary"], *comparison.get("factor_changes", [])))
        basis_states = {"Trace 快照": states["trace"], "Provenance 快照": states["provenance"]}
        basis = build_calculation_basis_view(
            record, trace=values["trace"], provenance=values["provenance"], states=basis_states,
        )
        if states["trace"] is SnapshotState.LEGACY:
            basis += "\n\n该记录生成时未保存完整计算过程快照。"
        full_basis = build_calculation_basis_view(
            record, trace=values["trace"], provenance=values["provenance"],
            states=basis_states, display_values=False,
        )
        fallback_inputs = (
            ("已保存的活动数据", build_frozen_activity_view(record)),
            ("已保存的业务输入", _format_business_snapshot(values["raw"])),
            ("已保存的报告资料", _format_reporting_snapshot(values["reporting"])),
        )
        sections = (
            ("活动数据与来源证据", activity),
            ("参数与因子来源", parameters),
            ("数据质量与提醒", quality),
            ("冻结计算依据", basis),
        )
        return fallback_inputs, sections, basis, full_basis
