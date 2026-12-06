"""Read saved-record summaries for desktop lists."""

from __future__ import annotations

from packages.core.models import AccountingRecord, PeriodType
from packages.core.record_summaries import RecordSummary


def _summary_from_record(record: AccountingRecord) -> RecordSummary:
    period = record.input_snapshot.period
    return RecordSummary(
        record_id=record.record_id,
        standard_id=record.standard_id,
        standard_version=record.standard_version,
        created_at=record.created_at,
        enterprise_name=record.input_snapshot.enterprise_name,
        period_type=period.period_type,
        period_start=period.start,
        period_end=period.end,
        total_amount=record.calculation_result.total_amount,
        total_unit=record.calculation_result.total_unit,
        status=record.status,
    )


def _summary_period_label(summary: RecordSummary) -> str:
    if summary.period_type is PeriodType.ANNUAL:
        return f"{summary.period_start.year}年度"
    if summary.period_type is PeriodType.MONTHLY:
        return f"{summary.period_start.year}年{summary.period_start.month:02d}月"
    return f"自定义期间 {summary.period_start.isoformat()} 至 {summary.period_end.isoformat()}"


def _record_repository_change_token(repository: object | None) -> object | None:
    if repository is None:
        return None
    token = getattr(repository, "change_token", None)
    if callable(token):
        return token()
    if token is not None:
        return token
    return getattr(repository, "revision", None)
