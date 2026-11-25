"""Windows Qt form geometry and conditional input controls at the supported narrow width."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QComboBox, QPushButton, QToolButton

from apps.carbon_accounting_desktop.app import create_main_window
from apps.carbon_accounting_desktop.config import AppConfig
from packages.application.enterprise_accounting import INDUSTRIES
from packages.persistence import build_catalog_database
from packages.ui.view_models import AppRoute


class NarrowEnterprisePageTests(unittest.TestCase):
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
                    app.processEvents()
