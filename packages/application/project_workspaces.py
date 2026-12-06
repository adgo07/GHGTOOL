"""Application service for explicitly saved accounting workspaces."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from uuid import uuid4

from packages.core.workspace_contracts import (
    LEGACY_PROJECT_STANDARD as LEGACY_PROJECT_STANDARD,
    AccountingUnitType as AccountingUnitType,
    AccountingUnitWorkspace as AccountingUnitWorkspace,
    InputDraft as InputDraft,
    ProjectRecordAssociationError as ProjectRecordAssociationError,
    ProjectRecoveryIssue as ProjectRecoveryIssue,
    ProjectWorkspace as ProjectWorkspace,
    ProjectWorkspaceConflictError as ProjectWorkspaceConflictError,
    ProjectWorkspaceDataError as ProjectWorkspaceDataError,
    ProjectWorkspaceReadOnlyError as ProjectWorkspaceReadOnlyError,
    ProjectWorkspaceRepository as ProjectWorkspaceRepository,
    ProjectWorkspaceRepositoryError as ProjectWorkspaceRepositoryError,
    ProjectWorkspaceTimestampRepository as ProjectWorkspaceTimestampRepository,
)


class ProjectWorkspaceService:
    """Thin application service; project saves never write accounting records."""

    def __init__(self, repository: ProjectWorkspaceRepository) -> None:
        self.repository = repository

    @staticmethod
    def new_workspace(
        name: str = "新建核算项目",
        *,
        standard_id: str | None = None,
        standard_version: str | None = None,
    ) -> ProjectWorkspace:
        if standard_id is None and standard_version is None:
            standard_id, standard_version = LEGACY_PROJECT_STANDARD
        elif standard_id is None or standard_version is None:
            raise ValueError("请选择核算标准及版本。")
        unit = AccountingUnitWorkspace(
            unit_id=f"unit.{uuid4().hex}",
            name="全厂",
            unit_type=AccountingUnitType.WHOLE_SITE,
            position=0,
            form_state={},
        )
        return ProjectWorkspace(f"project.{uuid4().hex}", name, unit.unit_id, (unit,), standard_id, standard_version)

    def save(self, workspace: ProjectWorkspace) -> ProjectWorkspace:
        return self.repository.save(workspace) or workspace

    @staticmethod
    def with_record_link(
        workspace: ProjectWorkspace,
        unit_id: str,
        record_id: str,
        *,
        result_snapshot: dict[str, object],
        input_fingerprint: str,
    ) -> ProjectWorkspace:
        """Attach an already saved Record to one accounting unit."""

        if unit_id not in {unit.unit_id for unit in workspace.units}:
            raise ValueError("accounting unit does not belong to the project")
        return replace(
            workspace,
            units=tuple(
                replace(
                    unit,
                    result_snapshot=result_snapshot,
                    record_ids=tuple(dict.fromkeys((*unit.record_ids, record_id))),
                    input_fingerprint=input_fingerprint,
                )
                if unit.unit_id == unit_id
                else unit
                for unit in workspace.units
            ),
        )

    def save_after_record(self, workspace: ProjectWorkspace, record_id: str) -> ProjectWorkspace:
        """Persist a successful-record link through the repository recovery path."""

        return self.repository.save_after_record(workspace, record_id) or workspace

    def get(self, project_id: str) -> ProjectWorkspace | None:
        return self.repository.get(project_id)

    def list_all(self) -> tuple[ProjectWorkspace, ...]:
        return self.repository.list_all()

    def recovery_issues(self, project_id: str | None = None) -> tuple[ProjectRecoveryIssue, ...]:
        reader = getattr(self.repository, "recovery_issues", None)
        return reader(project_id) if callable(reader) else ()

    def recovery_issue(self, project_id: str) -> ProjectRecoveryIssue | None:
        return next(iter(self.recovery_issues(project_id)), None)

    def assert_writable(self, project_id: str) -> None:
        issue = self.recovery_issue(project_id)
        if issue is not None:
            raise issue.read_only_error()

    def list_updated_at_by_project_id(self) -> dict[str, datetime]:
        """Return saved project update times when the repository supports them.

        The optional capability keeps older repository test doubles and adapters
        usable while exposing existing persistence timestamps to Application.
        """
        reader = getattr(self.repository, "list_updated_at_by_project_id", None)
        if not callable(reader):
            return {}
        return reader()

    def delete(self, project_id: str) -> bool:
        return self.repository.delete(project_id)
