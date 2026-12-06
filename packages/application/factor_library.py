"""Read-only views of official factor entries and standard-specific take-up conditions."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date
from functools import cached_property, lru_cache
from importlib.resources import files
import json
import re
import unicodedata

from packages.core.models import AccountingPeriod, ParameterType, PeriodType, ReviewStatus, ValueType
from packages.standards import industry_factor_policy as annual
from packages.standards import industry_electricity_scope as power
from packages.standards.catalog import StandardCatalogRecord
from packages.standards.national_default_factors import (
    VerifiedNationalFactorEntry,
    national_factor_binding_history,
)

from .catalog_queries import CatalogQueryService, national_reference_status
from .standard_registry import default_standard_registry


GENERAL = "gbt_32150_2025"
CARBON = "gbt_32151_34_2024"
LIBRARY_AVAILABLE = "国家库可用"
NEEDS_CONTEXT = "待补适用条件"
NEEDS_EVIDENCE = "需提供取值依据"
NEEDS_MEASUREMENT = "需实测"
RESOLVED = "本条件下适用"
NO_MATCH = "本条件下无适用值"
FLOW_LABEL = {"purchase": "购入", "purchased": "购入", "export": "输出", "exported": "输出"}


class AnnualFactorLibraryAssetError(ValueError):
    """The installed annual position index is unavailable or invalid."""

    user_message = "年度适用性资料无法读取或校验，请检查软件所附资料。"


@dataclass(frozen=True, slots=True)
class NationalLibraryRow:
    entry: VerifiedNationalFactorEntry
    bound: bool
    name: str
    category: str
    status: str

    @property
    def official_number(self) -> str:
        match = re.search(r"(?:条目编号|原编号|因子编号)\s*[:：]?\s*([\w.-]+)", self.entry.source_location)
        return match[1] if match else ""


@dataclass(frozen=True, slots=True)
class StandardLibraryRow:
    key: str
    activity: str
    parameter: str
    unit: str
    status: str
    notes: str
    audit_status: str = ""
    kind: str = "排放因子"
    references: tuple[tuple[str, str], ...] = ()
    required_conditions: tuple[tuple[str, str], ...] = ()
    value: str = ""
    source: str = ""
    source_location: str = ""
    direction: str = ""
    evidence: str = ""
    national_entry_key: tuple[str, int] | None = None


def _search(text, *values):
    terms = unicodedata.normalize("NFKC", text).casefold().split()
    haystack = " ".join(unicodedata.normalize("NFKC", str(value)).casefold() for value in values if value)
    compact = "".join(haystack.split())
    return all(term in haystack or term in compact for term in terms)


@lru_cache(maxsize=1)
def _annual_audit():
    try:
        file = files("packages.standards").joinpath("annual_factor_library.json")
        document = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise AnnualFactorLibraryAssetError(AnnualFactorLibraryAssetError.user_message) from error
    if (not isinstance(document, dict) or document.get("schema_version") != 1
            or not isinstance(document.get("standards"), dict)):
        raise AnnualFactorLibraryAssetError(AnnualFactorLibraryAssetError.user_message)
    return document["standards"]


def _annual_rows(standard_id):
    records = _annual_audit().get(standard_id)
    spec = _annual_spec(standard_id)
    tables = {"header": ("企业信息", spec["headers"]), **spec["tables"]}
    positions = {(f"{table}.{field}", label, unit)
                 for table, (_, fields) in tables.items() for field, label, unit in fields}
    if not isinstance(records, dict) or not records or not all(
        isinstance(raw, list) and len(raw) == 5 and all(isinstance(value, str) for value in raw)
        and (key.partition("@")[0], raw[1], raw[2]) in positions
        for key, raw in records.items()
    ):
        raise AnnualFactorLibraryAssetError(AnnualFactorLibraryAssetError.user_message)
    return tuple(_audit_row(key, raw) for key, raw in records.items())


@lru_cache(maxsize=None)
def _annual_spec(standard_id):
    from .enterprise_accounting import industry_module

    return industry_module(standard_id).FORM_SPEC


def _national_row(entry, bound):
    location = entry.source_location.split("。", 1)[0]
    parts = location.split("／")
    category = parts[0]
    if category == "其他核算场景":
        prefixes = {"行业企业排放因子", "按排放源类别", "按行业"}
        category = next((part for part in parts[1:] if part not in prefixes), category)
        category = category.split("-", 1)[0]
    else:
        category = category.split("-", 1)[0]
    name = " · ".join(parts[-3:]) if len(parts) > 1 else location
    return NationalLibraryRow(entry, bound, name, category, national_reference_status(bound, entry.lifecycle_status))


def _date_search_terms(value):
    return (value, f"{value.year}年{value.month}月{value.day}日") if value else ()


@lru_cache(maxsize=256)
def _binding_history(verification_id, revision, as_of):
    return national_factor_binding_history(verification_id, revision, as_of=as_of)


def _audit_row(key, raw):
    activity, parameter, unit, audit_status, notes = raw
    kind = "排放因子"
    if any(term in parameter for term in ("氧化率", "含碳量", "热值", "转化率", "质量分数")):
        kind = "参数"
    status = audit_status
    if audit_status == "按原文取得专门证据":
        kind = "取值要求"
        status = NEEDS_MEASUREMENT if any(term in notes for term in ("按 GB/T 1876 抽检", "矿井合法实测")) else NEEDS_EVIDENCE
    elif audit_status == LIBRARY_AVAILABLE:
        status = NEEDS_CONTEXT
    return StandardLibraryRow(key, activity, parameter, unit, status, notes, audit_status=audit_status,
                              kind=kind, direction=key.partition("@")[2])


def _power_conditions(standard, table, row, conditions):
    if row.unit not in annual.ELECTRIC_UNITS or standard == annual.GRID:
        return ()
    return tuple((key, label) for key, label, _ in power.scope_form_fields(standard, table)
                 if key == power.SCOPE_COLUMN[0]
                 or (key == power.FALLBACK_PROOF_COLUMN[0]
                     and conditions.get(power.SCOPE_COLUMN[0]) == power.NATIONAL_FALLBACK_POWER)
                 or (key == power.SUPPLY_PROOF_COLUMN[0]
                     and conditions.get(power.SCOPE_COLUMN[0]) not in (power.MARKET_POWER, power.DIRECT_NONFOSSIL_POWER)))


def _annual_conditions(standard, table, field, row, conditions):
    if row.audit_status != LIBRARY_AVAILABLE:
        return ()
    if standard == annual.GRID and table == "header":
        return (("province", "省级电网边界"),)
    if row.unit in annual.ELECTRIC_UNITS:
        scope = conditions.get(power.SCOPE_COLUMN[0])
        scoped_conditions = _power_conditions(standard, table, row, conditions)
        zero = scope in (power.MARKET_POWER, power.DIRECT_NONFOSSIL_POWER) or (
            standard == power.SULFURIC_ACID and conditions.get("power_category") in power.SULFURIC_ACID_ZERO_POWER
        )
        if zero:
            return (*scoped_conditions, (power.PROOF_COLUMN[0], "本行实际购电对应的证明编号"))
        market = power.MARKET_SCOPE.get(standard)
        purchase_context = market and table == market[0] and standard not in power.RESIDUAL_ONLY
        if scope and purchase_context:
            scoped_conditions += (("has_market_purchase", "本期另有符合条件的市场化非化石购电"),)
        return (("factor_region", "因子适用地域"), *scoped_conditions)
    if annual._needs_process_subject(standard, table, field):
        columns = annual._selection_columns(standard, table)
        if table == annual.FLUORINATED_PRODUCT_TABLE and (
            unicodedata.normalize("NFKC", conditions.get("fluorinated_product", "")).upper() != "SF6"
        ):
            columns = tuple(item for item in columns if not item[0].startswith("sf6_"))
        if columns:
            return tuple((key, label) for key, label, _ in columns)
        return (("adipic_process", "己二酸生产工艺"), ("generation_monitoring", "氧化亚氮实时监测条件"),
                ("monitoring_evidence", "无法实时监测的说明"))
    if table == annual.ALTERNATIVE_FUEL_HEAT:
        return (("material_name", "实际替代燃料或协同处置废弃物名称"),)
    if not annual._is_heat_table(table):
        return (("subject", "国家库条目适用对象"),)
    return ()


def _basis_value(conditions, field):
    return (conditions.get(f"{field}{annual.FACTOR_BASIS_SUFFIX}") or conditions.get("factor_source")
            or conditions.get("source_note") or conditions.get("basis"))


def _period(year, conditions=None):
    values = conditions or {}
    if values.get("period_start") and values.get("period_end"):
        start, end = (date.fromisoformat(str(values[key])) for key in ("period_start", "period_end"))
        return AccountingPeriod(PeriodType.CUSTOM, start, end)
    return AccountingPeriod(PeriodType.ANNUAL, date(year, 1, 1), date(year, 12, 31))


class FactorLibraryQuery:
    """A browser for evidence, with applicability resolved only for supplied conditions."""

    def __init__(self, catalog: CatalogQueryService):
        self.catalog = catalog

    @cached_property
    def _standards(self):
        configured_ids = self.catalog.host_standard_ids
        rows = self.catalog.search_standards()
        if configured_ids is None:
            scope = {item.standard_id for item in default_standard_registry().implementations} | {GENERAL}
        else:
            scope = set(configured_ids)
            if len(configured_ids) > 1 and any(GENERAL in standard.base_standard_ids for standard, _, _ in rows
                                               if standard.standard_id in configured_ids):
                scope.add(GENERAL)
        return tuple(standard for standard, _, _ in rows if standard.standard_id in scope)

    def standards(self) -> tuple[StandardCatalogRecord, ...]:
        return self._standards

    @cached_property
    def _national_rows(self):
        return tuple(_national_row(entry, bound) for entry, bound in self.catalog.national_reference_entries())

    def national_releases(self) -> tuple[int, ...]:
        return tuple(sorted({row.entry.edition_year for row in self._national_rows
                             if row.entry.edition_year is not None}, reverse=True))

    def national_categories(self) -> tuple[str, ...]:
        return tuple(sorted({row.category for row in self._national_rows}))

    def national_entries(self, query="", *, release_year=None, source_category=None,
                         published_on=None, available_on=None, bound=None) -> tuple[NationalLibraryRow, ...]:
        return tuple(row for row in self._national_rows
                     if (release_year is None or release_year == row.entry.edition_year)
                     and (bound is None or row.bound == bound)
                     and (source_category is None or source_category == row.category)
                     and (published_on is None or published_on in (row.entry.published_at, row.entry.available_from))
                     and (available_on is None or available_on == row.entry.available_from)
                     and _search(query, row.name, row.category, row.official_number, row.entry.verification_id,
                                 row.entry.factor_id, row.entry.source_version, row.entry.source_location,
                                 row.entry.applicability, row.entry.source_url, row.entry.factor_year,
                                 row.entry.edition_year, *_date_search_terms(row.entry.published_at),
                                 *_date_search_terms(row.entry.available_from), *_date_search_terms(row.entry.checked_at),
                                 row.entry.value_text, row.entry.original_unit))

    def national_history(self, entry):
        active = self.catalog.host_standard_ids
        return tuple((scope, binding) for scope, binding in _binding_history(
            entry.verification_id, entry.entry_revision, self.catalog.as_of,
        ) if active is None or scope[0] in active)

    def activities(self, standard_id) -> tuple[str, ...]:
        return self.activity_for(standard_id)

    def activity_for(self, standard_id, activity=None) -> tuple[str, ...]:
        return tuple(dict.fromkeys(row.activity for row in self._source_rows(standard_id, activity, None)))

    def condition_fields(self, standard_id, activity, conditions=None):
        values = conditions or {}
        choices = {}
        if standard_id not in (GENERAL, CARBON) and activity in self.activities(standard_id):
            choices = annual.annual_factor_form(standard_id, _annual_spec(standard_id))["field_choices"]
        options = {"geographic_level": ("全国", "区域", "省级"), "has_market_purchase": ("是", "否"),
                   "electricity_attribute": ("ORDINARY", "NONFOSSIL", "SELF_CONSUMED_EXCLUDED")}
        labels = {"ORDINARY": "常规网电", "NONFOSSIL": "非化石购电", "SELF_CONSUMED_EXCLUDED": "自发自用"}
        fields = {}
        for row in self.standard_entries(standard_id, activity=activity, conditions=values):
            fields.update(row.required_conditions)
        return tuple((key, label, tuple((item, labels.get(item, item))
                                      for item in choices.get(key, options.get(key, ()))))
                     for key, label in fields.items())

    def _source_rows(self, standard_id, activity, parameter):
        if standard_id not in {item.standard_id for item in self._standards}:
            return ()
        if standard_id in (CARBON, GENERAL):
            rows = _special_rows(standard_id)
            if standard_id == CARBON:
                rows = (*rows, *self._carbon_fuel_parameters)
        else:
            rows = _annual_rows(standard_id)
            rows += _standard_parameters(standard_id)
        return tuple(row for row in rows if
                     (not activity or activity in (row.activity, row.key.split(".", 1)[0]))
                     and (not parameter or parameter in (row.parameter, row.key.split(".", 1)[-1].partition("@")[0])))

    def standard_entries(self, standard_id, *, accounting_year=None, activity=None, query="",
                         conditions: Mapping[str, str] | None = None, parameter=None,
                         period_start=None, period_end=None, selected_factor_id=None) -> tuple[StandardLibraryRow, ...]:
        rows = self._source_rows(standard_id, activity, parameter)
        standard = next((item for item in self._standards if item.standard_id == standard_id), None)
        if standard is None:
            return ()
        values = dict(conditions or {})
        values.update({key: value for key, value in (
            ("period_start", period_start), ("period_end", period_end), ("selected_factor_id", selected_factor_id),
        ) if value is not None})
        direction = FLOW_LABEL.get(values.get("direction"), values.get("direction"))
        table_number = str(values.get("table_number", "")).removeprefix("表").strip()
        gas = values.get("fluorinated_product")
        if gas:
            normalized_gas = unicodedata.normalize("NFKC", gas.strip())
            gas = annual.FLUORINATED_PRODUCT_ALIASES.get(normalized_gas, normalized_gas)
        matches = tuple(row for row in rows if
                        (not direction or not row.direction or row.direction == direction)
                        and (not values.get("fuel_subject_id") or not row.key.startswith("fuel.lhv@")
                             or row.key.endswith("@" + values["fuel_subject_id"]))
                        and (not table_number or not row.key.startswith("electricity.electricity_")
                             or row.key.endswith(":" + table_number))
                        and (not gas or not row.key.startswith("f_product.gwp@") or row.key.endswith("@" + gas))
                        and _search(query, row.activity, row.parameter, row.unit, row.status, row.audit_status,
                                    row.notes, row.source, row.source_location, row.value, standard.standard_number))
        standard_reference = (("打开标准官方页面", standard.official_source_url),) if standard.official_source_url else ()
        return tuple(self._resolve_row(standard_id, replace(row, references=(*standard_reference, *row.references)),
                                       accounting_year, values) for row in matches)

    def _resolve_row(self, standard, row, year, conditions):
        if standard == CARBON:
            return self._carbon_row(row, year, conditions)
        if not row.audit_status:
            return row
        table, field = row.key.partition("@")[0].split(".", 1)
        required = _annual_conditions(standard, table, field, row, conditions)
        row = replace(row, required_conditions=required)
        context = dict(conditions)
        context["factor_region"] = context.get("factor_region") or context.get("region")
        if row.direction:
            context["direction"] = row.direction
        basis = _basis_value(context, field)
        qualified_nonfossil = any(context.get(key) in (
            power.MARKET_POWER, power.DIRECT_NONFOSSIL_POWER, *power.LEGACY_MARKET, *power.SULFURIC_ACID_ZERO_POWER
        ) for key in (power.SCOPE_COLUMN[0], "power_category"))
        if row.audit_status != LIBRARY_AVAILABLE and not basis and not qualified_nonfossil:
            return row
        if qualified_nonfossil and row.unit in annual.ELECTRIC_UNITS and not context.get(power.PROOF_COLUMN[0]):
            return replace(row, status=NEEDS_EVIDENCE)
        missing = tuple(key for key, _ in required if not context.get(key))
        if basis and not str(basis).startswith("国家库"):
            missing = ()
        if missing:
            evidence_missing = all(key.endswith(("evidence", "reason", "proof")) for key in missing)
            return replace(row, status=NEEDS_EVIDENCE if evidence_missing else NEEDS_CONTEXT)
        if year is None:
            return row
        if not basis and not qualified_nonfossil:
            subject = context.get("subject")
            basis = f"国家库：{subject}" if subject else "国家库"
        try:
            resolved = annual.preview_factor_position(
                standard, _annual_spec(standard), table, field, row.unit, context, basis, _period(year),
                as_of=self.catalog.as_of,
            )
        except annual.NationalFactorPositionError as error:
            statuses = {"retired": "原适用值已变更", "pending": "待国库收录",
                        "no_match": NO_MATCH, "invalid_asset": "因子资料异常"}
            status = statuses[error.status]
            if error.status == "no_match" and row.audit_status != LIBRARY_AVAILABLE:
                status = row.status
            return replace(row, status=status, evidence=str(error))
        except ValueError as error:
            status = NEEDS_EVIDENCE if any(term in str(error) for term in ("证明", "依据")) else "请核对工况"
            return replace(row, status=status, evidence=str(error))
        if resolved is None:
            return replace(row, status="本工况无需取值")
        location, url = resolved.get("location", ""), resolved.get("official_url")
        references = (*row.references, ("打开取值官方来源", url)) if url else row.references
        entry_id = resolved.get("verification_id")
        return replace(row, status=RESOLVED, value=resolved["value"], unit=resolved.get("unit", row.unit),
                       source=resolved["source"], source_location=location, references=references,
                       evidence=resolved.get("factor_evidence") or resolved.get("applicability_evidence") or "",
                       national_entry_key=(entry_id, resolved["entry_revision"]) if entry_id else None)

    def _carbon_row(self, row, year, conditions):
        if row.key.startswith(("electricity.", "heat.")):
            return _carbon_energy_row(self.catalog, self._carbon_resolver, row, year, conditions)
        if row.key == "fuel.lhv" and conditions.get("fuel_subject_id"):
            return self._carbon_fuel(row, year, conditions)
        return row

    @cached_property
    def _carbon_resolver(self):
        from .carbon_accounting import create_g06_parameter_resolver

        return create_g06_parameter_resolver(self.catalog.repository)

    @cached_property
    def _carbon_fuel_parameters(self):
        rows = self.catalog.search_parameter_factors(parameter_type=ParameterType.LOWER_HEATING_VALUE)
        return tuple(_parameter(
            f"fuel.lhv@{item.subject.subject_id}", "化石燃料燃烧", f"{item.subject.name} · 低位发热量",
            item.factor.unit, format(item.factor.value, "f"), "本版标准附录 C.1", item.factor.source_location,
            "按实际燃料、计量单位和所选输入路径核对物性参考值。",
        ) for item in rows if item.factor and item.factor.value_type is ValueType.STANDARD_DEFAULT
                     and item.factor.review_status in {ReviewStatus.VERIFIED, ReviewStatus.VERIFIED_WITH_INTERPRETATION}
                     and CARBON in item.factor.applicable_standard_ids)

    def _carbon_fuel(self, row, year, conditions):
        from .catalog_parameter_queries import CatalogParameterQueries

        if year is None and not (conditions.get("period_start") and conditions.get("period_end")):
            return row
        if conditions.get("fuel_path") == "HEAT":
            return replace(row, status="本工况无需取值")
        queries = CatalogParameterQueries(self.catalog, self._carbon_resolver)
        try:
            period = _period(year, conditions)
        except ValueError:
            return replace(row, status=NEEDS_CONTEXT, evidence="请核对实际核算期间。")
        defaults = queries.fuel_defaults(conditions["fuel_subject_id"], period)
        if defaults.lower_heating_value is None:
            return replace(row, status=NEEDS_MEASUREMENT)
        value = defaults.lower_heating_value.factor
        return replace(row, status=RESOLVED, value=format(value.value, "f"), unit=value.unit,
                       source="本版标准附录 C.1", source_location=value.source_location,
                       evidence=conditions.get("fuel_type", ""))


@lru_cache(maxsize=None)
def _standard_data(asset):
    return json.loads(files("packages.standards").joinpath(asset).read_text(encoding="utf-8"))


def _parameter(key, activity, label, unit, value, source, location, notes=""):
    return StandardLibraryRow(key, activity, label, unit, "标准参数", notes, kind="参数",
                              value=str(value), source=source, source_location=location)


def _standard_parameters(standard):
    rows = []
    if standard == annual.FLUOROCHEMICAL:
        for gas, item in annual.FLUORINATED_GWP["parameters"].items():
            name = item.get("product_alias", gas)
            rows.append(_parameter(
                f"f_product.gwp@{gas}", "单种含氟产品的副产物及逃逸排放", f"{name} 全球变暖潜势",
                f"tCO₂e/t{gas}", item["value"], "本版标准表 C.4", f"表 C.4 · {gas}（{item['assessment']}）",
                "按实际气体应用本版标准表中的表征系数。",
            ))
        item = annual.FLUORINATED_GWP["parameters"]["HFC-23"]
        rows.append(_parameter("hfc23_process.gwp", "HFC-23 生产过程",
                               "HFC-23 全球变暖潜势", "tCO₂e/tHFC-23", item["value"],
                               "本版标准表 C.4", f"表 C.4 · HFC-23（{item['assessment']}）"))
    if standard == annual.GRID:
        asset = _standard_data("grid_2015_parameters.json")
        rows.extend(_parameter(f"header.{item['key']}", "企业信息", item["label"], item["unit"],
                               item["value"], asset["source"], item["location"]) for item in asset["parameters"])
    item = _standard_data("energy_gwp_parameters.json").get(standard)
    if item:
        rows.append(_parameter(f"gwp.{item['key']}", "温室气体表征", item["label"], item["unit"],
                               item["value"], item["source"], item["location"]))
    regional = _standard_data("regional_gwp_parameters.json")["standards"].get(standard)
    if regional:
        tables = _annual_spec(standard)["tables"]
        for index, item in enumerate(regional["parameters"]):
            rows.extend(_parameter(
                f"{table}.gwp@{index}", tables[table][0],
                f"{item['gas_id']} 全球变暖潜势", item["unit"], item["value"], regional["standard_number"],
                item["location"], "本版缺省表征参数。" if item["status"] == "DEFAULT" else "按本版规定采用。",
            ) for table in tables
                if any(table == group or table.startswith(group + "__") for group in item["sources"]))
    for (edition, table, field), (value, location) in annual.FIXED_FIELDS.items():
        if edition == standard:
            activity, fields = _annual_spec(standard)["tables"][table]
            label, unit = next((label, unit) for key, label, unit in fields if key == field)
            rows.append(_parameter(f"{table}.{field}", activity, label, unit, value, "本版标准公式", location))
    return tuple(rows)


def _special_rows(standard):
    def requirement(key, activity, label, status, text, location, *, unit="", direction="", audited=False):
        return StandardLibraryRow(key, activity, label, unit, status, text,
                                  audit_status=status if audited else "", kind="取值要求",
                                  source_location=location, direction=direction)

    if standard == GENERAL:
        return (
            requirement("method.factor", "排放因子法", "活动数据与排放因子", "按行业版次采用",
                        "气体、活动量基准、期间及单位须与行业核算方法一致。", "7.2、7.4"),
            requirement("method.gwp", "排放因子法", "全球变暖潜势", "按行业版次采用",
                        "按气体及报告口径核对适用评估版本和时间范围。", "7.2.2、7.2.3"),
            requirement("method.activity", "活动数据", "直接计量、二次数据与替代数据", "按来源优先顺序取数",
                        "按直接计量或监测、二次数据、替代数据的顺序核对来源。", "7.3 表 2"),
            *(requirement(f"{kind}.factor@{direction}", activity + direction, activity + "因子", "实测优先",
                         note, clause, direction=direction)
              for kind, activity, clause, note in (
                  ("electricity", "电力", "7.5.6、7.5.7、附录 B",
                   "供电单位实测优先。按适用行业版次选择后备因子，并核实电力流向和非化石采购边界。"),
                  ("heat", "热力", "7.5.6、7.5.7",
                   "供热单位实测优先。核对供热排放范围、交付热量与行业版次允许的取值来源。"),
              ) for direction in ("购入", "输出")),
        )

    from packages.standards.carbon_material_business_policy import electricity_catalogue_parameters
    table_labels = {
        "1": ("全国", "全国电力平均"), "2": ("区域", "区域电力平均"), "3": ("省级", "省级电力平均"),
        "4": ("全国", "全国电力平均（扣除市场化交易的非化石电量）"), "5": ("全国", "全国化石能源电力"),
    }
    regulated = []
    for direction in ("购入", "输出"):
        activity = direction + "电力"
        for table, parameter, _ in electricity_catalogue_parameters():
            number = table
            _, label = table_labels[number]
            regulated.append(StandardLibraryRow(
                f"electricity.{parameter}@{direction}:{number}", activity, label, "tCO₂/MWh",
                NEEDS_CONTEXT, "应按实际口径、流向、地域、核算年度和库版可用日核对。",
                audit_status=LIBRARY_AVAILABLE, source_location="5.2.6.1、5.2.6.3；附录 D", direction=direction,
            ))
        regulated.append(requirement(
            f"heat.heat_emission_factor_default@{direction}", direction + "热力", "交付热力排放因子", NEEDS_MEASUREMENT,
            "两版国库公开表未见交付热量同口径值。按适用条件优先使用供热单位年平均实测值。",
            "5.2.6.2、5.2.6.3；附录 B.9", unit="tCO₂/GJ", direction=direction, audited=True,
        ))
    regulated.append(requirement(
        "electricity.nonfossil@购入", "购入电力", "符合条件的非化石用电", NEEDS_EVIDENCE,
        "按实际取得方式核对适用零因子，并保留合同、结算、绿证或适用凭证。", "附录 D", unit="tCO₂/MWh",
        direction="购入",
    ))
    return (*regulated,
            requirement("fuel.lhv", "化石燃料燃烧", "低位发热量", "按适用物性值或实测",
                        "按实际燃料和质量、体积基准选值。已经计为 GJ 的活动量按公式处理。", "5.2.1；附录 C.1"),
            requirement("fuel.fch", "化石燃料燃烧", "单位热值含碳量及氧化率", "国库有相关项，口径不同",
                        "综合燃烧率已包含氧化率及化学计量关系。按实际燃料及核算路径补齐合法实测值。",
                        "5.2.1；附录 C.1", audited=True),
            *(requirement(f"{mode}.k{index}", activity, "工序挥发分折算参数", "国库有相关项，口径不同",
                         "按工序、挥发分基准及气体核对。现有综合因子无法直接使用。", clause, audited=True)
              for index, mode, activity, clause in (
                  (1, "calcination", "原料煅烧", "5.2.2 式（6）"), (2, "baking", "焙烧（炭化）", "5.2.3 式（7）"),
                  (3, "graphitization", "石墨化", "5.2.4 式（8）"),
              )),
            requirement("fume.monitoring", "烟气焚烧治理", "有效监测时段及焦油参数", NEEDS_MEASUREMENT,
                        "按有效监测段取得流量、焦油浓度、工况参数及实际时长。", "5.2.5.1 式（9）；附录 B.6"),
            requirement("fgd.evidence", "烟气脱硫净化", "同批整剂量、适用组分及转化率", NEEDS_EVIDENCE,
                        "逐批核对整剂耗量、物种、组分含量和转化率。单组分的缺省比例与多组分实测分别使用。",
                        "5.2.5.2；附录 B.7、C.2"),
            _parameter("fgd.i", "烟气脱硫净化", "单有效组分缺省含量", "%", "90",
                       "本版标准", "5.2.5.2", "仅适用单有效组分及现行取值条件。多组分按实测填写。"),
            _parameter("fgd.tr", "烟气脱硫净化", "缺省转化率", "%", "100",
                       "本版标准", "5.2.5.2", "按实际工况及来源确定，也可采用合法实测。"),
            requirement("external_co2.evidence", "外部二氧化碳补充", "供入量、用途及是否向外转移", NEEDS_EVIDENCE,
                        "按实际物料流转、凭证和有关原始核算资料留痕。", "4.1、7；软件补充披露"),
            )


def _carbon_energy_row(catalog, resolver, row, year, conditions):
    from packages.core.models import ElectricityAttribute
    from packages.core.parameter_resolution import ParameterResolutionContext
    from packages.standards.carbon_material_national_defaults import national_binding_for

    direction = "purchased" if row.direction == "购入" else "exported"
    parameter = row.key.partition(".")[2].partition("@")[0]
    region = conditions.get("region")
    attribute_name = str(conditions.get("electricity_attribute", "")).removeprefix("ElectricityAttribute.")
    if direction == "exported":
        attribute_name = "ORDINARY"
    has_period = year is not None or (conditions.get("period_start") and conditions.get("period_end"))
    if parameter == "nonfossil":
        row = replace(row, required_conditions=(("electricity_attribute", "购电属性"),))
        if attribute_name in ("ORDINARY", "SELF_CONSUMED_EXCLUDED", "FOSSIL"):
            return replace(row, status="本工况无需取值")
        if attribute_name == "NONFOSSIL" and has_period:
            from .catalog_parameter_queries import CatalogParameterQueries

            try:
                period = _period(year, conditions)
            except ValueError:
                return replace(row, status=NEEDS_CONTEXT, evidence="请核对实际核算期间。")
            resolved = CatalogParameterQueries(catalog, resolver).nonfossil_electricity_factor(period)
            if resolved is not None:
                return replace(row, value=format(resolved.factor.value, "f"), source="本版标准附录 D",
                               evidence="按实际取得方式和标准条件保存相应证明。")
        return row
    if row.key.startswith("electricity."):
        if attribute_name in ("NONFOSSIL", "SELF_CONSUMED_EXCLUDED"):
            return replace(row, status="本工况无需取值")
        if conditions.get("factor_mode") == "MANUAL":
            return replace(row, status=NEEDS_EVIDENCE, evidence="按本行其他来源取值，核对适用性、年份和值的实际出处。")
        number = row.key.rsplit(":", 1)[1]
        level = {"2": "区域", "3": "省级"}.get(number, "全国")
        required = (("geographic_level", "地区层级"),)
        if direction == "purchased":
            required += (("electricity_attribute", "购电属性"),)
        if level != "全国":
            required += (("region", "适用地域"),)
        row = replace(row, required_conditions=required)
        if conditions.get("geographic_level") and conditions["geographic_level"] != level:
            return replace(row, status="口径不同", required_conditions=())
        present = {**conditions, "electricity_attribute": attribute_name}
        if not has_period or any(not present.get(key) for key, _ in required):
            return row
        parameter_type = ParameterType.ELECTRICITY_EMISSION_FACTOR
        subject = "purchased_electricity"
        attribute = ElectricityAttribute.FOSSIL if attribute_name == "FOSSIL" else ElectricityAttribute.ORDINARY
    else:
        if conditions.get("heat_boundary") == "INSIDE_ENTERPRISE" and conditions.get("heat_fuel_accounted") in ("YES", "True"):
            return replace(row, status="按实际边界核对", evidence="核对本行蒸汽是否属于已计燃料的内部流转。")
        if conditions.get("factor_mode") == "MEASURED":
            return replace(row, status=NEEDS_MEASUREMENT, evidence="填写供热单位适用的年平均实测值及来源依据。")
        if not has_period:
            return row
        parameter_type = ParameterType.HEAT_EMISSION_FACTOR
        direction = direction + "_heat"
        subject = "purchased_heat"
        attribute = None
    try:
        period = _period(year, conditions)
    except ValueError:
        return replace(row, status=NEEDS_CONTEXT, evidence="请核对实际核算期间。")
    context = ParameterResolutionContext(
        parameter_id=parameter, standard_id=CARBON, accounting_period=period,
        as_of=catalog.as_of, region=region if region and region != "全国" else None,
        subject_id=subject, parameter_type=parameter_type, electricity_attribute=attribute,
        confirmed_factor_id=conditions.get("selected_factor_id"),
        extra_context=(("energy_direction", direction),),
    )
    resolution = resolver.resolve(context)
    binding = national_binding_for(resolver, resolution)
    if binding is None:
        warning_codes = {warning.code for warning in resolution.warnings}
        reason = resolution.selection_reason
        status = "因子资料异常" if "CAR-VAL-NATIONAL-ASSET" in warning_codes else row.status
        if row.key.startswith("electricity.") and status != "因子资料异常":
            if "尚无收录" in reason:
                status = "待国库收录"
            elif "撤回" in reason or "替代版本" in reason or "已缩小" in reason:
                status = "原适用值已变更"
            else:
                status = NO_MATCH
        return replace(row, status=status, evidence=reason)
    factor = resolution.recommended.factor
    if factor.parameter_id != parameter:
        return replace(row, status=NO_MATCH, evidence="查询范围内无本口径的适用值。")
    evidence = binding.national_factor
    references = (*row.references, ("打开取值官方来源", evidence.source_url))
    details = next(
        (candidate.applicability_evidence
         for _, candidate in _binding_history(evidence.verification_id, evidence.entry_revision, catalog.as_of)
         if candidate.binding_id == evidence.binding_id and candidate.binding_revision == evidence.binding_revision),
        "",
    )
    return replace(row, status=RESOLVED, value=format(factor.value, "f"),
                   source="国家温室气体排放因子数据库", source_location=factor.source_location,
                   references=references, evidence=details,
                   national_entry_key=(evidence.verification_id, evidence.entry_revision))
