"""Annual composition for the remaining industries in the full product."""
from .building_gypsum import BUILDING_GYPSUM_ID, ENTERPRISE as GYPSUM
from .industry_additive_enterprise import AdditiveEnterprise, VERIFIED
from .industry_input_values import _text
from .industry_remaining_a import FORMULAS as A
from .industry_remaining_b import FORMULAS as B
from .industry_remaining_c import FORMULAS as C
from .remaining_industries import REMAINING_TITLES
from .remaining_postings_a import FIXED_PARAMETERS as A_PARAMETERS, POSTINGS as A_POSTINGS
from .remaining_postings_b import CO2_GWP1_POSTINGS, FIXED_PARAMETERS as B_PARAMETERS, POSTINGS as B_POSTINGS
from .remaining_postings_c import POSTINGS as C_POSTINGS


RULES = {**A, **B, **C}
POSTINGS = {**A_POSTINGS, **B_POSTINGS, **C_POSTINGS}
FIXED_PARAMETERS = {**A_PARAMETERS, **B_PARAMETERS}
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


class RemainingEnterprise(AdditiveEnterprise):
    def __init__(self, standard_id, title):
        table_extensions = {}
        extension_headers = ()
        if standard_id == COATINGS:
            table_extensions = {"wastewater": RECOVERY_FIELDS, VERIFIED: COATINGS_ADOPTED_PROCESS}
            extension_headers = (SHARED_RECOVERY,)
        elif standard_id == LANDFILL:
            table_extensions = {"landfill_methane": (GENERATION_SOURCE,)}
        separate_rules = {}
        if standard_id in {COPPER, "gbt_32151_43_2024", "gbt_32151_44_2024"}:
            separate_rules = {rule.key: rule for rule in RULES[standard_id] if rule.key.startswith("stage_")}
        fixed_parameters = {key: values for (sid, key), values in FIXED_PARAMETERS.items() if sid == standard_id}
        super().__init__(standard_id, title, RULES[standard_id], POSTINGS[standard_id],
                         co2_postings=CO2_GWP1_POSTINGS.get(standard_id, ()), fixed_parameters=fixed_parameters,
                         table_extensions=table_extensions, extension_headers=extension_headers,
                         separate_rules=separate_rules)
        if standard_id in (COATINGS, COPPER, LANDFILL):
            self.algorithm_version = standard_id.upper().replace("_", "-") + "-ENTERPRISE-3"
        if standard_id == COATINGS:
            self.FORM_SPEC["legacy_omitted_headers"] = (SHARED_RECOVERY[0],)
            choices = self.FORM_SPEC.setdefault("field_choices", {})
            choices.update({SHARED_RECOVERY[0]: ("是", "否"), COATINGS_ADOPTED_PROCESS[0][0]: ("是", "否")})

    def _check_industry_inputs(self, ctx):
        if self.standard_id == COATINGS:
            self._check_coatings_recovery(ctx)
        elif self.standard_id == LANDFILL:
            self._check_landfill_generation(ctx)

    def _check_disclosure_boundary(self, ctx, row, unit, amount, quantities):
        if self.standard_id != COPPER or amount == 0:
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


ENTERPRISES = {
    key: GYPSUM if key == BUILDING_GYPSUM_ID else RemainingEnterprise(key, title)
    for key, title in REMAINING_TITLES.items()
}
