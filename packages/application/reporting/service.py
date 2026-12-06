"""Application boundary for reports generated from immutable saved records."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Protocol, runtime_checkable

from packages.application.standard_registry import StandardRegistry
from packages.core.models import AccountingRecord
from packages.core.repositories import ReportRecordEvidence

from .model import ReportModel, build_report_model


@runtime_checkable
class ReportEvidenceRepository(Protocol):
    def get_report_evidence(self, record_id: str) -> ReportRecordEvidence: ...


def build_saved_record_report(
    repository: object,
    record: AccountingRecord,
    *,
    standard_registry: StandardRegistry | None = None,
    supplementary_info: Mapping[str, object] | None = None,
) -> ReportModel:
    """Read frozen record snapshots only; this function never invokes a calculator."""

    if isinstance(repository, ReportEvidenceRepository):
        evidence = repository.get_report_evidence(record.record_id)
    else:
        evidence = _read_legacy_evidence(repository, record)
    model = build_report_model(
        evidence.record,
        evidence.raw_input,
        evidence.trace,
        evidence.provenance,
        evidence.reporting,
        evidence.qualification,
        standard_registry=standard_registry,
        supplementary_info=supplementary_info,
        snapshot_schema_version=evidence.schema_version,
        carbon_cover=isinstance(evidence.creation, Mapping) and evidence.creation.get("word_pagination") == "compact-v1",
    )
    if isinstance(model, ReportModel) and isinstance(evidence.creation, Mapping) and evidence.creation.get("word_pagination") == "compact-v1":
        return replace(model, compact_pagination=True)
    return model


def _read_legacy_evidence(repository: object, record: AccountingRecord) -> ReportRecordEvidence:
    """Support callers exposing the historical per-snapshot reader methods."""

    def read(name: str, fallback: object = None) -> object:
        method = getattr(repository, name, None)
        if not callable(method):
            return fallback
        value = method(record.record_id)
        return fallback if value is None else value

    schema = getattr(repository, "get_snapshot_schema_version", None)
    schema_version = int(schema(record.record_id)) if callable(schema) else 0
    return ReportRecordEvidence(
        record,
        read("get_raw_input_snapshot", {}),
        read("get_trace_snapshot", {}),
        read("get_provenance_snapshot", {}),
        read("get_reporting_snapshot", {}),
        read("get_report_qualification", {}),
        read("get_creation_details", {}),
        schema_version,
    )


__all__ = ["build_saved_record_report"]
