"""Application ports for preview and append-only formal accounting."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from typing import Any, Protocol
from uuid import uuid4

from packages.core.errors import ValidationProblem, contains_warnings
from packages.core.models import AccountingInput, AccountingRecord, CalculationResult, ParameterSnapshot, RecordStatus
from packages.core.repositories import DetailedRecordRepository, RecordRepository


class RecordRepositoryConfigurationError(ValueError):
    """A formal calculation requires a detail-capable record store."""


class RecordPersistenceError(RuntimeError):
    """A completed calculation could not become a formal record."""


class CalculationEvidence(Protocol):
    input_snapshot: AccountingInput
    standard_version: str
    effective_rule_ids: tuple[str, ...]
    raw_input_snapshot_json: str
    trace_snapshot_json: str
    provenance_snapshot_json: str
    reporting_snapshot_json: str
    report_qualification_json: str


class CalculationOutcome(Protocol):
    """A replaceable dataclass returned by a registered calculator."""

    result: CalculationResult | None
    problems: tuple[ValidationProblem, ...]
    parameter_snapshots: tuple[ParameterSnapshot, ...]
    evidence: CalculationEvidence | None
    algorithm_version: str
    record: AccountingRecord | None

    @property
    def blocked(self) -> bool: ...

    @property
    def successful(self) -> bool: ...


class Calculator(Protocol):
    def calculate(self, input_value: object, *, calculated_at: datetime | None = None) -> CalculationOutcome: ...


class FormalCalculation(Protocol):
    calculator: Calculator
    record_repository: DetailedRecordRepository

    def calculate(
        self,
        input_value: object,
        *,
        calculated_at: datetime | None = None,
        ingress_provenance: Mapping[str, object] | None = None,
    ) -> CalculationOutcome: ...


def _decode_evidence_snapshot(value: str, label: str) -> Any:
    if not isinstance(value, str):
        raise RecordPersistenceError(f"核算器未提供有效的{label}快照，未保存正式记录。")
    try:
        return json.loads(value)
    except json.JSONDecodeError as exc:
        raise RecordPersistenceError(f"{label}快照格式无效，未保存正式记录。") from exc


def _copy_ingress_provenance(value: Mapping[str, object] | None) -> dict[str, object] | None:
    """Freeze adapter evidence as JSON without float or implicit type coercion."""
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError("导入来源证据必须是JSON对象。")

    def copy(item: object) -> object:
        if item is None or type(item) in (str, int, bool):
            return item
        if isinstance(item, Mapping):
            if any(type(key) is not str for key in item):
                raise ValueError("导入来源证据字段名必须是字符串。")
            return {key: copy(child) for key, child in item.items()}
        if type(item) is list:
            return [copy(child) for child in item]
        raise ValueError("导入来源证据必须使用JSON原始类型；十进制证据请保留原始字符串。")

    return copy(value)


class FormalAccountingUseCase:
    """Persist successful Domain outcomes as append-only formal records."""

    def __init__(
        self,
        calculator: Calculator,
        record_repository: DetailedRecordRepository,
        *,
        standard_identity: tuple[str, str] | None = None,
    ) -> None:
        if calculator is None:
            raise RecordRepositoryConfigurationError("正式核算必须配置计算器。")
        if record_repository is None:
            raise RecordRepositoryConfigurationError("正式核算必须配置记录仓库。")
        create_with_details = getattr(record_repository, "create_with_details", None)
        if not callable(create_with_details):
            raise RecordRepositoryConfigurationError(
                "正式核算要求支持详细证据快照的记录仓库（create_with_details）。"
            )
        self.calculator = calculator
        self.standard_identity = standard_identity
        self.record_repository = record_repository
        self._create_with_details = create_with_details

    def review_completed_calculation(self, outcome: CalculationOutcome) -> CalculationOutcome:
        return outcome

    def calculate(
        self,
        input_value: object,
        *,
        calculated_at: datetime | None = None,
        ingress_provenance: Mapping[str, object] | None = None,
    ) -> CalculationOutcome:
        frozen_ingress = _copy_ingress_provenance(ingress_provenance)
        outcome = self.calculator.calculate(input_value, calculated_at=calculated_at)
        if outcome.blocked or not outcome.successful:
            return outcome

        evidence = outcome.evidence
        result = outcome.result
        if evidence is None or result is None:
            raise RecordPersistenceError("计算器未返回完整正式记录证据，未保存正式记录。")

        if self.standard_identity is not None and (
            evidence.input_snapshot.standard_id,
            evidence.standard_version,
        ) != self.standard_identity:
            raise RecordPersistenceError("核算结果与所选标准或版本不一致，未保存正式记录。")
        outcome = self.review_completed_calculation(outcome)
        evidence, result = outcome.evidence, outcome.result
        status = (
            RecordStatus.COMPLETED_WITH_WARNINGS
            if contains_warnings((*outcome.problems, *result.problems))
            else RecordStatus.COMPLETED
        )
        record = AccountingRecord(
            record_id=f"record.{evidence.input_snapshot.input_id}.{uuid4().hex}",
            standard_id=evidence.input_snapshot.standard_id,
            algorithm_version=outcome.algorithm_version,
            created_at=result.calculated_at,
            input_snapshot=evidence.input_snapshot,
            calculation_result=result,
            status=status,
            parameter_snapshots=outcome.parameter_snapshots,
            problems=outcome.problems,
            standard_version=evidence.standard_version,
        )

        try:
            recorded_outcome = replace(outcome, record=record)
            raw_input = _decode_evidence_snapshot(evidence.raw_input_snapshot_json, "原始输入")
            if frozen_ingress is not None:
                if not isinstance(raw_input, dict) or "ingress_provenance" in raw_input:
                    raise RecordPersistenceError("原始输入快照无法安全附加导入来源证据，未保存正式记录。")
                raw_input["ingress_provenance"] = frozen_ingress
            self._create_with_details(
                record,
                raw_input=raw_input,
                effective_rule_set=evidence.effective_rule_ids,
                trace_snapshot=_decode_evidence_snapshot(evidence.trace_snapshot_json, "计算追溯"),
                provenance_snapshot=_decode_evidence_snapshot(evidence.provenance_snapshot_json, "参数来源"),
                reporting_snapshot=_decode_evidence_snapshot(evidence.reporting_snapshot_json, "报告信息"),
                report_qualification=_decode_evidence_snapshot(evidence.report_qualification_json, "报告周期资格"),
            )
        except RecordPersistenceError:
            raise
        except Exception as exc:
            raise RecordPersistenceError(
                "计算结果未能保存为正式记录；请重试，或联系管理员检查记录存储。"
            ) from exc
        return recorded_outcome


def resolve_formal_record_repository(
    calculation_use_case: FormalCalculation | None,
    record_repository: RecordRepository | None,
) -> RecordRepository | None:
    """Use the same repository for formal calculation and record browsing."""
    if calculation_use_case is None:
        return record_repository
    bound_repository = calculation_use_case.record_repository
    if record_repository is not None and record_repository is not bound_repository:
        raise RecordRepositoryConfigurationError("正式核算与记录查看必须使用同一记录仓库。")
    return bound_repository


class PreviewAccountingUseCase:
    """Run a preview using only the pure calculator, without a record store."""

    def __init__(self, calculator: Calculator) -> None:
        self.calculator = calculator

    def calculate(
        self,
        input_value: object,
        *,
        calculated_at: datetime | None = None,
    ) -> CalculationOutcome:
        return self.calculator.calculate(input_value, calculated_at=calculated_at)
