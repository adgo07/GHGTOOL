"""Require the same independent annual vectors for source and packaged diagnostics."""
import json
from datetime import datetime
from decimal import Decimal, Inexact, ROUND_DOWN, localcontext
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.standalone_industry_probe import ASSETS, verify_industries
from scripts import standalone_entry
from packages.application.enterprise_accounting import EnterpriseCalculator, EnterpriseInput
from packages.application.enterprise_registry import INDUSTRIES


CASES = Path(__file__).resolve().parents[1] / "conformance" / "regional"


class StandaloneIndustryProbeTests(unittest.TestCase):
    def test_each_dynamic_implementation_and_packaged_parameter_is_exercised(self):
        report = verify_industries(CASES)
        self.assertEqual(set(report["results"]), set(INDUSTRIES))
        self.assertEqual(len(report["results"]), 51)
        self.assertEqual(sum(item["status"] == "COMPLETED" for item in report["results"].values()), 51)
        self.assertEqual(sum("source_guard" in item for item in report["results"].values()), 19)
        self.assertEqual(set(report["assets"]), set(ASSETS))
        for proof in report["assets"].values():
            self.assertEqual(len(proof["sha256"]), 64)

    def test_annual_totals_units_and_source_guards_ignore_caller_context(self):
        expected = verify_industries(CASES)
        with localcontext() as ambient:
            ambient.prec = 3
            ambient.rounding = ROUND_DOWN
            ambient.Emax = 2
            ambient.traps[Inexact] = True
            self.assertEqual(verify_industries(CASES), expected)
            self.assertEqual((ambient.prec, ambient.rounding, ambient.Emax), (3, ROUND_DOWN, 2))
            self.assertTrue(ambient.traps[Inexact])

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

    def test_grid_loss_resolves_the_official_same_year_regional_supply_binding(self):
        standard = "gbt_32151_2_2015"
        case = json.loads((CASES / "energy_enterprise_forms.json").read_text(encoding="utf-8"))[standard]
        calculator = EnterpriseCalculator(standard)
        header = case["header"] | {
            "year": "2022", "province": "宁夏回族自治区", "electricity_factor": "",
            "factor_source": "", "electricity_factor_factor_basis": "国家库",
        }
        def calculate(time, **changes):
            value = EnterpriseInput.make(standard, "test.grid", header | changes, case["tables"])
            return calculator.calculate(value, calculated_at=datetime.fromisoformat(time))

        as_of = "2025-01-10T00:00:00+08:00"
        outcome = calculate(as_of)
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("119.0280"))
        self.assertEqual(next(line.amount for line in outcome.result.lines if line.emission_source_id == "grid_loss"),
                         Decimal("23.4280"))
        factor_id = "ncsc-2025-elec-2022-region-northwest"
        factor, = [item for item in outcome.parameter_snapshots if item.factor_id == factor_id]
        self.assertEqual(factor.factor_year, 2022)
        self.assertEqual(factor.unit_used, "tCO₂/MWh")
        provenance = json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
        source, = [item for item in provenance if item.get("verification_id") == factor_id]
        self.assertEqual(source["original_unit"], "kgCO₂/kWh")

        self.assertTrue(calculate("2025-01-09T23:59:59+08:00").blocked)
        self.assertEqual(calculate(as_of, year="2021").result.total_amount, Decimal("119.404"))
        self.assertTrue(calculate("2026-02-28T23:59:59+08:00", year="2023").blocked)
        release_2026 = "2026-03-01T00:00:00+08:00"
        current = calculate(release_2026, year="2023")
        self.assertTrue(current.successful, current.problems)
        self.assertEqual(current.result.total_amount, Decimal("117.7720"))
        self.assertEqual(calculate(release_2026).result.total_amount, Decimal("119.0280"))
        for change in (
            {"province": "宁夏", "factor_region": "东北"}, {"province": "四川", "factor_region": "西南"},
            {"province": "河南", "factor_region": "华中"}, {"province": "内蒙古"},
            {"year": "2024"}, {"electricity_factor": "0.25"},
            {"electricity_factor_factor_basis": "国家库：ncsc-2025-elec-2021-region-northwest"},
            {"electricity_factor_factor_basis": "国家库：ncsc-2025-elec-2022-national-average"},
            {"electricity_factor_factor_basis": "国家库：ncsc-2025-elec-2022-province-ningxia"},
        ):
            with self.subTest(change=change):
                self.assertTrue(calculate(as_of, **change).blocked)

    def test_probe_requires_external_test_input_and_exclusive_output(self):
        for arguments in (["--probe-industries", "result.json"],
                          ["--probe-images", "result.json", "--industry-cases", str(CASES)]):
            with self.subTest(args=arguments), patch("sys.argv", ["app", *arguments]), self.assertRaises(SystemExit):
                standalone_entry.entry()
