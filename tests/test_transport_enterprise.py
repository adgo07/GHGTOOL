"""End-to-end arithmetic and boundary vectors for GB/T 32151.27—2024."""
from copy import deepcopy
from decimal import Decimal, ROUND_DOWN, localcontext
import unittest

from packages.standards.industry_transport_enterprise import (
    FORM_SPEC, SOURCE_LABELS, calculate_transport_enterprise, methods_for, prepare_enterprise,
)


def activity(activity_id, source, method, **values):
    return {"activity_id": activity_id, "source": source, "method": method, "values": values}


def payload(*rows, modes=("road_freight",)):
    present = {r["source"] for r in rows}
    return {
        "year": 2025, "scope_confirmed": True, "has_other_standard_emissions": False,
        "transport_modes": list(modes),
        "source_statuses": {s: "present" if s in present else "absent" for s in SOURCE_LABELS},
        "rows": list(rows),
    }


class TransportEnterpriseTests(unittest.TestCase):
    def test_cross_source_enterprise_frozen_inputs_and_declared_precision(self):
        report_input = payload(
            activity("客运柴油", "mobile_fuel", "passenger_turnover_liquid",
                     turnover="75", intensity="6", lhv="40", factor="0.07"),
            activity("货运气", "mobile_fuel", "freight_turnover_gas",
                     turnover="35", intensity="2", lhv="300", factor="0.05"),
            activity("公交混合燃料", "mobile_fuel", "mixed_mass",
                     mass="10", fossil_pct="20", lhv="40", factor="0.07"),
            activity("公交纯生物质", "mobile_fuel", "pure_biomass"),
            activity("锅炉天然气", "stationary_fuel", "measured_gas", volume="2", lhv="300", factor="0.05"),
            activity("SCR", "road_scr", "road_urea", additive_kg="1200", purity="25"),
            activity("电表1", "purchased_power", "metered", energy="5", factor="0.4"),
            activity("电表2", "purchased_power", "metered", energy="3", factor="0.5"),
            activity("购热", "purchased_heat", "metered", energy="2", factor="0.1"),
            activity("外送电", "exported_power", "metered", energy="4", factor="0.25"),
            activity("外供热", "exported_heat", "metered", energy="3", factor="0.02"),
            modes=("road_freight", "road_passenger", "public_bus"),
        )
        original = deepcopy(report_input)
        with localcontext() as ambient:
            ambient.prec = 3
            ambient.rounding = ROUND_DOWN
            outcome = calculate_transport_enterprise(report_input)
        self.assertEqual(report_input, original)
        # Mobile 1.26+0.105+5.6, stationary 30, road SCR 0.22,
        # purchases 2+1.5+0.2, exports 1+0.06.
        self.assertEqual(Decimal(outcome["total_tco2e"]), Decimal("39.825"))
        self.assertEqual(Decimal(outcome["deduction_tco2e"]), Decimal("1.06"))
        self.assertEqual(outcome["standard_id"], "gbt_32151_27_2024")
        self.assertEqual(len(outcome["lines"]), len(report_input["rows"]))
        self.assertEqual(sum(Decimal(line["amount"]) for line in outcome["lines"]), Decimal("39.825"))
        self.assertEqual(outcome["input_snapshot"], original)
        report_input["rows"][0]["values"]["factor"] = "99"
        self.assertEqual(outcome["input_snapshot"]["rows"][0]["values"]["factor"], "0.07")
        self.assertTrue(any(p["key"] == "factor" and p["value"] == "0.07" for p in outcome["parameter_snapshots"]))

    def test_green_power_disclosed_once_outside_total(self):
        header = dict(year=2026, scope_confirmed=True, transport_modes="城市轨道", has_other_standard_emissions="否",
                      absent_sources="移动源燃料、固定源燃料、道路车辆尿素、购入热力、输出电力、输出热力")
        tables = {"power_metered": [dict(activity_id="场站电表", direction="购入", energy="5", factor=".4")],
                  "disclosure__green_power": [dict(label="绿电合同", value="3")]}
        actual = calculate_transport_enterprise(prepare_enterprise(header, tables))
        self.assertEqual(Decimal(actual["total_tco2e"]), 2)
        self.assertEqual(actual["separate_information"], [dict(kind="green_power", label="绿电合同", value="3", unit="MWh")])
        for rows in ([dict(label="绿电合同", value="6")], [dict(label="绿电合同", value="-1")],
                     [dict(label="绿电合同", value="1"), dict(label="绿电合同", value="1")]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                calculate_transport_enterprise(prepare_enterprise(header, tables | {"disclosure__green_power": rows}))

    def test_minimal_freight_example(self):
        case = payload(
            activity("货车柴油 A", "mobile_fuel", "measured_mass", mass="2", lhv="40", factor=".07"),
            activity("车用尿素 A", "road_scr", "road_urea", additive_kg="1200", purity="25"),
            activity("充电表 A", "purchased_power", "metered", energy="3", factor=".4"))
        self.assertEqual(Decimal(calculate_transport_enterprise(case)["total_tco2e"]), Decimal("7.02"))

    def test_requires_all_scope_choices_and_each_present_source(self):
        orig = payload(activity("柴油 A", "mobile_fuel", "measured_mass", mass="2", lhv="40", factor=".07"))
        variants = []
        for flag, value in (("scope_confirmed", False), ("scope_confirmed", "true"),
                            ("has_other_standard_emissions", True), ("year", False), ("transport_modes", [])):
            variants.append(orig | {flag: value})
        for field in ("year", "transport_modes", "source_statuses", "scope_confirmed", "has_other_standard_emissions"):
            variants.append({k: v for k, v in orig.items() if k != field})
        for field in SOURCE_LABELS:
            status = orig["source_statuses"].copy()
            del status[field]
            variants.append(orig | {"source_statuses": status})
        variants.extend((
            orig | {"rows": []},
            orig | {"source_statuses": orig["source_statuses"] | {"mobile_fuel": "absent"}},
            orig | {"source_statuses": orig["source_statuses"] | {"purchased_heat": "present"}},
            orig | {"source_statuses": orig["source_statuses"] | {"exported_heat": "unknown"}},
        ))
        for index, case in enumerate(variants):
            with self.subTest(index=index), self.assertRaises(ValueError):
                calculate_transport_enterprise(case)

    def test_cannot_count_one_activity_using_two_fuel_methods(self):
        a = activity("柴油车队 A", "mobile_fuel", "measured_mass", mass=2, lhv=40, factor=".07")
        b = activity(" 柴油车队 A ", "mobile_fuel", "solid_liquid_stock", purchased=3, opening=0, closing=1, sold=0, lhv=40, factor=".07")
        with self.assertRaises(ValueError):
            calculate_transport_enterprise(payload(a, b))
        with self.assertRaises(ValueError):
            calculate_transport_enterprise(payload(a | {"activity_id": ""}))

    def test_transport_subtype_limits_and_incompatible_fields(self):
        modes = [
            ("public_bus", "freight_turnover_liquid"), ("road_freight", "fleet_distance_liquid"),
            ("rail", "road_urea"), ("rail", "passenger_turnover_gas"),
        ]
        for mode, method in modes:
            source = "road_scr" if method == "road_urea" else "mobile_fuel"
            with self.subTest(mode=mode, method=method):
                self.assertNotIn(method, [m.key for m in methods_for(source, [mode])])
                with self.assertRaises(ValueError):
                    calculate_transport_enterprise(payload(activity("车辆", source, method), modes=(mode,)))
        orig = activity("出租", "mobile_fuel", "fleet_distance_liquid", distance=10000, intensity=8, density=".8", lhv=40, factor=".07")
        actual = calculate_transport_enterprise(payload(orig, modes=("taxi",)))
        self.assertEqual(Decimal(actual["total_tco2e"]), Decimal("1.792"))
        orig["values"]["volume"] = "8"
        with self.assertRaises(ValueError):
            calculate_transport_enterprise(payload(orig, modes=("taxi",)))

    def test_excluded_biomass_zero_and_unknown_values_are_distinct(self):
        result = calculate_transport_enterprise(payload(activity("生物燃料", "mobile_fuel", "pure_biomass")))
        self.assertEqual(Decimal(result["total_tco2e"]), 0)
        self.assertEqual(result["lines"][0]["source"], "mobile_fuel")
        with self.assertRaises(ValueError):
            calculate_transport_enterprise(payload(activity("来源未知", "mobile_fuel", "mixed_mass", mass=1, lhv=20, factor=".1")))

    def test_export_and_negative_balance_are_not_clipped(self):
        case = payload(activity("购电", "purchased_power", "metered", energy=1, factor=".5"),
                       activity("输出电", "exported_power", "metered", energy=5, factor=".5"))
        self.assertEqual(Decimal(calculate_transport_enterprise(case)["total_tco2e"]), -2)

    def test_does_not_require_source_documents_for_sufficient_values(self):
        case = payload(activity("站场锅炉", "stationary_fuel", "measured_mass", mass=2, lhv=30, factor=".05"))
        self.assertEqual(Decimal(calculate_transport_enterprise(case)["total_tco2e"]), 3)


    def test_desktop_form_to_enterprise_and_blank_rows(self):
        header = dict(year="2025", enterprise_name="宁夏样例", scope_confirmed="是", transport_modes="道路货运",
                      has_other_standard_emissions="否", absent_sources="固定源燃料、购入热力、输出电力、输出热力")
        tables = {
            "measured_mass": [dict(activity_id="货车柴油 A", source="移动源燃料", mass="2", lhv="40", factor=".07"), {}],
            "road_urea": [dict(activity_id="车用尿素 A", additive_kg="1200", purity="25")],
            "power_metered": [dict(activity_id="充电表 A", direction="购入", energy="3", factor=".4")],
        }
        adapted = prepare_enterprise(header, tables)
        self.assertEqual(Decimal(calculate_transport_enterprise(adapted)["total_tco2e"]), Decimal("7.02"))
        self.assertEqual(len(adapted["rows"]), 3)
        for values in (header | {"absent_sources": ""}, header | {"has_other_standard_emissions": ""},
                       header | {"transport_modes": "水运"}, header | {"absent_sources": "无、固定源燃料"}):
            with self.subTest(header=values), self.assertRaises(ValueError):
                calculate_transport_enterprise(prepare_enterprise(values, tables))
        with self.assertRaises(ValueError):
            calculate_transport_enterprise(prepare_enterprise(header, tables | {"road_urea": []}))
        with self.assertRaises(ValueError):
            calculate_transport_enterprise(prepare_enterprise(header, tables | {"road_urea": [dict(activity_id="漏填尿素")] }))

    def test_adapter_all_energy_directions_and_explicit_zero(self):
        header = dict(year=2026, scope_confirmed=True, transport_modes="城市公共汽电车、铁路",
                      has_other_standard_emissions=False, absent_sources="移动源燃料、固定源燃料、道路车辆尿素")
        tables = {
            "power_metered": [dict(activity_id="买电", direction="购入", energy="3", factor=".4"),
                              dict(activity_id="卖电", direction="输出", energy="0", factor=".1")],
            "heat_hot_water": [dict(activity_id="买热", direction="购入", quantity="10", temperature="70", factor=".1")],
            "heat_steam_known": [dict(activity_id="卖热", direction="输出", quantity="4", enthalpy="2583.74", factor=".1")],
        }
        actual = calculate_transport_enterprise(prepare_enterprise(header, tables))
        self.assertEqual(Decimal(actual["total_tco2e"]), Decimal(".40934"))
        for key, supplied in tables.items():
            self.assertEqual(set(supplied[0]), {k for k, _, _ in FORM_SPEC["tables"][key][1]})

    def test_steam_snapshot_freezes_the_adopted_enthalpy_and_property_backend(self):
        case = payload(activity("外供蒸汽", "exported_heat", "steam_superheated",
                                quantity="1", pressure="1", temperature="210", factor=".1"))
        actual = calculate_transport_enterprise(case)
        self.assertLess(abs(Decimal(actual["total_tco2e"]) - Decimal("-.27685")), Decimal(".00001"))
        adopted = [p for p in actual["parameter_snapshots"] if p["key"] == "if97_enthalpy"]
        self.assertEqual(len(adopted), 1)
        self.assertEqual(adopted[0]["unit"], "kJ/kg")
        self.assertEqual(adopted[0]["version"], "8.0.0")
        self.assertTrue(adopted[0]["revision"])
        self.assertEqual(adopted[0]["activity_id"], "外供蒸汽")
        self.assertLess(abs(Decimal(adopted[0]["value"]) - Decimal("2852.2")), Decimal(".01"))
        case["rows"][0]["values"]["temperature"] = "30"
        with self.assertRaises(ValueError):
            calculate_transport_enterprise(case)

    def test_freight_and_taxi_inventory_and_estimation_are_equivalent_for_known_measurements(self):
        cases = (
            ("solid_liquid_stock", dict(purchased=5, opening=2, closing=2, sold=1, lhv=30, factor=".1"), "12"),
            ("gas_stock", dict(purchased=5, opening=2, closing=2, sold=1, lhv=250, factor=".1"), "100"),
            ("mixed_gas", dict(volume=4, fossil_pct=25, lhv=250, factor=".1"), "25"),
            ("freight_turnover_liquid", dict(turnover=50, intensity=2, lhv=30, factor=".1"), ".3"),
            ("passenger_turnover_gas", dict(turnover=50, intensity=2, lhv=250, factor=".1"), ".25"),
            ("fleet_distance_gas", dict(distance=10000, intensity=8, lhv=250, factor=".1"), "2"),
        )
        for method, values, expected in cases:
            with self.subTest(method=method):
                case = payload(activity("样例", "mobile_fuel", method, **values), modes=("taxi","road_passenger","road_freight"))
                self.assertEqual(Decimal(calculate_transport_enterprise(case)["total_tco2e"]), Decimal(expected))
