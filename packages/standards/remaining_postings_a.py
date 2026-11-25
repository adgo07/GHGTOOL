"""Post individual emission amounts to each enterprise total's own fields.

Sold power, sold heat and carbonation are positive deduction amounts.  The
enterprise formula applies the signs.  Helpers returning heat, inventories,
fuel carbon, intensity or subtotals do not post to the enterprise ledger.
"""

_FUEL = {"fuel_mass": "fuel", "fuel_gas": "fuel"}
_MEASURED_FUEL = {**_FUEL, "fuel_mass_carbon": "fuel", "fuel_gas_carbon": "fuel"}
_PURCHASES = {"bought_power": "bought_power", "bought_heat": "bought_heat"}
_ENERGY_FLOWS = {**_PURCHASES, "sold_power": "sold_power", "sold_heat": "sold_heat"}

POSTINGS = {
    "gbt_32151_3_2015": {
        **_FUEL, "own_ferrosilicon": "feedstock", "dolomite": "process", **_ENERGY_FLOWS,
    },
    "gbt_32151_6_2015": {
        **_FUEL, "blended_flight": "fuel", "blended_flight_gas": "fuel", **_ENERGY_FLOWS,
    },
    "gbt_32151_9_2023": {**_FUEL, "ceramic_carbonates": "process", **_ENERGY_FLOWS},
    "gbt_32151_12_2018": {**_FUEL, "carbonate": "process", "wastewater": "wastewater", **_ENERGY_FLOWS},
    "gbt_32151_14_2023": {
        **_FUEL, "reductant_solid_liquid": "feedstock", "reductant_gas": "feedstock",
        "oxalic_adopted": "process", "oxalic_purity": "process", "carbonate": "process", **_ENERGY_FLOWS,
    },
    "gbt_32151_17_2023": {
        **_MEASURED_FUEL, "hfc23_remaining": "process", "f_product": "process", **_ENERGY_FLOWS,
    },
    "gbt_32151_18_2024": {**_FUEL, **_PURCHASES},
    # 式（1）采用主、辅、附三类系统已核算量。单条活动的种类不能确定其所属系统。
    "gbt_32151_19_2024": {},
    "gbt_32151_20_2024": {**_FUEL, "wastewater": "wastewater", **_PURCHASES},
    "gbt_32151_24_2024": {
        **_FUEL, "process_gas": "process", "process_byproduct": "process", **_ENERGY_FLOWS,
    },
    "gbt_32151_28_2024": {
        **_MEASURED_FUEL, "carbonate_decomposition": "carbonate", "carbonation": "absorbed", **_ENERGY_FLOWS,
    },
}
