"""Annual source and unit evidence for all 51 annual industry workflows from the current domain examples."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from packages.application.enterprise_accounting import EnterpriseCalculator, EnterpriseInput, industry_module
from packages.application.enterprise_registry import INDUSTRIES
from packages.application.formal_accounting import FormalAccountingUseCase
from packages.persistence import SQLiteRecordRepository
from tests.annual_source_fixture import reviewed_test_input, isolated_source_bindings

CASES = Path(__file__).resolve().parents[1] / "conformance" / "regional"
CO2_TOTALS = {1, 3, 6, 7, 8, 9, 13, 14, 15, 18, 19, 21, 28, 30, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 51, 52, 54}


def fixtures():
    result = {}
    for path in CASES.glob("*_enterprise_forms.json"):
        result.update(json.loads(path.read_text(encoding="utf-8-sig")))
    return result


def calculate(sid, example):
    module = industry_module(sid)
    payload = module.prepare_enterprise(example["header"], example["tables"])
    return getattr(module, INDUSTRIES[sid][2])(payload)


class AnnualOutputIdentityTests(unittest.TestCase):
    def test_numeric_trace_identifies_the_formal_profile_in_results_and_sqlite(self):
        cases = fixtures()
        for sid, example in cases.items():
            with self.subTest(sid=sid):
                example, bindings = reviewed_test_input(sid, example, industry_module(sid).FORM_SPEC)
                value = EnterpriseInput.make(sid, "unit.numeric-audit", example["header"], example["tables"])
                with isolated_source_bindings(bindings):
                    outcome = EnterpriseCalculator(sid).calculate(value)
                self.assertTrue(outcome.successful, outcome.problems)
                trace = json.loads(outcome.evidence.trace_snapshot_json)
                self.assertEqual(trace["numeric_contract_version"], "v1")
                self.assertEqual(trace["numeric_profile_id"], "GHGTOOL_CARBON_DECIMAL40_CURRENT")
                self.assertEqual(trace["algorithm_version"], outcome.result.algorithm_version)

        with TemporaryDirectory() as directory:
            database = Path(directory) / "records.sqlite"
            repo = SQLiteRecordRepository(database)
            sid = "gbt_32151_39_2025"
            example, bindings = reviewed_test_input(sid, cases[sid], industry_module(sid).FORM_SPEC)
            value = EnterpriseInput.make(sid, "unit.numeric-audit", example["header"], example["tables"])
            with isolated_source_bindings(bindings):
                outcome = FormalAccountingUseCase(EnterpriseCalculator(sid), repo).calculate(value)
            self.assertIsNotNone(outcome.record)
            reopened = SQLiteRecordRepository(database)
            record = reopened.get(outcome.record.record_id)
            trace = reopened.get_trace_snapshot(record.record_id)
            self.assertEqual(trace["numeric_contract_version"], "v1")
            self.assertEqual(trace["numeric_profile_id"], "GHGTOOL_CARBON_DECIMAL40_CURRENT")
            self.assertEqual(trace["algorithm_version"], record.algorithm_version)

    def test_source_unit_and_unique_keys_for_all_independent_examples(self):
        cases = fixtures()
        self.assertEqual(set(cases), set(INDUSTRIES))
        for sid, example in cases.items():
            with self.subTest(sid=sid):
                annual = calculate(sid, example)
                part = int(sid.split("_")[2])
                self.assertEqual(annual["total_unit"], "tCO₂" if part in CO2_TOTALS else "tCO₂e")
                self.assertEqual(Decimal(annual["total_tco2e"]), Decimal(example["expected"]))
                lines = annual["lines"]
                self.assertEqual(len({line["line_key"] for line in lines}), len(lines))
                for line in lines:
                    self.assertTrue(line["clause"].strip())
                    self.assertTrue(line["source_key"].isascii())
                    self.assertIn(line["gas_id"], {"CO2", "SF6", "CH4", "N2O", "CO2e"})
                    if part in CO2_TOTALS:
                        self.assertEqual((line["gas_id"], line["unit"]), ("CO2", "tCO₂"))
                    if part in (10, 16):
                        self.assertEqual(line['unit'], 'tCO₂e')
                    if part in (11, 22, 23, 25):
                        self.assertEqual(line['unit'], 'tCO₂' if line['gas_id'] == 'CO2' else 'tCO₂e')
                if part == 2:
                    self.assertEqual({r["gas_id"] for r in lines}, {"SF6", "CO2"})

    def test_explicit_repeated_activities_remain_distinct_after_reordering(self):
        sid = "gbt_32151_15_2023"
        form = deepcopy(fixtures()[sid])
        table = next(k for k in ("fuel_mass", "fuel_gas", "fuel_energy") if form["tables"].get(k))
        rows = form["tables"][table]
        rows.append(dict(rows[0], flow_id="另一个相同用量批次"))
        def identified():
            return {r["activity_id"]: (r["line_key"], r["source_key"]) for r in calculate(sid, form)["lines"] if r["source_key"] == table}
        first = identified()
        rows.reverse()
        self.assertEqual(first, identified())
        self.assertEqual(len(set(first.values())), len(rows))


    def test_zero_measurement_missing_factor_and_no_source_remain_distinct(self):
        sid = "gbt_32151_15_2023"
        form = {"header": {"year": "2026", "scope_confirmed": True}, "tables": {}}
        empty = calculate(sid, form)
        self.assertEqual(empty["lines"], [])
        self.assertEqual(Decimal(empty["total_tco2e"]), Decimal(0))
        meter = {"flow_id": "电表", "amount": "0", "factor": "0.5"}
        form["tables"]["power_in"] = [meter]
        zero = calculate(sid, form)["lines"]
        self.assertEqual(len(zero), 1)
        self.assertEqual(Decimal(zero[0]["amount"]), Decimal(0))
        del meter["factor"]
        with self.assertRaises(ValueError):
            calculate(sid, form)
