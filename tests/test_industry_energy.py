"""Independent numeric fixtures from the five original standards.

All input emission factors and GWPs here are synthetic test values. The four
power and heat ledger entries are positive magnitudes for their own direction.
No fixture asserts that these subcalculations constitute an enterprise total.
"""
import unittest
from decimal import Decimal, localcontext

from packages.standards.industry_energy import FORMULAS

GRID, CHEM, COAL, REFINERY, UPSTREAM = (
    "gbt_32151_2_2015", "gbt_32151_10_2023", "gbt_32151_11_2026",
    "gbt_32151_15_2023", "gbt_32151_16_2023",
)

# Values are in the declared input units, in business-entry order. Each literal
# target is independent of the production implementation and kept at full scale.
STANDARD_CASES = {
    GRID: {
        "sf6_event": (("100", "97", "1000"), "3", "tCO₂e"),
        "grid_loss": (("1000", "120", "70", "1010", ".25"), "10", "tCO₂e"),
    },
    CHEM: {
        "feed_carbon": (("12", "7.5", "1.5"), "11", "tCO₂"),
        "carbonate": (("100", "85", ".4"), "34", "tCO₂"),
        "adipic_n2o": (("2000", "4", "75", "80"), "3.2", "tN₂O"),
        "n2o_equivalent": (("3.2", "10"), "32", "tCO₂e"),
    },
    COAL: {
        "ventilation": (("5", "1.5", "4", ".5", "2"), ".11", "万Nm³ CH₄"),
        "extraction": (("6", "50", "3"), "9", "万Nm³ CH₄"),
        "underground_factor": (("10000", "2.5"), "2.5", "万Nm³ CH₄"),
        "surface_factor": (("12000", ".5"), ".6", "万Nm³ CH₄"),
        "postmining_factor": (("12000", ".125"), ".15", "万Nm³ CH₄"),
        "methane_equivalent": (("2", ".5", ".5", "10"), "215.1", "tCO₂e"),
        "co2_fugitive": (("1000", "2"), "3.96", "tCO₂"),
        "coal_gas_co2": (("4", "3", "75"), "33", "tCO₂"),
        "methane_used": (("5", "40", "75"), "1.5", "万Nm³ CH₄"),
        "methane_destroyed": (("5", "40", "75"), "1.5", "万Nm³ CH₄"),
        "recovery_adjustment": (("20", "3", "1", "1", "10"), "-120.4", "tCO₂e"),
    },
    REFINERY: {
        "normal_flare_co2": (("2", "3", "80", "10"), "21.554", "tCO₂"),
        "abnormal_flare_co2": (("2.24", "2", "2", "50"), "88", "tCO₂"),
        "continuous_coke": (("20", "60", "75"), "33", "tCO₂"),
        # 120 t spent catalyst, 30% to 20%: original non-carbon mass 84 t,
        # regenerated mass 105 t, 36 - 21 = 15 t carbon removed, 55 t CO2.
        "batch_catalyst": (("120", "30", "20", "100"), "55", "tCO₂"),
        "hydrogen_offgas": (("500", "4", "15", "5"), ".7908", "tCO₂"),
        "ethylene_decoke": (("500", "4", "15", "5"), ".7908", "tCO₂"),
        "petcoke_calcine": (("100", "75", "78", "2", "90"), "11", "tCO₂"),
        "oxidized_asphalt": (("150", ".02"), "3", "tCO₂"),
        "ethylene_oxide": (("100", "75", "60", "60", "36", "75"), "44", "tCO₂"),
        "feed_carbon": (("12", "7.5", "1.5"), "11", "tCO₂"),
        "desulfurization": (("100", "80", ".4", "75"), "24", "tCO₂"),
    },
    UPSTREAM: {
        "normal_flare_co2": (("2", "3", "80", "10"), "21.554", "tCO₂"),
        "normal_flare_ch4": (("2", "50", "80"), "1.434", "tCH₄"),
        "abnormal_flare_co2": (("1", "2", "3", "80", "10"), "21.554", "tCO₂"),
        "abnormal_flare_ch4": (("1", "2", "50", "80"), "1.434", "tCH₄"),
        "well_test_ch4": (("5000", "4", "50"), "7.17", "tCH₄"),
        "extraction_vent": (("4", ".125", "10"), "5", "tCO₂e"),
        "extraction_leak": (("4", ".125", "10"), "5", "tCO₂e"),
        "processing_vent": (("2", "3"), "6", "tCH₄"),
        "sweetening": (("22.4", "20", "11.2", "10"), "66", "tCO₂"),
        "sulfur_hydrogen": (("4", "3"), "44", "tCO₂"),
        "processing_leak": (("2", "3", "10"), "60", "tCO₂e"),
        "pipeline_vent": (("4", ".125", "10"), "5", "tCO₂e"),
        "oil_pipeline_leak": ((".02", "100"), "2", "tCH₄"),
        "gas_pipeline_leak": (("4", ".125"), ".5", "tCH₄"),
        "recovered_ch4": (("2", "70", "10"), "100.38", "tCO₂e"),
        "geologic_co2": (("2", "90", ".5", "80"), "27.678", "tCO₂"),
        "ch4_equivalent": (("1.434", "10"), "14.34", "tCO₂e"),
    },
}
COMMON_CASES = {
    "fuel_mass": (("100", "60", "75"), "165", "tCO₂"),
    "fuel_gas": (("4", "3", "75"), "33", "tCO₂"),
    "fuel_energy": (("100", ".03", "100"), "11", "tCO₂"),
    "power_in": (("12", ".25"), "3", "tCO₂"),
    "power_out": (("8", ".25"), "2", "tCO₂"),
    "heat_in": (("30", ".2"), "6", "tCO₂"),
    "heat_out": (("10", ".15"), "1.5", "tCO₂"),
}
RECOVERY_CASES = {
    "recovered_co2_gas": (("2", "75"), "29.655", "tCO₂"),
    "recovered_co2_liquid": (("2", "75"), "1.5", "tCO₂"),
}


