"""Independent hand cases and boundary checks for the remaining twelve standards."""
import unittest
from decimal import Decimal, ROUND_DOWN, localcontext

from packages.standards.industry_remaining_c import FORMULAS


def calc(part, key, **values):
    formulas = next(group for standard, group in FORMULAS.items() if standard.startswith(f"gbt_32151_{part}_"))
    return next(formula for formula in formulas if formula.key == key).calculate(values)


class RemainingIndustrialStandardsTests(unittest.TestCase):
    def test_each_standard_has_an_original_industry_example(self):
        cases = [
            (42, "carbonate", dict(mass=10, purity=80, factor="0.4"), "3.2"),
            (43, "material_gas", dict(amount=3, factor=4), "12"),
            (44, "slag_carbon", dict(mass=100, carbon=3), "11"),
            (45, "ore", dict(amount=50, factor="0.06"), "3"),
            (46, "pyrolysis", dict(amount=2, factor="1.2"), "2.4"),
            (47, "carbonate_molar", dict(mass=10, purity=80, molar_mass=100), "3.52"),
            (48, "recovery", dict(volume=2, ch4=50, gwp=28), "200.76"),
            (49, "landfill_methane", dict(generated=12, flared=2, power=0, heat=0, purified=0,
                                          oxidation="0.1", gwp=28), "252"),
            (50, "refrigerant", dict(added="0.6", recovered="0.1", gwp=20), "10"),
            (51, "boundary_total", dict(fuel=5, power_in=2, heat_in=1), "8"),
            (52, "kiln_carbonate", dict(mass=100, carbonate=6), "4.4"),
            (54, "waste_net", dict(carbonate="1.2", sludge="0.22"), "0.98"),
        ]
        for part, key, values, expected in cases:
            with self.subTest(part=part):
                self.assertEqual(calc(part, key, **values), Decimal(expected))

    def test_output_directions_match_individual_boundary_equations(self):
        tests = [
            (42, dict(fuel=10, process=2, power_in=3, heat_in=4, power_out=1, heat_out=2), 16),
            (44, dict(fuel=10, process=2, power_in=3, heat_in=4, power_out=1, heat_out=2, slag=3), 13),
            (46, dict(fuel=10, process=2, power_in=3, heat_in=4, heat_out=2), 17),
            (48, dict(fuel=1, flare=2, process=3, power_in=4, heat_in=5, recovery=1, power_out=2, heat_out=3), 9),
            (49, dict(fuel=4, landfill=6, power_in=3, heat_in=1, power_out=2, heat_out=1), 11),
            (50, dict(fuel=1, refrigerant=5, power_in=7, heat_in=2, power_out=2, heat_out=4), 9),
            (52, dict(fuel=1, process=2, power_in=3, heat_in=4), 10),
            (54, dict(fuel=2, process=3, waste="-0.5", power_in=1, heat_in="0.5"), 6),
        ]
        for part, inputs, expected in tests:
            with self.subTest(part=part):
                self.assertEqual(calc(part, "boundary_total", **inputs), expected)
        with self.assertRaises(ValueError):
            calc(46, "boundary_total", fuel=0, process=0, power_in=0, heat_in=0, heat_out=0, power_out=5)

    def test_town_gas_distinguishes_destruction_original_co2_venting_and_recovery(self):
        self.assertEqual(calc(48, "flare_co2", volume=2, carbon=3, efficiency=50, co2=10), Decimal("14.954"))
        self.assertEqual(calc(48, "flare_ch4", volume=2, ch4=50, efficiency=90), Decimal("0.717"))
        self.assertEqual(calc(48, "flare_total", co2=1, methane=2, gwp=10), 21)
        self.assertEqual(calc(48, "flare_carbon", atoms=2, fraction=56), 6)
        for key in ("pipe_length", "pipe_count", "regulator", "regulator_vent", "pipe_vent", "event_vent", "cng", "lng"):
            self.assertEqual(calc(48, key, amount=4, factor="0.01", gwp=25), 1)
        with self.assertRaisesRegex(ValueError, "整数"):
            calc(48, "flare_carbon", atoms="1.5", fraction=50)

    def test_landfill_gas_mass_and_destruction_branches_keep_units(self):
        self.assertEqual(calc(49, "methane_mass", volume=1000, ch4=50), Decimal("358.5"))
        self.assertEqual(calc(49, "flared_methane", mass=1500, efficiency=80), Decimal("1.2"))
        self.assertEqual(calc(49, "power_methane", mass=3000), 3)
        self.assertEqual(calc(49, "heat_methane", mass=1500, destroyed="0.5"), Decimal("0.75"))
        self.assertEqual(calc(49, "purified_methane", mass=1250), Decimal("1.25"))
        self.assertEqual(calc(49, "doc_component", doc=40, share=25), Decimal("0.1"))
        self.assertEqual(str(calc(49, "decay_rate", half_life=1))[:18], "0.6931471805599453")
        with self.assertRaises(ValueError):
            calc(49, "landfill_methane", generated=1, flared=2, power=0, heat=0, purified=0, oxidation=0, gwp=28)

    def test_sulfuric_acid_carbon_account_and_waste_heat(self):
        self.assertEqual(calc(54, "sludge_carbon", mass="0.3", carbon="0.2"), Decimal("0.22"))
        self.assertEqual(calc(54, "carbon_feed", mass=20, carbon="0.15"), 11)
        self.assertEqual(calc(54, "mass_fuel", amount=100, lhv=10, carbon="0.03", oxidation=80), 88)
        self.assertEqual(calc(54, "gas_fuel", amount=1, lhv=1000, carbon="0.03", oxidation=80), 88)
        with self.assertRaises(ValueError):
            calc(54, "boundary_total", fuel=0, process=1, waste=0, power_in=3, heat_in=0, power_out=2)

    def test_inventory_and_heat_units(self):
        self.assertEqual(calc(52, "gas_inventory", purchases=6, opening=2, closing=1), 7)
        self.assertEqual(calc(51, "purchased_heat_sum", water=7, steam=2), 9)
        self.assertEqual(calc(51, "hot_water", quantity=2, temperature=70), Decimal("0.41868"))
        self.assertEqual(calc(49, "steam_known", quantity=2, enthalpy="2583.74"), 5)
        with self.assertRaises(ValueError):
            calc(52, "liquid_inventory", purchases=1, opening=0, closing=2)

    def test_shared_formula_stability_and_unknown_keys(self):
        with localcontext() as caller:
            caller.prec = 2
            caller.rounding = ROUND_DOWN
            self.assertEqual(calc(44, "slag_carbon", mass="10.125", carbon=8), Decimal("2.97"))
        with self.assertRaises(ValueError):
            calc(47, "carbonate_molar", mass=10, purity=3, molar_mass=0)
        with self.assertRaises(ValueError):
            calc(42, "carbonate", mass=10, purity=101, factor=1)
        for methods in FORMULAS.values():
            keys = [f.key for f in methods]
            self.assertEqual(len(keys), len(set(keys)))
            self.assertIn("boundary_total", keys)

    def test_postings_are_final_enterprise_fields_with_exact_units(self):
        from packages.standards.remaining_postings_c import POSTINGS
        self.assertEqual(set(POSTINGS), set(FORMULAS))
        for standard, mapping in POSTINGS.items():
            methods = {f.key: f for f in FORMULAS[standard]}
            fields = {f.key: f.unit for f in methods["boundary_total"].fields}
            with self.subTest(standard=standard):
                for key, field in mapping.items():
                    self.assertEqual(methods[key].unit, fields[field])
                    self.assertFalse(key.startswith("stage_"))
                self.assertEqual(set(mapping.values()), set(fields))
                self.assertNotIn("boundary_total", mapping)
                self.assertNotIn("process_sum", mapping)
                self.assertNotIn("hot_water", mapping)
                self.assertNotIn("steam_known", mapping)

    def test_smelting_workshop_boundaries_match_the_selected_process(self):
        self.assertEqual(calc(42, "stage_1", fuel=4, process=2, power_in=1, heat_out=3), 4)
        self.assertEqual(calc(42, "stage_2", fuel=4, power_in=1, heat_flow=-2), 3)
        self.assertEqual(calc(42, "stage_3", blister=-1, refining=4), 3)
        self.assertEqual(calc(43, "stage_5", power_in=8), 8)
        self.assertEqual(calc(43, "stage_10", pretreatment=1, paste=2, grid=3, fire=4, electrolysis=5), 15)
        self.assertEqual(calc(44, "stage_2", fuel=5, process=4, power_in=3, power_out=2, heat_out=1, slag=6), 3)
        self.assertEqual(calc(44, "stage_4", crude=4, distillation=5), 9)
        self.assertEqual(calc(44, "stage_8", enrichment=3, zinc_route=8), 11)
        with self.assertRaises(ValueError):
            calc(44, "stage_3", fuel=1, power_in=1, heat_in=1)
        for part, count in [(42, 6), (43, 11), (44, 8)]:
            ops = FORMULAS[f"gbt_32151_{part}_2024"]
            self.assertEqual({f.key for f in ops if f.key.startswith("stage_")},
                             {f"stage_{i}" for i in range(1, count + 1)})

    def test_town_gas_annex_standard_state_and_direction(self):
        common = dict(diameter=2, length=10, temperature="273.15", reference_z=1)
        before = dict(common, pressure=101325, z=1)
        q_out = calc(48, "purge_gas_out", **before)
        q_in = calc(48, "purge_gas_in", **before)
        self.assertAlmostEqual(float(q_out), 31.41592653589793, places=12)
        self.assertAlmostEqual(float(q_in), 15.707963267948966, places=12)
        # 10π m³ drop at standard temperature and atmospheric pressure difference.
        drop = calc(48, "pressure_reduction", **common, before_pressure=202650, after_pressure=101325,
                    before_z=1, after_z=1, ch4="0.5")
        self.assertAlmostEqual(float(drop), 0.011262609662, places=9)
        self.assertEqual(calc(48, "purge_methane", volume=1000, ch4="0.5"), Decimal("0.3585"))
        self.assertEqual(calc(48, "event_methane", volume=1000, ch4="0.25"), Decimal("0.17925"))
        with self.assertRaises(ValueError):
            calc(48, "purge_methane", volume=1000, ch4=50)

    def test_current_landfilled_mass_is_only_one_generation_cohort(self):
        from math import log
        from packages.standards.remaining_postings_c import POSTINGS
        fields = dict(landfilled=120, doc="0.2", decomposable="0.5", correction=1,
                      delay=0, k=str(log(4)), methane=50)
        # k = ln(4), half a year: half of the cohort's potential 8 tCH4.
        self.assertAlmostEqual(float(calc(49, "current_landfill_generation", **fields)), 4, places=13)
        fields["delay"] = 6
        self.assertEqual(calc(49, "current_landfill_generation", **fields), 0)
        fields["delay"] = 7
        with self.assertRaises(ValueError):
            calc(49, "current_landfill_generation", **fields)
        self.assertNotIn("current_landfill_generation", POSTINGS["gbt_32151_49_2026"])
