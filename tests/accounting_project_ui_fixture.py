from __future__ import annotations

from datetime import date
from hashlib import sha256
import os
from pathlib import Path
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from packages.application import CatalogQueryService, ProjectWorkspaceService
from packages.application.carbon_accounting import CarbonAccountingUseCase, create_g06_parameter_resolver
from packages.persistence import SQLiteCatalogRepository, SQLiteProjectWorkspaceRepository, build_catalog_database
from packages.persistence.in_memory_records import InMemoryRecordRepository
from packages.reference_data import DEFAULT_SOURCE_PATH
from packages.standards.carbon_material import CarbonMaterialCalculator
from packages.ui.carbon_material_page import CarbonMaterialAccountingPage
from tests.ui_tree_helpers import dispose_test_widget


class AccountingProjectUiFixture:
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])
        # Only immutable catalog data is shared. Projects, records, services and
        # widgets are freshly constructed for every test, including reopen tests.
        cls.catalog_directory = tempfile.TemporaryDirectory()
        cls.catalog_path = build_catalog_database(
            DEFAULT_SOURCE_PATH, Path(cls.catalog_directory.name) / "catalog.sqlite"
        )
        cls.catalog_hash = sha256(cls.catalog_path.read_bytes()).hexdigest()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            if sha256(cls.catalog_path.read_bytes()).hexdigest() != cls.catalog_hash:
                raise AssertionError("共享只读目录夹具被修改")
        finally:
            cls.catalog_directory.cleanup()

    def setUp(self) -> None:
        from tests.carbon_national_fixture import PROJECT_SCOPES, patch_carbon_factors

        self.enterContext(patch_carbon_factors(*PROJECT_SCOPES))
        self.temp_directory = tempfile.TemporaryDirectory()
        root = Path(self.temp_directory.name)
        self.root = root
        self.catalog_service = CatalogQueryService(
            SQLiteCatalogRepository(self.catalog_path), as_of=date(2026, 9, 23)
        )
        self.project_service = ProjectWorkspaceService(
            SQLiteProjectWorkspaceRepository(root / "projects.sqlite")
        )
        self.records = InMemoryRecordRepository()
        self.page = self._new_page()

    def tearDown(self) -> None:
        self.page.close()
        dispose_test_widget(self.page)
        self.application.processEvents()
        self.temp_directory.cleanup()

    def _new_page(self) -> CarbonMaterialAccountingPage:
        calculator = CarbonMaterialCalculator(
            parameter_resolver=create_g06_parameter_resolver(self.catalog_service.repository)
        )
        return CarbonMaterialAccountingPage(
            catalog_service=self.catalog_service,
            record_repository=self.records,
            calculation_use_case=CarbonAccountingUseCase(calculator, self.records),
            project_service=self.project_service,
        )
