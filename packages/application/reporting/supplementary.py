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


IDENTITY_APPENDIX_EDITIONS = {"gbt_32151_18_2024", "gbt_32151_51_2025"}
IDENTITY_APPENDIX_FIELDS = (
    ("industry_code", "行业代码"), ("registered_address", "企业注册地址"), ("office_address", "企业办公地址"),
    ("legal_phone", "法定代表人电话"), ("legal_fax", "法定代表人传真"), ("legal_mail", "法定代表人通信地址"),
    ("legal_postcode", "法定代表人邮编"), ("supervisor", "单位分管领导"), ("supervisor_phone", "分管领导电话"),
    ("emissions_department", "单位排放管理机构名称"), ("department_head", "管理机构负责人"),
    ("department_phone", "管理机构负责人电话"), ("department_mobile", "管理机构负责人手机"),
    ("department_email", "管理机构负责人电子邮箱"), ("department_fax", "管理机构负责人传真"),
    ("contact_mobile", "联系人手机"), ("contact_email", "联系人电子邮箱"), ("contact_fax", "联系人传真"),
    ("contact_mail", "联系人通信地址"), ("contact_postcode", "联系人邮编"),
    ("report_boundary", "核算和报告边界"), ("boundary_changes", "核算和报告边界变化"),
)


def identity_fields(standard_id):
    return IDENTITY_APPENDIX_FIELDS if standard_id in IDENTITY_APPENDIX_EDITIONS else ()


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


CARBON_STANDARD = "gbt_32151_34_2024"
CARBON_DESCRIPTION_FIELDS = (
    ("boundary_description", "核算边界说明"),
    ("emission_source_identification", "排放源识别说明"),
)
CARBON_REVIEW_KEYS = {
    "organization_nature", "industry", "social_credit_code", "address",
    "legal_representative", "products_and_process", "boundary_description", "emission_source_identification",
}


def report_supplementary_fields(standard_id):
    if standard_id == CARBON_STANDARD:
        return SUPPLEMENTARY_FIELDS + CARBON_DESCRIPTION_FIELDS
    return SUPPLEMENTARY_FIELDS + CEMENT_REPORT_FIELDS if standard_id == "gbt_32151_8_2023" else SUPPLEMENTARY_FIELDS


def export_evidence_sections(values):
    from .types import ReportSection

    return tuple(ReportSection(key, label, (), tuple(str(values[key]).splitlines()))
                 for key, label in EXPORT_EVIDENCE_FIELDS if values.get(key))


def supplementary_defaults(record: AccountingRecord, reporting: Mapping, prepared_on: str) -> dict[str, object]:
    defaults = {key: reporting.get(key) for key, _ in (*report_supplementary_fields(record.standard_id), *identity_fields(record.standard_id))}
    defaults.update(
        enterprise_name=reporting.get("enterprise_name") or record.input_snapshot.enterprise_name,
        phone=reporting.get("preparer_contact"),
        prepared_on=prepared_on,
        supplementary_note=reporting.get("other_report_information"),
    )
    return defaults
