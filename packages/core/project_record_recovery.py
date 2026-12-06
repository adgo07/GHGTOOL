"""Merge a persisted record association into the current local project."""

from __future__ import annotations

from dataclasses import replace

from packages.core.workspace_contracts import (
    AccountingUnitWorkspace, ProjectWorkspace, ProjectWorkspaceDataError, ProjectWorkspaceRepositoryError,
)


def pending_record_unit(
    pending: ProjectWorkspace, record_id: str, unit_id: str,
) -> AccountingUnitWorkspace:
    linked_units = [unit for unit in pending.units if record_id in unit.record_ids]
    if len(linked_units) != 1 or linked_units[0].unit_id != unit_id:
        raise ProjectWorkspaceDataError(
            f"pending record {record_id} does not identify exactly one recovery unit"
        )
    return linked_units[0]


def merge_pending_record_link(
    current: ProjectWorkspace,
    pending: ProjectWorkspace,
    record_id: str,
    unit_id: str,
    *,
    recovering: bool,
) -> ProjectWorkspace:
    """Merge only a queued record association into the latest saved project.

    The pending payload is a recovery snapshot, not an authoritative project
    revision. Project metadata, form input, canonical input, ingress provenance
    and unrelated units therefore always come from ``current``.
    """

    if pending.project_id != current.project_id or pending.standard_identity != current.standard_identity:
        raise ProjectWorkspaceDataError(
            f"pending record {record_id} belongs to a different project"
        )
    pending_unit = pending_record_unit(pending, record_id, unit_id)

    current_links = [unit for unit in current.units if record_id in unit.record_ids]
    if current_links:
        if len(current_links) == 1 and current_links[0].unit_id == unit_id:
            return current
        raise ProjectWorkspaceDataError(
            f"record {record_id} is already linked to a different accounting unit"
        )

    target_indexes = [
        index for index, unit in enumerate(current.units) if unit.unit_id == unit_id
    ]
    if len(target_indexes) != 1:
        raise RecordLinkTargetUnavailable(
            f"cannot recover record {record_id}: accounting unit {unit_id} is unavailable"
        )

    target_index = target_indexes[0]
    current_unit = current.units[target_index]
    record_ids_list = list(current_unit.record_ids)
    if recovering:
        pending_position = pending_unit.record_ids.index(record_id)
        known_predecessors = set(pending_unit.record_ids[:pending_position])
        insert_at = 0
        for index, current_record_id in enumerate(current_unit.record_ids):
            if current_record_id in known_predecessors:
                insert_at = index + 1
        record_ids_list.insert(insert_at, record_id)
    else:
        record_ids_list.append(record_id)
    record_ids = tuple(record_ids_list)

    current_result_id = (
        str(current_unit.result_snapshot.get("record_id"))
        if current_unit.result_snapshot is not None
        and current_unit.result_snapshot.get("record_id") is not None
        else None
    )
    use_pending_result = (
        not recovering or current_result_id is None or current_result_id in pending_unit.record_ids
    )
    merged_unit = replace(
        current_unit,
        record_ids=record_ids,
        result_snapshot=(
            pending_unit.result_snapshot
            if use_pending_result
            else current_unit.result_snapshot
        ),
        input_fingerprint=(
            pending_unit.input_fingerprint
            if use_pending_result
            else current_unit.input_fingerprint
        ),
    )
    units = list(current.units)
    units[target_index] = merged_unit
    return replace(current, units=tuple(units))


class RecordLinkTargetUnavailable(ProjectWorkspaceRepositoryError):
    """A queued link has no saved project or input unit to update."""
