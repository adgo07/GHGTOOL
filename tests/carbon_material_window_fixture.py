from datetime import date
from pathlib import Path
import tempfile

from PySide6.QtWidgets import QApplication

from apps.carbon_accounting_desktop.app import create_main_window
from apps.carbon_accounting_desktop.config import AppConfig
from packages.application import CatalogQueryService
from packages.persistence import SQLiteCatalogRepository, build_catalog_database
from packages.persistence.in_memory_records import InMemoryRecordRepository
from packages.reference_data import DEFAULT_SOURCE_PATH
from packages.ui.view_models import AppRoute
from tests.ui_tree_helpers import dispose_test_widget


class CarbonMaterialCatalogUiFixture:
    catalog_as_of: date | None = date(2026, 9, 12)

    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])
        cls.temp_directory = tempfile.TemporaryDirectory()
        cls.catalog_path = Path(cls.temp_directory.name) / "catalog.sqlite"
        build_catalog_database(DEFAULT_SOURCE_PATH, cls.catalog_path)
        cls.catalog_repository = SQLiteCatalogRepository(cls.catalog_path)
        cls.catalog_service = CatalogQueryService(cls.catalog_repository, as_of=cls.catalog_as_of)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temp_directory.cleanup()


class CarbonMaterialWindowFixture(CarbonMaterialCatalogUiFixture):
    catalog_as_of = None

    def setUp(self) -> None:
        self.window = create_main_window(
            AppConfig(catalog_database=self.catalog_path),
            catalog_service=self.catalog_service,
            record_repository=InMemoryRecordRepository(),
        )
        self.window.show()
        self.shell = self.window.centralWidget()
        self.shell.navigate(AppRoute.NEW_ACCOUNTING)
        self.application.processEvents()
        self.page = self.shell.pages[AppRoute.NEW_ACCOUNTING]

    def tearDown(self) -> None:
        self.window.close()
        dispose_test_widget(self.window)
        self.application.processEvents()
