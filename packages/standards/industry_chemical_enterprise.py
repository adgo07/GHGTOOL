"""GB/T 32151.10—2023 chemical enterprise; nitric-acid production is gated."""
from .industry_energy_annual import (
    SECTOR_CHECK, UNIT, annual_calculation, choice, formula_table, material_tables, methods, prepare_form, shared_tables,
)

STANDARD_ID = "gbt_32151_10_2023"
ALGORITHM_VERSION = "CHEMICAL-2023-1"
_RULES = methods(STANDARD_ID)
_RECOVERY = ("recovered_co2_gas", "recovered_co2_liquid")
FORM_SPEC = {
    "title": "化工生产企业年度碳排放核算",
    "headers": (SECTOR_CHECK, ("nitric_activity", "本年是否生产硝酸（是、否）", ""),),
    "tables": {
        **shared_tables(_RULES), **material_tables(),
        "carbonate": formula_table(_RULES["carbonate"]),
        "adipic_n2o": formula_table(_RULES["adipic_n2o"]),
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


def _sources(book):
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
