"""Application services for catalog access and carbon-accounting workflows."""

from __future__ import annotations

from collections.abc import Sequence

from packages.core.models import Factor, Parameter, ParameterType, ReviewStatus, ValueType
from packages.core.parameter_resolution import (
    FactorApplicability,
    ReferenceBindingEvidence,
    ParameterResolver,
    default_g05_rules,
)
from packages.core.rules import (
    ParameterSelectionPolicy,
    RuleApplicability,
    RuleDefinition,
    RuleEvidenceStatus,
    RuleOrigin,
    RuleRelation,
)
from packages.core.repositories import ParameterRepository
from packages.standards.catalog import CatalogRepository

from .formal_accounting import (
    FormalAccountingUseCase,
    PreviewAccountingUseCase,
    RecordPersistenceError,
    RecordRepositoryConfigurationError,
    resolve_formal_record_repository,
)

# Preserve public imports used by earlier desktop and Excel adapters.
class CarbonAccountingUseCase(FormalAccountingUseCase):
    def review_completed_calculation(self, outcome):
        from .carbon_record_comparison import with_same_period_review
        return with_same_period_review(self.record_repository, outcome)


CarbonAccountingPreviewUseCase = PreviewAccountingUseCase


class CatalogParameterRepository(ParameterRepository):
    """Convert read-only G04 catalog rows into G05 Domain objects."""

    def __init__(self, repository: CatalogRepository) -> None:
        catalog_parameters = tuple(repository.list_parameters())
        parameter_types = {item.parameter_id: item.parameter_type for item in catalog_parameters}
        self._parameters = tuple(
            Parameter(
                parameter_id=item.parameter_id,
                subject_id=item.subject_id,
                parameter_type=item.parameter_type,
                name=item.name,
                default_unit=item.canonical_unit,
                version="catalog",
                description=item.notes,
            )
            for item in catalog_parameters
        )
        self._factors = tuple(
            Factor(
                factor_id=item.factor_id,
                parameter_id=item.parameter_id,
                subject_id=item.subject_id,
                parameter_type=parameter_types[item.parameter_id],
                value=item.normalized_value,
                unit=item.normalized_unit,
                version=f"{item.factor_year}",
                value_type=item.value_type,
                review_status=item.review_status,
                source_id=item.source_id,
                source_location=item.source_location,
                applicable_standard_ids=item.applicable_standard_ids,
                valid_from=item.valid_from,
                valid_to=item.valid_to,
                factor_year=item.factor_year,
                notes=item.notes,
            )
            for item in repository.list_factors()
        )

    def get_parameter(self, parameter_id: str) -> Parameter | None:
        return next((item for item in self._parameters if item.parameter_id == parameter_id), None)

    def get_factor(self, factor_id: str) -> Factor | None:
        return next((item for item in self._factors if item.factor_id == factor_id), None)

    def list_parameters(self) -> Sequence[Parameter]:
        return self._parameters

    def list_factors(self, parameter_id: str) -> Sequence[Factor]:
        return tuple(item for item in self._factors if item.parameter_id == parameter_id)


