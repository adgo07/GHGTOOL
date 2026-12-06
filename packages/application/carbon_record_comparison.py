"""Read comparable frozen carbon records for non-blocking activity review."""

from dataclasses import dataclass, replace
from decimal import Decimal
import json
import logging

from packages.core.decimal_policy import DecimalPolicy
from packages.core.errors import IssueLevel, ValidationProblem
from packages.standards.carbon_material import (
    STANDARD_ID, SOURCE_FUEL, SOURCE_PURCHASED_ELECTRICITY, SOURCE_PURCHASED_HEAT,
)

_LOG = logging.getLogger(__name__)
_POLICY = DecimalPolicy()


@dataclass(frozen=True)
class _Activity:
    value: Decimal
    unit: str
    label: str
    source: str
    row_id: str


def _activities(raw):
    activities = {}
    for group, name, source in (
        ("electricity_details", "购入电量", SOURCE_PURCHASED_ELECTRICITY),
        ("purchased_heat", "购入蒸汽量", SOURCE_PURCHASED_HEAT),
        ("fuel_inputs", "燃料活动量", SOURCE_FUEL),
    ):
        for index, row in enumerate(raw.get(group) or (), 1):
            if group == "electricity_details":
                if row.get("acquisition_mode") != "PURCHASED":
                    continue
                row_id = row["detail_id"]
                measurement = (row["electricity_amount"], row["electricity_unit"])
                kind = (row.get("attribute"),)
            elif group == "purchased_heat":
                row_id = row["line_id"]
                amount = row.get("steam_amount_t") or row.get("amount")
                if not amount:
                    continue
                measurement = amount["value"], amount["unit"]
                kind = (row.get("steam_kind"), row.get("source_boundary"))
            else:
                row_id = row["fuel_id"]
                amount = row.get("activity")
                if not amount:
                    continue
                measurement = amount["value"], amount["unit"]
                kind = (row.get("fuel_type"), row.get("catalog_subject_id"), row.get("fuel_label"))
            value, unit = measurement
            key = (group, row_id, kind, unit)
            activities[key] = _Activity(_POLICY.parse(value), unit, f"{name}（第 {index} 行）", source, row_id)
    return activities


def _boundary(raw):
    reporting = raw.get("reporting_data") or {}
    return (
        raw.get("boundary_confirmed"),
        frozenset(raw.get("boundary_component_ids") or ()),
        frozenset((s["source_id"], s["status"]) for s in raw["source_states"]),
        reporting.get("boundary_description") or "",
        reporting.get("social_credit_code") or "",
    )


def _previous(repository, evidence, raw, calculated_at):
    current = evidence.input_snapshot
    if not current.enterprise_name or not callable(getattr(repository, "get_raw_input_snapshot", None)):
        return None
    summaries = getattr(repository, "list_summaries", None)
    if callable(summaries):
        candidates = (
            (item.created_at, item.record_id) for item in summaries()
            if item.enterprise_name == current.enterprise_name and item.standard_id == STANDARD_ID
            and item.standard_version == evidence.standard_version and item.period_type == current.period.period_type
            and item.period_start == current.period.start and item.period_end == current.period.end
        )
    else:
        candidates = (
            (item.created_at, item.record_id) for item in repository.list_all()
            if item.input_snapshot.enterprise_name == current.enterprise_name and item.standard_id == STANDARD_ID
            and item.standard_version == evidence.standard_version and item.input_snapshot.period == current.period
        )
    boundary = _boundary(raw)
    for timestamp, record_id in sorted(candidates, reverse=True):
        if timestamp > calculated_at:
            continue
        prior_raw = repository.get_raw_input_snapshot(record_id)
        if not isinstance(prior_raw, dict) or "source_states" not in prior_raw or _boundary(prior_raw) != boundary:
            continue
        record = repository.get(record_id)
        if record is not None:
            return record, prior_raw
    return None


def _factor_label(snapshot):
    origin = "，".join(str(item) for item in (snapshot.source_location, snapshot.factor_year) if item)
    suffix = f"（{origin}）" if origin else ""
    return f"{snapshot.value_used} {snapshot.unit_used.replace('CO2', 'CO₂')}{suffix}"


