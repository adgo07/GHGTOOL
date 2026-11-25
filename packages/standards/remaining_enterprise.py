"""Annual accounting for industries whose approved boundary expression is additive.

The component formula supplies the actual total. Posting maps only contain
terminal emissions from the specific edition. Activity and adopted totals may
be combined across components, never for the same component in the same unit.
"""
from collections import defaultdict
from decimal import Context, Decimal, localcontext

from .industry_enterprise_rows import IndustryEnterprise, Table, columns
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
        for key, component in self.postings.items():
            rule = rules[key]
            field = self.components[component]
            co2_equivalence = (key in CO2_GWP1_POSTINGS.get(standard_id, ())
                               and rule.unit == "tCO₂" and field.unit == "tCO₂e")
            if rule.unit != field.unit and not co2_equivalence:
                raise ValueError(f"{standard_id}/{key} 的排放单位与所归分项不符。")
            tables[key] = Table(rule.title, columns(rule) + (UNIT_COLUMN,))
        tables[VERIFIED] = Table("已核算的分项量（按需填写）", (UNIT_COLUMN,) + columns(total))
        self.separate_rules = {}
        if standard_id in {"gbt_32151_42_2024", "gbt_32151_43_2024", "gbt_32151_44_2024"}:
            self.separate_rules = {key: rule for key, rule in rules.items() if key.startswith("stage_")}
            for key, rule in self.separate_rules.items():
                tables[key] = Table("工序单报 · " + rule.title, columns(rule) + (UNIT_COLUMN,))
        if standard_id == "gbt_32151_39_2025":
            tables["reported_exports"] = Table("输出电热（单独报告）", (
                ("electricity", "输出电量", "MWh"), ("heat", "输出热量", "GJ"), UNIT_COLUMN))
        headers = (("output_value", "本年度产值（计算强度时填）", "万元"),) if "production_value_intensity" in rules else ()
        super().__init__(standard_id, title, total.unit, rules, tables, headers=headers, special=self._account)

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
                amount = self._characterize_co2(ctx, row, rule.unit, ctx.run(row, rule), co2_parameters)
                for pid, title, used, measure, location in FIXED_PARAMETERS.get((self.standard_id, key), ()):
                    ctx.parameter(row, pid, title, used, measure, method="标准指定",
                                  selection_method="STANDARD_REQUIRED", source_id=self.source_id,
                                  source=location, version=self.version, location=location)
                values = quantities[unit]
                values[component] = values.get(component, Decimal(0)) + amount
                label = row.get("label") or rule.title
                if unit:
                    label = f"{unit} · {label}"
                self._emit_component(ctx, row, field, amount, rule.clause, unit, label)

        if len(quantities) > 1 and "" in quantities:
            raise ValueError("分单元核算时，请为各行填写所属核算单元，以免和企业合计重复。")
        for unit, supplied in quantities.items():
            values = {key: supplied.get(key, Decimal(0)) for key in self.components}
            amount = self.total_rule.calculate(values)
            ctx.secondary_results.append({
                "kind": "boundary", "label": unit or "企业", "amount": str(amount), "unit": self.unit, "clause": self.total_rule.clause,
                "components": {key: str(value) for key, value in values.items()},
            })

        for key, rule in self.separate_rules.items():
            for row in ctx.tables[key]:
                unit = unit_of(row)
                amount = ctx.run(row, rule)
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
        with localcontext(Context(prec=POLICY.precision, rounding=POLICY.rounding)):
            result["total_tco2e"] = str(sum((Decimal(row["amount"]) for row in result["secondary_results"]
                                              if row["kind"] == "boundary"), Decimal(0)))
        if "output_value" in payload:
            rule = self.rules["production_value_intensity"]
            try:
                amount = rule.calculate({"emissions": result["total_tco2e"], "output": payload["output_value"]})
            except ValueError as exc:
                result["warnings"].append(f"万元产值排放强度未列示：{exc}")
            else:
                result["secondary_results"].append({
                    "kind": "disclosure", "label": rule.title, "amount": str(amount),
                    "unit": rule.unit, "clause": rule.clause,
                })
        result["rule_ids"] = [self.algorithm_version, self.total_rule.key, *(
            key for key in self.postings if payload["tables"][key]
        )]
        return result


ENTERPRISES = {key: RemainingEnterprise(key, title) for key, title in REMAINING_TITLES.items()}
