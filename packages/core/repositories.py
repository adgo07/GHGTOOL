"""Repository contracts with no persistence implementation dependency."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from .models import AccountingRecord, Factor, Parameter, Settings, Standard
from .record_summaries import RecordSummary
from .rules import RuleDefinition


@runtime_checkable
class StandardRepository(Protocol):
    def get(self, standard_id: str) -> Standard | None:
        """Return one immutable standard version by stable ID."""

    def list_all(self) -> Sequence[Standard]:
        """Return available standard versions."""


@runtime_checkable
class ParameterRepository(Protocol):
    def get_parameter(self, parameter_id: str) -> Parameter | None:
        """Return a parameter definition by stable ID."""

    def get_factor(self, factor_id: str) -> Factor | None:
        """Return one factor value by stable ID."""

    def list_factors(self, parameter_id: str) -> Sequence[Factor]:
        """Return factor versions associated with one parameter."""


@runtime_checkable
class RecordRepository(Protocol):
    def create(self, record: AccountingRecord) -> None:
        """Create one immutable successful record; updates are not part of this contract."""

    def get(self, record_id: str) -> AccountingRecord | None:
        """Return a record by stable ID."""

    def list_all(self) -> Sequence[AccountingRecord]:
        """Return records in repository-defined order."""


@runtime_checkable
class RecordSummaryRepository(Protocol):
    """Optional lightweight read path for list projections."""

    def list_summaries(self, limit: int | None = None) -> Sequence[RecordSummary]:
        """Return newest active record summaries without loading full snapshots."""


class RecordLifecycleRepository(Protocol):
    """Optional record-store lifecycle operations owned by the application edge."""

    def delete(self, record_id: str, *, actor: str, reason: str) -> bool:
        """Soft-delete one record and append an audit entry."""

    def list_audit(self, record_id: str | None = None) -> Sequence[object]:
        """Return audit entries for one record or the whole record store."""


class ReportRecordUnavailableError(LookupError):
    """The selected record is no longer available for report export."""


@dataclass(frozen=True, slots=True)
class ReportRecordEvidence:
    record: AccountingRecord
    raw_input: object
    trace: object
    provenance: object
    reporting: object
    qualification: object
    creation: object
    schema_version: int


@runtime_checkable
class ReportExportHistoryRepository(Protocol):
    """Append-only supplementary information for Word exports of saved records."""

    def get_latest_report_export_supplementary(self, record_id: str) -> dict[str, object]:
        """Return supplementary fields used by the most recent successful export."""

    def record_report_export(
        self,
        record_id: str,
        *,
        export_id: str,
        format: str,
        template_version: str,
        document_filename: str,
        document_sha256: str,
        supplementary_info: dict[str, object],
        actor: str = "current_user",
    ) -> None:
        """Append one successful report export event without changing its record."""


@runtime_checkable
class SettingsRepository(Protocol):
    def load(self) -> Settings:
        """Load user settings from the implementation-selected store."""

    def save(self, settings: Settings) -> None:
        """Persist user settings without exposing storage details to Domain."""


@runtime_checkable
class RuleRepository(Protocol):
    def list_rules(self, standard_id: str | None = None) -> Sequence[RuleDefinition]:
        """Return immutable common/industry rules, optionally scoped to a standard."""


@runtime_checkable
class DetailedRecordRepository(RecordRepository, Protocol):
    """Append immutable records together with their versioned evidence snapshots."""

    def create_with_details(
        self,
        record: AccountingRecord,
        *,
        raw_input: object | None = None,
        effective_rule_set: Sequence[str] = (),
        trace_snapshot: object | None = None,
        provenance_snapshot: object | None = None,
        reporting_snapshot: object | None = None,
        report_qualification: object | None = None,
    ) -> None:
        """Atomically append one record and all of its immutable evidence."""
