"""Accounting round trips keep the exact draft and pass business context."""

import os
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QApplication, QMainWindow, QTableWidgetItem

from apps.carbon_accounting_desktop.config import AppConfig
from apps.carbon_accounting_desktop.product import create_shell
from packages.application.catalog_queries import CatalogQueryService
from packages.application.factor_library_context import qualified_market_purchase_condition
from packages.persistence import InMemoryRecordRepository, SQLiteCatalogRepository, build_catalog_database
from packages.standards.industry_electricity_scope import MARKET_POWER, PROOF_COLUMN, SCOPE_COLUMN
from packages.ui.view_models import AppRoute


class FactorLibraryContextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.directory = TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        path = build_catalog_database(output_path=Path(cls.directory.name) / "catalog.sqlite")
        cls.catalog = CatalogQueryService(SQLiteCatalogRepository(path), as_of=date(2026, 11, 30))

    def setUp(self):
        self.records = InMemoryRecordRepository()
        self.shell = create_shell(AppConfig(), catalog_service=self.catalog, record_repository=self.records)
        self.window = QMainWindow()
        self.window.setCentralWidget(self.shell)
        self.window.resize(1280, 800)
        self.window.show()
        self.addCleanup(self.window.close)
        self.addCleanup(self.window.deleteLater)
        self.flush()

    def flush(self):
        for _ in range(4):
            self.app.processEvents()

    def test_carbon_electricity_round_trip_preserves_draft_and_exact_focus(self):
        self.shell.navigate(AppRoute.NEW_ACCOUNTING)
        self.flush()
        page = self.shell.pages[AppRoute.NEW_ACCOUNTING]
        page.period_year.setValue(2026)
        page.period_type.setCurrentIndex(4)
        page.source_directory.select("electricity")
        page._source_header_buttons["electricity"][0].click()
        row = page._energy_family_rows["electricity"][0]
        row.kind.setCurrentIndex(row.kind.findData("exported_electricity"))
        row.geographic_level.setCurrentIndex(row.geographic_level.findData("省级"))
        self.assertGreater(row.region.count(), 1)
        row.region.setCurrentIndex(1)
        row.amount.setText("12.3456789")
        self.flush()
        row.amount.setFocus()
        self.assertIs(self.app.focusWidget(), row.amount)
        scrollbar = self.shell.main_scroll_area.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum() // 2)
        origin_scroll = scrollbar.value()
        self.assertGreater(origin_scroll, 0)
        before = page._capture_form_state()

        row.factor_library_button.click()
        self.flush()
        self.assertEqual(self.shell.current_route, AppRoute.FACTORS)
        library = self.shell.pages[AppRoute.FACTORS]
        context = library._context
        self.assertEqual((context.standard_id, context.standard_version), (page.standard_id, page.standard_version))
        self.assertEqual((context.accounting_year, context.period_start, context.period_end),
                         (2026, date(2026, 4, 1), date(2026, 4, 30)))
        self.assertEqual(context.activity, "electricity")
        self.assertEqual(context.conditions["direction"], "exported")
        self.assertEqual(context.conditions["geographic_level"], "省级")
        self.assertEqual(context.conditions["region"], row.region.currentData())

        library.return_to_accounting_button.click()
        self.flush()
        self.assertIs(self.shell.pages[AppRoute.NEW_ACCOUNTING], page)
        self.assertEqual(page._capture_form_state(), before)
        self.assertIs(self.app.focusWidget(), row.amount)
        self.assertEqual(scrollbar.value(), origin_scroll)
        self.assertFalse(self.records.list_all())
        self.shell.navigate(AppRoute.FACTORS)
        self.assertIsNone(library._context)
        self.assertFalse(library.return_to_accounting_button.isVisible())

    def test_enterprise_row_uses_actual_declared_use_and_does_not_change_inputs(self):
        self.shell.selected_standard_id = "gbt_32151_51_2025"
        self.shell.selected_standard_version = "2025"
        self.shell.navigate(AppRoute.NEW_ACCOUNTING)
        self.flush()
        page = self.shell.pages[AppRoute.NEW_ACCOUNTING]
        page.fields["year"].setText("2026")
        page.selector.setCurrentIndex(page.selector.findData("power_in"))
        fields = page.spec["tables"]["power_in"][1]
        page.table.setRowCount(2)
        for index, inputs in enumerate((
            {"amount": "6", "factor": ".5", "power_category": "常规网电"},
            {"amount": "4", "factor": "0", "power_category": "符合条件的市场化非化石购电",
             SCOPE_COLUMN[0]: MARKET_POWER, PROOF_COLUMN[0]: "合同1｜结算1｜绿证1"},
        )):
            for column, (field, _, _) in enumerate(fields):
                if field in inputs:
                    page.table.setItem(index, column, QTableWidgetItem(inputs[field]))
        page.table.setCurrentCell(1, 0)
        before = page.canonical().unpack()
        page.table.setFocus()
        page.row_factor_library.click()
        self.flush()
        library = self.shell.pages[AppRoute.FACTORS]
        self.assertEqual(library._context.activity, "power_in")
        self.assertEqual(library._context.conditions["power_category"], "符合条件的市场化非化石购电")
        self.assertEqual(library._context.conditions["has_market_purchase"], "是")
        self.assertEqual(library._context.conditions["factor"], "0")
        library.return_to_accounting_button.click()
        self.flush()
        self.assertEqual(page.canonical().unpack(), before)
        self.assertEqual(page.table.currentRow(), 1)
        self.assertIs(self.app.focusWidget(), page.table)
        self.assertFalse(self.records.list_all())

    def test_unconfirmed_scope_or_incomplete_proof_cannot_imply_no_market_purchases(self):
        standard_id = "gbt_32151_51_2025"
        self.assertIsNone(qualified_market_purchase_condition(standard_id, {}, scope_confirmed=False))
        self.assertEqual(qualified_market_purchase_condition(standard_id, {}, scope_confirmed=True), "否")
        tables = {"power_in": [{"amount": "4", "factor": "0", SCOPE_COLUMN[0]: MARKET_POWER}]}
        self.assertIsNone(qualified_market_purchase_condition(standard_id, tables, scope_confirmed=True))

    def test_project_entry_carries_a_cross_year_draft_without_inventing_a_year(self):
        self.shell.navigate(AppRoute.NEW_ACCOUNTING)
        self.flush()
        page = self.shell.pages[AppRoute.NEW_ACCOUNTING]
        page.period_type.setCurrentIndex(page.period_type.count() - 1)
        page.period_start.setDate(QDate(2025, 12, 1))
        page.period_end.setDate(QDate(2026, 1, 31))
        page.enterprise_name.setEditText("待保存项目")
        before = page._capture_form_state()
        page.project_factor_library.click()
        self.flush()
        library = self.shell.pages[AppRoute.FACTORS]
        self.assertIsNone(library._context.accounting_year)
        self.assertIsNone(library._context.activity)
        self.assertEqual((library._context.period_start, library._context.period_end),
                         (date(2025, 12, 1), date(2026, 1, 31)))
        library.return_to_accounting_button.click()
        self.flush()
        self.assertEqual(page._capture_form_state(), before)
        self.assertFalse(self.records.list_all())
