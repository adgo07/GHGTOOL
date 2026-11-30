"""Real Qt input and Appendix-B input share formal, persisted business totals."""
from dataclasses import asdict
from decimal import Decimal
from io import BytesIO
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from openpyxl import load_workbook
from PySide6.QtWidgets import QApplication
from docx import Document
from apps.carbon_accounting_desktop.app import create_main_window
from packages.application.reporting.service import build_saved_record_report
from packages.infrastructure.reporting.word_renderer import render_report_docx
from apps.carbon_accounting_desktop.config import AppConfig
from packages.core.models import PeriodType
from packages.excel.templates import ExcelTemplateService
from packages.persistence import SQLiteRecordRepository, SQLiteProjectWorkspaceRepository, build_catalog_database
from packages.application import ProjectWorkspaceService
from packages.reference_data import DEFAULT_SOURCE_PATH
from packages.ui.view_models import AppRoute


class AppendixBGuiParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_gui_and_workbook_save_same_es_et_and_preview_writes_no_record(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = build_catalog_database(DEFAULT_SOURCE_PATH, root / "catalog.sqlite")
            records = SQLiteRecordRepository(root / "records.sqlite")
            window = create_main_window(
                AppConfig(catalog_database=catalog, records_database=root / "records.sqlite",
                          projects_database=root / "projects.sqlite"),
                record_repository=records,
                project_service=ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(root / "projects.sqlite")),
            )
            window.show()
            shell = window.centralWidget()
            shell.navigate(AppRoute.NEW_ACCOUNTING)
            self.app.processEvents()
            gui = shell.pages[AppRoute.NEW_ACCOUNTING]
            try:
                gui.period_year.setValue(2025)
                gui.enterprise_name.setText("Excel与界面正式核算一致性")
                gui.boundary_confirmed.setChecked(True)
                for status in gui._source_statuses.values():
                    status.setCurrentIndex(status.findData("NOT_INVOLVED"))
                gui._toggle_source_group("electricity")
                row = gui._energy_family_rows["electricity"][0]
                row.amount.setText("12.34")
                row.factor_mode.setCurrentIndex(row.factor_mode.findData("MANUAL"))
                row.manual_factor.setText("0.5")
                source_note = "合成年度购电因子及期间口径示例 E-08"
                row.electricity_source.setText(source_note)
                before = asdict(gui._input(increment=False, render_electricity=False))
                before["reporting_data"].pop("purchased_green_usage")
                before["reporting_data"].pop("purchased_green_mwh")
                legacy_fingerprint = gui._fingerprint_business_input(before)
                self.assertEqual(gui._current_business_fingerprint(), legacy_fingerprint)
                gui.reporting_fields["purchased_green_usage"].setText("未使用外购绿色电力")
                gui.reporting_fields["purchased_green_mwh"].setText("0")
                self.assertNotEqual(gui._current_business_fingerprint(), legacy_fingerprint)
                gui.quick_calculate_button.click()
                self.app.processEvents()
                self.assertEqual(len(records.list_all()), 1)
                gui_record = records.get(gui._latest_record_id)

                workbook = load_workbook(BytesIO(ExcelTemplateService.default().read_bytes()))
                workbook["B.8"]["B3"] = "电网电力"
                workbook["B.8"]["C3"] = Decimal("12.34")
                workbook["B.8"]["D3"] = Decimal("0.5")
                workbook["B.8"]["A4"] = "购入"
                workbook["B.8"]["B4"] = "非化石电力"
                workbook["B.8"]["C4"] = Decimal("8")
                source = root / "实际界面一致性.xlsx"
                workbook.save(source)  # Disposable test input; never the downloadable master.
                workbook.close()
                source_bytes = source.read_bytes()
                shell.navigate(AppRoute.EXCEL_IMPORT)
                self.app.processEvents()
                excel = shell.pages[AppRoute.EXCEL_IMPORT]
                excel.import_period_type.setCurrentIndex(excel.import_period_type.findData(PeriodType.ANNUAL))
                excel.import_period_start.setText("2025-01-01")
                excel.import_period_end.setText("2025-12-31")
                excel.import_boundary_confirmed.setChecked(True)
                excel.excel_presentation.green_usage.setText("已确认使用外购绿电，年度台账")

                def preview_with_confirmed_source():
                    excel._preview_workbook(source)
                    self.assertFalse(excel._last_preview.units[0].can_calculate)
                    presentation = excel.excel_presentation
                    location = "B.8!D3"
                    selector = presentation.choices[location]
                    selector.setCurrentIndex(selector.findText("使用有据的其他合法来源"))
                    presentation.factor_evidence_inputs[location].setText(source_note)
                    presentation.retry_button.click()

                with patch("packages.ui.pages.QMessageBox.warning") as warning:
                    excel.excel_presentation.green_mwh.setText("9")
                    preview_with_confirmed_source()
                    self.assertFalse(excel._last_preview.units[0].can_calculate)
                    self.assertTrue(any("超过本期" in item.message for item in excel._last_preview.units[0].errors))
                    self.assertEqual(len(records.list_all()), 1)
                    excel.excel_presentation.green_mwh.setText("5")
                    preview_with_confirmed_source()
                    self.assertIsNotNone(excel._last_preview, warning.call_args)
                    self.assertEqual(len(excel._last_preview.units), 1)
                    unit = excel._last_preview.units[0]
                    self.assertTrue(unit.can_calculate, unit.errors)
                    self.assertEqual(len(records.list_all()), 1)
                    excel._save_preview_as_project()
                    self.assertEqual(len(records.list_all()), 1)
                    self.assertTrue(excel.calculate_button.isEnabled(), (excel.status_label.text(), warning.call_args, excel._workspace, excel.unit_selector.currentData()))
                    excel.calculate_button.click()
                    self.app.processEvents()
                    self.assertEqual(len(records.list_all()), 2, warning.call_args)
                excel_record = next(r for r in records.list_all() if r.record_id != gui_record.record_id)
                def totals(record):
                    return {line.line_id: line.amount for line in record.calculation_result.lines
                            if line.line_id in {"CAR-FLD-DIRECT-RESULT", "CAR-FLD-TOTAL-RESULT"}}
                expected = {"CAR-FLD-DIRECT-RESULT": Decimal("0"),
                            "CAR-FLD-TOTAL-RESULT": Decimal("6.17")}
                self.assertEqual(totals(gui_record), expected)
                self.assertEqual(totals(excel_record), expected)
                self.assertEqual(excel_record.calculation_result.total_amount, Decimal("6.17"))
                self.assertEqual(gui_record.calculation_result.total_amount, Decimal("6.17"))
                self.assertEqual(source.read_bytes(), source_bytes)
                for record, quantity, note in (
                    (gui_record, "0", "未使用外购绿色电力"),
                    (excel_record, "5", "已确认使用外购绿电，年度台账"),
                ):
                    reporting = records.get_reporting_snapshot(record.record_id)
                    self.assertEqual(reporting["purchased_green_mwh"], quantity)
                    self.assertEqual(reporting["purchased_green_usage"], note)
                    model = build_saved_record_report(records, record)
                    section = next(section for section in model.sections if section.section_id == "purchased-green-power")
                    self.assertEqual(Decimal(section.tables[0].rows[1].cells[1].value), Decimal(quantity))
                    document = Document(BytesIO(render_report_docx(model)))
                    self.assertTrue(any(note == cell.text for table in document.tables for row in table.rows for cell in row.cells))
                self.assertTrue(excel.open_project(excel._workspace.project_id))
                self.assertFalse(excel.import_period_start.isEnabled())
                self.assertFalse(excel.import_enterprise_name.isEnabled())
                self.assertFalse(excel.import_boundary_confirmed.isEnabled())
                self.assertIn("2025-01-01 至 2025-12-31", excel.preview_text.toPlainText())
                with patch("packages.ui.pages.QMessageBox.warning"):
                    excel._preview_workbook(root / "missing.xlsx")
                self.assertTrue(excel.import_period_start.isEnabled())
                self.assertFalse(excel.calculate_button.isEnabled())
                self.assertIsNone(excel._workspace)
                self.assertEqual(len(records.list_all()), 2)
            finally:
                gui._project_dirty = False
                window.close()
                window.deleteLater()
                self.app.processEvents()
