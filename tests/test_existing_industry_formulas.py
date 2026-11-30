"""GB/T 32151 七项行业的独立预期。仅使用合成活动量和手填测试因子。"""
import unittest
from decimal import Decimal, localcontext

from packages.standards.industry_existing import FORMULAS


YEARS = {1: 2015, 4: 2026, 5: 2026, 7: 2023, 8: 2023, 13: 2023, 41: 2024}


def rules(part):
    return {item.key: item for item in FORMULAS[f"gbt_32151_{part}_{YEARS[part]}"]}


def result(part, key, **fields):
    return rules(part)[key].calculate(fields)


# The same physical quantities have different roles or units across industries.
SOLID = dict(quantity=10, ncv=12, carbon_per_gj=".025", oxidation_pct=100)
GAS = dict(quantity=2, ncv=360, carbon_per_gj=".0125", oxidation_pct=100)
DIRECT_POWER = dict(quantity=5, factor=".4")
DIRECT_HEAT = dict(quantity=9, factor=".15")

# The superheated regression uses the frozen carbon backend output, not binary64 division of kJ/kg.
# Fixed expected results; each rule listed here must remain reachable by its own standard.
# Steel furnace and CCUS examples deliberately contain no aggregate for the disputed roles.
VECTORS = {
    1: {
        "coal_heat": (dict(quantity=20, ncv=30), "600", "GJ"),
        "coal_month_carbon": (dict(element_pct=60, ncv=30), ".02", "tC/GJ"),
        "coal_annual_ncv": (dict(energy=1000, mass=40), "25", "GJ/t"),
        "coal_annual_cc": (dict(carbon=24, energy=1000), ".024", "tC/GJ"),
        "coal_oxidation": (dict(quantity=40, ncv=25, carbon_per_gj=".024",
              slag_t=2, slag_pct=15, fly_ash_t=3, fly_ash_pct=9, collection_pct=90), "97.5", "%"),
        "desulfurization": (dict(quantity=12, purity_pct=80, factor=".45", conversion_pct=95),
                            "4.104", "tCO₂"),
    },
    4: {
        "anode_consumption": (dict(aluminium_t=100, anode_per_t=".42", sulfur_pct=2, ash_pct=3), "146.3", "tCO₂"),
        "carbonate": (dict(quantity=5, factor=".4"), "2", "tCO₂"),
        "urea": (dict(quantity=3, purity_pct=50, factor=".7"), "1.05", "tCO₂"),
        "pfc_measured": (dict(aluminium_t=100, cf4_kg_per_t=".26", c2f6_kg_per_t=".01482",
                              cf4_gwp=6000, c2f6_gwp=9000), "169.338", "tCO₂e"),
        "pfc_slope": (dict(aluminium_t=100, aem="2.5", cf4_gwp=6000, c2f6_gwp=9000), "169.338", "tCO₂e"),
        "anode_calcination": (dict(raw_t=100, water_pct=3, volatile_pct=9, sulfur_pct=4,
                               good_t=50, offspec_t=4, dust_t=6, product_sulfur_pct=5), "108.625", "tCO₂"),
        "pitch_volatile": (dict(green_t=100, hydrogen_pct=1, baked_t=80, tar_t=4), "55", "tCO₂"),
        "packing_loss": (dict(packing_t=10, sulfur_pct=2, ash_pct=8), "33", "tCO₂"),
        "baking_balance": (dict(green_t=100, green_carbon_pct=90, packing_t=10, packing_carbon_pct=80,
                               baked_t=80, baked_carbon_pct=90, residue_t=2), "88", "tCO₂"),
    },
    5: {
        "fuel_consumption": (dict(purchased=100, opening=15, closing=10, other=3, sold=5), "97", "t"),
        "gas_consumption": (dict(purchased=100, opening=15, closing=10, other=3, sold=5), "97", "万Nm³"),
        "solid_product": (dict(sold=100, opening=15, closing=10), "95", "t"),
        "stored_carbon": (dict(quantity=95, factor=".08"), "7.6", "tCO₂"),
        "flux": (dict(quantity=12, purity_pct=80, factor=".5"), "4.8", "tCO₂"),
        "electrode": (dict(quantity=2, factor="3.2"), "6.4", "tCO₂"),
        "purchased_carbon_material": (dict(quantity=5, factor=".7"), "3.5", "tCO₂"),
        "process_solid_carbon": (dict(quantity=10, ncv=20, carbon_per_gj=".03"), "6", "tC"),
        "process_gas_carbon": (dict(quantity=2, ncv=100, carbon_per_gj=".015"), "3", "tC"),
        "process_balance": (dict(input_carbon=6, output_carbon=3), "11", "tCO₂"),
        "process_power_solid": (SOLID, "11", "tCO₂"),
        "process_power_gas": (GAS, "33", "tCO₂"),
    },
    7: {
        "carbon_powder": (dict(quantity=5, carbon_pct=90), "16.5", "tCO₂"),
        "carbonate_component": (dict(ore_t=25, component_pct=80, factor=".42", calcined_pct=75), "6.3", "tCO₂"),
        "production_net_power": (dict(consumed=100, supplied_waste_heat=20, direct_renewable=10), "70", "MWh"),
        "allocated_power": (dict(enterprise_source=50, production_power=120, enterprise_power=200), "30", "MWh"),
    },
    8: {
        "clinker_produced": (dict(used=800, dispatched=200, opening=150, closing=100), "950", "t"),
        "silo_allocation": (dict(clinker_t=950, line_meal_t=300, all_meal_t=1000), "285", "t"),
        "alternative_oxide": (dict(quantity=100, oxide_pct=40), "40", "t"),
        "clinker_process": (dict(clinker_t=1000, cao_pct=60, mgo_pct=2, alternative_cao_t=40,
                                alternative_mgo_t=2), "459.8", "tCO₂"),
        "alternative_fuel_heat": (dict(quantity=8, ncv=12, factor=".09", non_biogenic_pct="62.5"), "5.4", "tCO₂"),
        "alternative_fuel_mass": (dict(quantity=9, factor="1.2", non_biogenic_pct=25), "2.7", "tCO₂"),
        "production_net_power": (dict(consumed=100, generated_waste_heat=25, direct_renewable=10), "65", "MWh"),
        "allocated_power": (dict(enterprise_source=50, production_power=120, enterprise_power=200), "30", "MWh"),
    },
    13: {
        "oven_gas": (dict(quantity=2, carbon_per_unit="1.5", oxidation_pct=80), "8.8", "tCO₂"),
        "other_solid": (dict(quantity=10, carbon_per_unit=".6", oxidation_pct=95), "20.9", "tCO₂"),
        "other_gas": (dict(quantity=2, carbon_per_unit="1.5", oxidation_pct=80), "8.8", "tCO₂"),
        "carbon_solid": (dict(quantity=5, carbon_per_unit=".6"), "3", "tC"),
        "carbon_gas": (dict(quantity=2, carbon_per_unit="1.5"), "3", "tC"),
        "recovery_oven": (dict(feed_carbon=60, coke_carbon=48), "44", "tCO₂"),
        "regular_coking": (dict(feed_carbon=60, coke_carbon=48, recovered_gas_carbon=6, byproduct_carbon=3),
                           "11", "tCO₂"),
        "gas_component": (dict(atoms=2, mole_pct=28), "3", "tC/万Nm³"),
        "solid_carbon_from_heat": (dict(ncv=20, carbon_per_gj=".03"), ".6", "tC/t"),
        "gas_carbon_from_heat": (dict(ncv=100, carbon_per_gj=".015"), "1.5", "tC/万Nm³"),
        "desulfurization": (dict(quantity=12, purity_pct=80, factor=".45", conversion_pct=95), "4.104", "tCO₂"),
        "recovered_gas": (dict(quantity=1, purity_pct=80), "15.816", "tCO₂"),
        "recovered_liquid": (dict(quantity=1, purity_pct=80), ".8", "tCO₂"),
    },
    41: {
        "reductant": (dict(quantity=3, factor="2.2"), "6.6", "tCO₂"),
        "reductant_measured": (dict(quantity=3, carbon_pct=60), "6.6", "tCO₂"),
        "electrode": (dict(quantity=2, factor="3.2"), "6.4", "tCO₂"),
        "carbonate": (dict(quantity=12, purity_pct=80, factor=".5"), "4.8", "tCO₂"),
        "urea": (dict(quantity=3, purity_pct=50, factor=".7"), "1.05", "tCO₂"),
    },
}

