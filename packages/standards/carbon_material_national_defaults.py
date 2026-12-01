"""National-library bindings for the carbon-material parameter Resolver."""

from dataclasses import replace

from packages.core.errors import IssueLevel, ValidationProblem
from packages.core.models import ElectricityAttribute, ParameterType
from packages.core.parameter_resolution import (
    OFFICIAL_ELECTRICITY_PARAMETER_IDS, PROVINCIAL_ELECTRICITY_PARAMETER_ID, REGIONAL_ELECTRICITY_PARAMETER_ID,
    ParameterResolver, ReferenceBindingResolution,
)
from .national_default_factors import (
    CARBON_MATERIAL_PROCESS_DEFAULTS as PROCESS_DEFAULTS,
    NationalFactorAssetError, national_default_lifecycle_status, national_latest_unavailable,
    national_lifecycle_message, resolve_bound_national_factor, resolve_national_default,
)


STANDARD_ID = "gbt_32151_34_2024"
_FUEL_DEFAULTS = {
    ParameterType.CARBON_CONTENT_PER_HEAT: ("fuel.fch", "tC/GJ"),
    ParameterType.OXIDATION_RATE: ("fuel.oxidation", "ratio"),
}
LIBRARY_TABLE = "国家温室气体排放因子库"
NATIONAL_BINDING_RULE_ID = "NCSC-VERIFIED-DEFAULT"


def _binding_key(context):
    if context.standard_id != STANDARD_ID or context.user_provided_value is not None:
        return None
    if context.parameter_id in PROCESS_DEFAULTS:
        role, subject = PROCESS_DEFAULTS[context.parameter_id]
        return role, subject, "ratio", None, None
    if context.parameter_type in _FUEL_DEFAULTS:
        role, unit = _FUEL_DEFAULTS[context.parameter_type]
        return role, context.subject_id, unit, None, None
    if context.parameter_id == "heat_emission_factor_default":
        direction = dict(context.extra_context).get("energy_direction", context.emission_source_type)
        directions = {"purchased_heat": "purchase", "exported_heat": "export"}
        return "heat.factor", "purchased_heat", "tCO2/GJ", None, directions.get(direction)
    if (context.parameter_id in OFFICIAL_ELECTRICITY_PARAMETER_IDS
            and context.electricity_attribute is not ElectricityAttribute.NONFOSSIL):
        direction = dict(context.extra_context).get("energy_direction", "purchased")
        region = context.region if context.region != "全国" else None
        return (f"electricity.factor.{context.parameter_id}", "purchased_electricity", "tCO2/MWh",
                region, {"purchased": "purchase", "exported": "export"}.get(direction))
    return None


def _national_resolution(context, key):
    role, subject, unit, region, direction = key
    if (context.accounting_period is None or not subject
            or (role.startswith(("heat.", "electricity.")) and direction is None)
            or context.subject_id not in {None, subject}):
        return None, None
    selected = resolve_national_default(STANDARD_ID, role, subject, context.accounting_period,
                                        region=region, direction=direction, factor_id=context.confirmed_factor_id,
                                        as_of=context.as_of)
    if selected is None or selected.unit != unit:
        return None, None
    bound_context = replace(context, subject_id=subject, region=region)
    resolution, binding = resolve_bound_national_factor(selected, bound_context)
    return replace(resolution, context=context), binding


def _resolve_context(context, key):
    resolution, binding = _national_resolution(context, key)
    if resolution is not None or context.parameter_id not in OFFICIAL_ELECTRICITY_PARAMETER_IDS:
        return resolution, binding
    if _lifecycle_status(context, key):
        return None, None
    if context.confirmed_factor_id is None:
        if context.parameter_id == PROVINCIAL_ELECTRICITY_PARAMETER_ID and context.region not in (None, "全国"):
            candidate = replace(context, parameter_id=REGIONAL_ELECTRICITY_PARAMETER_ID)
            resolution, binding = _national_resolution(candidate, _binding_key(candidate))
            if resolution is not None:
                return resolution, binding
        return None, None
    if dict(context.extra_context).get("energy_direction") == "exported":
        return None, None
    for parameter_id in OFFICIAL_ELECTRICITY_PARAMETER_IDS:
        if context.parameter_id == parameter_id:
            continue
        candidate = replace(context, parameter_id=parameter_id)
        resolution, binding = _national_resolution(candidate, _binding_key(candidate))
        if resolution is not None:
            return resolution, binding
    return None, None


def _lifecycle_status(context, key):
    if context.accounting_period is None:
        return None
    role, subject, _, region, direction = key
    return national_default_lifecycle_status(
        STANDARD_ID, role, subject, context.accounting_period, region=region, direction=direction,
        factor_id=context.confirmed_factor_id, as_of=context.as_of,
    )


class CarbonMaterialParameterResolver(ParameterResolver):
    """Keep former catalog values visible as evidence, outside live selection."""

    def resolve(self, context):
        key = _binding_key(context)
        if key is None:
            return super().resolve(context)
        try:
            return self._resolve_national_context(context, key)
        except NationalFactorAssetError as exc:
            return self._blocked_context(context, "CAR-VAL-NATIONAL-ASSET", exc.user_message)

    def _resolve_national_context(self, context, key):
        resolution, _ = _resolve_context(context, key)
        if resolution is not None:
            return resolution
        role, subject, _, region, direction = key
        waiting_for_edition = context.accounting_period is not None and national_latest_unavailable(
            STANDARD_ID, role, subject, context.accounting_period, region=region, direction=direction, as_of=context.as_of,
        )
        message = national_lifecycle_message(_lifecycle_status(context, key)) or (
            "截至本次核算日，最新官方因子已公告，国家因子库尚无收录该因子的可用版次。"
            if waiting_for_edition else
            "本期该活动没有适用的已核验国家因子库缺省值，或原采用值已失效。"
        )
        return self._blocked_context(
            context, "CAR-VAL-NATIONAL-DEFAULT-UNAVAILABLE",
            message + "请核对期间、地区及来源，或按当前方法补填允许的实测数据。",
        )

    def _blocked_context(self, context, code, message):
        previous = super().resolve(context)
        problem = ValidationProblem(code, IssueLevel.ERROR, message, context.parameter_id)
        return replace(previous, recommended=None, alternatives=(), selection_method=None,
                       selection_reason=problem.message, warnings=(problem,), requires_confirmation=False)

    def reference_binding_for(self, resolution):
        key = _binding_key(resolution.context)
        if key is None:
            return super().reference_binding_for(resolution)
        if resolution.blocked:
            return ReferenceBindingResolution("ABSENT")
        verified, binding = _resolve_context(resolution.context, key)
        if verified is None or binding is None or verified.recommended != resolution.recommended:
            return ReferenceBindingResolution("ABSENT")
        return ReferenceBindingResolution("VERIFIED", (binding,))


def national_binding_for(resolver, resolution):
    """Return evidence only from the active carbon-material selection policy."""

    if not isinstance(resolver, CarbonMaterialParameterResolver) or resolution is None:
        return None
    binding = resolver.reference_binding_for(resolution).binding
    return binding if binding is not None and binding.table_number == LIBRARY_TABLE else None
