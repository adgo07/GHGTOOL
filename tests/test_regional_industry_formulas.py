"""Golden values for regional changes, specified before their formula implementations.

All input factors are illustrative. These vectors check calculation contracts, not
the authenticity or applicability of a particular enterprise's factors.
"""
import unittest
from decimal import Decimal, localcontext

from packages.standards.industry_regional import FORMULAS


# Each row specifies field keys as well as units through the named operation.
# Expected values are independent literal results, never products of the implementation.
COMMON = {
    "fuel_energy": ({"energy": "12.5", "factor": "0.08"}, "1"),
    "solid_liquid_fuel_energy": ({"mass": "2.5", "lhv": "12"}, "30"),
    "gaseous_fuel_energy": ({"volume": "1.2", "lhv": "285"}, "342"),
    "fuel_carbon_factor": ({"carbon": "0.03", "oxidation": "75"}, "0.0825"),
    "purchased_power": ({"energy": "3", "factor": "0.42"}, "1.26"),
    "exported_power": ({"energy": "2", "factor": "0.37"}, "0.74"),
    "purchased_heat": ({"energy": "8", "factor": "0.075"}, "0.6"),
    "exported_heat": ({"energy": "5", "factor": "0.06"}, "0.3"),
}
SECTOR = {
    21: {
        "casting_raw": ({"mass": "6", "factor": "0.24"}, "1.44"),
        "casting_auxiliary": ({"mass": "9", "factor": "0.25"}, "2.25"),
        "casting_auxiliary_use": ({"purchased": "16", "opening": "3.5", "closing": "5", "other": "2", "sold": "3.5"}, "9"),
        "casting_output": ({"sold": "18", "opening": "3", "closing": "6"}, "21"),
        "casting_retained": ({"production": "21", "factor": "0.05"}, "1.05"),
        "casting_product_factor": ({"carbon_pct": "3"}, "0.11"),
    },
    22: {
        "short_stock": ({"animals": "730", "days": "90"}, "180"),
        "enteric": ({"stock": "180", "factor": "3", "gwp": "28"}, "15.12"),
        "manure_ch4": ({"stock": "180", "factor": "2", "gwp": "28"}, "10.08"),
        "manure_n2o": ({"stock": "180", "direct": "0.18", "indirect": "0.02", "gwp": "280"}, "10.08"),
        "feed_energy": ({"dry_matter": "10"}, "184.5"),
        "enteric_factor": ({"gross_energy": "55.65", "methane_pct": "5"}, "18.25"),
        "manure_ch4_route": ({"vs": "2", "capacity": "0.6", "conversion": "25", "share": "40"}, "29.346"),
        "manure_n2o_direct_route": ({"nitrogen": "14", "share": "25", "factor": "0.04"}, "0.22"),
        "manure_n2o_indirect_route": ({"nitrogen": "14", "share": "50", "volatilized": "20", "gas_factor": "0.02", "leached": "10", "leach_factor": "0.03"}, "0.077"),
        "biogas_self": ({"volume": "2", "methane_pct": "50", "gwp": "28"}, "18.76"),
        "biogas_supplied": ({"volume": "3", "methane_pct": "40", "gwp": "30"}, "24.12"),
    },
    23: {
        "rice_ch4": ({"area": "24", "factor": "50", "gwp": "30"}, "36"),
        "mineral_n": ({"mass": "80", "nitrogen_pct": "35"}, "28"),
        "organic_n": ({"mass": "120", "nitrogen_pct": "2"}, "2.4"),
        "residue_n": ({"yield_t": "120", "harvest_index": "40", "nitrogen_pct": "2", "return_pct": "40", "root_shoot": "0.1"}, "1.8"),
        "field_n2o_direct": ({"nitrogen": "28", "factor": "0.02"}, "0.88"),
        "field_n2o_volatilization": ({"nitrogen": "28", "loss": "25", "factor": "0.02"}, "0.22"),
        "field_n2o_leaching": ({"nitrogen": "28", "loss": "10", "factor": "0.03"}, "0.132"),
        "field_n2o_equivalent": ({"direct": "0.88", "volatilization": "0.22", "leaching": "0.132", "gwp": "280"}, "344.96"),
    },
    25: {
        "carbonates": ({"mass": "2.5", "purity": "80", "factor": "0.4"}, "0.8"),
        "industrial_co2_loss": ({"consumed": "12", "loss": "2.5"}, "0.3"),
        "cod_removed": ({"volume": "400", "inlet": "1.1", "outlet": "0.35"}, "300"),
        "wastewater_factor": ({"capacity": "0.4", "correction": "0.5"}, "0.2"),
        "wastewater_ch4": ({"cod": "300", "sludge": "50", "factor": "0.2", "recovered": "10", "gwp": "30"}, "1.2"),
    },
    27: {
        "fuel_stocks": ({"purchased": "10", "opening": "7", "closing": "4", "sold": "2"}, "11"),
        "gas_stocks": ({"purchased": "5", "opening": "1", "closing": "2", "sold": "0.5"}, "3.5"),
        "passenger_turnover_liquid": ({"turnover": "75", "intensity": "6"}, "0.45"),
        "freight_turnover_liquid": ({"turnover": "35", "intensity": "2"}, "0.07"),
        "passenger_turnover_gas": ({"turnover": "75", "intensity": "6"}, "0.045"),
        "freight_turnover_gas": ({"turnover": "35", "intensity": "2"}, "0.007"),
        "fleet_distance_liquid": ({"distance": "10000", "intensity": "8", "density": "0.8"}, "0.64"),
        "fleet_distance_gas": ({"distance": "10000", "intensity": "8"}, "0.08"),
        "road_urea": ({"additive_kg": "1200", "purity": "25"}, "0.22"),
    },
}


