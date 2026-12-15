"""End-to-end Excel project workflow: preview, save, reopen, calculate and browse."""

from __future__ import annotations

from contextlib import closing
from dataclasses import replace
from decimal import Decimal
from io import BytesIO
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from openpyxl import load_workbook

from apps.carbon_accounting_desktop.app import create_main_window
from apps.carbon_accounting_desktop.config import AppConfig
from packages.application import ProjectWorkspaceService
from packages.application.carbon_accounting import CarbonAccountingUseCase
from packages.application.canonical_input_codec import encode_canonical_input
from packages.core.models import RecordStatus
from packages.excel.templates import ExcelTemplateService
from packages.persistence import (
    InMemoryRecordRepository,
    SQLiteProjectWorkspaceRepository,
    SQLiteRecordRepository,
    build_catalog_database,
)
from packages.reference_data import DEFAULT_SOURCE_PATH
from tests.ui_tree_helpers import desktop_excel_page
from packages.ui.view_models import AppRoute
from tests.appendix_b_import_fixture import set_annual_import_context, write_natural_gas_workbook


class _FailingRecordRepository(InMemoryRecordRepository):
    def create_with_details(self, record, **kwargs) -> None:
        raise OSError("测试记录库写入失败")


class Rs03ExcelProjectWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        from tests.carbon_national_fixture import GAS_SCOPES, HEAT_SCOPES, POWER_SCOPES, patch_carbon_factors

        self.enterContext(patch_carbon_factors(*GAS_SCOPES, *HEAT_SCOPES, *POWER_SCOPES))
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.catalog_path = build_catalog_database(DEFAULT_SOURCE_PATH, self.root / "catalog.sqlite")
        self.records_path = self.root / "records.sqlite"
        self.projects_path = self.root / "projects.sqlite"
        self.records = SQLiteRecordRepository(self.records_path)
        self.projects = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(self.projects_path))
        self.window = create_main_window(
            AppConfig(
                catalog_database=self.catalog_path,
                records_database=self.records_path,
                projects_database=self.projects_path,
            ),
            record_repository=self.records,
            project_service=self.projects,
        )
        self.window.show()
        self.shell = self.window.centralWidget()
        self.page = self.shell.pages[AppRoute.EXCEL_IMPORT]
        self._set_import_context()
        self.workbook_path = self._appendix_b_workbook()

    def tearDown(self) -> None:
        with patch("packages.ui.excel_import_page.ExcelImportPage.confirm_project_close", return_value=True):
            self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        self.directory.cleanup()

    def _set_import_context(self, *, enterprise_name: str = "RS03 项目工作流企业") -> None:
        set_annual_import_context(self.page, 2025, enterprise_name)

    def _appendix_b_workbook(self) -> Path:
        return write_natural_gas_workbook(self.root / "导入源.xlsx")

    def test_single_unit_keeps_its_original_cell_lexical_after_source_changes(self) -> None:
        original_bytes = self.workbook_path.read_bytes()
        original_digest = hashlib.sha256(original_bytes).hexdigest()
        self.page._preview_workbook(self.workbook_path)
        preview = self.page._last_preview
        self.assertEqual(preview.provenance.workbook_sha256, original_digest)
        self.assertEqual(len(preview.units), 1)
        self.assertTrue(preview.units[0].can_calculate, preview.units[0].errors)

        imported_unit_id = preview.units[0].unit_id
        imported_input = preview.units[0].input_value
        self.assertEqual(imported_input.fuel_inputs[0].activity.value, Decimal("1.25"))
        changed = load_workbook(self.workbook_path)
        changed["B.2"]["B14"] = 99
        changed.save(self.workbook_path)
        changed.close()
        self.assertNotEqual(hashlib.sha256(self.workbook_path.read_bytes()).hexdigest(), original_digest)
        self.workbook_path.unlink()

        self.page.project_name.setText("附录B导入证据")
        self.page.save_project_button.click()
        self.app.processEvents()
        saved = self.projects.list_all()[0]
        self.assertEqual(len(saved.units), 1)
        unit = saved.units[0]
        self.assertEqual(unit.canonical_input, imported_input)
        self.assertEqual(self.records.list_all(), ())
        provenance = unit.ingress_provenance
        self.assertEqual(provenance["source"], "EXCEL_APPENDIX_B")
        self.assertEqual(provenance["workbook"]["sha256"], original_digest)
        self.assertEqual(provenance["accounting_unit"]["importer_unit_id"], imported_unit_id)
        evidence = provenance["numeric_cell_evidence"]
        activity = next(item for item in evidence if item["sheet"] == "B.2" and item["cell"] == "B14")
        self.assertEqual(activity["raw_numeric_lexical"], "1.25")
        self.assertEqual(activity["normalized_decimal_lexical"], "1.25")

    def _preview_and_save(self, *, confirm_power_factors: bool = False) -> tuple[str, object]:
        with patch("packages.ui.pages.QMessageBox.warning"):
            self.page._preview_workbook(self.workbook_path)
        if confirm_power_factors:
            self.assertFalse(self.page._last_preview.units[0].can_calculate)
            presentation = self.page.excel_presentation
            self.assertFalse(presentation.retry_button.isEnabled())
            for location in ("B.8!D3", "B.8!D4"):
                choice = presentation.choices[location]
                choice.setCurrentIndex(choice.findText("采用本次国家库候选"))
            self.assertTrue(presentation.retry_button.isEnabled())
            presentation.retry_button.click()
        self.assertIsNotNone(self.page._last_preview)
        imported_input = self.page._last_preview.units[0].input_value
        self.imported_unit_id = self.page._last_preview.units[0].unit_id
        self.assertEqual(self.records.list_all(), ())
        self.assertEqual(len(self.page._last_preview.units), 1)
        self.assertTrue(self.page._last_preview.units[0].can_calculate)

        self.page.project_name.setText("RS03 有效核算单元项目")
        self.page.save_project_button.click()
        self.app.processEvents()
        projects = self.projects.list_all()
        self.assertEqual(len(projects), 1)
        self.assertGreaterEqual(self.page.saved_projects.findData(projects[0].project_id), 0)
        self.assertEqual(self.records.list_all(), ())
        return projects[0].project_id, imported_input

    def test_preview_saves_only_valid_units_and_reopens_without_source_workbook(self) -> None:
        project_id, imported_input = self._preview_and_save()
        saved = self.projects.get(project_id)
        self.assertIsNotNone(saved)
        self.assertEqual(saved.name, "RS03 有效核算单元项目")
        self.assertEqual(len(saved.units), 1)
        unit = saved.units[0]
        self.assertNotEqual(unit.unit_id, self.imported_unit_id)
        self.assertEqual(unit.canonical_input, imported_input)
        self.assertEqual(
            unit.input_fingerprint,
            hashlib.sha256(encode_canonical_input(imported_input).encode("utf-8")).hexdigest(),
        )
        self.assertEqual(unit.record_ids, ())
        self.assertEqual(self.records.list_all(), ())

        provenance = unit.ingress_provenance
        self.assertIsNotNone(provenance)
        self.assertEqual(provenance["source"], "EXCEL_APPENDIX_B")
        numeric = provenance["numeric_cell_evidence"]
        activity_cell = next(item for item in numeric if item["sheet"] == "B.2" and item["cell"] == "B14")
        self.assertEqual(activity_cell["raw_numeric_lexical"], "1.25")
        self.assertEqual(activity_cell["normalized_decimal_lexical"], "1.25")
        encoded_provenance = json.dumps(provenance, ensure_ascii=False)
        self.assertIn("EXCEL_APPENDIX_B", encoded_provenance)
        self.assertIn("template_id", encoded_provenance)

        self.workbook_path.unlink()
        restarted_projects = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(self.projects_path))
        reopened = desktop_excel_page(
            catalog_service=self.shell.catalog_service,
            calculation_use_case=self.shell.calculation_use_case,
            project_service=restarted_projects,
            record_repository=self.records,
        )
        self.assertEqual(reopened.saved_projects.currentData(), project_id)
        self.assertTrue(reopened.open_project_button.isEnabled())
        reopened.existing_project_toggle.click()
        reopened.open_project_button.click()
        self.assertIsNone(reopened._last_workbook_path)
        self.assertEqual(reopened._selected_unit().canonical_input, imported_input)
        self.assertIn("预览排放总量", reopened.preview_text.toPlainText())
        self.assertIs(reopened.preview_use_case.calculator, self.shell.calculation_use_case.calculator)
        self.assertEqual(self.records.list_all(), ())

    def test_mixed_source_golden_from_workbook_to_saved_report(self) -> None:
        """天然气、脱硫与双向电热的独立合成算例。"""
        from packages.application.reporting import build_saved_record_report
        from packages.infrastructure.reporting import render_report_docx
        from docx import Document

        workbook = load_workbook(self.workbook_path)
        try:
            for sheet, entries in {
                "B.7": {"A3": "脱硫剂", "B3": 10, "J3": "缺省值", "K3": "缺省值", "L3": "缺省值"},
                "B.8": {"B3": "电网电力", "C3": 100, "D3": 0.4321, "C4": 2, "D4": 0.4321},
                "B.9": {"B3": "饱和蒸汽", "C3": 1, "F3": 2800, "H3": "已知焓", "I3": "缺省值",
                        "J3": "边界外", "B4": "过热蒸汽", "C4": 0.5, "F4": 2800,
                        "H4": "已知焓", "I4": "缺省值"},
            }.items():
                for cell, value in entries.items():
                    workbook[sheet][cell] = value
            workbook.save(self.workbook_path)
        finally:
            workbook.close()

        project_id, _ = self._preview_and_save(confirm_power_factors=True)
        self.workbook_path.unlink()
        self.assertTrue(self.page.open_project(project_id))
        self.page.calculate_button.click()
        record, = self.records.list_all()
        totals = self.records.get_trace_snapshot(record.record_id)["aggregations"]
        for key, expected in {"ES": "28.239123495", "EI": "42.4718", "ET": "70.710923495"}.items():
            self.assertEqual(Decimal(totals[key]), Decimal(expected), key)
        self.assertEqual(record.calculation_result.total_amount, Decimal("70.710923495"))
        self.assertEqual(self.projects.get(project_id).units[0].record_ids, (record.record_id,))

        model = build_saved_record_report(self.records, record)
        self.assertTrue(model.compact_pagination)
        document = Document(BytesIO(render_report_docx(model)))
        cells = {cell.text for table in document.tables for row in table.rows for cell in row.cells}
        self.assertIn("28.24", cells)
        self.assertIn("70.71", cells)

    def test_repeated_formal_calculation_appends_records_with_frozen_import_evidence(self) -> None:
        project_id, _ = self._preview_and_save()
        self.assertTrue(self.page.open_project(project_id))
        self.assertTrue(self.page.calculate_button.isEnabled())

        created_record_ids = []
        self.page.record_created.connect(created_record_ids.append)
        self.page.calculate_button.click()
        self.app.processEvents()
        first = self.records.list_all()
        self.assertEqual(len(first), 1)
        self.assertIn(first[0].status, {RecordStatus.COMPLETED, RecordStatus.COMPLETED_WITH_WARNINGS})

        self.page.calculate_button.click()
        self.app.processEvents()
        records = self.records.list_all()
        self.assertEqual(set(created_record_ids), {records[0].record_id, records[1].record_id})
        self.assertEqual(len(records), 2)
        self.assertNotEqual(records[0].record_id, records[1].record_id)
        saved = self.projects.get(project_id)
        self.assertEqual(len(saved.units[0].record_ids), 2)
        self.assertEqual(set(saved.units[0].record_ids), {item.record_id for item in records})

        requested_record_ids = []
        self.page.record_requested.connect(requested_record_ids.append)
        self.assertEqual(self.page.unit_record_selector.currentData(), created_record_ids[-1])
        self.page.open_record_button.click()
        self.assertEqual(requested_record_ids, [created_record_ids[-1]])
        self.assertEqual(self.page.open_record_button.property("visualRole"), "primary")
        self.assertEqual(self.page.calculate_button.property("visualRole"), "secondary")
        self.assertEqual(len(self.records.list_all()), 2)
        selected_record_index = self.page.unit_record_selector.findData(records[1].record_id)
        self.assertGreaterEqual(selected_record_index, 0)
        self.page.unit_record_selector.setCurrentIndex(selected_record_index)
        self.page.open_history_record_button.click()
        self.assertEqual(requested_record_ids, [created_record_ids[-1], records[1].record_id])
        self.page.open_record_button.click()
        self.assertEqual(requested_record_ids[-1], created_record_ids[-1])
        self.assertEqual(len(self.records.list_all()), 2)

        for record in records:
            raw = self.records.get_raw_input_snapshot(record.record_id)
            self.assertIn("ingress_provenance", raw)
            self.assertEqual(raw["ingress_provenance"]["source"], "EXCEL_APPENDIX_B")
            self.assertEqual(
                raw["ingress_provenance"]["numeric_cell_evidence"][0]["raw_numeric_lexical"],
                "1.25",
            )

    def test_blocked_calculation_and_record_write_failure_do_not_claim_completion(self) -> None:
        project_id, _ = self._preview_and_save()
        workspace = self.projects.get(project_id)
        blocked_unit = replace(
            workspace.units[0],
            canonical_input=replace(workspace.units[0].canonical_input, boundary_confirmed=False),
        )
        self.projects.save(replace(workspace, units=(blocked_unit,)))
        self.assertTrue(self.page.open_project(project_id))
        self.page.calculate_button.click()
        self.app.processEvents()
        self.assertEqual(self.records.list_all(), ())
        self.assertIn("未通过校验", self.page.status_label.text())

        valid_unit = replace(
            blocked_unit,
            canonical_input=replace(blocked_unit.canonical_input, boundary_confirmed=True),
        )
        self.projects.save(replace(self.projects.get(project_id), units=(valid_unit,)))
        failing_store = _FailingRecordRepository()
        failing_use_case = CarbonAccountingUseCase(self.shell.calculation_use_case.calculator, failing_store)
        failing_page = desktop_excel_page(
            catalog_service=self.shell.catalog_service,
            calculation_use_case=failing_use_case,
            project_service=self.projects,
            record_repository=failing_store,
        )
        with patch("packages.ui.pages.QMessageBox.warning"):
            self.assertTrue(failing_page.open_project(project_id))
            failing_page.calculate_button.click()
            self.app.processEvents()
        self.assertEqual(failing_store.list_all(), ())
        self.assertIn("正式记录保存失败", failing_page.status_label.text())
        self.assertNotIn("已完成", failing_page.status_label.text())

    def test_record_exists_when_project_link_save_fails_and_no_automatic_recalculation(self) -> None:
        project_id, _ = self._preview_and_save()
        self.assertTrue(self.page.open_project(project_id))
        with closing(sqlite3.connect(self.projects_path)) as connection:
            connection.execute(
                "CREATE TRIGGER fail_project_update BEFORE UPDATE ON projects "
                "BEGIN SELECT RAISE(ABORT, 'test project write failure'); END"
            )
            connection.commit()
        with patch("packages.ui.pages.QMessageBox.warning"):
            self.page.calculate_button.click()
            self.app.processEvents()

        records = self.records.list_all()
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertIn("记录已保存，但项目关联失败", self.page.status_label.text())
        self.app.processEvents()
        self.assertEqual(len(self.records.list_all()), 1)
        before_recovery = self.projects.get(project_id)
        self.assertEqual(before_recovery.units[0].record_ids, ())
        self.assertIsNone(before_recovery.units[0].result_snapshot)

        with closing(sqlite3.connect(self.projects_path)) as connection:
            connection.execute("DROP TRIGGER fail_project_update")
            connection.commit()
        recovered_service = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(self.projects_path))
        recovered = recovered_service.get(project_id)
        self.assertEqual(recovered.units[0].record_ids, (record.record_id,))
        self.assertEqual(recovered.units[0].result_snapshot["record_id"], record.record_id)
        self.assertEqual(
            recovered.units[0].input_fingerprint,
            hashlib.sha256(encode_canonical_input(recovered.units[0].canonical_input).encode("utf-8")).hexdigest(),
        )
        with closing(sqlite3.connect(self.projects_path)) as connection:
            pending_count = connection.execute("SELECT COUNT(*) FROM pending_record_links").fetchone()[0]
        self.assertEqual(pending_count, 0)
        self.assertEqual(len(self.records.list_all()), 1)

    def test_opening_canonical_project_from_manual_accounting_routes_to_excel(self) -> None:
        self.shell.navigate(AppRoute.NEW_ACCOUNTING)
        accounting_page = self.shell.pages[AppRoute.NEW_ACCOUNTING]
        self.shell.navigate(AppRoute.EXCEL_IMPORT)
        project_id, _ = self._preview_and_save()
        self.shell.navigate(AppRoute.NEW_ACCOUNTING)
        index = accounting_page.saved_projects.findData(project_id)
        self.assertGreaterEqual(index, 0)
        accounting_page.saved_projects.setCurrentIndex(index)
        accounting_page._open_selected_project()
        self.app.processEvents()

        self.assertEqual(self.shell.current_route, AppRoute.EXCEL_IMPORT)
        self.assertEqual(self.page._workspace.project_id, project_id)
        self.assertIsNotNone(self.page._selected_unit().canonical_input)
        self.assertEqual(self.page._selected_unit().record_ids, ())

    def test_failed_new_import_disables_the_previously_open_project_calculation(self) -> None:
        project_id, _ = self._preview_and_save()
        self.assertTrue(self.page.open_project(project_id))
        self.assertTrue(self.page.calculate_button.isEnabled())
        self.assertEqual(self.records.list_all(), ())

        bad_path = self.root / "坏工作簿.xlsx"
        workbook = load_workbook(BytesIO(ExcelTemplateService.default().read_bytes()))
        workbook["B.2"]["B14"] = "=1+1"
        workbook.save(bad_path)
        workbook.close()
        self.page._preview_workbook(bad_path)

        self.assertIsNone(self.page._workspace)
        self.assertIsNotNone(self.page._last_preview)
        self.assertFalse(self.page._last_preview.units[0].can_calculate)
        self.assertFalse(self.page.calculate_button.isEnabled())
        self.assertFalse(self.page.save_project_button.isEnabled())
        self.assertEqual(self.records.list_all(), ())
        self.assertIsNotNone(self.projects.get(project_id))
        from packages.ui.dialogs import MessageBox
        with patch.object(MessageBox, "question", return_value=MessageBox.StandardButton.Discard):
            self.assertTrue(self.page.open_project(project_id))
        self.assertTrue(self.page.calculate_button.isEnabled())
        self.assertEqual(self.records.list_all(), ())

    def test_formal_calculation_is_disabled_when_dependencies_are_missing(self) -> None:
        unconfigured = desktop_excel_page()
        self.assertFalse(unconfigured.calculate_button.isEnabled())
        self.assertFalse(unconfigured.save_project_button.isEnabled())
        self.assertIn("正式核算尚未配置", unconfigured.status_label.text())


    def test_saved_context_never_displays_new_import_draft_or_writes_defaults(self) -> None:
        project_id, _ = self._preview_and_save()
        saved_before = self.projects.get(project_id)
        canonical_before = encode_canonical_input(saved_before.units[0].canonical_input)
        self.page._select_workbook(self.workbook_path)
        self._set_import_context(enterprise_name="仅属于新导入草稿的企业")
        self.assertTrue(self.page.open_project(project_id))
        self.app.processEvents()
        self.assertTrue(self.page.import_context_panel.isHidden())
        self.assertFalse(self.page.saved_context_label.isHidden())
        self.assertIn("RS03 项目工作流企业", self.page.saved_context_label.text())
        self.assertNotIn("仅属于新导入草稿的企业", self.page.saved_context_label.text())
        self.assertIn("2025-01-01", self.page.saved_context_label.text())
        self.assertIn("未保存电力地区条目", self.page.saved_context_label.text())
        self.assertEqual(encode_canonical_input(self.projects.get(project_id).units[0].canonical_input), canonical_before)
        self.assertEqual(len(self.records.list_all()), 0)
        self.page._select_workbook(self.workbook_path)
        self.assertFalse(self.page.import_context_panel.isHidden())
        self.assertEqual(self.page.import_enterprise_name.text(), "仅属于新导入草稿的企业")
        self.assertTrue(self.page.preview_panel.details.isHidden())
        self.assertTrue(self.page.preview_panel.units.isHidden())
        self.assertFalse(self.page.save_project_button.isEnabled())
        self.assertFalse(self.page.calculate_button.isEnabled())

    def test_preview_survives_cancelled_close_and_replacement(self):
        from packages.ui.dialogs import MessageBox

        self.shell.navigate(AppRoute.EXCEL_IMPORT)
        self.page._select_workbook(self.workbook_path)
        self.page.preview_button.click()
        self.app.processEvents()
        self.app.processEvents()
        preview = self.page._last_preview
        self.assertIsNotNone(preview)
        self.assertTrue(self.page.preview_panel.summary.hasFocus())
        with patch.object(MessageBox, "question", return_value=MessageBox.StandardButton.Cancel):
            self.assertFalse(self.window.close())
            self.page._select_workbook(self.root / "另一份.xlsx")
            self.assertIs(self.page._last_preview, preview)
            self.page.import_enterprise_name.setText("修改后的企业")
            self.assertFalse(self.shell.confirm_before_close())
        with patch.object(MessageBox, "question", return_value=MessageBox.StandardButton.Discard):
            self.page._select_workbook(self.root / "另一份.xlsx")
        self.assertTrue(self.shell.confirm_before_close())
        self.assertEqual(self.records.list_all(), ())

    def test_context_edit_requires_recheck_before_saving_any_project(self) -> None:
        self.page._preview_workbook(self.workbook_path)
        self.assertTrue(self.page.save_project_button.isEnabled())
        self.page.import_enterprise_name.setText("修改后的企业")
        self.assertIsNone(self.page._last_preview)
        self.assertFalse(self.page.save_project_button.isEnabled())
        self.assertFalse(self.page.calculate_button.isEnabled())
        self.assertEqual(len(self.projects.list_all()), 0)
        self.assertEqual(len(self.records.list_all()), 0)
        self.page.preview_button.click()
        self.assertTrue(self.page.save_project_button.isEnabled())
        self.assertEqual(self.page._last_preview.units[0].input_value.enterprise_name, "修改后的企业")
        self.assertEqual(len(self.records.list_all()), 0)


if __name__ == "__main__":
    unittest.main()