def _compare(repository, outcome):
    evidence = outcome.evidence
    raw = json.loads(evidence.raw_input_snapshot_json)
    if not isinstance(raw, dict) or not isinstance(raw.get("source_states"), list):
        return outcome
    previous = _previous(repository, evidence, raw, outcome.result.calculated_at)
    if previous is None:
        return outcome
    record, prior_raw = previous
    if record.calculation_result.total_unit != outcome.result.total_unit:
        return outcome
    prior = _activities(prior_raw)
    old_factors = {p.detail_id: p for p in record.parameter_snapshots}
    new_factors = {p.detail_id: p for p in outcome.parameter_snapshots}
    issues, factors = [], []
    current = _activities(raw)
    for key, now in current.items():
        before = prior.get(key)
        if before is None:
            # Independently imported workbooks may use different line identifiers.
            # Pair across identifiers only if the business category and unit
            # identify exactly one row on each side.
            group, _, kind, unit = key
            matching = [item for (g, _, k, u), item in prior.items() if (g, k, u) == (group, kind, unit)]
            count = sum((g, k, u) == (group, kind, unit) for g, _, k, u in current)
            if len(matching) == count == 1:
                before = matching[0]
        if before is None:
            continue
        if before.value > 0 and now.value > _POLICY.multiply(before.value, 3):
            increase = _POLICY.multiply(_POLICY.divide(_POLICY.subtract(now.value, before.value), before.value), 100)
            display_unit = {"ten_thousand_Nm3": "万 Nm³"}.get(now.unit, now.unit)
            issues.append(ValidationProblem(
                "CAR-REVIEW-ACTIVITY-TREND", IssueLevel.WARNING,
                f"{now.label}较同期间上次记录增加 {_POLICY.format_for_display(increase)}%"
                f"（{before.value} → {now.value} {display_unit}）。请核对台账、单位及小数点。",
                now.source, (("previous_record_id", record.record_id), ("activity_row", now.row_id)),
            ))
        if now.source == SOURCE_PURCHASED_ELECTRICITY:
            old, new = old_factors.get(before.row_id), new_factors.get(now.row_id)
            if old and new and _factor_label(old) != _factor_label(new):
                factors.append(f"{now.label}的电力因子由 {_factor_label(old)} 改为 {_factor_label(new)}。")
    old_result = record.calculation_result
    delta = _POLICY.subtract(outcome.result.total_amount, old_result.total_amount)
    unit = old_result.total_unit.replace("CO2", "CO₂")
    percent_change = ""
    if old_result.total_amount:
        # The magnitude of a negative baseline preserves the direction of change.
        percent = _POLICY.divide(_POLICY.multiply(delta, 100), old_result.total_amount.copy_abs())
        sign = "+" if percent > 0 else ""
        basis = "，以上次总量绝对值为基准" if old_result.total_amount < 0 else ""
        percent_change = f"（{sign}{_POLICY.format_for_display(percent)}%{basis}）"
    comparison = {
        "previous_record_id": record.record_id,
        "previous_created_at": record.created_at.isoformat(),
        "summary": f"同期间上次记录（{record.created_at:%Y-%m-%d %H:%M %z}）排放总量 "
                   f"{_POLICY.format_for_display(old_result.total_amount)} {unit}，"
                   f"本次差额 {_POLICY.format_for_display(delta)} {unit}{percent_change}。",
        "factor_changes": factors,
    }
    trace = json.loads(evidence.trace_snapshot_json)
    trace["same_period_comparison"] = comparison
    return replace(outcome, evidence=replace(evidence, trace_snapshot_json=json.dumps(trace, ensure_ascii=False)),
                   problems=(*outcome.problems, *issues),
                   result=replace(outcome.result, problems=(*outcome.result.problems, *issues)))


def with_same_period_review(repository, outcome):
    """Compare only after successful calculation and before the new record is frozen."""
    if outcome.evidence.input_snapshot.standard_id != STANDARD_ID:
        return outcome
    try:
        return _compare(repository, outcome)
    except Exception as exc:
        # Reading an older record is optional. A missing or unreadable snapshot
        # must never prevent the new, successful calculation from being saved.
        _LOG.warning("Historical activity review unavailable: %s", exc)
        issue = ValidationProblem("CAR-REVIEW-HISTORY-UNAVAILABLE", IssueLevel.WARNING,
                                  "历史对比资料无法读取，本次未能检查活动量变化。")
        return replace(outcome, problems=(*outcome.problems, issue),
                       result=replace(outcome.result, problems=(*outcome.result.problems, issue)))
