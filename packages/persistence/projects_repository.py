"""SQLite adapter for mutable saved projects, isolated from immutable records."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from packages.core.project_record_recovery import (
    RecordLinkTargetUnavailable, merge_pending_record_link, pending_record_unit,
)
from packages.core.workspace_contracts import (
    AccountingUnitType,
    AccountingUnitWorkspace,
    InputDraft,
    ProjectRecordAssociationError,
    ProjectRecoveryIssue,
    ProjectWorkspace,
    ProjectWorkspaceConflictError,
    ProjectWorkspaceDataError,
    ProjectWorkspaceReadOnlyError,
    ProjectWorkspaceRepositoryError,
)

from .sqlite import initialize_database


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
        app_version: str = "1.1.0",
        standard_registry=None,
        codec=None,
    ) -> None:
        if codec is None:
            from ._legacy_factories import legacy_project_codec

            codec = legacy_project_codec(standard_registry)
        elif standard_registry is not None and standard_registry is not codec.standard_registry:
            raise ValueError("project codec and repository must use the same standard registry")
        self.codec = codec
        self.standard_registry = codec.standard_registry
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
            implementation = self.standard_registry.require(*workspace.standard_identity)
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
                        merge_pending_record_link(current, workspace, *record_link, recovering=recovering)
                        return current
                if marker is None:
                    raise _RecordLinkMarkerUnavailable("项目恢复标记已移除，无法保存核算记录关联。")
                if existing is None and workspace.revision is not None:
                    raise RecordLinkTargetUnavailable("项目已删除，无法恢复核算记录关联。")
                if existing is not None and workspace.revision != revision:
                    merged = merge_pending_record_link(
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
                            self.codec.dump(unit.result_snapshot) if unit.result_snapshot is not None else None,
                            self.codec.dump(list(unit.record_ids)),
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
                        self.codec.dump(unit.form_state),
                        self.codec.dump(unit.result_snapshot) if unit.result_snapshot is not None else None,
                        self.codec.dump(list(unit.record_ids)),
                        unit.input_fingerprint,
                        self.codec.encode_input(unit.canonical_input, implementation.identity)
                        if unit.canonical_input is not None
                        else None,
                        self.codec.dump_ingress_provenance(unit.ingress_provenance),
                        self.codec.dump(self.codec.draft_payload(unit.portable_draft, implementation))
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
                        self.codec.dump(self.codec.workspace_payload(workspace)),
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
                target_unavailable=isinstance(exc, RecordLinkTargetUnavailable),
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
            except (RecordLinkTargetUnavailable, _RecordLinkMarkerUnavailable,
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
                        ProjectWorkspaceDataError, RecordLinkTargetUnavailable) as exc:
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
        payload = self.codec.load(workspace_json, "pending_record_links.workspace_json")
        identity = self.codec.pending_standard_identity(payload)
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
        pending = self.codec.workspace_from_payload(payload, identity)
        pending_record_unit(pending, record_id, unit_id)
        if project is None:
            if pending.revision is not None:
                raise RecordLinkTargetUnavailable("pending link's saved project is unavailable")
        else:
            current = self._read_workspace(connection, project)
            already_linked = any(record_id in unit.record_ids for unit in current.units)
            if already_linked or pending.revision != current.revision:
                merge_pending_record_link(current, pending, record_id, unit_id, recovering=True)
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
                form_state=self.codec.load(str(row[4]), "accounting_units.form_state_json"),
                result_snapshot=self.codec.load(str(row[5]), "accounting_units.result_snapshot_json") if row[5] is not None else None,
                record_ids=tuple(str(item) for item in self.codec.load(str(row[6]), "accounting_units.record_ids_json")),
                input_fingerprint=str(row[7]) if row[7] is not None else None,
                canonical_input=(
                    self.codec.decode_input(str(row[8]), implementation.identity) if row[8] is not None else None
                ),
                portable_draft=self.codec.draft_from_payload(
                    self.codec.load(str(row[10]), "accounting_units.portable_draft_json"), implementation
                ) if row[10] is not None else None,
                ingress_provenance=(
                    self.codec.load_ingress_provenance(str(row[9]), "accounting_units.ingress_provenance_json")
                    if row[9] is not None
                    else None
                ),
            )
            for row in rows
        )
