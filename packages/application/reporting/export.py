"""Generate, publish and audit a report from one frozen accounting record."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
import hashlib
from pathlib import Path
from typing import Protocol, runtime_checkable
from uuid import uuid4

from packages.core.models import AccountingRecord
from packages.core.reporting_model import ReportModel
from packages.core.repositories import ReportRecordUnavailableError

from ..standard_registry import StandardRegistry
from .service import build_saved_record_report


class ReportGenerationError(RuntimeError):
    """Report data or document rendering failed before file publication."""


class ReportAuditError(RuntimeError):
    """The report file was published but the audit event did not complete."""


class ReportStaging(Protocol):
    def __call__(
        self, path: Path, content: bytes, *, overwrite: bool,
    ) -> AbstractContextManager[Callable[[], None]]: ...


@runtime_checkable
class AtomicReportExportRepository(Protocol):
    def publish_report_export(
        self, record_id: str, publish_document: Callable[[], None], *,
        export_id: str, format: str, template_version: str,
        document_filename: str, document_sha256: str,
        supplementary_info: dict[str, object], actor: str,
    ) -> None: ...


@runtime_checkable
class ReportExportAuditWriter(Protocol):
    # Older integrations exposed the write port without the history read query.
    def record_report_export(
        self, record_id: str, *,
        export_id: str, format: str, template_version: str,
        document_filename: str, document_sha256: str,
        supplementary_info: dict[str, object], actor: str,
    ) -> None: ...


class ReportExportUseCase:
    def __init__(
        self,
        repository: object,
        renderer: Callable[[ReportModel], bytes],
        stage: ReportStaging,
    ):
        self.repository = repository
        self.renderer = renderer
        self.stage = stage

    def export(
        self,
        record: AccountingRecord,
        path: Path,
        *,
        overwrite: bool,
        supplementary_info: dict[str, object],
        standard_registry: StandardRegistry | None = None,
    ) -> None:
        try:
            report = build_saved_record_report(
                self.repository, record, supplementary_info=supplementary_info,
                standard_registry=standard_registry,
            )
            document = self.renderer(report)
        except ReportRecordUnavailableError:
            raise
        except Exception as error:
            raise ReportGenerationError("Word report generation failed") from error

        event = dict(
            export_id=f"report-export.{uuid4().hex}",
            format="DOCX",
            template_version=report.schema_version,
            document_filename=path.name,
            document_sha256=hashlib.sha256(document).hexdigest(),
            supplementary_info=supplementary_info,
            actor="current_user",
        )
        published = False
        try:
            with self.stage(path, document, overwrite=overwrite) as publish_document:
                def publish() -> None:
                    nonlocal published
                    publish_document()
                    published = True

                if isinstance(self.repository, AtomicReportExportRepository):
                    self.repository.publish_report_export(record.record_id, publish, **event)
                else:
                    publish()
                    if isinstance(self.repository, ReportExportAuditWriter):
                        self.repository.record_report_export(record.record_id, **event)
                    else:
                        raise RuntimeError("report export audit writer is unavailable")
        except Exception as error:
            if published:
                raise ReportAuditError("Word report audit did not complete") from error
            raise
