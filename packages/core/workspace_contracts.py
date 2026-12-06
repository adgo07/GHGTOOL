"""Local project workspace models and repository interfaces."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Protocol

LEGACY_PROJECT_STANDARD = ("gbt_32151_34_2024", "2024")


class ProjectWorkspaceRepositoryError(RuntimeError):
    """Raised when a project workspace cannot be safely read or written."""


class ProjectWorkspaceDataError(ProjectWorkspaceRepositoryError):
    """Saved project content could not be decoded."""


class ProjectWorkspaceConflictError(ProjectWorkspaceRepositoryError):
    """The requested change started from a different saved project revision."""


class ProjectWorkspaceReadOnlyError(ProjectWorkspaceRepositoryError):
    """A project requires recovery before it can accept changes."""


@dataclass(frozen=True, slots=True)
class ProjectRecoveryIssue:
    project_id: str
    record_id: str
    unit_id: str
    detail: str

    def read_only_error(self) -> ProjectWorkspaceReadOnlyError:
        return ProjectWorkspaceReadOnlyError("该项目有待恢复的核算记录关联，恢复完成前仅可查看。")


class ProjectRecordAssociationError(ProjectWorkspaceRepositoryError):
    """Describe which part of a successful record's project link needs recovery."""

    def __init__(
        self,
        message: str,
        *,
        recovery_pending: bool,
        association_saved: bool,
        target_unavailable: bool = False,
    ) -> None:
        super().__init__(message)
        self.recovery_pending = recovery_pending
        self.association_saved = association_saved
        self.target_unavailable = target_unavailable
        self.persisted_workspace: ProjectWorkspace | None = None


class AccountingUnitType(str, Enum):
    WHOLE_SITE = "WHOLE_SITE"
    PROCESS = "PROCESS"
    OTHER = "OTHER"


@dataclass(frozen=True, slots=True)
class InputDraft:
    """Versioned, incomplete business data in the local project format."""

    version: int
    payload: dict[str, object]

    def __post_init__(self) -> None:
        if type(self.version) is not int or self.version < 1:
            raise ValueError("draft version must be a positive integer")
        if not isinstance(self.payload, dict):
            raise ValueError("draft payload must be an object")


@dataclass(frozen=True, slots=True)
class AccountingUnitWorkspace:
    unit_id: str
    name: str
    unit_type: AccountingUnitType
    position: int
    form_state: dict[str, object]
    result_snapshot: dict[str, object] | None = None
    record_ids: tuple[str, ...] = ()
    input_fingerprint: str | None = None
    canonical_input: object | None = None
    ingress_provenance: dict[str, object] | None = None
    portable_draft: InputDraft | None = None  # Existing local persistence field name.

    def __post_init__(self) -> None:
        if not self.unit_id.strip() or not self.name.strip():
            raise ValueError("accounting unit identifier and name are required")
        if not isinstance(self.unit_type, AccountingUnitType):
            raise ValueError("unit_type must be an AccountingUnitType")
        if self.position < 0:
            raise ValueError("unit position must not be negative")
        if not isinstance(self.form_state, dict):
            raise ValueError("form_state must be an object")
        if self.result_snapshot is not None and not isinstance(self.result_snapshot, dict):
            raise ValueError("result_snapshot must be an object or None")
        if self.portable_draft is not None and not isinstance(self.portable_draft, InputDraft):
            raise ValueError("portable_draft must be an InputDraft or None")
        if self.ingress_provenance is not None and not isinstance(self.ingress_provenance, dict):
            raise ValueError("ingress_provenance must be an object or None")
        if len(set(self.record_ids)) != len(self.record_ids):
            raise ValueError("record identifiers must be unique within a unit")


@dataclass(frozen=True, slots=True)
class ProjectWorkspace:
    project_id: str
    name: str
    active_unit_id: str
    units: tuple[AccountingUnitWorkspace, ...]
    standard_id: str = LEGACY_PROJECT_STANDARD[0]
    standard_version: str = LEGACY_PROJECT_STANDARD[1]
    revision: int | None = field(default=None, compare=False)

    @property
    def standard_identity(self) -> tuple[str, str]:
        return self.standard_id, self.standard_version

    def __post_init__(self) -> None:
        if not self.project_id.strip() or not self.name.strip():
            raise ValueError("project identifier and name are required")
        if any(type(part) is not str or not part.strip() for part in self.standard_identity):
            raise ValueError("project standard and standard version are required")
        if self.revision is not None and (type(self.revision) is not int or self.revision < 0):
            raise ValueError("project revision must be a nonnegative integer")
        if not self.units:
            raise ValueError("a project must contain at least one accounting unit")
        ids = [unit.unit_id for unit in self.units]
        if len(set(ids)) != len(ids):
            raise ValueError("accounting unit identifiers must be unique")
        if self.active_unit_id not in ids:
            raise ValueError("active unit must belong to the project")


class ProjectWorkspaceRepository(Protocol):
    def save(self, workspace: ProjectWorkspace) -> ProjectWorkspace | None: ...
    def save_after_record(self, workspace: ProjectWorkspace, record_id: str) -> ProjectWorkspace | None: ...
    def get(self, project_id: str) -> ProjectWorkspace | None: ...
    def list_all(self) -> tuple[ProjectWorkspace, ...]: ...
    def delete(self, project_id: str) -> bool: ...


class ProjectWorkspaceTimestampRepository(Protocol):
    """Optional read-only timestamp query for repositories that expose one."""

    def list_updated_at_by_project_id(self) -> dict[str, datetime]: ...
