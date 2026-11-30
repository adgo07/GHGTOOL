"""Verified national-library entries and exact local applicability bindings."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from fractions import Fraction
from functools import cache
from hashlib import sha256
from importlib.resources import files
import json
import re
from urllib.parse import urlsplit

from packages.core.models import AccountingPeriod, Factor, ParameterType, ReviewStatus, ValueType
from packages.core.parameter_resolution import ParameterResolutionContext, ParameterResolver, ReferenceBindingEvidence
from packages.core.rules import ParameterSelectionPolicy, RuleDefinition, RuleOrigin, RuleRelation
from packages.core.units import UnitError, UnitService


ASSET_NAME = "national_default_factors.json"
CARBON_MATERIAL_PROCESS_DEFAULTS = {
    "car-par-k1": ("process.k1", "calcination"),
    "car-par-k2": ("process.k2", "baking"),
    "car-par-k3": ("process.k3", "graphitization"),
}
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
_DECIMAL = re.compile(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?", re.ASCII)
_PARAMETER_ID = "national.default.factor"


@dataclass(frozen=True, slots=True)
class VerifiedNationalFactorEntry:
    verification_id: str
    factor_id: str
    original_value: Decimal
    original_unit: str
    source_id: str
    source_version: str
    source_url: str
    source_location: str
    factor_year: int | None
    applicability: str


@dataclass(frozen=True, slots=True)
class NationalDefaultFactor:
    verification_id: str
    factor_id: str
    value: Decimal
    unit: str
    original_value: Decimal
    original_unit: str
    source_id: str
    source_version: str
    source_url: str
    source_location: str
    factor_year: int | None
    valid_from: date | None
    valid_to: date | None
    applicability: str
    applicability_evidence: str


@dataclass(frozen=True, slots=True)
class _SelectionRepository:
    factor: Factor

    def get_parameter(self, parameter_id: str) -> None:
        return None

    def get_factor(self, factor_id: str) -> Factor | None:
        return self.factor if factor_id == self.factor.factor_id else None

    def list_factors(self, parameter_id: str) -> tuple[Factor, ...]:
        return (self.factor,) if parameter_id == self.factor.parameter_id else ()


def _unique_fields(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError(f"国家因子库资料字段重复：{name}")
        result[name] = value
    return result


def _text(value):
    if not isinstance(value, str) or not value or value.strip() != value:
        raise ValueError("国家因子库资料缺少有效的文本字段。")
    return value


def _token(value):
    if not _TOKEN.fullmatch(_text(value)):
        raise ValueError(f"国家因子库资料标识无效：{value}")
    return value


def _decimal(value):
    if not _DECIMAL.fullmatch(_text(value)):
        raise ValueError("国家因子库数值必须是非负十进制字符串。")
    return Decimal(value)


def _date(value):
    if value is None:
        return None
    parsed = date.fromisoformat(_text(value))
    if parsed.isoformat() != value:
        raise ValueError("国家因子库日期必须是 YYYY-MM-DD。")
    return parsed


def _check_conversion(original_value, original_unit, value, unit):
    """Verify scale conversions exactly, without changing the physical quantity."""

    if original_unit == unit:
        valid = original_value == value
    else:
        def components(unit_text):
            numerator, separator, denominator = unit_text.partition("/")
            return (units.definition(numerator.strip()),
                    units.definition(denominator.strip()) if separator else units.definition("ratio"))

        units = UnitService()
        try:
            old_num, old_den = components(original_unit)
            new_num, new_den = components(unit)
        except UnitError as exc:
            raise ValueError(f"国家因子库单位换算无法核对：{original_unit} → {unit}") from exc
        valid = (
            old_num.dimension == new_num.dimension and old_den.dimension == new_den.dimension
            and Fraction(original_value) * Fraction(old_num.factor_to_base) / Fraction(old_den.factor_to_base)
            == Fraction(value) * Fraction(new_num.factor_to_base) / Fraction(new_den.factor_to_base)
        )
    if not valid:
        raise ValueError(f"国家因子库条目的采用值与原值或分母不一致：{original_unit} → {unit}")


def _parse_asset(content):
    asset = json.loads(content, object_pairs_hook=_unique_fields)
    if set(asset) != {"asset_version", "entries", "bindings"}:
        raise ValueError("国家因子库资料结构无效。")
    _token(asset["asset_version"])
    entries = {}
    factor_ids = set()
    for row in asset["entries"]:
        verification_id = _token(row["verification_id"])
        factor_id = _token(row["factor_id"])
        if verification_id in entries or factor_id in factor_ids:
            raise ValueError(f"国家因子库核验标识或因子标识重复：{verification_id}")
        source_url = _text(row["source_url"])
        url = urlsplit(source_url)
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            raise ValueError(f"国家因子库条目缺少有效的官方来源链接：{verification_id}")
        factor_year = row["factor_year"]
        if factor_year is not None and (type(factor_year) is not int or not 1 <= factor_year <= 9999):
            raise ValueError(f"国家因子库基准年份无效：{verification_id}")
        entries[verification_id] = {
            "verification_id": verification_id,
            "factor_id": factor_id,
            "original_value": _decimal(row["value"]),
            "original_unit": _text(row["unit"]),
            "source_id": _token(row["source_id"]),
            "source_version": _token(row["source_version"]),
            "source_url": source_url,
            "source_location": _text(row["source_location"]),
            "factor_year": factor_year,
            "applicability": _text(row["applicability"]),
        }
        factor_ids.add(factor_id)

    bindings = {}
    for row in asset["bindings"]:
        entry = entries[_token(row["verification_id"])]
        key = (
            _token(row["standard_id"]), _token(row["role"]), _text(row["subject_id"]),
            _text(row["region"]) if row["region"] is not None else None,
            _token(row["direction"]) if row["direction"] is not None else None,
        )
        valid_from, valid_to = _date(row["valid_from"]), _date(row["valid_to"])
        if valid_from and valid_to and valid_from > valid_to:
            raise ValueError(f"国家因子库条目的适用日期倒置：{entry['verification_id']}")
        value, unit = _decimal(row["value"]), _text(row["unit"])
        _check_conversion(entry["original_value"], entry["original_unit"], value, unit)
        factor = NationalDefaultFactor(
            **entry, value=value, unit=unit, valid_from=valid_from, valid_to=valid_to,
            applicability_evidence=_text(row["applicability_evidence"]),
        )
        scope = bindings.setdefault(key, [])
        if factor in scope:
            raise ValueError(f"国家因子库条目的适用绑定重复：{factor.verification_id}")
        scope.append(factor)
    return entries, {key: tuple(factors) for key, factors in bindings.items()}


def _load_asset(content):
    return _parse_asset(content)[1]


@cache
def _national_asset():
    return _parse_asset(files("packages.standards").joinpath(ASSET_NAME).read_text(encoding="utf-8"))


def _bindings():
    return _national_asset()[1]


def national_factor_reference_view(standard_ids=None) -> tuple[tuple[VerifiedNationalFactorEntry, bool], ...]:
    """Show verified source entries independently of whether this host can use their bindings."""
    entries, bindings = _national_asset()
    active_ids = frozenset(standard_ids) if standard_ids is not None else None
    applied = {
        item.verification_id
        for (standard_id, _, _, _, _), factors in bindings.items()
        if active_ids is None or standard_id in active_ids
        for item in factors
    }
    return tuple((VerifiedNationalFactorEntry(**entry), key in applied) for key, entry in entries.items())


def national_default_regions(standard_id, role, subject_id, *, direction):
    """Describe configured scopes; callers still resolve for their reporting period."""
    return tuple(sorted(
        region for sid, field, subject, region, flow in _bindings()
        if (sid, field, subject, flow) == (standard_id, role, subject_id, direction)
        and region is not None
    ))


def resolve_national_default(
    standard_id: str,
    role: str,
    subject_id: str,
    period: AccountingPeriod,
    *,
    region: str | None = None,
    direction: str | None = None,
    verification_id: str | None = None,
) -> NationalDefaultFactor | None:
    """Find an unambiguous verified entry covering the entire requested period."""

    if not isinstance(period, AccountingPeriod):
        raise TypeError("国家因子库查询须提供核算期间。")
    matches = [
        factor
        for factor in _bindings().get((standard_id, role, subject_id, region, direction), ())
        if (verification_id is None or verification_id == factor.verification_id)
        and (factor.valid_from is None or factor.valid_from <= period.start)
        and (factor.valid_to is None or period.end <= factor.valid_to)
    ]
    if len(matches) != 1:
        return None
    selected = matches[0]
    resolver_subject = (
        subject_id if _TOKEN.fullmatch(subject_id)
        else "national.subject." + sha256(subject_id.encode("utf-8")).hexdigest()
    )
    context = ParameterResolutionContext(
        parameter_id=_PARAMETER_ID, standard_id=standard_id, accounting_period=period,
        subject_id=resolver_subject, region=region, emission_source_type=direction,
    )
    resolution, binding = resolve_bound_national_factor(selected, context)
    return selected if binding is not None and not resolution.blocked else None


def resolve_bound_national_factor(selected, context):
    """Resolve an already qualified national binding for a concrete parameter."""

    standard_id = context.standard_id
    factor = Factor(
        selected.factor_id, context.parameter_id, context.subject_id,
        context.parameter_type or ParameterType.EMISSION_FACTOR,
        selected.value, selected.unit, selected.verification_id, ValueType.GOVERNMENT_PUBLISHED,
        ReviewStatus.VERIFIED, source_id=selected.source_id, source_location=selected.source_location,
        applicable_standard_ids=(standard_id,), valid_from=selected.valid_from, valid_to=selected.valid_to,
        factor_year=selected.factor_year,
    )
    rule = RuleDefinition(
        "NCSC-VERIFIED-DEFAULT", "parameter_selection", RuleRelation.BASE,
        "按经核验且适用的国家温室气体排放因子库绑定取值。",
        standard_id=standard_id, parameter_id=context.parameter_id, origin=RuleOrigin.SOFTWARE_DERIVED,
        selection_policy=ParameterSelectionPolicy.OFFICIAL_LATEST, evidence_source_id=selected.source_id,
    )
    binding = ReferenceBindingEvidence(
        selected.verification_id, factor.factor_id, factor.parameter_id, factor.subject_id, selected.source_id,
        selected.source_id, "国家温室气体排放因子库", (standard_id,),
        selected.valid_from, selected.valid_to, context.region, source_version=selected.source_version,
    )
    resolver = ParameterResolver(_SelectionRepository(factor), industry_rules=(rule,), reference_bindings=(binding,))
    resolution = resolver.resolve(context)
    actual_binding = resolver.reference_binding_for(resolution).binding
    if actual_binding is not None:
        resolution = replace(
            resolution, selection_reason=(
                f"采用国家温室气体排放因子库（{selected.verification_id}，版本 {selected.source_version}）；"
                f"{selected.source_url}；{selected.source_location}；"
                f"原始值 {selected.original_value} {selected.original_unit}。"
            ),
        )
    return resolution, actual_binding
