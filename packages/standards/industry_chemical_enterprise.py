"""GB/T 32151.10—2023 chemical enterprise; nitric-acid production is gated."""
from .industry_energy_annual import (
    SECTOR_CHECK, UNIT, annual_calculation, choice, formula_table, material_tables, methods, prepare_form, shared_tables,
)

STANDARD_ID = "gbt_32151_10_2023"
ALGORITHM_VERSION = "CHEMICAL-2023-2"
_RULES = methods(STANDARD_ID)
_RECOVERY = ("recovered_co2_gas", "recovered_co2_liquid")
_ENTERPRISE_TOTAL_LABELS = {"企业", "企业合计"}
FORM_SPEC = {
    "title": "化工生产企业年度碳排放核算",
    "headers": (SECTOR_CHECK, ("nitric_activity", "本年是否生产硝酸（是、否）", ""),),
    "field_choices": {
        "carbonate_species": ("CaCO3", "MgCO3", "Na2CO3", "NaHCO3", "FeCO3", "MnCO3",
                              "BaCO3", "Li2CO3", "K2CO3", "SrCO3", "CaMg(CO3)2"),
        "adipic_process": ("环己烷路线，硝酸氧化", "其他工艺"),
        "generation_monitoring": ("具备实时监测条件", "无实时监测条件"),
    },
    "legacy_optional_table_columns": {
        "carbonate": ("carbonate_species",),
        "adipic_n2o": ("adipic_process", "generation_monitoring", "monitoring_evidence"),
    },
    "tables": {
        **shared_tables(_RULES), **material_tables(),
        "carbonate": formula_table(_RULES["carbonate"], extra=(
            ("carbonate_species", "采用国家库时的实际碳酸盐组分", ""),
        )),
        "adipic_n2o": formula_table(_RULES["adipic_n2o"], extra=(
            ("adipic_process", "采用国家库时的己二酸工艺", ""),
            ("generation_monitoring", "氧化亚氮生成因子实时监测条件", ""),
            ("monitoring_evidence", "监测条件说明", ""),
        )),
        **{key:formula_table(_RULES[key],extra=(("use","回收用途（外供、现场自用）",""),)) for key in _RECOVERY},
    },
}


# Equation (1) sums the emissions of the constituent accounting units.
# Non-emitting component rows take their unit from the linked gas stream.
for _key, (_label, _cols) in tuple(FORM_SPEC["tables"].items()):
    if UNIT not in _cols and _key != "fuel_gas_components":
        FORM_SPEC["tables"][_key] = (_label, (*_cols[:-1], UNIT, _cols[-1]))


def prepare_enterprise(header, tables):
    return prepare_form(STANDARD_ID, FORM_SPEC, header, tables)


def _belongs_to_unit_total(key, row):
    if key == "green_power":
        return False
    if key in _RECOVERY:
        return row.get("use") != "现场自用"
    if key in ("feed_solid", "feed_gas"):
        return row.get("direction") != "单元内自用"
    return True


def _check_activity_units(tables):
    rows = [(label, index, row.get("unit_id"))
            for key, (label, columns) in FORM_SPEC["tables"].items() if UNIT in columns
            for index, row in enumerate(tables[key], 1) if _belongs_to_unit_total(key, row)]
    if not any(unit and unit not in _ENTERPRISE_TOTAL_LABELS for _, _, unit in rows):
        return
    for label, index, unit in rows:
        if unit is None or unit in _ENTERPRISE_TOTAL_LABELS:
            raise ValueError(f"{label}第 {index} 行：分单元填报时，请填写具体核算单元。"
                             "企业合计应单独填报，公共设施专属用量请填写设施对应的核算单元。")


def _sources(book):
    _check_activity_units(book.payload["tables"])
    if choice(book.payload["header"], "nitric_activity", "是否生产硝酸", ("是", "否")) == "是":
        raise ValueError("硝酸生产式（10）的设备使用率口径待确定，当前不能形成含硝酸生产的企业总量。")
    book.materials()
    book.simple("carbonate", "使用碳酸盐的过程排放", named=True)
    if book.payload["tables"]["adipic_n2o"]:
        book.use_standard_gwp()
    for activity,row in book.entries("adipic_n2o",named=True):
        n2o = book.evaluate("adipic_n2o", row, activity, row.get("source_note", ""))
        book.contribute("己二酸氧化亚氮当量", book.evaluate("n2o_equivalent", {"mass":n2o,"gwp":book.gwp}, activity),gas="N2O")
    for key in _RECOVERY:
        for activity,row in book.entries(key,named=True):
            use = choice(row,"use","回收用途",("外供","现场自用"))
            amount = book.evaluate(key,row,activity,row.get("source_note",""))
            book.traces[-1]["use"] = use
            if use == "外供":
                book.contribute("二氧化碳回收外供扣减", -amount)


def calculate_chemical_enterprise(payload):
    return annual_calculation(payload, STANDARD_ID, FORM_SPEC, ALGORITHM_VERSION, _sources)
