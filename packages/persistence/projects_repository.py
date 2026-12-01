"""SQLite adapter for mutable saved projects, isolated from immutable records."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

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
    ProjectWorkspace,
    ProjectWorkspaceConflictError,
    ProjectWorkspaceDataError,
    ProjectWorkspaceRepositoryError,
)

from packages.application.standard_registry import StandardRegistry, default_standard_registry

from .sqlite import initialize_database


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _load(value: str, field: str) -> Any:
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
        raise ProjectWorkspaceRepositoryError("invalid pending project workspace payload")
    if "standard_id" not in payload and "standard_version" not in payload:
        identities = set()
        for unit in payload["units"]:
            if not isinstance(unit, dict):
                raise ProjectWorkspaceRepositoryError("invalid pending accounting unit payload")
            canonical_payload = unit.get("canonical_input")
            if canonical_payload is not None:
                if not isinstance(canonical_payload, str):
                    raise ProjectWorkspaceRepositoryError("invalid pending canonical input payload")
                envelope = _load(canonical_payload, "pending canonical input")
                if not isinstance(envelope, dict):
                    raise ProjectWorkspaceRepositoryError("invalid pending canonical input envelope")
                if envelope.get("codec") == "ghgtool.carbon_material_input":
                    identity = LEGACY_PROJECT_STANDARD
                elif envelope.get("codec") == "ghgtool.standard_input":
                    identity = envelope.get("standard_id"), envelope.get("standard_version")
                    if any(type(part) is not str or not part.strip() for part in identity):
                        raise ProjectWorkspaceRepositoryError("invalid pending canonical input standard identity")
                else:
                    raise ProjectWorkspaceRepositoryError("unknown pending canonical input envelope")
                identities.add(identity)
        if len(identities) > 1:
            raise ProjectWorkspaceRepositoryError("pending units use different standard identities")
        return next(iter(identities), LEGACY_PROJECT_STANDARD)
    standard_id, version = payload.get("standard_id"), payload.get("standard_version")
    if any(type(part) is not str or not part.strip() for part in (standard_id, version)):
        raise ProjectWorkspaceRepositoryError("invalid pending project standard identity")
    return standard_id, version


def _workspace_from_payload(payload: Any, registry: StandardRegistry) -> ProjectWorkspace:
    implementation = registry.require(*_pending_standard_identity(payload))
    units: list[AccountingUnitWorkspace] = []
    for item in payload["units"]:
        if not isinstance(item, dict):
            raise ProjectWorkspaceRepositoryError("invalid pending accounting unit payload")
        canonical_payload = item.get("canonical_input")
        if canonical_payload is not None and not isinstance(canonical_payload, str):
            raise ProjectWorkspaceRepositoryError("invalid pending canonical input payload")
        canonical_input = (
            decode_canonical_input(canonical_payload, standard_registry=registry, expected_standard=implementation.identity)
            if canonical_payload is not None
            else None
        )
        provenance = item.get("ingress_provenance")
        if provenance is not None:
            if not isinstance(provenance, dict):
                raise ProjectWorkspaceRepositoryError("invalid pending ingress provenance payload")
            _validate_plain_json(provenance, "pending ingress_provenance")
        units.append(
            AccountingUnitWorkspace(
                unit_id=str(item["unit_id"]),
                name=str(item["name"]),
                unit_type=AccountingUnitType(str(item["unit_type"])),
                position=int(item["position"]),
                form_state=item["form_state"],
                portable_draft=_draft_from_payload(item.get("portable_draft"), implementation),
                result_snapshot=item.get("result_snapshot"),
                record_ids=tuple(str(record_id) for record_id in item.get("record_ids", ())),
                input_fingerprint=(
                    str(item["input_fingerprint"])
                    if item.get("input_fingerprint") is not None
                    else None
                ),
                canonical_input=canonical_input,
                ingress_provenance=provenance,
            )
        )
    return ProjectWorkspace(
        project_id=str(payload["project_id"]),
        name=str(payload["name"]),
        active_unit_id=str(payload["active_unit_id"]),
        units=tuple(units),
        revision=payload.get("revision"),
        standard_id=implementation.standard_id,
        standard_version=implementation.version,
    )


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
        raise ProjectWorkspaceRepositoryError(
            f"pending record {record_id} belongs to a different project"
        )
    pending_units = [
        unit for unit in pending.units
        if unit.unit_id == unit_id and record_id in unit.record_ids
    ]
    if len(pending_units) != 1:
        raise ProjectWorkspaceRepositoryError(
            f"pending record {record_id} does not identify exactly one recovery unit"
        )

    current_links = [unit for unit in current.units if record_id in unit.record_ids]
    if current_links:
        if len(current_links) == 1 and current_links[0].unit_id == unit_id:
            return current
        raise ProjectWorkspaceRepositoryError(
            f"record {record_id} is already linked to a different accounting unit"
        )

    target_indexes = [
        index for index, unit in enumerate(current.units) if unit.unit_id == unit_id
    ]
    if len(target_indexes) != 1:
        raise _RecordLinkTargetUnavailable(
            f"cannot recover record {record_id}: accounting unit {unit_id} is unavailable"
        )

    pending_unit = pending_units[0]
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


class SQLiteProjectWorkspaceRepository:
    """Stores editable project state; it has no table or FK into records.sqlite."""

    def __init__(
        self,
        path: str | Path,
        *,
        app_version: str = "1.1.0",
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
            raise ProjectWorkspaceRepositoryError("cannot open project database") from exc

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
            registry = self.standard_registry
            implementation = registry.require(*workspace.standard_identity)
            existing = connection.execute(
                "SELECT project_id,name,active_unit_id,standard_id,standard_version,revision,created_at "
                "FROM projects WHERE project_id=?",
                (workspace.project_id,),
            ).fetchone()
            if existing is not None and tuple(existing[3:5]) != workspace.standard_identity:
                raise ValueError("已保存项目的标准与版本不能更改。")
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
        except (sqlite3.Error, TypeError, ValueError) as exc:
            connection.rollback()
            raise ProjectWorkspaceRepositoryError(f"cannot save project {workspace.project_id}: {exc}") from exc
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
        connection = sqlite3.connect(self.path)
        try:
            with connection:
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
        except (sqlite3.Error, TypeError, ValueError) as exc:
            raise ProjectRecordAssociationError(
                f"record {record_id} was created, but its project recovery marker was not saved; "
                f"project association was not attempted: {exc}",
                recovery_pending=False,
                association_saved=False,
            ) from exc
        finally:
            connection.close()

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
        connection = sqlite3.connect(self.path)
        try:
            rows = connection.execute(
                "SELECT record_id,project_id,unit_id,workspace_json "
                "FROM pending_record_links ORDER BY created_at,record_id"
            ).fetchall()
        except sqlite3.Error as exc:
            raise ProjectWorkspaceRepositoryError(f"cannot inspect pending record links: {exc}") from exc
        finally:
            connection.close()
        for record_id, project_id, unit_id, workspace_json in rows:
            try:
                payload = _load(str(workspace_json), "pending_record_links.workspace_json")
                if not self.standard_registry.supports(*_pending_standard_identity(payload)):
                    # The installation that supports this version can resume replay.
                    continue
                pending = _workspace_from_payload(payload, self.standard_registry)
                if pending.project_id != str(project_id):
                    raise ProjectWorkspaceRepositoryError(
                        f"pending record {record_id} has inconsistent project metadata"
                    )
                self._save(pending, record_link=(str(record_id), str(unit_id)), recovering=True)
                self._clear_pending_link(str(record_id))
            except (_RecordLinkTargetUnavailable, _RecordLinkMarkerUnavailable):
                # Keep recovery evidence for the already immutable record.
                # A removed project or unit must not prevent opening other projects.
                continue
            except (KeyError, TypeError, ValueError, ProjectWorkspaceRepositoryError) as exc:
                raise ProjectWorkspaceRepositoryError(
                    f"cannot recover pending project association for record {record_id}: {exc}"
                ) from exc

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
        connection = sqlite3.connect(self.path)
        try:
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
        finally:
            connection.close()

    def delete(self, project_id: str) -> bool:
        connection = self._connect()
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            with connection:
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