def _catalog_parameter_rules(repository: CatalogRepository) -> tuple[RuleDefinition, ...]:
    """Build default rules from verified appendix and process-clause bindings."""

    from packages.standards.carbon_material import STANDARD_ID

    tables = tuple(repository.list_source_tables())
    standard = next(
        (item for item in repository.list_standards() if item.standard_id == STANDARD_ID),
        None,
    )
    if standard is None:
        return ()
    standard_source_id = standard.official_source_id
    process_clause_parameters = {
        "5.2.2": {"car-par-k1"},
        "5.2.3": {"car-par-k2"},
        "5.2.4": {"car-par-k3"},
        "5.2.5.2": {"car-par-p04b-i", "car-par-p04b-tr"},
    }
    table_by_id = {
        item.source_table_id: item
        for item in tables
        if item.source_id == standard_source_id
        and item.display_number in {"C.1", "C.2", *process_clause_parameters}
    }
    if not table_by_id:
        return ()
    assets = {item.asset_id: item for item in repository.list_reference_data_assets()}
    parameters = {item.parameter_id: item for item in repository.list_parameters()}
    factors = {item.factor_id: item for item in repository.list_factors()}
    sources = {item.source_id: item for item in repository.list_sources()}
    accepted_reviews = {ReviewStatus.VERIFIED, ReviewStatus.VERIFIED_WITH_INTERPRETATION}
    common, industry = default_g05_rules()
    policy_covered = {
        parameter_id
        for rule in (*common, *industry)
        if rule.selection_policy is not None
        for parameter_id in rule.parameter_ids
    }
    bindings = tuple(repository.list_reference_data_bindings())
    grouped: dict[tuple[str, str, str, str], set[str]] = {}
    binding_locations: dict[tuple[str, str], str] = {}
    for binding in bindings:
        table = table_by_id.get(binding.source_table_id)
        asset = assets.get(binding.asset_id)
        factor = factors.get(binding.factor_id) if binding.factor_id else None
        source = sources.get(factor.source_id) if factor else None
        if (
            table is None
            or binding.binding_type != "FACTOR_SOURCE"
            or binding.review_status not in {ReviewStatus.VERIFIED, ReviewStatus.VERIFIED_WITH_INTERPRETATION}
            or asset is None
            or factor is None
            or factor.review_status not in accepted_reviews
            or source is None
            or source.review_status not in accepted_reviews
            or table.source_id != factor.source_id
            or binding.factor_year != factor.factor_year
            or factor.normalized_value != asset.normalized_value
            or factor.normalized_unit != asset.normalized_unit
            or binding.applicable_standard_ids and STANDARD_ID not in binding.applicable_standard_ids
            or factor.applicable_standard_ids and STANDARD_ID not in factor.applicable_standard_ids
            or asset.parameter_id != factor.parameter_id
            or asset.subject_id != factor.subject_id
            or factor.value_type not in {ValueType.STANDARD_DEFAULT, ValueType.STANDARD_SPECIFIED}
        ):
            continue
        if (
            table.display_number in process_clause_parameters
            and factor.parameter_id not in process_clause_parameters[table.display_number]
        ):
            continue
        parameter = parameters.get(factor.parameter_id)
        if parameter is None or parameter.subject_id != factor.subject_id:
            continue
        group = (table.display_number, factor.parameter_id, factor.subject_id, parameter.parameter_type.value)
        grouped.setdefault(group, set()).add(factor.factor_id)
        binding_locations[(table.display_number, factor.factor_id)] = binding.source_location

    rules: list[RuleDefinition] = []
    for (table_number, parameter_id, subject_id, _), factor_ids in sorted(grouped.items()):
        if parameter_id in policy_covered:
            continue
        parameter = parameters[parameter_id]
        table = next(item for item in table_by_id.values() if item.display_number == table_number)
        location = next(
            (binding_locations.get((table_number, factor_id)) for factor_id in sorted(factor_ids)
             if binding_locations.get((table_number, factor_id))),
            table.source_location,
        )
        rules.append(
            RuleDefinition(
                rule_id=f"CAR-RULE-CATALOG-{table_number.replace('.', '')}-{parameter_id}",
                rule_domain="parameter_selection",
                relation=RuleRelation.BASE,
                description=f"依据 GB/T 32151.34—2024 {table_number} 的已核验目录绑定选择标准参数。",
                standard_id=STANDARD_ID,
                target_id=f"catalog.{parameter_id}",
                applicability=RuleApplicability(
                    standard_ids=(STANDARD_ID,),
                    subject_ids=(subject_id,),
                    parameter_types=(parameter.parameter_type,),
                ),
                origin=RuleOrigin.SOFTWARE_DERIVED,
                evidence_status=RuleEvidenceStatus.VERIFIED,
                parameter_id=parameter_id,
                selection_policy=ParameterSelectionPolicy.STANDARD_REQUIRED,
                applies_to_parameter_ids=(parameter_id,),
                required_factor_ids=tuple(sorted(factor_ids)),
                source_location=location or table.source_location,
                evidence_source_id=table.source_id,
            )
        )
    return tuple(rules)


