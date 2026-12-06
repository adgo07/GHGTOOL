from __future__ import annotations

import os
import tempfile
from types import SimpleNamespace
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QComboBox,
    QHeaderView,
    QLineEdit,
    QLabel,
    QPushButton,
    QTableWidget,
    QTextEdit,
    QToolButton,
    QWidget,
)

from apps.carbon_accounting_desktop.app import create_main_window
from apps.carbon_accounting_desktop.product import carbon_accounting_view_model
from apps.carbon_accounting_desktop.release_info import APP_NAME, CORE_VERSION, RELEASE_VERSION
from packages.application.project_workspaces import ProjectWorkspaceService
from packages.persistence import SQLiteProjectWorkspaceRepository
import packages.ui.shell as shell_module
from packages.ui.design_tokens import (
    BRAND_AREA_HEIGHT,
    SIDEBAR_WIDTH,
    responsive_page_margin,
)
from packages.ui.shell import AppShell
from packages.core.models import (
    AccountingInput,
    AccountingPeriod,
    AccountingRecord,
    CalculationLine,
    CalculationResult,
    PeriodType,
    RecordStatus,
)
from packages.standards.carbon_material import FuelPath
from packages.ui.view_models import AppRoute
from packages.persistence.in_memory_records import InMemoryRecordRepository
from tests.ui_tree_helpers import dispose_test_widget


def _home_record() -> AccountingRecord:
    standard_id = "gbt_32151_34_2024"
    created_at = datetime(2026, 10, 10, 12, tzinfo=timezone.utc)
    return AccountingRecord(
        record_id="record.home-sample",
        standard_id=standard_id,
        algorithm_version="CAR-SM01-HOME-TEST",
        created_at=created_at,
        input_snapshot=AccountingInput(
            input_id="input.home-sample",
            standard_id=standard_id,
            period=AccountingPeriod(
                PeriodType.ANNUAL,
                date(2025, 1, 1),
                date(2025, 12, 31),
            ),
            enterprise_name="首页记录展示测试企业",
        ),
        calculation_result=CalculationResult(
            result_id="result.home-sample",
            standard_id=standard_id,
            algorithm_version="CAR-SM01-HOME-TEST",
            lines=(
                CalculationLine(
                    "line.home-sample",
                    "source.fuel",
                    "CO2",
                    "12.34",
                    "tCO2",
                ),
            ),
            total_amount="12.34",
            total_unit="tCO2",
            calculated_at=created_at,
        ),
        status=RecordStatus.COMPLETED,
        standard_version="2024",
    )


