"""Source requirements for the factors consumed by annual industry accounting."""

from datetime import date
from decimal import Decimal
from importlib.resources import files
import json
import re
import unicodedata

from packages.core.models import AccountingPeriod, PeriodType

from .industry_electricity_scope import (
    DIRECT_NONFOSSIL_POWER, FALLBACK_PROOF_COLUMN, MARKET_POWER, NATIONAL_FALLBACK_POWER,
    NATIONAL_FALLBACK_SUBJECT, REGION_FIRST, RESIDUAL_POWER, RESIDUAL_SUBJECT, SCOPE_CHOICES, SCOPE_COLUMN,
    SUPPLY_PROOF_COLUMN, qualified_zero_inputs, scope_form_fields, validate_power_scope,
)
from .industry_formula import POLICY
from .industry_input_values import _text
from .national_default_factors import (
    NationalFactorAssetError, national_default_lifecycle_status, national_latest_unavailable,
    national_lifecycle_message, resolve_national_default,
)


GRID = "gbt_32151_2_2015"
GRID_LOSS_SUBJECT = "grid_loss_supply"
GRID_LOSS_REGION_BY_PROVINCE = {
    province: region
    for region, provinces in {
        "华北": ("北京", "天津", "河北", "山西", "山东", "蒙西", "内蒙古西部", "内蒙古自治区西部"),
        "东北": ("辽宁", "吉林", "黑龙江", "蒙东", "内蒙古东部", "内蒙古自治区东部"),
        "华东": ("上海", "江苏", "浙江", "安徽", "福建"),
        "西北": ("陕西", "甘肃", "青海", "宁夏", "新疆"),
        "南方": ("广东", "广西", "云南", "贵州", "海南"),
    }.items()
    for province in provinces
}
COAL = "gbt_32151_11_2026"
PHOSPHATE = "gbt_32151_45_2024"
CHEMICAL = "gbt_32151_10_2023"
CHEMICAL_PROCESS_ROLES = {("carbonate", "factor"), ("adipic_n2o", "formation")}
ALUMINIUM = "gbt_32151_4_2026"
STEEL = "gbt_32151_5_2026"
FLUOROCHEMICAL = "gbt_32151_17_2023"
FLUORINATED_PRODUCT_TABLE = "f_product"
FLUORINATED_GWP = json.loads(files("packages.standards").joinpath("industry_fluorinated_gwp.json").read_text(encoding="utf-8"))
FLUORINATED_PRODUCT_ALIASES = {
    parameter.get("product_alias", gas): gas for gas, parameter in FLUORINATED_GWP["parameters"].items()
}
FLUORINATED_PRODUCTS = {
    "HFC-32": "HFCs", "HFC-125": "HFCs", "HFC-134a": "HFCs", "HFC-143a": "HFCs",
    "HFC-152a": "HFCs", "HFC-227ea": "HFCs", "HFC-236fa": "HFCs", "HFC-245fa": "HFCs",
    "CF4": "PFCs", "C2F6": "PFCs", "C3F8": "PFCs", "SF6": "SF6",
}
ANODE_EFFECT_TABLE = "electrolysis_measured"
ANODE_EFFECT_SPECIES = {"cf4_kg_per_t": "CF4", "c2f6_kg_per_t": "C2F6"}
LIVESTOCK = "gbt_32151_22_2024"
FOOD = "gbt_32151_25_2024"
ENTERIC_TABLES = ("enteric__annual_stock", "enteric__short_cycle")
MANURE_CH4_TABLES = ("manure_ch4__annual_stock", "manure_ch4__short_cycle")
MANURE_N2O_TABLES = ("manure_n2o__annual_stock", "manure_n2o__short_cycle")
MANURE_TABLES = (*MANURE_CH4_TABLES, *MANURE_N2O_TABLES)
FOOD_CARBONATES = "carbonates__carbonates"
GLASS_CARBONATES = ("CaCO3", "MgCO3", "FeCO3", "MnCO3", "Na2CO3")
NINE_CARBONATES = ("CaCO3", "MgCO3", "Na2CO3", "BaCO3", "Li2CO3", "K2CO3", "SrCO3", "NaHCO3", "FeCO3")
COMMON_CARBONATES = (
    "CaCO3", "MgCO3", "Na2CO3", "NaHCO3", "FeCO3", "MnCO3", "BaCO3", "Li2CO3", "K2CO3", "SrCO3", "CaMg(CO3)2",
)
CARBONATE_SPECIES = {
    (FOOD, FOOD_CARBONATES): NINE_CARBONATES,
    ("gbt_32151_1_2015", "desulfurization"): NINE_CARBONATES,
    (ALUMINIUM, "carbonate"): ("CaCO3", "MgCO3", "Na2CO3", "NaHCO3", "FeCO3", "K2CO3"),
    (STEEL, "flux_stock"): ("CaCO3",),
    ("gbt_32151_7_2023", "carbonate_component"): GLASS_CARBONATES,
    ("gbt_32151_13_2023", "desulfurization"): COMMON_CARBONATES,
    ("gbt_32151_15_2023", "desulfurization"): COMMON_CARBONATES,
    ("gbt_32151_17_2023", "carbonate_process_co2e"): COMMON_CARBONATES,
    ("gbt_32151_28_2024", "carbonate_decomposition"): COMMON_CARBONATES,
    ("gbt_32151_28_2024", "carbonation"): COMMON_CARBONATES,
    ("gbt_32151_33_2025", "carbonate"): COMMON_CARBONATES,
    ("gbt_32151_35_2025", "carbonate"): (*GLASS_CARBONATES, "CaMg(CO3)2"),
    ("gbt_32151_36_2024", "carbonate"): (*GLASS_CARBONATES, "CaMg(CO3)2"),
    ("gbt_32151_41_2024", "carbonate"): ("CaCO3", "Na2CO3", "NaHCO3"),
    ("gbt_32151_42_2024", "carbonate"): ("CaCO3", "Na2CO3"),
    ("gbt_32151_43_2024", "carbonate"): ("CaCO3", "Na2CO3"),
    ("gbt_32151_44_2024", "carbonate"): ("CaCO3", "Na2CO3", "SrCO3", "NaHCO3"),
    ("gbt_32151_45_2024", "carbonate"): COMMON_CARBONATES,
    ("gbt_32151_46_2024", "carbonate"): COMMON_CARBONATES,
}
CARBONATE_FRACTION_TABLES = {"carbonate_process_co2e", "carbonate_decomposition", "carbonation"}
CARBONATE_TABLES = {table for _, table in CARBONATE_SPECIES}
ENTERIC_CONTEXT = (
    ("animal_species", "采用国家库时的实际畜种", ""),
    ("animal_stage", "采用国家库时的实际饲养阶段", ""),
    ("enteric_fallback_reason", "无法直接测定及按实际饲料计算的说明", ""),
)
MANURE_CONTEXT = (
    ("animal_species", "采用国家库时的实际畜种", ""),
    ("manure_region", "采用国家库时的养殖地所属地区", ""),
    ("manure_fallback_reason", "无法按本场粪便管理参数计算的说明", ""),
)
ANODE_EFFECT_CONTEXT = (
    ("pfc_measurement_available", "有符合要求的阳极效应测定数据", ""),
    ("pfc_slope_available", "有满足斜率法的监测数据", ""),
    ("pfc_fallback_reason", "测定及斜率法均不可用的依据", ""),
)
CARBONATE_CONTEXT = (("carbonate_species", "采用国家库时的实际碳酸盐组分", ""),)
ALUMINIUM_CARBONATE_CONTEXT = (*CARBONATE_CONTEXT,
    ("carbonate_mass_basis", "采用国家库时的碳酸盐用量口径", ""),
    ("carbonate_basis_evidence", "碳酸盐组分净用量的计量或折算依据", ""),
)
STEEL_CARBONATE_CONTEXT = (*CARBONATE_CONTEXT, ("flux_material", "采用国家库时的实际熔剂", ""))
FLUORINATED_PRODUCT_CONTEXT = (
    ("fluorinated_product", "实际含氟产品（表 C.4）", ""),
    ("sf6_high_purity_process", "SF₆ 生产需要高度提纯（适用时填写）", ""),
    ("sf6_purity_pct", "SF₆ 产品纯度（适用时填写）", "%"),
    ("fluorinated_process_evidence", "实际产品和适用工艺的依据", ""),
)
ALTERNATIVE_FUEL_HEAT = "alternative_fuel_heat"
ELECTRIC_UNITS = {"tCO₂/MWh", "tCO₂e/MWh"}
DIRECTIONAL_UTILITY_TABLES = {
    "water_steam", "power_metered", "heat_metered", "heat_hot_water", "heat_steam_known",
    "heat_steam_saturated", "heat_steam_superheated",
}
FACTOR_BASIS_SUFFIX = "_factor_basis"
_BASIS_DETAILS = {
    "国家库": "条目适用对象",
    "实测": "检测报告及批次",
    "检测报告": "报告编号及批次",
    "供应商": "资料名称及编号",
    "供热方": "资料名称及编号",
    "自备电厂": "资料名称及编号",
    "矿井鉴定": "鉴定报告编号",
    "供电方": "资料名称及编号",
    "计算": "公式或方法｜所用数值及出处",
    "核算报告": "报告编号｜分项位置｜所用因子及出处",
}
FACTOR_BASIS_HELP = "\n".join(f"{mode}：{_BASIS_DETAILS[mode]}" for mode in ("国家库", "实测", "计算", "核算报告"))
BASIS_EXAMPLES_LABEL = "可用格式"
BASIS_REQUIRED_HINT = "请填写取值依据。"
BASIS_FORMAT_HINT = "取值依据格式有误。"
FUEL_CARBON = {"carbon_per_gj", "carbon_intensity"}
GAS_OR_MASS_CARBON = {
    "fuel_gas", "fuel_mass", "fuel_mass_carbon", "fuel_gas_carbon", "gangue",
    "gas_fuel", "mass_fuel", "main_fuel_gas", "main_fuel_mass", "auxiliary_fuel_gas",
    "auxiliary_fuel_mass", "ancillary_fuel_gas", "ancillary_fuel_mass", "burn_mass", "burn_gas",
}
OTHER_FIELDS = {
    "adipic_n2o": {"formation", "removal_pct"},
    "measured_coal": {"oxidation_pct"},
    "wastewater": {"ef", "mcf", "potential"},
    "wastewater_cod": {"ef"},
    "wastewater__water_balance": {"capacity", "correction"},
    "f_product": {"emission_pct"},
    "electrolysis_measured": {"cf4_kg_per_t", "c2f6_kg_per_t"},
    "co2_feedstock__industrial": {"loss"},
    "manure_n2o__annual_stock": {"direct", "indirect"},
    "manure_n2o__short_cycle": {"direct", "indirect"},
    "fertilizer__mineral": {"direct_factor", "volatile_factor", "leached_factor"},
    "fertilizer__organic": {"direct_factor", "volatile_factor", "leached_factor"},
    "fertilizer__residue": {"direct_factor", "volatile_factor", "leached_factor"},
    "landfill_methane": {"oxidation"},
    "process_byproduct": {"yield", "residual", "collection", "removal"},
    "process_gas": {"residual", "utilization", "collection", "removal"},
    "waste_gas": {"oxidation"},
    "waste_solid": {"carbon", "efficiency"},
    "normal_flare": {"oxidation_pct"},
    "abnormal_flare": {"oxidation_pct"},
    "continuous_coke": {"carbon_pct", "oxidation_pct"},
    "batch_catalyst": {"oxidation_pct"},
    "desulfurization": {"conversion_pct"},
    "carbon_powder": {"carbon_pct"},
    "reductant": {"carbon", "oxidation"},
    "treatment": {"oxidation_pct"},
    "feed_solid": {"carbon"},
    "feed_gas": {"carbon"},
    "other_gas": {"carbon_per_unit", "oxidation_pct"},
    "other_solid": {"carbon_per_unit", "oxidation_pct"},
    "oven_gas": {"carbon_per_unit", "oxidation_pct"},
    "regular_feed": {"carbon_per_unit"},
    "recovery_feed": {"carbon_per_unit"},
    "recovered_oven_gas": {"carbon_per_unit"},
    "coke_output": {"carbon_per_unit"},
    "byproduct": {"carbon_per_unit"},
    "process_generation_gas": {"oxidation_pct"},
    "process_generation_solid": {"oxidation_pct"},
    "carbonate_decomposition": {"co2_fraction", "decomposition"},
    "carbonate_process_co2e": {"co2_fraction", "decomposition"},
    "carbonation": {"co2_fraction"},
    "flare_total": {"co2", "methane"},
    "waste_net": {"carbonate", "sludge"},
}
REPORT_TOTAL_TABLES = {"verified_components", "flare_total", "waste_net"}
PUBLISHED_HEAT_EDITIONS = frozenset({"gbt_32151_3_2015", "gbt_32151_6_2015", "gbt_32151_52_2025"})
SUPPLIER_HEAT_EDITIONS = frozenset({"gbt_32151_4_2026", "gbt_32151_47_2024"})
FIXED_FIELDS = {
    ("gbt_32151_3_2015", "dolomite", "factor"): (Decimal("0.478"), "5.2.4.3 式（7）"),
    ("gbt_32151_14_2023", "oxalic_purity", "factor"): (Decimal("0.698"), "6.2.4.3 式（9）"),
}
def factor_columns(standard, table, fields):
    return tuple(
        (field, label, unit)
        for field, label, unit in fields
        if (standard, table, field) not in FIXED_FIELDS and (
            field == "factor" and table != "nonfossil_power"
            or table == "header" and field == "electricity_factor"
            or field in FUEL_CARBON
            or table in GAS_OR_MASS_CARBON and field in {"carbon", "carbon_pct", "oxidation", "oxidation_pct"}
            or table.startswith("fuel_") and field in {"oxidation", "oxidation_pct"}
            or table in {"annual_solid", "annual_gas", "gangue", "mass_fuel", "gas_fuel"}
            and field in {"oxidation", "oxidation_pct"}
            or field in OTHER_FIELDS.get(table, ())
            or table == "mines" and field in {"ch4_factor", "post_factor", "co2_factor"}
            or table == "verified_components" and unit in {"tCO₂", "tCO₂e"}
        )
    )


