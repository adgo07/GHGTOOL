"""Windows Qt form geometry and conditional input controls at the supported narrow width."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QPlainTextEdit, QPushButton, QToolButton
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from apps.carbon_accounting_desktop.app import create_main_window
from apps.carbon_accounting_desktop.config import AppConfig
from packages.application.enterprise_accounting import COMMON_FIELDS, INDUSTRIES
from packages.application.enterprise_workbook import template_tables
from packages.application.project_workspaces import ProjectWorkspaceService
from packages.persistence import SQLiteRecordRepository, build_catalog_database
from packages.persistence.projects_repository import SQLiteProjectWorkspaceRepository
from packages.ui.view_models import AppRoute


class NarrowEnterprisePageTests(unittest.TestCase):
    def test_annual_import_preview_and_error_recovery_at_trial_sizes(self):
        app = QApplication.instance() or QApplication([])
        standard = "gbt_32151_8_2023"
        for width, height in ((1366, 768), (1440, 900)):
            with self.subTest(width=width, height=height), TemporaryDirectory() as temporary:
                root = Path(temporary)
                catalog_file = build_catalog_database(output_path=root / "catalog.sqlite")
                config = AppConfig(catalog_database=catalog_file, records_database=root/"records.sqlite",
                                   projects_database=root/"projects.sqlite", user_database=root/"user.sqlite")
                projects = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(config.projects_database))
                with patch.dict(os.environ, {"LOCALAPPDATA": temporary}):
                    win = create_main_window(config, project_service=projects)
                    win.resize(width, height)
                    win.show()
                    app.processEvents()
                    win.activateWindow()
                    shell = win.centralWidget()
                    try:
                        shell._request_standard_accounting(standard)
                        app.processEvents()
                        page = shell.pages[AppRoute.NEW_ACCOUNTING]
                        area = shell.main_scroll_area

                        def in_view(widget):
                            bounds = widget.rect().translated(widget.mapTo(area.viewport(), QPoint()))
                            return area.viewport().rect().contains(bounds)

                        def click(widget):
                            area.ensureWidgetVisible(widget, 0, 8)
                            app.processEvents()
                            self.assertTrue(in_view(widget), widget.text())
                            QTest.mouseClick(widget, Qt.MouseButton.LeftButton)
                            app.processEvents()
                            app.processEvents()

                        year = page.fields["year"]
                        area.ensureWidgetVisible(year, 0, 8)
                        QTest.mouseClick(year, Qt.MouseButton.LeftButton)
                        QTest.keyClicks(year, "abcd")
                        QTest.keyClick(year, Qt.Key.Key_Tab)
                        self.assertIn("四位公历年份", page.feedback.text())
                        year.clear()

                        book_path = root / "企业输入.xlsx"
                        strict_path = root / "含公式和错误值.xlsx"
                        page.workbook.write_template(book_path)
                        book = load_workbook(book_path)
                        locations = {}
                        try:
                            header = {"year": 2026, "enterprise_name": "试用水泥企业", "scope_confirmed": "是"}
                            for row, (key, _, _) in enumerate((*COMMON_FIELDS, *page.spec["headers"]), 2):
                                if key in header:
                                    book["企业信息"].cell(row, 2, header[key])
                            for key, sheet, _, fields in template_tables(page.spec):
                                if key not in ("fuel_solid", "fuel_gas"):
                                    continue
                                original, row, identifier = (("badsolid", 5, "fuel-1") if key == "fuel_solid"
                                                              else ("badgas", 7, "fuel-2"))
                                values = {"id": identifier, "quantity": original, "ncv": "12", "carbon_per_gj": ".025",
                                          "oxidation_pct": "100", **{
                                              f"{field}_factor_basis": "实测：合成检测单"
                                              for field in ("ncv", "carbon_per_gj", "oxidation_pct")
                                          }}
                                for column, (field, _, _) in enumerate(fields, 1):
                                    book[sheet].cell(row, column, values.get(field))
                                    if field == "quantity":
                                        locations[key] = (sheet, f"{get_column_letter(column)}{row}", row, original)
                            book.save(book_path)
                            if width == 1366:
                                for key, raw in (("fuel_solid", "=5+5"), ("fuel_gas", "#VALUE!")):
                                    sheet, cell, _, _ = locations[key]
                                    book[sheet][cell] = raw
                                for key, field_key, raw in (("fuel_solid", "ncv", "bad-heat-xl"),
                                                            ("fuel_gas", "oxidation_pct", "bad-ox-xl")):
                                    sheet, _, row, _ = locations[key]
                                    fields = page.spec["tables"][key][1]
                                    column = next(i for i, field in enumerate(fields, 1) if field[0] == field_key)
                                    book[sheet].cell(row, column, raw)
                                book.save(strict_path)
                        finally:
                            book.close()

                        with patch("packages.ui.enterprise_page.QFileDialog.getOpenFileName",
                                   return_value=(str(book_path), "")) as picker:
                            QTest.mouseClick(shell._navigation_buttons[AppRoute.EXCEL_IMPORT], Qt.MouseButton.LeftButton)
                            app.processEvents()
                            app.processEvents()
                            page = shell.page_stack.currentWidget()
                            self.assertEqual(page.standard_id, standard)
                            self.assertTrue(in_view(page.import_button))
                            self.assertTrue(page.import_button.hasFocus())
                            picker.assert_not_called()
                            if width == 1366:
                                picker.return_value = (str(strict_path), "")
                                original_form = page.canonical()
                                click(page.import_button)
                                self.assertEqual(page.canonical(), original_form)
                                self.assertIn("发现 4 处数值格式问题", page.feedback.text())
                                self.assertIn("=5+5", page.feedback.text())
                                self.assertIn("#VALUE!", page.feedback.text())
                                self.assertTrue(page.import_button.hasFocus())
                                with self.assertRaisesRegex(ValueError, "请输入数值或文字"):
                                    page.workbook.read_input(strict_path, page.unit_id)
                                listed = []

                                def read_all_errors():
                                    dialog = app.activeModalWidget()
                                    if dialog is None:
                                        return
                                    try:
                                        listed.append(dialog.findChild(QPlainTextEdit).toPlainText())
                                    finally:
                                        dialog.accept()

                                detail = page._import_details_button
                                detail_bounds = detail.rect().translated(detail.mapTo(area.viewport(), QPoint()))
                                group = page._import_group
                                group_bounds = group.rect().translated(group.mapTo(area.viewport(), QPoint()))
                                scrollbar = area.verticalScrollBar()
                                self.assertTrue(in_view(detail), (detail_bounds, group_bounds, area.viewport().rect(),
                                                                  scrollbar.value(), scrollbar.maximum()))
                                self.assertTrue(in_view(page.import_button))
                                feedback_start = page.feedback.mapTo(area.viewport(), QPoint(0, page.feedback.fontMetrics().height()))
                                self.assertTrue(area.viewport().rect().contains(feedback_start))
                                QTimer.singleShot(0, read_all_errors)
                                QTest.mouseClick(page._import_details_button, Qt.MouseButton.LeftButton)
                                self.assertEqual(len(listed), 1)
                                for raw in ("=5+5", "#VALUE!", "bad-heat-xl", "bad-ox-xl"):
                                    self.assertIn(raw, listed[0])
                                win.activateWindow()
                                app.processEvents()
                                picker.return_value = (str(book_path), "")
                            click(page.import_button)
                        self.assertIn("发现 2 处数值格式问题", page.feedback.text())
                        for sheet, cell, row, original in locations.values():
                            self.assertIn(f"{sheet} · 第 {row} 行（{cell}）", page.feedback.text())
                            self.assertIn(original, page.feedback.text())
                        self.assertTrue(in_view(page.feedback))
                        repo = SQLiteRecordRepository(config.records_database)
                        self.assertFalse(repo.list_all())

                        self.assertEqual(page.selector.currentData(), "fuel_solid")
                        columns = {field[0]: i for i, field in enumerate(page.spec["tables"]["fuel_solid"][1])}
                        self.assertTrue(page.table.isColumnHidden(columns["id"]))
                        page.show_identifiers.setChecked(True)
                        self.assertEqual(page.table.item(0, columns["id"]).text(), "fuel-1")
                        page.show_identifiers.setChecked(False)
                        quantity_col = columns["quantity"]
                        self.assertEqual((page.table.currentRow(), page.table.currentColumn()), (0, quantity_col))
                        self.assertTrue(page.table.hasFocus())

                        def enter_quantity(text):
                            fields = page.spec["tables"][page.selector.currentData()][1]
                            column = next(i for i, field in enumerate(fields) if field[0] == "quantity")
                            item = page.table.item(0, column)
                            area.ensureWidgetVisible(page.table, 0, 8)
                            page.table.setCurrentCell(0, column)
                            page.table.scrollToItem(item)
                            app.processEvents()
                            point = page.table.visualItemRect(item).center()
                            QTest.mouseClick(page.table.viewport(), Qt.MouseButton.LeftButton, pos=point)
                            QTest.keyClick(page.table, Qt.Key.Key_F2)
                            editor = page.table.viewport().findChild(QLineEdit)
                            self.assertIsNotNone(editor)
                            editor.selectAll()
                            QTest.keyClicks(editor, text)
                            QTest.keyClick(editor, Qt.Key.Key_Return)
                            app.processEvents()
                            self.assertEqual(item.text(), text)

                        enter_quantity("10")
                        page.selector.setCurrentIndex(page.selector.findData("fuel_gas"))
                        enter_quantity("10")
                        preview = next(b for b in page.findChildren(QPushButton) if b.text() == "预览结果")
                        click(preview)
                        self.assertIn("预览 · 年度排放量", page.feedback.text())
                        self.assertIn("22.00", page.feedback.text())
                        self.assertFalse(repo.list_all())
                        page.selector.setCurrentIndex(page.selector.findData("fuel_solid"))
                        enter_quantity("abc")
                        self.assertIn("不是有效数值", page.feedback.text())
                        page.selector.setCurrentIndex(page.selector.findData("clinker"))
                        click(preview)
                        self.assertEqual(page.selector.currentData(), "fuel_solid")
                        self.assertEqual((page.table.currentRow(), page.table.currentColumn()), (0, quantity_col))
                        self.assertTrue(page.table.hasFocus())
                        self.assertIn("abc", page.feedback.text())
                        self.assertIn("第 1 行", page.feedback.text())
                        self.assertIn("12.5", page.feedback.text())
                        self.assertTrue(in_view(page.feedback))
                        self.assertTrue(in_view(page.table))
                        self.assertIsNotNone(page.table.item(0, quantity_col).data(Qt.ItemDataRole.BackgroundRole))
                        self.assertFalse(repo.list_all())

                        enter_quantity("10")
                        self.assertIsNone(page.table.item(0, quantity_col).data(Qt.ItemDataRole.BackgroundRole))
                        click(preview)
                        self.assertIn("22.00", page.feedback.text())
                        self.assertTrue(in_view(page.feedback))
                        self.assertFalse(repo.list_all())
                        calculate = next(b for b in page.findChildren(QPushButton) if b.text()=="计算并保存记录")
                        click(calculate)
                        self.assertIn("请先保存项目", page.feedback.text())
                        self.assertTrue(page.save_button.hasFocus())
                        self.assertTrue(in_view(page.feedback))
                        self.assertTrue(in_view(page.save_button))
                        QTest.keyClick(page.save_button, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
                        app.processEvents()
                        self.assertIsNotNone(page.saved, page.feedback.text())
                        self.assertFalse(repo.list_all())
                        click(calculate)
                        click(calculate)
                        self.assertEqual(len(repo.list_all()), 2)

                        completions = []

                        def search_saved_project():
                            dialog = app.activeModalWidget()
                            if dialog is None:
                                return
                            try:
                                search = dialog.findChild(QComboBox)
                                search.setEditText("水泥")
                                search.completer().setCompletionPrefix("水泥")
                                completions.extend(search.completer().completionModel().index(row, 0).data()
                                                   for row in range(search.completer().completionCount()))
                                if completions:
                                    index = search.findText(completions[0])
                                    search.setCurrentIndex(index)
                                    search.setEditText(search.itemText(index))
                                    confirm = next(button for button in dialog.findChildren(QPushButton)
                                                   if button.text() == "打开项目")
                                    QTest.mouseClick(confirm, Qt.MouseButton.LeftButton)
                            finally:
                                if dialog.isVisible():
                                    dialog.reject()

                        open_project = next(b for b in page.findChildren(QPushButton) if b.text()=="打开项目")
                        area.ensureWidgetVisible(open_project, 0, 8)
                        app.processEvents()
                        QTimer.singleShot(0, search_saved_project)
                        QTest.mouseClick(open_project, Qt.MouseButton.LeftButton)
                        app.processEvents()
                        app.processEvents()
                        self.assertEqual(len(completions), 1)
                        self.assertIn("试用水泥企业", completions[0])
                        self.assertIn("已打开项目", page.feedback.text())

                        widest = max(page.spec["tables"], key=lambda key: len(page.spec["tables"][key][1]))
                        page.selector.setCurrentIndex(page.selector.findData(widest))
                        app.processEvents()
                        viewport_width = area.viewport().width()
                        self.assertLessEqual(page.minimumSizeHint().width(), viewport_width)
                        area.ensureWidgetVisible(page.row_factor_library, 0, 8)
                        self.assertTrue(in_view(page.row_factor_library))
                        scroll = page.table.horizontalScrollBar()
                        self.assertGreater(scroll.maximum(), 0)
                        self.assertTrue(page.wide_table_hint.isVisible())
                        scroll.setValue(scroll.maximum())
                        last = page.table.columnCount() - 1
                        self.assertLessEqual(page.table.columnViewportPosition(last) + page.table.columnWidth(last),
                                             page.table.viewport().width())
                    finally:
                        win.hide()
                        win.deleteLater()
                        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                        app.processEvents()

    def test_native_navigation_dimensions_and_emission_source_choices(self):
        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            catalog_file = build_catalog_database(output_path=root / "catalog.sqlite")
            config = AppConfig(catalog_database=catalog_file, records_database=root/"records.sqlite",
                               projects_database=root/"projects.sqlite", user_database=root/"user.sqlite")
            with patch.dict(os.environ, {"LOCALAPPDATA": temporary}):
                win = create_main_window(config)
                win.show()
                win.resize(960, 640)
                self.assertEqual(win.width(), 960)
                shell = win.centralWidget()
                try:
                    shell._request_standard_accounting("gbt_32151_22_2024")
                    for sid in INDUSTRIES:
                        with self.subTest(standard=sid):
                            combo = shell.standard_selector
                            index = combo.findData(sid)
                            self.assertGreaterEqual(index, 0)
                            combo.setCurrentIndex(index)
                            combo.activated.emit(index)
                            app.processEvents()
                            page = shell.pages[AppRoute.NEW_ACCOUNTING]
                            self.assertEqual(page.standard_id, sid)
                            self.assertTrue(combo.isVisible())
                            viewport = shell.main_scroll_area.viewport().width()
                            self.assertLessEqual(page.minimumSizeHint().width(), viewport)
                            self.assertGreaterEqual(min(e.width() for e in page.fields.values()), 95)
                            self.assertEqual(page.selector.count(), len(page.spec["tables"]))
                            for idx in range(page.selector.count()):
                                page.selector.setCurrentIndex(idx)
                                self.assertTrue(page.table.horizontalHeaderItem(0).toolTip())
                            trials = [b for b in page.findChildren(QPushButton) if b.text()=="分项试算"]
                            self.assertEqual(len(trials),1)
                    # Switch back to an already constructed industry, update its source status
                    # using the actual menu, and round-trip that choice through canonical input.
                    shell._request_standard_accounting("gbt_32151_22_2024")
                    page = shell.pages[AppRoute.NEW_ACCOUNTING]
                    button = next(b for b in page.findChildren(QToolButton) if b.accessibleName()=="选择已确认不涉及的排放源")
                    menu = button.menu()
                    choices = {a.text():a for a in menu.actions()}
                    menu.aboutToShow.emit()
                    choices["无"].trigger()
                    self.assertEqual(page.fields["absent_sources"].text(), "无")
                    choices["肠道甲烷"].trigger()
                    self.assertEqual(page.fields["absent_sources"].text(), "肠道甲烷")
                    bool_field = page.fields["has_biogas_flare"].parentWidget()
                    self.assertIsInstance(bool_field, QComboBox)
                    bool_field.setCurrentText("否")
                    canonical = page.canonical().unpack()
                    self.assertEqual(canonical["header"]["has_biogas_flare"],"否")
                    self.assertEqual(canonical["header"]["absent_sources"],"肠道甲烷")
                    page.saved = page.canonical()
                finally:
                    # This test examines layout only and does not persist real user state.
                    win.hide()
                    win.deleteLater()
                    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                    app.processEvents()