def registry(standard):
    entries = FORMULAS[standard]
    return {formula.key: formula for formula in entries}


def fields_for(formula, values):
    return dict(zip((field.key for field in formula.fields), values, strict=True))


class EnergyOriginalCaseTests(unittest.TestCase):
    def test_each_declared_formula_against_a_hand_checked_result(self):
        self.assertEqual(set(FORMULAS), set(STANDARD_CASES))
        for standard, standard_cases in STANDARD_CASES.items():
            fixtures = dict(standard_cases)
            if standard != GRID:
                fixtures.update(COMMON_CASES)
            if standard in (CHEM, REFINERY, UPSTREAM):
                fixtures.update(RECOVERY_CASES)
            formulas = registry(standard)
            self.assertEqual(set(fixtures), set(formulas), standard)
            self.assertEqual(len(FORMULAS[standard]), len(formulas), standard)
            for key, (values, expected, unit) in fixtures.items():
                formula = formulas[key]
                with self.subTest(standard=standard, method=key):
                    self.assertEqual(formula.unit, unit)
                    inputs = fields_for(formula, values)
                    with localcontext() as ctx:
                        ctx.prec = 3
                        self.assertEqual(formula.calculate(inputs), Decimal(expected))
                    for field in formula.fields:
                        incomplete = inputs.copy()
                        del incomplete[field.key]
                        with self.assertRaises(ValueError):
                            formula.calculate(incomplete)
                        with self.assertRaises(ValueError):
                            formula.calculate({**inputs, field.key: "-0.0001"})
                        if field.unit == "%":
                            with self.assertRaises(ValueError):
                                formula.calculate({**inputs, field.key: "100.0001"})

    def test_grid_mixed_ledger_and_signed_differences(self):
        grid = registry(GRID)
        sf6 = grid["sf6_event"]
        loss = grid["grid_loss"]
        repair = sf6.calculate(fields_for(sf6, [50, 49, 1000]))
        retire = sf6.calculate(fields_for(sf6, [100, 97, 1000]))
        network = loss.calculate(fields_for(loss, [1000, 120, 70, 1010, ".25"]))
        self.assertEqual(repair + retire + network, Decimal(14))
        self.assertEqual(loss.calculate(fields_for(loss, [100, 0, 0, 101, 2])), -2)
        self.assertEqual(sf6.calculate(fields_for(sf6, [5, 5, 1000])), 0)

    def test_similar_industry_branches_have_different_inputs(self):
        refining = registry(REFINERY)["abnormal_flare_co2"]
        extraction = registry(UPSTREAM)["abnormal_flare_co2"]
        with self.assertRaises(ValueError):
            refining.calculate(fields_for(extraction, ["1", "2", "3", "80", "10"]))
        self.assertNotIn("normal_flare_ch4", registry(REFINERY))
        self.assertNotIn("nitric_n2o", registry(CHEM))
        self.assertNotIn("noncontinuous_annual_vent", registry(COAL))

    def test_full_partial_and_idle_treatment_and_recovery(self):
        adipic = registry(CHEM)["adipic_n2o"]
        for use, expected in [(0, "8"), (80, "3.2"), (100, "2")]:
            with self.subTest(use=use):
                self.assertEqual(adipic.calculate(fields_for(adipic,[2000, 4, 75, use])),Decimal(expected))
        coal = registry(COAL)["recovery_adjustment"]
        self.assertEqual(coal.calculate(fields_for(coal,[0,0,0,0,10])),0)
        self.assertEqual(coal.calculate(fields_for(coal,[20,3,0,0,10])),23)

    def test_zero_denominator_gas_composition_and_integer_facilities(self):
        catalyst = registry(REFINERY)["batch_catalyst"]
        with self.assertRaises(ValueError):
            catalyst.calculate(fields_for(catalyst,[120,30,100,100]))
        offgas = registry(REFINERY)["hydrogen_offgas"]
        with self.assertRaises(ValueError):
            offgas.calculate(fields_for(offgas,[500,4,95,6]))
        facility = registry(UPSTREAM)["extraction_vent"]
        with self.assertRaises(ValueError):
            facility.calculate(fields_for(facility,["2.5",".125",10]))