def _source_field(field, label):
    return field + FACTOR_BASIS_SUFFIX, label + "的取值依据", ""


def _selection_columns(standard, table):
    if standard == FLUOROCHEMICAL and table == FLUORINATED_PRODUCT_TABLE:
        return FLUORINATED_PRODUCT_CONTEXT
    if (standard, table) == (ALUMINIUM, "carbonate"):
        return ALUMINIUM_CARBONATE_CONTEXT
    if (standard, table) == (STEEL, "flux_stock"):
        return STEEL_CARBONATE_CONTEXT
    if standard == ALUMINIUM and table == ANODE_EFFECT_TABLE:
        return ANODE_EFFECT_CONTEXT
    if standard == LIVESTOCK and table in ENTERIC_TABLES:
        return ENTERIC_CONTEXT
    if standard == LIVESTOCK and table in MANURE_TABLES:
        return MANURE_CONTEXT
    if (standard, table) in CARBONATE_SPECIES:
        return CARBONATE_CONTEXT
    return ()


def _form_fields(standard, table, fields):
    columns = factor_columns(standard, table, fields)
    existing = {field for field, _, _ in fields}
    source_fields = (_source_field(field, label) for field, label, _ in columns)
    additions = tuple(field for field in source_fields if field[0] not in existing)
    if any(unit in ELECTRIC_UNITS for _, _, unit in columns) and not {"region", "factor_region"} & existing:
        additions += (("factor_region", "电力因子适用地域（按发布范围填写）", ""),)
    return (*fields, *additions, *scope_form_fields(standard, table), *_selection_columns(standard, table))


