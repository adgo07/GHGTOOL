"""Independent annual examples replayed through both user-facing data paths."""
import io
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")

from docx import Document
from openpyxl import load_workbook
from PySide6.QtWidgets import QApplication, QTableWidgetItem
from packages.application.catalog_queries import CatalogQueryService
from packages.application.enterprise_accounting import COMMON_FIELDS, EnterpriseInput, industry_module
from packages.application.enterprise_registry import INDUSTRIES
from packages.application.enterprise_workbook import read_enterprise_template, write_enterprise_template, template_tables
from packages.application.project_workspaces import ProjectWorkspaceService
from packages.application.reporting.service import build_saved_record_report
from packages.application.standard_registry import StandardRuntime
from packages.infrastructure.reporting.word_renderer import render_report_docx
from packages.persistence import SQLiteRecordRepository
from packages.persistence.projects_repository import SQLiteProjectWorkspaceRepository
from packages.standards.industry_factor_policy import GRID, annual_factor_form
from packages.ui.enterprise_page import EnterpriseAccountingPage
from scripts.standalone_industry_probe import _positive_fixture
from tests.annual_source_fixture import reviewed_test_input
from tests.exb01_fixture_helper import rewrite_worksheet_dimension

CASES=Path(__file__).resolve().parents[1]/"conformance"/"regional"


def fixtures():
    combined={}
    for path in sorted(CASES.glob("*_enterprise_forms.json")):
        entries=json.loads(path.read_text(encoding="utf-8-sig"))
        if combined.keys() & entries.keys():
            raise AssertionError("重复的行业年度用例")
        combined.update(entries)
    return combined


class RegionalDeliveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_all_enabled_enterprises_have_an_independent_whole_year_example(self):
        self.assertEqual(set(INDUSTRIES),set(fixtures()))

    def test_each_activity_table_round_trips_through_excel_and_desktop(self):
        runtime = StandardRuntime(CatalogQueryService.empty())
        with tempfile.TemporaryDirectory() as directory:
            for sid in INDUSTRIES:
                with self.subTest(sid=sid):
                    path = Path(directory) / f"{sid}.xlsx"
                    original = industry_module(sid).FORM_SPEC
                    spec = annual_factor_form(sid, original)
                    write_enterprise_template(path, sid, original)
                    book = load_workbook(path)
                    expected = {}
                    for key, title, _, fields in template_tables(spec):
                        expected[key] = (fields[0][0], str(len(expected) + 1))
                        book[title].cell(7, 1, expected[key][1])
                    book["_template"].cell(3000, 64).number_format = "0.000"
                    book.save(path)
                    book.close()
                    header, tables = read_enterprise_template(path, sid, original)
                    page = EnterpriseAccountingPage(runtime, sid)
                    try:
                        page._load(EnterpriseInput.make(sid, page.unit_id, header, tables))
                        self.assertEqual(set(expected), {page.selector.itemData(i)
                                                         for i in range(page.selector.count())})
                        for key, (field, marker) in expected.items():
                            self.assertEqual(tables[key][0][field], marker, key)
                            page.selector.setCurrentIndex(page.selector.findData(key))
                            self.assertEqual(page.table.item(0, 0).text(), marker, key)
                        saved = page.canonical().unpack()["tables"]
                        for key, (field, marker) in expected.items():
                            self.assertEqual(saved[key][0][field], marker, key)
                    finally:
                        page.deleteLater()
                        self.app.processEvents()

    def test_extra_value_far_outside_activity_columns_is_reported(self):
        sid = "gbt_32151_10_2023"
        original = industry_module(sid).FORM_SPEC
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "稀疏表.xlsx"
            write_enterprise_template(path, sid, original)
            book = load_workbook(path)
            book.worksheets[1].cell(3000, 64, "越界内容")
            book.save(path)
            book.close()
            with self.assertRaisesRegex(ValueError, "第 3000 行含未知数据列"):
                read_enterprise_template(path, sid, original)

    def test_damaged_recovery_marker_keeps_annual_project_read_only(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "projects.sqlite"
            projects = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(path))
            records = SQLiteRecordRepository(Path(directory) / "records.sqlite")
            runtime = StandardRuntime(CatalogQueryService.empty(), record_repository=records)
            page = EnterpriseAccountingPage(runtime, "gbt_32151_10_2023", project_service=projects)
            try:
                page.fields["enterprise_name"].setText("待恢复企业")
                self.assertTrue(page.save_project())
                project_id = page.project_id
                with closing(sqlite3.connect(path)) as connection:
                    connection.execute(
                        "INSERT INTO pending_record_links VALUES (?, ?, ?, ?, ?)",
                        ("record.bad", project_id, page.unit_id, "{", "2026-12-02T00:00:00Z"),
                    )
                    connection.commit()
                page.open_project(project_id)
                self.assertTrue(page.fields["enterprise_name"].isReadOnly())
                self.assertIn("待恢复企业", page.project_recovery_notice.summary.text())
                with patch.object(page.formal, "calculate") as calculate:
                    page.calculate()
                    calculate.assert_not_called()
                self.assertFalse(page.save_project())
                page.new_project()
                self.assertNotEqual(page.project_id, project_id)
                self.assertFalse(page.fields["enterprise_name"].isReadOnly())
                self.assertTrue(page.save_project())
                self.assertEqual(records.list_all(), ())
            finally:
                page.deleteLater()
                self.app.processEvents()

    def test_stale_dimensions_preserve_both_purchase_rows_through_saved_project(self):
        sid = "gbt_32151_10_2023"
        case = {"header": fixtures()[sid]["header"], "tables": {"power_in": [
            {"amount": 10, "factor": 0.3}, {"amount": 20, "factor": 0.3},
        ]}, "expected": "9.0"}
        spec = industry_module(sid).FORM_SPEC
        power_sheet = 2 + tuple(spec["tables"]).index("power_in")

        def stale_dimensions(path):
            rewrite_worksheet_dimension(path, 1, "A1:A1")
            rewrite_worksheet_dimension(path, power_sheet, "A1:B3", reverse_row=4)

        with tempfile.TemporaryDirectory() as directory:
            self.check_enterprise(sid, case, Path(directory), transform_workbook=stale_dimensions)

    def check_enterprise(self,sid,case,root,*,transform_workbook=None,disclosure_cells=()):
        original_spec = industry_module(sid).FORM_SPEC
        case, bindings = reviewed_test_input(sid, case, original_spec)
        with patch("packages.standards.national_default_factors._bindings", return_value=bindings):
            self._check_enterprise(sid, case, root, original_spec, transform_workbook, disclosure_cells)

    def _check_enterprise(self, sid, case, root, original_spec, transform_workbook, disclosure_cells):
        spec = annual_factor_form(sid, original_spec)
        expected=Decimal(case["expected"])
        path=root/"业务人员输入.xlsx"
        write_enterprise_template(path,sid,original_spec)
        book=load_workbook(path)
        for row,(field,_,_) in enumerate((*COMMON_FIELDS,*spec["headers"]),2):
            v=case["header"].get(field)
            if field=="scope_confirmed":
                v="是" if v is True else "否"
            if v is not None:
                book["企业信息"].cell(row,2,v)
        for key,title,_,fields in template_tables(spec):
            for row in case["tables"].get(key,[]):
                book[title].append([row.get(field) for field,_,_ in fields])
        book.save(path)
        book.close()
        if transform_workbook is not None:
            transform_workbook(path)
        repo=SQLiteRecordRepository(root/"records.sqlite")
        projects=ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(root/"projects.sqlite"))
        runtime=StandardRuntime(CatalogQueryService.empty(),record_repository=repo)
        page=EnterpriseAccountingPage(runtime,sid,project_service=projects)
        try:
            for key, edit in page.fields.items():
                raw = case["header"].get(key, "")
                edit.setText(("是" if raw else "否") if isinstance(raw, bool) else str(raw))
            page.confirm.setChecked(case["header"]["scope_confirmed"])
            for key, rows in case["tables"].items():
                page.selector.setCurrentIndex(page.selector.findData(key))
                fields = spec["tables"][key][1]
                for entry in rows:
                    target = page.table.rowCount()
                    page.table.insertRow(target)
                    for column, (field, _, _) in enumerate(fields):
                        raw = entry.get(field, "")
                        text = ("是" if raw else "否") if isinstance(raw, bool) else str(raw)
                        page.table.setItem(target, column, QTableWidgetItem(text))
            page.preview()
            if disclosure_cells:
                self.assertIn("单独报告事项", page.feedback.text())
            manually_entered = page.calculator.calculate(page.canonical())
            self.assertTrue(manually_entered.successful, manually_entered.problems)
            self.assertEqual(manually_entered.result.total_amount, expected)
            page.deleteLater()
            page = EnterpriseAccountingPage(runtime, sid, project_service=projects)
            with patch("packages.ui.enterprise_page.QFileDialog.getOpenFileName", return_value=(str(path), "")):
                page._import()
            self.assertEqual(page.calculator.calculate(page.canonical()).result.total_amount, expected)
            self.assertEqual(len(repo.list_all()),0)
            self.assertTrue(page.save_project())
            project_id=page.project_id
        finally:
            page.deleteLater()
        del page
        path.unlink()
        page=EnterpriseAccountingPage(runtime,sid,project_service=ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(root/"projects.sqlite")))
        try:
            page.open_project(project_id)
            page.calculate()
            self.assertEqual(len(repo.list_all()),1,page.feedback.text())
            rec=repo.get(page.links[-1])
            self.assertEqual(rec.calculation_result.total_amount,expected)
            self.assertEqual(len(projects.get(project_id).units[0].record_ids),1)
            self.assertTrue(rec.parameter_snapshots)
            page.calculate()
            self.assertEqual(len(repo.list_all()),2)
            # A subsequent source change cannot alter the earlier report.
            with patch("packages.application.enterprise_accounting.EnterpriseCalculator.calculate", side_effect=AssertionError("历史记录不得重算")):
                model=build_saved_record_report(repo,rec)
                doc=Document(io.BytesIO(render_report_docx(model)))
            cells=[c.text for t in doc.tables for row in t.rows for c in row.cells]
            self.assertIn("原始填报值", cells)
            input_tables = next(section.tables for section in model.sections if section.section_id == "inputs")
            self.assertEqual(input_tables[0].title, "企业信息")
            activity_titles = {table.title for table in input_tables[1:]}
            for key, rows in case["tables"].items():
                if any(value not in ("", None) for row in rows for value in row.values()):
                    self.assertIn(spec["tables"][key][0], activity_titles)
            self.assertIn("企业合计",cells)
            self.assertIn(str(expected.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),cells)
            for value in disclosure_cells:
                self.assertIn(value, cells)
            self.assertTrue(model.standard_name.startswith(INDUSTRIES[sid][0]))
        finally:
            page.deleteLater()
            self.app.processEvents()



def _annual_case(sid):
    def verify(self):
        with tempfile.TemporaryDirectory() as directory:
            case = fixtures()[sid]
            if sid == GRID:
                reviews = json.loads((CASES / "standalone_factor_acceptance.json").read_text(encoding="utf-8"))
                declaration = reviews[sid]["positive"]
                case = _positive_fixture(case, declaration)
                case["expected"] = declaration["expected"]
                spec = industry_module(sid).FORM_SPEC
                self._check_enterprise(sid, case, Path(directory), spec, None, ())
            else:
                self.check_enterprise(sid, case, Path(directory))
    return verify


for _standard in INDUSTRIES:
    setattr(RegionalDeliveryTests, "test_annual_" + _standard, _annual_case(_standard))
