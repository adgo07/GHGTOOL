"""Desktop entry, reopen and immutable Word export for the expanded industry catalogue."""
import os
import tempfile
import unittest
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from docx import Document
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QLineEdit, QMessageBox, QStyleOptionViewItem, QMainWindow, QPushButton, QTableWidgetItem

from apps.carbon_accounting_desktop.config import AppConfig
from apps.carbon_accounting_desktop.product import create_shell
from packages.application.catalog_queries import CatalogQueryService
from packages.application.project_workspaces import ProjectWorkspaceService
from packages.application.standard_registry import StandardRuntime
from packages.persistence import SQLiteRecordRepository
from packages.persistence.projects_repository import SQLiteProjectWorkspaceRepository
from packages.ui.enterprise_page import EnterpriseAccountingPage
from packages.ui.view_models import AppRoute
from tests.annual_source_fixture import reviewed_test_input, isolated_source_bindings


GYPSUM = "gbt_32151_39_2025"
MECHANICAL = "gbt_32151_29_2024"


class RemainingEnterpriseDesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    @contextmanager
    def desktop(self, directory):
        records = SQLiteRecordRepository(directory / "records.sqlite")
        projects = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(directory / "projects.sqlite"))
        catalogue = CatalogQueryService.empty()
        runtime = StandardRuntime(catalogue, record_repository=records)
        shell = create_shell(
            AppConfig(), catalog_service=catalogue, project_service=projects, record_repository=records,
            standard_runtime=runtime,
        )
        window = QMainWindow()
        window.setCentralWidget(shell)
        try:
            window.show()
            self.app.processEvents()
            yield shell, records, projects
        finally:
            window.close()
            window.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            self.app.processEvents()

    def open_editor(self, shell, standard):
        shell._request_standard_accounting(standard)
        self.assertIs(shell.current_route, AppRoute.NEW_ACCOUNTING)
        page = shell.pages[AppRoute.NEW_ACCOUNTING]
        self.assertIsInstance(page, EnterpriseAccountingPage)
        self.assertEqual(page.standard_id, standard)
        return page

    def click(self, page, text):
        matches = [button for button in page.findChildren(QPushButton) if button.text() == text]
        self.assertEqual(len(matches), 1, text)
        self.assertTrue(matches[0].isEnabled(), text)
        matches[0].click()
        self.app.processEvents()

    def enter(self, page, table, values, *, row=None):
        index = page.selector.findData(table)
        self.assertGreaterEqual(index, 0, table)
        page.selector.setCurrentIndex(index)
        if row is None:
            self.click(page, "增加一行")
            row = page.table.rowCount() - 1
        # Set the values on the actual editing widget, not on canonical data.
        keys = [key for key, _, _ in page.spec["tables"][table][1]]
        for field, value in values.items():
            page.table.setItem(row, keys.index(field), QTableWidgetItem(str(value)))
        self.app.processEvents()

    def fit_sources(self, page, tables):
        case = {"header": {"year": "2026"}, "tables": tables}
        reviewed, bindings = reviewed_test_input(page.standard_id, case, page.workbook._formula_spec)
        self.enterContext(isolated_source_bindings(bindings))
        return reviewed["tables"]

    def word_from_history(self, shell, records, record_id, destination):
        shell._request_record_view(record_id)
        self.assertIs(shell.current_route, AppRoute.RECORDS)
        detail = shell.pages[AppRoute.RECORDS]
        # Only file selection and modal dialogues are replaced. The export
        # command uses the normal renderer, atomic writer and SQLite audit.
        with (
            patch.object(detail, "_report_supplementary_dialog", return_value={}),
            patch("packages.ui.report_export.choose_export_path", return_value=(str(destination), "")),
            patch("packages.ui.report_export.show_export_success"),
            patch("packages.ui.report_export.QMessageBox.critical") as critical,
            patch("packages.ui.report_export.QMessageBox.warning") as warning,
            patch("packages.application.enterprise_accounting.EnterpriseCalculator.calculate",
                  side_effect=AssertionError("历史记录导出不得重算")),
        ):
            self.click(detail, "导出报告（Word）")
            critical.assert_not_called()
            warning.assert_not_called()
        self.assertTrue(destination.is_file())
        self.assertIsNotNone(records.get(record_id))
        self.assertIn("测试", detail.record_identity.text())
        from packages.ui.export_location import report_export_filename
        self.assertIn("测试_编制稿", report_export_filename(records.get(record_id)))
        doc = Document(destination)
        self.assertIn("测试 · 编制稿", doc.paragraphs[1].text)
        return [[cell.text for cell in row.cells] for table in doc.tables for row in table.rows]

    def test_home_new_and_sidebar_resume_keep_separate_intent(self):
        from PySide6.QtWidgets import QDialogButtonBox, QListWidget

        with tempfile.TemporaryDirectory() as folder, self.desktop(Path(folder)) as (shell, records, projects):
            home = shell.pages[AppRoute.HOME]
            home.entry_buttons[AppRoute.EXCEL_IMPORT].click()
            picker = shell.findChild(QDialog, "standardChoiceDialog")
            self.assertTrue(picker.isVisible())
            picker.reject()
            self.assertIs(shell.current_route, AppRoute.HOME)
            page = self.open_editor(shell, GYPSUM)
            page.fields["year"].setText("2025")
            self.click(page, "保存项目")
            saved_id = page.project_id
            shell.navigate(AppRoute.HOME)
            shell.navigation_buttons[AppRoute.NEW_ACCOUNTING].click()
            self.assertEqual(page.project_id, saved_id)
            shell.navigate(AppRoute.HOME)
            home.entry_buttons[AppRoute.NEW_ACCOUNTING].click()
            picker = next(d for d in shell.findChildren(QDialog, "standardChoiceDialog") if d.isVisible())
            options = picker.findChild(QListWidget)
            self.assertIn("建筑石膏", options.currentItem().text())
            picker.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()
            self.app.processEvents()
            self.assertNotEqual(page.project_id, saved_id)
            self.assertEqual(page.fields["year"].text(), "")
            self.assertIsNotNone(projects.get(saved_id))
            self.assertFalse(records.list_all())

    def test_saved_gypsum_draft_reopens_and_old_record_replays_after_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with self.desktop(folder) as (shell, records, projects):
                page = self.open_editor(shell, GYPSUM)
                page.fields["year"].setText("2026")
                page.fields["enterprise_name"].setText("示例建筑石膏厂")
                page.confirm.setChecked(True)
                self.assertEqual(page.selector.findData("power_out"), -1)
                reviewed = self.fit_sources(page, {
                    "verified_components": [{"fuel": 5}],
                    "power_in": [{"amount": 12, "factor": "0.4", "label": "购入电力A"}],
                    "heat_in": [{"amount": 3, "factor": "0.1"}],
                })
                for table, (row,) in reviewed.items():
                    self.enter(page, table, row)
                self.click(page, "预览结果")
                self.assertIn("10.1", page.feedback.text())
                self.assertEqual(len(records.list_all()), 0)
                self.click(page, "保存项目")
                self.assertEqual(len(records.list_all()), 0)
                self.assertIn("已保存", shell.project_context.text())
                project_id = page.project_id
                saved_input = projects.get(project_id).units[0].canonical_input

            # A fresh shell, runtime, SQLite project store and record store
            # consume only the project saved by the preceding desktop session.
            with self.desktop(folder) as (shell, records, projects):
                shell._request_home_project(project_id)
                page = shell.pages[shell.current_route]
                self.assertIsInstance(page, EnterpriseAccountingPage)
                self.assertEqual(page.standard_id, GYPSUM)
                self.assertEqual(page.canonical(), saved_input)
                self.click(page, "计算并保存记录")
                self.assertEqual(len(records.list_all()), 1, page.feedback.text())
                first = page.links[-1]
                self.assertEqual(records.get(first).calculation_result.total_amount, Decimal("10.1"))
                old_raw = records.get_raw_input_snapshot(first)
                old_trace = records.get_trace_snapshot(first)
                old_params = records.get(first).parameter_snapshots

                self.enter(page, "power_in", {"amount": 20}, row=0)
                self.assertFalse(page.calculate_button.isEnabled())
                self.assertIn("未保存", shell.window().windowTitle())
                page.calculate_button.click()
                self.assertEqual(len(records.list_all()), 1)
                self.click(page, "保存项目")
                self.click(page, "计算并保存记录")
                self.assertEqual(len(records.list_all()), 2, page.feedback.text())
                second = page.links[-1]
                self.assertNotEqual(first, second)
                self.assertEqual(records.get(second).calculation_result.total_amount, Decimal("13.3"))
                self.assertEqual(tuple(projects.get(project_id).units[0].record_ids), (first, second))

                rows = self.word_from_history(shell, records, first, folder / "原建筑石膏核算.docx")
                totals = [r for r in rows if r[0] == "企业合计"]
                self.assertEqual(len(totals), 1)
                self.assertEqual(Decimal(totals[0][1]), Decimal("10.1"))
                self.assertEqual(totals[0][2], "tCO₂")
                self.assertTrue(any("购入电力A" in r for r in rows))
                self.assertEqual(records.get_raw_input_snapshot(first), old_raw)
                self.assertEqual(records.get_trace_snapshot(first), old_trace)
                self.assertEqual(records.get(first).parameter_snapshots, old_params)

    def test_heat_choice_editor_commits_to_formal_record(self):
        with tempfile.TemporaryDirectory() as tmp, self.desktop(Path(tmp)) as (shell, records, _):
            page = self.open_editor(shell, GYPSUM)
            page.fields["year"].setText("2026")
            page.confirm.setChecked(True)
            self.enter(page, "heat_in", {"thermal_mass": 100, "temperature": 80, "factor": "0.05",
                                         "factor_factor_basis": "供热方：合成热力示例 HEAT-01"})
            keys = [k for k, _, _ in page.spec["tables"]["heat_in"][1]]
            self.assertTrue(page.factor_guidance.isVisible())
            basis_header = page.table.horizontalHeaderItem(keys.index("factor_factor_basis"))
            self.assertIn("对应检测报告及批次", basis_header.toolTip())
            model = page.table.model()
            cell = model.index(0, keys.index("heat_method"))
            delegate = page.table.itemDelegate()
            editor = delegate.createEditor(page.table.viewport(), QStyleOptionViewItem(), cell)
            self.assertIsInstance(editor, QComboBox)
            self.assertEqual([editor.itemText(i) for i in range(editor.count())],
                             ["", "热水", "已知蒸汽焓", "干饱和蒸汽", "过热蒸汽"])
            editor.setCurrentText("热水")
            delegate.setModelData(editor, model, cell)
            self.click(page, "保存项目")
            self.click(page, "计算并保存记录")
            self.assertEqual(records.get(page.links[-1]).calculation_result.total_amount, Decimal("1.25604"))

    def test_close_checks_the_uncommitted_table_editor(self):
        with tempfile.TemporaryDirectory() as tmp, self.desktop(Path(tmp)) as (shell, _, projects):
            page = self.open_editor(shell, GYPSUM)
            self.enter(page, "power_in", {"amount": 12})
            self.assertTrue(page.save_project())
            keys = [key for key, _, _ in page.spec["tables"]["power_in"][1]]
            column = keys.index("amount")
            page.table.setCurrentCell(0, column)
            page.table.editItem(page.table.item(0, column))
            editor = self.app.focusWidget()
            self.assertIsInstance(editor, QLineEdit)
            editor.selectAll()
            QTest.keyClicks(editor, "123")
            self.assertEqual(page.table.item(0, column).text(), "12")

            with patch("packages.ui.enterprise_page.MessageBox.question",
                       return_value=QMessageBox.StandardButton.Cancel) as confirm:
                self.assertFalse(shell.confirm_before_close())
            confirm.assert_called_once()
            self.assertEqual(page.table.item(0, column).text(), "123")
            saved = projects.get(page.project_id).units[0].canonical_input
            self.assertEqual(saved.unpack()["tables"]["power_in"][0]["amount"], "12")

    def test_reopening_active_project_uses_saved_input_and_latest_revision(self):
        with tempfile.TemporaryDirectory() as tmp, self.desktop(Path(tmp)) as (shell, records, projects):
            page = self.open_editor(shell, GYPSUM)
            page.fields["enterprise_name"].setText("示例企业")
            page.fields["year"].setText("2025")
            self.assertTrue(page.save_project())
            page.fields["year"].setText("2026")
            with patch("packages.ui.enterprise_page.MessageBox.question",
                       return_value=QMessageBox.StandardButton.Save) as confirm:
                page.open_project(page.project_id)
            confirm.assert_called_once()
            self.assertIn("2025 → 2026", confirm.call_args.args[2])
            self.assertEqual(page.fields["year"].text(), "2026")
            self.assertEqual(page.revision, projects.get(page.project_id).revision)
            self.assertTrue(page.save_project(), page.feedback.text())
            self.assertIn("示例企业 · 2026 年度", page.feedback.text())
            self.assertFalse(records.list_all())

    def test_different_company_can_cancel_overwrite_without_losing_edits(self):
        with tempfile.TemporaryDirectory() as tmp, self.desktop(Path(tmp)) as (shell, records, projects):
            page = self.open_editor(shell, GYPSUM)
            page.fields["enterprise_name"].setText("甲厂")
            self.assertTrue(page.save_project())
            page.fields["enterprise_name"].setText("乙厂<分公司>")
            prompt = {}

            # Inspect this specific dialog at the modal boundary. A global
            # activeModalWidget() may refer to another window in a full run.
            def cancel_update(dialog):
                prompt["text"] = dialog.text()
                prompt["default"] = dialog.defaultButton().text()
                prompt["save"] = dialog.button(QMessageBox.StandardButton.Save).text()
                return QMessageBox.StandardButton.Cancel

            with patch("packages.ui.enterprise_page.MessageBox.exec", new=cancel_update):
                self.assertFalse(page.save_project())
            self.assertIn("甲厂 → 乙厂&lt;分公司&gt;", prompt["text"])
            self.assertEqual(prompt["default"], "取消")
            self.assertEqual(prompt["save"], "更新原项目")
            self.assertEqual(page.fields["enterprise_name"].text(), "乙厂<分公司>")
            self.assertEqual(projects.get(page.project_id).name, "甲厂")
            self.assertFalse(records.list_all())

    def test_project_pickers_distinguish_same_company_across_years(self):
        with tempfile.TemporaryDirectory() as tmp, self.desktop(Path(tmp)) as (shell, _, projects):
            page = self.open_editor(shell, GYPSUM)
            for year in ("2025", "2026"):
                page.new_project()
                page.fields["enterprise_name"].setText("示例企业")
                page.fields["year"].setText(year)
                self.assertTrue(page.save_project())
            self.assertEqual([p.name for p in projects.list_all()], ["示例企业", "示例企业"])
            page.show_project_manager()
            dialog = page.findChild(QDialog, "annualOpenProjectDialog")
            search = dialog.findChild(QComboBox)
            self.assertEqual(search.count(), 2)
            labels = [search.itemText(index) for index in range(search.count())]
            for year in ("2025", "2026"):
                self.assertTrue(any(f"示例企业 · {year} 年度" in label for label in labels))
            dialog.reject()
            self.open_editor(shell, MECHANICAL)
            with patch("packages.ui.shell.InputDialog.getItem", return_value=("", False)) as picker:
                shell._request_home_project_manager()
            entries = picker.call_args.args[3]
            for year in ("2025", "2026"):
                self.assertTrue(any(f"示例企业 · {year} 年度" in entry for entry in entries))

    def test_positive_sales_deduct_once_and_manual_overlap_blocks_record(self):
        with tempfile.TemporaryDirectory() as tmp, self.desktop(Path(tmp)) as (shell, records, _):
            page = self.open_editor(shell, MECHANICAL)
            page.fields["year"].setText("2026")
            page.confirm.setChecked(True)
            reviewed = self.fit_sources(page, {
                "verified_components": [{"fuel": 3}],
                "power_in": [{"amount": 20, "factor": "0.4"}],
                "power_out": [{"amount": 5, "factor": "0.4", "label": "外送电力"}],
            })
            for table, (row,) in reviewed.items():
                self.enter(page, table, row)
            self.enter(page, "welding_co2", {"mass": "2.04", "volume_pct": 20, "molar_mass": "40.8"})
            self.click(page, "保存项目")
            self.click(page, "计算并保存记录")
            self.assertEqual(len(records.list_all()), 1, page.feedback.text())
            record = records.get(page.links[-1])
            # 3 + 20*0.4 - 5*0.4 + 0.44 = 9.44 tCO2e.
            self.assertEqual(record.calculation_result.total_amount, Decimal("9.44"))
            self.assertEqual(record.calculation_result.total_unit, "tCO₂e")
            self.assertTrue(any(item.unit_used == "tCO₂e/tCO₂" and item.value_used == 1
                                for item in record.parameter_snapshots))
            self.enter(page, "verified_components", {
                "power_out": 2, "power_out_factor_basis": "核算报告：合成审核材料 OUT-01｜第 1 项｜合成检测记录及因子计算明细",
            }, row=0)
            self.click(page, "保存项目")
            self.click(page, "计算并保存记录")
            self.assertEqual(len(records.list_all()), 1, page.feedback.text())
            self.assertIn("保留一种", page.feedback.text())


if __name__ == "__main__":
    unittest.main()