def annual_factor_form(standard, spec):
    """Keep the publisher's form intact and add evidence fields for the shared adapters."""
    optional = dict(spec.get("legacy_optional_table_columns", {}))
    choices = dict(spec.get("field_choices", {}))
    if standard == ALUMINIUM:
        choices.update(pfc_measurement_available=("是", "否"), pfc_slope_available=("是", "否"))
        optional[ANODE_EFFECT_TABLE] = tuple(key for key, _, _ in ANODE_EFFECT_CONTEXT)
        choices["carbonate_mass_basis"] = ("已折纯组分净用量", "整批原料用量")
    if standard == STEEL:
        choices["flux_material"] = ("石灰石", "其他熔剂")
    if standard == FLUOROCHEMICAL:
        choices.update(fluorinated_product=tuple(FLUORINATED_GWP["parameters"]), sf6_high_purity_process=("是", "否"))
        optional[FLUORINATED_PRODUCT_TABLE] = tuple(key for key, _, _ in FLUORINATED_PRODUCT_CONTEXT)
    if standard == LIVESTOCK:
        choices.update(animal_species=("奶牛", "肉牛", "水牛", "绵羊", "山羊", "猪", "家禽"),
                       animal_stage=("当年生", "其它成年", "繁殖母畜", "未指定"),
                       manure_region=("华北", "东北", "华东", "中南", "西南", "西北"))
        optional.update({table: tuple(key for key, _, _ in ENTERIC_CONTEXT) for table in ENTERIC_TABLES})
        optional.update({table: tuple(key for key, _, _ in MANURE_CONTEXT) for table in MANURE_TABLES})
    for (edition, table), species in CARBONATE_SPECIES.items():
        if edition == standard:
            choices["carbonate_species"] = species
            optional[table] = tuple(key for key, _, _ in _selection_columns(edition, table))
    return {
        **spec,
        "legacy_optional_table_columns": optional,
        "headers": _form_fields(standard, "header", spec["headers"]),
        "tables": {
            table: (label, _form_fields(standard, table, fields))
            for table, (label, fields) in spec["tables"].items()
        },
        "field_choices": choices | {
            SCOPE_COLUMN[0]: (*SCOPE_CHOICES, NATIONAL_FALLBACK_POWER) if standard == REGION_FIRST else SCOPE_CHOICES,
        },
    }


