"""Terminal emission quantities for enterprise reporting, Parts 29–33 and 35–40.

Purchases, exports, incorporated CO₂ and recovered CO₂ are all positive
quantities here. Each standard's subtotal alone applies deduction signs.
"""

from .building_gypsum import BUILDING_GYPSUM_ID, POSTINGS as GYPSUM_POSTINGS


_FUEL = {"fuel_mass": "fuel", "fuel_gas": "fuel"}
_MEASURED_FUEL = {**_FUEL, "burn_mass": "fuel", "burn_gas": "fuel"}
_PURCHASES = {"power_in": "power_in", "heat_in": "heat_in"}
_ENERGY = {**_PURCHASES, "power_out": "power_out", "heat_out": "heat_out"}

POSTINGS = {
    "gbt_32151_29_2024": {
        **_FUEL, "equipment_leak": "process", "welding_co2": "process", **_ENERGY,
    },
    "gbt_32151_30_2024": {**_FUEL, "ship_fuel": "fuel", **_ENERGY},
    "gbt_32151_31_2024": {**_FUEL, "wastewater": "process", "wastewater_cod": "process", **_ENERGY},
    "gbt_32151_32_2024": {
        **_MEASURED_FUEL,
        "feed_balance": "process", "fluorinated": "process", "wastewater": "process",
        "waste_gas": "process", "waste_solid": "process", "fugitive": "process",
        **_ENERGY, "co2_gas": "co2", "co2_liquid": "co2",
    },
    "gbt_32151_33_2025": {
        **_MEASURED_FUEL,
        "feed_balance": "process", "carbonate": "process", "reductant": "process",
        "wastewater": "waste", "waste_gas": "waste", "nitrous_oxide": "waste",
        "waste_solid": "waste", **_ENERGY, "co2_gas": "co2", "co2_liquid": "co2",
    },
    "gbt_32151_35_2025": {**_FUEL, "carbonate": "process", **_ENERGY},
    "gbt_32151_36_2024": {
        **_FUEL, "carbonate": "process", "carbon_oxidation": "process",
        "direct_co2": "process", **_ENERGY,
    },
    "gbt_32151_37_2024": {**_FUEL, "brick_carbonate": "process", "gangue": "gangue", **_ENERGY},
    "gbt_32151_38_2024": {**_FUEL, **_ENERGY},
    BUILDING_GYPSUM_ID: GYPSUM_POSTINGS,
    "gbt_32151_40_2025": {**_FUEL, **_ENERGY},
}


# These named methods produce mass of pure CO₂, while equation (1) assigns
# their destination to CO₂ equivalents. Only this gas is characterized by
# GWP=1. Already characterized fugitive CH₄ / N₂O / refrigerant results
# are expressly outside this binding.
CO2_GWP1_POSTINGS = {
    "gbt_32151_29_2024": frozenset({"welding_co2"}),
    "gbt_32151_31_2024": frozenset({*_FUEL, *_ENERGY}),
    "gbt_32151_32_2024": frozenset({
        *_MEASURED_FUEL, *_ENERGY, "feed_balance", "waste_gas", "waste_solid", "co2_gas", "co2_liquid",
    }),
    "gbt_32151_33_2025": frozenset({
        *_MEASURED_FUEL, *_ENERGY, "feed_balance", "carbonate", "reductant", "waste_gas",
        "waste_solid", "co2_gas", "co2_liquid",
    }),
}


# Values are already required by the cited equation and never selected by the
# program from the national emission-factor library. Store the exact adopted
# value when the corresponding terminal row is used to create a record.
FIXED_PARAMETERS = {
    ("gbt_32151_31_2024", "wastewater"): (
        ("gwp_ch4", "废水甲烷全球变暖潜势", "21", "tCO₂e/tCH₄", "6.2.3.1 式（5），PDF 第14页"),
    ),
    ("gbt_32151_32_2024", "wastewater"): (
        ("gwp_ch4", "废水甲烷全球变暖潜势", "21", "tCO₂e/tCH₄", "6.2.3.3.1.1 式（10），PDF 第20页"),
    ),
    ("gbt_32151_33_2025", "wastewater"): (
        ("gwp_ch4", "废水甲烷全球变暖潜势", "27.9", "tCO₂e/tCH₄", "6.2.4.2.1 式（10），PDF 第20～21页"),
    ),
    ("gbt_32151_33_2025", "nitrous_oxide"): (
        ("gwp_n2o", "氧化亚氮全球变暖潜势", "273", "tCO₂e/tN₂O", "6.2.4.3.1 式（14），PDF 第21～22页"),
    ),
    ("gbt_32151_32_2024", "co2_gas"): (
        ("density_co2", "标准状况二氧化碳密度", "19.77", "tCO₂/万Nm³", "6.2.5.1 式（21），PDF 第24页"),
    ),
    ("gbt_32151_33_2025", "co2_gas"): (
        ("density_co2", "标准状况二氧化碳密度", "19.77", "tCO₂/万Nm³", "6.2.5.1 式（16），PDF 第23页"),
    ),
}

FIXED_PARAMETERS["gbt_32151_31_2024", "wastewater_cod"] = FIXED_PARAMETERS["gbt_32151_31_2024", "wastewater"]