for part, examples in VECTORS.items():
    examples["bought_power"] = (DIRECT_POWER, "2", "tCO₂")
    if part != 13:
        examples.update(fuel_solid=(SOLID, "11", "tCO₂"), fuel_gas=(GAS, "33", "tCO₂"))
    if part != 1:
        examples.update(sold_power=(DIRECT_POWER, "2", "tCO₂"),
                        bought_heat=(DIRECT_HEAT, "1.35", "tCO₂"),
                        sold_heat=(DIRECT_HEAT, "1.35", "tCO₂"))
    if part in (5, 13, 41):
        examples.update(hot_water=(dict(quantity=10, temperature=70), "2.0934", "GJ"),
                        steam_known=(dict(quantity=2, enthalpy="2583.74"), "5", "GJ"),
                        steam_superheated=(dict(quantity=1, pressure=1, temperature=210), "2.768461163434935", "GJ"))


# Steel chapter 5 expresses the same CO2 mass in CO2e, while Annex C reports CO2.
for key in ("fuel_solid", "fuel_gas", "bought_power", "sold_power", "bought_heat", "sold_heat",
            "stored_carbon", "flux", "electrode", "purchased_carbon_material"):
    fields, expected, _ = VECTORS[5][key]
    VECTORS[5][key] = (fields, expected, "tCO₂e")


