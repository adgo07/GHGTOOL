"""Transactional SQLite adapter for immutable G07 accounting records."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, fields, is_dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Sequence
from uuid import uuid4

from packages.core.errors import DomainValidationError, IssueLevel, ValidationProblem
from packages.core.models import (
    AccountingInput,
    AccountingPeriod,
    AccountingRecord,
    ActivityData,
    ActivityDataSource,
    ActivitySourceLevel,
    CalculationLine,
    CalculationResult,
    EmissionSourceSelection,
    NationalFactorSnapshot,
    ParameterSelectionMethod,
    ParameterSnapshot,
    PeriodType,
    RecordStatus,
)
from packages.core.record_summaries import RecordSummary
from packages.core.repositories import ReportRecordEvidence, ReportRecordUnavailableError

from .sqlite import initialize_database


class RecordRepositoryError(RuntimeError):
    """Raised when the records database cannot complete a safe operation."""


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """Read-only audit evidence for one records-database action."""

    audit_id: str
    record_id: str | None
    action: str
    occurred_at: datetime
    actor: str
    details: dict[str, Any]


def _encode(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Decimal):
        return format(value, "G")
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if is_dataclass(value):
        return {field.name: _encode(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, tuple):
        return [_encode(item) for item in value]
    if isinstance(value, list):
        return [_encode(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _encode(item) for key, item in value.items()}
    return value


def _json(value: Any) -> str:
    return json.dumps(_encode(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _load_json(value: str, field: str) -> Any:
    try:
        return json.loads(value)
    except json.JSONDecodeError as exc:
        raise RecordRepositoryError(f"invalid JSON in records field {field!r}") from exc


def _datetime(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise RecordRepositoryError(f"invalid datetime in records field {field!r}") from exc
    if parsed.tzinfo is None:
        raise RecordRepositoryError(f"records field {field!r} must be timezone-aware")
    return parsed


def _created_at_sort_key(value: str) -> str:
    normalized = _datetime(value, "created_at").astimezone(timezone.utc)
    return normalized.isoformat(timespec="microseconds")


def _date(value: str, field: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise RecordRepositoryError(f"invalid date in records field {field!r}") from exc


def _problem(payload: dict[str, Any]) -> ValidationProblem:
    details = tuple((str(item[0]), str(item[1])) for item in payload.get("details", []))
    return ValidationProblem(
        code=str(payload["code"]),
        level=IssueLevel(str(payload["level"])),
        message=str(payload["message"]),
        field_id=payload.get("field_id"),
        details=details,
    )


def _period(payload: dict[str, Any]) -> AccountingPeriod:
    return AccountingPeriod(
        period_type=PeriodType(str(payload["period_type"])),
        start=_date(str(payload["start"]), "period.start"),
        end=_date(str(payload["end"]), "period.end"),
    )


def _input(payload: dict[str, Any]) -> AccountingInput:
    return AccountingInput(
        input_id=str(payload["input_id"]),
        standard_id=str(payload["standard_id"]),
        period=_period(payload["period"]),
        enterprise_name=payload.get("enterprise_name"),
        boundary_component_ids=tuple(str(item) for item in payload.get("boundary_component_ids", [])),
        emission_sources=tuple(
            EmissionSourceSelection(str(item["source_id"]), bool(item["included"]))
            for item in payload.get("emission_sources", [])
        ),
        activities=tuple(
            ActivityData(
                activity_id=str(item["activity_id"]),
                value=item["value"],
                unit=str(item["unit"]),
                source_type=ActivityDataSource(str(item["source_type"])),
                source_reference=item.get("source_reference"),
                source_level=ActivitySourceLevel(str(item.get("source_level", ActivitySourceLevel.PRIMARY.value))),
            )
            for item in payload.get("activities", [])
        ),
    )


def _result(payload: dict[str, Any]) -> CalculationResult:
    return CalculationResult(
        result_id=str(payload["result_id"]),
        standard_id=str(payload["standard_id"]),
        algorithm_version=str(payload["algorithm_version"]),
        lines=tuple(
            CalculationLine(
                line_id=str(item["line_id"]),
                emission_source_id=str(item["emission_source_id"]),
                greenhouse_gas_id=str(item["greenhouse_gas_id"]),
                amount=item["amount"],
                unit=str(item["unit"]),
            )
            for item in payload.get("lines", [])
        ),
        total_amount=payload["total_amount"],
        total_unit=str(payload["total_unit"]),
        calculated_at=_datetime(str(payload["calculated_at"]), "calculation.calculated_at"),
        problems=tuple(_problem(item) for item in payload.get("problems", [])),
    )


def _parameter_snapshot(payload: dict[str, Any]) -> ParameterSnapshot:
    national_data = payload.get("national_factor")
    national_factor = None
    if national_data is not None:
        published_at = national_data.get("published_at")
        national_factor = NationalFactorSnapshot(
            **{**national_data, "published_at": date.fromisoformat(published_at) if published_at else None},
        )
    return ParameterSnapshot(
        snapshot_id=str(payload["snapshot_id"]),
        parameter_id=str(payload["parameter_id"]),
        factor_id=payload.get("factor_id"),
        value_used=payload["value_used"],
        unit_used=str(payload["unit_used"]),
        source_id=payload.get("source_id"),
        source_version=payload.get("source_version"),
        selection_method=ParameterSelectionMethod(str(payload["selection_method"])),
        selection_reason=str(payload["selection_reason"]),
        standard_id=str(payload["standard_id"]),
        snapshot_at=_datetime(str(payload["snapshot_at"]), "parameter.snapshot_at"),
        factor_version=payload.get("factor_version"),
        source_location=payload.get("source_location"),
        factor_year=payload.get("factor_year"),
        detail_id=payload.get("detail_id"),
        evidence_ref_ids=tuple(str(item) for item in payload.get("evidence_ref_ids", [])),
        national_factor=national_factor,
    )


def _record_payload(record: AccountingRecord) -> dict[str, Any]:
    return {
        "input_snapshot": _encode(record.input_snapshot),
        "calculation_result": _encode(record.calculation_result),
        "parameter_snapshots": _encode(record.parameter_snapshots),
        "problems": _encode(record.problems),
    }


def _record_from_payload(payload: dict[str, Any]) -> AccountingRecord:
    return AccountingRecord(
        record_id=str(payload["record_id"]),
        standard_id=str(payload["standard_id"]),
        algorithm_version=str(payload["algorithm_version"]),
        created_at=_datetime(str(payload["created_at"]), "record.created_at"),
        input_snapshot=_input(payload["input_snapshot"]),
        calculation_result=_result(payload["calculation_result"]),
        status=RecordStatus(str(payload["status"])),
        parameter_snapshots=tuple(_parameter_snapshot(item) for item in payload.get("parameter_snapshots", [])),
        problems=tuple(_problem(item) for item in payload.get("problems", [])),
        standard_version=payload.get("standard_version"),
    )


class SQLiteRecordRepository:
    """Store immutable successful records in records.sqlite with soft deletion."""

    def __init__(
        self,
        path: str | Path,
        *,
        app_version: str = "1.1.0",
        data_version: str = "not_applicable",
    ) -> None:
        self.path = initialize_database(
            path,
            "records",
            app_version=app_version,
            data_version=data_version,
            deterministic=True,
        )
        self._revision = 0

    @property
    def revision(self) -> int:
        """In-process change token for optional list-view cache invalidation."""

        return self._revision

    @property
    def change_token(self) -> tuple[object, ...]:
        """Detect committed writes made by this or another repository instance."""

        def file_state(path: Path) -> tuple[int, int] | None:
            try:
                stat = path.stat()
            except OSError:
                return None
            return stat.st_mtime_ns, stat.st_size

        database_path = Path(self.path)
        return (
            self._revision,
            file_state(database_path),
            file_state(database_path.with_name(database_path.name + "-wal")),
            file_state(database_path.with_name(database_path.name + "-journal")),
        )

    def _connection(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @staticmethod
    def _warnings(record: AccountingRecord) -> tuple[ValidationProblem, ...]:
        return tuple(
            problem
            for problem in (*record.problems, *record.calculation_result.problems)
            if problem.level is IssueLevel.WARNING
        )

    def create(self, record: AccountingRecord) -> None:
        self.create_with_details(record)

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
        payload = _record_payload(record)
        raw_snapshot = _encode(raw_input if raw_input is not None else record.input_snapshot)
        rule_snapshot = {
            "rule_ids": sorted({str(rule_id) for rule_id in effective_rule_set}),
            "parameter_snapshot_ids": [item.snapshot_id for item in record.parameter_snapshots],
        }
        warnings = self._warnings(record)
        connection = self._connection()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "INSERT INTO accounting_records ("
                "record_id, status, created_at, standard_id, standard_version, algorithm_version, "
                "input_snapshot_json, calculation_snapshot_json, parameter_snapshot_json, warnings_json, "
                "raw_input_snapshot_json, effective_rule_set_json, trace_snapshot_json, "
                "provenance_snapshot_json, reporting_snapshot_json, report_qualification_json"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record.record_id,
                    record.status.value,
                    record.created_at.isoformat(),
                    record.standard_id,
                    record.standard_version or "",
                    record.algorithm_version,
                    _json(payload["input_snapshot"]),
                    _json(payload["calculation_result"] | {"record_problems": payload["problems"]}),
                    _json(payload["parameter_snapshots"]),
                    _json(warnings),
                    _json(raw_snapshot),
                    _json(rule_snapshot),
                    _json(trace_snapshot or {}),
                    _json(provenance_snapshot or {}),
                    _json(reporting_snapshot or {}),
                    _json(report_qualification or {}),
                ),
            )
            connection.execute(
                "INSERT INTO audit_log (audit_id, record_id, action, occurred_at, actor, details_json) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    f"audit.{uuid4().hex}",
                    record.record_id,
                    "CREATE",
                    record.created_at.isoformat(),
                    "system",
                    _json({
                        "status": record.status.value,
                        "standard_id": record.standard_id,
                        "standard_version": record.standard_version,
                        "parameter_snapshot_count": len(record.parameter_snapshots),
                        "word_pagination": "compact-v1",
                    }),
                ),
            )
            connection.commit()
            self._revision += 1
        except sqlite3.IntegrityError as exc:
            connection.rollback()
            if "accounting_records.record_id" in str(exc) or "UNIQUE constraint failed" in str(exc):
                raise DomainValidationError(f"record already exists: {record.record_id}") from exc
            raise RecordRepositoryError(f"record transaction rejected: {exc}") from exc
        except sqlite3.Error as exc:
            connection.rollback()
            raise RecordRepositoryError(f"record transaction failed: {exc}") from exc
        finally:
            connection.close()

    def get(self, record_id: str) -> AccountingRecord | None:
        connection = self._connection()
        try:
            row = connection.execute(
                "SELECT status, created_at, standard_id, standard_version, algorithm_version, input_snapshot_json, "
                "calculation_snapshot_json, parameter_snapshot_json "
                "FROM accounting_records WHERE record_id = ? AND deleted_at IS NULL",
                (record_id,),
            ).fetchone()
        finally:
            connection.close()
        if row is None:
            return None
        return self._decode_record(record_id, row)

    @staticmethod
    def _decode_record(record_id: str, row: sqlite3.Row) -> AccountingRecord:
        input_payload = _load_json(row["input_snapshot_json"], "input_snapshot_json")
        calculation_payload = _load_json(row["calculation_snapshot_json"], "calculation_snapshot_json")
        problems = calculation_payload.pop("record_problems", [])
        payload = {
            "record_id": record_id,
            "standard_id": str(row["standard_id"]),
            "standard_version": str(row["standard_version"]) or None,
            "algorithm_version": str(row["algorithm_version"]),
            "created_at": str(row["created_at"]),
            "input_snapshot": input_payload,
            "calculation_result": calculation_payload,
            "status": str(row["status"]),
            "parameter_snapshots": _load_json(row["parameter_snapshot_json"], "parameter_snapshot_json"),
            "problems": problems,
        }
        return _record_from_payload(payload)

    def get_report_evidence(self, record_id: str) -> ReportRecordEvidence:
        """Read all immutable report evidence together from the same active row."""
        connection = self._connection()
        try:
            row = connection.execute(
                "SELECT accounting_records.*, "
                "(SELECT details_json FROM audit_log WHERE audit_log.record_id = accounting_records.record_id "
                "AND action = 'CREATE' ORDER BY rowid LIMIT 1) AS creation_details_json "
                "FROM accounting_records WHERE record_id = ? AND deleted_at IS NULL",
                (record_id,),
            ).fetchone()
        finally:
            connection.close()
        if row is None:
            raise ReportRecordUnavailableError(record_id)

        raw = _load_json(row["raw_input_snapshot_json"], "raw_input_snapshot_json")
        return ReportRecordEvidence(
            self._decode_record(record_id, row),
            raw if isinstance(raw, dict) else {"value": raw},
            _load_json(row["trace_snapshot_json"], "trace_snapshot_json") or {},
            _load_json(row["provenance_snapshot_json"], "provenance_snapshot_json") or {},
            _load_json(row["reporting_snapshot_json"], "reporting_snapshot_json") or {},
            _load_json(row["report_qualification_json"], "report_qualification_json") or {},
            _load_json(row["creation_details_json"], "audit.details_json") if row["creation_details_json"] is not None else {},
            self._snapshot_schema_version(row),
        )

    def list_summaries(self, limit: int | None = None) -> tuple[RecordSummary, ...]:
        """Read list fields in one SQLite query without decoding immutable snapshots."""

        if limit is not None and (not isinstance(limit, int) or isinstance(limit, bool) or limit < 0):
            raise ValueError("summary limit must be a non-negative integer or None")
        columns = (
            "record_id, status, created_at, standard_id, standard_version, "
            "json_extract(input_snapshot_json, '$.enterprise_name') AS enterprise_name, "
            "json_extract(input_snapshot_json, '$.boundary_component_ids') AS boundary_components, "
            "CASE WHEN json_valid(reporting_snapshot_json) THEN "
            "json_extract(reporting_snapshot_json, '$.boundary_description') END AS scope_description, "
            "CASE WHEN json_valid(reporting_snapshot_json) THEN "
            "json_extract(reporting_snapshot_json, '$.social_credit_code') END AS credit_code, "
            "json_extract(input_snapshot_json, '$.period.period_type') AS period_type, "
            "json_extract(input_snapshot_json, '$.period.start') AS period_start, "
            "json_extract(input_snapshot_json, '$.period.end') AS period_end, "
            "json_extract(calculation_snapshot_json, '$.total_amount') AS total_amount, "
            "json_extract(calculation_snapshot_json, '$.total_unit') AS total_unit"
        )
        sql = (
            f"SELECT {columns} FROM accounting_records "
            "WHERE deleted_at IS NULL "
            "ORDER BY utc_created_at_sort_key(created_at) DESC, record_id DESC"
        )
        parameters: tuple[object, ...] = ()
        if limit is not None:
            sql += " LIMIT ?"
            parameters = (limit,)
        connection = self._connection()
        connection.create_function(
            "utc_created_at_sort_key", 1, _created_at_sort_key, deterministic=True
        )
        try:
            rows = connection.execute(sql, parameters).fetchall()
        except sqlite3.Error as exc:
            raise RecordRepositoryError(f"record summaries could not be read: {exc}") from exc
        finally:
            connection.close()
        try:
            return tuple(
                RecordSummary(
                    record_id=str(row["record_id"]),
                    standard_id=str(row["standard_id"]),
                    standard_version=str(row["standard_version"]) or None,
                    created_at=_datetime(str(row["created_at"]), "created_at"),
                    enterprise_name=(
                        str(row["enterprise_name"]) if row["enterprise_name"] is not None else None
                    ),
                    boundary_component_ids=tuple(json.loads(row["boundary_components"] or "[]")),
                    boundary_description=row["scope_description"] or "",
                    social_credit_code=row["credit_code"] or "",
                    period_type=PeriodType(str(row["period_type"])),
                    period_start=_date(str(row["period_start"]), "period.start"),
                    period_end=_date(str(row["period_end"]), "period.end"),
                    total_amount=Decimal(str(row["total_amount"])),
                    total_unit=str(row["total_unit"]),
                    status=RecordStatus(str(row["status"])),
                )
                for row in rows
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise RecordRepositoryError("record summary fields are invalid") from exc

    def list_all(self) -> tuple[AccountingRecord, ...]:
        connection = self._connection()
        try:
            rows = connection.execute(
                "SELECT record_id FROM accounting_records "
                "WHERE deleted_at IS NULL ORDER BY created_at DESC, record_id DESC"
            ).fetchall()
        finally:
            connection.close()
        records = tuple(record for row in rows if (record := self.get(str(row["record_id"]))) is not None)
        return records

    def get_raw_input_snapshot(self, record_id: str) -> dict[str, Any] | None:
        connection = self._connection()
        try:
            row = connection.execute(
                "SELECT raw_input_snapshot_json FROM accounting_records "
                "WHERE record_id = ? AND deleted_at IS NULL",
                (record_id,),
            ).fetchone()
        finally:
            connection.close()
        if row is None:
            return None
        value = _load_json(row["raw_input_snapshot_json"], "raw_input_snapshot_json")
        return value if isinstance(value, dict) else {"value": value}

    def get_effective_rule_set(self, record_id: str) -> dict[str, Any] | None:
        """Return the immutable effective-rule snapshot for one active record."""

        connection = self._connection()
        try:
            row = connection.execute(
                "SELECT effective_rule_set_json FROM accounting_records "
                "WHERE record_id = ? AND deleted_at IS NULL",
                (record_id,),
            ).fetchone()
        finally:
            connection.close()
        if row is None:
            return None
        value = _load_json(row["effective_rule_set_json"], "effective_rule_set_json")
        return value if isinstance(value, dict) else {"value": value}

    def _get_snapshot(self, record_id: str, column: str) -> object | None:
        allowed = {
            "trace_snapshot_json", "provenance_snapshot_json", "reporting_snapshot_json",
            "report_qualification_json",
        }
        if column not in allowed:
            raise ValueError("unsupported record snapshot")
        connection = self._connection()
        try:
            row = connection.execute(
                f"SELECT {column} FROM accounting_records WHERE record_id = ? AND deleted_at IS NULL",
                (record_id,),
            ).fetchone()
        finally:
            connection.close()
        if row is None:
            return None
        value = _load_json(row[column], column)
        return {} if value is None else value

    def get_trace_snapshot(self, record_id: str) -> object | None:
        return self._get_snapshot(record_id, "trace_snapshot_json")

    def get_provenance_snapshot(self, record_id: str) -> object | None:
        return self._get_snapshot(record_id, "provenance_snapshot_json")

    def get_reporting_snapshot(self, record_id: str) -> object | None:
        return self._get_snapshot(record_id, "reporting_snapshot_json")

    def get_report_qualification(self, record_id: str) -> object | None:
        return self._get_snapshot(record_id, "report_qualification_json")

    def get_latest_report_export_supplementary(self, record_id: str) -> dict[str, Any]:
        """Load user-entered report details from the latest append-only export event."""

        connection = self._connection()
        try:
            row = connection.execute(
                "SELECT supplementary_json FROM report_export_history "
                "WHERE record_id = ? ORDER BY rowid DESC LIMIT 1",
                (record_id,),
            ).fetchone()
        finally:
            connection.close()
        if row is None:
            return {}
        value = _load_json(row["supplementary_json"], "report_export_history.supplementary_json")
        return value if isinstance(value, dict) else {}

    def record_report_export(
        self,
        record_id: str,
        *,
        export_id: str,
        format: str = "DOCX",
        template_version: str = "1.0.0",
        document_filename: str,
        document_sha256: str,
        supplementary_info: dict[str, object],
        actor: str = "current_user",
        publish_document: Callable[[], None] | None = None,
    ) -> None:
        """Append report-export information separately from immutable record snapshots."""

        if not export_id.strip() or not format.strip() or not template_version.strip() or not document_filename.strip() or not actor.strip():
            raise DomainValidationError("report export identity, filename and actor are required")
        digest = document_sha256.strip().upper()
        if len(digest) != 64 or any(character not in "0123456789ABCDEF" for character in digest):
            raise DomainValidationError("report export document SHA-256 must be 64 hexadecimal characters")
        from packages.application.reporting.supplementary import (
            CARBON_DESCRIPTION_FIELDS, CEMENT_REPORT_FIELDS, EXPORT_EVIDENCE_FIELDS, IDENTITY_APPENDIX_FIELDS, SUPPLEMENTARY_FIELDS,
        )
        allowed = {key for key, _ in (
            *SUPPLEMENTARY_FIELDS, *CARBON_DESCRIPTION_FIELDS, *CEMENT_REPORT_FIELDS, *IDENTITY_APPENDIX_FIELDS, *EXPORT_EVIDENCE_FIELDS,
        )}
        allowed.update(("prepared_on", "supplementary_note"))
        if any(key not in allowed for key in supplementary_info):
            raise DomainValidationError("report export contains unsupported supplementary fields")
        connection = self._connection()
        try:
            connection.execute("BEGIN IMMEDIATE")
            exists = connection.execute(
                "SELECT 1 FROM accounting_records WHERE record_id = ? AND deleted_at IS NULL",
                (record_id,),
            ).fetchone()
            if exists is None:
                raise ReportRecordUnavailableError(record_id)
            if publish_document is not None:
                publish_document()
            occurred_at = datetime.now(timezone.utc).isoformat()
            connection.execute(
                "INSERT INTO report_export_history "
                "(export_id, record_id, exported_at, actor, format, template_version, document_filename, document_sha256, supplementary_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (export_id, record_id, occurred_at, actor.strip(), format.strip().upper(), template_version.strip(), document_filename.strip(), digest, _json(supplementary_info)),
            )
            connection.execute(
                "INSERT INTO audit_log (audit_id, record_id, action, occurred_at, actor, details_json) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    f"audit.{uuid4().hex}", record_id, "REPORT_EXPORT", occurred_at, actor.strip(),
                    _json({"export_id": export_id, "format": format.strip().upper(), "template_version": template_version.strip(), "document_filename": document_filename.strip(), "document_sha256": digest}),
                ),
            )
            connection.commit()
        except sqlite3.Error as exc:
            connection.rollback()
            raise RecordRepositoryError(f"report export history could not be recorded: {exc}") from exc
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def publish_report_export(self, record_id: str, publish_document: Callable[[], None], **event: Any) -> None:
        """Publish prepared bytes and append audit while holding the deletion lock."""
        self.record_report_export(record_id, publish_document=publish_document, **event)

    def get_creation_details(self, record_id: str) -> dict[str, object]:
        connection = self._connection()
        try:
            row = connection.execute(
                "SELECT details_json FROM audit_log WHERE record_id = ? AND action = 'CREATE' ORDER BY rowid LIMIT 1",
                (record_id,),
            ).fetchone()
        finally:
            connection.close()
        details = _load_json(row["details_json"], "audit.details_json") if row else {}
        return details if isinstance(details, dict) else {}

    def get_snapshot_schema_version(self, record_id: str) -> int:
        """Return 1 when this record contains post-RS02-A detail snapshots."""

        connection = self._connection()
        try:
            row = connection.execute(
                "SELECT input_snapshot_json, raw_input_snapshot_json, trace_snapshot_json, "
                "provenance_snapshot_json, reporting_snapshot_json, report_qualification_json "
                "FROM accounting_records WHERE record_id = ? AND deleted_at IS NULL",
                (record_id,),
            ).fetchone()
        finally:
            connection.close()
        if row is None:
            return 0
        return self._snapshot_schema_version(row)

    @staticmethod
    def _snapshot_schema_version(row: sqlite3.Row) -> int:
        raw_input = row["raw_input_snapshot_json"]
        if raw_input not in (None, "", "{}"):
            try:
                raw_value = _load_json(raw_input, "raw_input_snapshot_json")
                input_value = _load_json(row["input_snapshot_json"], "input_snapshot_json")
            except RecordRepositoryError:
                return 1
            if raw_value not in (None, {}) and raw_value != input_value:
                return 1
        for column in (
            "trace_snapshot_json", "provenance_snapshot_json", "reporting_snapshot_json",
            "report_qualification_json",
        ):
            try:
                value = _load_json(row[column], column)
            except RecordRepositoryError:
                return 1
            if value not in (None, {}):
                return 1
        return 0

    def delete(self, record_id: str, *, actor: str, reason: str) -> bool:
        if not isinstance(actor, str) or not actor.strip():
            raise DomainValidationError("delete actor is required")
        if not isinstance(reason, str) or not reason.strip():
            raise DomainValidationError("delete reason is required")
        connection = self._connection()
        try:
            connection.execute("BEGIN IMMEDIATE")
            occurred_at = datetime.now(timezone.utc).isoformat()
            row = connection.execute(
                "SELECT status, standard_id FROM accounting_records "
                "WHERE record_id = ? AND deleted_at IS NULL",
                (record_id,),
            ).fetchone()
            if row is None:
                connection.rollback()
                return False
            connection.execute(
                "UPDATE accounting_records SET deleted_at = ?, deleted_by = ?, deleted_reason = ? "
                "WHERE record_id = ? AND deleted_at IS NULL",
                (occurred_at, actor.strip(), reason.strip(), record_id),
            )
            connection.execute(
                "INSERT INTO audit_log (audit_id, record_id, action, occurred_at, actor, details_json) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    f"audit.{uuid4().hex}",
                    record_id,
                    "DELETE",
                    occurred_at,
                    actor.strip(),
                    _json({
                        "reason": reason.strip(),
                        "status_before_delete": row["status"],
                        "standard_id": row["standard_id"],
                    }),
                ),
            )
            connection.commit()
            self._revision += 1
            return True
        except sqlite3.Error as exc:
            connection.rollback()
            raise RecordRepositoryError(f"record deletion failed: {exc}") from exc
        finally:
            connection.close()

    def list_audit(self, record_id: str | None = None) -> tuple[AuditEntry, ...]:
        connection = self._connection()
        try:
            if record_id is None:
                rows = connection.execute(
                    "SELECT audit_id, record_id, action, occurred_at, actor, details_json "
                    "FROM audit_log ORDER BY rowid"
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT audit_id, record_id, action, occurred_at, actor, details_json "
                    "FROM audit_log WHERE record_id = ? ORDER BY rowid",
                    (record_id,),
                ).fetchall()
        finally:
            connection.close()
        result: list[AuditEntry] = []
        for row in rows:
            details = _load_json(row["details_json"], "audit.details_json")
            result.append(
                AuditEntry(
                    audit_id=str(row["audit_id"]),
                    record_id=row["record_id"],
                    action=str(row["action"]),
                    occurred_at=_datetime(str(row["occurred_at"]), "audit.occurred_at"),
                    actor=str(row["actor"]),
                    details=details if isinstance(details, dict) else {"value": details},
                )
            )
        return tuple(result)


__all__ = ["AuditEntry", "RecordRepositoryError", "SQLiteRecordRepository"]
