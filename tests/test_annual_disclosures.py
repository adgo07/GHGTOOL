"""Annual non-additive disclosure examples and template compatibility."""

from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from openpyxl import load_workbook

from packages.application.catalog_queries import CatalogQueryService
from packages.application.enterprise_accounting import EnterpriseInput, industry_module
from tests.annual_source_fixture import reviewed_test_input, isolated_source_bindings
from packages.application.enterprise_workbook import read_enterprise_template, template_tables, write_enterprise_template
from packages.application.reporting.service import build_saved_record_report
from packages.application.standard_registry import StandardRuntime
from packages.persistence import SQLiteRecordRepository
from packages.standards.industry_reported_items_full import DISCLOSURES_BY_STANDARD
from tests import test_regional_enterprise_delivery as annual


class AnnualDisclosureTests(unittest.TestCase):
    def test_all_new_workflows_freeze_disclosures_without_changing_enterprise_totals(self):
        fixtures = annual.fixtures()
        standards = (*DISCLOSURES_BY_STANDARD, "gbt_32151_39_2025")
        for sid in standards:
            with self.subTest(sid=sid):
                implementation = industry_module(sid)
                fixture = fixtures[sid]
                prepared = implementation.prepare_enterprise(fixture["header"], fixture["tables"])
                original = implementation.calculate_enterprise(prepared)
                omitted = set(implementation.FORM_SPEC["legacy_omitted_tables"])
                old_project = {**prepared, "tables": {key: rows for key, rows in prepared["tables"].items() if key not in omitted}}
                replay = implementation.calculate_enterprise(old_project)
                self.assertEqual(replay["lines"], original["lines"])
                self.assertEqual(replay["total_tco2e"], original["total_tco2e"])
                self.assertNotIn("separate_information", replay)
                rows = {}
                for item in implementation.disclosures:
                    row = {"label": "经核实的本年度明细", "source_note": "业务资料编号 001"}
                    if item.unit:
                        row["value"] = "1.2500"
                    if item.detail_label:
                        row["description"] = "同期分账核对资料"
                    rows[item.key] = [row]
                prepared = implementation.prepare_enterprise(fixture["header"], {**fixture["tables"], **rows})
                result = implementation.calculate_enterprise(prepared)
                self.assertEqual(Decimal(original["total_tco2e"]), Decimal(fixture["expected"]))
                self.assertEqual(result["total_tco2e"], original["total_tco2e"])
                self.assertEqual(result["lines"], original["lines"])
                self.assertEqual(result["parameter_snapshots"], original["parameter_snapshots"])
                frozen = result["separate_information"]
                self.assertEqual(len(frozen), len(rows) + (2 if sid == "gbt_32151_54_2025" else 0))
                for row in frozen:
                    self.assertEqual(row["source"], "业务资料编号 001")
                    self.assertTrue(row["clause"])

    def test_nonfossil_purchase_factor_and_surplus_deductions_stay_in_the_correct_scope(self):
        for sid in ("gbt_32151_51_2025", "gbt_32151_54_2025"):
            with self.subTest(sid=sid):
                implementation = industry_module(sid)
                tables = {
                    "power_in": [
                        {"label": "常规购入", "amount": "6", "factor": "0.5"},
                        {"label": "经确认对应零因子的购入", "amount": "4", "factor": "0"},
                    ],
                    "disclosure_green_power": [{"value": "4", "source_note": "交易结算资料"}],
                }
                if sid == "gbt_32151_54_2025":
                    tables["disclosure_green_power"][0]["description"] = "符合本企业结算范围的绿电交易"
                    tables["disclosure_surplus_power"] = [{"value": "18", "label": "同一年度向外供电"}]
                    tables["disclosure_surplus_steam"] = [{"value": "25", "label": "同期对外蒸汽实测热量"}]
                prepared = implementation.prepare_enterprise({"year": "2026", "scope_confirmed": True}, tables)
                result = implementation.calculate_enterprise(prepared)
                self.assertEqual(Decimal(result["total_tco2e"]), Decimal("3"))
                self.assertEqual(len(result["lines"]), 2)
                self.assertEqual(result["separate_information"][0]["value"], "4")
                if sid == "gbt_32151_54_2025":
                    self.assertEqual(
                        [(row["value"], row["unit"]) for row in result["separate_information"][1:]],
                        [("18", "MWh"), ("0", "tCO₂"), ("25", "GJ"), ("0", "tCO₂")],
                    )

    def test_zero_is_retained_and_missing_or_negative_values_are_distinct(self):
        sid = "gbt_32151_38_2024"
        implementation = industry_module(sid)
        fixture = annual.fixtures()[sid]
        key = "disclosure_upstream"
        def result(rows):
            payload = implementation.prepare_enterprise(fixture["header"], {**fixture["tables"], key: rows})
            return implementation.calculate_enterprise(payload)
        self.assertFalse(result([{}]).get("separate_information"))
        zero, = result([{"value": 0}])["separate_information"]
        self.assertEqual((zero["value"], zero["unit"]), ("0", "tCO₂"))
        for row in ({"description": "资料尚缺"}, {"value": "3"}, {"value": "-1"}):
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "供应链上游排放量"):
                result([row])

    def test_gypsum_xlsx_gui_project_record_and_word_include_frozen_method(self):
        annual.RegionalDeliveryTests.setUpClass()
        case = annual.fixtures()["gbt_32151_39_2025"]
        case["tables"]["disclosure_upstream"] = [{
            "label": "采购原料", "value": "0.125", "description": "供应商报告同周期统计", "source_note": "依据 2025-001",
        }]
        delivery = annual.RegionalDeliveryTests()
        with tempfile.TemporaryDirectory() as directory:
            delivery.check_enterprise(
                "gbt_32151_39_2025", case, Path(directory),
                disclosure_cells=("供应链上游排放量 · 采购原料", "0.125", "供应商报告同周期统计；依据 2025-001；5.1.4、8.6"),
            )

    def test_gypsum_record_without_frozen_upstream_data_keeps_original_report(self):
        sid = "gbt_32151_39_2025"
        case = annual.fixtures()[sid]
        case["tables"]["reported_exports"] = [{"electricity": "2", "heat": "3"}]
        case, bindings = reviewed_test_input(sid, case, industry_module(sid).FORM_SPEC)
        with tempfile.TemporaryDirectory() as directory, isolated_source_bindings(bindings):
            repository = SQLiteRecordRepository(Path(directory) / "records.sqlite")
            runtime = StandardRuntime(CatalogQueryService.empty(), record_repository=repository)
            _, formal, _ = runtime.services(sid, "2025")
            input_value = EnterpriseInput.make(sid, "legacy.gypsum", case["header"], case["tables"])
            saved = formal.calculate(input_value)
            self.assertTrue(saved.successful, saved.problems)
            model = build_saved_record_report(repository, saved.record)
            tables = {table.table_id: table for section in model.sections for table in section.tables}
            self.assertNotIn("separate", tables)
            labels = {row.cells[0].value for row in tables["production"].rows}
            self.assertTrue({"输出电量", "输出热量"}.issubset(labels))

    def test_extended_template_rejects_missing_sheet_and_accepts_exact_old_layout(self):
        sid = "gbt_32151_38_2024"
        spec = industry_module(sid).FORM_SPEC
        omitted = set(spec["legacy_omitted_tables"])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "template.xlsx"
            write_enterprise_template(path, sid, spec)
            sheets = [title for key, title, *_ in template_tables(spec) if key in omitted]
            workbook = load_workbook(path)
            self.assertEqual(workbook["_template"]["A1"].value, "ghgtool.enterprise.v3")
            workbook.remove(workbook[sheets[0]])
            workbook.save(path)
            workbook.close()
            with self.assertRaisesRegex(ValueError, "工作表不匹配"):
                read_enterprise_template(path, sid, spec)
            workbook = load_workbook(path)
            workbook["_template"]["A1"] = "ghgtool.enterprise.v1"
            workbook.save(path)
            workbook.close()
            with self.assertRaisesRegex(ValueError, "工作表不匹配"):
                read_enterprise_template(path, sid, spec)
            workbook = load_workbook(path)
            workbook.remove(workbook[sheets[1]])
            for key, title, _, fields in template_tables(spec):
                if key not in omitted and workbook[title].max_column > len(fields):
                    workbook[title].delete_cols(len(fields) + 1, workbook[title].max_column - len(fields))
            workbook.save(path)
            workbook.close()
            _, tables = read_enterprise_template(path, sid, spec)
            self.assertTrue(omitted.isdisjoint(tables))


if __name__ == "__main__":
    unittest.main()
