"""专项G08验收：完成所有可测链后仍如实FAIL来源语义；不进入普通discover。"""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import unittest
from unittest.mock import patch
from tests import test_rs04_golden as golden_tests
from tests.rs04_fixture_helper import G01,fill_gui,workbook
from packages.persistence import SQLiteRecordRepository
from packages.standards.carbon_material import CarbonMaterialCalculator

class G08Acceptance(unittest.TestCase):
    check_totals=golden_tests.RS04GoldenTests.check_totals
    def test_g08_actual_gui_excel_multisource_project_record_and_frozen_word(self):
        from PySide6.QtWidgets import QApplication
        from tests.test_b_material_draft_scope import MaterialDraftScopeTests
        from packages.ui.view_models import AppRoute
        from packages.application.reporting import build_saved_record_report
        from packages.infrastructure.reporting import render_report_docx
        from packages.application import ProjectWorkspaceService
        from packages.persistence import SQLiteProjectWorkspaceRepository
        self.app=QApplication.instance() or QApplication([])
        fixture=MaterialDraftScopeTests();fixture.app=self.app
        with fixture.page() as (gui,projects,root,shell,records):
            fill_gui(gui)
            before=gui._input(increment=False)
            # Preserve genuine form state through the normal project save/reopen path.
            self.assertTrue(gui._save_project())
            project_id=gui._workspace.project_id
            self.assertTrue(gui.open_project_from_home(project_id))
            self.assertEqual(len(records.list_all()),0)
            gui.quick_calculate_button.click();self.app.processEvents()
            self.assertEqual(len(records.list_all()),1,gui.validation_details.toPlainText() if hasattr(gui,'validation_details') else 'GUI未生成正式Record')
            gui_record=records.get(gui._latest_record_id)
            self.assertEqual(gui_record.status.value,G01['expected_status'])
            self.check_totals(gui_record.calculation_result)
            excel=shell.pages[AppRoute.EXCEL_IMPORT]
            path=workbook(root/'RS04完整多源.xlsx')
            excel.import_enterprise_name.setText('RS04合成完整多源')
            excel.import_period_type.setCurrentIndex(excel.import_period_type.findData('ANNUAL'))
            excel.import_period_start.setText('2025-01-01');excel.import_period_end.setText('2025-12-31')
            excel.import_boundary_confirmed.setChecked(True)
            with patch('packages.ui.pages.QMessageBox.warning') as warning:
                excel._preview_workbook(path)
                self.assertIsNotNone(excel._last_preview,warning.call_args)
                unit=excel._last_preview.units[0]
                self.assertTrue(unit.can_calculate,unit.errors)
                from tests.rs04_fixture_helper import input_semantics
                gui_semantics=input_semantics(before);excel_semantics=input_semantics(unit.input_value)
                differences={key:(gui_semantics[key],excel_semantics[key]) for key in gui_semantics if gui_semantics[key]!=excel_semantics[key]}
                self.check_totals(unit.calculation.result)
                self.assertEqual(len(records.list_all()),1)
                excel._save_preview_as_project()
                self.assertEqual(len(records.list_all()),1)
                pid=excel._workspace.project_id
                saved=ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(root/'projects.sqlite')).get(pid)
                self.assertEqual(saved.units[0].canonical_input,unit.input_value)
                self.assertTrue(excel.open_project(pid))
                excel._calculate_selected_unit();excel._calculate_selected_unit()
            self.assertEqual(len(records.list_all()),3)
            ids={record.record_id for record in records.list_all()}
            self.assertEqual(len(ids),3)
            for record in records.list_all():
                self.check_totals(record.calculation_result)
                self.assertEqual(record.status.value,G01['expected_status'])
            # Snapshots remain stable with all current computational access forbidden.
            frozen={record.record_id:build_saved_record_report(records,record) for record in records.list_all()}
            from packages.core import ParameterResolver
            from packages.persistence import SQLiteCatalogRepository
            snapshot=lambda repo,rid:(repo.get_raw_input_snapshot(rid),repo.get_trace_snapshot(rid),repo.get_provenance_snapshot(rid),repo.get_reporting_snapshot(rid),repo.get_report_qualification(rid))
            snapshots={rid:snapshot(records,rid) for rid in ids}
            with patch.object(CarbonMaterialCalculator,'calculate',side_effect=AssertionError('历史不可重算')),patch.object(ParameterResolver,'resolve',side_effect=AssertionError('历史不可重新解析')),patch.object(SQLiteCatalogRepository,'_connection',side_effect=AssertionError('历史不可读当前Catalog')):
                reopened=SQLiteRecordRepository(root/'records.sqlite')
                for record in reopened.list_all():
                    model=build_saved_record_report(reopened,record)
                    self.assertEqual(model,frozen[record.record_id])
                    self.assertEqual(snapshot(reopened,record.record_id),snapshots[record.record_id])
                    self.assertGreater(len(render_report_docx(model)),30000)
            self.assertEqual(len(records.list_all()),3)

            parity_status = 'FAIL' if differences else 'PASS'
            print('G08 evidence: GUI/Excel ten source exact totals, states, project reopen, preview no Record, 3 distinct Records, frozen snapshots and Word replay PASS; source semantic parity ' + parity_status, flush=True)
            self.assertFalse(differences,repr(differences))


if __name__ == '__main__':
    unittest.main()
