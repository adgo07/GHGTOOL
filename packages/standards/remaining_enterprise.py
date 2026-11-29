"""Annual accounting for industries whose approved boundary expression is additive.

The component formula supplies the actual total. Posting maps only contain
terminal emissions from the specific edition. Activity and adopted totals may
be combined across components, never for the same component in the same unit.
"""
from collections import defaultdict
from decimal import Context, Decimal, localcontext

from .carbon_material import SteamKind
from .industry_enterprise_rows import IndustryEnterprise, Table, columns
from .industry_power_enterprise import _text
from .industry_thermal import steam_heat_with_state
from .industry_formula import Field, POLICY
from .industry_remaining_a import FORMULAS as A
from .industry_remaining_b import FORMULAS as B
from .industry_remaining_c import FORMULAS as C
from .remaining_industries import REMAINING_TITLES
from .remaining_postings_a import FIXED_PARAMETERS as A_PARAMETERS, POSTINGS as A_POSTINGS
from .remaining_postings_b import CO2_GWP1_POSTINGS, FIXED_PARAMETERS as B_PARAMETERS, POSTINGS as B_POSTINGS
from .remaining_postings_c import POSTINGS as C_POSTINGS


UNIT_COLUMN = ("accounting_unit", "核算单元（仅分单元时填）", "")
VERIFIED = "verified_components"
SUBTRACTED = {"sold_power", "sold_heat", "power_out", "heat_out", "absorbed", "co2", "recovery", "slag"}
RULES = {**A, **B, **C}
POSTINGS = {**A_POSTINGS, **B_POSTINGS, **C_POSTINGS}
FIXED_PARAMETERS = {**A_PARAMETERS, **B_PARAMETERS}
TOTAL_METHODS = {"enterprise_total", "subtotal", "boundary_total"}

HEAT_METHODS = {
    "热水": "hot_water", "已知蒸汽焓": "steam_known",
    "干饱和蒸汽": "steam_saturated", "过热蒸汽": "steam_superheated",
}
HEAT_COLUMNS = (
    ("heat_method", "热量取得方式（折热时选）", ""),
    ("thermal_mass", "水或蒸汽质量", "t"),
    ("temperature", "热水或过热蒸汽温度", "℃"),
    ("pressure", "蒸汽绝对压力", "MPa"),
    ("enthalpy", "已知蒸汽比焓", "kJ/kg"),
)
HEAT_KEYS = frozenset(key for key, _, _ in HEAT_COLUMNS)
COATINGS = "gbt_32151_32_2024"
COPPER = "gbt_32151_42_2024"
LANDFILL = "gbt_32151_49_2026"
SHARED_RECOVERY = ("shared_recovery_unallocated", "本年度是否存在无法归属的共用甲烷回收量（是或否）", "")
RECOVERY_FIELDS = (
    ("wastewater_category", "废水类别（有甲烷回收时填）", ""),
    ("recovery_basis", "回收量归属依据及对应计量或分配记录编号（有回收时填）", ""),
)
COATINGS_ADOPTED_PROCESS = (
    ("process_without_recovery", "已核过程排放不含废水甲烷回收抵扣（是或否）", ""),
    ("process_basis", "已核过程排放的核对依据或资料编号", ""),
)
GENERATION_SOURCE = ("generation_basis", "本年度甲烷产生量依据或报告编号（含历年填埋，必填）", "")


def unit_of(row):
    supplied = row.get("accounting_unit", "")
    if not isinstance(supplied, str):
        raise ValueError("核算单元名称须为文本。")
    return supplied.strip()


