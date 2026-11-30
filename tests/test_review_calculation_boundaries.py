"""Exercise the reviewed boundary inputs through the desktop and Excel entry points."""
import os
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from openpyxl import load_workbook
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QTableWidgetItem

from packages.application.catalog_queries import CatalogQueryService
from packages.application.enterprise_accounting import industry_module
from packages.application.enterprise_workbook import COMMON_FIELDS, template_tables
from packages.application.project_workspaces import ProjectWorkspaceService
from packages.application.standard_registry import StandardRuntime
from packages.persistence import SQLiteRecordRepository
from packages.persistence.projects_repository import SQLiteProjectWorkspaceRepository
from packages.standards.remaining_enterprise import VERIFIED
from packages.ui.enterprise_page import EnterpriseAccountingPage
from tests.annual_source_fixture import reviewed_test_input, isolated_source_bindings


HEADER = {"year": 2026, "scope_confirmed": True, "enterprise_name": "合成验算企业"}
COAL = "gbt_32151_11_2026"
CHEMICAL = "gbt_32151_10_2023"
COPPER = "gbt_32151_42_2024"
HEAT_SUPPLY = "gbt_32151_19_2024"


def display_value(value):
    return ("是" if value else "否") if isinstance(value, bool) else str(value)


class ReviewCalculationBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def complete_accounting(self, standard, header, tables, *, via, expected=None, problem=None, disclosure=None):
        case, bindings = reviewed_test_input(
            standard, {"header": header, "tables": tables}, industry_module(standard).FORM_SPEC,
        )
        header, tables = case["header"], case["tables"]
        with tempfile.TemporaryDirectory() as tmp, isolated_source_bindings(bindings):
            folder = Path(tmp)
            records = SQLiteRecordRepository(folder / "records.sqlite")
            projects = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(folder / "projects.sqlite"))
            runtime = StandardRuntime(CatalogQueryService.empty(), record_repository=records)
            page = EnterpriseAccountingPage(runtime, standard, project_service=projects)
            try:
                if via == "excel":
                    path = folder / "年度填报.xlsx"
                    page.workbook.write_template(path)
                    workbook = load_workbook(path)
                    try:
                        for row, (field, _, _) in enumerate((*COMMON_FIELDS, *page.spec["headers"]), 2):
                            if field in header:
                                workbook["企业信息"].cell(row, 2, display_value(header[field]))
                        for key, title, _, fields in template_tables(page.spec):
                            for entry in tables.get(key, []):
                                workbook[title].append([entry.get(field) for field, _, _ in fields])
                        workbook.save(path)
                    finally:
                        workbook.close()
                    with patch("packages.ui.enterprise_page.QFileDialog.getOpenFileName", return_value=(str(path), "")):
                        page._import()
                else:
                    for key, editor in page.fields.items():
                        editor.setText(display_value(header.get(key, "")))
                    page.confirm.setChecked(header["scope_confirmed"])
                    for key, entries in tables.items():
                        page.selector.setCurrentIndex(page.selector.findData(key))
                        for entry in entries:
                            row = page.table.rowCount()
                            page.table.insertRow(row)
                            for column, (field, _, _) in enumerate(page.spec["tables"][key][1]):
                                page.table.setItem(row, column, QTableWidgetItem(display_value(entry.get(field, ""))))
                    page.preview()
                if problem:
                    self.assertIn(problem, page.feedback.text())
                else:
                    self.assertIn("预览 · 年度排放量", page.feedback.text())
                self.assertEqual(len(records.list_all()), 0)
                self.assertTrue(page.save_project(), page.feedback.text())
                page.calculate()
                if problem:
                    self.assertIn(problem, page.feedback.text())
                    self.assertEqual(len(records.list_all()), 0)
                    self.assertEqual(page.links, ())
                    return None
                self.assertEqual(len(records.list_all()), 1, page.feedback.text())
                record = records.get(page.links[-1])
                self.assertEqual(record.calculation_result.total_amount, Decimal(expected))
                if disclosure is not None:
                    details = records.get_trace_snapshot(record.record_id)["secondary_results"]
                    self.assertIn(Decimal(disclosure), [Decimal(item["amount"]) for item in details
                                                        if item.get("kind", "disclosure") == "disclosure"])
                return records.get_effective_rule_set(record.record_id)["rule_ids"]
            finally:
                page.deleteLater()
                QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_coal_requires_point_identity_for_multiple_measurements(self):
        header = HEADER | {"noncontinuous_annual": "否"}
        mine = {"mine_id": "甲矿", "kind": "井工", "method": "连续实测", "coal": "1000",
                "co2_outburst": "否", "post_activity": "无", "drainage_present": "否"}
        measurement = {"mine_id": "甲矿", "return_flow": "5", "return_pct": "1.5",
                       "inlet_flow": "4", "inlet_pct": "0.5", "hours": "8760"}
        first, second = measurement | {"flow_id": "A"}, measurement | {"flow_id": "B"}
        cases = (
            ([first, second], {"problem": "填写监测点名称"}),
            ([first | {"meter": "M"}, second], {"problem": "填写监测点名称"}),
            ([first | {"meter": "M"}, second | {"meter": "M"}], {"problem": "年度累计小时"}),
            ([first], {"expected": "96726.168"}),
            ([first | {"meter": "M"}, second | {"meter": "N"}], {"expected": "193452.336"}),
            ([first | {"meter": "M", "hours": "4380"}, second | {"meter": "M", "hours": "4380"}],
             {"expected": "96726.168"}),
        )
        for via in ("desktop", "excel"):
            for index, (rows, outcome) in enumerate(cases):
                with self.subTest(via=via, case=index):
                    self.complete_accounting(COAL, header, {"mines": [mine], "ventilation": rows}, via=via, **outcome)

    def test_chemical_distinguishes_enterprise_total_and_public_facilities(self):
        header = HEADER | {"nitric_activity": "否"}
        company = {"amount": "100", "factor": "0.5"}
        plant = company | {"unit_id": "甲车间"}
        cases = (
            ([company, plant], {"problem": "填写具体核算单元"}),
            ([company | {"unit_id": "企业合计"}, plant], {"problem": "企业合计应单独填报"}),
            ([company | {"unit_id": "企业"}, plant], {"problem": "企业合计应单独填报"}),
            ([plant], {"expected": "50"}),
            ([company | {"unit_id": "企业合计"}], {"expected": "50"}),
            ([plant, company | {"unit_id": "企业公共设施", "amount": "20"}], {"expected": "60"}),
        )
        for via in ("desktop", "excel"):
            for index, (rows, outcome) in enumerate(cases):
                with self.subTest(via=via, case=index):
                    self.complete_accounting(CHEMICAL, header, {"power_in": rows}, via=via, **outcome)

    def test_chemical_disclosures_can_coexist_with_unit_emissions(self):
        header = HEADER | {"nitric_activity": "否"}
        recovery = {"flow_id": "回收二氧化碳", "mass": "2", "purity_pct": "75"}
        tables = {
            "power_in": [{"unit_id": "甲车间", "amount": "10", "factor": "0.5"}],
            "green_power": [{"kind": "外购", "amount": "3"}],
            "feed_solid": [{"flow_id": "自用碳流", "direction": "单元内自用", "amount": "1", "carbon": "0.4"}],
        }
        for via in ("desktop", "excel"):
            with self.subTest(via=via):
                self.complete_accounting(CHEMICAL, header,
                                         tables | {"recovered_co2_liquid": [recovery | {"use": "现场自用"}]},
                                         via=via, expected="5")
                self.complete_accounting(CHEMICAL, header,
                                         tables | {"recovered_co2_liquid": [recovery | {"use": "外供"}]},
                                         via=via, problem="填写具体核算单元")

    def test_copper_requires_company_boundary_and_freezes_used_stage_rule(self):
        stage = {"fuel": "10", "process": "2", "power_in": "3", "heat_out": "1"}
        net = {"fuel": "10", "process": "2", "power_in": "3", "heat_out": "15"}
        for via in ("desktop", "excel"):
            with self.subTest(via=via):
                self.complete_accounting(COPPER, HEADER, {"stage_1": [stage]}, via=via, problem="补充企业边界")
                detailed = {"stage_1": [stage | {"accounting_unit": "甲工厂"}]}
                unrelated = {VERIFIED: [net | {"accounting_unit": "乙工厂"}]}
                self.complete_accounting(COPPER, HEADER, detailed | unrelated, via=via, problem="补充核算单元“甲工厂”")
                rules = self.complete_accounting(COPPER, HEADER, detailed | {VERIFIED: [net]}, via=via,
                                                 expected="0", disclosure="14")
                self.assertIn("boundary_total", rules)
                self.assertIn("stage_1", rules)
                self.assertNotIn("stage_2", rules)

    def test_lead_and_zinc_require_matching_company_activities_for_nonzero_stage(self):
        stage = {"fuel": "10", "process": "0", "power_in": "0", "heat_in": "0", "heat_out": "0"}
        companies = (
            ("gbt_32151_43_2024", stage),
            ("gbt_32151_44_2024", stage | {"power_out": "0", "slag": "0"}),
        )
        for standard, values in companies:
            for via in ("desktop", "excel"):
                with self.subTest(standard=standard, via=via):
                    disclosed = {"stage_1": [values | {"accounting_unit": "甲车间"}]}
                    self.complete_accounting(standard, HEADER, disclosed, via=via, problem="补充企业边界")
                    unrelated = {VERIFIED: [{"fuel": "12", "accounting_unit": "乙车间"}]}
                    self.complete_accounting(standard, HEADER, disclosed | unrelated, via=via,
                                             problem="补充核算单元“甲车间”")
                    company = {"fuel": "12", "heat_out": "12"}
                    rules = self.complete_accounting(standard, HEADER, disclosed | {VERIFIED: [company]}, via=via,
                                                     expected="0", disclosure="10")
                    self.assertIn("stage_1", rules)
                    same_unit = {"fuel": "12", "accounting_unit": "甲车间"}
                    self.complete_accounting(standard, HEADER, disclosed | {VERIFIED: [same_unit]}, via=via,
                                             expected="12", disclosure="10")

    def test_steel_glass_and_cement_reject_nonzero_separate_scope_with_empty_company_book(self):
        line = {"production_line": "一线", "consumed": "10", "direct_renewable": "0", "factor": ".5"}
        cases = (
            ("gbt_32151_5_2026", {"electrode_overlap": "无", "process_scope_confirmed": True},
             {"process_in_solid": [{"process": "炼铁", "quantity": "10", "ncv": "20", "carbon_per_gj": ".03"}]}, "22"),
            ("gbt_32151_7_2023", {"production_scope_confirmed": True},
             {"production_power": [line | {"supplied_waste_heat": "0"}]}, "5"),
            ("gbt_32151_8_2023", {"production_scope_confirmed": True},
             {"production_power": [line | {"generated_waste_heat": "0"}]}, "5"),
        )
        power = [{"quantity": "10", "factor": ".5"}]
        for standard, header, separate, amount in cases:
            for via in ("desktop", "excel"):
                with self.subTest(standard=standard, via=via):
                    self.complete_accounting(standard, HEADER | header, separate, via=via,
                                             problem="补充企业边界活动明细")
                    self.complete_accounting(standard, HEADER | header,
                                             separate | {"bought_power": power, "sold_power": power},
                                             via=via, expected="0", disclosure=amount)

    def test_production_intensity_rule_is_frozen_after_success_only(self):
        tables = {VERIFIED: [{"main": "8"}]}
        for output in ("2", "0", None):
            with self.subTest(output=output):
                header = HEADER if output is None else HEADER | {"output_value": output}
                rules = self.complete_accounting(HEAT_SUPPLY, header, tables, via="desktop", expected="8",
                                                 disclosure="4" if output == "2" else None)
                self.assertEqual("production_value_intensity" in rules, output == "2")