class ExistingIndustryFormulaTests(unittest.TestCase):
    def test_catalogue_rules_replay_independent_examples(self):
        for part, examples in VECTORS.items():
            available = rules(part)
            self.assertEqual(len(available), len(FORMULAS[f"gbt_32151_{part}_{YEARS[part]}"]))
            self.assertEqual(set(available), set(examples) | ({"steam_saturated"} if part in (5, 13, 41) else set()))
            for key, (inputs, expected, unit) in examples.items():
                with self.subTest(part=part, rule=key):
                    self.assertEqual(available[key].unit, unit)
                    self.assertEqual(result(part, key, **inputs), Decimal(expected))

    def test_each_field_is_required_and_rejects_nonfinite_lexemes(self):
        for part, examples in VECTORS.items():
            for key, (inputs, _, _) in examples.items():
                for field in inputs:
                    with self.subTest(part=part, key=key, field=field):
                        missing = dict(inputs)
                        del missing[field]
                        with self.assertRaises(ValueError):
                            result(part, key, **missing)
                        with self.assertRaises(ValueError):
                            result(part, key, **(inputs | {field: "NaN"}))

    def test_power_combines_two_weights_ash_loss_desulfurization_and_bought_power(self):
        heat = result(1, "coal_heat", quantity=20, ncv=20) + result(1, "coal_heat", quantity=20, ncv=30)
        carbon = sum(result(1, "coal_month_carbon", element_pct=60, ncv=ncv) * share
                     for ncv, share in [(20, 400), (30, 600)])
        ncv = result(1, "coal_annual_ncv", energy=heat, mass=40)
        cc = result(1, "coal_annual_cc", carbon=carbon, energy=heat)
        oxidation = result(1, "coal_oxidation", **(VECTORS[1]["coal_oxidation"][0] | {"ncv": ncv, "carbon_per_gj": cc}))
        burn = result(1, "fuel_solid", quantity=40, ncv=ncv, carbon_per_gj=cc, oxidation_pct=oxidation)
        desulf = result(1, "desulfurization", **VECTORS[1]["desulfurization"][0])
        second = result(1, "desulfurization", quantity=3, purity_pct=90, factor=".55", conversion_pct=80)
        bought = result(1, "bought_power", quantity=50, factor=".4")
        self.assertEqual((heat, carbon, burn, desulf + second, bought), tuple(map(Decimal, ("1000", "24", "85.8", "5.292", "20"))))
        self.assertEqual(burn + desulf + second + bought, Decimal("111.092"))
        self.assertNotIn("sold_power", rules(1))

    def test_glass_and_cement_have_different_waste_heat_bases(self):
        glass = result(7, "production_net_power", consumed=100, supplied_waste_heat=20, direct_renewable=10)
        cement = result(8, "production_net_power", consumed=100, generated_waste_heat=25, direct_renewable=10)
        self.assertEqual((glass, cement), (70, 65))
        # Whole company uses cross-boundary purchases and sales; the plant net-power subtotal stays separate.
        for part in (7, 8):
            self.assertEqual(result(part, "bought_power", quantity=110, factor=".5")
                             - result(part, "sold_power", quantity=20, factor=".5"), 45)

    def test_coke_returned_gas_recovery_directions_and_metered_oil(self):
        # Recovery includes the share sent back to furnace. Count only the returned share in combustion.
        process = result(13, "regular_coking", **VECTORS[13]["regular_coking"][0])
        recycled = result(13, "oven_gas", **VECTORS[13]["oven_gas"][0])
        heat = result(13, "bought_heat", quantity=20, factor=".2") - result(13, "sold_heat", quantity=5, factor=".2")
        recovered = result(13, "recovered_gas", quantity=".1", purity_pct=80)
        self.assertEqual(process + recycled + heat - recovered, Decimal("21.2184"))
        self.assertNotIn("oil_from_temperature", rules(13))

    def test_silicon_same_material_allocated_by_use(self):
        # A 13 t lot goes to a burner (10 t) and the furnace as reductant (3 t).
        burn = result(41, "fuel_solid", **SOLID)
        reductant = result(41, "reductant", **VECTORS[41]["reductant"][0])
        electrode = result(41, "electrode", **VECTORS[41]["electrode"][0])
        carbonate = result(41, "carbonate", **VECTORS[41]["carbonate"][0])
        urea = result(41, "urea", **VECTORS[41]["urea"][0])
        self.assertEqual(burn + reductant + electrode + carbonate + urea, Decimal("29.85"))

    def test_aluminium_steel_pending_issues_do_not_create_an_enterprise_result(self):
        self.assertNotIn("enterprise_total", rules(4))
        self.assertNotIn("enterprise_total", rules(5))
        self.assertNotIn("ccus_credit", rules(4))
        self.assertIn("电极", rules(5)["purchased_carbon_material"].title)

    def test_invalid_cross_field_relations_and_denominators(self):
        bad = [
            (1, "coal_annual_ncv", {"mass": 0}), (1, "coal_month_carbon", {"ncv": 0}),
            (1, "coal_oxidation", {"collection_pct": 0}), (1, "coal_oxidation", {"fly_ash_t": 2000}),
            (4, "anode_consumption", {"sulfur_pct": 98, "ash_pct": 3}),
            (4, "anode_calcination", {"water_pct": 90, "volatile_pct": 20}),
            (4, "packing_loss", {"sulfur_pct": 101}), (4, "pfc_slope", {"aem": -1}),
            (5, "fuel_consumption", {"closing": 300}), (5, "solid_product", {"opening": 300}),
            (7, "production_net_power", {"supplied_waste_heat": 100}),
            (8, "silo_allocation", {"all_meal_t": 0}), (8, "silo_allocation", {"line_meal_t": 1001}),
            (7, "allocated_power", {"production_power": 201}), (8, "clinker_process", {"alternative_mgo_t": 21}),
            (13, "gas_component", {"atoms": "1.5"}), (13, "recovered_gas", {"purity_pct": 101}),
            (13, "steam_superheated", {"pressure": 0}), (13, "steam_superheated", {"temperature": 100}),
            (41, "urea", {"quantity": -1}),
        ]
        for part, key, patch in bad:
            with self.subTest(part=part, key=key, patch=patch), self.assertRaises(ValueError):
                result(part, key, **(VECTORS[part][key][0] | patch))

    def test_gas_wet_dry_and_zero_boundaries(self):
        self.assertEqual(result(13, "gas_component", atoms=0, mole_pct=30), 0)
        self.assertEqual(result(13, "hot_water", quantity=10, temperature=20), 0)
        self.assertEqual(result(8, "clinker_process", clinker_t=0, cao_pct=0, mgo_pct=0,
                                alternative_cao_t=0, alternative_mgo_t=0), 0)
        for part in (5, 13, 41):
            # IAPWS dry saturated 1 MPa, approximately 2777.12 kJ/kg.
            self.assertAlmostEqual(float(result(part, "steam_saturated", quantity=1, pressure=1)), 2.69338, places=4)
            with self.assertRaises(ValueError):
                result(part, "steam_saturated", quantity=1, pressure=30)

    def test_decimal_profile_independent_of_caller(self):
        with localcontext() as ambient:
            ambient.prec = 3
            self.assertEqual(result(4, "pfc_slope", **VECTORS[4]["pfc_slope"][0]), Decimal("169.338"))
            self.assertEqual(result(13, "recovered_gas", quantity=1, purity_pct=80), Decimal("15.816"))
