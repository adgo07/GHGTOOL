"""Local standard isolation, lazy services and immutable report dispatch."""
import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget

from packages.application.standard_registry import StandardImplementation, StandardRegistry, StandardRuntime, default_standard_registry
from packages.application.catalog_queries import CatalogQueryService
from packages.application.reporting.model import build_report_model
from packages.ui.standard_editors import STANDARD_EDITORS
from packages.ui.shell import AppShell
from packages.ui.view_models import AppRoute
from apps.carbon_accounting_desktop.product import carbon_accounting_view_model


class StandardDispatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def fake(self, identifier="test_only"):
        return StandardImplementation(identifier, "test", "测试专用标准", identifier,
            Mock(return_value=SimpleNamespace(calculate=Mock())), Mock(), report_factory=Mock(return_value="test report"))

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
        runtime = StandardRuntime(CatalogQueryService.empty(), registry=StandardRegistry((fake,)))
        editor = Mock(side_effect=lambda *_args, **_kwargs: QWidget())
        with patch.dict(STANDARD_EDITORS, {fake.editor_key: editor}):
            shell = AppShell(carbon_accounting_view_model(), Path("absent-logo"), Path("absent-icons"), standard_runtime=runtime)
            try:
                self.assertEqual(set(shell._pages), {AppRoute.HOME})
                fake.calculator_factory.assert_not_called()
                shell._request_standard_accounting(fake.standard_id)
                editor.assert_called_once()
                self.assertEqual(shell.current_route, AppRoute.NEW_ACCOUNTING)
                self.assertEqual(shell.selected_standard_id, fake.standard_id)
                shell._request_standard_accounting("missing")
                self.assertEqual(shell.current_route, AppRoute.NEW_ACCOUNTING)
                editor.assert_called_once()
                self.assertEqual(shell.selected_standard_id, fake.standard_id)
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

        with patch.dict(STANDARD_EDITORS, {fake.editor_key: editor}):
            shell = AppShell(carbon_accounting_view_model(), Path("absent-logo"), Path("absent-icons"), standard_runtime=runtime)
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
        with patch.dict(STANDARD_EDITORS, {first.editor_key: editor, second.editor_key: editor}):
            shell = AppShell(carbon_accounting_view_model(), Path("absent-logo"), Path("absent-icons"), standard_runtime=runtime)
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
                         standard_runtime=runtime)
        try:
            for route in (AppRoute.NEW_ACCOUNTING, AppRoute.EXCEL_IMPORT):
                with patch("packages.ui.shell.InputDialog.getItem", return_value=("", False)):
                    shell.navigation_buttons[route].click()
                self.assertIs(shell.current_route, AppRoute.HOME)
                self.assertFalse(shell.navigation_buttons[route].isChecked())
                self.assertIsNone(shell.selected_standard_id)
            with patch("packages.ui.shell.InputDialog.getItem", return_value=("乙行业", True)), patch.dict(
                STANDARD_EDITORS, {second.editor_key: lambda *args, **kwargs: QWidget(kwargs["parent"])}
            ):
                shell.navigate(AppRoute.NEW_ACCOUNTING)
            self.assertEqual(shell.selected_standard_id, second.standard_id)
            self.assertIs(shell.page_stack.currentWidget(), shell.pages[AppRoute.NEW_ACCOUNTING])
            first.calculator_factory.assert_not_called()
        finally:
            shell.deleteLater()
            self.app.processEvents()

    def test_legacy_form_project_opens_reference_editor_after_industry_switch(self):
        editor = Mock()
        registry = default_standard_registry()
        shell = SimpleNamespace(
            _saved_standard=lambda _: None,
            selected_standard_id="gbt_32151_2_2015",
            standard_runtime=SimpleNamespace(registry=registry),
            current_route=AppRoute.NEW_ACCOUNTING,
            _navigate_to_standard=Mock(),
            _pages={AppRoute.NEW_ACCOUNTING: editor},
        )
        AppShell._request_home_project(shell, "old-carbon")
        shell._navigate_to_standard.assert_called_once_with(AppRoute.NEW_ACCOUNTING, registry.preferred_standard_id)
        editor.open_project_from_home.assert_called_once_with("old-carbon")

    def test_saved_canonical_projects_open_in_their_own_standard(self):
        from dataclasses import replace
        first = replace(self.fake("first"), accepts_input=lambda value: type(value) is int, input_codec_factory=Mock())
        second = replace(self.fake("second"), accepts_input=lambda value: type(value) is str, input_codec_factory=Mock())
        runtime = StandardRuntime(CatalogQueryService.empty(), registry=StandardRegistry((first, second)))
        projects = Mock()
        projects.list_all.return_value = ()
        shell = AppShell(carbon_accounting_view_model(), Path("absent-logo"), Path("absent-icons"),
                         standard_runtime=runtime, project_service=projects)
        try:
            shell.selected_standard_id = first.standard_id
            workspace = SimpleNamespace(units=[SimpleNamespace(canonical_input="已保存的乙行业输入")])
            projects.get.return_value = workspace
            with patch.object(shell, "_open_saved_excel_project") as open_project:
                shell._request_home_project("existing")
                open_project.assert_called_once_with("existing", second.standard_id)
                open_project.reset_mock()
                workspace.units.append(SimpleNamespace(canonical_input=1))
                with patch("packages.ui.shell.MessageBox.warning") as warning:
                    shell._request_canonical_project("mixed")
                warning.assert_called_once()
                open_project.assert_not_called()
            self.assertEqual(shell.selected_standard_id, first.standard_id)
        finally:
            shell.deleteLater()
            self.app.processEvents()

    def test_fake_excel_page_uses_registered_adapter(self):
        from packages.ui.pages import ExcelImportPage
        fake = self.fake()
        binding = SimpleNamespace(
            template_button_label="下载测试模板", template_description="测试表式",
            regions=lambda _period: (),
        )
        fake.excel_factory.return_value = binding
        runtime = StandardRuntime(CatalogQueryService.empty(), registry=StandardRegistry((fake,)))
        page = ExcelImportPage(standard_runtime=runtime, standard_id=fake.standard_id)
        try:
            self.assertIs(page.excel_adapter, binding)
            self.assertEqual(page.templateButton.text(), "下载测试模板")
            self.assertNotIn("附录 B", page.templateButton.text())
            fake.excel_factory.assert_called_once()
        finally:
            page.deleteLater()
            self.app.processEvents()

    def test_public_composition_does_not_construct_carbon_standard(self):
        root = Path(__file__).resolve().parents[1]
        for name in ("apps/carbon_accounting_desktop/app.py", "packages/ui/shell.py", "packages/ui/pages.py"):
            source = (root / name).read_text(encoding="utf-8")
            self.assertNotIn("CarbonMaterialCalculator(", source, name)
            self.assertNotIn("AppendixBWorkbookImporter(", source, name)
            self.assertNotIn("from packages.standards.carbon_material import", source, name)

    def test_project_codec_dispatches_fake_payload_without_carbon_codec(self):
        import json
        from dataclasses import replace
        from decimal import Decimal
        from packages.application.canonical_input_codec import encode_canonical_input,decode_canonical_input,CanonicalInputCodecError
        fake=self.fake()
        codec=SimpleNamespace(CANONICAL_INPUT_CODEC_VERSION=1,
            encode_canonical_input=lambda value:json.dumps({"amount":str(value.amount)}),
            decode_canonical_input=lambda text:SimpleNamespace(kind="test",amount=Decimal(json.loads(text)["amount"])))
        fake=replace(fake,accepts_input=lambda value:isinstance(value,SimpleNamespace) and getattr(value,"kind",None)=="test",input_codec_factory=lambda:codec)
        registry=StandardRegistry((fake,))
        value=SimpleNamespace(kind="test",amount=Decimal("0.123456789012345678901234567890123456789"))
        payload=encode_canonical_input(value,standard_registry=registry)
        document=json.loads(payload)
        self.assertEqual(document["standard_id"],fake.standard_id)
        self.assertEqual(document["version"],2)
        self.assertEqual(decode_canonical_input(payload,standard_registry=registry).amount,value.amount)
        for field in ("standard_id", "standard_version"):
            for invalid in (None, "", [], 1):
                with self.subTest(field=field, invalid=invalid), self.assertRaises(CanonicalInputCodecError):
                    decode_canonical_input(json.dumps({**document, field: invalid}), standard_registry=registry)
        document["standard_id"]="unknown"
        with self.assertRaises(CanonicalInputCodecError):decode_canonical_input(json.dumps(document),standard_registry=registry)
        document["standard_id"]=fake.standard_id;document["input_version"]=99
        with self.assertRaises(CanonicalInputCodecError):decode_canonical_input(json.dumps(document),standard_registry=registry)

    def test_registry_rejects_duplicate_implementations(self):
        fake = self.fake()
        with self.assertRaises(ValueError):
            StandardRegistry((fake, fake))
