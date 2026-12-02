"""Application-level read services for the G04 catalog screens."""

from __future__ import annotations

from collections.abc import Iterable
from contextlib import nullcontext
from dataclasses import asdict, is_dataclass
from datetime import date
from decimal import Decimal
from enum import Enum
import hashlib
import json
import re
import unicodedata

from .standard_registry import StandardRegistry
from packages.core.models import NationalFactorSnapshot, OfficialStatus, ParameterType, ReviewStatus, SourceType, ValueType
from packages.core.parameter_resolution import OFFICIAL_ELECTRICITY_PARAMETER_IDS
from packages.standards.national_default_factors import (
    CARBON_MATERIAL_PROCESS_DEFAULTS, national_factor_binding_history, national_factor_reference_view,
)
from packages.standards.catalog import (
    CatalogRepository,
    EmptyCatalogRepository,
    CatalogStatus,
    CatalogValueCategory,
    FactorCatalogRecord,
    ParameterFactorResult,
    ParameterViewMode,
    ReferenceDataAssetCatalogRecord,
    ReferenceDataBindingCatalogRecord,
    SourceTableCatalogRecord,
    SourceCatalogRecord,
    StandardCatalogRecord,
    StandardDetail,
    SubjectCatalogRecord,
)


STANDARD_STATUS_LABELS = {
    CatalogStatus.CURRENT: "现行",
    CatalogStatus.UPCOMING: "即将实施",
    CatalogStatus.ABOLISHED: "已废止",
    CatalogStatus.UNKNOWN: "待核对",
}

SOURCE_TYPE_LABELS = {
    SourceType.OFFICIAL_STANDARD: "国家标准",
    SourceType.GOVERNMENT_PUBLICATION: "部门公告",
    SourceType.SCIENTIFIC_REFERENCE: "科学参考",
    SourceType.OTHER: "其他权威来源",
}

REVIEW_STATUS_LABELS = {
    ReviewStatus.VERIFIED: "已核对",
    ReviewStatus.VERIFIED_WITH_INTERPRETATION: "已核对（含规则解释）",
    ReviewStatus.PENDING_SOURCE: "待核对来源",
    ReviewStatus.DEPRECATED: "已弃用",
}

PARAMETER_TYPE_LABELS = {
    ParameterType.EMISSION_FACTOR: "排放因子",
    ParameterType.GWP: "全球变暖潜势",
    ParameterType.LOWER_HEATING_VALUE: "低位发热量",
    ParameterType.CARBON_CONTENT_PER_HEAT: "单位热值含碳量",
    ParameterType.OXIDATION_RATE: "碳氧化率",
    ParameterType.COMPOSITION: "组分/含量",
    ParameterType.PROCESS_CO2_FACTOR: "过程 CO₂ 因子",
    ParameterType.ELECTRICITY_EMISSION_FACTOR: "电力排放因子",
    ParameterType.HEAT_EMISSION_FACTOR: "热力排放因子",
    ParameterType.PROCESS_DEFAULT_PARAMETER: "行业过程缺省参数",
    ParameterType.STEAM_ENTHALPY: "蒸汽焓值",
    ParameterType.SYSTEM_CONVERSION: "系统换算",
}

VALUE_TYPE_LABELS = {
    ValueType.STANDARD_SPECIFIED: "标准直接规定",
    ValueType.STANDARD_DEFAULT: "标准缺省值",
    ValueType.GOVERNMENT_PUBLISHED: "政府发布值",
    ValueType.SCIENTIFIC_REFERENCE: "科学参考值",
    ValueType.MEASURED: "实测值",
    ValueType.DERIVED: "派生值",
    ValueType.SYSTEM_CONSTANT: "系统常数",
    ValueType.HISTORICAL: "历史值",
}

VALUE_CATEGORY_LABELS = {
    CatalogValueCategory.RECOMMENDED: "推荐值（标准缺省）",
    CatalogValueCategory.OTHER_APPLICABLE: "其他适用值",
    CatalogValueCategory.HISTORICAL: "历史值",
}


