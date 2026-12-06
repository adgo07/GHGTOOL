"""Regression for the approved coatings and landfill annual accounting gates."""
import io
import os
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from docx import Document
from openpyxl import load_workbook
from PySide6.QtWidgets import QApplication, QTableWidgetItem

from packages.application.catalog_queries import CatalogQueryService
from packages.application.enterprise_accounting import COMMON_FIELDS, industry_module
from packages.application.enterprise_workbook import LEGACY_ENTERPRISE_TEMPLATE, template_tables, write_enterprise_template
from packages.application.project_workspaces import ProjectWorkspaceService
from packages.application.reporting.service import build_saved_record_report
from packages.application.standard_registry import StandardRuntime
from packages.infrastructure.reporting.word_renderer import render_report_docx
from packages.persistence import SQLiteRecordRepository
from packages.persistence.projects_repository import SQLiteProjectWorkspaceRepository
from packages.standards.industry_factor_policy import FACTOR_BASIS_SUFFIX, annual_factor_form
from packages.standards.industry_wood_enterprise import GREEN_DEDUCTION, GREEN_PRODUCTION, GREEN_PURCHASE, WOOD_ID
from packages.standards.remaining_enterprise import COATINGS, LANDFILL, VERIFIED
from packages.ui.enterprise_page import EnterpriseAccountingPage
from tests.annual_source_fixture import reviewed_test_input, isolated_source_bindings


HEADER = {"year": "2027", "enterprise_name": "年度边界合成测试", "scope_confirmed": True}
COATING_HEADER = {**HEADER, "shared_recovery_unallocated": "否"}
WASTEWATER = {"volume": "1000", "cod_in": "1.5", "cod_out": "0.5", "ef": "0.2", "recovered": "0.05",
              "wastewater_category": "清洗废水", "recovery_basis": "计量单 WATER-01"}
GENERATION = {"generated": "12", "flared": "1", "power": "2", "heat": "1", "purified": "0", "oxidation": "0.1",
              "gwp": "28", "generation_basis": "年度核对单 WASTE-01（含历年）"}


class RemainingIssueBoundariesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = SQLiteRecordRepository(self.root / "records.sqlite")
        self.projects = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(self.root / "projects.sqlite"))
        self.runtime = StandardRuntime(CatalogQueryService.empty(), record_repository=self.repo)

    def page(self, standard):
        page = EnterpriseAccountingPage(self.runtime, standard, project_service=self.projects)
        self.addCleanup(page.deleteLater)
        return page

    def reviewed(self, standard, header, tables, spec):
        case, bindings = reviewed_test_input(standard, {"header": header, "tables": tables}, spec)
        self.enterContext(isolated_source_bindings(bindings))
        return case["header"], case["tables"]

    def enter(self, standard, header, tables):
        header, tables = self.reviewed(standard, header, tables, industry_module(standard).FORM_SPEC)
        page = self.page(standard)
        for key, value in header.items():
            if key == "scope_confirmed":
                page.confirm.setChecked(value)
            else:
                page.fields[key].setText(value)
        for key, rows in tables.items():
            page.selector.setCurrentIndex(page.selector.findData(key))
            fields = page.spec["tables"][key][1]
            for index, row in enumerate(rows):
                page.table.insertRow(index)
                for column, (field, _, _) in enumerate(fields):
                    if field in row:
                        page.table.setItem(index, column, QTableWidgetItem(row[field]))
        return page

    def workbook(self, standard, header, tables, *, legacy=False):
        formula_spec = industry_module(standard).FORM_SPEC
        spec = formula_spec if legacy else annual_factor_form(standard, formula_spec)
        header, tables = self.reviewed(standard, header, tables, formula_spec)
        path = self.root / f"{standard}.xlsx"
        write_enterprise_template(path, standard, formula_spec)
        book = load_workbook(path)
        try:
            for index, (field, _, _) in enumerate((*COMMON_FIELDS, *spec["headers"]), 2):
                if field in header:
                    book["企业信息"].cell(index, 2, "是" if header[field] is True else header[field])
            if legacy:
                book["_template"]["A1"] = LEGACY_ENTERPRISE_TEMPLATE
            if legacy and standard == COATINGS:
                book["企业信息"].delete_rows(book["企业信息"].max_row)
            for key, title, _, fields in template_tables(spec):
                if legacy and key in spec.get("legacy_omitted_tables", ()):
                    del book[title]
                    continue
                if legacy and book[title].max_column > len(fields):
                    book[title].delete_cols(len(fields) + 1, book[title].max_column - len(fields))
                for row in tables.get(key, ()):
                    if legacy:
                        prior_notes = [value for field, value in row.items()
                                       if field.endswith(FACTOR_BASIS_SUFFIX) and not value.startswith("国家库")]
                        if len(prior_notes) == 1:
                            row = row | {"source_note": prior_notes[0]}
                    book[title].append([row.get(field) for field, _, _ in fields])
                if legacy and key in ("wastewater", "landfill_methane", VERIFIED) and key in spec["legacy_table_fields"]:
                    legacy_keys = {field for field, _, _ in spec["legacy_table_fields"][key]}
                    for index, (field, _, _) in reversed(list(enumerate(fields, 1))):
                        if field not in legacy_keys:
                            book[title].delete_cols(index)
            book.save(path)
        finally:
            book.close()
        return path

    def load_workbook(self, standard, path):
        page = self.page(standard)
        with patch("packages.ui.enterprise_page.QFileDialog.getOpenFileName", return_value=(str(path), "")):
            page._import()
        return page

    def blocked(self, page, message):
        self.assertEqual(len(self.repo.list_all()), 0)
        page.preview()
        self.assertIn(message, page.feedback.text())
        self.assertTrue(page.save_project())
        reopened = self.page(page.standard_id)
        reopened.open_project(page.project_id)
        reopened.calculate()
        self.assertIn(message, reopened.feedback.text())
        self.assertEqual(len(self.repo.list_all()), 0)
        self.assertFalse(reopened.links)

    def passes(self, page, expected, frozen_basis=None):
        count = len(self.repo.list_all())
        page.preview()
        self.assertIn("年度排放量", page.feedback.text())
        self.assertEqual(len(self.repo.list_all()), count)
        self.assertTrue(page.save_project())
        page.calculate()
        self.assertEqual(len(self.repo.list_all()), count + 1, page.feedback.text())
        record = self.repo.get(page.links[-1])
        self.assertEqual(record.calculation_result.total_amount, Decimal(expected))
        if frozen_basis:
            model = build_saved_record_report(self.repo, record)
            document = Document(io.BytesIO(render_report_docx(model)))
            cells = [cell.text for table in document.tables for row in table.rows for cell in row.cells]
            self.assertTrue(any(frozen_basis in cell for cell in cells), cells)

    def test_coatings_shared_meter_blocks_desktop_and_workbook_even_if_process_is_omitted(self):
        header = {**COATING_HEADER, "shared_recovery_unallocated": "是"}
        tables = {VERIFIED: [{"fuel": "10"}]}
        self.blocked(self.enter(COATINGS, header, tables), "尚无法明确归属")
        self.blocked(self.load_workbook(COATINGS, self.workbook(COATINGS, header, tables)), "尚无法明确归属")

    def test_coatings_legacy_workbook_can_open_and_confirmation_then_allows_no_wastewater(self):
        path = self.workbook(COATINGS, COATING_HEADER, {VERIFIED: [{"fuel": "10"}]}, legacy=True)
        page = self.load_workbook(COATINGS, path)
        self.blocked(page, "没有废水")
        page.fields["shared_recovery_unallocated"].setText("否")
        self.passes(page, "10")

    def test_coatings_unknown_or_whitespace_is_not_a_no_confirmation(self):
        tables = {VERIFIED: [{"fuel": "10"}]}
        for value in ("未确认", "  ", "不清楚", "0"):
            with self.subTest(value=value):
                header = {**COATING_HEADER, "shared_recovery_unallocated": value}
                self.blocked(self.enter(COATINGS, header, tables), "请明确选择")
                self.blocked(self.load_workbook(COATINGS, self.workbook(COATINGS, header, tables)), "请明确选择")

    def test_coatings_requires_recovery_basis_and_blocks_reused_basis_and_precomputed_process(self):
        for tables, message in (
            ({"wastewater": [{**WASTEWATER, "recovery_basis": ""}]}, "回收量归属依据"),
            ({"wastewater": [WASTEWATER, {**WASTEWATER, "wastewater_category": "配料废水"}]}, "重复采用"),
            ({VERIFIED: [{"process": "77"}]}, "活动明细填写涂料生产过程排放"),
            ({VERIFIED: [{"process": "77", "process_without_recovery": "否", "process_basis": "报告 A"}]},
             "活动明细填写涂料生产过程排放"),
            ({VERIFIED: [{"process": "77", "process_without_recovery": "是"}]}, "核对依据或资料编号"),
        ):
            with self.subTest(message=message):
                self.blocked(self.enter(COATINGS, COATING_HEADER, tables), message)

    def test_coatings_with_attributed_recovery_freezes_usage_and_basis_in_word(self):
        tables = {"wastewater": [WASTEWATER]}
        page = self.load_workbook(COATINGS, self.workbook(COATINGS, COATING_HEADER, tables))
        self.passes(page, "3.15", "WATER-01")

    def test_coatings_known_process_without_recovery_keeps_existing_input_path(self):
        tables = {VERIFIED: [{"process": "77", "process_without_recovery": "是", "process_basis": "核对单 PROCESS-01"}]}
        page = self.load_workbook(COATINGS, self.workbook(COATINGS, COATING_HEADER, tables))
        self.passes(page, "77", "PROCESS-01")

    def test_landfill_no_supported_annual_volume_and_precomputed_net_cannot_be_finalized(self):
        for tables, message in (
            ({VERIFIED: [{"fuel": "10"}]}, "请填写年度填埋甲烷产生量及依据"),
            ({VERIFIED: [{"landfill": "88"}]}, "式（5）"),
            ({"landfill_methane": [{**GENERATION, "generation_basis": ""}]}, "依据或报告编号"),
        ):
            with self.subTest(message=message):
                self.blocked(self.enter(LANDFILL, HEADER, tables), message)

    def test_landfill_legacy_workbook_can_open_but_cannot_be_finalized_without_annual_basis(self):
        path = self.workbook(LANDFILL, HEADER, {"landfill_methane": [GENERATION]}, legacy=True)
        self.blocked(self.load_workbook(LANDFILL, path), "依据或报告编号")

    def test_landfill_annual_generation_with_history_and_supported_true_zero(self):
        path = self.workbook(LANDFILL, HEADER, {"landfill_methane": [GENERATION]})
        self.passes(self.load_workbook(LANDFILL, path), "201.6", "WASTE-01")
        zero = {**GENERATION, **dict.fromkeys(("generated", "flared", "power", "heat", "purified"), "0")}
        self.passes(self.enter(LANDFILL, HEADER, {"landfill_methane": [zero]}), "0", "WASTE-01")


    def test_wood_gui_and_excel_share_gross_purchase_deduction_and_frozen_reporting(self):
        tables = {
            "power_in": [
                {"id": "power-a", "accounting_unit": "甲", "amount": "100", "factor": "0.5"},
                {"id": "power-b", "accounting_unit": "乙", "amount": "25", "factor": "0.4"},
                {"id": "power-c", "accounting_unit": "乙", "amount": "10", "factor": "0"},
            ],
            "power_out": [{"id": "export-a", "accounting_unit": "甲", "amount": "4", "factor": "0.5"}],
            VERIFIED: [{"accounting_unit": "甲", "process": "3"}],
            GREEN_PURCHASE: [
                {"purchase_id": "power-a", "amount": "20", "included_in_gross": "是", "source_note": "年度台账"},
                {"purchase_id": "power-b", "amount": "5", "included_in_gross": "是", "source_note": "年度台账"},
                {"purchase_id": "power-c", "amount": "2", "included_in_gross": "是"},
            ],
            GREEN_PRODUCTION: [{"generated": "12", "own_use": "8", "exported": "4", "export_id": "export-a"}],
        }
        pages = [
            self.enter(WOOD_ID, HEADER, tables),
            self.load_workbook(WOOD_ID, self.workbook(WOOD_ID, HEADER, tables)),
        ]
        for page in pages:
            self.passes(page, "49", "年度台账")
            record = self.repo.get(page.links[-1])
            self.assertTrue(record.algorithm_version.endswith("-ENTERPRISE-3-NCSC2"))
            self.assertIn(GREEN_DEDUCTION, self.repo.get_trace_snapshot(record.record_id)["rule_ids"])
            model = build_saved_record_report(self.repo, record)
            tables_by_id = {table.table_id: table for section in model.sections for table in section.tables}
            summary = [(row.cells[0].value, Decimal(row.cells[1].value)) for row in tables_by_id["results"].rows]
            self.assertIn(("企业合计", Decimal("49")), summary)
            self.assertEqual(
                [value for label, value in summary if "外购使用绿电对应排放扣减" in label],
                [Decimal("-10"), Decimal("-2"), Decimal("0")],
            )
            doc = Document(io.BytesIO(render_report_docx(model)))
            rows = [[cell.text for cell in row.cells] for table in doc.tables for row in table.rows]
            for label, value in (("外购使用绿电量", "20"), ("绿色电力发电量", "12"),
                                 ("自发自用绿电量", "8"), ("绿色电力外送量", "4")):
                self.assertTrue(any(row[0].endswith(label) and Decimal(row[1]) == Decimal(value) for row in rows))

    def test_wood_self_generated_self_use_is_disclosed_with_no_extra_deduction(self):
        production = {GREEN_PRODUCTION: [{"generated": "20", "own_use": "20", "exported": "0"}]}
        self.passes(self.enter(WOOD_ID, HEADER, production), "0")
        self.passes(self.enter(WOOD_ID, HEADER, production | {VERIFIED: [{"fuel": "5"}]}), "5")

    def test_wood_guards_purchase_limit_gross_confirmations_duplicates_and_production_balance(self):
        power = {"id": "buy", "amount": "100", "factor": "0.5"}
        claim = {"purchase_id": "buy", "amount": "20", "included_in_gross": "是"}
        output = {"id": "export", "amount": "4", "factor": "0.5"}
        for tables, message in (
            ({"power_in": [power], GREEN_PURCHASE: [claim | {"amount": "100.00000000000000000000000000000000000000001"}]}, "超过对应购电"),
            ({"power_in": [power], GREEN_PURCHASE: [claim | {"included_in_gross": "否"}]}, "未预先扣减"),
            ({"power_in": [power], GREEN_PURCHASE: [claim, claim]}, "已用于扣减"),
            ({VERIFIED: [{"power_in": "50"}], GREEN_PURCHASE: [claim]}, "已按式（9）计入"),
            ({"power_out": [output],
              GREEN_PRODUCTION: [{"generated": "5", "own_use": "2", "exported": "4", "export_id": "export"}]},
             "超过绿色电力发电量"),
            ({"power_out": [output],
              GREEN_PRODUCTION: [{"generated": "8", "own_use": "2", "exported": "5", "export_id": "export"}]},
             "与对应输出电力明细不符"),
        ):
            with self.subTest(message=message):
                self.blocked(self.enter(WOOD_ID, HEADER, tables), message)
                self.blocked(self.load_workbook(WOOD_ID, self.workbook(WOOD_ID, HEADER, tables)), message)

    def test_wood_legacy_workbook_requires_review_before_calculating_gross_electricity(self):
        path = self.workbook(WOOD_ID, HEADER, {"power_in": [{"amount": "100", "factor": "0.5"}]}, legacy=True)
        old = self.load_workbook(WOOD_ID, path)
        self.blocked(old, "取值依据")
        reviewed = self.enter(WOOD_ID, HEADER, {"power_in": [{"amount": "100", "factor": "0.5"}]})
        self.passes(reviewed, "50")

    def test_wood_explicit_zero_purchase_is_disclosed(self):
        tables = {
            "power_in": [{"id": "buy", "amount": "20", "factor": "0.5"}],
            GREEN_PURCHASE: [{"purchase_id": "buy", "amount": "0", "included_in_gross": "是"}],
        }
        page = self.load_workbook(WOOD_ID, self.workbook(WOOD_ID, HEADER, tables))
        self.passes(page, "10")
        trace = self.repo.get_trace_snapshot(page.links[-1])
        self.assertIn(("外购使用绿电量", "0", "MWh"),
                      [(row["label"], row["value"], row["unit"]) for row in trace["separate_information"]])
