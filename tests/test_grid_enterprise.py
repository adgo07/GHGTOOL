"""Enterprise-level GB/T 32151.2 checks independent of repositories or Qt."""
from copy import deepcopy
from decimal import Decimal, localcontext
import json
import unittest

from packages.standards.grid_enterprise import (
    FORM_SPEC, calculate_grid_enterprise, prepare_enterprise,
)
from tests.grid_enterprise_fixture import example_payload


class GridEnterpriseTests(unittest.TestCase):
    def test_two_gases_four_directions_and_fixed_standard_gwp(self):
        raw = example_payload()
        before = deepcopy(raw)
        result = calculate_grid_enterprise(raw)
        self.assertEqual(raw, before)
        self.assertEqual(Decimal(result["total_tco2e"]), Decimal("105.6"))
        self.assertEqual(
            [Decimal(line["amount"]) for line in result["lines"]],
            [Decimal("95.6"), Decimal("10")],
        )
        self.assertEqual({line["unit"] for line in result["lines"]}, {"tCO₂e"})
        snap = {row["key"]: row for row in result["parameter_snapshots"]}
        self.assertEqual(Decimal(snap["sf6_gwp"]["value"]), 23900)
        self.assertEqual(Decimal(snap["co2_gwp"]["value"]), 1)
        self.assertEqual(Decimal(snap["electricity_factor"]["value"]), Decimal(".25"))
        self.assertEqual(Decimal(result["trace"]["released_sf6_kg"]), 4)
        self.assertEqual(Decimal(result["trace"]["supply_mwh"]), 1050)
        self.assertEqual(Decimal(result["trace"]["loss_mwh"]), 40)
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_explicit_no_devices_means_zero_not_missing_energy(self):
        raw = example_payload()
        raw["sf6_events"] = []
        raw["no_sf6_events"] = True
        self.assertEqual(Decimal(calculate_grid_enterprise(raw)["total_tco2e"]), 10)
        del raw["imports_mwh"]
        with self.assertRaises(ValueError):
            calculate_grid_enterprise(raw)
        raw["imports_mwh"] = "0"
        self.assertEqual(Decimal(calculate_grid_enterprise(raw)["trace"]["loss_mwh"]), -80)

    def test_zero_and_mixed_event_statuses_are_not_conflated(self):
        for events, empty in [(False, False), (True, True)]:
            with self.subTest(events=events, empty=empty):
                raw = example_payload()
                if not events:
                    raw["sf6_events"] = []
                raw["no_sf6_events"] = empty
                with self.assertRaises(ValueError):
                    calculate_grid_enterprise(raw)

    def test_repeated_device_and_distinct_occurrences(self):
        raw = example_payload()
        row = dict(raw["sf6_events"][0], event_id="repair-again")
        raw["sf6_events"].append(row)
        second = calculate_grid_enterprise(raw)
        self.assertGreater(Decimal(second["total_tco2e"]), Decimal("105.6"))
        raw["sf6_events"][-1]["event_id"] = raw["sf6_events"][0]["event_id"]
        with self.assertRaises(ValueError):
            calculate_grid_enterprise(raw)

    def test_signed_inconsistencies_are_visible_and_kept(self):
        raw = example_payload()
        raw["sales_mwh"] = "1060"
        raw["sf6_events"][0]["recovered_kg"] = "120"
        result = calculate_grid_enterprise(raw)
        self.assertEqual(Decimal(result["trace"]["loss_mwh"]), -10)
        self.assertLess(Decimal(result["trace"]["released_sf6_kg"]), 0)
        self.assertGreaterEqual(len(result["warnings"]), 2)

    def test_manual_source_optional_but_factor_required(self):
        raw = example_payload()
        raw["electricity_factor"] = {"value": ".25"}
        current = calculate_grid_enterprise(raw)
        self.assertEqual(Decimal(current["total_tco2e"]), Decimal("105.6"))
        raw["electricity_factor"]["source"] = "企业测试台账"
        current2 = calculate_grid_enterprise(raw)
        self.assertEqual(current["total_tco2e"], current2["total_tco2e"])
        self.assertNotEqual(current["parameter_snapshots"], current2["parameter_snapshots"])
        raw["electricity_factor"] = {}
        with self.assertRaises(ValueError):
            calculate_grid_enterprise(raw)

    def test_invalid_scope_activity_and_nominal_units_are_rejected(self):
        for key, value in (("year", "20.25"), ("province", ""), ("scope_confirmed", False),
                           ("no_sf6_events","false"), ("imports_mwh", "1kWh"), ("sales_mwh", "-1"),
                           ("on_grid_mwh", float("nan")), ("sf6_events", None)):
            with self.subTest(key=key):
                raw = example_payload()
                raw[key] = value
                with self.assertRaises(ValueError):
                    calculate_grid_enterprise(raw)
        for key,value in (("event_id",""),("kind","INSTALL"),("equipment",""),("capacity_kg","-1"),
                          ("recovered_kg",None)):
            with self.subTest(field=key):
                raw = example_payload()
                raw["sf6_events"][0][key] = value
                with self.assertRaises(ValueError):
                    calculate_grid_enterprise(raw)

    def test_snapshots_and_numeric_context_are_independent(self):
        raw = example_payload()
        raw["electricity_factor"]["value"] = "0.2500000000000000000000001"
        with localcontext() as context:
            context.prec = 3
            first = calculate_grid_enterprise(raw)
        self.assertEqual(Decimal(first["total_tco2e"]), Decimal("105.600000000000000000000004"))
        raw["sf6_events"][0]["capacity_kg"] = "0"
        self.assertNotEqual(raw["sf6_events"][0]["capacity_kg"], first["input_snapshot"]["sf6_events"][0]["capacity_kg"])

    def test_form_and_excel_adapter_use_the_same_canonical_input(self):
        header = dict(enterprise_name="示例", year=2025, province="宁夏", scope_confirmed=True,
                      on_grid_mwh=1000, imports_mwh=120, exports_mwh=70, sales_mwh=1010,
                      electricity_factor=".25", factor_source="示例因子")
        tables = {"retirements":[dict(equipment="A",capacity_kg=100,recovered_kg=97)],
                  "repairs":[dict(equipment="B",capacity_kg=50,recovered_kg=49)]}
        self.assertEqual(set(FORM_SPEC["tables"]),set(tables))
        raw = prepare_enterprise(header,tables)
        self.assertEqual(Decimal(calculate_grid_enterprise(raw)["total_tco2e"]),Decimal("105.6"))
        self.assertFalse(raw["no_sf6_events"])
        self.assertTrue(prepare_enterprise(header,{"retirements":[],"repairs":[]})["no_sf6_events"])
        with self.assertRaises(ValueError):
            calculate_grid_enterprise(prepare_enterprise(dict(header, scope_confirmed=False),{}))
        with self.assertRaises(ValueError):
            prepare_enterprise(header,{"other_sector":[]})