def is_retired_default(parameter_id: str, value_type: ValueType) -> bool:
    if parameter_id in OFFICIAL_ELECTRICITY_PARAMETER_IDS:
        return value_type is ValueType.GOVERNMENT_PUBLISHED
    return value_type is ValueType.STANDARD_DEFAULT and (
        parameter_id in CARBON_MATERIAL_PROCESS_DEFAULTS or parameter_id == "heat_emission_factor_default"
        or parameter_id.endswith(("_carbon_content", "_oxidation_rate"))
    )


def national_reference_status(bound: bool, lifecycle_status: str = "active") -> str:
    if lifecycle_status == "withdrawn":
        return "已撤回 · 仅供追溯"
    if lifecycle_status == "superseded":
        return "已替代 · 仅供追溯"
    if lifecycle_status == "scope_narrowed":
        return "适用范围已收窄 · 仅供追溯"
    if lifecycle_status != "active":
        return "尚不可用"
    return "已核验来源 · 已登记适用范围" if bound else "已核验来源 · 本软件范围暂无适用绑定"


def _normalized_text(value: object) -> str:
    return "".join(str(value).casefold().split())


def _standard_number_key(text: str) -> str:
    text = _normalized_text(unicodedata.normalize("NFKC", text))
    text = text.replace("gb/t", "gbt").replace("gb_t", "gbt").replace("gbt+", "gbt").translate(
        str.maketrans("—–‐‑−", "-----")
    )
    if text.endswith(".pdf"):
        number = re.search(r"gbt[0-9]+(?:\.[0-9]+)?-[0-9]{4}(?![0-9])", text)
        if number:
            return number.group()
    return text


def _standard_number_order(text: str) -> tuple[str | int, ...]:
    return tuple(int(part) if index % 2 else part
                 for index, part in enumerate(re.split(r"([0-9]+)", _standard_number_key(text))))


def _matches(query: str, values: Iterable[object]) -> bool:
    normalized_query = _normalized_text(query)
    if not normalized_query:
        return True
    return any(normalized_query in _normalized_text(value) for value in values)


def status_for(standard: StandardCatalogRecord, as_of: date) -> CatalogStatus:
    """Calculate the visible status from the official status and effective dates."""

    if standard.official_status is OfficialStatus.ABOLISHED:
        return CatalogStatus.ABOLISHED
    if standard.abolition_date is not None and as_of >= standard.abolition_date:
        return CatalogStatus.ABOLISHED
    if standard.official_status is OfficialStatus.UPCOMING:
        return CatalogStatus.UPCOMING
    if as_of < standard.implementation_date:
        return CatalogStatus.UPCOMING
    if standard.official_status is OfficialStatus.ACTIVE:
        return CatalogStatus.CURRENT
    return CatalogStatus.UNKNOWN


def value_category_for(factor: FactorCatalogRecord) -> CatalogValueCategory:
    """Describe a value for browsing. The Resolver selects for a calculation context."""

    if (factor.value_type is ValueType.HISTORICAL or factor.review_status is ReviewStatus.DEPRECATED
            or is_retired_default(factor.parameter_id, factor.value_type)):
        return CatalogValueCategory.HISTORICAL
    if factor.value_type is ValueType.STANDARD_DEFAULT:
        return CatalogValueCategory.RECOMMENDED
    return CatalogValueCategory.OTHER_APPLICABLE


