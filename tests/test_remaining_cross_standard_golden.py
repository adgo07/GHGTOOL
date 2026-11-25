"""以同一物理活动的不同标准口径为对照，采用独立手算的结果。"""
import unittest
from decimal import Decimal

from packages.standards.industry_remaining_a import FORMULAS as GROUP_A
from packages.standards.industry_remaining_b import FORMULAS as GROUP_B
from packages.standards.industry_remaining_c import FORMULAS as GROUP_C


METHODS = {
    (int(standard.split("_")[2]), method.key): method
    for standard, methods in {**GROUP_A, **GROUP_B, **GROUP_C}.items()
    for method in methods
}


def calculate(part, key, **fields):
    return METHODS[part, key].calculate(fields)


class CrossStandardGoldenTests(unittest.TestCase):
    def test_same_cod_system_different_recovery_units_and_gwps(self):
        # 去除1000 kg COD；31及33另扣100 kg污泥COD、30 kg回收甲烷。
        # 20式（5）～（8），31式（5）～（8），33式（10）。
        water = dict(volume=1000, cod_in="1.5", cod_out="0.5", sludge=100, ef="0.2")
        self.assertEqual(calculate(20, "wastewater", water=1000, inlet="1.5", outlet="0.5",
                                   potential="0.25", mcf="0.8"), Decimal("4.2"))
        self.assertEqual(calculate(31, "wastewater", **water, recovered=30), Decimal("3.15"))
        self.assertEqual(calculate(33, "wastewater", **water, recovered="0.03"), Decimal("4.185"))

    def test_original_carbonate_and_oxide_bases(self):
        # 9式（5）～（7）、37式（5）～（7）、52式（6）
        # 28 t CaO、10 t MgO 分别对应22 t、11 t CO₂；30 t碳酸根对应22 t CO₂。
        self.assertEqual(calculate(9, "ceramic_carbonates", dry_mass=100, use=50,
                                   cao=28, mgo=10), Decimal("16.5"))
        self.assertEqual(calculate(37, "brick_carbonate", mass=100, cao=28, mgo=10), 33)
        self.assertEqual(calculate(52, "kiln_carbonate", mass=100, carbonate=30), 22)

    def test_stack_concentration_oxidation_vs_characterization(self):
        # 这两次独立测量均为500 kg物质。总烃为甲烷基准，N₂O用其自身GWP。
        self.assertEqual(calculate(32, "waste_gas", volume=2000000, thc=250,
                                   oxidation=80), Decimal("1.1"))
        self.assertEqual(calculate(33, "nitrous_oxide", volume=2000000,
                                   concentration=250), Decimal("136.5"))

    def test_metered_electricity_and_export_boundary(self):
        # 两块电表分别记8750 kWh和1250 kWh，公式输入单位均为MWh。
        for part in (38, 39):
            self.assertEqual(METHODS[part, "power_in"].fields[0].unit, "MWh")
        received = calculate(38, "power_in", amount="8.75", factor="0.6")
        exported = calculate(38, "power_out", amount="1.25", factor="0.6")
        common = dict(fuel=0, heat_in=0, power_in=received)
        self.assertEqual(calculate(38, "subtotal", **common, power_out=exported, heat_out=0),
                         Decimal("4.50"))
        self.assertEqual(calculate(39, "subtotal", **common), Decimal("5.25"))
        self.assertNotIn((39, "power_out"), METHODS)

    def test_process_gas_feed_and_byproduct(self):
        # 24式（5）～（7）。进料扣残余后2.4 t，废气处置后仍排出40%。
        common = dict(used="2.5", residual=4, collection=75, removal=80)
        raw = calculate(24, "process_gas", **common, utilization=50, gwp=100)
        byproduct = calculate(24, "process_byproduct", **common, **{"yield": "0.125"}, gwp=50)
        self.assertEqual(raw, 48)
        self.assertEqual(byproduct, 6)
        self.assertEqual(calculate(24, "process_total", raw=raw, byproduct=byproduct), 54)

    def test_volume_fraction_methane_mass_and_recovery_direction(self):
        # 48附录D式（D.4）给出tCH₄，49式（11）给出kgCH₄。
        self.assertEqual(calculate(48, "event_methane", volume=2500, ch4="0.8"), Decimal("1.434"))
        self.assertEqual(calculate(49, "methane_mass", volume=2500, ch4=80), 1434)
        credit = calculate(48, "recovery", volume="0.25", ch4=80, gwp="27.9")
        self.assertEqual(credit, Decimal("40.0086"))
        self.assertEqual(calculate(48, "boundary_total", fuel=100, flare=0, process=0,
                                   power_in=0, heat_in=0, power_out=0, heat_out=0,
                                   recovery=credit), Decimal("59.9914"))

    def test_signed_waste_treatment_component(self):
        waste = calculate(54, "waste_net", carbonate="1.2", sludge="2.2")
        self.assertEqual(waste, -1)
        self.assertEqual(calculate(54, "boundary_total", fuel=0, process=0, waste=waste,
                                   power_in="1.75", heat_in=0), Decimal("0.75"))
