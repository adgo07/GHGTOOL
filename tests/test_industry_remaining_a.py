"""Independent industry examples and boundaries for eleven GB/T 32151 parts."""

import unittest
from decimal import Decimal, ROUND_DOWN, localcontext

from packages.standards.industry_remaining_a import FORMULAS
from packages.standards.remaining_postings_a import FIXED_PARAMETERS, POSTINGS


def methods(part):
    found = [v for k, v in FORMULAS.items() if k.startswith(f"gbt_32151_{part}_")]
    (entries,) = found
    return {entry.key: entry for entry in entries}


def calculate(part, key, **values):
    return methods(part)[key].calculate(values)


class RemainingIndustryExamples(unittest.TestCase):
    def test_magnesium_uses_own_ferrosilicon_output_and_dolomite(self):
        feed = calculate(3, "own_ferrosilicon", quantity=10, factor=2)
        process = calculate(3, "dolomite", quantity=10, fraction=80, factor="0.5")
        self.assertEqual((feed, process), (20, 4))
        self.assertEqual(calculate(3, "enterprise_total", fuel=8, feedstock=feed, process=process,
                                   bought_power=6, bought_heat=3, sold_power=2, sold_heat=1), 38)

    def test_aviation_mixed_fuel_counts_only_its_fossil_share(self):
        def flight(bio):
            return calculate(6, "blended_flight", quantity=10, ncv=40, biomass=bio, factor="0.1")
        self.assertEqual((flight(0), flight(25), flight(100)), (40, 30, 0))
        self.assertEqual(calculate(6, "enterprise_total", fuel=flight(25), bought_power=2,
                                   bought_heat=3, sold_power=5, sold_heat=1), 29)

    def test_ceramics_dry_batch_and_utilization(self):
        process = calculate(9, "ceramic_carbonates", dry_mass=100, use=80, cao=28, mgo=10)
        self.assertEqual(process, Decimal("26.4"))
        self.assertEqual(calculate(9, "enterprise_total", fuel=10, process=process, bought_power=5,
                                   bought_heat=1, sold_power=2, sold_heat=0), Decimal("40.4"))
        with self.assertRaisesRegex(ValueError, "碳酸镁"):
            calculate(9, "ceramic_carbonates", dry_mass=100, use=80, cao=56, mgo=40)

    def test_textiles_deduct_recovered_methane_before_gwp(self):
        wastewater = calculate(12, "wastewater", water=1000, inlet="1.2", outlet="0.2",
                               potential="0.25", mcf="0.8", recovered="0.05")
        process = calculate(12, "carbonate", quantity=50, purity=80, molar_mass=100)
        self.assertEqual((wastewater, process), (Decimal("3.15"), Decimal("17.6")))
        self.assertEqual(calculate(12, "enterprise_total", fuel=0, process=process, wastewater=wastewater,
                                   bought_power=1, bought_heat=2, sold_power=0, sold_heat=1), Decimal("22.75"))
        with self.assertRaisesRegex(ValueError, "回收"):
            calculate(12, "wastewater", water=0, inlet=0, outlet=0, potential=0, mcf=0, recovered=1)

    def test_nonferrous_reductants_and_alternative_oxalic_paths(self):
        oxalic = calculate(14, "oxalic_purity", quantity=12, fraction=75, factor="0.6")
        self.assertEqual(oxalic, Decimal("5.4"))
        self.assertEqual(calculate(14, "oxalic_adopted", quantity=12, factor="0.45"), oxalic)
        feed = calculate(14, "reductant_gas", quantity=10, factor=3)
        carbonate = calculate(14, "carbonate", quantity=20, factor="0.5")
        self.assertEqual(calculate(14, "enterprise_total", fuel=1, feedstock=feed,
                                   process=oxalic + carbonate, bought_power=2, bought_heat=0,
                                   sold_power=0, sold_heat=1), Decimal("47.4"))

    def test_fluorochemical_balance_counts_residual_gas_and_converted_carbon(self):
        destroyed = calculate(17, "hfc23_destroyed_mass", inlet=8, outlet=1)
        residual = calculate(17, "hfc23_remaining", generated=10, recovered=2, destroyed=destroyed, gwp=100)
        co2 = calculate(17, "hfc23_destroyed_co2", destroyed=destroyed)
        f_products = calculate(17, "f_product", production=50, emission_pct=2, gwp=20)
        carbonate = calculate(17, "carbonate_decomposition", quantity=10, purity=50,
                              co2_fraction="0.44", decomposition=80)
        self.assertEqual((destroyed, residual, co2, f_products, carbonate),
                         (7, 100, Decimal("4.4"), 20, Decimal("1.76")))
        process = calculate(17, "process_total", carbonate=carbonate, hfc23=residual,
                            destroyed_co2=co2, f_products=f_products)
        self.assertEqual(calculate(17, "enterprise_total", fuel=3, process=process,
                                   bought_power=4, bought_heat=2, sold_power=3, sold_heat=1), Decimal("131.16"))
        with self.assertRaisesRegex(ValueError, "副产量"):
            calculate(17, "hfc23_remaining", generated=1, recovered=2, destroyed=0, gwp=100)

    def test_forging_uses_only_purchased_power_and_heat(self):
        power = calculate(18, "bought_power", quantity=15, factor="0.5")
        heat = calculate(18, "bought_heat", quantity=20, factor="0.1")
        self.assertEqual(calculate(18, "enterprise_total", fuel=0, bought_power=power, bought_heat=heat),
                         Decimal("9.5"))
        self.assertNotIn("sold_power", methods(18))

    def test_heat_treatment_system_totals_and_intensity(self):
        emission = calculate(19, "process_material", quantity=5, fraction=60, factor=2)
        main = calculate(19, "system_total", fuel=4, process=emission, bought_power=20, bought_heat=10)
        total = calculate(19, "enterprise_total", main=main, auxiliary=19, ancillary=1)
        self.assertEqual((emission, main, total), (6, 40, 60))
        self.assertEqual(calculate(19, "production_value_intensity", emissions=total, output=20), 3)
        self.assertEqual(calculate(19, "molecular_factor", atoms=2, molecular_mass=44), 2)
        with self.assertRaisesRegex(ValueError, "整数"):
            calculate(19, "molecular_factor", atoms="0.1", molecular_mass=44)

    def test_furniture_does_not_import_textile_recovery_or_sludge_deduction(self):
        args = dict(water=1000, inlet="1.2", outlet="0.2", potential="0.25", mcf="0.8")
        wastewater = calculate(20, "wastewater", **args)
        self.assertEqual(wastewater, Decimal("4.2"))
        self.assertEqual(calculate(20, "enterprise_total", fuel=2, wastewater=wastewater,
                                   bought_power=3, bought_heat=0), Decimal("9.2"))
        for foreign in ("recovered", "sludge"):
            with self.subTest(field=foreign), self.assertRaisesRegex(ValueError, "其他"):
                calculate(20, "wastewater", **args, **{foreign: 1})

    def test_electronic_raw_gas_and_byproduct_have_distinct_factors(self):
        used = calculate(24, "gas_inventory", opening=4, purchased=10, closing=3, exported=1)
        raw = calculate(24, "process_gas", used=used, residual=10, utilization=50,
                        collection=80, removal=75, gwp=100)
        bp = calculate(24, "process_byproduct", used=used, residual=10, collection=80,
                       removal=75, gwp=50, **{"yield": "0.1"})
        process = calculate(24, "process_total", raw=raw, byproduct=bp)
        self.assertEqual((used, raw, bp, process), (10, 180, 18, 198))
        self.assertEqual(calculate(24, "enterprise_total", fuel=1, process=process,
                                   bought_power=3, bought_heat=2, sold_power=0, sold_heat=2), 202)

    def test_mining_breaks_out_carbonation_and_gas_composition(self):
        carbonate = calculate(28, "carbonate_decomposition", quantity=100, purity=80,
                              co2_fraction="0.44", decomposition=90)
        absorbed = calculate(28, "carbonation", quantity=50, purity=80, co2_fraction="0.44")
        self.assertEqual((carbonate, absorbed), (Decimal("31.68"), Decimal("17.6")))
        self.assertEqual(calculate(28, "enterprise_total", fuel=0, carbonate=carbonate, absorbed=absorbed,
                                   bought_power=2, bought_heat=1, sold_power=2, sold_heat=1), Decimal("14.08"))
        self.assertEqual(calculate(28, "gas_component_carbon", atoms=1, fraction=56), 3)
        self.assertEqual(methods(28)["fuel_gas_carbon"].fields[0].unit, "万m³")
        self.assertEqual(methods(17)["fuel_gas_carbon"].fields[0].unit, "万Nm³")

    def test_catalog_shape_and_decimal_profile(self):
        self.assertEqual(len(FORMULAS), 11)
        for standard, entries in FORMULAS.items():
            with self.subTest(standard=standard):
                self.assertEqual(len(entries), len({f.key for f in entries}))
                self.assertEqual(sum(f.key == "enterprise_total" for f in entries), 1)
                for f in entries:
                    self.assertEqual(len(f.fields), len({v.key for v in f.fields}))
                    self.assertTrue(f.clause)
        payload = dict(dry_mass="18.987650025", use="93.75", cao="21.345", mgo="7.099")
        expected = calculate(9, "ceramic_carbonates", **payload)
        with localcontext() as ctx:
            ctx.prec = 3
            ctx.rounding = ROUND_DOWN
            self.assertEqual(calculate(9, "ceramic_carbonates", **payload), expected)

    def test_posting_targets_are_explicit_enterprise_fields_with_matching_units(self):
        self.assertEqual(POSTINGS.keys(), FORMULAS.keys())
        for standard, routing in POSTINGS.items():
            with self.subTest(standard=standard):
                by_key = {method.key: method for method in FORMULAS[standard]}
                targets = {f.key: f.unit for f in by_key["enterprise_total"].fields}
                for key, target in routing.items():
                    self.assertNotIn(key, {"enterprise_total", "process_total", "system_total"})
                    self.assertEqual(by_key[key].unit, targets[target])
        self.assertEqual(len(POSTINGS["gbt_32151_19_2024"]), 18)
        self.assertNotIn("hfc23_destroyed_mass", POSTINGS["gbt_32151_17_2023"])
        self.assertNotIn("hfc23_destroyed_co2", POSTINGS["gbt_32151_17_2023"])
        self.assertNotIn("carbonate_decomposition", POSTINGS["gbt_32151_17_2023"])

    def test_terminal_postings_keep_deductions_positive_until_the_mining_total(self):
        formulas = methods(28)
        routing = POSTINGS["gbt_32151_28_2024"]
        subtotal = {f.key: Decimal(0) for f in formulas["enterprise_total"].fields}
        upstream = [
            ("carbonate_decomposition", dict(quantity=100, purity=80, co2_fraction="0.44", decomposition=90)),
            ("carbonation", dict(quantity=50, purity=80, co2_fraction="0.44")),
            ("bought_power", dict(quantity=12, factor="0.5")),
            ("sold_power", dict(quantity=4, factor="0.5")),
        ]
        for key, inputs in upstream:
            subtotal[routing[key]] += formulas[key].calculate(inputs)
        self.assertEqual(subtotal["absorbed"], Decimal("17.6"))
        self.assertEqual(subtotal["sold_power"], 2)
        self.assertEqual(formulas["enterprise_total"].calculate(subtotal), Decimal("18.08"))

    def test_adopted_values_keep_enterprise_and_raw_input_paths_equivalent(self):
        self.assertEqual(calculate(3, "dolomite_adopted", quantity=10, factor="0.4"),
                         calculate(3, "dolomite", quantity=10, fraction=80, factor="0.5"))
        self.assertEqual(calculate(12, "carbonate_adopted", quantity=50, fraction=80, factor="0.44"),
                         calculate(12, "carbonate", quantity=50, purity=80, molar_mass=100))
        self.assertEqual(calculate(12, "wastewater_removed_cod", cod=1, factor="0.2", recovered="0.05"),
                         Decimal("3.15"))
        self.assertEqual(calculate(20, "wastewater_removed_cod", cod=1, factor="0.2"), Decimal("4.2"))
        for part in (3, 6, 9, 12, 14, 18, 19, 20, 24):
            with self.subTest(part=part):
                self.assertEqual(calculate(part, "fuel_from_energy", quantity=100, factor="0.055"),
                                 Decimal("5.5"))
        for part in (17, 28):
            self.assertNotIn("fuel_from_energy", methods(part))

    def test_fluorochemical_composite_terminal_items_post_co2_as_specified_in_equation_five(self):
        routing = POSTINGS["gbt_32151_17_2023"]
        co2_carbonate = dict(quantity=10, purity=50, co2_fraction="0.44", decomposition=80)
        raw = calculate(17, "carbonate_decomposition", **co2_carbonate)
        posted = calculate(17, "carbonate_process_co2e", **co2_carbonate)
        self.assertEqual((raw, posted), (Decimal("1.76"), Decimal("1.76")))
        self.assertEqual(routing["carbonate_process_co2e"], "process")
        self.assertNotIn("destroyed_process_co2e", routing)
        self.assertNotIn("hfc23_remaining", routing)
        self.assertEqual(routing["hfc23_process"], "process")
        entries = [
            ("carbonate_process_co2e", co2_carbonate),
            ("hfc23_process", dict(generated=10, recovered=2, destroyed=7, gwp=100)),
            ("f_product", dict(production=50, emission_pct=2, gwp=20)),
        ]
        fields = {f.key: Decimal(0) for f in methods(17)["enterprise_total"].fields}
        for key, inputs in entries:
            fields[routing[key]] += calculate(17, key, **inputs)
        self.assertEqual(calculate(17, "enterprise_total", **fields), Decimal("126.16"))
        self.assertNotIn("process_total", routing)

    def test_heat_treatment_routes_activity_to_only_one_system(self):
        routing = POSTINGS["gbt_32151_19_2024"]
        self.assertEqual(set(routing.values()), {"main", "auxiliary", "ancillary"})
        fields = {f.key: Decimal(0) for f in methods(19)["enterprise_total"].fields}
        activities = [
            ("main_fuel_from_energy", dict(quantity=10, factor=3)),
            ("main_process_material", dict(quantity=5, fraction=60, factor=2)),
            ("auxiliary_bought_power", dict(quantity=10, factor="0.5")),
            ("ancillary_bought_heat", dict(quantity=20, factor="0.1")),
        ]
        for key, inputs in activities:
            fields[routing[key]] += calculate(19, key, **inputs)
        self.assertEqual(fields, dict(main=36, auxiliary=5, ancillary=2))
        self.assertEqual(calculate(19, "enterprise_total", **fields), 43)
        for key in ("system_total", "enterprise_total", "fuel_mass", "bought_power", "steam_known"):
            self.assertNotIn(key, routing)

    def test_hfc23_single_enterprise_row_takes_both_gases_into_account(self):
        key = "hfc23_process"
        self.assertEqual(calculate(17, key, generated=10, recovered=2, destroyed=7, gwp=100), Decimal("104.4"))
        self.assertEqual(calculate(17, key, generated=70, recovered=0, destroyed=70, gwp=100), Decimal("44"))
        with self.assertRaisesRegex(ValueError, "副产量"):
            calculate(17, key, generated=10, recovered=2, destroyed=70, gwp=100)
        for old_single in ("hfc23_remaining", "hfc23_destroyed_co2", "destroyed_process_co2e",
                           "hfc23_destroyed_mass", "process_total"):
            self.assertNotIn(old_single, POSTINGS["gbt_32151_17_2023"])

    def test_fixed_characterization_parameter_metadata_matches_each_posted_method(self):
        self.assertEqual(len(FIXED_PARAMETERS), 6)
        for (standard, key), parameters in FIXED_PARAMETERS.items():
            with self.subTest(standard=standard, key=key):
                self.assertIn(key, POSTINGS[standard])
                ((parameter, _, value, unit, clause),) = parameters
                self.assertTrue(clause)
                if key.startswith("wastewater"):
                    self.assertEqual((parameter, value, unit), ("methane_gwp", "21", "tCO₂e/tCH₄"))
                else:
                    self.assertEqual((parameter, value, unit), ("co2_gwp", "1", "tCO₂e/tCO₂"))
