"""Require the same independent annual vectors for source and packaged diagnostics."""
import json
from decimal import Decimal
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.standalone_industry_probe import ASSETS, verify_industries
from scripts import standalone_entry
from packages.application.enterprise_accounting import EnterpriseCalculator, EnterpriseInput, INDUSTRIES
from packages.standards.national_default_factors import _load_asset


CASES = Path(__file__).resolve().parents[1] / "conformance" / "regional"


class StandaloneIndustryProbeTests(unittest.TestCase):
    def test_each_dynamic_implementation_and_packaged_parameter_is_exercised(self):
        report = verify_industries(CASES)
        self.assertEqual(set(report["results"]), set(INDUSTRIES))
        self.assertEqual(len(report["results"]), 51)
        self.assertEqual(sum(item["status"] == "COMPLETED" for item in report["results"].values()), 50)
        self.assertEqual(sum("source_guard" in item for item in report["results"].values()), 19)
        self.assertEqual({sid for sid, item in report["results"].items() if item["status"] == "AWAITING_VERIFIED_POSITIVE"},
                         {"gbt_32151_2_2015"})
        self.assertEqual(set(report["assets"]), set(ASSETS))
        for proof in report["assets"].values():
            self.assertEqual(len(proof["sha256"]), 64)

    def test_fixture_coverage_and_independent_total_are_required(self):
        with self.assertRaisesRegex(ValueError, "清单"):
            verify_industries(CASES / "missing")
        original = Path.read_text
        def wrong_total(path, *args, **kwargs):
            raw = original(path, *args, **kwargs)
            if path.parent != CASES or not path.name.endswith("_enterprise_forms.json"):
                return raw
            data = json.loads(raw)
            if "gbt_32151_11_2026" in data:
                data["gbt_32151_11_2026"]["expected"] = "-999"
            return json.dumps(data)
        with patch.object(Path, "read_text", wrong_total), self.assertRaisesRegex(ValueError, "独立预期"):
            verify_industries(CASES)

    def test_grid_loss_resolves_an_isolated_regional_supply_binding(self):
        standard = "gbt_32151_2_2015"
        case = json.loads((CASES / "energy_enterprise_forms.json").read_text(encoding="utf-8"))[standard]
        entry = {
            "verification_id": "test.grid.supply.2025", "factor_id": "test.grid.supply",
            "value": "0.283", "unit": "tCO₂e/MWh", "source_id": "test.grid", "source_version": "test.1",
            "source_url": "https://example.invalid/supply-factor", "source_location": "合成测试表区域年平均供电一行",
            "factor_year": 2025, "applicability": "仅在模拟场景适用于该标准的 2025 年输配损失",
        }
        binding = {
            "verification_id": entry["verification_id"], "standard_id": standard,
            "role": "header.electricity_factor", "subject_id": "electricity", "direction": None,
            "region": "西北", "valid_from": "2025-01-01", "valid_to": "2025-12-31",
            "value": entry["value"], "unit": entry["unit"], "applicability_evidence": "测试定义的版次、地域和年份",
        }
        asset = _load_asset(json.dumps({"asset_version": "test.1", "entries": [entry], "bindings": [binding]}))
        calculator = EnterpriseCalculator(standard)
        header = case["header"] | {
            "electricity_factor": "", "factor_source": "", "factor_region": "西北", "electricity_factor_factor_basis": "国家库",
        }
        with patch("packages.standards.national_default_factors._bindings", return_value=asset):
            outcome = calculator.calculate(EnterpriseInput.make(standard, "test.grid", header, case["tables"]))
            self.assertTrue(outcome.successful, outcome.problems)
            self.assertEqual(outcome.result.total_amount, Decimal("106.92"))
            factor, = [item for item in outcome.parameter_snapshots if item.factor_id == entry["factor_id"]]
            self.assertEqual(factor.factor_year, 2025)
            for change in ({"factor_region": "东北"}, {"year": "2024"}, {"electricity_factor": "0.25"}):
                with self.subTest(change=change):
                    value = EnterpriseInput.make(standard, "test.grid", header | change, case["tables"])
                    self.assertTrue(calculator.calculate(value).blocked)

    def test_probe_requires_external_test_input_and_exclusive_output(self):
        for arguments in (["--probe-industries", "result.json"],
                          ["--probe-images", "result.json", "--industry-cases", str(CASES)]):
            with self.subTest(args=arguments), patch("sys.argv", ["app", *arguments]), self.assertRaises(SystemExit):
                standalone_entry.entry()
