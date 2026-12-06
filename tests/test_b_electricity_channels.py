"""电力五表跨入口采用值、方向与来源的独立回归。仅使用离屏Qt。"""
from dataclasses import replace
from decimal import Decimal
from io import BytesIO
from datetime import date
from importlib.resources import files
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from openpyxl import load_workbook
from PySide6.QtWidgets import QApplication, QGridLayout, QVBoxLayout, QWidget

from packages.application.carbon_accounting import CarbonAccountingPreviewUseCase, CarbonAccountingUseCase, create_g06_parameter_resolver
from packages.application.catalog_queries import CatalogQueryService
from packages.application.carbon_material_implementation import CarbonMaterialExcel
from packages.application.reporting import build_saved_record_report
from packages.ui.record_experience import electricity_factor_lines
from packages.core.parameter_resolution import UserProvidedParameterValue
from packages.excel.appendix_b import AppendixBImportContext, AppendixBWorkbookImporter
from packages.excel.templates import APPROVED_TEMPLATE_V5_RESOURCE, ExcelTemplateService
from packages.persistence import SQLiteCatalogRepository, SQLiteRecordRepository, build_catalog_database
from packages.standards.carbon_material import CarbonMaterialCalculator, EmissionSourceStatus, SOURCE_EXPORTED_ELECTRICITY, SOURCE_PURCHASED_ELECTRICITY
from packages.ui.carbon_material_page import CarbonMaterialAccountingPage
from packages.ui.carbon_material_excel import CarbonMaterialExcelPresentation
from tests.test_pr46_baseline_integration import NOW, PERIOD
from tests.carbon_national_fixture import POWER_CASES, POWER_SCOPES, patch_carbon_factors


class ElectricityChannelFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.directory = tempfile.TemporaryDirectory()
        cls.root = Path(cls.directory.name)
        cls.repository = SQLiteCatalogRepository(build_catalog_database(output_path=cls.root / "catalog.sqlite"))
        cls.catalog = CatalogQueryService(cls.repository)
        cls.resolver = create_g06_parameter_resolver(cls.repository)
        cls.calculator = CarbonMaterialCalculator(parameter_resolver=cls.resolver)
        cls.preview = CarbonAccountingPreviewUseCase(cls.calculator)
        cls.importer = AppendixBWorkbookImporter(preview_use_case=cls.preview, catalog_service=cls.catalog)

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def page(self):
        page = CarbonMaterialAccountingPage(catalog_service=self.catalog, calculator=self.calculator)
        page.period_year.setValue(2026)
        page.enterprise_name.setText("电力跨入口验证")
        page.boundary_confirmed.setChecked(True)
        for combo in page._source_statuses.values():
            combo.setCurrentIndex(combo.findData(EmissionSourceStatus.NOT_INVOLVED))
        page._toggle_source_group("electricity")
        return page