def _blank(value):
    return value is None or value == ""


def _applies(standard, table, field, row):
    if table in REPORT_TOTAL_TABLES:
        return not _blank(row.get(field))
    if table == "measured_coal" and field == "oxidation_pct":
        return not _blank(row.get(field)) or not _blank(row.get(field + FACTOR_BASIS_SUFFIX))
    if standard == COAL and table == "treatment" and row.get("route") in {"提浓", "原料", "外售"}:
        return False
    if standard == COAL and table == "mines":
        if field == "ch4_factor":
            return row.get("method") == "产量因子"
        if field == "post_factor":
            return row.get("post_activity") == "有"
        return row.get("kind") == "井工" and (row.get("co2_outburst") == "是" or not _blank(row.get(field)))
    return True


def _modes(standard, table, field, unit, row):
    if table in REPORT_TOTAL_TABLES:
        return ("核算报告",)
    if unit in ELECTRIC_UNITS:
        if standard == COAL and table in {"power_in", "power_out"}:
            return ("国家库", "实测", "供电方")
        if standard in SUPPLIER_HEAT_EDITIONS:
            return ("国家库", "自备电厂")
        return ("国家库",)
    if table == "ore" and standard == PHOSPHATE:
        return ("实测",)
    if table == "mines" and (field == "co2_factor" or field == "ch4_factor" and row.get("kind") == "井工"):
        return ("实测", "矿井鉴定")
    if table == "rice__rice_ch4":
        return ("国家库",)
    if _is_heat_table(table):
        if standard in PUBLISHED_HEAT_EDITIONS:
            return ("国家库",)
        if standard in SUPPLIER_HEAT_EDITIONS:
            return ("国家库", "供热方")
        if standard == "gbt_32151_12_2018":
            return ("国家库",)
        return ("国家库", "实测", "供热方")
    return ("国家库", "实测", "检测报告", "供应商", "计算")


def _national_subject_is_implicit(standard, table, field, unit):
    return (unit in ELECTRIC_UNITS or _is_heat_table(table) or table == ALTERNATIVE_FUEL_HEAT
            or _needs_process_subject(standard, table, field))


def factor_basis_examples(standard, table, field, unit, row=None):
    """Examples from the same accepted source modes used for formal validation."""
    modes = _modes(standard, table, field, unit, row or {})
    if row is None and standard == COAL and table == "mines" and field == "ch4_factor":
        underground = _modes(standard, table, field, unit, {"kind": "井工"})
        modes = tuple(dict.fromkeys((*underground, *modes)))
    implicit = _national_subject_is_implicit(standard, table, field, unit)
    return tuple("国家库" if mode == "国家库" and implicit else f"{mode}：{_BASIS_DETAILS[mode]}" for mode in modes)


def _is_heat_table(table):
    return table.startswith(("heat_", "bought_heat", "sold_heat", "purchased_heat__", "exported_heat__",
                             "bought_steam_", "sold_steam_")) or table in {
        "bought_hot_water", "sold_hot_water", "water_steam",
        "main_bought_heat", "auxiliary_bought_heat", "ancillary_bought_heat",
    }


