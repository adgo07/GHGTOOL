"""Use the checked national rows through the annual chemical accounting path."""

from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from openpyxl import load_workbook

from packages.application.enterprise_accounting import COMMON_FIELDS, EnterpriseCalculator, EnterpriseInput, industry_module
from packages.application.enterprise_workbook import EnterpriseWorkbookAdapter, template_tables
from packages.application.formal_accounting import FormalAccountingUseCase
from packages.persistence import InMemoryRecordRepository
from packages.standards.industry_factor_policy import annual_factor_form


CHEMICAL = "gbt_32151_10_2023"
DATE = datetime(2026, 11, 30, tzinfo=timezone.utc)
HEADER = {"year": "2026", "scope_confirmed": True, "nitric_activity": "否"}
CARBONATE = {
    "flow_id": "脱硫批次 A", "carbonate_species": "CaCO3", "mass": "10",
    "purity_pct": "80", "factor_factor_basis": "国家库",
}
ADIPIC = {
    "flow_id": "己二酸工段 A", "production": "2", "adipic_process": "环己烷路线，硝酸氧化",
    "generation_monitoring": "无实时监测条件", "monitoring_evidence": "验收情景监测条件记录 M-1",
    "formation_factor_basis": "国家库", "removal_pct": "80",
    "removal_pct_factor_basis": "实测：验收情景检测报告 M-2", "use_pct": "50",
}


class NationalIndustrialProcessTests(TestCase):
    def setUp(self):
        self.calculator = EnterpriseCalculator(CHEMICAL)
        self.records = InMemoryRecordRepository()
        self.formal = FormalAccountingUseCase(self.calculator, self.records)

    def calculate(self, table, row, *, calculated_at=DATE):
        canonical = EnterpriseInput.make(CHEMICAL, "test.national-process", HEADER, {table: [row]})
        return self.formal.calculate(canonical, calculated_at=calculated_at)

    def test_carbonate_pure_component_rate_is_frozen_and_keeps_batch_purity(self):
        annual = annual_factor_form(CHEMICAL, industry_module(CHEMICAL).FORM_SPEC)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "碳酸盐.xlsx"
            adapter = EnterpriseWorkbookAdapter(CHEMICAL, self.calculator)
            adapter.write_template(path)
            workbook = load_workbook(path)
            for index, (field, _, _) in enumerate((*COMMON_FIELDS, *annual["headers"]), 2):
                if field in HEADER:
                    workbook["企业信息"].cell(index, 2, "是" if HEADER[field] is True else HEADER[field])
            for table, sheet, _, fields in template_tables(annual):
                if table == "carbonate":
                    for index, (field, _, _) in enumerate(fields, 1):
                        if field in CARBONATE:
                            workbook[sheet].cell(3, index, CARBONATE[field])
            workbook.save(path)
            workbook.close()
            canonical = adapter.read_input(path, "test.national-carbonate-excel")

        outcome = self.formal.calculate(canonical, calculated_at=DATE)
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("3.5200"))
        adopted, = [item for item in json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
                    if item.get("verification_id")]
        self.assertEqual(adopted["verification_id"], "ncsc-2026-process-carbonates-use-caco3")
        self.assertEqual(adopted["original_unit"], "tCO₂/t carbonate")
        self.assertEqual(adopted["value"], "0.440")
        self.assertIsNone(adopted["factor_year"])
        self.assertEqual(adopted["source_available_from"], "2026-03-01")
        self.assertEqual(len(self.records.list_all()), 1)

    def test_old_chemical_template_keeps_its_documented_factor_path(self):
        formula = industry_module(CHEMICAL).FORM_SPEC
        missing = formula["legacy_optional_table_columns"]
        annual = annual_factor_form(CHEMICAL, formula)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "旧化工模板.xlsx"
            adapter = EnterpriseWorkbookAdapter(CHEMICAL, self.calculator)
            adapter.write_template(path)
            workbook = load_workbook(path)
            for index, (field, _, _) in enumerate((*COMMON_FIELDS, *annual["headers"]), 2):
                if field in HEADER:
                    workbook["企业信息"].cell(index, 2, "是" if HEADER[field] is True else HEADER[field])
            for table, sheet, _, fields in template_tables(annual):
                if table not in missing:
                    continue
                for index in range(len(fields), 0, -1):
                    if fields[index - 1][0] in missing[table]:
                        workbook[sheet].delete_cols(index)
                if table == "carbonate":
                    entered = CARBONATE | {"factor": "0.440", "factor_factor_basis": "供应商：验收情景检测单 C-1"}
                    preceding = [field for field, _, _ in fields if field not in missing[table]]
                    for index, field in enumerate(preceding, 1):
                        if field in entered:
                            workbook[sheet].cell(3, index, entered[field])
            workbook.save(path)
            workbook.close()
            canonical = adapter.read_input(path, "test.legacy-carbonate-excel")
        outcome = self.formal.calculate(canonical, calculated_at=DATE)
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("3.5200"))
        entries = json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
        self.assertFalse(any(entry.get("verification_id") for entry in entries))

    def test_adipic_generation_retains_treatment_and_usage_and_requires_monitoring_evidence(self):
        outcome = self.calculate("adipic_n2o", ADIPIC)
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("111.6"))
        adopted, = [item for item in json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
                    if item.get("verification_id")]
        self.assertEqual(adopted["verification_id"], "ncsc-2026-process-adipic-acid-cyclohexane")
        self.assertEqual(adopted["original_unit"], "kgN₂O/t Adipic Acid")
        self.assertEqual(adopted["factor_evidence"], ADIPIC["monitoring_evidence"])
        for change in (
            {"generation_monitoring": "具备实时监测条件"},
            {"monitoring_evidence": ""},
            {"adipic_process": "其他工艺"},
            {"formation_factor_basis": "国家库：ncsc-2026-process-adipic-acid-cyclohexanol"},
        ):
            with self.subTest(change=change):
                self.assertTrue(self.calculate("adipic_n2o", ADIPIC | change).blocked)
        self.assertEqual(len(self.records.list_all()), 1)

    def test_carbonate_rejects_uptake_scope_mismatched_species_range_and_pre_release(self):
        for change in (
            {"carbonate_species": "", "factor": "0.440"},
            {"factor_factor_basis": "国家库：ncsc-2026-process-carbonation-uptake-caco3"},
            {"carbonate_species": "MgCO3", "factor_factor_basis": "国家库：CaCO3"},
            {"factor_factor_basis": "国家库：ncsc-2026-process-carbonates-use-ankerite"},
            {"factor": "0.45"},
        ):
            with self.subTest(change=change):
                self.assertTrue(self.calculate("carbonate", CARBONATE | change).blocked)
        pre_release = datetime(2026, 2, 28, 15, 59, tzinfo=timezone.utc)
        self.assertTrue(self.calculate("carbonate", CARBONATE, calculated_at=pre_release).blocked)
        self.assertEqual(self.records.list_all(), ())