class RemainingEnterprise(IndustryEnterprise):
    def __init__(self, standard_id, title):
        rules = {rule.key: rule for rule in RULES[standard_id]}
        total, = (rule for rule in rules.values() if rule.key in TOTAL_METHODS)
        _, _, part, year = standard_id.split("_")
        self.source_id = f"SRC-32151-{part}-{year}"
        self.total_rule = total
        self.components = {f.key: f for f in total.fields}
        self.postings = POSTINGS[standard_id]
        tables = {}
        legacy_fields = {}
        self.heat_terminals = set()
        for key, component in self.postings.items():
            rule = rules[key]
            field = self.components[component]
            co2_equivalence = (key in CO2_GWP1_POSTINGS.get(standard_id, ())
                               and rule.unit == "tCO₂" and field.unit == "tCO₂e")
            if rule.unit != field.unit and not co2_equivalence:
                raise ValueError(f"{standard_id}/{key} 的排放单位与所归分项不符。")
            fields = columns(rule) + (UNIT_COLUMN,)
            if "hot_water" in rules and (key.endswith("bought_heat") or key in ("heat_in", "heat_out", "sold_heat")):
                self.heat_terminals.add(key)
                legacy_fields[key] = HEAT_KEYS
                fields += HEAT_COLUMNS
            if standard_id == COATINGS and key == "wastewater":
                legacy_fields[key] = {column[0] for column in RECOVERY_FIELDS}
                fields += RECOVERY_FIELDS
            if standard_id == LANDFILL and key == "landfill_methane":
                legacy_fields[key] = {GENERATION_SOURCE[0]}
                fields += (GENERATION_SOURCE,)
            tables[key] = Table(rule.title, fields)
        verified_fields = (UNIT_COLUMN,) + columns(total)
        if standard_id == COATINGS:
            legacy_fields[VERIFIED] = {column[0] for column in COATINGS_ADOPTED_PROCESS}
            verified_fields += COATINGS_ADOPTED_PROCESS
        tables[VERIFIED] = Table("已核算的分项量（按需填写）", verified_fields)
        self.separate_rules = {}
        if standard_id in {COPPER, "gbt_32151_43_2024", "gbt_32151_44_2024"}:
            self.separate_rules = {key: rule for key, rule in rules.items() if key.startswith("stage_")}
            for key, rule in self.separate_rules.items():
                tables[key] = Table("工序单报 · " + rule.title, columns(rule) + (UNIT_COLUMN,))
        if standard_id == "gbt_32151_39_2025":
            tables["reported_exports"] = Table("输出电热（单独报告）", (
                ("electricity", "输出电量", "MWh"), ("heat", "输出热量", "GJ"), UNIT_COLUMN))
        headers = (("output_value", "本年度产值（计算强度时填）", "万元"),) if "production_value_intensity" in rules else ()
        if standard_id == COATINGS:
            headers += (SHARED_RECOVERY,)
        super().__init__(standard_id, title, total.unit, rules, tables, headers=headers, special=self._account)
        if self.heat_terminals:
            self.algorithm_version = standard_id.upper().replace("_", "-") + "-ENTERPRISE-2"
            self.FORM_SPEC["field_choices"] = {"heat_method": tuple(HEAT_METHODS)}
        if legacy_fields:
            self.FORM_SPEC["legacy_table_fields"] = {
                key: tuple(col for col in self.FORM_SPEC["tables"][key][1] if col[0] not in fields)
                for key, fields in legacy_fields.items()
            }
        if standard_id in (COATINGS, COPPER, LANDFILL):
            self.algorithm_version = standard_id.upper().replace("_", "-") + "-ENTERPRISE-3"
        if standard_id == COATINGS:
            self.FORM_SPEC["legacy_omitted_headers"] = (SHARED_RECOVERY[0],)
            choices = self.FORM_SPEC.setdefault("field_choices", {})
            choices.update({SHARED_RECOVERY[0]: ("是", "否"), COATINGS_ADOPTED_PROCESS[0][0]: ("是", "否")})

    def _check_coatings_recovery(self, ctx):
        declaration = ctx.payload.get(SHARED_RECOVERY[0])
        if isinstance(declaration, str):
            declaration = declaration.strip()
        if declaration is True or declaration == "是":
            raise ValueError("共用甲烷回收量尚无法明确归属，暂不能出具涂料生产企业年度结果。")
        if declaration is not False and declaration != "否":
            raise ValueError("请明确选择本年度是否存在无法归属的共用甲烷回收量。没有废水或没有此类计量时请选择否。")
        for row in ctx.tables[VERIFIED]:
            if "process" not in row:
                continue
            declaration = row.get("process_without_recovery")
            if isinstance(declaration, str):
                declaration = declaration.strip()
            if declaration is not True and declaration != "是":
                raise ValueError("请确认已核过程排放不含废水甲烷回收抵扣。含抵扣或无法确认时，请按活动明细填写涂料生产过程排放。")
            basis = _text(row.get("process_basis"), "已核过程排放的核对依据或资料编号", required=True)
            field = self.components["process"]
            ctx.parameter(row, field.key, "不含废水甲烷回收抵扣的已核过程排放", field.parse(row[field.key]),
                          field.unit, source=basis, location=self.total_rule.clause)
        rule = self.rules["wastewater"]
        recovered = next(field for field in rule.fields if field.key == "recovered")
        references = set()
        for row in ctx.tables["wastewater"]:
            amount = recovered.parse(row.get("recovered"))
            if amount == 0:
                continue
            category = _text(row.get("wastewater_category"), "废水类别", required=True)
            basis = _text(row.get("recovery_basis"), "该类别的回收量归属依据", required=True)
            reference = " ".join(basis.casefold().split())
            if reference in references:
                raise ValueError("同一笔甲烷回收依据被重复采用，请分别填写各明细对应的计量记录或可核对的分配明细。")
            references.add(reference)
            ctx.parameter(row, "recovered", recovered.label, amount, recovered.unit,
                          source=basis, location=rule.clause, category=category)

    def _check_landfill_generation(self, ctx):
        if any("landfill" in row for row in ctx.tables[VERIFIED]):
            raise ValueError("请在填埋处理过程净排放表填报有依据的年度甲烷产生量，并按式（5）核算。")
        if not ctx.tables["landfill_methane"]:
            raise ValueError("请填写年度填埋甲烷产生量及依据。只有式（6）的本年贡献量时，暂不能出具年度结果。")
        rule = self.rules["landfill_methane"]
        generated = rule.fields[0]
        for row in ctx.tables["landfill_methane"]:
            basis = _text(row.get(GENERATION_SOURCE[0]), "本年度甲烷产生量依据或报告编号", required=True)
            ctx.parameter(row, generated.key, generated.label, generated.parse(row.get(generated.key)),
                          generated.unit, source=basis, location=rule.clause)

    def _activity_emissions(self, ctx, row, terminal):
        if terminal.key not in self.heat_terminals or not HEAT_KEYS.intersection(row):
            return ctx.run(row, terminal), terminal.clause
        location = ctx.row_locations[row["id"]]
        gj_field = terminal.fields[0].key
        if gj_field in row:
            raise ValueError(f"{location}：同一明细只能填计量热量或按质量折热。")
        choice = row.get("heat_method")
        method_key = HEAT_METHODS.get(choice) if isinstance(choice, str) else None
        if method_key not in self.rules:
            raise ValueError(f"{location}：请选择热水、已知蒸汽焓、干饱和蒸汽或过热蒸汽。")
        method = self.rules[method_key]
        fields = {f.key: f for f in method.fields}
        supplied = {key: row[key] for key in ("pressure", "temperature", "enthalpy") if key in row}
        if "thermal_mass" in row:
            supplied["quantity"] = row["thermal_mass"]
        if supplied.keys() - fields.keys():
            raise ValueError(f"{location}：该折热方式含其他工况的字段。")
        if method_key in ("steam_saturated", "steam_superheated"):
            try:
                values = {key: f.parse(supplied.get(key)) for key, f in fields.items()}
                kind = SteamKind.SATURATED if method_key == "steam_saturated" else SteamKind.SUPERHEATED
                heat, state = steam_heat_with_state(values, kind)
            except ValueError as exc:
                raise ValueError(f"{location}：{exc}") from exc
            for key in ("pressure", "temperature"):
                if key in fields:
                    ctx.parameter(row, key, fields[key].label, values[key], fields[key].unit)
            ctx.parameter(row, "enthalpy", "IF97 蒸汽比焓", state.enthalpy_kj_per_kg, "kJ/kg",
                          method="计算", selection_method="DERIVED", source=state.implementation,
                          source_id="COOLPROP-IF97",
                          version=state.implementation_version, location=state.method_version,
                          property_profile=state.numeric_profile_id, revision=state.implementation_revision,
                          pressure_mpa=str(state.pressure_mpa), phase=state.actual_phase,
                          temperature_c=None if state.temperature_c is None else str(state.temperature_c))
        else:
            heat = ctx.run(row, method, supplied)
        ctx.parameter(row, "heat_gj", "采用热量", heat, "GJ", method="计算",
                      selection_method="DERIVED", source=method.title, source_id=self.source_id,
                      version=self.version, location=method.clause)
        amounts = {gj_field: heat}
        if "factor" in row:
            amounts["factor"] = row["factor"]
        return ctx.run(row, terminal, amounts), f"{method.clause}；{terminal.clause}"


    def _emit_component(self, ctx, row, field, value, clause, unit, label, suffix=""):
        ctx.emit(row, field.label, value, clause, deduct=field.key in SUBTRACTED,
                 label=label, suffix=suffix)
        ctx.lines[-1].update({
            "component": field.key, "accounting_unit": unit, "unit": field.unit,
            "gas_id": "CO2" if field.unit == "tCO₂" else "CO2e",
        })

    def _characterize_co2(self, ctx, row, source_unit, value, recorded):
        if self.unit == "tCO₂e" and source_unit == "tCO₂":
            if row["id"] in recorded:
                return value * Decimal(1)
            recorded.add(row["id"])
            ctx.parameter(row, "co2_gwp", "二氧化碳全球增温潜势", 1, "tCO₂e/tCO₂",
                          method="CO₂ 当量折算", selection_method="STANDARD_REQUIRED",
                          source_id=self.source_id, source=self.total_rule.clause,
                          version=self.version, location=self.total_rule.clause)
            return value * Decimal(1)
        return value

    def _account(self, ctx):
        if self.standard_id == COATINGS:
            self._check_coatings_recovery(ctx)
        elif self.standard_id == LANDFILL:
            self._check_landfill_generation(ctx)
        quantities = defaultdict(dict)
        manual = set()
        co2_parameters = set()
        for row in ctx.tables[VERIFIED]:
            unit = unit_of(row)
            supplied = [f for f in self.total_rule.fields if f.key in row]
            if not supplied:
                raise ValueError(f"{ctx.row_locations[row['id']]}：请至少填写一个已核算的分项量。")
            for field in supplied:
                marker = (unit, field.key)
                if marker in manual:
                    raise ValueError(f"同一核算单元重复填写了{field.label}。")
                manual.add(marker)
                value = field.parse(row[field.key])
                quantities[unit][field.key] = self._characterize_co2(ctx, row, field.unit, value, co2_parameters)
                label = f"{unit} · {field.label}" if unit else field.label
                self._emit_component(ctx, row, field, value, self.total_rule.clause,
                                     unit, label, suffix="." + field.key)

        for key, component in self.postings.items():
            rule = self.rules[key]
            field = self.components[component]
            for row in ctx.tables[key]:
                unit = unit_of(row)
                if (unit, component) in manual:
                    raise ValueError(f"{ctx.row_locations[row['id']]}：本单元已填{field.label}的分项量，请保留一种录入方式。")
                emissions, clause = self._activity_emissions(ctx, row, rule)
                amount = self._characterize_co2(ctx, row, rule.unit, emissions, co2_parameters)
                for pid, title, used, measure, location in FIXED_PARAMETERS.get((self.standard_id, key), ()):
                    ctx.parameter(row, pid, title, used, measure, method="标准指定",
                                  selection_method="STANDARD_REQUIRED", source_id=self.source_id,
                                  source=location, version=self.version, location=location)
                values = quantities[unit]
                values[component] = values.get(component, Decimal(0)) + amount
                label = row.get("label") or rule.title
                if unit:
                    label = f"{unit} · {label}"
                self._emit_component(ctx, row, field, amount, clause, unit, label)

        if len(quantities) > 1 and "" in quantities:
            raise ValueError("分单元核算时，请为各行填写所属核算单元，以免和企业合计重复。")
        for unit, supplied in quantities.items():
            values = {key: supplied.get(key, Decimal(0)) for key in self.components}
            amount = self.total_rule.calculate(values)
            ctx.secondary_results.append({
                "kind": "boundary", "label": unit or "企业", "amount": str(amount), "unit": self.unit, "clause": self.total_rule.clause,
                "components": {key: str(value) for key, value in values.items()},
            })

        company_wide = bool({"", "企业", "企业合计"}.intersection(quantities))
        for key, rule in self.separate_rules.items():
            for row in ctx.tables[key]:
                unit = unit_of(row)
                amount = ctx.run(row, rule)
                if self.standard_id == COPPER and amount != 0:
                    location = ctx.row_locations[row["id"]]
                    if not quantities:
                        raise ValueError(f"{location}：已填报非零工序排放，请核对并补充企业边界分项或活动明细。")
                    if unit and unit not in quantities and not company_wide:
                        raise ValueError(f"{location}：请补充核算单元“{unit}”的企业边界分项或活动明细，或者填报企业整体账。")
                ctx.secondary_results.append({
                    "kind": "disclosure", "label": f"{unit} {rule.title}".strip(), "amount": str(amount),
                    "unit": rule.unit, "clause": rule.clause,
                })
        for row in ctx.tables.get("reported_exports", []):
            unit = unit_of(row)
            if not {"electricity", "heat"}.intersection(row):
                raise ValueError("输出电热单报请填写输出电量或热量。")
            for key, name, measure in (("electricity", "输出电量", "MWh"), ("heat", "输出热量", "GJ")):
                if key in row:
                    amount = Field(key, name, measure).parse(row[key])
                    ctx.secondary_results.append({
                        "kind": "disclosure", "label": f"{unit} {name}".strip(), "amount": str(amount),
                        "unit": measure, "clause": "8.4.1",
                    })

    def calculate_enterprise(self, payload):
        result = super().calculate_enterprise(payload)
        boundaries = [row for row in result["secondary_results"] if row["kind"] == "boundary"]
        with localcontext(Context(prec=POLICY.precision, rounding=POLICY.rounding)):
            result["total_tco2e"] = str(sum((Decimal(row["amount"]) for row in boundaries), Decimal(0)))
        rule_ids = [self.algorithm_version]
        if boundaries:
            rule_ids.append(self.total_rule.key)
        tables = payload["tables"]
        rule_ids.extend(key for key in self.postings if tables[key])
        used_heat_methods = {HEAT_METHODS[row["heat_method"]] for key in self.heat_terminals
                             for row in tables[key] if "heat_method" in row}
        rule_ids.extend(sorted(used_heat_methods))
        rule_ids.extend(key for key in self.separate_rules if tables[key])
        if "output_value" in payload:
            rule = self.rules["production_value_intensity"]
            try:
                amount = rule.calculate({"emissions": result["total_tco2e"], "output": payload["output_value"]})
            except ValueError as exc:
                result["warnings"].append(f"万元产值排放强度未列示：{exc}")
            else:
                rule_ids.append(rule.key)
                result["secondary_results"].append({
                    "kind": "disclosure", "label": rule.title, "amount": str(amount),
                    "unit": rule.unit, "clause": rule.clause,
                })
        result["rule_ids"] = rule_ids
        return result


ENTERPRISES = {key: RemainingEnterprise(key, title) for key, title in REMAINING_TITLES.items()}