class PublishedElectricityChannelTests(ElectricityChannelFixture):
    def test_2025_ningxia_power_matches_in_gui_and_two_approved_workbooks(self):
        self.assert_published_channels("省级", "宁夏", "表3", "0.6187", "53455.68")

    def test_2025_national_power_matches_in_gui_and_two_approved_workbooks(self):
        self.assert_published_channels("全国", None, "表1", "0.5306", "45843.84")

    def assert_published_channels(self, level, region, table, expected_factor, expected_total):
        period = replace(PERIOD, start=date(2025, 1, 1), end=date(2025, 12, 31))
        page = self.page()
        self.addCleanup(page.deleteLater)
        page.period_year.setValue(2025)
        row = page._energy_family_rows["electricity"][0]
        row.amount.setText("86400")
        self.assertIsNone(row.geographic_level.currentData())
        with self.assertRaisesRegex(ValueError, "请选择购电地区"):
            page._input(increment=False, render_electricity=True)
        saved = page._energy_row_state(row)
        page._restore_unified_energy_rows([saved])
        row = page._energy_family_rows["electricity"][0]
        self.assertIsNone(row.geographic_level.currentData())
        button = row.ningxia_region if region else row.national_region
        self.assertTrue(button.isEnabled())
        button.click()
        self.assertEqual(row.geographic_level.currentData(), level)
        self.assertEqual(row.region.currentData(), region)
        self.assertEqual(row.factor_selector.currentData().table_number, table)
        gui = page._input(increment=False, render_electricity=True)
        self.assertIn(expected_factor, row.status.text())
        inputs = [gui]
        adapter = CarbonMaterialExcel(self.catalog, self.preview)
        presentation = CarbonMaterialExcelPresentation(adapter)
        parent = QWidget()
        self.addCleanup(parent.deleteLater)
        grid, options, controls = QGridLayout(), QVBoxLayout(), QVBoxLayout()
        presentation.add_controls(parent, grid, options, controls,
                                  period=lambda: period, invalidate=lambda *_: None,
                                  context_changed=lambda *_: None, retry=lambda: None)
        presentation.refresh_choices()
        self.assertEqual([presentation.region.itemData(i) for i in range(3)], [None, "宁夏", "全国"])
        presentation.boundary.setChecked(True)
        def import_context():
            return adapter.context(period=period, enterprise_name="电力跨入口验证", **presentation.context_values())

        for version, template in (
            ("2.9.0", ExcelTemplateService.default().read_bytes()),
            ("2.3.0", files("resources").joinpath(APPROVED_TEMPLATE_V5_RESOURCE).read_bytes()),
        ):
            workbook = load_workbook(BytesIO(template))
            power = workbook["B.8"]
            power["A3"], power["B3"], power["C3"] = "购入", "电网电力", 86400
            path = self.root / f"{region or level}购电-{version}.xlsx"
            workbook.save(path)
            workbook.close()
            presentation.region.setCurrentIndex(0)
            pending, = adapter.import_preview(path, import_context()).units
            self.assertFalse(pending.can_calculate)
            self.assertIn("EXB01_PURCHASE_REGION_REQUIRED", {error.code for error in pending.errors})
            presentation.region.setCurrentIndex(presentation.region.findData(region or "全国"))
            book = adapter.import_preview(path, import_context())
            self.assertEqual(book.provenance.template_version, version)
            unit, = book.units
            self.assertTrue(unit.can_calculate, unit.errors)
            self.assertIsNone(unit.calculation.record)
            self.assertIn(expected_factor, electricity_factor_lines(unit.calculation)[0])
            self.assertIn(f"保存的电力地区：{region or level}", presentation.saved_context(unit.input_value))
            inputs.append(unit.input_value)
        records = SQLiteRecordRepository(self.root / "published-factors.sqlite")
        formal = CarbonAccountingUseCase(self.calculator, records)
        report_values = []
        for value in inputs:
            outcome = formal.calculate(value, calculated_at=NOW)
            self.assertTrue(outcome.successful, outcome.problems)
            self.assertEqual(outcome.record.calculation_result.total_amount, Decimal(expected_total))
            model = build_saved_record_report(records, records.get(outcome.record.record_id))
            tables = {section.section_id: section.tables[0] for section in model.sections if section.section_id in {"b1", "b8"}}
            self.assertEqual(tables["b8"].rows[0].cells[3].value, expected_factor)
            report_values.append(tuple(tuple(tuple(cell.value for cell in row.cells) for row in tables[key].rows)
                                       for key in ("b1", "b8")))
        self.assertEqual(report_values, [report_values[0]] * len(inputs))