def _verified_fuel_power_bindings(repository: CatalogRepository, *, include_fgd: bool = False, include_heat: bool = False) -> tuple[ReferenceBindingEvidence, ...]:
    """Prove associations from actual catalog rows, not text or non-empty IDs."""
    from packages.standards.carbon_material import STANDARD_ID
    from packages.standards.carbon_material_business_policy import adopted_binding_conditions

    field_types = {
        "fuel.lhv": ParameterType.LOWER_HEATING_VALUE,
        "fuel.fch": ParameterType.CARBON_CONTENT_PER_HEAT,
        "fuel.oxidation": ParameterType.OXIDATION_RATE,
        "electricity.factor": ParameterType.ELECTRICITY_EMISSION_FACTOR,
    }
    conditions = [(field, tags) for field in field_types for tags in adopted_binding_conditions(field)]
    if include_fgd:
        from packages.standards.carbon_material_business_policy import fgd_binding_conditions
        fgd_types = {"fgd.ratio": ParameterType.PROCESS_DEFAULT_PARAMETER,
                     "fgd.factor": ParameterType.PROCESS_CO2_FACTOR,
                     "fgd.conversion": ParameterType.PROCESS_DEFAULT_PARAMETER}
        conditions.extend((field, tags) for field in fgd_types for tags in fgd_binding_conditions(field))
        field_types.update(fgd_types)
    if include_heat:
        from packages.standards.carbon_material_business_policy import heat_binding_conditions
        field_types["heat.factor"] = ParameterType.HEAT_EMISSION_FACTOR
        conditions.extend(("heat.factor", tags) for tags in heat_binding_conditions())
    parameters = {item.parameter_id: item for item in repository.list_parameters()}
    factors = {item.factor_id: item for item in repository.list_factors()}
    assets = {item.asset_id: item for item in repository.list_reference_data_assets()}
    tables = {item.source_table_id: item for item in repository.list_source_tables()}
    sources = {item.source_id: item for item in repository.list_sources()}
    reviews = {ReviewStatus.VERIFIED, ReviewStatus.VERIFIED_WITH_INTERPRETATION}
    standard = next((item for item in repository.list_standards() if item.standard_id == STANDARD_ID), None)
    evidence = []
    for binding in repository.list_reference_data_bindings():
        factor = factors.get(binding.factor_id)
        asset = assets.get(binding.asset_id)
        table = tables.get(binding.source_table_id)
        parameter = parameters.get(factor.parameter_id) if factor else None
        source = sources.get(factor.source_id) if factor else None
        # C.3 and the common rule share one value asset but retain independent sources.
        heat_c3_source = (standard is not None and factor is not None and parameter is not None and table is not None
                         and parameter.parameter_id == "heat_emission_factor_default"
                         and binding.binding_id == "binding-heat_default_gbt32151_34_c3"
                         and table.source_table_id == "tab-32151-34-c3"
                         and factor.source_id == standard.official_source_id)
        if (
            standard is None or factor is None or asset is None or table is None or parameter is None or source is None
            or binding.binding_type != "FACTOR_SOURCE"
            or binding.review_status not in reviews or factor.review_status not in reviews
            or parameter.review_status not in reviews or source.review_status not in reviews
            or parameter.parameter_id != asset.parameter_id or parameter.parameter_id != factor.parameter_id
            or parameter.subject_id != asset.subject_id or parameter.subject_id != factor.subject_id
            or (parameter.source_id != factor.source_id and not heat_c3_source) or table.source_id != factor.source_id
            or asset.value_type != factor.value_type
            or asset.normalized_value != factor.normalized_value or asset.normalized_unit != factor.normalized_unit
            or binding.factor_year != factor.factor_year
            or any(ids and STANDARD_ID not in ids for ids in (binding.applicable_standard_ids, factor.applicable_standard_ids, parameter.applicable_standard_ids))
        ):
            continue
        matching = []
        for field, tags in conditions:
            if tags["binding_id"] != binding.binding_id or tags["parameter_id"] != parameter.parameter_id:
                continue
            if parameter.parameter_type is not field_types[field]:
                continue
            if field == "heat.factor":
                common_standard = next((item for item in repository.list_standards() if item.standard_id == "gbt_32150_2025"), None)
                common_source = (common_standard is not None and table.source_id == common_standard.official_source_id
                                 and table.source_table_id == "tab-32150-756-757"
                                 and binding.binding_id == "binding-heat_default_2025")
                valid = ((common_source or heat_c3_source)
                         and binding.asset_id == "asset-heat_default_2025"
                         and factor.value_type is ValueType.STANDARD_DEFAULT
                         and factor.normalized_unit in {"tCO2/GJ", "tCO₂/GJ"} and asset.normalized_unit == factor.normalized_unit
                         and binding.valid_from == factor.valid_from and binding.valid_to == factor.valid_to
                         and binding.region is None)
            elif field.startswith("fgd."):
                expected_table = "tab-32151-34-c2" if field == "fgd.factor" else "tab-32151-34-5252"
                expected_type = ValueType.STANDARD_SPECIFIED if field == "fgd.factor" else ValueType.STANDARD_DEFAULT
                expected_unit = "tCO2/t" if field == "fgd.factor" else "ratio"
                valid = (table.source_table_id == expected_table and table.source_id == standard.official_source_id
                         and binding.asset_id == "asset-" + binding.binding_id.removeprefix("binding-")
                         and factor.value_type is expected_type and factor.unit == expected_unit
                         and asset.unit == expected_unit and factor.factor_year == 2024
                         and binding.valid_from == factor.valid_from and binding.valid_to == factor.valid_to)
            elif field.startswith("fuel."):
                valid = table.display_number == "C.1" and table.source_id == standard.official_source_id
            elif "catalog_table" in tags:
                valid = table.display_number == "表" + tags["catalog_table"]
            else:
                valid = table.source_id == standard.official_source_id
            expected_region = tags.get("region", tags.get("province"))
            if expected_region is not None and binding.region != expected_region:
                valid = False
            if valid:
                matching.append(expected_region)
        if not matching:
            continue
        evidence.append(ReferenceBindingEvidence(
            binding.binding_id, factor.factor_id, factor.parameter_id, factor.subject_id,
            factor.source_id, table.source_table_id, table.display_number,
            binding.applicable_standard_ids, binding.valid_from, binding.valid_to,
            next((region for region in matching if region is not None), None),
            source_version=source.version,
        ))
    return tuple(evidence)


