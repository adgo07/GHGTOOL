from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from packages.application.enterprise_accounting import EnterpriseCalculator, EnterpriseInput
from packages.application.formal_accounting import FormalAccountingUseCase
from packages.persistence import SQLiteRecordRepository
from packages.standards import cold_store_refrigerants as cold
from packages.standards.remaining_enterprise import COLD_STORE, ENTERPRISES


class ColdStoreRefrigerantTests(unittest.TestCase):
    def calculate(self, **row):
        module = ENTERPRISES[COLD_STORE]
        header = {"year": "2026", "scope_confirmed": True}
        data = {"added": "0.6", "recovered": "0.1", **row}
        return module.calculate_enterprise(module.prepare_enterprise(header, {"refrigerant": [data]}))

    def test_all_published_identifiers_including_zero_and_blends(self):
        for code, value in cold.KNOWN.items():
            with self.subTest(code=code):
                result = self.calculate(refrigerant_code=code)
                self.assertEqual(Decimal(result["total_tco2e"]), Decimal("0.5") * Decimal(value))
                self.assertIn(code, result["parameter_snapshots"][0]["source"])
                self.assertEqual(result["parameter_snapshots"][0]["selection_method"], "STANDARD_REQUIRED")

    def test_unidentified_old_row_and_wrong_value(self):
        for row in (dict(label="冷媒", gwp="20"), dict(refrigerant_code="R134a", gwp="20")):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.calculate(**row)

    def test_mix_keeps_fractions_and_reference(self):
        result = self.calculate(label="模拟混配冷媒", refrigerant_code=cold.OTHER,
                                composition="R32=40%, R125=60%", composition_source="配比单 MIX-01 第 2 页")
        self.assertEqual(Decimal(result["total_tco2e"]), 1185)
        source = result["parameter_snapshots"][0]["source"]
        for item in ("MIX-01", "40% × 675", "60% × 3500", "2370"):
            self.assertIn(item, source)

    def test_missing_or_invalid_composition_blocks_calculation(self):
        for text, source in (("R32=40%,R125=60%", ""), ("R32=50%,R125=49%", "配比单 A3"),
                             ("R32=50%,R32=50%", "配比单 A3"), ("未知=50%,R32=50%", "配比单 A3")):
            with self.subTest(text=text, source=source), self.assertRaises(ValueError):
                self.calculate(label="模拟混合物", refrigerant_code=cold.OTHER,
                               composition=text, composition_source=source)

    def test_formal_record_gate_and_frozen_sources(self):
        with TemporaryDirectory() as folder:
            repo = SQLiteRecordRepository(Path(folder) / "records.sqlite")
            service = FormalAccountingUseCase(EnterpriseCalculator(COLD_STORE), repo)
            header = {"year": "2026", "scope_confirmed": True}
            row = dict(label="模拟混合物", refrigerant_code=cold.OTHER, added="0.6", recovered="0.1",
                       composition="R32=40%,R125=60%", composition_source="模拟配比单 MIX-01 第 2 页")
            def submit(detail):
                return service.calculate(EnterpriseInput.make(COLD_STORE, "cold.sample", header, {"refrigerant": [detail]}))
            self.assertFalse(submit(row | {"composition_source": ""}).successful)
            self.assertFalse(submit(row | {"gwp": "20"}).successful)
            self.assertEqual(len(repo.list_summaries()), 0)
            success = submit(row)
            self.assertTrue(success.successful, success.problems)
            frozen = repo.get(success.record.record_id)
            self.assertEqual(frozen.calculation_result.total_amount, 1185)
            parameters = repo.get_provenance_snapshot(frozen.record_id)["parameters"]
            self.assertIn("MIX-01", next(p["source"] for p in parameters if p["key"] == "gwp"))
            original = repo.get_raw_input_snapshot(frozen.record_id)["tables"]["refrigerant"][0]
            self.assertEqual(original["composition"], "R32=40%,R125=60%")
            unknown = {"label": "冷媒", "added": "0.6", "recovered": "0.1", "gwp": "20"}
            self.assertFalse(submit(unknown).successful)
            self.assertEqual(len(repo.list_summaries()), 1)