def _direction(table, row):
    if table in DIRECTIONAL_UTILITY_TABLES:
        return {"购入": "purchase", "输出": "export"}.get(row.get("direction"))
    if table.startswith(("sold_", "exported_")) or table.endswith("_out"):
        return "export"
    if table == "production_power":
        return None
    return "purchase"


def _fluorinated_product_id(row):
    product = _text(row.get("fluorinated_product"), "实际含氟产品", required=True)
    identifier = unicodedata.normalize("NFKC", product)
    return FLUORINATED_PRODUCT_ALIASES.get(identifier, identifier)


def _fluorinated_product_subject(row):
    identifier = _fluorinated_product_id(row)
    family = FLUORINATED_PRODUCTS.get(identifier)
    if family is None:
        raise ValueError("该含氟产品没有相符的已核验国家库条目。")
    _text(row.get("fluorinated_process_evidence"), "实际产品和适用工艺的依据", required=True)
    if family == "SF6":
        purity = row.get("sf6_purity_pct")
        if (row.get("sf6_high_purity_process") != "否" or _blank(purity)
                or not Decimal(0) < POLICY.parse(purity) < Decimal("99.999")):
            raise ValueError("SF₆ 国家库候选仅适用于无需高度提纯且产品纯度低于 99.999% 的工况。")
    return family


def _process_factor_subject(standard, table, field, row, detail):
    if table == ANODE_EFFECT_TABLE:
        if row.get("pfc_measurement_available") != "否" or row.get("pfc_slope_available") != "否":
            raise ValueError("先确认该阳极效应实测及斜率计算均不可用，再选择国家库。")
        _text(row.get("pfc_fallback_reason"), "测定及斜率法均不可用的依据", required=True)
        subject = ANODE_EFFECT_SPECIES[field]
    elif table == FLUORINATED_PRODUCT_TABLE:
        subject = _fluorinated_product_subject(row)
    elif table in CARBONATE_TABLES:
        species = _text(row.get("carbonate_species"), "实际碳酸盐组分", required=True)
        subject = unicodedata.normalize("NFKC", species).casefold()
        if standard == ALUMINIUM:
            if row.get("carbonate_mass_basis") != "已折纯组分净用量":
                raise ValueError("请先按实际组分折算碳酸盐净用量，再选用纯组分排放因子。")
            _text(row.get("carbonate_basis_evidence"), "碳酸盐组分净用量的计量或折算依据", required=True)
        if standard == STEEL and row.get("flux_material") != "石灰石":
            raise ValueError("该国家库条目只适用于石灰石中的碳酸钙，须按实际熔剂填报。")
    elif table in ENTERIC_TABLES:
        species = _text(row.get("animal_species"), "实际畜种", required=True)
        stage = _text(row.get("animal_stage"), "实际饲养阶段", required=True)
        _text(row.get("enteric_fallback_reason"), "无法直接测定及按实际饲料计算的说明", required=True)
        subject = f"{species}／{stage}"
    elif table in MANURE_TABLES:
        subject = _text(row.get("animal_species"), "实际畜种", required=True)
        _text(row.get("manure_fallback_reason"), "无法按本场粪便管理参数计算的说明", required=True)
    else:
        if row.get("adipic_process") != "环己烷路线，硝酸氧化":
            raise ValueError("请核对实际工艺。国家库候选适用于环己烷路线的硝酸氧化制己二酸。")
        if row.get("generation_monitoring") != "无实时监测条件":
            raise ValueError("有实时监测条件时须按标准监测氧化亚氮生成因子。")
        _text(row.get("monitoring_evidence"), "无法实时监测的说明", required=True)
        subject = "环己烷路线，硝酸氧化"
    selected_id = detail if detail.startswith("ncsc-") else None
    if (detail and selected_id is None
            and unicodedata.normalize("NFKC", detail).casefold() != unicodedata.normalize("NFKC", subject).casefold()):
        raise ValueError("国家库对象与本行申报的实际物料、畜种阶段或工艺不一致。")
    return subject, selected_id


def _needs_process_subject(standard, table, field):
    if (standard, table) in CARBONATE_SPECIES:
        return field == ("co2_fraction" if table in CARBONATE_FRACTION_TABLES else "factor")
    return (
        standard == CHEMICAL and (table, field) in CHEMICAL_PROCESS_ROLES
        or standard == ALUMINIUM and table == ANODE_EFFECT_TABLE and field in ANODE_EFFECT_SPECIES
        or standard == FLUOROCHEMICAL and (table, field) == (FLUORINATED_PRODUCT_TABLE, "emission_pct")
        or standard == LIVESTOCK and field == "factor" and table in (*ENTERIC_TABLES, *MANURE_CH4_TABLES)
        or standard == LIVESTOCK and table in MANURE_N2O_TABLES and field == "direct"
    )


def _grid_loss_region(row):
    province = _text(row.get("province"), "省级电网边界", required=True)
    province = re.sub(r"(回族自治区|维吾尔自治区|壮族自治区|省|市)$", "", province)
    region = GRID_LOSS_REGION_BY_PROVINCE.get(province)
    if region is None:
        raise ValueError("本省级电网尚无同边界的已核验国家库区域值。内蒙古须区分蒙东与蒙西。")
    entered_region = _text(row.get("factor_region"), "所在电网区域")
    if entered_region and entered_region not in {region, f"{region}区域电网", f"{region}电网"}:
        raise ValueError("所填电网区域与省级电网边界不一致。")
    return region


