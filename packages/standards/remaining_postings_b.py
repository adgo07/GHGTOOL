"""Terminal emission quantities for enterprise reporting, Parts 29–33 and 35–40.

Purchases, exports, incorporated CO₂ and recovered CO₂ are all positive
quantities here. Each standard's subtotal alone applies deduction signs.
"""

_FUEL = {"fuel_mass": "fuel", "fuel_gas": "fuel"}
_MEASURED_FUEL = {**_FUEL, "burn_mass": "fuel", "burn_gas": "fuel"}
_PURCHASES = {"power_in": "power_in", "heat_in": "heat_in"}
_ENERGY = {**_PURCHASES, "power_out": "power_out", "heat_out": "heat_out"}

POSTINGS = {
    "gbt_32151_29_2024": {
        **_FUEL, "equipment_leak": "process", "welding_co2": "process", **_ENERGY,
    },
    "gbt_32151_30_2024": {**_FUEL, "ship_fuel": "fuel", **_ENERGY},
    "gbt_32151_31_2024": {**_FUEL, "wastewater": "process", **_ENERGY},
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
    "gbt_32151_39_2025": {**_FUEL, **_PURCHASES},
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
