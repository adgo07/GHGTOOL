"""Shared field names and frozen defaults for per-export report information."""

from collections.abc import Mapping

from packages.core.models import AccountingRecord
from packages.core.report_fields import (
    CEMENT_REPORT_FIELDS as CEMENT_REPORT_FIELDS,
    EXPORT_EVIDENCE_FIELDS as EXPORT_EVIDENCE_FIELDS,
    IDENTITY_APPENDIX_EDITIONS as IDENTITY_APPENDIX_EDITIONS,
    IDENTITY_APPENDIX_FIELDS as IDENTITY_APPENDIX_FIELDS,
    SUPPLEMENTARY_FIELDS as SUPPLEMENTARY_FIELDS,
    identity_fields as identity_fields,
    report_supplementary_fields as report_supplementary_fields,
)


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
