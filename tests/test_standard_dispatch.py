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
                shell._request_standard_accounting(second.standard_id)
                self.assertIsNot(shell.pages[AppRoute.NEW_ACCOUNTING], first_page)
                shell._request_standard_accounting(first.standard_id)
                self.assertIs(shell.pages[AppRoute.NEW_ACCOUNTING], first_page)
                self.assertEqual(first_page.draft, "半填输入")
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
            self.assertIsNone(page.findChild(QWidget, "importRegion"))
            self.assertIsNone(page.findChild(QWidget, "importBoundaryConfirmed"))
            fake.excel_factory.assert_called_once()
        finally:
            page.deleteLater()
            self.app.processEvents()

    def test_saved_canonical_project_opens_its_versioned_editor_without_excel(self):
        import json
        from dataclasses import replace
        from tempfile import TemporaryDirectory

        from packages.application.project_workspaces import ProjectWorkspaceService
        from packages.persistence.projects_repository import SQLiteProjectWorkspaceRepository

        codec = SimpleNamespace(
            CANONICAL_INPUT_CODEC_VERSION=1,
            encode_canonical_input=lambda value: json.dumps({"amount": value.amount}),
            decode_canonical_input=lambda text: SimpleNamespace(amount=json.loads(text)["amount"]),
        )
        first = replace(
            self.fake("test_saved"), version="1", excel_factory=None,
            accepts_input=lambda value: isinstance(value, SimpleNamespace) and hasattr(value, "amount"),
            input_codec_factory=lambda: codec,
        )
        second = replace(first, version="2")
        registry = StandardRegistry((first, second))
        runtime = StandardRuntime(CatalogQueryService.empty(), registry=registry)
        added = {}

        def editor(_runtime, standard_id, *, standard_version, **kwargs):
            widget = QWidget(kwargs["parent"])
            widget.open_project = Mock()
            added[(standard_id, standard_version)] = widget
            return widget

        with TemporaryDirectory() as temporary, patch.dict(STANDARD_EDITORS, {first.editor_key: editor}):
            repository = SQLiteProjectWorkspaceRepository(Path(temporary) / "projects.sqlite", standard_registry=registry)
            projects = ProjectWorkspaceService(repository)
            workspace = projects.new_workspace(standard_id=second.standard_id, standard_version=second.version)
            workspace = projects.save(replace(
                workspace, units=(replace(workspace.units[0], canonical_input=SimpleNamespace(amount="2.5")),),
            ))
            shell = AppShell(
                carbon_accounting_view_model(), Path("absent-logo"), Path("absent-icons"),
                standard_runtime=runtime, project_service=projects,
            )
            try:
                shell._request_standard_accounting(*first.identity)
                shell._request_home_project(workspace.project_id)
                self.assertEqual(shell.current_route, AppRoute.NEW_ACCOUNTING)
                self.assertEqual(shell.selected_standard_version, second.version)
                self.assertIs(shell.page_stack.currentWidget(), added[second.identity])
                added[second.identity].open_project.assert_called_once_with(workspace.project_id)
                added[first.identity].open_project.assert_not_called()
                self.assertNotIn(AppRoute.EXCEL_IMPORT, shell._pages)
            finally:
                shell.deleteLater()
                self.app.processEvents()

    def test_fake_workbook_saves_and_previews_without_industry_fields_or_phantom_record(self):
        import json
        from dataclasses import replace
        from datetime import datetime, timezone
        from tempfile import TemporaryDirectory

        from packages.application.project_workspaces import AccountingUnitType, ProjectWorkspaceService
        from packages.persistence.projects_repository import SQLiteProjectWorkspaceRepository
        from packages.excel.ingress import UnitCalculationPreview, WorkbookImportPreview, WorkbookProvenance
        from packages.ui.pages import ExcelImportPage

        def workbook_context(*, period, enterprise_name):
            return SimpleNamespace(period=period, enterprise_name=enterprise_name)

        def import_preview(_path, *, context):
            unit = UnitCalculationPreview("test-unit", "测试单元", AccountingUnitType.OTHER, context, preview_result)
            return WorkbookImportPreview(
                WorkbookProvenance(
                    "a" * 64, "test workbook", "1", fake.standard_id, fake.version,
                    "test policy", datetime.now(timezone.utc),
                ),
                (unit,), (), (),
            )

        preview_result = SimpleNamespace(
            successful=True, result=SimpleNamespace(total_amount=3, total_unit="tCO2"), problems=(),
        )
        fake = replace(
            self.fake(), accepts_input=lambda value: isinstance(value, SimpleNamespace) and hasattr(value, "period"),
            input_codec_factory=lambda: SimpleNamespace(
                CANONICAL_INPUT_CODEC_VERSION=1,
                encode_canonical_input=lambda value: json.dumps({"enterprise_name": value.enterprise_name}),
                decode_canonical_input=lambda text: SimpleNamespace(
                    period=page._period_for_import(), enterprise_name=json.loads(text)["enterprise_name"],
                ),
            ),
        )
        fake.calculator_factory.return_value.calculate.return_value = preview_result
        fake.excel_factory.return_value = SimpleNamespace(
            template_button_label="下载测试模板", template_description="测试表式",
            context=workbook_context, import_preview=import_preview,
        )
        registry = StandardRegistry((fake,))
        runtime = StandardRuntime(CatalogQueryService.empty(), registry=registry)
        with TemporaryDirectory() as temporary:
            repository = SQLiteProjectWorkspaceRepository(Path(temporary) / "projects.sqlite", standard_registry=registry)
            page = ExcelImportPage(standard_runtime=runtime, project_service=ProjectWorkspaceService(repository))
            created = Mock()
            page.record_created.connect(created)
            try:
                page.import_period_type.setCurrentIndex(page.import_period_type.findData("ANNUAL"))
                page.import_period_start.setText("2025-01-01")
                page.import_period_end.setText("2025-12-31")
                page._select_workbook(Path("test-workbook.xlsx"))
                page._run_selected_workbook_preview()
                self.assertTrue(page.save_project_button.isEnabled())
                page._save_preview_as_project()
                self.assertEqual(page._workspace.standard_identity, fake.identity)
                self.assertNotIn("电力地区", page.saved_context_label.text())
                page.calculation_use_case = Mock()
                page.calculation_use_case.calculate.return_value = SimpleNamespace(
                    successful=True, result=preview_result.result, record=None, problems=(),
                )
                page._calculate_selected_unit()
                self.assertIn("未附带已保存的正式记录", page.status_label.text())
                self.assertEqual(repository.get(page._workspace.project_id).units[0].record_ids, ())
                created.assert_not_called()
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
        document["standard_id"]="unknown"
        with self.assertRaises(CanonicalInputCodecError):decode_canonical_input(json.dumps(document),standard_registry=registry)
        document["standard_id"]=fake.standard_id;document["input_version"]=99
        with self.assertRaises(CanonicalInputCodecError):decode_canonical_input(json.dumps(document),standard_registry=registry)

    def test_catalog_uses_registered_reference_provider_without_registration_order_fallback(self):
        from dataclasses import replace

        table = SimpleNamespace(source_table_id="t", source_id="s", provider_id="sample")
        view = ("列",), (("值",),), "来源"
        provider = Mock(return_value=view)
        first = replace(self.fake("A"), reference_providers=(("sample", provider),))
        second = replace(self.fake("B"), reference_providers=(("sample", provider),))
        repository = Mock()
        repository.list_source_tables.return_value = (table,)
        repository.list_sources.return_value = ()
        catalog = CatalogQueryService(repository, standard_registry=StandardRegistry((first, second)))
        self.assertEqual(catalog.get_source_table_view("t"), view)
        provider.assert_called_once_with(table, "标准资料")
        ambiguous = replace(second, reference_providers=(("sample", Mock()),))
        with self.assertRaisesRegex(ValueError, "多个实现"):
            StandardRegistry((ambiguous, first)).reference_view(table, "标准资料")

    def test_registry_rejects_duplicate_implementations(self):
        fake = self.fake()
        with self.assertRaises(ValueError):
            StandardRegistry((fake, fake))