class ElectricityChannelTests(ElectricityChannelFixture):
    def setUp(self):
        self.enterContext(patch_carbon_factors(*POWER_SCOPES))

    def workbook_input(self, case, output):
        workbook = load_workbook(BytesIO(ExcelTemplateService.default().read_bytes()))
        try:
            workbook["B.8"]["A3"] = "输出" if output else "购入"
            workbook["B.8"]["B3"] = None if output else "电网电力"
            workbook["B.8"]["C3"] = Decimal("100")
            workbook["B.8"]["D3"] = Decimal(case[4])
            path = self.root / f"{case[2]}-{output}.xlsx"
            workbook.save(path)
        finally:
            workbook.close()
        context = AppendixBImportContext(period=PERIOD, boundary_confirmed=True, enterprise_name="电力跨入口验证", region=case[1] or "全国")
        unconfirmed, = self.importer.import_preview(path, context=context).units
        self.assertFalse(unconfirmed.can_calculate)
        suggestion, = [error for error in unconfirmed.errors if error.code == "EXB01_ELECTRICITY_SOURCE_RECONFIRM"]
        factor_index = POWER_CASES.index(case) + 1 + (len(POWER_CASES) if output else 0)
        factor_id = f"test.factor.{factor_index}"
        self.assertEqual(suggestion.suggested_factor_id, factor_id)
        preview = self.importer.import_preview(path, context=replace(context, factor_library_confirmations={"B.8!D3": factor_id}))
        self.assertEqual(len(preview.units), 1)
        unit = preview.units[0]
        self.assertTrue(unit.can_calculate, unit.errors)
        self.assertIsNone(unit.calculation.record)
        return unit.input_value

    def test_gui_excel_formal_paths_keep_five_table_values_and_each_direction(self):
        records = SQLiteRecordRepository(self.root / "channels-records.sqlite")
        formal = CarbonAccountingUseCase(self.calculator, records)
        for output in (False, True):
            page = self.page()
            try:
                row = page._energy_family_rows["electricity"][0]
                row.kind.setCurrentIndex(row.kind.findData("exported_electricity" if output else "purchased_electricity"))
                for index, case in enumerate(POWER_CASES, 1):
                    with self.subTest(output=output, table=case[2]):
                        row.geographic_level.setCurrentIndex(row.geographic_level.findData(case[0]))
                        row.region.setCurrentIndex(row.region.findData(case[1]))
                        option_index = next(i for i in range(row.factor_selector.count()) if getattr(row.factor_selector.itemData(i), "table_number", None) == case[2])
                        row.factor_selector.setCurrentIndex(option_index)
                        row.amount.setText("100")
                        gui_input = page._input(increment=False, render_electricity=False)
                        excel_input = self.workbook_input(case, output)
                        expected_source = SOURCE_EXPORTED_ELECTRICITY if output else SOURCE_PURCHASED_ELECTRICITY
                        before = len(records.list_all())
                        projections = []
                        for channel, input_value in (("GUI", gui_input), ("Excel", excel_input)):
                            with self.subTest(channel=channel):
                                result = formal.calculate(input_value, calculated_at=NOW)
                                self.assertTrue(result.successful, result.problems)
                                record = records.get(result.record.record_id)
                                lines = [line.amount for line in record.calculation_result.lines if line.emission_source_id == expected_source]
                                self.assertEqual(lines, [Decimal(case[5])])
                                self.assertEqual(record.calculation_result.total_amount, Decimal(case[5]) * (-1 if output else 1))
                                factor_index = index + (len(POWER_CASES) if output else 0)
                                snapshots = [snapshot for snapshot in record.parameter_snapshots if snapshot.factor_id == f"test.factor.{factor_index}"]
                                self.assertEqual(len(snapshots), 1)
                                snapshot = snapshots[0]
                                self.assertEqual((snapshot.parameter_id, snapshot.value_used, snapshot.factor_year, snapshot.source_id), (case[3], Decimal(case[4]), 2024, "test.source"))
                                self.assertEqual(snapshot.source_location, f"测试设定条目 {factor_index}")
                                factor_line, = electricity_factor_lines(result)
                                for expected in (case[4], case[1] or "全国", "2024年", snapshot.source_location):
                                    self.assertIn(expected, factor_line)
                                model = build_saved_record_report(records, record)
                                tables = {section.section_id: section.tables[0]
                                          for section in model.sections if section.section_id in {"b1", "b8"}}
                                self.assertEqual(tables["b8"].rows[0].cells[3].value, case[4])
                                projections.append(tuple(
                                    tuple(tuple(cell.value for cell in row.cells) for row in tables[key].rows)
                                    for key in ("b1", "b8")
                                ))
                        self.assertEqual(projections[0], projections[1])
                        self.assertEqual(len(records.list_all()), before + 2)
            finally:
                page._project_dirty = False
                page.close()
                page.deleteLater()
                self.app.processEvents()

    def test_word_projection_uses_frozen_electricity_when_live_catalog_and_calculator_are_unavailable(self):
        from packages.application.reporting import build_saved_record_report
        records = SQLiteRecordRepository(self.root / "frozen-word-records.sqlite")
        formal = CarbonAccountingUseCase(self.calculator, records)
        frozen = []
        for case in POWER_CASES:
            input_value = self.workbook_input(case, False)
            outcome = formal.calculate(input_value, calculated_at=NOW)
            self.assertTrue(outcome.successful, outcome.problems)
            record = records.get(outcome.record.record_id)
            model = build_saved_record_report(records, record, supplementary_info={"prepared_on": PERIOD.end.isoformat()})
            table = next(section for section in model.sections if section.section_id == "b8").tables[0]
            self.assertEqual(table.rows[0].cells[-1].value, case[5])
            frozen.append((record.record_id, model))
        with patch.object(SQLiteCatalogRepository, "list_factors", side_effect=AssertionError("报告不得查询实时因子")), patch.object(CarbonMaterialCalculator, "calculate", side_effect=AssertionError("报告不得重新计算")):
            for record_id, model in frozen:
                self.assertEqual(build_saved_record_report(records, records.get(record_id), supplementary_info={"prepared_on": PERIOD.end.isoformat()}), model)

    def test_other_source_description_is_optional_without_a_blank_specific_warning(self):
        from packages.core.models import ElectricityAcquisitionMode, ElectricityAttribute
        from packages.core.parameter_resolution import ElectricityConsumptionDetail
        for description in (None, "企业选用资料"):
            with self.subTest(description=description):
                detail = ElectricityConsumptionDetail("other-source", "enterprise.power", "gbt_32151_34_2024", PERIOD, "100", "MWh", ElectricityAcquisitionMode.PURCHASED, ElectricityAttribute.ORDINARY, factor_override=UserProvidedParameterValue("0.41", "tCO₂/MWh", source_reference=description))
                resolved = self.resolver.resolve_electricity_details((detail,), snapshot_at=NOW)[0]
                self.assertFalse(resolved.blocked)
                self.assertEqual(resolved.snapshot.value_used, Decimal("0.41"))
                self.assertIsNone(resolved.snapshot.factor_id)
                self.assertIsNone(resolved.snapshot.source_id)
                self.assertNotIn("GEN-VAL-USER-OVERRIDE-SOURCE-MISSING", {problem.code for problem in resolved.result.warnings})

    def test_other_source_still_rejects_nonfinite_negative_and_wrong_units_without_records(self):
        from packages.core.models import DomainValidationError, ElectricityAcquisitionMode, ElectricityAttribute
        from packages.core.parameter_resolution import ElectricityConsumptionDetail
        from packages.standards.carbon_material import CarbonMaterialInput
        records = SQLiteRecordRepository(self.root / "invalid-other-records.sqlite")
        formal = CarbonAccountingUseCase(self.calculator, records)
        for value in ("NaN", "Infinity", "-0.41"):
            with self.subTest(value=value), self.assertRaises(DomainValidationError):
                UserProvidedParameterValue(value, "tCO₂/MWh")
        detail = ElectricityConsumptionDetail("invalid-unit", "enterprise.power", "gbt_32151_34_2024", PERIOD, "100", "MWh", ElectricityAcquisitionMode.PURCHASED, ElectricityAttribute.ORDINARY, factor_override=UserProvidedParameterValue("0.41", "kg"))
        invalid = CarbonMaterialInput("invalid-power", "enterprise.power", None, PERIOD, boundary_confirmed=True, electricity_details=(detail,))
        for use_case in (self.preview, formal):
            outcome = use_case.calculate(invalid, calculated_at=NOW)
            self.assertFalse(outcome.successful)
            self.assertIsNone(outcome.record)
            self.assertEqual(records.list_all(), ())

    def test_switching_direction_keeps_independent_other_source_drafts(self):
        page = self.page()
        try:
            row = page._energy_family_rows["electricity"][0]
            row.factor_mode.setCurrentIndex(row.factor_mode.findData("MANUAL"))
            row.manual_factor.setText("0.41")
            row.electricity_source.setText("购入资料A")
            row.kind.setCurrentIndex(row.kind.findData("exported_electricity"))
            row.factor_mode.setCurrentIndex(row.factor_mode.findData("MANUAL"))
            self.assertEqual(row.manual_factor.text(), "")
            self.assertEqual(row.electricity_source.text(), "")
            row.manual_factor.setText("0.72")
            row.electricity_source.setText("输出资料B")
            row.kind.setCurrentIndex(row.kind.findData("purchased_electricity"))
            self.assertEqual((row.manual_factor.text(), row.electricity_source.text()), ("0.41", "购入资料A"))
            saved = page._energy_row_state(row)
            page._restore_unified_energy_rows([saved])
            row = page._energy_family_rows["electricity"][0]
            row.kind.setCurrentIndex(row.kind.findData("exported_electricity"))
            self.assertEqual((row.manual_factor.text(), row.electricity_source.text()), ("0.72", "输出资料B"))
        finally:
            page._project_dirty = False
            page.close()
            page.deleteLater()
            self.app.processEvents()
