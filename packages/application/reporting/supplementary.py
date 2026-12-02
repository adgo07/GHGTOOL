"""Shared field names and frozen defaults for per-export report information."""

from collections.abc import Mapping

from packages.core.models import AccountingRecord


SUPPLEMENTARY_FIELDS = (
    ("enterprise_name", "企业名称"),
    ("organization_nature", "单位性质"),
    ("industry", "所属行业"),
    ("social_credit_code", "统一社会信用代码"),
    ("legal_representative", "法定代表人"),
    ("address", "地址"),
    ("contact_person", "联系人"),
    ("preparer_name", "编制人"),
    ("phone", "联系电话"),
    ("products_and_process", "主要产品及工艺"),
)


EXPORT_EVIDENCE_FIELDS = (
    ("activity_evidence_index", "活动数据与原始凭证索引"),
    ("external_calculation_sheet", "外部分项计算底表说明"),
)

CEMENT_REPORT_FIELDS = (
    ("design_capacity", "设计产能"),
    ("permit_number", "排污许可证编号"),
    ("report_boundary", "核算边界"),
    ("emission_source_identification", "排放源识别"),
)


def report_supplementary_fields(standard_id):
    return SUPPLEMENTARY_FIELDS + CEMENT_REPORT_FIELDS if standard_id == "gbt_32151_8_2023" else SUPPLEMENTARY_FIELDS


def export_evidence_sections(values):
    from .types import ReportSection

    return tuple(ReportSection(key, label, (), tuple(str(values[key]).splitlines()))
                 for key, label in EXPORT_EVIDENCE_FIELDS if values.get(key))


def supplementary_defaults(record: AccountingRecord, reporting: Mapping, prepared_on: str) -> dict[str, object]:
    defaults = {key: reporting.get(key) for key, _ in report_supplementary_fields(record.standard_id)}
    defaults.update(
        enterprise_name=reporting.get("enterprise_name") or record.input_snapshot.enterprise_name,
        phone=reporting.get("preparer_contact"),
        prepared_on=prepared_on,
        supplementary_note=reporting.get("other_report_information"),
    )
    return defaults
