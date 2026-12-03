"""发电标准企业层独立混合算例、数据入口、参数冻结及失败分支。"""
from copy import deepcopy
from decimal import Decimal, localcontext
import json
from pathlib import Path
import unittest

from packages.standards.industry_power_enterprise import FORM_SPEC, calculate_power_enterprise, prepare_enterprise


class PowerEnterpriseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "conformance/carbon_accounting/power_enterprise_case.json"
        case = json.loads(path.read_text(encoding="utf-8"))
        cls.case = case["payload"]
        cls.expected = case["expected"]

    def evaluate(self, **changes):
        return calculate_power_enterprise(deepcopy(self.case) | changes)

    def test_raw_inputs_to_expected_lines_and_full_total(self):
        saved = self.evaluate()
        self.assertEqual(saved["standard_id"], "gbt_32151_1_2015")
        self.assertEqual(saved["standard_version"], "2015")
        self.assertTrue(saved["algorithm_version"])
        self.assertEqual(saved["year"], 2025)
        self.assertEqual(Decimal(saved["total_tco2e"]), Decimal("181.565920"))
        self.assertEqual({s["id"]: Decimal(s["amount"]) for s in saved["lines"]},
                         {k: Decimal(v) for k, v in self.expected["line_amounts_tco2"].items()})
        self.assertTrue(all(s["unit"] == "tCO₂" and s["label"] for s in saved["lines"]))
        self.assertEqual({k: Decimal(v) for k, v in saved["subtotals"].items()},
                         {k: Decimal(v) for k, v in self.expected["subtotal_tco2"].items()})
        self.assertTrue(any("其他" in msg or "兼营" in msg for msg in saved["warnings"]))

    def test_fuel_kind_and_table_b1_are_checked_before_calculation(self):
        oil, gas = self.case["fuel"][1:]
        for broken in (oil | {"oxidation_pct": "100"}, gas | {"carbon_per_gj": "0.0125"},
                       gas | {"fuel_kind": "柴油"}, oil | {"fuel_kind": ""}):
            with self.subTest(broken=broken), self.assertRaisesRegex(ValueError, "表 B.1"):
                self.evaluate(fuel=[broken])
        report = self.evaluate(fuel=[dict((k, v) for k, v in gas.items() if k not in ("oxidation_pct", "carbon_per_gj"))])
        factor = next(p for p in report["parameter_snapshots"] if p["key"] == "oxidation_pct")
        self.assertEqual(factor["value"], "99")
        self.assertIn("表 B.1", factor["source"])

    def test_measurement_snapshots_freeze_input_and_adopted_coal_parameters(self):
        payload = deepcopy(self.case)
        saved = calculate_power_enterprise(payload)
        payload["fuel"][0]["months"][1]["element_pct"] = "93"
        self.assertEqual(saved["input_snapshot"]["fuel"][0]["months"][1]["element_pct"], "60")
        adopted = {s["key"]: s for s in saved["parameter_snapshots"] if s["line_id"] == "coal-a"}
        for key, value in (("ncv", "25"), ("carbon_per_gj", ".024"), ("oxidation_pct", "97.5")):
            self.assertEqual(Decimal(adopted[key]["value"]), Decimal(value))
            self.assertTrue(adopted[key]["label"] and adopted[key]["unit"])
            self.assertEqual(adopted[key]["method"], "计算")
        regional = [s for s in saved["parameter_snapshots"] if s["line_id"] == "grid-b" and s["key"] == "factor"]
        self.assertEqual(len(regional), 1)
        self.assertEqual(regional[0]["region"], "西北")

    def test_paperwork_optional_and_sales_or_other_boundary_does_not_change_total(self):
        bare = deepcopy(self.case)
        for rows in ("fuel", "purchased_power", "desulfurization"):
            for row in bare[rows]:
                row.pop("source_note", None)
        bare.pop("sold_power_mwh")
        bare.pop("other_activity_note")
        baseline = calculate_power_enterprise(bare)
        self.assertEqual(Decimal(baseline["total_tco2e"]), Decimal("181.565920"))
        self.assertEqual(Decimal(self.evaluate(sold_power_mwh="99000")["total_tco2e"]), Decimal("181.565920"))

    def test_explicit_zeros_and_empty_groups_differ_from_omitted_or_unknown(self):
        self.assertEqual(Decimal(self.evaluate(fuel=[], purchased_power=[], desulfurization=[])["total_tco2e"]), 0)
        row = deepcopy(self.case["purchased_power"][0]) | {"quantity": "0"}
        self.assertEqual(Decimal(self.evaluate(fuel=[], purchased_power=[row], desulfurization=[])["total_tco2e"]), 0)
        broken = deepcopy(self.case)
        del broken["desulfurization"]
        with self.assertRaises(ValueError):
            calculate_power_enterprise(broken)
        for patch in ({"scope_confirmed": False}, {"unknown": []}, {"fuel": None}, {"year": "2025.2"},
                      {"purchased_power": [{"id": "a", "label": "买电", "quantity": "10", "factor": "-1", "region": "西北"}]}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.evaluate(**patch)

    def test_duplicate_ids_or_months_or_mixed_methods_rejected(self):
        coal, annual, _ = deepcopy(self.case["fuel"])
        for broken in (coal | {"months": [coal["months"][0]] * 2}, coal | {"months": []},
                       coal | {"months": [coal["months"][0] | {"month": 13}]},
                       coal | {"months": [coal["months"][0] | {"ncv": 0}]},
                       coal | {"months": [coal["months"][0] | {"element_pct": 101}]},
                       coal | {"oxidation_pct": 98}, coal | {"collection_pct": 0},
                       annual | {"method": "biomass"}, annual | {"months": []}, annual | {"quantity": "NaN"}):
            with self.subTest(broken=broken), self.assertRaises(ValueError):
                self.evaluate(fuel=[broken])
        with self.assertRaises(ValueError):
            self.evaluate(fuel=[annual, deepcopy(annual)])
        with self.assertRaises(ValueError):
            self.evaluate(fuel=[annual | {"id": "grid-a"}])

    def test_monthly_path_can_apply_explicit_oxidation_when_ash_unavailable(self):
        row = deepcopy(self.case["fuel"][0])
        for key in ("slag_t", "slag_pct", "fly_ash_t", "fly_ash_pct", "collection_pct"):
            del row[key]
        row["oxidation_pct"] = "97.5"
        saved = self.evaluate(fuel=[row], purchased_power=[], desulfurization=[])
        self.assertEqual(Decimal(saved["total_tco2e"]), Decimal("85.8"))
        ox = next(s for s in saved["parameter_snapshots"] if s["key"] == "oxidation_pct")
        self.assertEqual(ox["method"], "录入")

    def test_enterprise_is_independent_of_decimal_context_and_input_order(self):
        with localcontext() as caller:
            caller.prec = 3
            saved = self.evaluate(fuel=list(reversed(deepcopy(self.case["fuel"]))))
        self.assertEqual(Decimal(saved["total_tco2e"]), Decimal("181.565920"))

    def test_flat_gui_or_excel_rows_build_same_canonical_result(self):
        original = deepcopy(self.case)
        coal, oil, gas = original["fuel"]
        month_rows = [dict(fuel_id=coal["id"], **m) for m in coal.pop("months")]
        coal.pop("method")
        oil.pop("method")
        gas.pop("method")
        tables = {"annual_solid": [oil], "annual_gas": [gas], "measured_coal": [coal], "coal_months": month_rows,
                  "desulfurization": original["desulfurization"], "purchased_power": original["purchased_power"]}
        header = {k: v for k, v in original.items() if k not in ("fuel","desulfurization","purchased_power")}
        self.assertEqual(set(FORM_SPEC["tables"]), set(tables) | {"coal_days"})
        canonical = prepare_enterprise(header, tables)
        a = calculate_power_enterprise(canonical)
        b = self.evaluate()
        self.assertEqual(Decimal(a["total_tco2e"]), Decimal(b["total_tco2e"]))
        self.assertEqual({line["id"]: line["amount"] for line in a["lines"]}, {line["id"]: line["amount"] for line in b["lines"]})
        bad = deepcopy(tables)
        bad["coal_months"][0]["fuel_id"] = "typo"
        with self.assertRaises(ValueError):
            prepare_enterprise(header, bad)


    def test_daily_weighted_heat_and_monthly_composite_sample_are_distinct(self):
        fuel = deepcopy(self.case["fuel"][0])
        for field in ("slag_t", "slag_pct", "fly_ash_t", "fly_ash_pct", "collection_pct"):
            del fuel[field]
        fuel["oxidation_pct"] = "97.5"
        m1, m2 = fuel["months"]
        m1.pop("quantity")
        m1.pop("ncv")
        # January 20 t, 400 GJ; the composite lab sample has a DIFFERENT 24 GJ/t.
        m1.update(days=[{"date":"2025-01-01","quantity":5,"ncv":14},
                        {"date":"2025-01-09","quantity":15,"ncv":22}], sample_ncv=24)
        m2["sample_ncv"] = 25
        fuel["months"].append({"month": 3, "quantity": 0})
        saved = self.evaluate(fuel=[fuel], purchased_power=[], desulfurization=[])
        # 400*.6/24 + 600*.6/25 = 24.4 tC; at 97.5% oxidation -> 87.23 tCO2.
        self.assertEqual(Decimal(saved["total_tco2e"]), Decimal("87.23"))
        self.assertEqual(saved["total_unit"], "tCO₂")
        self.assertTrue(any(p["key"]=="m01_sample_ncv" and Decimal(p["value"])==24 for p in saved["parameter_snapshots"]))
        for extra in ({"date":"2024-01-02","quantity":3,"ncv":20},
                      {"date":"2025-01-01","quantity":2,"ncv":20},
                      {"date":"2025-01-32","quantity":1,"ncv":20}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                changed=deepcopy(fuel)
                changed["months"][0]["days"].append(extra)
                self.evaluate(fuel=[changed])

    def test_flat_daily_rows_or_monthly_totals_with_orphans_or_simultaneous_methods(self):
        header={"year":"2025","scope_confirmed":"是"}
        tables={"measured_coal":[{"oxidation_pct":"100"}],
                "coal_months":[{"month":6,"element_pct":60,"sample_ncv":24}],
                "coal_days":[{"date":"2025-06-03","quantity":10,"ncv":24}]}
        r=calculate_power_enterprise(prepare_enterprise(header,tables))
        self.assertEqual(Decimal(r["total_tco2e"]),22)
        for patch in ({"coal_days":[{"date":"2025-07-02","quantity":10,"ncv":24}]},
                      {"coal_months":[{"month":6,"quantity":10,"ncv":24,"element_pct":60}]}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                calculate_power_enterprise(prepare_enterprise(header,tables|patch))
