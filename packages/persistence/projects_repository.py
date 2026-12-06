"""SQLite adapter for mutable saved projects, isolated from immutable records."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from packages.product_version import CORE_VERSION
from packages.application.canonical_input_codec import (
    decode_canonical_input,
    encode_canonical_input,
)
from packages.application.project_workspaces import (
    AccountingUnitType,
    AccountingUnitWorkspace,
    InputDraft,
    LEGACY_PROJECT_STANDARD,
    ProjectRecordAssociationError,
    ProjectRecoveryIssue,
    ProjectWorkspace,
    ProjectWorkspaceConflictError,
    ProjectWorkspaceDataError,
    ProjectWorkspaceReadOnlyError,
    ProjectWorkspaceRepositoryError,
)

from packages.application.standard_registry import StandardRegistry, default_standard_registry

from .sqlite import initialize_database


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _load(value: str | bytes, field: str) -> Any:
    def object_without_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, item in pairs:
            if key in result:
                raise ValueError(f"duplicate object key {key!r}")
            result[key] = item
        return result

    try:
        return json.loads(value, object_pairs_hook=object_without_duplicate_keys)
    except (json.JSONDecodeError, ValueError) as exc:
        raise ProjectWorkspaceDataError(f"invalid project JSON in {field}") from exc


def _validate_plain_json(value: object, field: str = "ingress_provenance") -> None:
    if value is None or type(value) in (str, bool, int):
        return
    if isinstance(value, float):
        raise TypeError(f"{field} numeric lexical values must be strings, not floats")
    if isinstance(value, list):
        for item in value:
            _validate_plain_json(item, field)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError(f"{field} object keys must be strings")
            _validate_plain_json(item, field)
        return
    raise TypeError(f"{field} must contain only JSON values; got {type(value).__name__}")


def _validated_ingress_provenance(
    value: dict[str, object] | None,
) -> dict[str, object] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise TypeError("ingress_provenance must be an object or None")
    _validate_plain_json(value)
    return value


def _dump_ingress_provenance(value: dict[str, object] | None) -> str | None:
    validated = _validated_ingress_provenance(value)
    return _dump(validated) if validated is not None else None


def _load_ingress_provenance(value: str, field: str) -> dict[str, object]:
    payload = _load(value, field)
    if not isinstance(payload, dict):
        raise ProjectWorkspaceDataError(f"invalid project JSON in {field}: expected an object")
    try:
        _validate_plain_json(payload, field)
    except TypeError as exc:
        raise ProjectWorkspaceDataError(f"invalid project JSON in {field}: {exc}") from exc
    return payload


def _draft_payload(draft: InputDraft | None, implementation) -> dict[str, object] | None:
    if draft is None:
        return None
    if draft.version not in implementation.draft_versions:
        raise ValueError("项目的未完成输入版本不受支持。")
    _validate_plain_json(draft.payload, "portable_draft")
    return {"version": draft.version, "payload": draft.payload}


def _draft_from_payload(payload: object, implementation) -> InputDraft | None:
    if payload is None:
        return None
    if not isinstance(payload, dict) or set(payload) != {"version", "payload"}:
        raise ValueError("项目的未完成输入格式无效。")
    draft = InputDraft(payload["version"], payload["payload"])
    _draft_payload(draft, implementation)
    return draft


def _workspace_payload(workspace: ProjectWorkspace, registry: StandardRegistry) -> dict[str, Any]:
    implementation = registry.require(*workspace.standard_identity)
    return {
        "project_id": workspace.project_id,
        "name": workspace.name,
        "active_unit_id": workspace.active_unit_id,
        "revision": workspace.revision,
        "standard_id": workspace.standard_id,
        "standard_version": workspace.standard_version,
        "units": [
            {
                "unit_id": unit.unit_id,
                "name": unit.name,
                "unit_type": unit.unit_type.value,
                "position": unit.position,
                "form_state": unit.form_state,
                "portable_draft": _draft_payload(unit.portable_draft, implementation),
                "result_snapshot": unit.result_snapshot,
                "record_ids": list(unit.record_ids),
                "input_fingerprint": unit.input_fingerprint,
                "canonical_input": (
                    encode_canonical_input(unit.canonical_input, standard_registry=registry, expected_standard=implementation.identity)
                    if unit.canonical_input is not None
                    else None
                ),
                "ingress_provenance": _validated_ingress_provenance(unit.ingress_provenance),
            }
            for unit in workspace.units
        ],
    }


def _pending_standard_identity(payload: Any) -> tuple[str, str]:
    if not isinstance(payload, dict) or not isinstance(payload.get("units"), list):
        raise ProjectWorkspaceDataError("invalid pending project workspace payload")
    if "standard_id" not in payload and "standard_version" not in payload:
        identities = set()
        for unit in payload["units"]:
            if not isinstance(unit, dict):
                raise ProjectWorkspaceDataError("invalid pending accounting unit payload")
            canonical_payload = unit.get("canonical_input")
            if canonical_payload is not None:
                if not isinstance(canonical_payload, str):
                    raise ProjectWorkspaceDataError("invalid pending canonical input payload")
                envelope = _load(canonical_payload, "pending canonical input")
                if not isinstance(envelope, dict):
                    raise ProjectWorkspaceDataError("invalid pending canonical input envelope")
                if envelope.get("codec") == "ghgtool.carbon_material_input":
                    identity = LEGACY_PROJECT_STANDARD
                elif envelope.get("codec") == "ghgtool.standard_input":
                    identity = envelope.get("standard_id"), envelope.get("standard_version")
                    if any(type(part) is not str or not part.strip() for part in identity):
                        raise ProjectWorkspaceDataError("invalid pending canonical input standard identity")
                else:
                    raise ProjectWorkspaceDataError("unknown pending canonical input envelope")
                identities.add(identity)
        if len(identities) > 1:
            raise ProjectWorkspaceDataError("pending units use different standard identities")
        return next(iter(identities), LEGACY_PROJECT_STANDARD)
    standard_id, version = payload.get("standard_id"), payload.get("standard_version")
    if any(type(part) is not str or not part.strip() for part in (standard_id, version)):
        raise ProjectWorkspaceDataError("invalid pending project standard identity")
    return standard_id, version


def _workspace_from_payload(
    payload: dict[str, Any], registry: StandardRegistry, identity: tuple[str, str],
) -> ProjectWorkspace:
    implementation = registry.require(*identity)
    units: list[AccountingUnitWorkspace] = []
    for item in payload["units"]:
        if not isinstance(item, dict):
            raise ProjectWorkspaceDataError("invalid pending accounting unit payload")
        record_ids = item.get("record_ids", [])
        if not isinstance(record_ids, list) or any(type(value) is not str or not value for value in record_ids):
            raise ProjectWorkspaceDataError("invalid pending record identifiers")
        position = item.get("position")
        if any(type(item.get(key)) is not str for key in ("unit_id", "name")):
            raise ProjectWorkspaceDataError("invalid pending accounting unit metadata")
        if type(position) is not int or not 0 <= position < 2**63:
            raise ProjectWorkspaceDataError("invalid pending accounting unit position")
        canonical_payload = item.get("canonical_input")
        if canonical_payload is not None and not isinstance(canonical_payload, str):
            raise ProjectWorkspaceDataError("invalid pending canonical input payload")
        canonical_input = (
            decode_canonical_input(canonical_payload, standard_registry=registry, expected_standard=implementation.identity)
            if canonical_payload is not None
            else None
        )
        provenance = item.get("ingress_provenance")
        if provenance is not None:
            if not isinstance(provenance, dict):
                raise ProjectWorkspaceDataError("invalid pending ingress provenance payload")
            _validate_plain_json(provenance, "pending ingress_provenance")
        units.append(
            AccountingUnitWorkspace(
                unit_id=item["unit_id"],
                name=item["name"],
                unit_type=AccountingUnitType(str(item["unit_type"])),
                position=position,
                form_state=item["form_state"],
                portable_draft=_draft_from_payload(item.get("portable_draft"), implementation),
                result_snapshot=item.get("result_snapshot"),
                record_ids=tuple(record_ids),
                input_fingerprint=(
                    str(item["input_fingerprint"])
                    if item.get("input_fingerprint") is not None
                    else None
                ),
                canonical_input=canonical_input,
                ingress_provenance=provenance,
            )
        )
    if any(type(payload.get(key)) is not str for key in ("project_id", "name", "active_unit_id")):
        raise ProjectWorkspaceDataError("invalid pending project metadata")
    return ProjectWorkspace(
        project_id=payload["project_id"],
        name=payload["name"],
        active_unit_id=payload["active_unit_id"],
        units=tuple(units),
        revision=payload.get("revision"),
        standard_id=implementation.standard_id,
        standard_version=implementation.version,
    )


def _pending_record_unit(
    pending: ProjectWorkspace, record_id: str, unit_id: str,
) -> AccountingUnitWorkspace:
    linked_units = [unit for unit in pending.units if record_id in unit.record_ids]
    if len(linked_units) != 1 or linked_units[0].unit_id != unit_id:
        raise ProjectWorkspaceDataError(
            f"pending record {record_id} does not identify exactly one recovery unit"
        )
    return linked_units[0]


def _merge_pending_record_link(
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
    pending_unit = _pending_record_unit(pending, record_id, unit_id)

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
        raise _RecordLinkTargetUnavailable(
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


class _RecordLinkTargetUnavailable(ProjectWorkspaceRepositoryError):
    """A queued link has no saved project or input unit to update."""


class _RecordLinkMarkerUnavailable(ProjectWorkspaceRepositoryError):
    """The association was canceled by concurrent project deletion."""


class _ProjectStorageError(ProjectWorkspaceRepositoryError):
    """SQLite could not complete an operation against the project store."""


class SQLiteProjectWorkspaceRepository:
    """Stores editable project state; it has no table or FK into records.sqlite."""

    def __init__(
        self,
        path: str | Path,
        *,
        app_version: str = CORE_VERSION,
        standard_registry: StandardRegistry | None = None,
    ) -> None:
        self.standard_registry = standard_registry if standard_registry is not None else default_standard_registry()
        self.path = initialize_database(
            path,
            "projects",
            app_version=app_version,
            data_version="not_applicable",
            deterministic=False,
        )
        self._recover_pending_links()

    def _connect(self) -> sqlite3.Connection:
        try:
            return sqlite3.connect(self.path)
        except sqlite3.Error as exc:
            raise _ProjectStorageError("cannot open project database") from exc

    def save(self, workspace: ProjectWorkspace) -> ProjectWorkspace:
        return self._save(workspace)

    def _save(
        self,
        workspace: ProjectWorkspace,
        *,
        record_link: tuple[str, str] | None = None,
        recovering: bool = False,
    ) -> ProjectWorkspace:
        """Check and write against a single SQLite write transaction."""

        now = datetime.now(timezone.utc).isoformat()
        connection = self._connect()
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("BEGIN IMMEDIATE")
            self._assert_writable(
                connection, workspace.project_id,
                new_record_id=record_link[0] if record_link is not None and not recovering else None,
            )
            registry = self.standard_registry
            implementation = registry.require(*workspace.standard_identity)
            existing = connection.execute(
                "SELECT project_id,name,active_unit_id,standard_id,standard_version,revision,created_at "
                "FROM projects WHERE project_id=?",
                (workspace.project_id,),
            ).fetchone()
            if existing is not None and tuple(existing[3:5]) != workspace.standard_identity:
                raise ProjectWorkspaceDataError("已保存项目的标准与版本不能更改。")
            revision = int(existing[5]) if existing else None
            if record_link is not None:
                marker = connection.execute(
                    "SELECT 1 FROM pending_record_links WHERE record_id=? AND unit_id=? AND project_id=?",
                    (*record_link, workspace.project_id),
                ).fetchone()
                if existing is not None:
                    current = self._read_workspace(connection, existing)
                    if any(record_link[0] in unit.record_ids for unit in current.units):
                        _merge_pending_record_link(current, workspace, *record_link, recovering=recovering)
                        return current
                if marker is None:
                    raise _RecordLinkMarkerUnavailable("项目恢复标记已移除，无法保存核算记录关联。")
                if existing is None and workspace.revision is not None:
                    raise _RecordLinkTargetUnavailable("项目已删除，无法恢复核算记录关联。")
                if existing is not None and workspace.revision != revision:
                    merged = _merge_pending_record_link(
                        current, workspace, *record_link, recovering=recovering,
                    )
                    unit = next(unit for unit in merged.units if unit.unit_id == record_link[1])
                    next_revision = int(existing[5]) + 1
                    connection.execute(
                        "UPDATE projects SET updated_at=?,revision=? WHERE project_id=?",
                        (now, next_revision, merged.project_id),
                    )
                    connection.execute(
                        "UPDATE accounting_units SET result_snapshot_json=?,record_ids_json=?,input_fingerprint=? "
                        "WHERE project_id=? AND unit_id=?",
                        (
                            _dump(unit.result_snapshot) if unit.result_snapshot is not None else None,
                            _dump(list(unit.record_ids)),
                            unit.input_fingerprint,
                            merged.project_id,
                            unit.unit_id,
                        ),
                    )
                    connection.commit()
                    return replace(merged, revision=next_revision)
            elif workspace.revision != revision:
                raise ProjectWorkspaceConflictError("项目已在其他窗口更新或删除，请重新打开已保存项目。")

            created_at = str(existing[6]) if existing else now
            next_revision = 0 if revision is None else revision + 1
            connection.execute(
                "INSERT INTO projects(project_id,name,active_unit_id,created_at,updated_at,standard_id,standard_version,revision) "
                "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(project_id) DO UPDATE SET "
                "name=excluded.name, active_unit_id=excluded.active_unit_id, updated_at=excluded.updated_at, "
                "revision=excluded.revision",
                (workspace.project_id, workspace.name, workspace.active_unit_id, created_at, now,
                 *workspace.standard_identity, next_revision),
            )
            connection.execute("DELETE FROM accounting_units WHERE project_id=?", (workspace.project_id,))
            for unit in workspace.units:
                connection.execute(
                    "INSERT INTO accounting_units(unit_id,project_id,unit_name,unit_type,position,"
                    "form_state_json,result_snapshot_json,record_ids_json,input_fingerprint,"
                    "canonical_input_json,ingress_provenance_json,portable_draft_json) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        unit.unit_id,
                        workspace.project_id,
                        unit.name,
                        unit.unit_type.value,
                        unit.position,
                        _dump(unit.form_state),
                        _dump(unit.result_snapshot) if unit.result_snapshot is not None else None,
                        _dump(list(unit.record_ids)),
                        unit.input_fingerprint,
                        encode_canonical_input(unit.canonical_input, standard_registry=registry, expected_standard=implementation.identity)
                        if unit.canonical_input is not None
                        else None,
                        _dump_ingress_provenance(unit.ingress_provenance),
                        _dump(_draft_payload(unit.portable_draft, implementation))
                        if unit.portable_draft is not None else None,
                    ),
                )
            connection.commit()
            return replace(workspace, revision=next_revision)
        except sqlite3.Error as exc:
            connection.rollback()
            raise _ProjectStorageError(f"cannot save project {workspace.project_id}: {exc}") from exc
        except (TypeError, ValueError) as exc:
            connection.rollback()
            raise ProjectWorkspaceDataError(f"cannot save project {workspace.project_id}: {exc}") from exc
        finally:
            connection.close()

    def save_after_record(self, workspace: ProjectWorkspace, record_id: str) -> ProjectWorkspace:
        """Durably queue, save and clear one successful-record association."""

        linked_units = [unit for unit in workspace.units if record_id in unit.record_ids]
        if len(linked_units) != 1:
            raise ProjectWorkspaceRepositoryError(
                f"record {record_id} must belong to exactly one accounting unit"
            )
        now = datetime.now(timezone.utc).isoformat()
        try:
            with closing(sqlite3.connect(self.path)) as connection, connection:
                connection.execute("BEGIN IMMEDIATE")
                self._assert_writable(connection, workspace.project_id)
                connection.execute(
                    "INSERT INTO pending_record_links(record_id,project_id,unit_id,workspace_json,created_at) "
                    "VALUES(?,?,?,?,?) ON CONFLICT(record_id) DO NOTHING",
                    (
                        record_id,
                        workspace.project_id,
                        linked_units[0].unit_id,
                        _dump(_workspace_payload(workspace, self.standard_registry)),
                        now,
                    ),
                )
        except (sqlite3.Error, TypeError, ValueError, _ProjectStorageError) as exc:
            raise ProjectRecordAssociationError(
                f"record {record_id} was created, but its project recovery marker was not saved; "
                f"project association was not attempted: {exc}",
                recovery_pending=False,
                association_saved=False,
            ) from exc
        try:
            saved = self._save(workspace, record_link=(record_id, linked_units[0].unit_id))
        except _RecordLinkMarkerUnavailable as exc:
            raise ProjectRecordAssociationError(
                str(exc), recovery_pending=False, association_saved=False, target_unavailable=True,
            ) from exc
        except ProjectWorkspaceRepositoryError as exc:
            raise ProjectRecordAssociationError(
                f"record {record_id} was created; its project association was not saved, "
                f"but the recovery marker is queued for recovery: {exc}",
                recovery_pending=True,
                association_saved=False,
                target_unavailable=isinstance(exc, _RecordLinkTargetUnavailable),
            ) from exc
        try:
            self._clear_pending_link(record_id)
        except ProjectRecordAssociationError as error:
            error.persisted_workspace = saved
            raise
        return saved

    def _clear_pending_link(self, record_id: str) -> None:
        try:
            with closing(sqlite3.connect(self.path)) as connection, connection:
                connection.execute("DELETE FROM pending_record_links WHERE record_id=?", (record_id,))
        except sqlite3.Error as exc:
            raise ProjectRecordAssociationError(
                f"project association for record {record_id} was saved, but its recovery marker "
                f"could not be cleared and remains queued: {exc}",
                recovery_pending=True,
                association_saved=True,
            ) from exc

    def _recover_pending_links(self) -> None:
        checked, issues = self._read_pending_links()
        isolated_projects = {issue.project_id for issue in issues}
        for record_id, project_id, unit_id, pending in checked:
            if project_id in isolated_projects:
                continue
            try:
                self._save(pending, record_link=(record_id, unit_id), recovering=True)
            except (_RecordLinkTargetUnavailable, _RecordLinkMarkerUnavailable,
                    ProjectWorkspaceDataError, ProjectWorkspaceReadOnlyError):
                # The project may have changed since the recovery snapshot was read.
                isolated_projects.add(project_id)
                continue
            self._clear_pending_link(record_id)

    def recovery_issues(self, project_id: str | None = None) -> tuple[ProjectRecoveryIssue, ...]:
        return self._read_pending_links(project_id)[1]

    def _read_pending_links(self, project_id: str | None = None) -> tuple[
        list[tuple[str, str, str, ProjectWorkspace]], tuple[ProjectRecoveryIssue, ...]
    ]:
        try:
            with closing(self._connect()) as connection:
                connection.execute("BEGIN")
                return self._check_pending_links(connection, project_id)
        except sqlite3.Error as exc:
            raise _ProjectStorageError(f"cannot inspect pending record links: {exc}") from exc

    def _assert_writable(
        self, connection: sqlite3.Connection, project_id: str, *, new_record_id: str | None = None,
    ) -> None:
        _, issues = self._check_pending_links(connection, project_id)
        for issue in issues:
            if issue.record_id != new_record_id:
                raise issue.read_only_error()

    def _check_pending_links(
        self, connection: sqlite3.Connection, project_id: str | None = None,
    ) -> tuple[
        list[tuple[str, str, str, ProjectWorkspace]], tuple[ProjectRecoveryIssue, ...]
    ]:
        checked = []
        issues = []
        try:
            # Read payload bytes so invalid text in one marker can be isolated.
            query = "SELECT record_id,project_id,unit_id,CAST(workspace_json AS BLOB) FROM pending_record_links"
            order = " ORDER BY created_at,record_id"
            rows = (
                connection.execute(query + order)
                if project_id is None
                else connection.execute(query + " WHERE project_id=?" + order, (project_id,))
            )
            for record_id, saved_project_id, unit_id, workspace_json in rows:
                try:
                    pending = self._inspect_pending_link(
                        connection, record_id, saved_project_id, unit_id, workspace_json,
                    )
                except (KeyError, TypeError, ValueError, RecursionError,
                        ProjectWorkspaceDataError, _RecordLinkTargetUnavailable) as exc:
                    issues.append(ProjectRecoveryIssue(saved_project_id, record_id, unit_id, str(exc)))
                else:
                    if pending is not None:
                        checked.append((record_id, saved_project_id, unit_id, pending))
        except sqlite3.Error as exc:
            raise _ProjectStorageError(f"cannot inspect pending record links: {exc}") from exc
        return checked, tuple(issues)

    def _inspect_pending_link(
        self, connection: sqlite3.Connection, record_id: str, project_id: str, unit_id: str,
        workspace_json: bytes,
    ) -> ProjectWorkspace | None:
        payload = _load(workspace_json, "pending_record_links.workspace_json")
        identity = _pending_standard_identity(payload)
        if payload.get("project_id") != project_id:
            raise ProjectWorkspaceDataError("pending link has inconsistent project metadata")
        project = connection.execute(
            "SELECT project_id,name,active_unit_id,standard_id,standard_version,revision "
            "FROM projects WHERE project_id=?", (project_id,),
        ).fetchone()
        if project is not None and tuple(project[3:5]) != identity:
            raise ProjectWorkspaceDataError("pending link has inconsistent standard identity")
        if not self.standard_registry.supports(*identity):
            # The installation supporting this version can resume replay.
            return None
        pending = _workspace_from_payload(payload, self.standard_registry, identity)
        _pending_record_unit(pending, record_id, unit_id)
        if project is None:
            if pending.revision is not None:
                raise _RecordLinkTargetUnavailable("pending link's saved project is unavailable")
        else:
            current = self._read_workspace(connection, project)
            already_linked = any(record_id in unit.record_ids for unit in current.units)
            if already_linked or pending.revision != current.revision:
                _merge_pending_record_link(current, pending, record_id, unit_id, recovering=True)
                return pending
        for unit in pending.units:
            if connection.execute(
                "SELECT 1 FROM accounting_units WHERE unit_id=? AND project_id<>?",
                (unit.unit_id, project_id),
            ).fetchone() is not None:
                raise ProjectWorkspaceDataError("pending link has an accounting unit from another project")
        return pending

    def get(self, project_id: str) -> ProjectWorkspace | None:
        connection = self._connect()
        try:
            connection.execute("BEGIN")
            project = connection.execute(
                "SELECT project_id,name,active_unit_id,standard_id,standard_version,revision FROM projects WHERE project_id=?",
                (project_id,),
            ).fetchone()
            if project is None:
                return None
            return self._read_workspace(connection, project)
        except (sqlite3.Error, TypeError, ValueError) as exc:
            raise ProjectWorkspaceRepositoryError(f"cannot read project {project_id}: {exc}") from exc
        finally:
            connection.close()

    def list_all(self) -> tuple[ProjectWorkspace, ...]:
        connection = self._connect()
        try:
            connection.execute("BEGIN")
            projects = connection.execute(
                "SELECT project_id,name,active_unit_id,standard_id,standard_version,revision "
                "FROM projects ORDER BY updated_at DESC, project_id"
            ).fetchall()
            return tuple(
                self._read_workspace(connection, project) for project in projects
                if self.standard_registry.supports(project[3], project[4])
            )
        except (sqlite3.Error, TypeError, ValueError) as exc:
            raise ProjectWorkspaceRepositoryError(f"cannot list projects: {exc}") from exc
        finally:
            connection.close()

    def list_updated_at_by_project_id(self) -> dict[str, datetime]:
        """Read existing project update timestamps without changing project data."""
        try:
            with closing(sqlite3.connect(self.path)) as connection:
                rows = connection.execute(
                    "SELECT project_id,updated_at FROM projects ORDER BY updated_at DESC, project_id"
                ).fetchall()
            timestamps: dict[str, datetime] = {}
            for project_id, raw_timestamp in rows:
                try:
                    timestamp = datetime.fromisoformat(str(raw_timestamp))
                except ValueError as exc:
                    raise ProjectWorkspaceRepositoryError(
                        f"invalid project update timestamp for {project_id}"
                    ) from exc
                if timestamp.tzinfo is None or timestamp.utcoffset() is None:
                    raise ProjectWorkspaceRepositoryError(
                        f"project update timestamp for {project_id} must be timezone-aware"
                    )
                timestamps[str(project_id)] = timestamp.astimezone(timezone.utc)
            return timestamps
        except ProjectWorkspaceRepositoryError:
            raise
        except (sqlite3.Error, TypeError, ValueError, OverflowError) as exc:
            raise ProjectWorkspaceRepositoryError(f"cannot read project update timestamps: {exc}") from exc

    def delete(self, project_id: str) -> bool:
        connection = self._connect()
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                self._assert_writable(connection, project_id)
                connection.execute("DELETE FROM pending_record_links WHERE project_id=?", (project_id,))
                cursor = connection.execute("DELETE FROM projects WHERE project_id=?", (project_id,))
            return cursor.rowcount > 0
        except sqlite3.Error as exc:
            raise ProjectWorkspaceRepositoryError(f"cannot delete project {project_id}: {exc}") from exc
        finally:
            connection.close()

    def _read_workspace(self, connection: sqlite3.Connection, project) -> ProjectWorkspace:
        project_id, name, active_unit_id, standard_id, standard_version, revision, *_ = project
        implementation = self.standard_registry.require(standard_id, standard_version)
        units = self._units(connection, project_id, implementation)
        return ProjectWorkspace(project_id, name, active_unit_id, units, standard_id, standard_version, revision)

    def _units(self, connection: sqlite3.Connection, project_id: str, implementation) -> tuple[AccountingUnitWorkspace, ...]:
        rows = connection.execute(
            "SELECT unit_id,unit_name,unit_type,position,form_state_json,result_snapshot_json,"
            "record_ids_json,input_fingerprint,canonical_input_json,ingress_provenance_json,portable_draft_json "
            "FROM accounting_units WHERE project_id=? "
            "ORDER BY position,unit_id",
            (project_id,),
        ).fetchall()
        return tuple(
            AccountingUnitWorkspace(
                unit_id=str(row[0]),
                name=str(row[1]),
                unit_type=AccountingUnitType(str(row[2])),
                position=int(row[3]),
                form_state=_load(str(row[4]), "accounting_units.form_state_json"),
                result_snapshot=_load(str(row[5]), "accounting_units.result_snapshot_json") if row[5] is not None else None,
                record_ids=tuple(str(item) for item in _load(str(row[6]), "accounting_units.record_ids_json")),
                input_fingerprint=str(row[7]) if row[7] is not None else None,
                canonical_input=(
                    decode_canonical_input(
                        str(row[8]), standard_registry=self.standard_registry, expected_standard=implementation.identity
                    ) if row[8] is not None else None
                ),
                portable_draft=_draft_from_payload(
                    _load(str(row[10]), "accounting_units.portable_draft_json"), implementation
                ) if row[10] is not None else None,
                ingress_provenance=(
                    _load_ingress_provenance(str(row[9]), "accounting_units.ingress_provenance_json")
                    if row[9] is not None
                    else None
                ),
            )
            for row in rows
        )