def create_g06_parameter_resolver(repository: CatalogRepository) -> ParameterResolver:
    """Create the G06 resolver from catalog bindings and standard rules."""

    from packages.core.parameter_resolution import (
        PROVINCIAL_ELECTRICITY_PARAMETER_ID,
        REGIONAL_ELECTRICITY_PARAMETER_ID,
    )
    from packages.standards.carbon_material import STANDARD_ID
    from packages.standards.carbon_material_national_defaults import CarbonMaterialParameterResolver

    common, industry = default_g05_rules()
    verified_bindings = _verified_fuel_power_bindings(repository, include_fgd=True, include_heat=True)
    verified_factor_ids = {item.factor_id for item in verified_bindings}
    unverified_binding_factor_ids = {
        item.factor_id for item in repository.list_reference_data_bindings()
        if item.factor_id is not None and item.factor_id not in verified_factor_ids
    }
    applicability: list[FactorApplicability] = []
    assets = {item.asset_id: item for item in repository.list_reference_data_assets()}
    parameters = {item.parameter_id: item for item in repository.list_parameters()}
    catalog_factors = {item.factor_id: item for item in repository.list_factors()}
    tables = {item.source_table_id: item for item in repository.list_source_tables()}
    sources = {item.source_id: item for item in repository.list_sources()}
    accepted_reviews = {ReviewStatus.VERIFIED, ReviewStatus.VERIFIED_WITH_INTERPRETATION}
    seen_applicability: dict[str, FactorApplicability] = {}
    for binding in repository.list_reference_data_bindings():
        asset = assets.get(binding.asset_id)
        factor_record = catalog_factors.get(binding.factor_id) if binding.factor_id else None
        table = tables.get(binding.source_table_id)
        source = sources.get(factor_record.source_id) if factor_record else None
        parameter = parameters.get(factor_record.parameter_id) if factor_record else None
        if (
            binding.binding_type != "FACTOR_SOURCE"
            or binding.region is None
            or not binding.region.strip()
            or binding.review_status not in accepted_reviews
            or asset is None
            or asset.parameter_id not in {
                REGIONAL_ELECTRICITY_PARAMETER_ID,
                PROVINCIAL_ELECTRICITY_PARAMETER_ID,
            }
            or factor_record is None
            or factor_record.parameter_id != asset.parameter_id
            or factor_record.subject_id != asset.subject_id
            or factor_record.value_type is not asset.value_type
            or binding.factor_year != factor_record.factor_year
            or factor_record.normalized_value != asset.normalized_value
            or factor_record.normalized_unit != asset.normalized_unit
            or factor_record.review_status not in accepted_reviews
            or source is None
            or source.review_status not in accepted_reviews
            or table is None
            or table.source_id != factor_record.source_id
            or parameter is None
            or parameter.subject_id != factor_record.subject_id
            or parameter.parameter_type is not ParameterType.ELECTRICITY_EMISSION_FACTOR
            or binding.applicable_standard_ids and STANDARD_ID not in binding.applicable_standard_ids
            or factor_record.applicable_standard_ids and STANDARD_ID not in factor_record.applicable_standard_ids
        ):
            continue
        candidate = FactorApplicability(
            factor_id=factor_record.factor_id,
            standard_id=STANDARD_ID,
            region=binding.region,
            subject_id=factor_record.subject_id,
            parameter_type=ParameterType.ELECTRICITY_EMISSION_FACTOR,
            applicable_period_from=binding.valid_from,
            applicable_period_to=binding.valid_to,
        )
        previous = seen_applicability.get(factor_record.factor_id)
        if previous is not None and previous != candidate:
            raise ValueError(
                f"catalog factor {factor_record.factor_id} has conflicting verified region applicability bindings"
            )
        if previous is None:
            seen_applicability[factor_record.factor_id] = candidate
            applicability.append(candidate)
    return CarbonMaterialParameterResolver(
        CatalogParameterRepository(repository),
        common_rules=common,
        industry_rules=(*industry, *_catalog_parameter_rules(repository)),
        applicability=applicability,
        reference_bindings=verified_bindings,
        unverified_binding_factor_ids=tuple(unverified_binding_factor_ids),
        required_applicability_parameter_ids=(
            REGIONAL_ELECTRICITY_PARAMETER_ID,
            PROVINCIAL_ELECTRICITY_PARAMETER_ID,
        ),
    )


__all__ = [
    "CarbonAccountingPreviewUseCase",
    "CarbonAccountingUseCase",
    "CatalogParameterRepository",
    "RecordPersistenceError",
    "RecordRepositoryConfigurationError",
    "create_g06_parameter_resolver",
    "resolve_formal_record_repository",
]
