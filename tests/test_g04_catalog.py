from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractItemView, QApplication, QLabel, QPushButton, QTableWidget, QToolButton

from apps.carbon_accounting_desktop.app import create_main_window
from apps.carbon_accounting_desktop.config import AppConfig
from packages.application.catalog_queries import CatalogQueryService
from packages.core.models import ReviewStatus, ValueType
from packages.persistence import SQLiteCatalogRepository, build_catalog_database
from packages.reference_data import DEFAULT_SOURCE_PATH
from packages.standards.carbon_material import STANDARD_ID
from packages.standards.catalog import (
    CatalogStatus,
    CatalogValueCategory,
    ParameterViewMode,
)
from packages.ui.catalog_pages import ParameterFactorLibraryPage
from packages.ui.shell import AppShell
from packages.ui.view_models import AppRoute
from packages.persistence.in_memory_records import InMemoryRecordRepository


def _standard_action_button(page: object, standard_id: str) -> QPushButton:
    buttons = page.findChildren(QPushButton, "startAccountingButton")  # type: ignore[attr-defined]
    for button in buttons:
        if button.property("standardId") == standard_id:
            return button
    raise AssertionError(f"no accounting button for {standard_id}")


class _MultiVersionRepository:
    """In-memory G04 fixture with three source-declared values for one parameter."""

    def __init__(self, repository: SQLiteCatalogRepository) -> None:
        self._repository = repository
        self._standards = repository.list_standards()
        self._sources = repository.list_sources()
        self._subjects = repository.list_subjects()
        self._parameters = repository.list_parameters()
        base_factor = next(
            factor
            for factor in repository.list_factors()
            if factor.factor_id == "natural_gas_lhv_gbt32151_34_c1"
        )
        other_factor = replace(
            base_factor,
            factor_id="natural_gas_lhv_other_2023",
            value=Decimal("400"),
            source_value=Decimal("400"),
            normalized_value=Decimal("400"),
            factor_year=2023,
            value_type=ValueType.GOVERNMENT_PUBLISHED,
            notes="测试夹具：其他适用值",
        )
        historical_factor = replace(
            base_factor,
            factor_id="natural_gas_lhv_historical_2020",
            value=Decimal("380"),
            source_value=Decimal("380"),
            normalized_value=Decimal("380"),
            factor_year=2020,
            value_type=ValueType.HISTORICAL,
            review_status=ReviewStatus.DEPRECATED,
            notes="测试夹具：历史值",
        )
        self._factors = repository.list_factors() + (other_factor, historical_factor)
        base_asset = next(
            asset for asset in repository.list_reference_data_assets()
            if asset.parameter_id == base_factor.parameter_id and asset.subject_id == base_factor.subject_id
        )
        self._assets = repository.list_reference_data_assets() + (
            replace(base_asset, asset_id="asset-natural-gas-lhv-other-2023", asset_version="2023",
                    value=Decimal("400"), source_value=Decimal("400"), normalized_value=Decimal("400"),
                    value_type=ValueType.GOVERNMENT_PUBLISHED, notes="测试夹具：其他适用值"),
            replace(base_asset, asset_id="asset-natural-gas-lhv-historical-2020", asset_version="2020",
                    value=Decimal("380"), source_value=Decimal("380"), normalized_value=Decimal("380"),
                    value_type=ValueType.HISTORICAL, notes="测试夹具：历史值"),
        )
        base_binding = next(
            binding for binding in repository.list_reference_data_bindings()
            if binding.factor_id == base_factor.factor_id
        )
        self._bindings = repository.list_reference_data_bindings() + (
            replace(base_binding, binding_id="binding-natural-gas-lhv-other-2023",
                    asset_id="asset-natural-gas-lhv-other-2023", factor_id=other_factor.factor_id,
                    factor_year=2023),
            replace(base_binding, binding_id="binding-natural-gas-lhv-historical-2020",
                    asset_id="asset-natural-gas-lhv-historical-2020", factor_id=historical_factor.factor_id,
                    factor_year=2020),
        )

    def list_standards(self):
        return self._standards

    def list_sources(self):
        return self._sources

    def list_subjects(self):
        return self._subjects

    def list_parameters(self):
        return self._parameters

    def list_factors(self):
        return self._factors

    def list_source_tables(self):
        return self._repository.list_source_tables()

    def list_reference_data_assets(self):
        return self._assets

    def list_reference_data_bindings(self):
        return self._bindings

    def list_conversion_rules(self):
        return self._repository.list_conversion_rules()


