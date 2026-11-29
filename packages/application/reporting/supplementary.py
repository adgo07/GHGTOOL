"""Shared field names and frozen defaults for per-export report information."""

from collections.abc import Mapping

from packages.core.models import AccountingRecord


SUPPLEMENTARY_FIELDS = (
    ("enterprise_name", "企业名称"),
    ("social_credit_code", "统一社会信用代码"),
    ("legal_representative", "法定代表人"),
    ("address", "地址"),
    ("contact_person", "联系人"),
    ("preparer_name", "编制人"),
    ("phone", "联系电话"),
    ("products_and_process", "主要产品及工艺"),
)


def supplementary_defaults(record: AccountingRecord, reporting: Mapping, prepared_on: str) -> dict[str, object]:
    defaults = {key: reporting.get(key) for key, _ in SUPPLEMENTARY_FIELDS}
    defaults.update(
        enterprise_name=reporting.get("enterprise_name") or record.input_snapshot.enterprise_name,
        phone=reporting.get("preparer_contact"),
        prepared_on=prepared_on,
        supplementary_note=reporting.get("other_report_information"),
    )
    return defaults