class G03ShellTest(unittest.TestCase):
    @classmethod

    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._project_directory = tempfile.TemporaryDirectory()
        project_repository = SQLiteProjectWorkspaceRepository(
            Path(self._project_directory.name) / "projects.sqlite"
        )
        self.project_service = ProjectWorkspaceService(project_repository)
        self.record_repository = InMemoryRecordRepository()
        self.window = create_main_window(
            record_repository=self.record_repository,
            project_service=self.project_service,
        )
        self.window.show()
        self.application.processEvents()
        self.shell = self.window.centralWidget()
        self.assertIsInstance(self.shell, AppShell)

    def tearDown(self) -> None:
        self.window.close()
        dispose_test_widget(self.window)
        self.application.processEvents()
        self._project_directory.cleanup()

    def test_shell_starts_on_home_without_sidebar_and_uses_navigation_order(self) -> None:
        shell = self.shell
        sidebar = shell.findChild(QWidget, "sidebar")
        self.assertIsNotNone(sidebar)
        assert sidebar is not None
        self.assertEqual(sidebar.width(), SIDEBAR_WIDTH)
        self.assertTrue(sidebar.isHidden())
        self.assertEqual(
            [button.text() for button in shell.navigation_buttons.values()],
            [
                "首页",
                "标准库",
                "新建核算",
                "表格导入",
                "核算记录",
                "参数与因子库",
                "设置",
            ],
        )
        self.assertTrue(shell.navigation_buttons[AppRoute.HOME].isChecked())
        self.assertFalse(shell.navigation_buttons[AppRoute.EXCEL_IMPORT].property("reserved"))
        shell.navigate(AppRoute.STANDARDS)
        self.application.processEvents()
        self.assertFalse(sidebar.isHidden())
        settings_y = shell.navigation_buttons[AppRoute.SETTINGS].mapTo(sidebar, QPoint(0, 0)).y()
        factors_y = shell.navigation_buttons[AppRoute.FACTORS].mapTo(sidebar, QPoint(0, 0)).y()
        self.assertGreater(settings_y, factors_y)

    def test_home_is_a_safe_empty_workbench(self) -> None:
        home = self.shell.pages[AppRoute.HOME]
        self.assertEqual(home.findChild(QLabel, "pageTitle").text(), "温室气体排放核算")
        self.assertIsNotNone(home.findChild(QWidget, "primaryWorkspace"))
        self.assertIsNotNone(home.findChild(QWidget, "homeHeader"))
        self.assertIsNone(home.findChild(QLabel, "homeDescription"))
        self.assertIsNone(home.findChild(QWidget, "homeInfoChip"))
        self.assertIsNotNone(home.findChild(QWidget, "recentWorkCard"))
        self.assertIsNotNone(home.findChild(QWidget, "recentProjectsCard"))
        self.assertIsNotNone(home.findChild(QWidget, "recentRecordsCard"))
        self.assertIsNone(home.findChild(QWidget, "recentStandardsCard"))
        self.assertEqual(home.findChild(QLabel, "projectRecentStateTitle").text(), "暂无已保存项目")
        self.assertEqual(home.findChild(QLabel, "recordRecentStateTitle").text(), "暂无核算记录")
        self.assertIn("继续编辑", home.findChild(QLabel, "projectRecentStateDescription").text())
        self.assertIn("生成记录", home.findChild(QLabel, "recordRecentStateDescription").text())
        self.assertIsNone(home.findChild(QPushButton, "projectRecentStateAction"))
        self.assertIsNone(home.findChild(QPushButton, "recordRecentStateAction"))
        self.assertIsNone(home.findChild(QLabel, "statusSummary"))
        all_text = "\n".join(widget.text() for widget in home.findChildren(QLabel))
        self.assertNotIn("企业数量", all_text)
        self.assertNotIn("排行榜", all_text)
        self.assertNotIn("最近使用标准", all_text)

    def test_home_actions_follow_the_five_entry_order_with_settings_separate(self) -> None:
        home = self.shell.pages[AppRoute.HOME]
        self.assertEqual(
            [(route, button.text()) for route, button in home.entry_buttons.items()],
            [
                (AppRoute.STANDARDS, "标准库"),
                (AppRoute.NEW_ACCOUNTING, "新建核算"),
                (AppRoute.EXCEL_IMPORT, "表格导入"),
                (AppRoute.RECORDS, "核算记录"),
                (AppRoute.FACTORS, "参数与因子库"),
            ],
        )
        settings = home.findChild(QPushButton, "homeSettingsButton")
        self.assertIsNotNone(settings)
        assert settings is not None
        self.assertEqual(settings.text(), "设置")
        self.assertNotIn(AppRoute.SETTINGS, home.entry_buttons)
        focus_order = []
        control = home.nextInFocusChain()
        while control is not home:
            if control is settings or control in home.entry_buttons.values():
                focus_order.append(control)
            control = control.nextInFocusChain()
        self.assertEqual(focus_order, [*home.entry_buttons.values(), settings])
        for route, button in home.entry_buttons.items():
            self.assertEqual(button.property("primary"), route is AppRoute.NEW_ACCOUNTING)
            self.assertIsNone(button.findChild(QLabel, "homeEntryDescription"))
            self.assertEqual(button.accessibleName(), button.text())
            icon = button.findChild(QLabel, "homeEntryIcon")
            self.assertIsNotNone(icon)
            assert icon is not None
            self.assertFalse(icon._icon.isNull())

    def test_shell_uses_light_v4_sidebar_styling(self) -> None:
        shell_source = Path(shell_module.__file__).read_text(encoding="utf-8")
        self.assertIn("BRAND_AREA_HEIGHT", shell_source)
        self.assertIn("NAV_ITEM_RADIUS", shell_source)
        self.assertIn("_SIDEBAR_BACKGROUND", shell_source)
        self.assertNotIn("setFixedHeight(120)", shell_source)

        brand_area = self.shell.findChild(QWidget, "brandArea")
        self.assertIsNotNone(brand_area)
        assert brand_area is not None
        self.assertEqual(brand_area.height(), BRAND_AREA_HEIGHT)
        sidebar = self.shell.findChild(QWidget, "sidebar")
        self.assertIn("#E6F2FC", sidebar.styleSheet())
        self.assertIn("font-size: 13px", sidebar.styleSheet())

    def test_settings_shows_the_export_folder_with_keyboard_help(self) -> None:
        settings = self.shell.pages[AppRoute.SETTINGS]
        self.assertEqual(settings.findChild(QLabel, "pageTitle").text(), "设置")
        export = settings.findChild(QFrame, "settingsExportSurface")
        path = export.findChild(QLineEdit, "exportDirectoryPath")
        label = export.findChild(QLabel, "cardTitle")
        self.assertEqual(label.text(), "统一导出文件夹")
        self.assertIs(label.buddy(), path)
        self.assertTrue(path.isReadOnly())
        self.assertTrue(path.text())
        help_button = export.findChild(QToolButton, "informationTip")
        self.assertEqual(help_button.text(), "导出说明")
        self.assertEqual(help_button.focusPolicy(), Qt.FocusPolicy.StrongFocus)
        about = settings.findChild(QFrame, "settingsAboutSurface")
        about_labels = {label.text() for label in about.findChildren(QLabel)}
        self.assertIn(APP_NAME, about_labels)
        self.assertIn(f"核心版本  {CORE_VERSION}", about_labels)
        self.assertIn(f"发行版本  {RELEASE_VERSION}", about_labels)

    def test_page_margin_matches_v4_viewport_clamp(self) -> None:
        self.assertEqual(responsive_page_margin(1366), 46)
        self.assertEqual(responsive_page_margin(1600), 48)
        self.assertEqual(responsive_page_margin(1920), 48)

    def test_all_routes_are_reachable_and_home_actions_share_routes(self) -> None:
        shell = self.shell
        page_instances = dict(shell.pages)
        sidebar = shell.findChild(QWidget, "sidebar")
        for route in AppRoute:
            shell.navigate(route)
            self.application.processEvents()
            self.assertEqual(shell.current_route, route)
            self.assertIs(shell.page_stack.currentWidget(), page_instances[route])
            self.assertIs(shell.pages[route], page_instances[route])
            self.assertEqual(sidebar.isHidden(), route is AppRoute.HOME)
            if route is not AppRoute.HOME:
                self.assertTrue(shell.navigation_buttons[route].isChecked())

        home = shell.pages[AppRoute.HOME]
        for route in (
            AppRoute.STANDARDS,
            AppRoute.NEW_ACCOUNTING,
            AppRoute.EXCEL_IMPORT,
            AppRoute.RECORDS,
            AppRoute.FACTORS,
        ):
            shell.navigate(AppRoute.HOME)
            home.entry_buttons[route].click()
            self.assertEqual(shell.current_route, route)
            self.assertIs(shell.pages[route], page_instances[route])

        shell.navigate(AppRoute.HOME)
        home.findChild(QPushButton, "homeSettingsButton").click()
        self.assertEqual(shell.current_route, AppRoute.SETTINGS)
        self.assertTrue(shell.navigation_buttons[AppRoute.SETTINGS].isChecked())

    def test_excel_appendix_b_page_exposes_required_context_and_explicit_workflow_controls(self) -> None:
        shell = self.shell
        shell.navigate(AppRoute.EXCEL_IMPORT)
        page = shell.pages[AppRoute.EXCEL_IMPORT]
        self.assertEqual(page.findChild(QLabel, "pageTitle").text(), "表格导入")
        self.assertEqual(AppRoute.EXCEL_IMPORT.value, "excel_import")
        template = page.findChild(QFrame, "excelImportTemplateSection")
        template_help = template.findChild(QToolButton, "informationTip")
        self.assertEqual(template_help.accessibleName(), "模板说明")
        self.assertIn(page.excel_adapter.template_description,
                      [label.text() for label in template_help.findChildren(QLabel)])
        for section_name, title in (
            ("excelImportTemplateSection", "模板与项目"),
            ("excelImportFileSection", "工作簿"),
            ("excelImportCheckSection", "检查结果"),
            ("excelImportActionSection", "项目与记录"),
        ):
            section = page.findChild(QFrame, section_name)
            self.assertEqual(section.findChild(QLabel, "cardTitle").text(), title)
        self.assertTrue(page.findChild(QPushButton, "templateButton").isEnabled())
        self.assertIn("附录 B", page.findChild(QPushButton, "templateButton").text())
        self.assertNotIn("R2", page.findChild(QPushButton, "templateButton").text())
        self.assertTrue(page.findChild(QPushButton, "selectFileButton").isEnabled())
        self.assertFalse(page.findChild(QPushButton, "previewExcelWorkbookButton").isEnabled())
        self.assertTrue(page.findChild(QTextEdit, "excelImportPreview").isReadOnly())
        self.assertIsNotNone(page.findChild(QComboBox, "importPeriodType"))
        self.assertIsNotNone(page.findChild(QLineEdit, "importPeriodStart"))
        self.assertIsNotNone(page.findChild(QLineEdit, "importPeriodEnd"))
        self.assertIsNotNone(page.findChild(QComboBox, "importRegion"))
        self.assertFalse(page.findChild(QCheckBox, "importBoundaryConfirmed").isChecked())
        self.assertIsNotNone(page.findChild(QPushButton, "saveExcelProjectButton"))
        self.assertIsNotNone(page.findChild(QPushButton, "formalCalculateButton"))
        self.assertIsNotNone(page.findChild(QPushButton, "openUnitRecordButton"))
        self.assertIsNone(page.findChild(QPushButton, "importButton"))

    def test_home_recent_work_shows_saved_project_and_immutable_record(self) -> None:
        workspace = ProjectWorkspaceService.new_workspace("已保存的真实项目")
        self.project_service.save(workspace)
        self.record_repository.create(_home_record())
        home = self.shell.pages[AppRoute.HOME]
        home.refresh_recent_records()
        self.application.processEvents()

        project_labels = home.findChildren(QLabel, "recentProjectLabel")
        self.assertEqual([label.text() for label in project_labels], ["已保存的真实项目"])
        self.assertEqual(self.project_service.get(workspace.project_id), workspace)
        self.assertIsNone(home.findChild(QLabel, "projectRecentStateTitle"))
        self.assertIsNone(home.findChild(QLabel, "recordRecentStateTitle"))
        self.assertIsNotNone(home.findChild(QPushButton, "resumeProjectButton"))
        recent_table = home.findChild(QTableWidget, "homeRecentTable")
        self.assertIsNotNone(recent_table)
        assert recent_table is not None
        self.assertEqual(recent_table.rowCount(), 1)
        self.assertEqual(recent_table.item(0, 0).text(), "首页记录展示测试企业")
        self.assertEqual(recent_table.item(0, 1).text(), "2025年度")
        self.assertGreaterEqual(recent_table.columnWidth(2), 140)
        self.assertEqual(
            recent_table.horizontalHeader().sectionResizeMode(0),
            QHeaderView.ResizeMode.Stretch,
        )
        self.assertEqual(recent_table.textElideMode(), Qt.TextElideMode.ElideRight)
        action_cell = recent_table.cellWidget(0, 4)
        self.assertIsNotNone(action_cell)
        assert action_cell is not None
        action = action_cell.findChild(QPushButton, "openRecentRecordButton")
        self.assertIsNotNone(action)
        assert action is not None
        self.assertIs(action.parentWidget(), action_cell)
        self.assertEqual(recent_table.rowHeight(0), 44)
        self.assertEqual(action.height(), 28)
        self.assertIsNone(home.findChild(QWidget, "recentStandardsCard"))

    def test_import_context_is_explicit_and_context_edits_invalidate_old_preview(self) -> None:
        self.shell.navigate(AppRoute.EXCEL_IMPORT)
        page = self.shell.pages[AppRoute.EXCEL_IMPORT]
        self.assertIsNone(page.import_period_type.currentData())
        self.assertEqual(page.import_period_start.text(), "")
        self.assertEqual(page.import_period_end.text(), "")
        self.assertFalse(page.import_boundary_confirmed.isChecked())

        page.import_period_type.setCurrentIndex(page.import_period_type.findData(PeriodType.ANNUAL))
        page.import_period_start.setText("2025-01-01")
        page.import_period_end.setText("2025-12-31")
        page.import_boundary_confirmed.setChecked(True)
        page._last_preview = object()
        page._preview_context_key = page._import_context_key()
        self.assertIsNotNone(page._preview_context_key)

        page.import_region.setCurrentIndex(0)
        page.import_boundary_confirmed.setChecked(False)
        self.assertIsNone(page._last_preview)
        self.assertIsNone(page._preview_context_key)
        self.assertIn("重新检查并预览", page.preview_text.toPlainText())

    def test_ambiguous_fuel_path_has_no_default_and_requires_a_user_choice(self) -> None:
        self.shell.navigate(AppRoute.EXCEL_IMPORT)
        page = self.shell.pages[AppRoute.EXCEL_IMPORT]
        error = SimpleNamespace(
            code="EXB01_FUEL_PATH_REQUIRED",
            location="B.2!B4",
            field_label="燃料“其他能源品种”的消耗量单位",
        )
        presentation = page.excel_presentation
        presentation.show_choices(
            SimpleNamespace(units=(SimpleNamespace(errors=(error,)),))
        )

        selector = presentation.override_panel.findChild(QComboBox, "fuelPathOverride_B_2_B4")
        self.assertIsNotNone(selector)
        self.assertIsNone(selector.currentData())
        retry = presentation.override_panel.findChild(QPushButton, "retryFuelPathPreviewButton")
        self.assertFalse(retry.isEnabled())
        page._last_preview = SimpleNamespace(units=(SimpleNamespace(can_calculate=True, input_value=object()),))
        page._preview_context_key = ("previous check",)
        selector.setCurrentIndex(selector.findData(FuelPath.MASS))
        self.assertIsNone(page._last_preview)
        self.assertFalse(page.save_project_button.isEnabled())
        self.assertIn("重新预览", page.preview_panel.summary.text())
        self.assertIs(presentation.adapter.parse_path(selector.currentData()), FuelPath.MASS)
        self.assertTrue(retry.isEnabled())

    def test_b8_other_source_requires_evidence_before_repreview(self) -> None:
        from packages.excel.ingress import ImportMessage

        self.shell.navigate(AppRoute.EXCEL_IMPORT)
        presentation = self.shell.pages[AppRoute.EXCEL_IMPORT].excel_presentation
        location = "B.8!D3"
        error = ImportMessage("EXB01_ELECTRICITY_SOURCE_RECONFIRM", "选择采用来源", location, "电力排放因子", "test.factor")
        presentation.show_choices(SimpleNamespace(units=(SimpleNamespace(errors=(error,)),)))
        selector = presentation.choices[location]
        self.assertFalse(presentation.choices_ready())
        selector.setCurrentIndex(selector.findText("采用本次国家库候选"))
        self.assertTrue(presentation.choices_ready())
        selector.setCurrentIndex(selector.findText("使用有据的其他合法来源"))
        self.assertFalse(presentation.choices_ready())
        evidence = presentation.factor_evidence_inputs[location]
        self.assertFalse(evidence.isHidden())
        evidence.setText("合成购电来源及适用依据 E-01")
        self.assertTrue(presentation.choices_ready())
        presentation.apply_choices()
        context = presentation.context_values()
        self.assertEqual(context["factor_source_references"], {location: "合成购电来源及适用依据 E-01"})
        self.assertEqual(context["factor_library_confirmations"], {})

    def test_logo_and_main_content_resize_rules(self) -> None:
        shell = self.shell
        logo = shell.findChild(QLabel, "brandLogo")
        self.assertIsNotNone(logo)
        assert logo is not None
        pixmap = logo.pixmap()
        self.assertIsNotNone(pixmap)
        assert pixmap is not None
        self.assertFalse(pixmap.isNull())
        home_logo = shell.pages[AppRoute.HOME].findChild(QLabel, "homeLogo")
        self.assertIsNotNone(home_logo)
        assert home_logo is not None
        self.assertIsNotNone(home_logo.pixmap())
        self.assertFalse(home_logo.pixmap().isNull())
        self.assertLessEqual(pixmap.width(), 186)
        self.assertLessEqual(pixmap.height(), 52)
        self.assertAlmostEqual(pixmap.width() / pixmap.height(), 4.03, delta=0.15)
        self.assertEqual(shell.main_scroll_area.horizontalScrollBarPolicy(), Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        available = self.window.screen().availableGeometry()
        frame = self.window.frameGeometry()
        self.assertEqual(self.window.minimumWidth(), min(960, available.width() - frame.width() + self.window.width()))
        self.assertEqual(self.window.minimumHeight(), min(600, available.height() - frame.height() + self.window.height()))
        self.window.resize(960, 600)
        shell.navigate(AppRoute.NEW_ACCOUNTING)
        self.application.processEvents()
        page = shell.pages[AppRoute.NEW_ACCOUNTING]
        self.assertGreaterEqual(shell.main_scroll_area.viewport().width(), 700)
        self.assertGreaterEqual(page.width(), 600)
        margins = page.body_layout.contentsMargins()
        self.assertGreaterEqual(page.width() - margins.left() - margins.right(), 600)
        self.assertTrue(page.calculate_button.isVisible())
        self.assertLessEqual(page.width(), shell.main_scroll_area.viewport().width())
        self.assertFalse(shell.main_scroll_area.horizontalScrollBar().isVisible())
        shell.navigate(AppRoute.HOME)

        self.window.resize(1180, 720)
        self.application.processEvents()
        self.assertEqual(shell.pages[AppRoute.HOME].body_layout.contentsMargins().left(), 30)
        self.window.resize(1920, 1080)
        self.application.processEvents()
        self.assertEqual(shell.pages[AppRoute.HOME].body_layout.contentsMargins().left(), 54)

    def test_product_view_model_has_only_empty_g03_data(self) -> None:
        view_model = carbon_accounting_view_model()
        self.assertEqual(tuple(item.route for item in view_model.navigation), tuple(AppRoute))
        self.assertEqual(view_model.recent_records, ())
        self.assertEqual(view_model.recent_standards, ())


if __name__ == "__main__":
    unittest.main()
