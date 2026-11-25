"""Independent examples and scope checks for Parts 29–33 and 35–40."""
import unittest
from decimal import Decimal, localcontext

from packages.standards.industry_remaining_b import FORMULAS
from packages.standards.remaining_postings_b import CO2_GWP1_POSTINGS, FIXED_PARAMETERS, POSTINGS


def formulas(part):
    for standard_id, entries in FORMULAS.items():
        if standard_id.split("_")[2] == str(part):
            return {formula.key: formula for formula in entries}
    raise AssertionError(f"Missing part {part}")


def calculate(part, method, **values):
    return formulas(part)[method].calculate(values)


class RemainingIndustryBTests(unittest.TestCase):
    def test_scope_and_unique_keys(self):
        self.assertEqual(len(FORMULAS), 11)
        for standard, items in FORMULAS.items():
            with self.subTest(standard=standard):
                self.assertEqual(len({item.key for item in items}), len(items))
                self.assertTrue(all(item.clause and item.fields for item in items))
                self.assertTrue(all(len({f.key for f in item.fields}) == len(item.fields) for item in items))

    def test_postings_bind_only_terminal_quantities(self):
        self.assertEqual(set(POSTINGS), set(FORMULAS))
        helpers = {"subtotal", "process", "fill_weighed", "fill_metered", "charge_loss",
                   "welding_usage", "methane_factor", "gas_component_carbon", "material_mass_carbon",
                   "material_gas_carbon", "hot_water", "steam_known", "steam_saturated", "steam_superheated"}
        for standard, postings in POSTINGS.items():
            with self.subTest(standard=standard):
                items = {f.key: f for f in FORMULAS[standard]}
                total_fields = {field.key for field in items["subtotal"].fields}
                self.assertEqual(set(postings.values()), total_fields)
                self.assertFalse(helpers.intersection(postings))
                for key, field in postings.items():
                    self.assertIn(items[key].unit, ("tCO₂", "tCO₂e"))
                    values = dict.fromkeys(total_fields, 0)
                    values[field] = 3
                    sign = -1 if field in {"power_out", "heat_out", "co2"} else 1
                    self.assertEqual(items["subtotal"].calculate(values), 3 * sign)

    def test_unit_mismatches_require_explicit_pure_co2_characterization(self):
        for standard, postings in POSTINGS.items():
            with self.subTest(standard=standard):
                methods = {f.key: f for f in FORMULAS[standard]}
                targets = {f.key: f.unit for f in methods["subtotal"].fields}
                conversions = CO2_GWP1_POSTINGS.get(standard, frozenset())
                expected = {key for key, dest in postings.items() if methods[key].unit != targets[dest]}
                self.assertEqual(expected, conversions)
                for key in conversions:
                    self.assertEqual(methods[key].unit, "tCO₂")
                    self.assertEqual(targets[postings[key]], "tCO₂e")
        mechanical = formulas(29)["subtotal"]
        self.assertEqual(mechanical.unit, "tCO₂e")
        self.assertEqual({f.key: f.unit for f in mechanical.fields}, {
            "fuel": "tCO₂", "process": "tCO₂e", "power_in": "tCO₂", "heat_in": "tCO₂",
            "power_out": "tCO₂", "heat_out": "tCO₂",
        })
        self.assertEqual(CO2_GWP1_POSTINGS["gbt_32151_29_2024"], {"welding_co2"})
        self.assertNotIn("fluorinated", CO2_GWP1_POSTINGS["gbt_32151_32_2024"])
        self.assertNotIn("nitrous_oxide", CO2_GWP1_POSTINGS["gbt_32151_33_2025"])

    def test_direct_consumption_posts_separately_from_carbonate_and_oxidation(self):
        postings = POSTINGS["gbt_32151_36_2024"]
        self.assertEqual([postings[k] for k in ("carbonate", "carbon_oxidation", "direct_co2")],
                         ["process"] * 3)
        self.assertNotIn("process", postings)
        self.assertEqual(calculate(36, "direct_co2", mass="2.75"), Decimal("2.75"))

    def test_totals_require_each_value_and_deduct_exports_once(self):
        for part in (29, 30, 31, 32, 33, 35, 36, 37, 38, 39, 40):
            with self.subTest(part=part):
                formula = formulas(part)["subtotal"]
                values = {f.key: "0" for f in formula.fields}
                values.update(fuel="2", power_in="3", heat_in="1")
                expected = Decimal("6")
                if part != 39:
                    values.update(power_out="0.5", heat_out="0.25")
                    expected -= Decimal("0.75")
                if part in (32, 33):
                    values["co2"] = "0.75"
                    expected -= Decimal("0.75")
                if "process" in values:
                    values["process"] = "2"
                    expected += 2
                if part == 33:
                    values["waste"] = "3"
                    expected += 3
                if part == 37:
                    values["gangue"] = "1.25"
                    expected += Decimal("1.25")
                self.assertEqual(formula.calculate(values), expected)
                del values["heat_in"]
                with self.assertRaises(ValueError):
                    formula.calculate(values)
        self.assertNotIn("power_out", formulas(39))
        self.assertNotIn("heat_out", formulas(39))

    def test_each_heat_reference_and_carrier(self):
        for key, items in FORMULAS.items():
            with self.subTest(standard=key):
                by_key = {f.key: f for f in items}
                self.assertEqual(by_key["hot_water"].calculate({"quantity": 10, "temperature": 70}), Decimal("2.0934"))
                self.assertEqual(by_key["steam_known"].calculate({"quantity": 2, "enthalpy": "2583.74"}), 5)
                self.assertIn("steam_superheated", by_key)
                self.assertIn("steam_saturated", by_key)
                self.assertEqual(by_key["power_in"].calculate({"amount": 10, "factor": "0.5"}), 5)
                self.assertEqual(by_key["heat_in"].calculate({"amount": 3, "factor": "0.1"}), Decimal("0.3"))

    def test_ordinary_fuel_shares_percent_and_stoichiometry(self):
        for part in (29, 30, 31, 32, 33, 35, 36, 37, 38, 39, 40):
            field = formulas(part)["fuel_gas"].fields[0]
            with self.subTest(part=part):
                self.assertEqual(field.unit, "万m³" if part in (29, 30) else "万Nm³")
                self.assertEqual(calculate(part, "fuel_mass", amount=2, ncv=10, carbon="0.03", oxidation=80),
                                 Decimal("1.76"))
                with self.assertRaises(ValueError):
                    calculate(part, "fuel_gas", amount=2, ncv=10, carbon="0.03", oxidation="100.01")

    def test_mechanical_gas_allocation_and_meter(self):
        self.assertEqual(calculate(29, "charge_loss", events=10, loss="0.01"), Decimal("0.1"))
        self.assertEqual(calculate(29, "fill_weighed", before=9, after=5, loss="0.1"), Decimal("3.9"))
        self.assertEqual(calculate(29, "fill_metered", meter=4, loss="0.1"), Decimal("3.9"))
        self.assertEqual(calculate(29, "equipment_leak", begin=2, purchase=1, end="0.5", out=2, gwp=4), 2)
        with self.assertRaises(ValueError):
            calculate(29, "fill_weighed", before=3, after=2, loss="1.1")
        with self.assertRaises(ValueError):
            calculate(29, "charge_loss", events="1.5", loss=0)

    def test_welding_volume_fraction_uses_molar_mass(self):
        self.assertEqual(calculate(29, "welding_usage", begin=10, purchase=4, end=2, out=2), 10)
        # 20% CO2 and 80% Ar gives 40.8 g/mol, and 2.04 t mix carries 0.44 t CO2.
        self.assertEqual(calculate(29, "welding_co2", mass="2.04", volume_pct=20, molar_mass="40.8"), Decimal("0.44"))
        with self.assertRaises(ValueError):
            calculate(29, "welding_co2", mass=2, volume_pct=100, molar_mass=20)

    def test_shipping(self):
        self.assertEqual(calculate(30, "ship_fuel", amount=3, factor="2.5"), Decimal("7.5"))
        with self.assertRaises(ValueError):
            calculate(30, "ship_fuel", amount=3, ncv=20)

    def test_methane_recovery_units_and_standard_gwp(self):
        basic = dict(volume=100, cod_in=2, cod_out="0.5", ef="0.2")
        self.assertEqual(calculate(31, "wastewater", **basic, sludge=10, recovered=8), Decimal("0.42"))
        self.assertEqual(calculate(32, "wastewater", **basic, recovered="0.008"), Decimal("0.462"))
        self.assertEqual(calculate(33, "wastewater", **basic, sludge=10, recovered="0.008"), Decimal("0.558"))
        for part in (31, 32, 33):
            self.assertEqual(calculate(part, "methane_factor", potential="0.25", mcf="0.8"), Decimal("0.20"))
        with self.assertRaises(ValueError):
            calculate(31, "wastewater", **basic, sludge=10, recovered=29)
        with self.assertRaises(ValueError):
            calculate(32, "wastewater", **basic, recovered=0, sludge=1)

    def test_wood_official_cod_statistics_and_fixed_parameter(self):
        self.assertEqual(calculate(31, "wastewater_cod", removed=150, sludge=10, ef="0.2", recovered=8),
                         Decimal("0.42"))
        self.assertEqual(POSTINGS["gbt_32151_31_2024"]["wastewater_cod"], "process")
        self.assertEqual(FIXED_PARAMETERS["gbt_32151_31_2024", "wastewater_cod"][0][2:4], ("21", "tCO₂e/tCH₄"))
        with self.assertRaises(ValueError):
            calculate(31, "wastewater_cod", removed=150, sludge=10, ef="0.2", recovered=29)

    def test_coating_and_pigment_single_constituents(self):
        for part in (32, 33):
            with self.subTest(part=part):
                self.assertEqual(calculate(part, "burn_mass", amount=4, carbon="0.75", oxidation=50), Decimal("5.5"))
                self.assertEqual(calculate(part, "burn_gas", amount=1, carbon=3, oxidation=50), Decimal("5.5"))
                self.assertEqual(calculate(part, "gas_component_carbon", atoms=1, volume_pct="22.4"), Decimal("1.2"))
                self.assertEqual(calculate(part, "material_mass_carbon", amount=2, carbon="0.8"), Decimal("1.6"))
                self.assertEqual(calculate(part, "material_gas_carbon", amount=2, carbon="3"), Decimal("6"))
                self.assertEqual(calculate(part, "feed_balance", input=5, product=1, other=1), Decimal("11"))
                self.assertEqual(calculate(part, "waste_gas", volume=100000, thc=200, oxidation=50), Decimal("0.0275"))
                self.assertEqual(calculate(part, "waste_solid", mass=4, carbon=75, fossil=50, efficiency=80),
                                 Decimal("4.4"))
                self.assertEqual(calculate(part, "co2_gas", volume=1, purity=80), Decimal("15.816"))
                self.assertEqual(calculate(part, "co2_liquid", mass=1, purity=80), Decimal("0.8"))
                with self.assertRaises(ValueError):
                    calculate(part, "material_mass_carbon", amount=1, carbon=2)

    def test_fluorinated_fugitive_and_nitrous_oxide(self):
        self.assertEqual(calculate(32, "fluorinated", volume=10000, concentration=200, gwp=100), Decimal("0.2"))
        self.assertEqual(calculate(32, "fugitive", mass=2, purity=50, gwp=200), 200)
        self.assertEqual(calculate(33, "nitrous_oxide", volume=100000, concentration=20), Decimal("0.546"))
        self.assertEqual(calculate(33, "reductant", mass=3, carbon=50, oxidation=80), Decimal("4.4"))

    def test_insulation_and_fiberglass(self):
        for part in (33, 35, 36):
            self.assertEqual(calculate(part, "carbonate", mass=10, fraction=50, factor="0.44", decomposed=80),
                             Decimal("1.76"))
        self.assertEqual(calculate(36, "carbon_oxidation", mass=3, carbon=80), Decimal("8.8"))
        self.assertEqual(calculate(36, "process", carbonate="1.76", oxidation="8.8", direct="1"), Decimal("11.56"))

    def test_brick_dry_basis_and_gangue(self):
        with localcontext() as ctx:
            ctx.prec = 2
            self.assertEqual(calculate(37, "brick_carbonate", mass=100, cao=28, mgo=4), Decimal("26.4"))
            self.assertEqual(calculate(37, "gangue", amount=2, ncv=10, carbon="0.03", oxidation=80), Decimal("1.76"))
        with self.assertRaises(ValueError):
            calculate(37, "brick_carbonate", mass=1, cao=56, mgo=1)


if __name__ == "__main__":
    unittest.main()