# Approximate IF97 steam references (enthalpy rounded to 0.1 kJ/kg)
# are checked separately with an explicit uncertainty from the reference table.
THERMAL = {
    "hot_water": ({"quantity": "10", "temperature": "70"}, "2.0934"),
    "steam_known": ({"quantity": "4", "enthalpy": "2583.74"}, "10"),
    "steam_saturated": ({"quantity": "1", "pressure": "1"}, "2.6934"),
    "steam_superheated": ({"quantity": "1", "pressure": "1", "temperature": "210"}, "2.7685"),
}
for part in (25, 27):
    SECTOR[part].update(THERMAL)


def formula_by_key(part):
    return {row.key: row for row in FORMULAS[f"gbt_32151_{part}_2024"]}


class RegionalFormulaTests(unittest.TestCase):
    def test_every_registered_operation_has_an_independent_vector(self):
        for part, special in SECTOR.items():
            operations = formula_by_key(part)
            inputs = COMMON | special
            self.assertEqual(set(operations), set(inputs))
            for key, (values, expected) in inputs.items():
                with self.subTest(part=part, operation=key):
                    with localcontext() as ambient:
                        ambient.prec = 2
                        actual = operations[key].calculate(values)
                    if key in {"steam_saturated", "steam_superheated"}:
                        self.assertLessEqual(abs(actual - Decimal(expected)), Decimal("0.0001"))
                    else:
                        self.assertEqual(actual, Decimal(expected))

    def test_all_required_quantities_reject_omission_and_nonfinite_values(self):
        for part, special in SECTOR.items():
            for key, (values, _) in (COMMON | special).items():
                operation = formula_by_key(part)[key]
                for field in values:
                    with self.subTest(part=part, operation=key, field=field):
                        bad = values.copy()
                        del bad[field]
                        with self.assertRaises(ValueError):
                            operation.calculate(bad)
                        with self.assertRaises(ValueError):
                            operation.calculate(values | {field: "NaN"})

    def test_percent_bounds_and_physical_reconciliation(self):
        failures = (
            (21, "casting_auxiliary_use", {"closing": "99"}),
            (21, "casting_output", {"opening": "99"}),
            (21, "casting_product_factor", {"carbon_pct": "100.001"}),
            (22, "short_stock", {"days": "365"}),
            (22, "manure_ch4_route", {"share": "100.1"}),
            (22, "enteric", {"gwp": "0"}),
            (23, "residue_n", {"harvest_index": "0"}),
            (23, "residue_n", {"return_pct": "101"}),
            (23, "field_n2o_leaching", {"loss": "-0.1"}),
            (25, "carbonates", {"purity": "101"}),
            (25, "cod_removed", {"outlet": "2"}),
            (25, "wastewater_factor", {"correction": "1.01"}),
            (25, "wastewater_ch4", {"sludge": "301"}),
            (25, "wastewater_ch4", {"recovered": "51"}),
            (27, "fuel_stocks", {"sold": "14"}),
            (27, "fleet_distance_liquid", {"density": "0"}),
            (27, "road_urea", {"purity": "100.001"}),
        )
        for part, key, override in failures:
            with self.subTest(part=part, operation=key, override=override):
                with self.assertRaises(ValueError):
                    formula_by_key(part)[key].calculate(SECTOR[part][key][0] | override)

    def test_zeroes_are_real_observations(self):
        examples = [
            (21, "casting_auxiliary_use", {"sold": "12.5"}),
            (22, "biogas_supplied", {"methane_pct": "0"}),
            (23, "residue_n", {"return_pct": "0", "root_shoot": "0"}),
            (25, "wastewater_ch4", {"recovered": "50"}),
            (27, "road_urea", {"additive_kg": "0"}),
        ]
        for part, key, override in examples:
            with self.subTest(part=part, operation=key):
                result = formula_by_key(part)[key].calculate(SECTOR[part][key][0] | override)
                self.assertEqual(result, Decimal("0"))

    def test_roots_remain_even_when_aboveground_straw_is_removed(self):
        actual = formula_by_key(23)["residue_n"].calculate(SECTOR[23]["residue_n"][0] | {"return_pct": "0"})
        self.assertEqual(actual, Decimal("0.36"))

    def test_purchased_and_sold_factors_are_independently_applicable(self):
        for part in SECTOR:
            ops = formula_by_key(part)
            add = (ops[k].calculate(COMMON[k][0]) for k in ("purchased_power", "purchased_heat"))
            deduct = (ops[k].calculate(COMMON[k][0]) for k in ("exported_power", "exported_heat"))
            self.assertEqual(sum(add) - sum(deduct), Decimal("0.82"))

    def test_food_process_and_wastewater_follow_separate_gas_paths(self):
        ops = formula_by_key(25)
        values = SECTOR[25]
        cod = ops["cod_removed"].calculate(values["cod_removed"][0])
        factor = ops["wastewater_factor"].calculate(values["wastewater_factor"][0])
        water = ops["wastewater_ch4"].calculate(values["wastewater_ch4"][0] | {"cod": cod, "factor": factor})
        process = sum(ops[k].calculate(values[k][0]) for k in ("carbonates", "industrial_co2_loss"))
        self.assertEqual(water + process, Decimal("2.3"))

    def test_foundry_input_and_product_inventory_signs_are_opposite(self):
        op = formula_by_key(21)
        for key, delta in (("casting_auxiliary_use", -1), ("casting_output", 1)):
            values = SECTOR[21][key][0]
            old = op[key].calculate(values)
            updated = op[key].calculate(values | {"closing": Decimal(values["closing"]) + 1})
            self.assertEqual(updated - old, Decimal(delta))