class G04CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])
        cls.temp_directory = tempfile.TemporaryDirectory()
        cls.catalog_path = Path(cls.temp_directory.name) / "catalog.sqlite"
        build_catalog_database(DEFAULT_SOURCE_PATH, cls.catalog_path)
        cls.repository = SQLiteCatalogRepository(cls.catalog_path)
        cls.service = CatalogQueryService(cls.repository, as_of=date(2026, 9, 12))
        cls.missing_url_path = Path(cls.temp_directory.name) / "catalog-missing-source-url.sqlite"
        build_catalog_database(DEFAULT_SOURCE_PATH, cls.missing_url_path)
        with closing(sqlite3.connect(cls.missing_url_path)) as connection:
            connection.execute("UPDATE source_documents SET official_url=NULL")
            connection.commit()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temp_directory.cleanup()

    def setUp(self) -> None:
        self.window = create_main_window(
            AppConfig(catalog_database=self.catalog_path),
            catalog_service=self.service,
            record_repository=InMemoryRecordRepository(),
        )
        self.window.show()
        self.application.processEvents()
        shell = self.window.centralWidget()
        self.assertIsInstance(shell, AppShell)
        assert isinstance(shell, AppShell)
        self.shell = shell

    def tearDown(self) -> None:
        self.window.close()
        self.window.deleteLater()
        self.application.processEvents()

    def test_standard_search_status_year_and_date_derived_status(self) -> None:
        self.assertEqual(len(self.service.search_standards()), 53)
        result = self.service.search_standards("32151.34")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0][0].standard_id, "gbt_32151_34_2024")
        self.assertIs(result[0][1], CatalogStatus.CURRENT)

        for standard in self.repository.list_standards():
            self.assertTrue(standard.notes.startswith("适用于"), standard.standard_number)
            for query in (
                standard.standard_number.replace("GB/T", "GB_T").replace("—", "-"),
                standard.standard_number.replace("GB/T ", "GBT+").replace("—", "-"),
                standard.standard_number.replace("GB/T", "ＧＢ／Ｔ").replace("—", "－"),
                "02." + standard.standard_number.replace("GB/T", "GB_T") + " " + standard.standard_name + ".pdf",
            ):
                with self.subTest(query=query):
                    self.assertEqual([s.standard_id for s, _, _ in self.service.search_standards(query)],
                                     [standard.standard_id])

        self.assertEqual([item[0].standard_id for item in self.service.search_standards("碳素")],
                         ["gbt_32151_34_2024"])

        upcoming = self.service.search_standards(status=CatalogStatus.UPCOMING)
        self.assertEqual(
            [item[0].standard_id for item in upcoming],
            ["gbt_32151_11_2026", "gbt_32151_49_2026", "gbt_32151_5_2026"],
        )
        self.assertEqual(
            [item[0].standard_id for item in self.service.search_standards(publication_year=2023)],
            [
                "gbt_32151_10_2023",
                "gbt_32151_13_2023",
                "gbt_32151_14_2023",
                "gbt_32151_15_2023",
                "gbt_32151_16_2023",
                "gbt_32151_17_2023",
                "gbt_32151_7_2023",
                "gbt_32151_8_2023",
                "gbt_32151_9_2023",
            ],
        )

        before_implementation = CatalogQueryService(
            self.repository,
            as_of=date(2026, 1, 1),
        ).search_standards("32150")
        self.assertEqual(len(before_implementation), 1)
        self.assertIs(before_implementation[0][1], CatalogStatus.UPCOMING)

    def test_industry_filter_does_not_infer_from_standard_titles(self) -> None:
        self.assertEqual(self.service.industry_options(), ("全部",))
        self.assertEqual(self.service.search_standards(industry="钢铁"), ())
        self.assertEqual([row[0].standard_id for row in self.service.search_standards("有色")], ["gbt_32151_14_2023"])
        self.assertTrue(
            all(industry == "—" for _, _, industry in self.service.search_standards())
        )

    def test_standard_detail_has_source_relationships_and_only_current_implemented_entry_can_start(self) -> None:
        detail = self.service.get_standard_detail("gbt_32151_34_2024")
        self.assertIsNotNone(detail)
        assert detail is not None
        self.assertEqual(detail.standard.standard_number, "GB/T 32151.34—2024")
        self.assertEqual(detail.standard.notes, "适用于炭素材料生产企业温室气体排放量的核算。")
        self.assertEqual(detail.standard.calculation_status, "IMPLEMENTED")
        self.assertEqual(detail.source.document_no, "GB/T 32151.34—2024")
        self.assertEqual(detail.base_standards[0].standard_id, "gbt_32150_2025")
        self.assertEqual(len(detail.parameters), 95)
        self.assertEqual(len(detail.factors), 95)
        self.assertTrue({
            "natural_gas_lhv",
            "natural_gas_carbon_content",
            "natural_gas_oxidation_rate",
            "electricity_emission_factor_nonfossil",
            "car-par-c2-caco3",
            "car-par-k1",
        }.issubset({parameter.parameter_id for parameter in detail.parameters}))

        upcoming_detail = self.service.get_standard_detail("gbt_32151_5_2026")
        self.assertIsNotNone(upcoming_detail)
        assert upcoming_detail is not None
        self.assertIs(upcoming_detail.status, CatalogStatus.UPCOMING)
        on_effective_date = CatalogQueryService(self.repository, as_of=date(2026, 10, 1))
        steel = on_effective_date.get_standard_detail("gbt_32151_5_2026")
        self.assertIs(steel.status, CatalogStatus.CURRENT)
        self.assertEqual(steel.standard.calculation_status, "IMPLEMENTED")

    def test_parameter_factor_search_supports_subject_source_and_source_trace(self) -> None:
        natural_gas = self.service.search_parameter_factors("天然气")
        self.assertEqual(
            {item.factor.factor_id for item in natural_gas if item.factor is not None},
            {
                "natural_gas_lhv_gbt32151_34_c1",
                "natural_gas_carbon_content_gbt32151_34_c1",
                "natural_gas_oxidation_rate_gbt32151_34_c1",
                "liquefied_natural_gas_lhv_gbt32151_34_c1",
                "liquefied_natural_gas_carbon_content_gbt32151_34_c1",
                "liquefied_natural_gas_oxidation_rate_gbt32151_34_c1",
            },
        )

        by_source = self.service.search_parameter_factors(
            "GB/T 32151.34",
            view_mode=ParameterViewMode.BY_SOURCE,
        )
        self.assertEqual(len(by_source), 99)
        self.assertTrue(all(item.source is not None for item in by_source))
        source_specific = self.service.search_parameter_factors(
            view_mode=ParameterViewMode.BY_SOURCE,
            source_id="SRC-32151-34-2024",
        )
        self.assertEqual(len(source_specific), 96)
        self.assertTrue(
            all(item.source is not None and item.source.source_id == "SRC-32151-34-2024" for item in source_specific)
        )
        notice = self.service.search_parameter_factors("公告2025年第47号")
        self.assertEqual(
            {item.factor.factor_id for item in notice if item.factor is not None},
            {"electricity_national_average_2023"}
            | {f"electricity_regional_average_2023_{index:02d}" for index in range(1, 8)}
            | {f"electricity_provincial_average_2023_{index:02d}" for index in range(1, 31)}
            | {"electricity_national_average_excluding_market_nonfossil_2023_01",
               "electricity_national_fossil_2023_01"},
        )

        electricity = self.service.get_factor_detail("electricity_national_average_2023")
        self.assertIsNotNone(electricity)
        assert electricity is not None
        self.assertIsNotNone(electricity.source)
        assert electricity.source is not None
        self.assertEqual(electricity.source.publisher, "生态环境部、国家统计局")
        self.assertTrue(electricity.factor.source_location)
        self.assertIn("gbt_32151_34_2024", electricity.factor.applicable_standard_ids)
        nonfossil = self.service.get_factor_detail("electricity_nonfossil_zero_gbt32151_34_2024")
        self.assertIsNotNone(nonfossil)
        assert nonfossil is not None
        self.assertEqual(nonfossil.factor.parameter_id, "electricity_emission_factor_nonfossil")
        self.assertEqual(nonfossil.factor.value, Decimal("0"))
        self.assertIn("PDF第30页；印刷页22", nonfossil.factor.source_location)

    def test_parameter_filters_and_labels_use_domain_enums(self) -> None:
        result = self.service.search_parameter_factors(
            parameter_type=None,
            review_status=ReviewStatus.VERIFIED,
            factor_year=2024,
        )
        self.assertEqual(len(result), 96)
        self.assertTrue(all(item.factor is not None for item in result))
        self.assertEqual(self.service.review_status_label(ReviewStatus.VERIFIED), "已核对")

    def test_standard_page_searches_and_routes_only_the_opened_standard(self) -> None:
        page = self.shell.pages[AppRoute.STANDARDS]
        table = page.findChild(QTableWidget, "standardLibraryTable")
        search = page.findChild(type(page.search_input), "standardSearch")
        self.assertIsNotNone(table)
        self.assertIsNotNone(search)
        assert table is not None
        assert search is not None
        self.assertEqual(table.rowCount(), 53)
        self.assertEqual(
            [table.horizontalHeaderItem(column).text() for column in range(table.columnCount())],
            ["标准编号", "标准名称", "标准状态", "实施日期", "软件支持"],
        )
        self.assertIsNone(page.findChild(type(page.status_filter), "standardIndustryFilter"))
        self.assertIsNone(page.findChild(type(page.status_filter), "standardYearFilter"))

        search.setText("32151.34")
        self.application.processEvents()
        self.assertEqual(table.rowCount(), 1)
        self.assertIsNone(page.selected_standard_id)
        self.assertIs(page.view_stack.currentWidget(), page.list_view)

        table.setCurrentCell(0, 0)
        table.setFocus()
        QTest.keyClick(table, Qt.Key.Key_Return)
        for _ in range(4):
            self.application.processEvents()
        self.assertEqual(page.selected_standard_id, "gbt_32151_34_2024")
        self.assertIs(page.view_stack.currentWidget(), page.detail_host)
        detail_number = page.findChild(QLabel, "standardDetailNumber")
        source_button = page.findChild(QPushButton, "viewOfficialSourceButton")
        self.assertIsNotNone(detail_number)
        self.assertIsNotNone(source_button)
        assert detail_number is not None
        assert source_button is not None
        self.assertEqual(detail_number.text(), "GB/T 32151.34—2024")
        self.assertIn("E32D6CB8AF14D795CC640F8BBC85538D", source_button.property("officialSourceUrl"))
        accounting_button = _standard_action_button(page, "gbt_32151_34_2024")
        self.assertTrue(source_button.isEnabled())
        self.assertTrue(accounting_button.isEnabled())
        accounting_button.click()
        self.application.processEvents()
        self.assertEqual(self.shell.current_route, AppRoute.NEW_ACCOUNTING)
        self.assertEqual(self.shell.selected_standard_id, "gbt_32151_34_2024")

        self.shell.navigate(AppRoute.STANDARDS)
        page.findChild(QPushButton, "backToStandardListButton").click()
        self.application.processEvents()
        page.search_input.clear()
        page.status_filter.setCurrentIndex(page.status_filter.findData(CatalogStatus.UPCOMING))
        self.application.processEvents()
        self.assertEqual(table.rowCount(), 3)
        self.assertEqual(table.item(2, 4).text(), "已实现，待验收")
        table.setCurrentCell(2, 1)
        table.setFocus()
        QTest.keyClick(table, Qt.Key.Key_Return)
        for _ in range(4):
            self.application.processEvents()
        accounting_button = _standard_action_button(page, "gbt_32151_5_2026")
        self.assertFalse(accounting_button.isEnabled())
        self.assertEqual(accounting_button.text(), "当前状态下不可新建核算")

        page.findChild(QPushButton, "backToStandardListButton").click()
        page.status_filter.setCurrentIndex(0)
        page.search_input.setText("不存在的标准")
        self.application.processEvents()
        self.assertEqual(table.rowCount(), 0)
        self.assertIsNone(page.selected_standard_id)
        self.assertEqual(page.result_summary.text(), "没有找到匹配的标准。")

    def test_unsupported_standard_cannot_enter_carbon_material_accounting_page(self) -> None:
        shell = self.shell
        shell.navigate(AppRoute.STANDARDS)
        self.assertIsNone(shell.selected_standard_id)

        shell._request_standard_accounting("gbt_32151_1_2099")
        self.application.processEvents()
        self.assertEqual(shell.current_route, AppRoute.STANDARDS)
        self.assertIsNone(shell.selected_standard_id)

        shell._request_standard_accounting(STANDARD_ID)
        self.application.processEvents()
        self.assertEqual(shell.current_route, AppRoute.NEW_ACCOUNTING)
        self.assertEqual(shell.selected_standard_id, STANDARD_ID)
    def test_standard_detail_has_only_compact_verified_sections(self) -> None:
        self.shell.navigate(AppRoute.STANDARDS)
        self.application.processEvents()
        page = self.shell.pages[AppRoute.STANDARDS]
        page.search_input.setText("32151.34")
        self.application.processEvents()
        table = page.standard_table
        item_rect = table.visualItemRect(table.item(0, 1))
        QTest.mouseClick(
            table.viewport(),
            Qt.MouseButton.LeftButton,
            pos=item_rect.center(),
        )
        for _ in range(4):
            self.application.processEvents()

        self.assertEqual(page.selected_standard_id, "gbt_32151_34_2024")
        card_titles = [
            label.text()
            for label in page.detail_host.findChildren(QLabel, "cardTitle")
            if label.isVisible()
        ]
        self.assertEqual(card_titles, ["基本信息", "适用范围", "标准要求"])
        detail_text = "\n".join(
            label.text()
            for label in page.detail_host.findChildren(QLabel)
            if label.isVisible()
        )
        self.assertIn("适用于炭素材料生产企业温室气体排放量的核算。", detail_text)
        self.assertIn("使用已实现的行业核算流程", detail_text)
        for forbidden in (
            "发布单位",
            "标准关系",
            "规范性引用文件",
            "参数与因子",
            "软件支持范围",
            "来源编号",
            "来源定位",
            "natural_gas_lhv",
            "参数/因子",
        ):
            self.assertNotIn(forbidden, card_titles)
            self.assertNotIn(forbidden, detail_text)

        back_button = page.findChild(QPushButton, "backToStandardListButton")
        self.assertIsNotNone(back_button)
        assert back_button is not None
        back_button.click()
        for _ in range(4):
            self.application.processEvents()
        self.assertIs(page.view_stack.currentWidget(), page.list_view)
    def test_deep_catalog_scroll_covers_continuous_route_path(self) -> None:
        shell = self.shell
        self.window.resize(1180, 720)
        scrollbar = shell.main_scroll_area.verticalScrollBar()

        def assert_route_at_top(route: AppRoute) -> None:
            for _ in range(4):
                self.application.processEvents()
            self.assertEqual(shell.current_route, route)
            self.assertIs(shell.page_stack.currentWidget(), shell.pages[route])
            self.assertEqual(scrollbar.value(), scrollbar.minimum())
            title = shell.pages[route].findChild(QLabel, "pageTitle")
            self.assertIsNotNone(title)
            assert title is not None
            title_rect = title.rect()
            title_rect.moveTopLeft(title.mapTo(shell.main_scroll_area.viewport(), QPoint(0, 0)))
            self.assertTrue(shell.main_scroll_area.viewport().rect().intersects(title_rect))

        # Scenario C: 首页 → 标准库 → 标准详情 → 参数库 → 新建核算 → 首页.
        shell.navigate(AppRoute.HOME)
        assert_route_at_top(AppRoute.HOME)
        # A compact V4 home may scroll; verify the scrollbar can reach and return from its end.
        compact_home_maximum = scrollbar.maximum()
        if compact_home_maximum:
            scrollbar.setValue(compact_home_maximum)
            self.application.processEvents()
            self.assertEqual(scrollbar.value(), compact_home_maximum)
            scrollbar.setValue(scrollbar.minimum())
            self.application.processEvents()

        shell.navigate(AppRoute.STANDARDS)
        assert_route_at_top(AppRoute.STANDARDS)
        standards_page = shell.pages[AppRoute.STANDARDS]
        standards_page.search_input.setText("32151.34")
        standards_page.view_stack.setMinimumHeight(1000)
        shell.update_content_geometry()
        for _ in range(4):
            self.application.processEvents()
        standards_page.standard_table.setCurrentCell(0, 0)
        standards_page.standard_table.setFocus()
        QTest.keyClick(standards_page.standard_table, Qt.Key.Key_Return)
        for _ in range(4):
            self.application.processEvents()
        self.assertIs(shell.page_stack.currentWidget(), standards_page)
        self.assertIs(standards_page.view_stack.currentWidget(), standards_page.detail_host)
        self.assertGreater(scrollbar.maximum(), 0)
        standards_height = shell.page_stack.sizeHint().height()
        scrollbar.setValue(scrollbar.maximum())
        self.application.processEvents()
        self.assertEqual(scrollbar.value(), scrollbar.maximum())

        # The parameter library remains a separate route with its existing scroll reset.
        shell.navigate(AppRoute.FACTORS)
        assert_route_at_top(AppRoute.FACTORS)

        shell.navigate(AppRoute.NEW_ACCOUNTING)
        assert_route_at_top(AppRoute.NEW_ACCOUNTING)

        self.window.resize(1180, 720)
        shell.navigate(AppRoute.HOME)
        assert_route_at_top(AppRoute.HOME)
        compact_home_maximum = scrollbar.maximum()
        if compact_home_maximum:
            scrollbar.setValue(compact_home_maximum)
            self.application.processEvents()
            self.assertEqual(scrollbar.value(), compact_home_maximum)
            scrollbar.setValue(scrollbar.minimum())
            self.application.processEvents()
        self.assertGreater(standards_height, 0)
    def test_parameter_factor_page_browses_sources_and_aggregates_shared_assets(self) -> None:
        self.shell.navigate(AppRoute.FACTORS)
        self.application.processEvents()
        page = self.shell.pages[AppRoute.FACTORS]
        self.assertEqual(page.view_mode_filter.itemText(0), "按标准/文件查看")
        self.assertEqual(page.view_mode_filter.itemText(1), "全库搜索")
        self.assertEqual(page.search_mode_button.text(), "全库搜索")
        self.assertEqual(page.browse_mode_button.text(), "按来源浏览")
        browse_notice = page.findChild(QLabel, "sourceBrowseNotice")
        self.assertIsNone(browse_notice)
        from packages.ui.business_page_style import InfoTip
        library_help = next(tip for tip in page.findChildren(InfoTip) if tip.accessibleName() == "参数与因子库说明")
        self.assertFalse(library_help.popup.isVisible())
        self.assertTrue(any("同一份只读登记数据" in label.text() for label in library_help.popup.findChildren(QLabel)))
        self.assertEqual(page.source_filter.currentData(), "SRC-32151-34-2024")
        self.assertEqual(page.factor_table.rowCount(), 26)
        self.assertEqual(page.factor_table.columnCount(), 5)
        self.assertIn("天然气", [page.factor_table.item(row, 0).text() for row in range(page.factor_table.rowCount())])
        self.assertEqual(
            [page.search_result_table.horizontalHeaderItem(i).text() for i in range(4)],
            ["参数名称", "数值", "单位", "类别"],
        )

        page.view_mode_filter.setCurrentIndex(1)
        self.assertTrue(page.search_mode_button.isChecked())
        page.search_input.setText("0.11")
        page.search_category_filter.setCurrentIndex(
            page.search_category_filter.findData("factor")
        )
        self.application.processEvents()
        self.assertTrue(all(
            page.search_result_table.item(row, 3).text() in {"排放因子", "历史缺省", "国家库条目"}
            for row in range(page.search_result_table.rowCount())
        ))
        heat_row = next(
            row for row in range(page.search_result_table.rowCount())
            if page.search_result_table.item(row, 3).text() == "历史缺省"
            and "外购热力" in page.search_result_table.item(row, 0).text()
        )
        page.search_result_table.selectRow(heat_row)
        self.application.processEvents()
        self.assertEqual(page.search_result_table.item(heat_row, 1).text(), "0.11")
        self.assertEqual(page.search_result_table.item(heat_row, 2).text(), "tCO₂/GJ")
        detail_text = "\n".join(label.text() for label in page.factor_detail_host.findChildren(QLabel))
        self.assertIn("GB/T 32150—2025", detail_text)
        self.assertIn("GB/T 32151.34—2024", detail_text)
        self.assertIn("7.5.6", detail_text)
        self.assertIn("附录C", detail_text)
        self.assertIn("C.3", detail_text)
        visible_text = "\n".join(label.text() for label in page.findChildren(QLabel))
        self.assertNotIn("asset-heat_default", visible_text)
        self.assertNotIn("heat_default_gbt", visible_text)

        page.search_category_filter.setCurrentIndex(0)
        page.search_source_list.setCurrentRow(1)
        self.application.processEvents()
        self.assertEqual(
            page.search_source_filter.currentData(),
            page.search_source_list.item(1).data(Qt.ItemDataRole.UserRole),
        )
        page.search_source_list.setCurrentRow(0)

        page.search_input.setText("饱和蒸汽")
        self.application.processEvents()
        self.assertTrue(any(
            page.search_result_table.item(row, 3).text() == "标准表"
            and "C.4" in page.search_result_table.item(row, 0).text()
            for row in range(page.search_result_table.rowCount())
        ))
        self.assertTrue(any(
            page.search_result_table.item(row, 3).text() == "来源文件"
            for row in range(page.search_result_table.rowCount())
        ))

        page.search_input.setText("GB/T 32151.34")
        self.application.processEvents()
        self.assertTrue(any(
            page.search_result_table.item(row, 3).text() == "标准"
            for row in range(page.search_result_table.rowCount())
        ))
        standard_row = next(
            row for row in range(page.search_result_table.rowCount())
            if page.search_result_table.item(row, 3).text() == "标准"
        )
        page.search_result_table.selectRow(standard_row)
        self.application.processEvents()
        detail_text = "\n".join(label.text() for label in page.factor_detail_host.findChildren(QLabel))
        self.assertIn("GB/T 32151.34—2024", detail_text)
        self.assertIn("实施日期", detail_text)
        self.assertNotIn("狀態", detail_text)
        self.assertTrue(page.findChild(QPushButton, "openOfficialReferenceButton"))

    def test_registered_source_tables_keep_dynamic_layout_and_calculator_providers(self) -> None:
        tables = self.service.list_source_tables("SRC-32151-34-2024")
        self.assertEqual({item.display_number for item in tables if item.display_number.startswith("C.")},
                         {"C.1", "C.2", "C.3", "C.4", "C.5"})
        c1 = next(item for item in tables if item.display_number == "C.1")
        c1_headers, c1_rows, _ = self.service.get_source_table_view(c1.source_table_id)
        self.assertEqual(len(c1_headers), 5)
        self.assertEqual(len(c1_rows), 26)
        self.assertEqual(c1_headers, ("燃料", "计量单位", "低位发热量", "单位热值含碳量", "碳氧化率"))
        c2 = next(item for item in tables if item.display_number == "C.2")
        self.assertEqual(len(self.service.get_source_table_view(c2.source_table_id)[1]), 11)

        for table in tables:
            if table.display_number in {"C.4", "C.5"}:
                headers, rows, note = self.service.get_source_table_view(table.source_table_id)
                self.assertGreater(len(rows), 0)
                self.assertGreaterEqual(len(headers), 2)
                self.assertIn("版本化计算器", note)
                if table.display_number == "C.4":
                    self.assertIn("1.70", note)
                    self.assertIn("1.80", note)

        page = self.shell.pages[AppRoute.FACTORS]
        self.assertGreater(page.table_filter.count(), 0)
        page.table_filter.setCurrentIndex(page.table_filter.findData(c2.source_table_id))
        self.application.processEvents()
        self.assertEqual(page.factor_table.rowCount(), 11)
        self.assertIn("C.2", page.browse_table_title.text())

    def test_multi_version_values_have_explicit_categories_in_service_and_page(self) -> None:
        service = CatalogQueryService(
            _MultiVersionRepository(self.repository),
            as_of=date(2026, 9, 12),
        )
        results = service.search_parameter_factors("天然气低位发热量")
        self.assertEqual(len(results), 4)
        categories = {
            result.factor.factor_id: service.value_category(result.factor)
            for result in results
            if result.factor is not None
        }
        self.assertEqual(
            categories,
            {
                "natural_gas_lhv_gbt32151_34_c1": CatalogValueCategory.RECOMMENDED,
                "natural_gas_lhv_other_2023": CatalogValueCategory.OTHER_APPLICABLE,
                "natural_gas_lhv_historical_2020": CatalogValueCategory.HISTORICAL,
                "liquefied_natural_gas_lhv_gbt32151_34_c1": CatalogValueCategory.RECOMMENDED,
            },
        )
        page = ParameterFactorLibraryPage(service, lambda _route: None)
        page.show()
        self.application.processEvents()
        try:
            page.view_mode_filter.setCurrentIndex(1)
            page.search_input.setText("天然气低位发热量")
            self.application.processEvents()
            self.assertEqual(page.search_result_table.rowCount(), 4)
            visible_text = "\n".join(label.text() for label in page.findChildren(QLabel))
            self.assertNotIn("natural_gas", visible_text)
            self.assertNotIn("natural_gas_lhv_gbt32151_34_c1", visible_text)
            detail_heading = page.factor_detail_layout.itemAt(0).widget()
            self.assertIsInstance(detail_heading, QLabel)
            assert isinstance(detail_heading, QLabel)
            self.assertIn("天然气低位发热量", detail_heading.text())
        finally:
            page.close()
            page.deleteLater()
            self.application.processEvents()

    def test_reference_search_deduplicates_shared_assets_and_finds_steam_tables(self) -> None:
        heat = [item for item in self.service.search_reference_library("0.11")
                if item.result_type == "asset" and item.asset is not None
                and item.asset.parameter_id == "heat_emission_factor_default"]
        self.assertEqual(len(heat), 1)
        self.assertEqual(heat[0].asset.asset_id, "asset-heat_default_2025")
        self.assertEqual(len(heat[0].bindings), 2)
        locators = {binding.source_location for binding in heat[0].bindings}
        self.assertEqual(len(locators), 2)

        steam_tables = [item for item in self.service.search_reference_library("蒸汽")
                        if item.result_type == "table" and item.table is not None]
        self.assertEqual({item.table.display_number for item in steam_tables}, {"C.4", "C.5"})

        conversion_tables = [item for item in self.service.search_reference_library("kWh")
                             if item.result_type == "table" and item.table is not None]
        self.assertTrue(any(item.table.source_table_id == "tab-qz-unit-policy" for item in conversion_tables))

        source_results = [item for item in self.service.search_reference_library("QZ-UNIT-POLICY")
                          if item.result_type == "source" and item.source is not None]
        self.assertTrue(any(item.source.document_no == "QZ-UNIT-POLICY" for item in source_results))
        standard_results = [item for item in self.service.search_reference_library("GB/T 32151.34")
                            if item.result_type == "standard" and item.standard is not None]
        self.assertTrue(any(item.standard.standard_id == "gbt_32151_34_2024" for item in standard_results))

    def test_catalog_source_locators_are_short_on_screen_and_full_in_tooltips(self) -> None:
        page = self.shell.pages[AppRoute.FACTORS]
        table = next(item for item in self.service.list_source_tables() if item.display_number == "C.4")
        page.table_filter.setCurrentIndex(page.table_filter.findData(table.source_table_id))
        raw_locator = "GB/T 32151.34—2024 附录C.4；PDF第27～28页；印刷页19～20"
        full_note = f"来源：标准原文 {raw_locator}。原表结构。"
        with patch.object(
            page._service,
            "get_source_table_view",
            return_value=(("依据定位",), ((raw_locator,),), full_note),
        ):
            page._show_source_table()
        locator_item = page.factor_table.item(0, 0)
        self.assertIsNotNone(locator_item)
        assert locator_item is not None
        self.assertEqual(locator_item.text(), "GB/T32151.34—2024 附录C.4")
        self.assertEqual(locator_item.toolTip(), raw_locator)
        self.assertNotIn("PDF", page.browse_table_note.text())
        self.assertNotIn("印刷页", page.browse_table_note.text())
        self.assertEqual(page.browse_table_note.toolTip(), full_note)

        table_result = next(
            item for item in self.service.search_reference_library("蒸汽")
            if item.result_type == "table" and item.table is not None
            and item.table.source_table_id == table.source_table_id
        )
        page._render_search_detail(table_result)
        locator_label = next(
            label for label in page.factor_detail_host.findChildren(QLabel, "detailFieldLabel")
            if label.text() == "依据定位"
        )
        locator_value = locator_label.parentWidget().findChild(QLabel, "detailFieldValue")
        self.assertIsNotNone(locator_value)
        assert locator_value is not None
        self.assertNotIn("PDF", locator_value.text())
        self.assertNotIn("印刷页", locator_value.text())
        self.assertEqual(locator_value.toolTip(), table.source_location)

        asset_result = next(
            item for item in self.service.search_reference_library("0.11")
            if item.result_type == "asset" and item.asset is not None
            and item.asset.parameter_id == "heat_emission_factor_default"
        )
        page._refresh_search()
        binding = asset_result.bindings[0]
        frozen_binding_locator = (
            "GB/T 32151.34—2024 第5.2.6.1条；PDF第30页；印刷页22"
        )
        detailed_asset = replace(
            asset_result,
            bindings=(
                replace(binding, source_location=frozen_binding_locator),
                *asset_result.bindings[1:],
            ),
        )
        page._render_search_detail(detailed_asset)
        trace_toggle = page.findChild(QToolButton, "parameterDetailTraceToggle")
        self.assertIsNotNone(trace_toggle)
        assert trace_toggle is not None
        trace_toggle.click()
        binding_label = next(
            label for label in page.factor_detail_host.findChildren(QLabel, "detailFieldLabel")
            if label.text() == "来源定位"
        )
        binding_value = binding_label.parentWidget().findChild(QLabel, "detailFieldValue")
        self.assertIsNotNone(binding_value)
        assert binding_value is not None
        self.assertIn("第5.2.6.1条", binding_value.text())
        self.assertNotIn("PDF", binding_value.text())
        self.assertNotIn("印刷页", binding_value.text())
        self.assertEqual(binding_value.toolTip(), frozen_binding_locator)

        source = next(
            item for item in self.service.list_sources()
            if item.notes and "PDF第27" in item.notes
        )
        source_result = next(
            item for item in self.service.search_reference_library(source.document_no)
            if item.result_type == "source" and item.source is not None
            and item.source.source_id == source.source_id
        )
        page._render_search_detail(source_result)
        note_labels = [
            label for label in page.factor_detail_host.findChildren(QLabel, "detailFieldLabel")
            if label.text() == "说明"
        ]
        self.assertTrue(note_labels)
        note_label = note_labels[-1]
        note_value = note_label.parentWidget().findChild(QLabel, "detailFieldValue")
        self.assertIsNotNone(note_value)
        assert note_value is not None
        self.assertNotIn("PDF第27", note_value.text())
        self.assertNotIn("印刷页", note_value.text())
        self.assertEqual(note_value.toolTip(), source.notes)

    def test_missing_catalog_degrades_to_safe_empty_pages(self) -> None:
        missing = Path(self.temp_directory.name) / "not-installed.sqlite"
        window = create_main_window(AppConfig(catalog_database=missing), record_repository=InMemoryRecordRepository())
        window.show()
        self.application.processEvents()
        try:
            shell = window.centralWidget()
            self.assertIsInstance(shell, AppShell)
            assert isinstance(shell, AppShell)
            standard_page = shell.pages[AppRoute.STANDARDS]
            factor_page = shell.pages[AppRoute.FACTORS]
            self.assertEqual(standard_page.findChild(QTableWidget, "standardLibraryTable").rowCount(), 0)
            shell.navigate(AppRoute.FACTORS)
            self.application.processEvents()
            self.assertEqual(factor_page.findChild(QTableWidget, "catalogTable").rowCount(), 0)
        finally:
            window.close()
            window.deleteLater()
            self.application.processEvents()

    def test_missing_optional_source_url_disables_external_link_safely(self) -> None:
        service = CatalogQueryService(
            SQLiteCatalogRepository(self.missing_url_path),
            as_of=date(2026, 9, 12),
        )
        window = create_main_window(
            AppConfig(catalog_database=self.missing_url_path),
            catalog_service=service,
            record_repository=InMemoryRecordRepository(),
        )
        window.show()
        self.application.processEvents()
        try:
            shell = window.centralWidget()
            self.assertIsInstance(shell, AppShell)
            assert isinstance(shell, AppShell)
            shell.navigate(AppRoute.FACTORS)
            self.application.processEvents()
            page = shell.pages[AppRoute.FACTORS]
            page.view_mode_filter.setCurrentIndex(1)
            page.search_input.setText("0.11")
            self.application.processEvents()
            heat_row = next(
                row for row in range(page.search_result_table.rowCount())
                if page.search_result_table.item(row, 3).text() == "历史缺省"
                and "外购热力" in page.search_result_table.item(row, 0).text()
            )
            page.search_result_table.selectRow(heat_row)
            self.application.processEvents()
            buttons = page.findChildren(QPushButton, "viewFactorSourceButton")
            self.assertTrue(buttons)
            self.assertTrue(all(not button.isEnabled() for button in buttons))
        finally:
            window.close()
            window.deleteLater()
            self.application.processEvents()


if __name__ == "__main__":
    unittest.main()
