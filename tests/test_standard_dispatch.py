"""Local standard isolation, lazy services and immutable report dispatch."""
import ast
import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton, QWidget

from packages.application.standard_registry import StandardImplementation, StandardRegistry, StandardRuntime, default_standard_registry
from packages.application.catalog_queries import CatalogQueryService
from packages.application.project_workspaces import ProjectWorkspaceService
from packages.application.reporting.model import build_report_model
from packages.ui.standard_presentation import StandardPresentation
from packages.ui.shell import AppShell
from packages.ui.view_models import AppRoute
from apps.carbon_accounting_desktop.config import AppConfig
from apps.carbon_accounting_desktop.product import carbon_accounting_view_model, create_shell


class StandardDispatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def fake(self, identifier="test_only"):
        return StandardImplementation(identifier, "test", "测试专用标准", identifier,
            Mock(return_value=SimpleNamespace(calculate=Mock())), Mock(), report_factory=Mock(return_value="test report"))

    def presentations(self, *implementations, editor=None):
        factory = editor or (lambda *_args, **kwargs: QWidget(kwargs["parent"]))
        return {item.identity: StandardPresentation(factory, excel_page=factory) for item in implementations}

    def test_shared_pages_do_not_import_desktop_composition_or_industry_editors(self):
        shared_ui = Path(__file__).resolve().parents[1] / "packages" / "ui"
        for name in ("shell.py", "pages.py", "catalog_pages.py", "record_presentation.py"):
            with self.subTest(module=name):
                tree = ast.parse((shared_ui / name).read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    references = ()
                    if isinstance(node, ast.Import):
                        references = tuple(item.name for item in node.names)
                    elif isinstance(node, ast.ImportFrom):
                        references = (node.module or "", *(item.name for item in node.names))
                    self.assertFalse(any(
                        part.startswith(("apps", "carbon_material", "enterprise_page", "standard_profiles"))
                        or part in {"desktop_standard_presentations", "default_standard_registry"}
                        for reference in references for part in reference.split(".")
                    ), f"{name} mixes product assembly with the shared UI")

    def test_unknown_standard_and_version_never_fall_back(self):
        registry = default_standard_registry()
        runtime = StandardRuntime(CatalogQueryService.empty(), registry=registry)
        for identifier, version in (("missing", None), (registry.default_standard_id, "2099")):
            with self.assertRaisesRegex(ValueError, "尚未开放"):
                registry.require(identifier, version)
        with self.assertRaises(ValueError):
            runtime.services("missing")
        self.assertEqual(runtime._services, {})

    def test_fake_standard_services_are_lazy_cached_and_isolated(self):
        fake = self.fake()
        runtime = StandardRuntime(CatalogQueryService.empty(), registry=StandardRegistry((fake,)))
        fake.calculator_factory.assert_not_called()
        with patch("packages.application.carbon_material_implementation.create_calculator", side_effect=AssertionError("carbon constructed")):
            first = runtime.services(fake.standard_id)
            self.assertIs(runtime.services(fake.standard_id), first)
            runtime.excel(fake.standard_id)
        fake.calculator_factory.assert_called_once_with(runtime.catalog)
        fake.excel_factory.assert_called_once_with(runtime.catalog, first[2])
        self.assertIsNone(first[1])  # no silent in-memory formal record store

    def test_fake_standard_editor_routes_without_carbon_construction(self):
        fake = self.fake()
        absent = self.fake("without_presentation")
        catalog = CatalogQueryService.empty()
        runtime = StandardRuntime(catalog, registry=StandardRegistry((fake, absent)))
        editor = Mock(side_effect=lambda *_args, **_kwargs: QWidget())
        shell = create_shell(
            AppConfig(), catalog_service=catalog, standard_runtime=runtime,
            standard_presentations=self.presentations(fake, editor=editor), default_standard_identity=fake.identity,
        )
        try:
            self.assertEqual(set(shell._pages), {AppRoute.HOME})
            fake.calculator_factory.assert_not_called()
            shell.navigation_buttons[AppRoute.NEW_ACCOUNTING].click()
            editor.assert_called_once()
            self.assertEqual(shell.current_route, AppRoute.NEW_ACCOUNTING)
            self.assertEqual(shell.selected_standard_id, fake.standard_id)
            for unavailable in ("missing", absent.standard_id):
                shell._request_standard_accounting(unavailable)
                self.assertEqual(shell.current_route, AppRoute.NEW_ACCOUNTING)
                self.assertEqual(shell.selected_standard_id, fake.standard_id)
            absent.calculator_factory.assert_not_called()
            shell.navigate(AppRoute.EXCEL_IMPORT)
            self.assertEqual(shell.current_route, AppRoute.EXCEL_IMPORT)
            self.assertIs(shell.pages[AppRoute.EXCEL_IMPORT], shell.pages[AppRoute.NEW_ACCOUNTING])
            editor.assert_called_once()
        finally:
            shell.deleteLater()
            self.app.processEvents()

    def test_editor_keeps_its_style_context_when_inserted_and_reused(self):
        fake = self.fake()
        runtime = StandardRuntime(CatalogQueryService.empty(), registry=StandardRegistry((fake,)))

        class Editor(QWidget):
            def __init__(self, parent):
                super().__init__(parent)
                self.field = QLineEdit("半填输入", self)
                self.refreshes = 0
                self.context_changes = []

            def event(self, event):
                if hasattr(self, "context_changes") and event.type() in (
                    QEvent.Type.ParentChange, QEvent.Type.StyleChange,
                ):
                    self.context_changes.append(event.type())
                return super().event(event)

            def refresh_if_dirty(self):
                self.refreshes += 1

        def editor(*_args, **kwargs):
            return Editor(kwargs["parent"])

        shell = AppShell(
            carbon_accounting_view_model(), Path("absent-logo"), Path("absent-icons"),
            standard_runtime=runtime, standard_presentations=self.presentations(fake, editor=editor),
        )
        shell.setStyleSheet("QLineEdit { color: #213A4F; }")
        try:
            shell._request_standard_accounting(fake.standard_id)
            page = shell.pages[AppRoute.NEW_ACCOUNTING]
            for _ in range(2):
                shell.navigate(AppRoute.HOME)
                shell.navigate(AppRoute.NEW_ACCOUNTING)
            self.app.processEvents()
            self.assertEqual(page.context_changes, [])
            self.assertEqual(page.field.text(), "半填输入")
            self.assertEqual(page.refreshes, 3)
            self.assertIs(shell.page_stack.currentWidget(), page)
        finally:
            shell.deleteLater()
            self.app.processEvents()

    def test_report_uses_recorded_standard_without_carbon_projection(self):
        fake = self.fake()
        record = SimpleNamespace(standard_id=fake.standard_id, standard_version=fake.version)
        registry = StandardRegistry((fake,))
        self.assertEqual(build_report_model(record, {}, {}, {}, {}, {}, standard_registry=registry), "test report")
        fake.report_factory.assert_called_once_with(record, {}, {}, {}, {}, {})
        with self.assertRaises(ValueError):
            build_report_model(SimpleNamespace(standard_id="missing", standard_version=None), {}, {}, {}, {}, {})

    def test_switching_standard_preserves_each_editor_draft(self):
        first, second = self.fake("test_one"), self.fake("test_two")
        runtime = StandardRuntime(CatalogQueryService.empty(), registry=StandardRegistry((first, second)))
        def editor(*_args, **_kwargs):
            widget = QWidget()
            widget.draft = ""
            return widget
        shell = AppShell(
            carbon_accounting_view_model(), Path("absent-logo"), Path("absent-icons"),
            standard_runtime=runtime, standard_presentations=self.presentations(first, second, editor=editor),
        )
        try:
            shell._request_standard_accounting(first.standard_id)
            first_page = shell.pages[AppRoute.NEW_ACCOUNTING]
            first_page.draft = "半填输入"
            # An explicit change while already on the editor must also swap pages.
            shell._request_standard_accounting(second.standard_id)
            self.assertIsNot(shell.page_stack.currentWidget(), first_page)
            shell._request_standard_accounting(first.standard_id)
            self.assertIs(shell.page_stack.currentWidget(), first_page)
            shell._request_standard_accounting(second.standard_id)
            self.assertIsNot(shell.pages[AppRoute.NEW_ACCOUNTING], first_page)
            shell._request_standard_accounting(first.standard_id)
            self.assertIs(shell.pages[AppRoute.NEW_ACCOUNTING], first_page)
            self.assertEqual(first_page.draft, "半填输入")
        finally:
            shell.deleteLater()
            self.app.processEvents()

    def test_direct_navigation_with_multiple_standards_honours_choice_and_cancel(self):
        from dataclasses import replace
        first = replace(self.fake("first"), title="甲行业")
        second = replace(self.fake("second"), title="乙行业")
        runtime = StandardRuntime(CatalogQueryService.empty(), registry=StandardRegistry((first, second)))
        shell = AppShell(carbon_accounting_view_model(), Path("absent-logo"), Path("absent-icons"),
                         standard_runtime=runtime, standard_presentations=self.presentations(first, second))
        try:
            for route in (AppRoute.NEW_ACCOUNTING, AppRoute.EXCEL_IMPORT):
                with patch("packages.ui.shell.QInputDialog.getItem", return_value=("", False)):
                    shell.navigation_buttons[route].click()
                self.assertIs(shell.current_route, AppRoute.HOME)
                self.assertFalse(shell.navigation_buttons[route].isChecked())
                self.assertIsNone(shell.selected_standard_id)
            with patch("packages.ui.shell.QInputDialog.getItem", return_value=("乙行业 · test", True)):
                shell.navigate(AppRoute.NEW_ACCOUNTING)
            self.assertEqual(shell.selected_standard_id, second.standard_id)
            self.assertIs(shell.page_stack.currentWidget(), shell.pages[AppRoute.NEW_ACCOUNTING])
            first.calculator_factory.assert_not_called()
        finally:
            shell.deleteLater()
            self.app.processEvents()

    def test_home_project_opens_by_saved_edition_even_after_industry_switch(self):
        from dataclasses import replace
        first = replace(self.fake("example"), version="2015")
        second = replace(self.fake("example"), version="2024")
        runtime = StandardRuntime(CatalogQueryService.empty(), registry=StandardRegistry((first, second)))
        projects = Mock(spec=ProjectWorkspaceService)
        projects.recovery_issues.return_value = ()
        projects.list_all.return_value = ()
        projects.get.side_effect = [
            SimpleNamespace(standard_id=second.standard_id, standard_version=second.version),
            SimpleNamespace(standard_id=first.standard_id, standard_version=first.version),
            SimpleNamespace(standard_id=first.standard_id, standard_version="2099"),
        ]
        shell = AppShell(carbon_accounting_view_model(), Path("absent-logo"), Path("absent-icons"),
                         standard_runtime=runtime, project_service=projects)

        def editor(*_args, **kwargs):
            widget = QWidget(kwargs["parent"])
            widget.open_project_from_home = Mock()
            return widget

        try:
            with patch.dict(shell.standard_presentations, self.presentations(first, second, editor=editor)):
                for item in (second, first):
                    shell._request_home_project("saved")
                    self.assertEqual(shell.selected_standard_version, item.version)
                    shell.pages[AppRoute.NEW_ACCOUNTING].open_project_from_home.assert_called_once_with("saved")
                with patch("packages.ui.shell.MessageBox.warning") as warning:
                    shell._request_canonical_project("unknown")
                warning.assert_called_once()
                self.assertEqual(shell.selected_standard_version, first.version)
        finally:
            shell.deleteLater()
            self.app.processEvents()

    def test_home_all_projects_selects_any_saved_edition_and_cancel_preserves_draft(self):
        from dataclasses import replace

        first = replace(self.fake("example"), version="2015")
        second = replace(self.fake("example"), version="2024")
        runtime = StandardRuntime(CatalogQueryService.empty(), registry=StandardRegistry((first, second)))
        first_project = ProjectWorkspaceService.new_workspace(
            "较早项目", standard_id=first.standard_id, standard_version=first.version,
        )
        second_project = ProjectWorkspaceService.new_workspace(
            "较新项目", standard_id=second.standard_id, standard_version=second.version,
        )
        projects = Mock(spec=ProjectWorkspaceService)
        projects.recovery_issues.return_value = ()
        projects.list_all.return_value = (second_project, first_project)
        projects.get.side_effect = {p.project_id: p for p in projects.list_all.return_value}.get
        shell = AppShell(carbon_accounting_view_model(), Path("absent-logo"), Path("absent-icons"),
                         standard_runtime=runtime, project_service=projects)

        def editor(*_args, **kwargs):
            widget = QWidget(kwargs["parent"])
            widget.draft = QLineEdit(widget)
            widget.open_project_from_home = Mock()
            widget.show_project_manager = Mock()
            return widget

        home = shell.pages[AppRoute.HOME]
        action = next(button for button in home.findChildren(QPushButton, "homeCardAction") if "全部项目" in button.text())
        try:
            with patch.dict(shell.standard_presentations, self.presentations(first, second, editor=editor)):
                with patch("packages.ui.shell.InputDialog.getItem", return_value=("", False)) as picker:
                    action.click()
                picker.assert_called_once()
                self.assertIsNone(shell.selected_standard_id)
                shell._request_standard_accounting(second.standard_id, second.version)
                second_editor = shell.pages[AppRoute.NEW_ACCOUNTING]
                second_editor.draft.setText("未保存的输入")
                shell.navigate(AppRoute.HOME)
                with patch("packages.ui.shell.InputDialog.getItem", return_value=("", False)) as picker:
                    action.click()
                self.assertIs(shell.current_route, AppRoute.HOME)
                self.assertEqual(second_editor.draft.text(), "未保存的输入")
                projects.get.assert_not_called()
                self.assertEqual(picker.call_args.args[3], [
                    "1　较新项目 · 测试专用标准 · 2024", "2　较早项目 · 测试专用标准 · 2015",
                ])

                for index, project in ((1, first_project), (0, second_project)):
                    with patch("packages.ui.shell.InputDialog.getItem", side_effect=lambda *args, **kwargs: (args[3][index], True)):
                        action.click()
                    self.assertIs(shell.current_route, AppRoute.NEW_ACCOUNTING)
                    self.assertEqual(shell.selected_standard_version, project.standard_version)
                    shell.pages[AppRoute.NEW_ACCOUNTING].open_project_from_home.assert_called_once_with(project.project_id)
                    shell.navigate(AppRoute.HOME)

                projects.list_all.return_value = (second_project,)
                with patch("packages.ui.shell.InputDialog.getItem") as picker:
                    action.click()
                picker.assert_not_called()
                second_editor.show_project_manager.assert_called_once()
        finally:
            shell.deleteLater()
            self.app.processEvents()
