"""Standard-neutral record display and frozen report dispatch."""
from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal, InvalidOperation, localcontext
from enum import Enum

from packages.core.decimal_policy import DecimalPolicy
from packages.core.models import PeriodType, RecordStatus
from packages.user_copy import RECORD_MISSING


STATUS_LABELS = {
    RecordStatus.COMPLETED: "已完成",
    RecordStatus.COMPLETED_WITH_WARNINGS: "已完成（含提醒）",
}

class SnapshotState(str, Enum):
    PRESENT = "PRESENT"
    EMPTY = "EMPTY"
    LEGACY = "LEGACY"
    CORRUPT = "CORRUPT"


SNAPSHOT_STATE_LABELS = {
    SnapshotState.PRESENT: "已保存",
    SnapshotState.EMPTY: "未填写",
    SnapshotState.LEGACY: RECORD_MISSING,
    SnapshotState.CORRUPT: "无法读取这项资料",
}


def standard_label(standard_id: str, version: str | None = None, registry=None) -> str:
    if registry is None:
        return "标准名称未记录"
    try:
        return registry.require(standard_id, version).title
    except ValueError:
        return "标准名称未记录"


def status_label(status: RecordStatus) -> str:
    return STATUS_LABELS.get(status, "已完成")


def report_period_status(qualification: object, state: SnapshotState, period_type: PeriodType) -> str:
    if state is not SnapshotState.PRESENT or not isinstance(qualification, Mapping):
        return SNAPSHOT_STATE_LABELS[state]
    eligible = qualification.get("eligible", qualification.get("annual"))
    if eligible is True:
        return "完整年度"
    if eligible is False:
        return "月度（仅作本期核算）" if period_type is PeriodType.MONTHLY else "自定义期间（仅作本期核算）"
    return RECORD_MISSING


def format_amount(value: object, unit: str = "tCO₂") -> str:
    unit = {"tCO2": "tCO₂"}.get(unit, unit)
    if value is None:
        return RECORD_MISSING
    try:
        amount = Decimal(str(value))
        policy = DecimalPolicy()
        places = 2 if amount.is_zero() else max(2, -amount.adjusted() + 2)
        if places > 12:
            with localcontext(policy.context()):
                number = f"{amount:.3E}"
        else:
            shown = policy.round_for_display(amount, places)
            number = f"{shown:,.2f}" if places == 2 else f"{shown:,.{places}f}".rstrip("0").rstrip(".")
    except (InvalidOperation, ValueError):
        number = str(value)
    return f"{number} {unit}".strip()


def _has_content(value: object, *, omit: frozenset[str] = frozenset()) -> bool:
    if value is None or value == "" or value == [] or value == {}:
        return False
    if isinstance(value, Mapping):
        return any(_has_content(item, omit=omit) for key, item in value.items() if str(key) not in omit)
    if isinstance(value, (list, tuple)):
        return any(_has_content(item, omit=omit) for item in value)
    return True


def snapshot_state(value: object, schema_available: bool, *, read_error: bool = False) -> SnapshotState:
    if read_error:
        return SnapshotState.CORRUPT
    if value is None:
        return SnapshotState.EMPTY if schema_available else SnapshotState.LEGACY
    if not isinstance(value, Mapping):
        return SnapshotState.CORRUPT
    if not _has_content(value):
        return SnapshotState.EMPTY if schema_available else SnapshotState.LEGACY
    return SnapshotState.PRESENT


def snapshot_state_text(value: object, schema_available: bool, *, read_error: bool = False) -> str:
    state = snapshot_state(value, schema_available, read_error=read_error)
    return SNAPSHOT_STATE_LABELS[state]


def build_record_report_model(
    record, raw, trace, reporting, *, provenance=None, qualification=None, standard_registry=None
):
    from packages.application.reporting import build_report_model

    return build_report_model(
        record, raw, trace, provenance or {}, reporting, qualification or {},
        snapshot_schema_version=1 if isinstance(raw, Mapping) else 0,
        standard_registry=standard_registry,
    )
