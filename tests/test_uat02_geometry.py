"""Focused geometry regressions for dynamic accounting rows in UAT02."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from collections import deque
from collections.abc import Callable
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from apps.carbon_accounting_desktop.app import create_main_window
from apps.carbon_accounting_desktop.config import AppConfig
from packages.application import CatalogQueryService
from packages.persistence import SQLiteCatalogRepository, build_catalog_database
from packages.reference_data import DEFAULT_SOURCE_PATH
from packages.persistence.in_memory_records import InMemoryRecordRepository
from packages.standards.carbon_material import EmissionSourceStatus
from packages.ui.view_models import AppRoute
from tests.ui_tree_helpers import dispose_test_widget


class UAT02GeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])
        cls.temp_directory = tempfile.TemporaryDirectory()
        cls.catalog_path = Path(cls.temp_directory.name) / "catalog.sqlite"
        build_catalog_database(DEFAULT_SOURCE_PATH, cls.catalog_path)
        cls.catalog_service = CatalogQueryService(
            SQLiteCatalogRepository(cls.catalog_path),
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temp_directory.cleanup()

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

    def _process_layout_events(
        self,
        expected_change: Callable[[int, int], bool] | None = None,
        *,
        timeout_ms: int = 100,
    ) -> None:
        """Wait for the expected change in the host and scrollbar together."""
        self.application.processEvents()
        QTest.qWait(5)
        deadline = time.monotonic() + timeout_ms / 1000
        samples: deque[tuple[int, int, int]] = deque(maxlen=10)
        scrollbar = self.shell.main_scroll_area.verticalScrollBar()
        while time.monotonic() < deadline:
            viewport_height = self.shell.main_scroll_area.viewport().height()
            expected_height = max(viewport_height, self.shell.page_stack.sizeHint().height())
            height = self.shell.scroll_host.height()
            scroll_max = scrollbar.maximum()
            samples.append((height, expected_height, scroll_max))
            if (
                height == expected_height
                and scroll_max == expected_height - viewport_height
                and (expected_change is None or expected_change(height, scroll_max))
            ):
                self._assert_scroll_geometry_matches_page()
                return
            self.application.processEvents()
        self.fail(
            f"正常布局事件在{timeout_ms}ms内未达到预期："
            f"height/expected/scroll_max={list(samples)}"
        )

    def _assert_scroll_geometry_matches_page(self) -> None:
        expected_height = max(
            self.shell.main_scroll_area.viewport().height(),
            self.shell.page_stack.sizeHint().height(),
        )
        self.assertEqual(self.shell.scroll_host.height(), expected_height)

    def test_dynamic_fuel_rows_resize_scroll_host_across_source_toggle(self) -> None:
        directory = self.page.source_directory
        directory.buttons["fuel"].click()
        self._process_layout_events()

        card = self.page._source_cards["CAR-SRC-FUEL-001"]
        scrollbar = self.shell.main_scroll_area.verticalScrollBar()
        self.assertIn("已启用", directory.buttons["fuel"].text())
        self.assertTrue(card.isVisible())
        self.assertEqual(len(self.page._fuel_rows), 1)
        self._assert_scroll_geometry_matches_page()

        previous_height = self.shell.scroll_host.height()
        for expected_count in (5, 20):
            while len(self.page._fuel_rows) < expected_count:
                self.page._add_fuel_row()
            self._process_layout_events(
                lambda height, scroll_max: height > previous_height and scroll_max > 0,
            )
            self.assertEqual(len(self.page._fuel_rows), expected_count)
            self._assert_scroll_geometry_matches_page()
            self.assertGreater(self.shell.scroll_host.height(), previous_height)
            self.assertGreater(scrollbar.maximum(), 0)
            previous_height = self.shell.scroll_host.height()

        self.page._fuel_rows[0].activity.setText("123.45")
        self._process_layout_events()
        expanded_height = self.shell.scroll_host.height()
        expanded_scroll_range = scrollbar.maximum()
        self.page._remove_fuel_row(self.page._fuel_rows[10])
        self._process_layout_events(
            lambda height, scroll_max: height < expanded_height and scroll_max > 0,
        )
        self.assertEqual(len(self.page._fuel_rows), 19)
        self._assert_scroll_geometry_matches_page()
        self.assertLess(self.shell.scroll_host.height(), expanded_height)
        self.assertGreater(scrollbar.maximum(), 0)

        header_switch = self.page._source_header_buttons["fuel"][0]
        self.assertTrue(header_switch.isVisible())
        header_switch.click()
        self._process_layout_events(
            lambda height, scroll_max: height < expanded_height and scroll_max < expanded_scroll_range,
        )
        collapsed_height = self.shell.scroll_host.height()
        collapsed_scroll_range = scrollbar.maximum()
        self.assertFalse(card.isVisible())
        self.assertLess(collapsed_height, expanded_height)
        self.assertLess(collapsed_scroll_range, expanded_scroll_range)

        enable_switch = directory.enable_buttons["fuel"]
        self.assertTrue(enable_switch.isVisible())
        enable_switch.click()
        self._process_layout_events(
            lambda height, scroll_max: height > collapsed_height and scroll_max > collapsed_scroll_range,
        )
        self.assertTrue(card.isVisible())
        self.assertEqual(self.page._fuel_rows[0].activity.text(), "123.45")
        self._assert_scroll_geometry_matches_page()
        self.assertGreater(self.shell.scroll_host.height(), collapsed_height)
        self.assertGreater(scrollbar.maximum(), collapsed_scroll_range)

        scrollbar.setValue(scrollbar.maximum())
        self._process_layout_events()
        self.assertEqual(scrollbar.value(), scrollbar.maximum())
        self.assertLessEqual(self.shell.scroll_host.y(), -scrollbar.maximum())

if __name__ == "__main__":
    unittest.main()
