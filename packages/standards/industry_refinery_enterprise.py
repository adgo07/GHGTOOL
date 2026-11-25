"""GB/T 32151.15—2023 refinery enterprise emissions, equations (1)–(26)."""
from .industry_energy_annual import (
    SECTOR_CHECK, annual_calculation, formula_table, material_tables, methods, prepare_form, shared_tables,
)

STANDARD_ID = "gbt_32151_15_2023"
ALGORITHM_VERSION = "REFINERY-2023-1"
_RULES = methods(STANDARD_ID)
_PROCESS = (
    "continuous_coke", "batch_catalyst", "hydrogen_offgas", "ethylene_decoke",
    "petcoke_calcine", "oxidized_asphalt", "ethylene_oxide", "desulfurization",
)
_RECOVERY = ("recovered_co2_gas", "recovered_co2_liquid")
FORM_SPEC = {
    "title": "石油化工企业年度碳排放核算",
    "headers": (SECTOR_CHECK,),
    "tables": {
        **shared_tables(_RULES),
        "normal_flare": formula_table(_RULES["normal_flare_co2"]),
        "abnormal_flare": formula_table(_RULES["abnormal_flare_co2"]),
        **{key:formula_table(_RULES[key]) for key in (*_PROCESS,*_RECOVERY)},
        **material_tables(),
    },
}


def prepare_enterprise(header, tables):
    return prepare_form(STANDARD_ID, FORM_SPEC, header, tables)


def _sources(book):
    for table in ("normal_flare", "abnormal_flare"):
        for activity, row in book.entries(table, named=True):
            amount = book.evaluate(table + "_co2", row, activity, row.get("source_note", ""))
            book.contribute("火炬排放", amount)
    for key in _PROCESS:
        book.simple(key, "装置过程排放", named=True)
    book.materials()
    for key in _RECOVERY:
        book.simple(key, "二氧化碳回收利用扣减", sign=-1, named=True)


def calculate_refinery_enterprise(payload):
    return annual_calculation(payload, STANDARD_ID, FORM_SPEC, ALGORITHM_VERSION, _sources)
