"""企业边界的重复活动、采用参数、扣减方向和分项结果。行业决定各自的公式与适用条件。"""
from collections.abc import Mapping
from dataclasses import dataclass
from .industry_output_identity import line_key
from decimal import Context, Decimal, DecimalException, localcontext

from .industry_formula import Formula, POLICY
from .industry_thermal import steam_heat_with_state
from .steam_if97 import SteamKind
from .industry_input_values import (
    ACTIVITY_PROOF_WARNING, SCOPE_CONFIRMATION_REQUIRED, _check_fields, _rows, _snapshot, _text, _whole_number,
)


META_COLUMNS = (("id", "明细编号（选填）", ""), ("label", "明细名称（选填）", ""))
NOTE_COLUMN = (("source_note", "来源说明（选填）", ""),)
LINE_COLUMN = (("production_line", "生产线（需要生产口径时填写）", ""),)
LOT_COLUMNS = (("lot", "分用途的批次编号（选填）", ""),
               ("lot_used", "同批各用途实际耗用量合计（分账时填）", "t"))
OTHER_HEADER = (("other_activity_note", "兼营及其他行业活动（选填）", ""),)


def columns(rule):
    return tuple((f.key, f.label, f.unit) for f in rule.fields)


def confirmed(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        value = value.strip().lower()
        if value in ("是", "true", "1", "已确认"):
            return True
        if value in ("否", "false", "0", "未确认", ""):
            return False
    raise ValueError("确认项请填写是或否。")


@dataclass(frozen=True)
class Table:
    title: str
    fields: tuple
    rule: Formula | None = None
    group: str = "过程排放"
    deduct: bool = False
    heat: bool = False


def activity(rule, group, *, extra=(), deduct=False, heat=False, title=None):
    required = columns(rule) + ((("factor", "该热力流采用的排放因子", "tCO₂/GJ"),) if heat else ())
    return Table(title or rule.title, required + extra, rule=rule, group=group, deduct=deduct, heat=heat)


def _parameter(field):
    return (field.unit in ("%", "MPa", "℃", "min", "kJ/kg", "t阳极/t铝")
            or "/" in field.unit or field.key == "factor")


class AnnualRows:
    """A single in-memory calculation. No project or record writes occur during validation."""
    def __init__(self, definition, payload, year):
        self.definition = definition
        self.payload = payload
        self.year = year
        self.tables = payload["tables"]
        self.lines = []
        self.parameters = []
        self.warnings = []
        self.separate_items = {}
        self.separate_information = []
        self.secondary_results = []
        self.line_allocations = {}
        self.row_labels = {}
        self.row_locations = {}
        self.row_tables = {}
        self.emitted_ids = set()

    def validate_rows(self):
        for key, table in self.definition.tables.items():
            allowed = {c[0] for c in META_COLUMNS + table.fields + NOTE_COLUMN}
            for i, row in enumerate(_rows(self.tables[key], table.title), 1):
                location = f"{table.title}第 {i} 行"
                _check_fields(row, allowed, location)
                identifier = _text(row.get("id"), "明细编号", required=True)
                if identifier in self.row_locations or identifier != row["id"]:
                    raise ValueError(f"{location}的明细编号重复或含首尾空格。")
                self.row_locations[identifier] = location
                self.row_tables[identifier] = key
                self.row_labels[identifier] = _text(row.get("label"), "明细名称") or location
                _text(row.get("source_note"), "来源说明")
                if "production_line" in row:
                    _text(row["production_line"], "生产线")

    def parameter(self, row, key, label, value, unit, method="录入", **extra):
        self.parameters.append({"line_id": row["id"], "key": key, "label": label, "value": str(value),
                                "unit": unit, "method": method, "source": row.get("source_note", ""), **extra})

    def run(self, row, rule, values=None):
        values = row if values is None else values
        supplied = {f.key: values[f.key] for f in rule.fields if f.key in values}
        try:
            result = rule.calculate(supplied)
        except ValueError as exc:
            raise ValueError(f"{self.row_locations[row['id']]}：{exc}") from exc
        for f in rule.fields:
            if _parameter(f):
                self.parameter(row, f.key, f.label, POLICY.parse(supplied[f.key]), f.unit)
        return result

    def emit(self, row, group, amount, clause, *, deduct=False, suffix="", label=None, gas_id="CO2", unit=None):
        signed = -amount if deduct else amount
        identifier = row["id"] + suffix
        if identifier in self.emitted_ids or (suffix and identifier in self.row_locations):
            raise ValueError("明细编号与自动展开的分项重复，请更换其中一个明细编号。")
        self.emitted_ids.add(identifier)
        source = self.row_tables[row['id']] + suffix
        if unit is None:
            unit = 'tCO₂' if self.definition.standard_id == 'gbt_32151_4_2026' else self.definition.unit
        self.lines.append({
            "id": identifier, "source_id": row["id"], "group": group,
            "source_key": source, "line_key": line_key(source, row['id']), "gas_id": gas_id,
            "label": label or self.row_labels[row["id"]], "amount": str(signed),
            "unit": unit, "clause": clause, "direction": "扣减" if deduct else "计入",
        })
        if row.get("production_line") and group in ("燃料燃烧", "过程排放"):
            line = row["production_line"].strip()
            self.line_allocations[line] = self.line_allocations.get(line, Decimal(0)) + signed

    def run_direct(self):
        for key, table in self.definition.tables.items():
            if table.rule is None:
                continue
            for row in self.tables[key]:
                if table.heat and table.rule.key in ("steam_superheated", "steam_saturated"):
                    values = {f.key: f.parse(row.get(f.key)) for f in table.rule.fields}
                    kind = SteamKind.SATURATED if table.rule.key == "steam_saturated" else SteamKind.SUPERHEATED
                    value, state = steam_heat_with_state(values, kind)
                    for field in table.rule.fields:
                        if _parameter(field):
                            self.parameter(row, field.key, field.label, values[field.key], field.unit)
                    self.parameter(row, "enthalpy", "IF97 蒸汽比焓", state.enthalpy_kj_per_kg, "kJ/kg", "计算",
                                   source=state.implementation, version=state.implementation_version,
                                   location=state.method_version, property_profile=state.numeric_profile_id,
                                   pressure_mpa=str(state.pressure_mpa), phase=state.actual_phase,
                                   revision=state.implementation_revision)
                else:
                    value = self.run(row, table.rule)
                if table.heat:
                    self.parameter(row, "heat_gj", "采用热量", value, "GJ", "计算")
                    factor = self.definition.rules["sold_heat" if table.deduct else "bought_heat"]
                    value = self.run(row, factor, {"quantity": value, **({"factor": row["factor"]} if "factor" in row else {})})
                clause = f'{table.rule.clause}；{factor.clause}' if table.heat else table.rule.clause
                self.emit(row, table.group, value, clause, deduct=table.deduct)

    def result(self):
        groups = {}
        for line in self.lines:
            group = line["group"]
            groups[group] = groups.get(group, Decimal(0)) + Decimal(line["amount"])
        total = sum(groups.values(), Decimal(0))
        if not self.lines:
            self.warnings.append("已确认本期核算边界，所列企业排放活动均未发生。")
        elif any(not item["source"] for item in self.parameters):
            self.warnings.append(ACTIVITY_PROOF_WARNING)
        result = {
            "standard_id": self.definition.standard_id, "standard_version": self.definition.version,
            "algorithm_version": self.definition.algorithm_version, "year": self.year,
            "input_snapshot": _snapshot(self.payload), "parameter_snapshots": self.parameters,
            "lines": self.lines, "subtotals": {k: str(v) for k, v in groups.items()},
            "total_tco2e": str(total), "total_unit": self.definition.unit, "warnings": self.warnings,
            "secondary_results": self.secondary_results, "separate_items": self.separate_items,
        }
        if self.separate_information:
            result["separate_information"] = self.separate_information
        return result


class IndustryEnterprise:
    def __init__(self, standard_id, title, unit, rules, tables, *, headers=(), special=None, disclosures=()):
        self.standard_id = standard_id
        self.version = standard_id.rsplit("_", 1)[1]
        self.algorithm_version = standard_id.upper().replace("_", "-") + "-ENTERPRISE-1"
        self.unit = unit
        self.rules = rules
        self.disclosures = disclosures
        self.tables = tables | {
            item.key: Table(f"{item.label}（单独报告）", item.fields)
            for item in self.disclosures
        }
        self.headers = OTHER_HEADER + headers
        self.special = special
        self.FORM_SPEC = {"title": title, "headers": self.headers, "tables": {
            key: (table.title, META_COLUMNS + table.fields + NOTE_COLUMN) for key, table in self.tables.items()}}
        if self.disclosures:
            self.FORM_SPEC["legacy_omitted_tables"] = tuple(item.key for item in self.disclosures)

    def prepare_enterprise(self, header, tables):
        _check_fields(header, {"year", "scope_confirmed", "enterprise_name", *(c[0] for c in self.headers)}, "表头")
        _check_fields(tables, self.tables, "企业输入表")
        payload = {k: v for k, v in header.items() if v not in ("", None)}
        for key in ("scope_confirmed", "production_scope_confirmed", "process_scope_confirmed"):
            if key in payload:
                payload[key] = confirmed(payload[key])
        normalized = {}
        for key, table in self.tables.items():
            normalized[key] = []
            for index, raw in enumerate(_rows(tables.get(key, []), table.title), 1):
                _check_fields(raw, {c[0] for c in self.FORM_SPEC["tables"][key][1]}, table.title)
                row = {k: v for k, v in raw.items() if v not in ("", None)}
                if row:
                    row.setdefault("id", f"{key}-{index}")
                    normalized[key].append(row)
        return payload | {"tables": normalized}

    def calculate_enterprise(self, payload):
        _check_fields(payload, {"year", "scope_confirmed", "enterprise_name", "tables",
                                *(c[0] for c in self.headers)}, "企业年度输入")
        if payload.get("scope_confirmed") is not True:
            raise ValueError(SCOPE_CONFIRMATION_REQUIRED)
        _text(payload.get("enterprise_name"), "企业名称")
        year = _whole_number(payload.get("year"), "核算年度", 1, 9999)
        tables = payload.get("tables")
        if not isinstance(tables, Mapping):
            raise ValueError("输入应明确列出各类活动；没有发生的活动使用空列表。")
        missing = self.tables.keys() - tables.keys()
        optional = set(self.FORM_SPEC.get("legacy_omitted_tables", ()))
        if tables.keys() - self.tables.keys() or missing - optional:
            raise ValueError("输入应明确列出各类活动；没有发生的活动使用空列表。")
        if missing:
            payload = {**payload, "tables": dict(tables) | {key: [] for key in missing}}
        context = AnnualRows(self, payload, year)
        context.validate_rows()
        if _text(payload.get("other_activity_note"), "兼营及其他行业活动"):
            context.warnings.append("其他行业活动需在对应标准下核算，已从本标准结果分开。")
        with localcontext(Context(prec=POLICY.precision, rounding=POLICY.rounding)):
            try:
                context.run_direct()
                if self.special is not None:
                    self.special(context)
                for item in self.disclosures:
                    item.freeze(context)
                return context.result()
            except DecimalException as exc:
                raise ValueError("输入超过十进制核算范围，请核对单位和数量级。") from exc


def common_tables(rules, *, fuels=True, heat_by_mass=False, extra_fuel=()):
    tables = {}
    if fuels:
        for key in ("fuel_solid", "fuel_gas"):
            tables[key] = activity(rules[key], "燃料燃烧", extra=extra_fuel if key == "fuel_solid" else
                                   tuple(c for c in extra_fuel if c in LINE_COLUMN))
    for key in ("bought_power", "sold_power", "bought_heat", "sold_heat"):
        tables[key] = activity(rules[key], "输出电热" if key.startswith("sold") else "购入电热",
                               deduct=key.startswith("sold"))
    if heat_by_mass:
        for direction, verb in (("bought", "购入"), ("sold", "输出")):
            for key in ("hot_water", "steam_known", "steam_saturated", "steam_superheated"):
                rule = rules[key]
                tables[f"{direction}_{key}"] = activity(rule, f"{verb}电热", heat=True, deduct=direction == "sold",
                                                       title=f"{verb}{rule.title}")
    return tables
