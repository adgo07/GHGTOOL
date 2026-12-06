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
from PySide6.QtWidgets import QApplication, QAbstractItemView, QComboBox, QDialog, QLabel, QPushButton, QToolButton
from apps.carbon_accounting_desktop.config import AppConfig
from apps.carbon_accounting_desktop.product import create_shell
from packages.application.catalog_queries import CatalogQueryService
from packages.application.factor_library_context import FactorLibraryContext
from packages.core.models import NationalFactorSnapshot, ParameterSelectionMethod, ParameterSnapshot
from packages.persistence import SQLiteCatalogRepository, build_catalog_database
from packages.reference_data import DEFAULT_SOURCE_PATH
from packages.standards.industry_electricity_scope import MARKET_POWER
from packages.standards.national_default_factors import _check_conversion, _parse_asset, national_factor_binding_history
from packages.ui.catalog_pages import ParameterFactorLibraryPage
from packages.ui.record_factor_details import show_record_national_references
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

    def test_release_results_are_read_only_and_full_text_reachable(self):
        page = self.page
        self.assertTrue(page.national_mode_button.isChecked())
        self.assertGreater(page.result_table.rowCount(), 20)
        self.assertEqual(page.result_table.editTriggers(), QAbstractItemView.EditTrigger.NoEditTriggers)
        for row in range(page.result_table.rowCount()):
            for col in range(page.result_table.columnCount()):
                cell = page.result_table.item(row, col)
                self.assertEqual(cell.toolTip(), cell.text())
                self.assertFalse(cell.flags() & Qt.ItemFlag.ItemIsEditable)

    def test_binding_filter_and_page_jump_keep_reference_entries_reachable(self):
        page = self.page
        self.assertTrue(page._visible_results[0].bound)
        all_rows = page._results
        page.binding_filter.setCurrentIndex(2)
        self.assertEqual(page._results, tuple(row for row in all_rows if not row.bound))
        page.page_jump.setValue(2)
        self.assertEqual(page._visible_results[0], page._results[page._PAGE_SIZE])
        page.binding_filter.setCurrentIndex(1)
        self.assertEqual(page.page_jump.value(), 1)
        self.assertEqual(page._results, tuple(row for row in all_rows if row.bound))

    def test_both_modes_offer_keyboard_help_on_factor_lookup_and_applicability(self):
        page = self.page
        help_button = page.findChild(QToolButton, "informationTip")
        self.assertTrue(help_button.isVisible())
        self.assertEqual(help_button.focusPolicy(), Qt.FocusPolicy.StrongFocus)
        self.assertTrue(page.national_mode_button.isChecked())
        for phrase in ("适用条件", "国家库缺项时", "历史取值保留供追溯"):
            self.assertIn(phrase, help_button.accessibleDescription())
        page.standard_mode_button.click()
        self.assertTrue(help_button.isVisible())
        self.assertTrue(page.result_summary.isHidden())
        self.assertIn("选择标准版本", page.empty_message.text())

    def test_market_zero_shows_standard_source_and_evidence_before_details(self):
        page = self.page
        conditions = {"power_accounting_scope": MARKET_POWER}
        context = FactorLibraryContext("gbt_32151_51_2025", "2025", 2026, "power_in", conditions)
        page.set_context(context)
        page.result_table.selectRow(0)
        self.assertIn("需提供取值依据", page.result_table.item(0, 3).text())
        self.assertTrue(page.selection_basis.isVisible())

        proof = "合同｜结算凭证｜绿证"
        page.set_context(FactorLibraryContext(
            context.standard_id, context.standard_version, context.accounting_year, context.activity,
            conditions | {"power_scope_evidence": proof},
        ))
        index = next(i for i, result in enumerate(page._visible_results) if result.value == "0")
        row = page._visible_results[index]
        self.assertIsNone(row.national_entry_key)
        self.assertIn(row.source, page.result_table.item(index, 3).text())
        self.assertNotIn("国家因子库", page.result_table.item(index, 3).text())
        page.result_table.selectRow(index)
        self.assertIs(page.view_stack.currentWidget(), page.list_page)
        self.assertTrue(page.selection_basis.isVisible())
        self.assertIn(proof, page.selection_basis.text())
        self.assertIn(row.source_location, page.selection_basis.text())

    def test_missing_national_factor_and_required_measurement_have_distinct_guidance(self):
        page = self.page
        page.set_context(FactorLibraryContext(
            "gbt_32151_52_2025", "2025", 2026, "power_in", {"factor_region": "宁夏"},
        ))
        page.result_table.selectRow(0)
        self.assertIn("本条件下无适用值", page.result_table.item(0, 3).text())
        self.assertIn("没有匹配的国家库条目", page.selection_basis.text())
        self.assertIn("是否允许其他取值路径", page.selection_basis.text())

        page.set_context(FactorLibraryContext("gbt_32151_45_2024", "2024", 2026, "ore"))
        page.result_table.selectRow(0)
        self.assertIn("需实测", page.result_table.item(0, 3).text())
        self.assertIn("GB/T 1876", page.selection_basis.text())
        self.assertNotIn("是否允许其他取值路径", page.selection_basis.text())

    def test_fixed_gwp_shows_the_standard_table_before_details(self):
        page = self.page
        page.standard_mode_button.click()
        page.standard_filter.setCurrentIndex(page.standard_filter.findData("gbt_32151_17_2023"))
        page.standard_search.setText("HFC-134a")
        index = next(i for i, result in enumerate(page._visible_results) if result.value == "1300")
        result = page._visible_results[index]
        page.result_table.selectRow(index)
        self.assertIs(page.view_stack.currentWidget(), page.list_page)
        self.assertIsNone(result.national_entry_key)
        self.assertIn("标准参数", page.result_table.item(index, 3).text())
        self.assertIn("C.4", page.selection_basis.text())
        self.assertTrue(page.selection_basis.isVisible())

    def test_search_value_unit_condition_and_keyboard_reachable_trace(self):
        page = self.page
        page.national_search.setText("ncsc-2026-elec-2023-national-average")
        self.app.processEvents()
        result = page._visible_results[0]
        page.result_table.selectRow(0)
        page.result_table.setFocus()
        QTest.keyClick(page.result_table, Qt.Key.Key_Return)
        self.app.processEvents()
        self.assertEqual(page.result_table.item(0, 2).text(),
                         f"{result.entry.value_text} {result.entry.original_unit}")
        toggle = page.findChild(QToolButton, "parameterDetailTraceToggle")
        self.assertIsNotNone(toggle)
        self.assertFalse(toggle.isChecked())
        toggle.setFocus()
        QTest.keyClick(toggle, Qt.Key.Key_Space)
        self.app.processEvents()
        self.assertTrue(toggle.isChecked())
        labels = "\n".join(label.text() for label in page.detail_host.findChildren(QLabel))
        for expected in (result.entry.value_text, result.entry.original_unit, "官方适用说明", "发布依据", "核验日期"):
            self.assertIn(expected, labels)
        binding_selector = next(control for control in page.detail_host.findChildren(QComboBox)
                                if control.accessibleName() == "适用的标准版本和工况")
        self.assertGreater(binding_selector.count(), 1)
        binding_selector.setCurrentIndex(1)
        evidence = "\n".join(label.text() for label in page.detail_host.findChildren(QLabel))
        self.assertIn("绑定编号", evidence)
        self.assertTrue(page.detail_scroll.widgetResizable())
        page.detail_back_button.click()
        self.assertEqual(page.result_table.currentRow(), 0)
        self.assertEqual(page.national_search.text(), "ncsc-2026-elec-2023-national-average")

    def test_search_national_entry_identity_and_open_exact_saved_binding(self):
        entry_id = "ncsc-2026-elec-2023-national-average"
        service = CatalogQueryService(self.service.repository, as_of=date(2026, 11, 30))
        for query in (entry_id, "NCSC-2026", "2025-12-31"):
            self.page.national_search.setText(query)
            self.assertTrue(any(result.entry.verification_id == entry_id for result in self.page._results), query)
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
            self.assertIn("采用说明", text)
            self.assertNotIn("当前目录中的同一修订", text)
            self.assertIn("当时未记录", text)
            self.assertIn(evidence.binding_id, text)
            self.assertIn(evidence.asset_sha256, text)

        with patch.object(QDialog, "exec", new=verify):
            show_record_national_references(self.page, (snapshot,))

    def test_national_accounting_scope_uses_conditions_and_preserves_the_selected_revision(self):
        page = self.page
        page.national_search.setText("电煤")
        page.national_scope_button.click()
        page.standard_filter.setCurrentIndex(page.standard_filter.findData("gbt_32151_34_2024"))
        page.accounting_year_filter.setCurrentIndex(page.accounting_year_filter.findData(2023))
        page.activity_filter.setCurrentIndex(page.activity_filter.findText("购入电力"))
        self.app.processEvents()
        for key, value in (("geographic_level", "全国"), ("electricity_attribute", "ORDINARY")):
            control = next(field for field in page.condition_panel.findChildren(QComboBox)
                           if field.isVisible() and field.property("conditionKey") == key)
            control.setCurrentIndex(control.findData(value))
            self.app.processEvents()
        index = next(i for i, result in enumerate(page._visible_results) if result.parameter == "全国电力平均")
        self.assertEqual(page._visible_results[index].value, "0.5306")
        self.assertIn("国家因子库", page.result_table.item(index, 3).text())
        page.result_table.selectRow(index)
        self.assertFalse(page.selection_basis.isVisible())
        page.detail_button.click()
        link = next(button for button in page.detail_host.findChildren(QPushButton)
                    if button.text() == "查看国家库发布依据")
        link.click()
        self.assertIn("发布依据", [label.text() for label in page.detail_host.findChildren(QLabel)])
        page.detail_back_button.click()
        page.detail_back_button.click()
        self.assertEqual(page.result_table.currentRow(), index)
        self.assertEqual(page.accounting_year_filter.currentData(), 2023)
        page.national_scope_button.click()
        self.assertEqual(page.national_search.text(), "电煤")

    def test_damaged_annual_conditions_leave_publication_lookup_available(self):
        from packages.application.factor_library import AnnualFactorLibraryAssetError

        page = self.page
        page.national_scope_button.click()
        index = page.standard_filter.findData("gbt_32151_39_2025")
        self.assertGreater(index, 0)
        page.standard_filter.setCurrentIndex(index)
        self.assertGreater(page.activity_filter.count(), 1)
        with patch("packages.application.factor_library._annual_audit",
                   side_effect=AnnualFactorLibraryAssetError("synthetic damaged index")):
            with self.assertLogs("packages.ui.catalog_pages", level="ERROR"):
                page.activity_filter.setCurrentIndex(1)
            self.assertEqual(page.condition_grid.count(), 0)
            self.assertFalse(page.condition_panel.isVisible())
            self.assertFalse(page.result_table.isVisible())
            self.assertIn("年度适用性资料无法读取", page.empty_message.text())
            page.national_scope_button.click()
            page.national_search.setText("电煤")
            self.assertTrue(page.result_table.isVisible())
            self.assertGreater(page.result_table.rowCount(), 0)

    def test_empty_search_does_not_leave_stale_detail(self):
        page = self.page
        page.national_search.setText("电煤")
        self.assertGreater(page.result_table.rowCount(), 0)
        page.national_search.setText("不存在的参数-P3-DF-空态")
        self.app.processEvents()
        self.assertEqual(page.result_table.rowCount(), 0)
        self.assertIn("0", page.result_summary.text())
        self.assertIn("没有符合", page.empty_message.text())
        self.assertFalse(page.detail_button.isEnabled())

    def test_verified_source_with_no_binding_is_visible_in_each_offline_profile(self):
        for mode in ("full", "carbon-material", "building-gypsum"):
            with self.subTest(mode=mode):
                shell = create_shell(AppConfig(catalog_database=self.path, standard_profile=mode))
                self.addCleanup(shell.deleteLater)
                shell.navigate(AppRoute.FACTORS)
                page = shell.pages[AppRoute.FACTORS]
                page.national_search.setText("电煤")
                index = next(i for i, result in enumerate(page._visible_results)
                             if result.entry.original_unit == "tCO₂/TJ" and result.entry.edition_year == 2026)
                result = page._visible_results[index]
                self.assertEqual(result.entry.value_text, "96.2")
                self.assertIn("暂无适用绑定", result.status)
                page.result_table.selectRow(index)
                page.detail_button.click()
                labels = "\n".join(label.text() for label in page.detail_host.findChildren(QLabel))
                self.assertIn("火电企业实测数据", labels)
                self.assertIn("官方条目未标明", labels)
                self.assertIn("暂无适用绑定", labels)
                official = page.detail_host.findChild(QPushButton, "openOfficialReferenceButton")
                self.assertIsNotNone(official)
                with patch("packages.ui.catalog_pages.QDesktopServices.openUrl") as open_url:
                    official.click()
                self.assertEqual(open_url.call_args.args[0].host(), "data.ncsc.org.cn")

    def test_no_verified_source_has_an_explicit_empty_state(self):
        with patch("packages.application.catalog_queries.national_factor_reference_view", return_value=()):
            page = ParameterFactorLibraryPage(self.service, lambda *_: None)
            self.addCleanup(page.deleteLater)
            self.assertEqual(page.result_table.rowCount(), 0)
            self.assertIn("没有符合", page.empty_message.text())

    def test_process_range_keeps_exact_text_and_is_rejected_as_a_binding(self):
        page = self.page
        page.national_search.setText("0.40~0.48")
        self.app.processEvents()
        result = page._visible_results[0]
        self.assertEqual(result.entry.value_text, "0.40~0.48")
        self.assertEqual(result.entry.original_unit, "tCO₂/t carbonate")
        self.assertFalse(result.bound)
        page.result_table.selectRow(0)
        page.detail_button.click()
        labels = "\n".join(label.text() for label in page.detail_host.findChildren(QLabel))
        self.assertIn("0.40~0.48", labels)
        self.assertIn("tCO₂/t carbonate", labels)
        self.assertIn("分子式质量比值", labels)

        asset = json.loads((Path(__file__).resolve().parents[1]
                            / "packages/standards/national_default_factors.json").read_text(encoding="utf-8"))
        entry, = [row for row in asset["entries"] if row["verification_id"] == result.entry.verification_id]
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
                self.assertIn(expected, page.result_table.item(0, 3).text())
