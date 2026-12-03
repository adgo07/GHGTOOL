"""Annual composition for the remaining industries in the full product."""
from decimal import Decimal

from .building_gypsum import BUILDING_GYPSUM_ID, ENTERPRISE as GYPSUM
from . import cold_store_refrigerants as cold
from .industry_additive_enterprise import AdditiveEnterprise, VERIFIED
from .industry_input_values import _text
from .industry_remaining_a import FORMULAS as A
from .industry_remaining_b import FORMULAS as B
from .industry_remaining_c import FORMULAS as C
from .industry_reported_items_full import DISCLOSURES_BY_STANDARD
from .industry_wood_enterprise import WOOD_ID, WoodEnterprise
from .remaining_industries import REMAINING_TITLES
from .remaining_postings_a import FIXED_PARAMETERS as A_PARAMETERS, POSTINGS as A_POSTINGS
from .remaining_postings_b import CO2_GWP1_POSTINGS, FIXED_PARAMETERS as B_PARAMETERS, POSTINGS as B_POSTINGS
from .remaining_postings_c import POSTINGS as C_POSTINGS


RULES = {**A, **B, **C}
POSTINGS = {**A_POSTINGS, **B_POSTINGS, **C_POSTINGS}
FIXED_PARAMETERS = {**A_PARAMETERS, **B_PARAMETERS}
COATINGS = "gbt_32151_32_2024"
COPPER = "gbt_32151_42_2024"
LEAD = "gbt_32151_43_2024"
ZINC = "gbt_32151_44_2024"
SMELTING_STAGE_STANDARDS = {COPPER, LEAD, ZINC}
LANDFILL = "gbt_32151_49_2026"
COLD_STORE = "gbt_32151_50_2025"
STAMPING = "gbt_32151_51_2025"
SULFURIC_ACID = "gbt_32151_54_2025"
ORDINARY_POWER = "常规网电"
PURCHASE_POWER_TYPES = {
    STAMPING: ("未并网非化石直供", "符合条件的市场化非化石购电"),
    SULFURIC_ACID: ("外购绿电", "购入电量采用适用绿证", "购入的余热发电量"),
}
PURCHASE_POWER_CATEGORY = ("power_category", "购电属性（按实际购入电量分行）", "")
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


