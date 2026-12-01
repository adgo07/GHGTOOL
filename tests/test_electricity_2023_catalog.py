from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel

from packages.application.catalog_queries import CatalogQueryService
from packages.application.factor_library import FactorLibraryQuery
from packages.application.carbon_accounting import create_g06_parameter_resolver
from packages.core.models import AccountingPeriod, ElectricityAcquisitionMode, ElectricityAttribute, PeriodType
from packages.persistence import SQLiteCatalogRepository, build_catalog_database
from packages.reference_data import load_validated_catalog
from packages.ui.catalog_pages import ParameterFactorLibraryPage
from tests.test_g05_multi_electricity import _detail, SNAPSHOT_AT

SOURCE = 'SRC-ELEC-2023-47'
# Official attachment tables 1-5, checked independently against the supplied workbook.
EXPECTED = (
    (('全国', '0.5306'),),
    tuple(zip(('华北','东北','华东','华中','西北','南方','西南'),
              ('0.6361','0.5122','0.5500','0.5271','0.5543','0.4042','0.2472'))),
    tuple(zip(('北京','天津','河北','山西','内蒙古','辽宁','吉林','黑龙江','上海','江苏','浙江','安徽','福建','江西','山东','河南','湖北','湖南','广东','广西','海南','重庆','四川','贵州','云南','陕西','甘肃','青海','宁夏','新疆'),
              ('0.5554','0.6796','0.6516','0.6634','0.6479','0.4878','0.4671','0.5229','0.5737','0.5827','0.4974','0.6553','0.4211','0.5836','0.6191','0.5897','0.4044','0.4976','0.4419','0.4476','0.3648','0.5581','0.1564','0.5683','0.1333','0.6335','0.4471','0.1796','0.6187','0.6021'))),
    (('全国', '0.6096'),),
    (('全国', '0.8273'),),
)


class Electricity2023CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.temp = tempfile.TemporaryDirectory()
        cls.path = build_catalog_database(output_path=Path(cls.temp.name) / 'catalog.sqlite')
        cls.repo = SQLiteCatalogRepository(cls.path)
        cls.service = CatalogQueryService(cls.repo)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_all_forty_official_values_and_regions_are_exact(self):
        catalog = load_validated_catalog()
        factors = {f['factor_id']: f for f in catalog['factors'] if f['source_id'] == SOURCE}
        self.assertEqual(len(factors), 40)
        for number, expected in enumerate(EXPECTED, 1):
            bindings = [b for b in catalog['reference_data_bindings']
                        if b['source_table_id'] == f'tab-elec-2025-47-{number}']
            actual = {b['region']: factors[b['factor_id']]['source_value'] for b in bindings}
            self.assertEqual(len(bindings), len(expected))
            self.assertEqual(actual, dict(expected))
            for binding in bindings:
                factor = factors[binding['factor_id']]
                self.assertEqual(factor['factor_year'], 2023)
                self.assertEqual(factor['source_unit'], 'kgCO₂/kWh')
                self.assertEqual(factor['unit'], 'tCO₂/MWh')
                self.assertEqual(factor['value'], factor['source_value'])
                self.assertEqual(factor['normalized_value'], factor['source_value'])
                self.assertIn(binding['region'], binding['source_location'])

    def test_source_tables_keep_five_categories_and_official_rows(self):
        tables = self.service.list_source_tables(SOURCE)
        self.assertEqual([table.source_table_id for table in tables],
                         [f'tab-elec-2025-47-{number}' for number in range(1, 6)])
        assets = {asset.asset_id: asset for asset in self.service.list_reference_data_assets()}
        bindings = self.service.list_reference_data_bindings()
        for table, expected in zip(tables, EXPECTED):
            self.assertIn('地区', tuple(column.label for column in table.columns))
            pairs = [(binding.region, format(assets[binding.asset_id].source_value, 'f'))
                     for binding in bindings if binding.source_table_id == table.source_table_id]
            self.assertCountEqual(pairs, expected)
        self.assertIn('不包括市场化交易', tables[3].title)
        self.assertIn('化石能源', tables[4].title)

    def test_national_directory_region_search_distinguishes_the_five_categories(self):
        query = FactorLibraryQuery(self.service)
        filters = {'release_year': 2026, 'source_category': '净购入电力与热力'}
        for region, expected in (('北京', '0.5554'), ('华北', '0.6361'), ('宁夏', '0.6187')):
            with self.subTest(region=region):
                row, = query.national_entries(region, **filters)
                self.assertIn(region, row.name)
                self.assertEqual(row.entry.value_text, expected)
                self.assertEqual(row.entry.factor_year, 2023)
        nationwide = query.national_entries('全国', **filters)
        self.assertCountEqual(
            [row.entry.value_text for row in nationwide], ['0.5306', '0.6096', '0.8273'],
        )
        self.assertEqual(len({row.name for row in nationwide}), 3)
        self.assertTrue(all(row.entry.factor_year == 2023 for row in nationwide))

    def test_old_national_factor_remains_in_registry_without_being_adopted(self):
        factors = self.service.list_parameter_factors('electricity_emission_factor_national')
        self.assertEqual([f.factor_id for f in factors], ['electricity_national_average_2023'])
        detail = replace(_detail('detail.library-regression', '20',
                                 ElectricityAcquisitionMode.PURCHASED, ElectricityAttribute.ORDINARY),
                         accounting_period=AccountingPeriod(PeriodType.ANNUAL, date(2026,1,1), date(2026,12,31)))
        resolver = create_g06_parameter_resolver(self.repo)
        current = resolver.resolve_electricity_details((detail,), snapshot_at=SNAPSHOT_AT)[0].result
        self.assertFalse(current.blocked)
        self.assertEqual(current.recommended.factor.factor_id, 'ncsc-2026-elec-2023-national-average')
        self.assertEqual(current.recommended.factor.value, Decimal('0.5306'))
        obsolete = replace(detail, selected_factor_id='electricity_national_average_2023')
        explicit = resolver.resolve_electricity_details((obsolete,), snapshot_at=SNAPSHOT_AT)[0].result
        self.assertTrue(explicit.blocked)
        self.assertIsNone(explicit.recommended)
        self.assertEqual(explicit.alternatives, ())

    def test_page_uses_national_directory_to_show_the_published_regional_value(self):
        page = ParameterFactorLibraryPage(self.service, lambda *_args: None)
        try:
            page.national_search.setText("ncsc-2026-elec-2023-province-ningxia")
            self.app.processEvents()
            self.assertEqual(page.result_table.rowCount(), 1)
            page.result_table.selectRow(0)
            page.detail_button.click()
            self.app.processEvents()
            labels = " ".join(label.text() for label in page.detail_host.findChildren(QLabel))
            self.assertIn("宁夏", labels)
            self.assertIn("2023", labels)
        finally:
            page.close()
            page.deleteLater()
            self.app.processEvents()


if __name__ == '__main__':
    unittest.main()