class CatalogQueryService:
    """Application service that exposes read-only, user-oriented catalog queries."""

    def __init__(
        self,
        repository: CatalogRepository,
        *,
        as_of: date | None = None,
        standard_registry: StandardRegistry | None = None,
    ) -> None:
        self._standard_registry = standard_registry
        self._repository = repository
        self._as_of = as_of or date.today()

    @classmethod
    def empty(cls) -> CatalogQueryService:
        return cls(EmptyCatalogRepository())

    @property
    def as_of(self) -> date:
        return self._as_of

    @property
    def has_data(self) -> bool:
        return bool(self._repository.list_standards() or self._repository.list_parameters())

    @property
    def repository(self) -> CatalogRepository:
        """Expose the read-only repository to application adapters."""

        return self._repository

    def reference_data_identity(self) -> dict[str, object]:
        """Capture a stable identity for the reference data used by a new Record."""
        snapshot = getattr(self._repository, "read_snapshot", None)
        with snapshot() if callable(snapshot) else nullcontext(self._repository) as reader_repository:
            datasets: dict[str, object] = {}
            for name in ("list_standards", "list_sources", "list_subjects", "list_parameters", "list_factors",
                         "list_source_tables", "list_reference_data_assets", "list_reference_data_bindings",
                         "list_conversion_rules"):
                reader = getattr(reader_repository, name, None)
                if callable(reader):
                    datasets[name.removeprefix("list_")] = tuple(reader())
            manifest_reader = getattr(reader_repository, "manifest", None)
            manifest = manifest_reader() if callable(manifest_reader) else None

        def encode(value: object) -> object:
            if isinstance(value, Enum):
                return value.value
            if isinstance(value, (date,)):
                return value.isoformat()
            if isinstance(value, Decimal):
                return str(value)
            if is_dataclass(value) and not isinstance(value, type):
                return {key: encode(item) for key, item in asdict(value).items()}
            if isinstance(value, dict):
                return {str(key): encode(item) for key, item in value.items()}
            if isinstance(value, (tuple, list)):
                return [encode(item) for item in value]
            return value

        serialized = json.dumps(encode(datasets), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return {
            "identity_schema_version": 1,
            "catalog_id": getattr(manifest, "catalog_id", None),
            "data_version": getattr(manifest, "data_version", None),
            "content_sha256": hashlib.sha256(serialized.encode("utf-8")).hexdigest(),
            "record_counts": {key: len(value) for key, value in datasets.items()},
        }

    def standard_version(self, standard_id: str) -> str | None:
        """Return the controlled catalog version for a stable standard ID."""

        standard = next(
            (item for item in self._repository.list_standards() if item.standard_id == standard_id),
            None,
        )
        return standard.version if standard is not None else None

    def standard_implementation_date(self, standard_id: str) -> date | None:
        """Return the verified implementation date for a standard in the catalog."""

        standard = next(
            (item for item in self._repository.list_standards() if item.standard_id == standard_id),
            None,
        )
        return standard.implementation_date if standard is not None else None

    def list_parameter_factors(self, parameter_id: str) -> tuple[FactorCatalogRecord, ...]:
        """Return immutable factor candidates for a G06 parameter selector."""

        return tuple(
            factor
            for factor in self._repository.list_factors()
            if factor.parameter_id == parameter_id
        )

    def list_sources(self) -> tuple[SourceCatalogRecord, ...]:
        return tuple(self._repository.list_sources())

    def list_subjects(self) -> tuple[SubjectCatalogRecord, ...]:
        return tuple(self._repository.list_subjects())

    def standard_status(self, standard: StandardCatalogRecord) -> CatalogStatus:
        return status_for(standard, self._as_of)

    @staticmethod
    def status_label(status: CatalogStatus) -> str:
        return STANDARD_STATUS_LABELS[status]

    @staticmethod
    def source_type_label(source_type: SourceType) -> str:
        return SOURCE_TYPE_LABELS[source_type]

    @staticmethod
    def review_status_label(review_status: ReviewStatus) -> str:
        return REVIEW_STATUS_LABELS[review_status]

    @staticmethod
    def parameter_type_label(parameter_type: ParameterType) -> str:
        return PARAMETER_TYPE_LABELS[parameter_type]

    @staticmethod
    def value_type_label(value_type: ValueType) -> str:
        return VALUE_TYPE_LABELS[value_type]

    @staticmethod
    def value_category(factor: FactorCatalogRecord) -> CatalogValueCategory:
        return value_category_for(factor)

    @staticmethod
    def value_category_label(category: CatalogValueCategory) -> str:
        return VALUE_CATEGORY_LABELS[category]

    def industry_options(self) -> tuple[str, ...]:
        """Expose only verified industry metadata.

        The current canonical catalog has no approved structured industry field.
        Returning only the neutral option prevents standard titles from becoming
        an implicit classification source.
        """

        return ("全部",)

    def publication_years(self) -> tuple[int, ...]:
        return tuple(
            sorted(
                {standard.publication_date.year for standard in self._repository.list_standards()},
                reverse=True,
            )
        )

    def factor_years(self) -> tuple[int, ...]:
        return tuple(
            sorted(
                {factor.factor_year for factor in self._repository.list_factors()},
                reverse=True,
            )
        )

    def search_standards(
        self,
        query: str = "",
        *,
        status: CatalogStatus = CatalogStatus.ALL,
        industry: str = "全部",
        publication_year: int | None = None,
    ) -> tuple[tuple[StandardCatalogRecord, CatalogStatus, str], ...]:
        if industry != "全部":
            return ()

        number_query = _standard_number_key(query)
        results: list[tuple[StandardCatalogRecord, CatalogStatus, str]] = []
        for standard in self._repository.list_standards():
            current_status = self.standard_status(standard)
            source_text = (
                standard.standard_number,
                standard.standard_name,
                standard.notes,
            )
            if (not _matches(query, source_text)
                    and not _matches(query.replace("碳素", "炭素"), (standard.standard_name,))
                    and number_query not in _standard_number_key(standard.standard_number)):
                continue
            if status is not CatalogStatus.ALL and current_status is not status:
                continue
            if publication_year is not None and standard.publication_date.year != publication_year:
                continue
            # The third tuple item is retained for the existing page adapter,
            # but it is not an inferred or user-visible industry classification.
            results.append((standard, current_status, "—"))
        results.sort(key=lambda item: (_standard_number_order(item[0].standard_number), item[0].standard_id))
        return tuple(results)

    def get_standard_detail(self, standard_id: str) -> StandardDetail | None:
        standards = tuple(self._repository.list_standards())
        standard = next((item for item in standards if item.standard_id == standard_id), None)
        if standard is None:
            return None
        sources = {item.source_id: item for item in self._repository.list_sources()}
        standards_by_id = {item.standard_id: item for item in standards}
        parameters_by_id = {item.parameter_id: item for item in self._repository.list_parameters()}
        parameters = tuple(
            parameters_by_id[parameter_id]
            for parameter_id in standard.parameter_refs
            if parameter_id in parameters_by_id
        )
        parameter_ids = {parameter.parameter_id for parameter in parameters}
        factors = tuple(
            factor
            for factor in self._repository.list_factors()
            if factor.parameter_id in parameter_ids and standard_id in factor.applicable_standard_ids
        )
        base_standards = tuple(
            standards_by_id[base_id]
            for base_id in standard.base_standard_ids
            if base_id in standards_by_id
        )
        return StandardDetail(
            standard=standard,
            status=self.standard_status(standard),
            source=sources.get(standard.official_source_id),
            base_standards=base_standards,
            parameters=parameters,
            factors=factors,
        )

    def search_parameter_factors(
        self,
        query: str = "",
        *,
        view_mode: ParameterViewMode = ParameterViewMode.BY_SUBJECT,
        subject_id: str | None = None,
        source_id: str | None = None,
        parameter_type: ParameterType | None = None,
        review_status: ReviewStatus | None = None,
        factor_year: int | None = None,
    ) -> tuple[ParameterFactorResult, ...]:
        subjects = {item.subject_id: item for item in self._repository.list_subjects()}
        sources = {item.source_id: item for item in self._repository.list_sources()}
        standards = {item.standard_id: item for item in self._repository.list_standards()}
        factors_by_parameter: dict[str, list[FactorCatalogRecord]] = {}
        for factor in self._repository.list_factors():
            factors_by_parameter.setdefault(factor.parameter_id, []).append(factor)

        results: list[ParameterFactorResult] = []
        for parameter in self._repository.list_parameters():
            if parameter.parameter_type is not parameter_type and parameter_type is not None:
                continue
            if parameter.review_status is not review_status and review_status is not None:
                continue
            if subject_id is not None and parameter.subject_id != subject_id:
                continue
            subject = subjects.get(parameter.subject_id)
            if subject is None:
                continue
            factors = factors_by_parameter.get(parameter.parameter_id, [])
            if source_id is not None:
                factors = [factor for factor in factors if factor.source_id == source_id]
                if not factors and parameter.source_id != source_id:
                    continue
            if factor_year is not None:
                factors = [factor for factor in factors if factor.factor_year == factor_year]
            if not factors:
                if factor_year is not None:
                    continue
                factors = [None]
            for factor in factors:
                source = sources.get(factor.source_id if factor else parameter.source_id)
                related_standards = tuple(
                    standards[standard_id]
                    for standard_id in (factor.applicable_standard_ids if factor else parameter.applicable_standard_ids)
                    if standard_id in standards
                )
                factor_values = () if factor is None else (
                    factor.factor_id,
                    factor.value,
                    factor.unit,
                    factor.source_location,
                    factor.factor_year,
                    factor.notes,
                    factor.value_type,
                    factor.review_status,
                )
                query_values = (
                    parameter.name,
                    parameter.canonical_unit,
                    parameter.source_location,
                    parameter.notes,
                    subject.name,
                    *subject.aliases,
                    *((source.document_no, source.document_name, source.publisher, source.notes) if source else ()),
                    *(standard.standard_number for standard in related_standards),
                    *(standard.standard_name for standard in related_standards),
                    *factor_values,
                )
                if not _matches(query, query_values):
                    continue
                if factor is not None and factor.review_status is not review_status and review_status is not None:
                    continue
                results.append(ParameterFactorResult(parameter, factor, subject, source))

        if view_mode is ParameterViewMode.BY_SOURCE:
            results.sort(
                key=lambda item: (
                    item.source.document_no if item.source else "",
                    item.parameter.name,
                    -(item.factor.factor_year if item.factor else 0),
                )
            )
        else:
            results.sort(
                key=lambda item: (
                    item.subject.name,
                    item.parameter.name,
                    -(item.factor.factor_year if item.factor else 0),
                )
            )
        return tuple(results)

    def list_source_tables(self, source_id: str | None = None) -> tuple[SourceTableCatalogRecord, ...]:
        reader = getattr(self._repository, "list_source_tables", None)
        if not callable(reader):
            return ()
        values = tuple(reader())
        if source_id is not None:
            values = tuple(item for item in values if item.source_id == source_id)
        return values

    def list_reference_data_assets(self) -> tuple[ReferenceDataAssetCatalogRecord, ...]:
        reader = getattr(self._repository, "list_reference_data_assets", None)
        return tuple(reader()) if callable(reader) else ()

    def list_reference_data_bindings(self) -> tuple[ReferenceDataBindingCatalogRecord, ...]:
        reader = getattr(self._repository, "list_reference_data_bindings", None)
        return tuple(reader()) if callable(reader) else ()

    @property
    def host_standard_ids(self) -> frozenset[str] | None:
        """The loaded product scope, or unrestricted for standalone catalog tools."""
        return (frozenset(item.standard_id for item in self._standard_registry.implementations)
                if self._standard_registry is not None else None)

    def national_reference_entries(self):
        return national_factor_reference_view(self.host_standard_ids, as_of=self._as_of)

    def find_national_reference_revision(self, evidence: NationalFactorSnapshot):
        """Find only the exact saved entry and binding revisions, including retired revisions."""
        entry_result = next(
            ((entry, bound) for entry, bound in self.national_reference_entries()
             if entry.verification_id == evidence.verification_id
             and entry.entry_revision == evidence.entry_revision),
            None,
        )
        binding_result = next(
            ((scope, binding) for scope, binding in national_factor_binding_history(
                evidence.verification_id, evidence.entry_revision, as_of=self._as_of,
            ) if binding.binding_id == evidence.binding_id
               and binding.binding_revision == evidence.binding_revision),
            None,
        )
        return entry_result, binding_result

    def get_factor_detail(self, factor_id: str) -> ParameterFactorResult | None:
        for result in self.search_parameter_factors():
            if result.factor is not None and result.factor.factor_id == factor_id:
                return result
        return None