class RemainingEnterprise(AdditiveEnterprise):
    def __init__(self, standard_id, title):
        table_extensions = {}
        extension_headers = ()
        if standard_id == COATINGS:
            table_extensions = {"wastewater": RECOVERY_FIELDS, VERIFIED: COATINGS_ADOPTED_PROCESS}
            extension_headers = (SHARED_RECOVERY,)
        elif standard_id == LANDFILL:
            table_extensions = {"landfill_methane": (GENERATION_SOURCE,)}
        elif standard_id == COLD_STORE:
            table_extensions = {"refrigerant": cold.FIELDS}
        elif standard_id in PURCHASE_POWER_TYPES:
            table_extensions = {"power_in": (PURCHASE_POWER_CATEGORY,)}
        separate_rules = {}
        if standard_id in SMELTING_STAGE_STANDARDS:
            separate_rules = {rule.key: rule for rule in RULES[standard_id] if rule.key.startswith("stage_")}
        fixed_parameters = {key: values for (sid, key), values in FIXED_PARAMETERS.items() if sid == standard_id}
        super().__init__(standard_id, title, RULES[standard_id], POSTINGS[standard_id],
                         co2_postings=CO2_GWP1_POSTINGS.get(standard_id, ()), fixed_parameters=fixed_parameters,
                         table_extensions=table_extensions, extension_headers=extension_headers,
                         separate_rules=separate_rules, disclosures=DISCLOSURES_BY_STANDARD.get(standard_id, ()))
        if standard_id in SMELTING_STAGE_STANDARDS | {COATINGS, LANDFILL, COLD_STORE, *PURCHASE_POWER_TYPES}:
            self.algorithm_version = standard_id.upper().replace("_", "-") + "-ENTERPRISE-3"
        if standard_id == COLD_STORE:
            self.FORM_SPEC.setdefault("field_choices", {})["refrigerant_code"] = (*cold.KNOWN, cold.OTHER)
            self.FORM_SPEC["legacy_optional_table_columns"] = {"refrigerant": tuple(f[0] for f in cold.FIELDS)}
        if standard_id == COATINGS:
            self.FORM_SPEC["legacy_omitted_headers"] = (SHARED_RECOVERY[0],)
            choices = self.FORM_SPEC.setdefault("field_choices", {})
            choices.update({SHARED_RECOVERY[0]: ("是", "否"), COATINGS_ADOPTED_PROCESS[0][0]: ("是", "否")})
        elif standard_id in PURCHASE_POWER_TYPES:
            self.FORM_SPEC.setdefault("field_choices", {})[PURCHASE_POWER_CATEGORY[0]] = (
                ORDINARY_POWER, *PURCHASE_POWER_TYPES[standard_id],
            )

    def _activity_emissions(self, ctx, row, terminal):
        if self.standard_id == COLD_STORE and terminal.key == "refrigerant":
            value, source = cold.characterize(row)
            inputs = {f.key: str(value) if f.key == "gwp" else row.get(f.key) for f in terminal.fields}
            amount = terminal.calculate(inputs)
            mixture = row.get("refrigerant_code") == cold.OTHER
            ctx.parameter(row, "gwp", "冷媒全球变暖潜势", value, "tCO₂e/t",
                          method="组分质量加权" if mixture else "附录 D 所列值", source=source,
                          selection_method="MANUAL_OVERRIDE" if mixture else "STANDARD_REQUIRED",
                          source_id=self.source_id, version=self.version, location=cold.REFERENCE["location"])
            return amount, terminal.clause
        return super()._activity_emissions(ctx, row, terminal)

    def _check_industry_inputs(self, ctx):
        if self.standard_id == COATINGS:
            self._check_coatings_recovery(ctx)
        elif self.standard_id == LANDFILL:
            self._check_landfill_generation(ctx)
        elif self.standard_id in PURCHASE_POWER_TYPES:
            self._check_purchased_power(ctx)

    def _check_purchased_power(self, ctx):
        zero_categories = PURCHASE_POWER_TYPES[self.standard_id]
        amount_field, factor_field = self.rules["power_in"].fields
        zero_quantity = Decimal(0)
        regular_quantity = Decimal(0)
        for row in ctx.tables["power_in"]:
            location = ctx.row_locations[row["id"]]
            try:
                category = _text(row.get(PURCHASE_POWER_CATEGORY[0]), "购电属性")
                amount = amount_field.parse(row.get(amount_field.key))
                factor = factor_field.parse(row.get(factor_field.key))
            except ValueError as exc:
                raise ValueError(f"{location}：{exc}") from exc
            if category and category not in (ORDINARY_POWER, *zero_categories):
                raise ValueError(f"{location}：请按购电明细选择适用购电属性，自产自用电量无需作为购入填报。")
            if category in zero_categories and factor != 0:
                raise ValueError(f"{location}：该属性下实际购入的电量使用零因子，请与常规网电分行。")
            if category == ORDINARY_POWER and amount > 0 and factor == 0:
                raise ValueError(f"{location}：常规网电应使用相应网电因子，请核对购电属性。")
            if factor == 0:
                zero_quantity += amount
            else:
                regular_quantity += amount
        if not regular_quantity:
            return
        reported = sum((amount_field.parse(row["value"]) for row in ctx.tables["disclosure_green_power"]
                        if "value" in row), Decimal(0))
        if self.standard_id == STAMPING and reported > zero_quantity:
            ctx.warnings.append("单报外购非化石电量大于填报的零因子购入电量，请核对购电边界和适用因子。")
        if self.standard_id == SULFURIC_ACID and reported > zero_quantity:
            ctx.warnings.append("请核对单报的绿电或绿证对应电量的实际来源；合格的购入电量按零因子分行，自产自用量不填入购电。")

    def _check_disclosure_boundary(self, ctx, row, unit, amount, quantities):
        if self.standard_id not in SMELTING_STAGE_STANDARDS or amount == 0:
            return
        location = ctx.row_locations[row["id"]]
        if not quantities:
            raise ValueError(f"{location}：已填报非零工序排放，请核对并补充企业边界分项或活动明细。")
        company_wide = {"", "企业", "企业合计"}.intersection(quantities)
        if unit and unit not in quantities and not company_wide:
            raise ValueError(f"{location}：请补充核算单元“{unit}”的企业边界分项或活动明细，或者填报企业整体账。")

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


WOOD_ENTERPRISE = WoodEnterprise(
    REMAINING_TITLES[WOOD_ID], RULES[WOOD_ID], POSTINGS[WOOD_ID],
    co2_postings=CO2_GWP1_POSTINGS[WOOD_ID],
    fixed_parameters={key: values for (sid, key), values in FIXED_PARAMETERS.items() if sid == WOOD_ID},
)
ENTERPRISES = {
    key: GYPSUM if key == BUILDING_GYPSUM_ID else WOOD_ENTERPRISE if key == WOOD_ID else RemainingEnterprise(key, title)
    for key, title in REMAINING_TITLES.items()
}
