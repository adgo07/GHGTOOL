"""Verified national-library entries and exact local applicability bindings."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
from functools import cache
from hashlib import sha256
from importlib.resources import files
import json
import re
from urllib.parse import urlsplit

from packages.core.models import AccountingPeriod, Factor, NationalFactorSnapshot, ParameterType, ReviewStatus, ValueType
from packages.core.parameter_resolution import ParameterResolutionContext, ParameterResolver, ReferenceBindingEvidence, accounting_local_date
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
_LATEST_PUBLISHED = "latest_published"
_LATEST_AVAILABLE_EDITION = "latest_available_edition"
_SOURCE_HOSTS = {
    "NCSC-FACTOR-DB": frozenset({"data.ncsc.org.cn"}),
}
_PUBLICATION_HOSTS = frozenset({"www.mee.gov.cn", "data.ncsc.org.cn"})
_RELEASE_HOSTS = frozenset({"www.mee.gov.cn"})
_LIFECYCLE_STATE = frozenset({"withdrawn", "superseded", "scope_narrowed"})
_EQUIVALENT_UNITS = {
    ("kgCH₄/(head·year)", "kgCH₄/(年·头或只)"),
    ("kgN₂O/(head·year)", "kgN₂O/(年·头或只)"),
    ("kgCH₄/(年·头或只)", "kgCH₄/(年·头或只)"),
    ("kgN₂O/(年·头或只)", "kgN₂O/(年·头或只)"),
    ("kgN₂O-N/(kgNH₃-N+NOx-N)", "tN₂O-N/tN"),
    ("kgCF₄/t-Al", "kgCF₄/t铝"),
    ("kgC₂F₆/t-Al", "kgC₂F₆/t铝"),
}


@dataclass(frozen=True, slots=True)
class VerifiedNationalFactorEntry:
    verification_id: str
    factor_id: str
    original_value: Decimal | str
    original_unit: str
    source_id: str
    source_version: str
    source_url: str
    source_location: str
    factor_year: int | None
    applicability: str
    edition_year: int | None = None
    published_at: date | None = None
    available_from: date | None = None
    publication_source_url: str | None = None
    database_release_source_url: str | None = None
    checked_at: date | None = None
    reference_only: bool = False
    excluded_binding_standard_ids: tuple[str, ...] = ()
    asset_version: str = ""
    asset_sha256: str = ""
    entry_revision: int = 1
    lifecycle_status: str = "active"

    @property
    def value_text(self) -> str:
        return format(self.original_value, "f") if isinstance(self.original_value, Decimal) else self.original_value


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
    edition_year: int | None = None
    published_at: date | None = None
    available_from: date | None = None
    verified_as_of: date | None = None
    publication_source_url: str | None = None
    database_release_source_url: str | None = None
    checked_at: date | None = None
    reference_only: bool = False
    excluded_binding_standard_ids: tuple[str, ...] = ()
    selection_policy: str = "exact"
    asset_version: str = ""
    asset_sha256: str = ""
    entry_revision: int = 1
    binding_id: str = ""
    binding_revision: int = 1
    lifecycle_status: str = "active"
    lifecycle_effective_from: date | None = None


class NationalFactorAssetError(ValueError):
    """An invalid asset must not be treated as an absent default."""

    user_message = "内置国家因子库资料无法读取或校验。请联系维护人员核对软件包。"


class NationalFactorBindingOverlapError(NationalFactorAssetError):
    user_message = "内置国家因子库有重叠的适用绑定，无法确定采用值。请联系维护人员核对软件包。"


@dataclass(frozen=True, slots=True)
class _LifecycleEvent:
    binding: NationalDefaultFactor
    effective_from: date
    action: str
    replacement_id: str | None
    evidence_url: str
    reason: str


class _AssetBindings(dict):
    def __init__(self, scopes, events, introduced):
        super().__init__(scopes)
        self.events = events
        self.introduced = introduced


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


def _reference_value(value):
    value = _text(value)
    if value in {"/", "--"}:
        return value
    lower, separator, upper = value.partition("~")
    if not separator:
        return _decimal(value)
    if _decimal(lower) > _decimal(upper):
        raise ValueError(f"国家因子库资料区间端点倒置：{value}")
    return value


def _official_url(value, verification_id, hosts):
    url = urlsplit(_text(value))
    if (url.scheme != "https" or not url.hostname or "@" in url.netloc or url.port is not None
            or (hosts is not None and url.hostname not in hosts)):
        raise ValueError(f"国家因子库条目缺少有效的官方来源链接：{verification_id}")
    return value


def asset_digest(asset):
    canonical = json.dumps(asset, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(canonical.encode("utf-8")).hexdigest()


def _revision(value):
    if type(value) is not int or value < 1:
        raise ValueError("国家因子库修订号须为正整数。")
    return value


def _binding_key(row):
    return (
        _token(row["standard_id"]), _token(row["role"]), _text(row["subject_id"]),
        _text(row["region"]) if row["region"] is not None else None,
        _token(row["direction"]) if row["direction"] is not None else None,
    )


def binding_identity(row):
    historical_key = (*_binding_key(row), row["verification_id"], row["valid_from"], row["valid_to"])
    return _token(row.get("binding_id", "ncsc.binding." + asset_digest(historical_key)))


def _read_asset(content):
    asset = json.loads(content, object_pairs_hook=_unique_fields)
    required = {"asset_version", "entries", "bindings"}
    if not isinstance(asset, dict) or not required <= set(asset) <= required | {"lifecycle", "previous_asset_sha256"}:
        raise ValueError("国家因子库资料结构无效。")
    if not all(isinstance(asset.get(field, []), list) for field in ("entries", "bindings", "lifecycle")):
        raise ValueError("国家因子库条目、绑定及生命周期应使用列表。")
    if "previous_asset_sha256" in asset and not re.fullmatch(r"[0-9a-f]{64}", _text(asset["previous_asset_sha256"])):
        raise ValueError("国家因子库上版摘要无效。")
    return asset


def _date(value):
    if value is None:
        return None
    parsed = date.fromisoformat(_text(value))
    if parsed.isoformat() != value:
        raise ValueError("国家因子库日期必须是 YYYY-MM-DD。")
    return parsed


def _year(value, field, verification_id):
    if value is not None and (type(value) is not int or not 1 <= value <= 9999):
        raise ValueError(f"国家因子库{field}无效：{verification_id}")
    return value


def _check_conversion(original_value, original_unit, value, unit, *, denominator_qualifier=None):
    """Verify scale conversions exactly, without changing the physical quantity."""

    if denominator_qualifier is not None:
        # The exact material basis remains in the source and its use-specific
        # binding. The calculator expresses that material's tonnes as "t".
        old_numerator, _, old_denominator = original_unit.partition("/")
        numerator, _, denominator = unit.partition("/")
        subscripts = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
        accepted_denominators = {prefix + separator + denominator_qualifier
                                 for prefix in ("t", "吨") for separator in ("", " ")}
        valid = (
            old_denominator in accepted_denominators and denominator == "t"
            and old_numerator.replace(" ", "").translate(subscripts) == numerator.replace(" ", "").translate(subscripts)
            and original_value == value
        )
    elif original_unit == unit or ("".join(original_unit.split()), unit) in _EQUIVALENT_UNITS:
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


def _parse_asset(content, *, production=False):
    asset = _read_asset(content)
    asset_version = _token(asset["asset_version"])
    digest = asset_digest(asset)
    if production:
        version = re.fullmatch(r"ncsc-verified-v([1-9][0-9]*)", asset_version)
        if version is None:
            raise ValueError("国家因子库生产包版次应使用 ncsc-verified-vN。")
        if int(version[1]) >= 21 and not {"previous_asset_sha256", "lifecycle"} <= set(asset):
            raise ValueError("国家因子库生产包缺少上版摘要或生命周期字段。")
    entries = {}
    factor_ids = set()
    revisions = {}
    for row in asset["entries"]:
        verification_id = _token(row["verification_id"])
        factor_id = _token(row["factor_id"])
        if verification_id in entries or factor_id in factor_ids:
            raise ValueError(f"国家因子库核验标识或因子标识重复：{verification_id}")
        source_id = _token(row["source_id"])
        hosts = _SOURCE_HOSTS.get(source_id)
        if production and hosts is None:
            raise ValueError(f"国家因子库来源类型未经批准：{source_id}")
        source_url = _official_url(row["source_url"], verification_id, hosts)
        published_at = _date(row.get("published_at"))
        available_from = _date(row.get("available_from"))
        checked_at = _date(row.get("checked_at"))
        reference_only = row.get("reference_only", False)
        if type(reference_only) is not bool:
            raise ValueError(f"国家因子库条目的用途标记无效：{verification_id}")
        exclusions = row.get("excluded_binding_standard_ids", [])
        if not isinstance(exclusions, list) or len(set(map(_token, exclusions))) != len(exclusions):
            raise ValueError(f"国家因子库条目的冲突适用范围无效：{verification_id}")
        if published_at is not None and available_from is not None and available_from < published_at:
            raise ValueError(f"国家因子库条目的可用日期早于发布日期：{verification_id}")
        if checked_at is not None and (available_from or published_at or date.min) > checked_at:
            raise ValueError(f"国家因子库条目的核验日期早于公开日期：{verification_id}")
        entries[verification_id] = {
            "verification_id": verification_id,
            "factor_id": factor_id,
            "original_value": _reference_value(row["value"]),
            "original_unit": _text(row["unit"]),
            "source_id": source_id,
            "source_version": _token(row["source_version"]),
            "source_url": source_url,
            "source_location": _text(row["source_location"]),
            "factor_year": _year(row["factor_year"], "因子数据年份", verification_id),
            "applicability": _text(row["applicability"]),
            "edition_year": _year(row.get("edition_year"), "版次年份", verification_id),
            "published_at": published_at,
            "available_from": available_from,
            "publication_source_url": (
                _official_url(row["publication_source_url"], verification_id, _PUBLICATION_HOSTS if hosts else None)
                if row.get("publication_source_url") is not None else None
            ),
            "database_release_source_url": (
                _official_url(row["database_release_source_url"], verification_id, _RELEASE_HOSTS if hosts else None)
                if row.get("database_release_source_url") is not None else None
            ),
            "checked_at": checked_at,
            "reference_only": reference_only,
            "excluded_binding_standard_ids": tuple(exclusions),
            "asset_version": asset_version,
            "asset_sha256": digest,
            "entry_revision": _revision(row.get("entry_revision", 1)),
        }
        predecessor = row.get("revises_verification_id")
        if predecessor is not None:
            revisions[verification_id] = _token(predecessor)
        factor_ids.add(factor_id)

    revised = set()
    for verification_id, entry in entries.items():
        predecessor = revisions.get(verification_id)
        if entry["entry_revision"] == 1 and predecessor is None:
            continue
        previous = entries.get(predecessor)
        if (previous is None or previous["entry_revision"] + 1 != entry["entry_revision"]
                or previous["source_id"] != entry["source_id"] or predecessor in revised):
            raise ValueError(f"国家因子库条目修订链无效：{verification_id}")
        revised.add(predecessor)

    bindings = {}
    by_id = {}
    for row in asset["bindings"]:
        entry = entries.get(_token(row["verification_id"]))
        if entry is None:
            raise ValueError(f"国家因子库绑定引用未知条目：{row['verification_id']}")
        if entry["reference_only"]:
            raise ValueError(f"国家因子库条目只供指定场景查阅：{entry['verification_id']}")
        if not isinstance(entry["original_value"], Decimal):
            value_kind = "原表缺值" if entry["original_value"] in {"/", "--"} else "区间"
            raise ValueError(f"国家因子库{value_kind}只供查阅：{entry['verification_id']}")
        key = _binding_key(row)
        if key[0] in entry["excluded_binding_standard_ids"]:
            raise ValueError(f"国家因子库条目在该版标准的行业视图存在口径冲突：{entry['verification_id']}")
        valid_from, valid_to = _date(row["valid_from"]), _date(row["valid_to"])
        if valid_from and valid_to and valid_from > valid_to:
            raise ValueError(f"国家因子库条目的适用日期倒置：{entry['verification_id']}")
        value, unit = _decimal(row["value"]), _text(row["unit"])
        qualifier = row.get("denominator_qualifier")
        _check_conversion(
            entry["original_value"], entry["original_unit"], value, unit,
            denominator_qualifier=_text(qualifier) if qualifier is not None else None,
        )
        selection_policy = row.get("selection_policy", "exact")
        if selection_policy not in {"exact", _LATEST_PUBLISHED, _LATEST_AVAILABLE_EDITION}:
            raise ValueError(f"国家因子库条目的选择规则无效：{entry['verification_id']}")
        if selection_policy == _LATEST_PUBLISHED and not all(
            entry[field] for field in (
                "edition_year", "published_at", "publication_source_url", "available_from",
                "database_release_source_url", "checked_at",
            )
        ):
            raise ValueError(f"国家因子库最新发布规则缺少可追溯日期：{entry['verification_id']}")
        if selection_policy == _LATEST_AVAILABLE_EDITION and not all(
            entry[field] for field in ("edition_year", "available_from", "database_release_source_url", "checked_at")
        ):
            raise ValueError(f"国家因子库版次选择缺少可追溯日期：{entry['verification_id']}")
        binding_id = binding_identity(row)
        factor = NationalDefaultFactor(
            **entry, value=value, unit=unit, valid_from=valid_from, valid_to=valid_to,
            applicability_evidence=_text(row["applicability_evidence"]), selection_policy=selection_policy,
            binding_id=binding_id, binding_revision=_revision(row.get("binding_revision", 1)),
        )
        scope = bindings.setdefault(key, [])
        if scope and scope[0].selection_policy != selection_policy:
            raise ValueError(f"同一国家因子库适用口径使用了不同的选择规则：{key}")
        if binding_id in by_id:
            raise ValueError(f"国家因子库条目的适用绑定重复：{factor.verification_id}／{binding_id}")
        scope.append(factor)
        by_id[binding_id] = (key, factor)
    events, introduced = _parse_lifecycle(asset.get("lifecycle", []), by_id, revisions)
    _validate_overlaps(bindings, events, introduced)
    return entries, _AssetBindings({key: tuple(factors) for key, factors in bindings.items()}, events, introduced)


def _rank(factor):
    if factor.selection_policy == _LATEST_PUBLISHED:
        return factor.published_at, factor.edition_year
    if factor.selection_policy == _LATEST_AVAILABLE_EDITION:
        return factor.edition_year, factor.available_from
    return ()


def _starts(factor):
    return factor.valid_from or date.min


def _ends(factor):
    return factor.valid_to or date.max


def _parse_lifecycle(rows, by_id, revisions):
    events, introduced = {}, {}
    for row in rows:
        target = _token(row["binding_id"])
        action = row["action"]
        effective = _date(row["effective_from"])
        if (not set(row) <= {"binding_id", "action", "effective_from", "replacement_binding_id", "evidence_url", "reason"}
                or target not in by_id or target in events or effective is None or action not in _LIFECYCLE_STATE):
            raise ValueError(f"国家因子库生命周期事件无效或重复：{target}")
        scope, factor = by_id[target]
        visible_from = factor.published_at or factor.available_from or date.min
        if effective < visible_from:
            raise ValueError(f"国家因子库生命周期事件不能早于原绑定公开日期：{target}")
        replacement_id = row.get("replacement_binding_id")
        if action == "superseded" or (action == "scope_narrowed" and replacement_id is not None):
            replacement_id = _token(replacement_id)
            replacement_scope, replacement = by_id.get(replacement_id, (None, None))
            if (replacement_scope != scope or replacement_id in introduced or replacement_id == target
                    or replacement.binding_revision != factor.binding_revision + 1
                    or max(replacement.published_at or date.min, replacement.available_from or date.min) > effective):
                raise ValueError(f"国家因子库替代绑定的范围、修订号或生效日期不符：{target} → {replacement_id}")
            old_bounds = _starts(factor), _ends(factor)
            new_bounds = _starts(replacement), _ends(replacement)
            if action == "scope_narrowed":
                if not (old_bounds[0] <= new_bounds[0] <= new_bounds[1] <= old_bounds[1]) or old_bounds == new_bounds:
                    raise ValueError(f"国家因子库替代绑定须缩小原适用期间：{target} → {replacement_id}")
            elif new_bounds != old_bounds:
                raise ValueError(f"国家因子库替代绑定的适用期间发生变化：{target} → {replacement_id}")
            if (replacement.verification_id != factor.verification_id and
                    revisions.get(replacement.verification_id) != factor.verification_id and
                    _rank(replacement) <= _rank(factor)):
                raise ValueError(f"国家因子库替代条目须使用明确修订或后续版次：{target} → {replacement_id}")
            introduced[replacement_id] = effective
        elif replacement_id is not None:
            raise ValueError(f"国家因子库撤回事件不能指定替代绑定：{target}")
        events[target] = _LifecycleEvent(
            factor, effective, action, replacement_id,
            _official_url(row["evidence_url"], target, _PUBLICATION_HOSTS), _text(row["reason"]),
        )
    for binding_id, (_, factor) in by_id.items():
        if factor.binding_revision > 1 and binding_id not in introduced:
            raise ValueError(f"国家因子库绑定修订缺少对应生命周期事件：{binding_id}")
    for binding_id, event in events.items():
        if event.effective_from <= introduced.get(binding_id, date.min):
            raise ValueError(f"国家因子库生命周期事件的日期顺序无效：{binding_id}")
    return events, introduced


def _validate_overlaps(bindings, events, introduced):
    for scope, factors in bindings.items():
        for index, left in enumerate(factors):
            for right in factors[index + 1:]:
                if _rank(left) != _rank(right) or max(_starts(left), _starts(right)) > min(_ends(left), _ends(right)):
                    continue
                pair = (left, right)
                start = max(
                    max(item.published_at or date.min, item.available_from or date.min,
                        introduced.get(item.binding_id, date.min))
                    for item in pair
                )
                retirement = [events[item.binding_id].effective_from for item in pair if item.binding_id in events]
                if retirement and start >= min(retirement):
                    continue
                raise NationalFactorBindingOverlapError(
                    f"国家因子库适用绑定重叠：{scope}；"
                    f"{left.verification_id}／{left.binding_id} 与 {right.verification_id}／{right.binding_id}。"
                )


def _load_asset(content):
    return _parse_asset(content)[1]


@cache
def _national_asset():
    try:
        return _parse_asset(
            files("packages.standards").joinpath(ASSET_NAME).read_text(encoding="utf-8"), production=True,
        )
    except NationalFactorAssetError:
        raise
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise NationalFactorAssetError(f"国家因子库资料加载失败：{exc}") from exc


def _bindings():
    return _national_asset()[1]


def _selection_date(as_of):
    if as_of is not None and (not isinstance(as_of, date) or isinstance(as_of, datetime)):
        raise TypeError("国家因子库查询时点须为日期。")
    return accounting_local_date() if as_of is None else as_of


def _lifecycle_parts(bindings):
    return getattr(bindings, "events", {}), getattr(bindings, "introduced", {})


def _binding_status(factor, events, introduced, selection_date):
    retirement = events.get(factor.binding_id)
    if retirement is not None and retirement.effective_from <= selection_date:
        return retirement.action, retirement.effective_from
    available = max(factor.published_at or date.min, factor.available_from or date.min,
                    introduced.get(factor.binding_id, date.min))
    return ("pending", available) if available > selection_date else ("active", None)


def national_factor_binding_history(verification_id, entry_revision=1, *, as_of=None):
    """Return immutable binding identities with their lifecycle state at the selection date."""
    bindings = _bindings()
    events, introduced = _lifecycle_parts(bindings)
    selection_date = _selection_date(as_of)
    history = []
    for scope, factors in bindings.items():
        for factor in factors:
            if (factor.verification_id, factor.entry_revision) == (verification_id, entry_revision):
                status, effective = _binding_status(factor, events, introduced, selection_date)
                history.append((scope, replace(factor, lifecycle_status=status, lifecycle_effective_from=effective)))
    return tuple(history)


def national_factor_reference_view(standard_ids=None, *, as_of=None) -> tuple[tuple[VerifiedNationalFactorEntry, bool], ...]:
    """Show verified source entries independently of whether this host can use their bindings."""
    entries, bindings = _national_asset()
    active_ids = frozenset(standard_ids) if standard_ids is not None else None
    selection_date = _selection_date(as_of)
    events, introduced = _lifecycle_parts(bindings)
    bound, states = set(), {}
    for (standard_id, _, _, _, _), factors in bindings.items():
        for factor in factors:
            status, _ = _binding_status(factor, events, introduced, selection_date)
            states.setdefault(factor.verification_id, set()).add(status)
            if status == "active" and (active_ids is None or standard_id in active_ids):
                bound.add(factor.verification_id)
    reference = []
    for key, entry in entries.items():
        statuses = states.get(key, set())
        public_from = max(entry["published_at"] or date.min, entry["available_from"] or date.min)
        default_status = "pending" if public_from > selection_date else "active"
        # A source entry can retain active uses while another binding is retired.
        status = next((status for status in ("active", "pending", "scope_narrowed", "superseded", "withdrawn")
                       if status in statuses), default_status)
        reference.append((VerifiedNationalFactorEntry(**entry, lifecycle_status=status), key in bound))
    return tuple(reference)


def national_default_regions(standard_id, role, subject_id, *, direction):
    """Describe configured scopes; callers still resolve for their reporting period."""
    return tuple(sorted(
        region for sid, field, subject, region, flow in _bindings()
        if (sid, field, subject, flow) == (standard_id, role, subject_id, direction)
        and region is not None
    ))


def _applicable_national(key, period, as_of):
    if not isinstance(period, AccountingPeriod):
        raise TypeError("国家因子库查询须提供核算期间。")
    as_of = _selection_date(as_of)
    bindings = _bindings()
    events, introduced = _lifecycle_parts(bindings)
    scope = bindings.get(key, ())
    covered = [factor for factor in scope if _starts(factor) <= period.start and period.end <= _ends(factor)]
    retirements = [events[factor.binding_id] for factor in covered
                   if factor.binding_id in events and events[factor.binding_id].effective_from <= as_of]
    applicable = [factor for factor in covered
                  if max(factor.published_at or date.min, introduced.get(factor.binding_id, date.min)) <= as_of
                  and all(not _blocks_fallback(retirement, factor, events) for retirement in retirements)]
    latest_required = bool(applicable) and applicable[0].selection_policy == _LATEST_PUBLISHED
    if latest_required:
        latest = max(map(_rank, applicable))
        applicable = [factor for factor in applicable if _rank(factor) == latest]
    available = [factor for factor in applicable if (factor.available_from or date.min) <= as_of]
    return available, latest_required and not available, as_of, retirements, covered


def _blocks_fallback(retirement, factor, events):
    if retirement.binding.binding_id == factor.binding_id:
        return True
    if _rank(factor) > _rank(retirement.binding):
        return False
    successor = retirement.replacement_id
    while successor is not None:
        if factor.binding_id == successor:
            return False
        following = events.get(successor)
        successor = following.replacement_id if following is not None else None
    return True


def national_latest_unavailable(standard_id, role, subject_id, period, *, region=None, direction=None, as_of=None):
    """Tell callers when an already published factor awaits an available library edition."""

    _, waiting_for_edition, _, _, _ = _applicable_national((standard_id, role, subject_id, region, direction), period, as_of)
    return waiting_for_edition


def national_default_lifecycle_status(
    standard_id, role, subject_id, period, *, region=None, direction=None, as_of=None,
    verification_id=None, factor_id=None,
):
    """Explain a missing retired default for this scope, period and selection date."""
    key = standard_id, role, subject_id, region, direction
    candidates, _, _, retirements, covered = _applicable_national(key, period, as_of)
    if candidates:
        rank = max(map(_rank, candidates))
        candidates = [factor for factor in candidates if _rank(factor) == rank]
    if any((verification_id is None or verification_id == factor.verification_id)
           and (factor_id is None or factor_id == factor.factor_id) for factor in candidates):
        return None
    requested = [factor for factor in covered
                 if (verification_id is None or verification_id == factor.verification_id)
                 and (factor_id is None or factor_id == factor.factor_id)]
    events = {event.binding.binding_id: event for event in retirements}
    retired = [event for event in retirements if any(_blocks_fallback(event, factor, events) for factor in requested)]
    return max(retired, key=lambda event: event.effective_from).action if retired else None


def national_lifecycle_message(status):
    return {
        "withdrawn": "原适用的国家库因子在本次选择日已撤回，不能沿用旧值。",
        "superseded": "原选用的国家库因子在本次选择日已有替代版本，请重新选择。",
        "scope_narrowed": "国家库因子适用范围在本次选择日已缩小，当前输入不符合新范围。",
    }.get(status)


def resolve_national_default(
    standard_id: str,
    role: str,
    subject_id: str,
    period: AccountingPeriod,
    *,
    region: str | None = None,
    direction: str | None = None,
    verification_id: str | None = None,
    factor_id: str | None = None,
    as_of: date | None = None,
) -> NationalDefaultFactor | None:
    """Select by exact applicability and the verified publication history."""

    applicable, _, as_of, _, _ = _applicable_national((standard_id, role, subject_id, region, direction), period, as_of)
    if applicable:
        highest_rank = max(map(_rank, applicable))
        applicable = [factor for factor in applicable if _rank(factor) == highest_rank]
    if len(applicable) > 1:
        raise NationalFactorBindingOverlapError(
            "国家因子库适用绑定重叠：" + "、".join(factor.binding_id for factor in applicable)
        )
    matches = [
        factor for factor in applicable
        if (verification_id is None or verification_id == factor.verification_id)
        and (factor_id is None or factor_id == factor.factor_id)
    ]
    if len(matches) != 1:
        return None
    selected = replace(matches[0], verified_as_of=as_of)
    resolver_subject = (
        subject_id if _TOKEN.fullmatch(subject_id)
        else "national.subject." + sha256(subject_id.encode("utf-8")).hexdigest()
    )
    context = ParameterResolutionContext(
        parameter_id=_PARAMETER_ID, standard_id=standard_id, accounting_period=period,
        subject_id=resolver_subject, region=region, emission_source_type=direction, as_of=as_of,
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
        national_factor=NationalFactorSnapshot(
            verification_id=selected.verification_id, entry_revision=selected.entry_revision,
            binding_id=selected.binding_id, binding_revision=selected.binding_revision,
            asset_version=selected.asset_version, asset_sha256=selected.asset_sha256,
            published_at=selected.published_at, source_url=selected.source_url,
            original_value=str(selected.original_value), original_unit=selected.original_unit,
        ) if selected.binding_id else None,
    )
    resolver = ParameterResolver(_SelectionRepository(factor), industry_rules=(rule,), reference_bindings=(binding,))
    resolution = resolver.resolve(context)
    actual_binding = resolver.reference_binding_for(resolution).binding
    if actual_binding is not None:
        dates = [
            f"{label} {value}" for label, value in (
                ("库版次年", selected.edition_year), ("数据年", selected.factor_year),
                ("因子来源发布日期", selected.published_at), ("库可用基准日", selected.available_from),
                ("逐项实查日期", selected.checked_at), ("本次选择日期", selected.verified_as_of),
            ) if value is not None
        ]
        date_evidence = "；".join(dates) + "。" if dates else ""
        resolution = replace(
            resolution, selection_reason=(
                f"采用国家温室气体排放因子库（{selected.verification_id}，版本 {selected.source_version}）；"
                f"{selected.source_url}；{selected.source_location}；"
                f"原始值 {selected.original_value} {selected.original_unit}。{date_evidence}"
                + (f"发布出处 {selected.publication_source_url}。" if selected.publication_source_url else "")
                + (f"库版发布日期出处 {selected.database_release_source_url}。" if selected.database_release_source_url else "")
            ),
        )
    return resolution, actual_binding
