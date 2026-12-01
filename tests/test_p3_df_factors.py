"""D regression: read-only presentation and complete, reachable provenance."""
import gc
import json
import os
import tempfile
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QAbstractItemView, QDialog, QLabel, QPushButton, QToolButton
from apps.carbon_accounting_desktop.config import AppConfig
from apps.carbon_accounting_desktop.product import create_shell
from packages.application.catalog_queries import CatalogQueryService, NATIONAL_REFERENCE_SOURCE_ID
from packages.core.models import NationalFactorSnapshot, ParameterSelectionMethod, ParameterSnapshot
from packages.persistence import SQLiteCatalogRepository, build_catalog_database
from packages.reference_data import DEFAULT_SOURCE_PATH
from packages.standards.national_default_factors import _check_conversion, _parse_asset, national_factor_binding_history
from packages.ui.catalog_pages import ParameterFactorLibraryPage, show_record_national_references
from packages.ui.view_models import AppRoute

class P3DFFactorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.temp = tempfile.TemporaryDirectory()
        cls.path = build_catalog_database(DEFAULT_SOURCE_PATH, Path(cls.temp.name) / "catalog.sqlite")
        cls.service = CatalogQueryService(SQLiteCatalogRepository(cls.path))

    @classmethod
    def tearDownClass(cls):
        gc.collect()
        cls.temp.cleanup()

    def setUp(self):
        self.page = ParameterFactorLibraryPage(self.service, lambda *_: None)
        self.page.resize(1000, 700)
        self.page.show()
        self.app.processEvents()

    def tearDown(self):
        self.page.hide()
        self.page.deleteLater()
        self.app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        del self.page
        gc.collect()

    def test_registered_source_table_is_read_only_and_full_text_reachable(self):
        page = self.page
        page.source_filter.setCurrentIndex(page.source_filter.findData("SRC-32151-34-2024"))
        page.table_filter.setCurrentIndex(page.table_filter.findText("C.1", Qt.MatchFlag.MatchContains))
        self.assertGreater(page.factor_table.rowCount(), 20)
        self.assertIn("单位热值含碳量", page.browse_table_note.text())
        self.assertIn("历史缺省，仅供追溯", page.browse_table_note.text())
        self.assertEqual(page.factor_table.editTriggers(), QAbstractItemView.EditTrigger.NoEditTriggers)
        for row in range(page.factor_table.rowCount()):
            for col in range(page.factor_table.columnCount()):
                cell = page.factor_table.item(row, col)
                self.assertEqual(cell.toolTip(), cell.text())
                self.assertFalse(cell.flags() & Qt.ItemFlag.ItemIsEditable)

    def test_search_value_unit_condition_and_keyboard_reachable_trace(self):
        page = self.page
        page.view_mode_filter.setCurrentIndex(page.view_mode_filter.findData("search"))
        page.search_input.setText("0.11")
        self.app.processEvents()
        index = next(i for i, result in enumerate(page._search_results)
                     if result.asset is not None and result.value_text == "0.11")
        result = page._search_results[index]
        page.search_result_table.selectRow(index)
        self.app.processEvents()
        self.assertEqual(page.search_result_table.item(index, 1).text(), result.value_text)
        self.assertEqual(page.search_result_table.item(index, 2).text(), result.unit)
        self.assertEqual(page.search_result_table.item(index, 0).text(), page._asset_display_name(result))
        self.assertEqual(page.search_result_table.item(index, 3).text(), "历史缺省")
        self.assertEqual(page.search_result_table.editTriggers(), QAbstractItemView.EditTrigger.NoEditTriggers)
        toggle = page.findChild(QToolButton, "parameterDetailTraceToggle")
        self.assertIsNotNone(toggle)
        self.assertFalse(toggle.isChecked())
        toggle.setFocus()
        QTest.keyClick(toggle, Qt.Key.Key_Space)
        self.app.processEvents()
        self.assertTrue(toggle.isChecked())
        text = "\n".join(label.text() for label in page.factor_detail_host.findChildren(QLabel))
        for expected in ("0.11", result.unit, "7.5.6", "来源有效期", "数据类型", "原始值", "历史缺省，仅供追溯"):
            self.assertIn(expected, text)
        self.assertTrue(page.factor_detail_scroll.widgetResizable())
        self.assertGreaterEqual(page.factor_detail_scroll.width(), 320)

    def test_search_national_entry_identity_and_open_exact_saved_binding(self):
        entry_id = "ncsc-2026-elec-2023-national-average"
        service = CatalogQueryService(self.service.repository, as_of=date(2026, 11, 30))
        for query in (entry_id, "NCSC-2026", "2025-12-31"):
            results = service.search_reference_library(query, source_id=NATIONAL_REFERENCE_SOURCE_ID)
            self.assertTrue(any(result.key == entry_id for result in results), query)
        scope, factor = national_factor_binding_history(entry_id, as_of=service.as_of)[0]
        evidence = NationalFactorSnapshot(
            entry_id, factor.entry_revision, factor.binding_id, factor.binding_revision, factor.asset_version,
            factor.asset_sha256, factor.published_at, factor.source_url, str(factor.original_value), factor.original_unit,
        )
        entry, matched_binding = service.find_national_reference_revision(evidence)
        self.assertEqual(entry[0].verification_id, entry_id)
        self.assertEqual(matched_binding, (scope, factor))
        snapshot = ParameterSnapshot(
            "test.snapshot", "test.parameter", factor.factor_id, factor.value, factor.unit, factor.source_id,
            factor.source_version, ParameterSelectionMethod.USER_SELECTED_LIBRARY_VALUE, "台账核对",
            scope[0], datetime(2026, 11, 30, tzinfo=timezone.utc), national_factor=evidence,
        )

        def verify(dialog):
            text = "\n".join(label.text() for label in dialog.findChildren(QLabel))
            self.assertIn("核算时采用的冻结依据", text)
            self.assertIn("当前目录中的同一修订", text)
            self.assertIn(evidence.binding_id, text)
            self.assertIn(evidence.asset_sha256, text)

        with patch.object(QDialog, "exec", new=verify):
            show_record_national_references(self.page, service, (snapshot,))

    def test_source_filter_and_empty_search_do_not_leave_stale_detail(self):
        page = self.page
        page.view_mode_filter.setCurrentIndex(page.view_mode_filter.findData("search"))
        page.search_input.setText("0.11")
        self.assertGreater(page.search_result_table.rowCount(), 0)
        page.search_input.setText("不存在的参数-P3-DF-空态")
        self.app.processEvents()
        self.assertEqual(page.search_result_table.rowCount(), 0)
        self.assertIn("0", page.result_summary.text())
        labels = page.factor_detail_host.findChildren(QLabel, "emptyStateDescription")
        self.assertTrue(labels)
        self.assertIn("没有找到", labels[-1].text())

    def test_verified_source_with_no_binding_is_visible_in_each_offline_profile(self):
        expected = {
            "电煤": "96.2", "无烟煤": "98.3", "炼焦烟煤": "94.6", "一般烟煤": "94.6",
            "褐煤": "101.2", "煤制品": "97.5", "焦炭": "107.1", "焦炉煤气": "44.4",
            "高炉煤气": "259.6", "转炉煤气": "181.9", "其他煤气": "44.4",
        }
        for mode in ("full", "carbon-material", "building-gypsum"):
            with self.subTest(mode=mode):
                shell = create_shell(AppConfig(catalog_database=self.path, standard_profile=mode))
                self.addCleanup(shell.deleteLater)
                shell.navigate(AppRoute.FACTORS)
                page = shell.pages[AppRoute.FACTORS]
                page.source_filter.setCurrentIndex(page.source_filter.findData(NATIONAL_REFERENCE_SOURCE_ID))
                coal_rows = {
                    label.split("／")[-2]: row
                    for row in range(page.factor_table.rowCount())
                    if "／煤炭／二氧化碳／" in (label := page.factor_table.item(row, 0).text())
                    and page.factor_table.item(row, 1).text().endswith(" tCO₂/TJ")
                }
                self.assertEqual(set(coal_rows), set(expected))
                for name, value in expected.items():
                    row = coal_rows[name]
                    self.assertEqual(page.factor_table.item(row, 1).text(), f"{value} tCO₂/TJ")
                    self.assertIn("暂无适用绑定", page.factor_table.item(row, 2).text())
                page.view_mode_filter.setCurrentIndex(page.view_mode_filter.findData("search"))
                page.search_input.setText("电煤")
                index = next(i for i, result in enumerate(page._search_results)
                             if result.national_entry is not None and result.national_entry.original_unit == "tCO₂/TJ")
                page.search_result_table.selectRow(index)
                labels = "\n".join(label.text() for label in page.factor_detail_host.findChildren(QLabel))
                self.assertIn("火电企业实测数据", labels)
                self.assertIn("官方条目未标明", labels)
                self.assertIn("暂无适用绑定", labels)
                official = page.factor_detail_host.findChild(QPushButton, "openOfficialReferenceButton")
                self.assertIsNotNone(official)
                with patch("packages.ui.catalog_pages.QDesktopServices.openUrl") as open_url:
                    official.click()
                self.assertEqual(open_url.call_args.args[0].host(), "data.ncsc.org.cn")
                page.search_input.setText("焦炉煤气")
                index = next(i for i, result in enumerate(page._search_results)
                             if result.national_entry is not None and result.national_entry.original_unit == "tCO₂/TJ")
                page.search_result_table.selectRow(index)
                QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                labels = "\n".join(label.text() for label in page.factor_detail_host.findChildren(QLabel))
                self.assertIn("2006年IPCC清单指南", labels)
                self.assertIn("国家应对气候变化战略研究和国际合作中心摘录", labels)
                self.assertNotIn("火电企业实测数据", labels)

    def test_no_verified_source_has_an_explicit_browse_empty_state(self):
        with patch("packages.application.catalog_queries.national_factor_reference_view", return_value=()):
            page = ParameterFactorLibraryPage(self.service, lambda *_: None)
            self.addCleanup(page.deleteLater)
            page.source_filter.setCurrentIndex(page.source_filter.findData(NATIONAL_REFERENCE_SOURCE_ID))
            self.assertIn("暂无已核验的适用绑定", page.national_notice.text())
            self.assertIn("还没有已核验的原始条目", page.browse_table_note.text())

    def test_process_range_keeps_exact_text_and_is_rejected_as_a_binding(self):
        page = self.page
        page.source_filter.setCurrentIndex(page.source_filter.findData(NATIONAL_REFERENCE_SOURCE_ID))
        page.search_input.setText("0.40~0.48")
        self.app.processEvents()
        result, = page._search_results
        self.assertEqual(result.value_text, "0.40~0.48")
        self.assertEqual(result.unit, "tCO₂/t carbonate")
        self.assertFalse(result.national_entry_bound)
        page.search_result_table.selectRow(0)
        labels = "\n".join(label.text() for label in page.factor_detail_host.findChildren(QLabel))
        self.assertIn("0.40~0.48 tCO₂/t carbonate", labels)
        self.assertIn("分子式质量比值", labels)

        asset = json.loads((Path(__file__).resolve().parents[1]
                            / "packages/standards/national_default_factors.json").read_text(encoding="utf-8"))
        entry, = [row for row in asset["entries"] if row["verification_id"] == result.national_entry.verification_id]
        for single_value in ("0.40", "0.44", "0.48"):
            binding = {
                "verification_id": entry["verification_id"], "standard_id": "gbt_32151_10_2023",
                "role": "carbonate_process_co2e.factor", "subject_id": "铁白云石",
                "region": None, "direction": None, "valid_from": None, "valid_to": None,
                "value": single_value, "unit": "tCO₂/t", "denominator_qualifier": "carbonate",
                "applicability_evidence": "仅用于测试不可绑定的源区间",
            }
            with self.subTest(value=single_value), self.assertRaisesRegex(ValueError, "区间只供查阅"):
                _parse_asset(json.dumps({"asset_version": "test-range", "entries": [entry], "bindings": [binding]}))

    def test_process_units_keep_exact_gas_and_explicit_activity_material(self):
        cases = (
            ("0.440", "tCO₂/t carbonate", "tCO2/t", "carbonate"),
            ("300", "kgN₂O/t Adipic Acid", "kgN₂O/t", "Adipic Acid"),
        )
        for value, original, canonical, qualifier in cases:
            _check_conversion(Decimal(value), original, Decimal(value), canonical, denominator_qualifier=qualifier)
            for unit, wrong_qualifier in ((canonical, "other"), ("tC/t", qualifier)):
                with self.subTest(unit=unit, qualifier=wrong_qualifier), self.assertRaisesRegex(ValueError, "分母"):
                    _check_conversion(Decimal(value), original, Decimal(value), unit, denominator_qualifier=wrong_qualifier)

    def test_registered_binding_status_tracks_the_offline_profile(self):
        fixture = _parse_asset(json.dumps({
            "asset_version": "test.synthetic",
            "entries": [{
                "verification_id": "test.heat", "factor_id": "factor.test.heat", "value": "0.125",
                "unit": "tCO₂/GJ", "source_id": "source.test", "source_version": "test.version",
                "source_url": "https://example.com/browse-test", "source_location": "合成供热条目",
                "factor_year": 2026, "applicability": "合成绑定测试",
            }],
            "bindings": [{
                "verification_id": "test.heat", "standard_id": "gbt_32151_39_2025",
                "role": "heat_in.factor", "subject_id": "heat", "region": None, "direction": "purchase",
                "valid_from": "2026-01-01", "valid_to": "2026-12-31", "value": "0.125",
                "unit": "tCO₂/GJ", "applicability_evidence": "合成测试范围",
            }],
        }))
        for mode, expected in (
            ("full", "已登记适用范围"),
            ("building-gypsum", "已登记适用范围"),
            ("carbon-material", "暂无适用绑定"),
        ):
            with self.subTest(mode=mode), patch(
                "packages.standards.national_default_factors._national_asset", return_value=fixture,
            ):
                shell = create_shell(AppConfig(catalog_database=self.path, standard_profile=mode))
                self.addCleanup(shell.deleteLater)
                shell.navigate(AppRoute.FACTORS)
                page = shell.pages[AppRoute.FACTORS]
                page.source_filter.setCurrentIndex(page.source_filter.findData(NATIONAL_REFERENCE_SOURCE_ID))
                self.assertIn(expected, page.factor_table.item(0, 2).text())
