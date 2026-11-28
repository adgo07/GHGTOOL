"""Post individual emission amounts to each enterprise total's own fields.

Sold power, sold heat and carbonation are positive deduction amounts.  The
enterprise formula applies the signs.  Helpers returning heat, inventories,
fuel carbon, intensity or subtotals do not post to the enterprise ledger.
"""

from .industry_remaining_a import HEAT_TREATMENT_POSTINGS

_FUEL_TYPES = {"fuel_mass": "fuel", "fuel_gas": "fuel"}
_FUEL = {**_FUEL_TYPES, "fuel_from_energy": "fuel"}
_MEASURED_FUEL = {**_FUEL_TYPES, "fuel_mass_carbon": "fuel", "fuel_gas_carbon": "fuel"}
_PURCHASES = {"bought_power": "bought_power", "bought_heat": "bought_heat"}
_ENERGY_FLOWS = {**_PURCHASES, "sold_power": "sold_power", "sold_heat": "sold_heat"}

POSTINGS = {
    "gbt_32151_3_2015": {
        **_FUEL, "own_ferrosilicon": "feedstock", "dolomite": "process",
        "dolomite_adopted": "process", **_ENERGY_FLOWS,
    },
    "gbt_32151_6_2015": {
        **_FUEL, "blended_flight": "fuel", "blended_flight_gas": "fuel", **_ENERGY_FLOWS,
    },
    "gbt_32151_9_2023": {**_FUEL, "ceramic_carbonates": "process", **_ENERGY_FLOWS},
    "gbt_32151_12_2018": {
        **_FUEL, "carbonate": "process", "carbonate_adopted": "process",
        "wastewater": "wastewater", "wastewater_removed_cod": "wastewater", **_ENERGY_FLOWS,
    },
    "gbt_32151_14_2023": {
        **_FUEL, "reductant_solid_liquid": "feedstock", "reductant_gas": "feedstock",
        "oxalic_adopted": "process", "oxalic_purity": "process", "carbonate": "process", **_ENERGY_FLOWS,
    },
    "gbt_32151_17_2023": {
        **_MEASURED_FUEL, "hfc23_process": "process", "f_product": "process",
        "carbonate_process_co2e": "process", **_ENERGY_FLOWS,
    },
    "gbt_32151_18_2024": {**_FUEL, **_PURCHASES},
    # 每一末级活动带唯一系统身份；通用单项试算和三类系统小计不自动入账。
    "gbt_32151_19_2024": HEAT_TREATMENT_POSTINGS,
    "gbt_32151_20_2024": {
        **_FUEL, "wastewater": "wastewater", "wastewater_removed_cod": "wastewater", **_PURCHASES,
    },
    "gbt_32151_24_2024": {
        **_FUEL, "process_gas": "process", "process_byproduct": "process", **_ENERGY_FLOWS,
    },
    "gbt_32151_28_2024": {
        **_MEASURED_FUEL, "carbonate_decomposition": "carbonate", "carbonation": "absorbed", **_ENERGY_FLOWS,
    },
}

# Adopted characterization values fixed by the cited industry edition. The
# source model stores input activity and factors separately from these values.
_CH4_TEXTILE = (("methane_gwp", "甲烷全球变暖潜势", "21", "tCO₂e/tCH₄", "5.2.4.1 式（7）"),)
_CH4_FURNITURE = (("methane_gwp", "甲烷全球变暖潜势", "21", "tCO₂e/tCH₄", "6.2.3.1 式（5）"),)
_CO2_FLUORO = (("co2_gwp", "二氧化碳当量折算", "1", "tCO₂e/tCO₂", "6.2.3.1 式（5）"),)
FIXED_PARAMETERS = {
    ("gbt_32151_12_2018", "wastewater"): _CH4_TEXTILE,
    ("gbt_32151_12_2018", "wastewater_removed_cod"): _CH4_TEXTILE,
    ("gbt_32151_20_2024", "wastewater"): _CH4_FURNITURE,
    ("gbt_32151_20_2024", "wastewater_removed_cod"): _CH4_FURNITURE,
    ("gbt_32151_17_2023", "carbonate_process_co2e"): _CO2_FLUORO,
    ("gbt_32151_17_2023", "hfc23_process"): _CO2_FLUORO,
}
