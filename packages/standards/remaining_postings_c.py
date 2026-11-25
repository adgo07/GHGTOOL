"""Post terminal emission rows to GB/T 32151 enterprise totals.

All deductions are recorded as positive magnitudes. Only an enterprise total
applies their sign. Component subtotals and overlapping process boundaries
do not post in parallel with their underlying rows.
"""
_FUEL = {"fuel_heat": "fuel"}
_PURCHASES = {"power_in": "power_in", "heat_in": "heat_in"}
_TRANSFERS = {**_PURCHASES, "power_out": "power_out", "heat_out": "heat_out"}
_METALS = {
    **_FUEL, **_TRANSFERS, "carbonate": "process",
    "material_mass": "process", "material_gas": "process",
}

POSTINGS = {
    "gbt_32151_42_2024": {**_METALS},
    "gbt_32151_43_2024": {**_METALS},
    "gbt_32151_44_2024": {**_METALS, "slag_carbon": "slag"},
    "gbt_32151_45_2024": {**_FUEL, **_TRANSFERS, "ore": "process", "carbonate": "process"},
    "gbt_32151_46_2024": {**_FUEL, **_PURCHASES, "heat_out": "heat_out", "pyrolysis": "process", "carbonate": "process"},
    "gbt_32151_47_2024": {**_FUEL, **_TRANSFERS, "carbonate_molar": "process"},
    "gbt_32151_48_2026": {
        **_FUEL, **_TRANSFERS, "flare_total": "flare", "recovery": "recovery",
        "pipe_length": "process", "pipe_count": "process", "regulator": "process",
        "pipe_vent": "process", "regulator_vent": "process", "event_vent": "process",
        "cng": "process", "lng": "process",
    },
    "gbt_32151_49_2026": {**_FUEL, **_TRANSFERS, "landfill_methane": "landfill"},
    "gbt_32151_50_2025": {**_FUEL, **_TRANSFERS, "refrigerant": "refrigerant"},
    "gbt_32151_51_2025": {**_FUEL, **_PURCHASES},
    "gbt_32151_52_2025": {**_FUEL, **_PURCHASES, "kiln_carbonate": "process"},
    # Waste quantity is already net of the carbon leaving in sludge.
    "gbt_32151_54_2025": {**_PURCHASES, "mass_fuel": "fuel", "gas_fuel": "fuel", "carbon_feed": "process", "waste_net": "waste"},
}