class NationalFactorPositionError(ValueError):
    """Keep the cause of unavailable national selection available to read-only queries."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _national(standard, table, field, unit, row, detail, period, *, as_of):
    region = None
    direction = None
    subject = detail
    expected_unit = unit
    if standard == GRID and (table, field) == ("header", "electricity_factor"):
        subject = GRID_LOSS_SUBJECT
        region = _grid_loss_region(row)
        # The source rate is CO₂ mass per MWh. Equation (3) applies GWP in the calculator.
        expected_unit = "tCO₂/MWh"
    elif unit in ELECTRIC_UNITS:
        subject = {
            RESIDUAL_POWER: RESIDUAL_SUBJECT, NATIONAL_FALLBACK_POWER: NATIONAL_FALLBACK_SUBJECT,
        }.get(row.get(SCOPE_COLUMN[0]), "electricity")
        region = _text(row.get("region") or row.get("factor_region"), "因子适用地域", required=True)
        direction = None if table == "header" else _direction(table, row)
    elif _is_heat_table(table):
        subject = "heat"
        direction = _direction(table, row)
    elif table == ALTERNATIVE_FUEL_HEAT:
        subject = _text(row.get("material_name"), "实际替代燃料或协同处置废弃物名称", required=True)
        if detail and detail != subject:
            raise ValueError("国家库对象与本行申报的替代燃料或废弃物名称不一致。")
    verification_id = detail if subject != detail and detail else None
    if _needs_process_subject(standard, table, field):
        subject, verification_id = _process_factor_subject(standard, table, field, row, detail)
        if table in MANURE_TABLES:
            region = _text(row.get("manure_region"), "养殖地所属地区", required=True)
    if table in DIRECTIONAL_UTILITY_TABLES and direction is None:
        raise ValueError("请先选择电热活动方向。")
    role = f"{table}.{field}"
    try:
        factor = resolve_national_default(
            standard, role, subject, period, region=region, direction=direction,
            verification_id=verification_id, as_of=as_of,
        )
    except NationalFactorAssetError as exc:
        raise NationalFactorPositionError("invalid_asset", exc.user_message) from exc
    if factor is None or factor.unit != expected_unit:
        status = national_default_lifecycle_status(
            standard, role, subject, period, region=region, direction=direction,
            verification_id=verification_id, as_of=as_of,
        )
        if status:
            raise NationalFactorPositionError("retired", national_lifecycle_message(status))
        if unit in ELECTRIC_UNITS and national_latest_unavailable(
            standard, role, subject, period, region=region, direction=direction, as_of=as_of,
        ):
            raise NationalFactorPositionError(
                "pending", "最新同口径官方因子已公布，但核算时点可采用的国家库版本尚未收录，不能回退到旧值。"
            )
        raise NationalFactorPositionError(
            "no_match", "未找到与本版标准、活动、期间、地域、方向及单位相符的已核验国家库条目。"
        )
    if not _blank(row.get(field)) and POLICY.parse(row[field]) != factor.value:
        raise ValueError("已填数值与所选国家库条目不同，请清空旧值，或按该条目修正。")
    row[field] = str(factor.value)
    return {
        "value": str(factor.value), "source": "国家温室气体排放因子数据库",
        "unit": factor.unit,
        "selection_method": "USER_SELECTED_LIBRARY_VALUE",
        "source_id": factor.source_id, "factor_id": factor.factor_id, "version": factor.source_version,
        "factor_year": factor.factor_year, "verification_id": factor.verification_id,
        "asset_version": factor.asset_version, "asset_sha256": factor.asset_sha256,
        "entry_revision": factor.entry_revision, "binding_id": factor.binding_id, "binding_revision": factor.binding_revision,
        "publication_date": factor.published_at.isoformat() if factor.published_at else None,
        "source_edition_year": factor.edition_year,
        "source_available_from": factor.available_from.isoformat() if factor.available_from else None,
        "source_checked_at": factor.checked_at.isoformat() if factor.checked_at else None,
        "selected_as_of": factor.verified_as_of.isoformat() if factor.verified_as_of else None,
        "publication_source_url": factor.publication_source_url,
        "database_release_source_url": factor.database_release_source_url,
        "official_url": factor.source_url, "location": factor.source_location,
        "original_value": str(factor.original_value), "original_unit": factor.original_unit,
        "applicability": factor.applicability, "applicability_evidence": factor.applicability_evidence,
        "factor_evidence": row.get(SUPPLY_PROOF_COLUMN[0]) or row.get(FALLBACK_PROOF_COLUMN[0])
        or row.get("monitoring_evidence") or row.get("enteric_fallback_reason") or row.get("manure_fallback_reason")
        or row.get("pfc_fallback_reason") or row.get("carbonate_basis_evidence") or row.get("fluorinated_process_evidence"),
        "subject": subject, "region": region, "direction": direction,
    }


def _select(standard, table, field, unit, row, basis, period, *, as_of):
    modes = _modes(standard, table, field, unit, row)
    source = _text(basis, "取值依据")
    mode, *details = re.split("[：:]", source, maxsplit=1)
    mode, detail = mode.strip(), details[0].strip() if details else ""
    can_infer_subject = _national_subject_is_implicit(standard, table, field, unit)
    if mode not in modes or (not detail and not (mode == "国家库" and can_infer_subject)):
        hint = BASIS_REQUIRED_HINT if not source else BASIS_FORMAT_HINT
        examples = factor_basis_examples(standard, table, field, unit, row)
        raise ValueError(f"{hint}{BASIS_EXAMPLES_LABEL}：{'／'.join(examples)}。")
    if mode == "国家库":
        return _national(standard, table, field, unit, row, detail, period, as_of=as_of)
    if _blank(row.get(field)):
        raise ValueError("请填写因子数值。如为零，请填 0。")
    if mode == "核算报告":
        parts = [part.strip() for part in re.split("[｜|]", detail)]
        if len(parts) != 3 or not all(parts):
            raise ValueError(f"{BASIS_FORMAT_HINT}请填写“核算报告：{_BASIS_DETAILS['核算报告']}”。")
        report, location, factor_evidence = parts
        return {
            "value": str(POLICY.parse(row[field])), "source": f"核算报告：{report}",
            "location": location, "factor_evidence": factor_evidence, "selection_method": "DERIVED",
        }
    if mode == "计算":
        parts = [part.strip() for part in re.split("[｜|]", detail)]
        if len(parts) != 2 or not all(parts):
            raise ValueError(f"{BASIS_FORMAT_HINT}请填写“计算：{_BASIS_DETAILS['计算']}”。")
        location, factor_evidence = parts
        return {
            "value": str(POLICY.parse(row[field])), "source": "自行计算",
            "location": location, "factor_evidence": factor_evidence, "selection_method": "DERIVED",
        }
    return {
        "value": str(POLICY.parse(row[field])), "source": f"{mode}：{detail}", "location": detail,
        "selection_method": "ENTERPRISE_MEASURED" if mode in {"实测", "检测报告"} else "MANUAL_OVERRIDE",
    }


def _adopt_fluorinated_gwp(table, index, location, row, original):
    try:
        gas = "HFC-23" if table == "hfc23_process" else _fluorinated_product_id(original)
        parameter = FLUORINATED_GWP["parameters"].get(gas)
        if parameter is None:
            raise ValueError("请按本版标准表 C.4 选择实际含氟产品。")
        value = parameter["value"]
        if not _blank(row.get("gwp")) and POLICY.parse(row["gwp"]) != POLICY.parse(value):
            raise ValueError(f"{gas} 的全球变暖潜势按本版标准表 C.4 取 {value}（{parameter['assessment']}）。")
    except ValueError as exc:
        raise ValueError(f"{location}。{exc}") from exc
    row["gwp"] = value
    return {
        "key": "gwp", "label": f"{location} · {gas} 全球变暖潜势", "unit": f"tCO₂e/t{gas}", "value": value,
        "selection_method": "STANDARD_REQUIRED", "source": "GB/T 32151.17—2023 表 C.4",
        "source_id": FLUORINATED_GWP["source_id"], "official_url": FLUORINATED_GWP["official_url"],
        "version": FLUORINATED_GWP["asset_version"], "location": f"表 C.4 · {gas}（{parameter['assessment']}）",
        "role": f"{table}.gwp", "row_number": index, "subject": gas, "assessment": parameter["assessment"],
    }


def resolve_annual_factor_inputs(standard, spec, header, tables, *, as_of):
    """Project source-aware raw cells onto the existing versioned formula input."""
    adopted_header = {field: header[field] for field, _, _ in spec["headers"] if field in header}
    adopted_header.update({key: header[key] for key in ("year", "enterprise_name", "scope_confirmed") if key in header})
    adopted_tables = {}
    evidence = []
    try:
        year = int(str(header.get("year", "")))
        period = AccountingPeriod(PeriodType.ANNUAL, date(year, 1, 1), date(year, 12, 31))
    except ValueError:
        raise ValueError("请填写四位公历核算年度。") from None
    qualified_zero_rows, market_purchase = qualified_zero_inputs(standard, tables)
    validate_power_scope(standard, tables, market_purchase=market_purchase)

    def adopt(table, index, location, fields, original, row):
        if standard == FLUOROCHEMICAL and table in {"hfc23_process", FLUORINATED_PRODUCT_TABLE}:
            evidence.append(_adopt_fluorinated_gwp(table, index, location, row, original))
        for (edition, table_key, field), (fixed, clause) in FIXED_FIELDS.items():
            if (edition, table_key) == (standard, table):
                if not _blank(row.get(field)) and POLICY.parse(row[field]) != fixed:
                    raise ValueError(f"{location}的纯组分分解系数按标准公式取 {fixed}。")
                row[field] = str(fixed)
                _, label, unit = next(item for item in fields if item[0] == field)
                evidence.append({
                    "key": field, "label": f"{location} · {label}", "unit": unit, "value": str(fixed),
                    "selection_method": "STANDARD_REQUIRED", "source": "本版标准纯组分分解公式",
                    "location": clause, "role": f"{table}.{field}", "row_number": index,
                })
        columns = factor_columns(standard, table, fields)
        power_fuel = standard == "gbt_32151_1_2015" and table in ("annual_solid", "annual_gas")
        if power_fuel:
            from .power_fuel_reference import FIELDS, SOURCE, UNLISTED, required_factors, unlisted_source
            fixed_fuel = required_factors(table, row)
        for field, label, unit in columns:
            if power_fuel and row.get("fuel_kind") == UNLISTED and field in FIELDS:
                source_key, source_label, _ = _source_field(field, label)
                try:
                    reference = unlisted_source(field, original.get(source_key))
                except ValueError as exc:
                    raise ValueError(f"{location}的{source_label}。{exc}") from exc
                if _blank(row.get(field)):
                    raise ValueError(f"{location}的{label}缺少采用值。")
                row[source_key] = reference["source"]
                evidence.append({"key": field, "label": f"{location} · {label}", "unit": unit, "value": str(row[field]),
                                 "role": f"{table}.{field}", "row_number": index, **reference})
                continue
            if power_fuel and field in fixed_fuel:
                row[field] = fixed_fuel[field]
                evidence.append({"key": field, "label": f"{location} · {label}", "unit": unit, "value": row[field],
                                 "selection_method": "STANDARD_REQUIRED", "source": SOURCE, "location": row["fuel_kind"],
                                 "role": f"{table}.{field}", "row_number": index})
                continue
            if not _applies(standard, table, field, row):
                continue
            if field == "factor" and (qualified := qualified_zero_rows.get((table, index))):
                scope, proof, clause = qualified
                row[field] = "0"
                if "power_category" in {key for key, _, _ in fields} and not row.get("power_category"):
                    row["power_category"] = (DIRECT_NONFOSSIL_POWER if scope != MARKET_POWER else
                                             "符合条件的市场化非化石购电" if standard == "gbt_32151_51_2025"
                                             else "已执行结算的市场化非化石电")
                evidence.append({
                    "key": field, "label": f"{location} · {label}", "unit": unit, "value": "0",
                    "selection_method": "STANDARD_REQUIRED", "source": scope, "location": clause,
                    "factor_evidence": proof, "role": f"{table}.{field}", "row_number": index,
                })
                continue
            basis = original.get(_source_field(field, label)[0])
            if standard == GRID and table == "header" and not basis:
                basis = original.get("factor_source")
            elif not basis and (len(columns) == 1 or table in REPORT_TOTAL_TABLES):
                basis = original.get("source_note")
            selector_row = row | {"factor_region": original.get("factor_region"),
                                  SCOPE_COLUMN[0]: original.get(SCOPE_COLUMN[0]),
                                  SUPPLY_PROOF_COLUMN[0]: original.get(SUPPLY_PROOF_COLUMN[0]),
                                  FALLBACK_PROOF_COLUMN[0]: original.get(FALLBACK_PROOF_COLUMN[0])}
            selector_row.update({key: original.get(key) for key, _, _ in _selection_columns(standard, table)})
            try:
                snapshot = _select(standard, table, field, unit, selector_row, basis, period, as_of=as_of)
            except ValueError as exc:
                message = str(exc)
                if message.startswith(BASIS_REQUIRED_HINT):
                    source_label = _source_field(field, label)[1]
                    help_text = message.removeprefix(BASIS_REQUIRED_HINT)
                    raise ValueError(f"{location}未填写“{source_label}”。{help_text}") from exc
                if message.startswith(BASIS_FORMAT_HINT):
                    source_label = _source_field(field, label)[1]
                    help_text = message.removeprefix(BASIS_FORMAT_HINT)
                    raise ValueError(f"{location}的{source_label}格式有误。{help_text}") from exc
                raise ValueError(f"{location}的{label}。{message}") from exc
            row[field] = selector_row[field]
            if standard == GRID and table == "header":
                row["factor_source"] = snapshot["source"]
            evidence.append({
                "key": field, "label": f"{location} · {label}", "unit": unit,
                "role": f"{table}.{field}", "row_number": index, **snapshot,
            })

    adopt("header", None, "企业信息", spec["headers"], header, adopted_header)
    for table, rows in tables.items():
        label, fields = spec["tables"][table]
        adopted_tables[table] = []
        for index, original in enumerate(rows, 1):
            row = {field: original[field] for field, _, _ in fields if field in original}
            if all(_blank(value) for value in original.values()):
                adopted_tables[table].append(row)
                continue
            adopt(table, index, f"{label}第 {index} 行", fields, original, row)
            adopted_tables[table].append(row)
    return adopted_header, adopted_tables, evidence


def preview_factor_position(standard, spec, table, field, unit, context, basis, period, *, as_of):
    """Apply formal take-up rules to one entered position without preparing a calculation."""
    row = dict(context)
    fields = spec["headers"] if table == "header" else spec["tables"][table][1]
    if (field, unit) not in {(key, column_unit) for key, _, column_unit in factor_columns(standard, table, fields)}:
        return None
    if standard == "gbt_32151_1_2015" and table in ("annual_solid", "annual_gas"):
        from .power_fuel_reference import FIELDS, SOURCE, UNLISTED, required_factors, unlisted_source
        fixed = required_factors(table, row)
        if row.get("fuel_kind") == UNLISTED and field in FIELDS:
            return {"value": str(POLICY.parse(row.get(field))), **unlisted_source(field, basis)}
        if field in fixed:
            return {"value": fixed[field], "source": SOURCE, "location": row["fuel_kind"]}
    if not _applies(standard, table, field, row):
        return None
    if table != "header" and unit in ELECTRIC_UNITS:
        if basis:
            row[field + FACTOR_BASIS_SUFFIX] = basis
        zero_rows, market_purchase = qualified_zero_inputs(standard, {table: (row,)})
        validate_power_scope(
            standard, {table: (row,)}, market_purchase=market_purchase or row.get("has_market_purchase") == "是",
        )
        if field == "factor" and (qualified := zero_rows.get((table, 1))):
            scope, proof, clause = qualified
            return {"value": "0", "source": scope, "location": clause, "factor_evidence": proof}
    return _select(standard, table, field, unit, row, basis, period, as_of=as_of)
