from __future__ import annotations

import unittest
from decimal import Decimal
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit

from packages.application.catalog_queries import CatalogQueryService
from packages.core import (
    ElectricityAttribute,
    ElectricityAcquisitionMode,
    ElectricityProofStatus,
    ElectricityProofType,
    ValueType,
)
from packages.persistence import SQLiteCatalogRepository, build_catalog_database
from packages.reference_data import DEFAULT_SOURCE_PATH
from packages.standards.carbon_material import (
    CalcinationInput,
    EmissionSourceStatus,
    FuelPath,
    FuelType,
    MaterialBasis,
    MaterialComponentKind,
    ParameterSourceKind,
    HeatFactorMode,
    SteamKind,
)
from packages.standards.carbon_material_normalization import MaterialRole
from packages.ui.carbon_material_page import CarbonMaterialAccountingPage
from packages.ui.responsive_fields import ResponsiveFieldGrid
from packages.ui.compact_choices import SegmentedChoiceControl
from tests.carbon_national_fixture import GAS_SCOPES, POWER_SCOPES, patch_carbon_factors
from tests.ui_tree_helpers import dispose_test_widget


class UAT03AccountingPageV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.catalog_directory = tempfile.TemporaryDirectory()
        cls.catalog_path = build_catalog_database(
            DEFAULT_SOURCE_PATH, Path(cls.catalog_directory.name) / "catalog.sqlite"
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.catalog_directory.cleanup()

    def setUp(self) -> None:
        self.page = CarbonMaterialAccountingPage()

    def tearDown(self) -> None:
        self.page.close()
        dispose_test_widget(self.page)
        self.app.processEvents()

    def _set_source(self, source_id: str, value: EmissionSourceStatus) -> None:
        combo = self.page._source_statuses[source_id]
        index = combo.findData(value)
        self.assertGreaterEqual(index, 0)
        combo.setCurrentIndex(index)

    def test_eight_source_toggles_use_business_labels_and_toggle_as_a_group(self) -> None:
        directory = self.page.source_directory
        labels = [directory.titles[group] for group in directory.enable_buttons]
        self.assertEqual(
            labels,
            ["化石燃料燃烧", "原料煅烧", "炭素制品焙烧（炭化）", "炭素制品石墨化",
             "烟气焚烧治理", "烟气脱硫净化", "购入/输出电力", "购入/输出热力"],
        )
        purchase = self.page._source_statuses["CAR-SRC-PURCHASED-ELECTRICITY-001"]
        exported = self.page._source_statuses["CAR-SRC-EXPORTED-ELECTRICITY-001"]
        self.page._toggle_source_group("electricity")
        self.assertIs(self.page._source_is_enabled(purchase.objectName().removeprefix("sourceStatus_")), True)
        self.assertIs(self.page._source_is_enabled(exported.objectName().removeprefix("sourceStatus_")), True)
        self.page._toggle_source_group("electricity")
        self.assertIs(self.page._source_is_enabled("CAR-SRC-PURCHASED-ELECTRICITY-001"), False)
        self.assertIs(self.page._source_is_enabled("CAR-SRC-EXPORTED-ELECTRICITY-001"), False)

    def test_energy_families_have_separate_direction_lists_and_filter_disabled_sources(self) -> None:
        self.assertEqual(len(self.page._energy_family_rows["electricity"]), 1)
        self.assertEqual(len(self.page._energy_family_rows["heat"]), 1)
        purchased = self.page._energy_family_rows["electricity"][0]
        heat = self.page._energy_family_rows["heat"][0]
        self.assertEqual([purchased.kind.itemData(i) for i in range(purchased.kind.count())], ["purchased_electricity", "exported_electricity"])
        self.assertEqual([heat.kind.itemData(i) for i in range(heat.kind.count())], ["purchased_heat", "exported_heat"])
        self.assertIs(purchased.remove_button.isVisible(), False)
        self.assertIs(heat.remove_button.isVisible(), False)
        purchased.amount.setText("12.3456789")
        purchased.attribute.setCurrentIndex(purchased.attribute.findData(ElectricityAttribute.ORDINARY))
        purchased.factor_mode.setCurrentIndex(purchased.factor_mode.findData("MANUAL"))
        purchased.manual_factor.setText("0.522123456789")
        self._set_source("CAR-SRC-PURCHASED-ELECTRICITY-001", EmissionSourceStatus.NOT_INVOLVED)
        disabled = self.page._input(increment=False, render_electricity=False)
        self.assertEqual(disabled.electricity_details, ())
        self.assertEqual(purchased.amount.text(), "12.3456789")

        self._set_source("CAR-SRC-PURCHASED-ELECTRICITY-001", EmissionSourceStatus.INVOLVED)
        enabled = self.page._input(increment=False, render_electricity=False)
        self.assertEqual(len(enabled.electricity_details), 1)
        detail = enabled.electricity_details[0]
        self.assertIs(detail.acquisition_mode, ElectricityAcquisitionMode.PURCHASED)
        self.assertEqual(detail.electricity_amount, Decimal("12.3456789"))
        self.assertEqual(detail.factor_override.value, Decimal("0.522123456789"))
        self.assertIsNone(detail.selected_factor_id)

        output = self.page._add_unified_energy_row(kind="exported_electricity", line_id="output-line-1")
        output.amount.setText("3.25")
        output.factor_mode.setCurrentIndex(output.factor_mode.findData("MANUAL"))
        output.manual_factor.setText("0.522")
        output.electricity_source.setText("企业台账 2025-01")
        self._set_source("CAR-SRC-EXPORTED-ELECTRICITY-001", EmissionSourceStatus.INVOLVED)
        with patch.object(
            self.page,
            "_energy_electricity_parameter_unit",
            return_value=("electricity_emission_factor", "tCO₂/MWh"),
        ):
            result = self.page._input(increment=False, render_electricity=False)
        self.assertEqual(len(result.exported_electricity), 1)
        output_factor = result.exported_electricity[0].factor
        self.assertEqual(output_factor.unit, "tCO2/MWh")
        self.assertEqual(result.electricity_details[0].factor_override.unit, "tCO₂/MWh")
        self.assertIs(output_factor.source_kind, ParameterSourceKind.USER_DEFINED)
        self.assertIsNone(output_factor.factor_id)
        self.assertIsNone(output_factor.source_id)
        self.assertEqual(result.exported_electricity[0].region, output.region.currentData())

    def test_electricity_geography_uses_formal_five_table_candidates_and_saves_selection(self) -> None:
        self.enterContext(patch_carbon_factors(*POWER_SCOPES))
        catalog = CatalogQueryService(SQLiteCatalogRepository(self.catalog_path))
        page = CarbonMaterialAccountingPage(catalog_service=catalog)
        try:
            page.period_year.setValue(2025)
            row = page._energy_family_rows["electricity"][0]
            self.assertIsInstance(row.geographic_level_choices, SegmentedChoiceControl)
            self.assertEqual([button.text() for button in row.geographic_level_choices.group.buttons()], ["全国", "区域", "省级"])
            self.assertIsNone(row.geographic_level.currentData())
            row.national_region.click()
            self.assertEqual(row.geographic_level.currentData(), "全国")
            self.assertIsNone(row.region.currentData())
            national = [row.factor_selector.itemData(i) for i in range(row.factor_selector.count())]
            national = [item for item in national if getattr(item, "factor", None) is not None]
            self.assertEqual({item.table_number for item in national}, {"表1", "表4", "表5"})

            regions = page._uat03_parameter_queries.electricity_regions_by_level(page._period())
            row.geographic_level.setCurrentIndex(row.geographic_level.findData("区域"))
            self.assertIsNone(row.region.currentData())
            regional_name = regions["区域"][0]
            row.region.setCurrentIndex(row.region.findData(regional_name))
            regional = [row.factor_selector.itemData(i) for i in range(row.factor_selector.count())]
            regional = [item for item in regional if getattr(item, "factor", None) is not None]
            self.assertTrue(regional)
            self.assertEqual({item.table_number for item in regional}, {"表2"})
            regional_index = next(
                i for i in range(row.factor_selector.count())
                if getattr(row.factor_selector.itemData(i), "table_number", None) == "表2"
            )
            row.factor_selector.setCurrentIndex(regional_index)
            selected = row.factor_selector.currentData()
            self.assertEqual(selected.table_number, "表2")
            state = page._energy_row_state(row)
            self.assertEqual(state["geographic_level"], "区域")
            self.assertEqual(state["region"], regional_name)
            self.assertEqual(state["selected_factor_id"], selected.factor.factor_id)

            output = page._add_unified_energy_row(kind="exported_electricity", line_id="regional-output")
            output.geographic_level.setCurrentIndex(output.geographic_level.findData("区域"))
            output.region.setCurrentIndex(output.region.findData(regional_name))
            output.factor_mode.setCurrentIndex(output.factor_mode.findData("MANUAL"))
            output.amount.setText("1")
            output.manual_factor.setText("0.5")
            manual_output = page._exported_electricity()[0]
            self.assertEqual(manual_output.factor.parameter_id, regional[0].factor.parameter_id)

            row.geographic_level.setCurrentIndex(row.geographic_level.findData("省级"))
            province = regions["省级"][0]
            row.region.setCurrentIndex(row.region.findData(province))
            provincial = [row.factor_selector.itemData(i) for i in range(row.factor_selector.count())]
            provincial = [item for item in provincial if getattr(item, "factor", None) is not None]
            self.assertTrue(provincial)
            self.assertEqual({item.table_number for item in provincial}, {"表3"})
            provincial_index = next(
                i for i in range(row.factor_selector.count())
                if getattr(row.factor_selector.itemData(i), "table_number", None) == "表3"
            )
            row.factor_selector.setCurrentIndex(provincial_index)
            province_choice = row.factor_selector.currentData()
            provincial_state = page._energy_row_state(row)
            page._restore_unified_energy_rows([provincial_state, {"kind": "purchased_heat"}])
            restored = page._energy_family_rows["electricity"][0]
            self.assertEqual(restored.geographic_level.currentData(), "省级")
            self.assertEqual(restored.region.currentData(), province)
            self.assertEqual(
                page._energy_row_state(restored)["selected_factor_id"],
                province_choice.factor.factor_id,
            )
        finally:
            page.close()

    def test_energy_restore_keeps_national_and_unknown_legacy_regions_explicit(self) -> None:
        catalog = CatalogQueryService(SQLiteCatalogRepository(self.catalog_path))
        page = CarbonMaterialAccountingPage(catalog_service=catalog)
        try:
            page._restore_unified_energy_rows([
                {"kind": "purchased_electricity", "region": None},
                {"kind": "purchased_heat"},
            ])
            unconfirmed = page._energy_family_rows["electricity"][0]
            self.assertIsNone(unconfirmed.geographic_level.currentData())
            page._restore_unified_energy_rows([
                {"kind": "purchased_electricity", "region": None, "geographic_level": "全国"},
                {"kind": "purchased_heat"},
            ])
            national = page._energy_family_rows["electricity"][0]
            self.assertEqual(national.geographic_level.currentData(), "全国")
            self.assertIsNone(national.region.currentData())
            self.assertEqual(page._energy_row_state(national)["geographic_level"], "全国")

            unknown_name = "旧档案地区"
            page._restore_unified_energy_rows([
                {"kind": "exported_electricity", "region": unknown_name},
                {"kind": "purchased_heat"},
            ])
            unknown = page._energy_family_rows["electricity"][0]
            self.assertEqual(unknown.geographic_level.currentData(), "省级")
            self.assertEqual(unknown.region.currentData(), unknown_name)
            self.assertIn("当前不适用", unknown.region.currentText())
            self.assertIn("不会自动切换为全国", unknown.status.text())
            state = page._energy_row_state(unknown)
            self.assertEqual(state["region"], unknown_name)
            self.assertEqual(state["geographic_level"], "省级")
        finally:
            page.close()

    def test_heat_labeled_fields_hide_as_groups_and_keep_method_labels_distinct(self) -> None:
        row = self.page._energy_family_rows["heat"][0]
        self.assertIn("最近使用", self.page.enterprise_name.lineEdit().placeholderText())
        row.pressure.setText("1.2")
        self.assertIn("IF97焓值", row.status.text())
        row.pressure.clear()
        self.assertNotIn("IF97焓值", row.status.text())
        self.assertEqual(row.heat_kind_field.findChild(QLabel, "detailFieldLabel").text(), "蒸汽状态")
        self.assertEqual(row.pressure_field.findChild(QLabel, "detailFieldLabel").text(), "蒸汽压力（MPa，绝压）")
        self.assertEqual(row.temperature_field.findChild(QLabel, "fieldUnitHint").text(), "℃（过热蒸汽）")
        self.assertEqual(row.enthalpy_field.findChild(QLabel, "fieldUnitHint").text(), "kJ/kg")
        self.assertEqual(row.measured_heat_factor_field.findChild(QLabel, "fieldUnitHint").text(), "tCO₂/GJ")
        self.assertTrue(row.temperature_field.isHidden())
        row.heat_kind.setCurrentIndex(row.heat_kind.findData(SteamKind.SUPERHEATED))
        self.assertFalse(row.temperature_field.isHidden())
        row.enthalpy_mode.setCurrentIndex(row.enthalpy_mode.findData("MANUAL"))
        self.assertTrue(row.pressure_field.isHidden())
        self.assertTrue(row.temperature_field.isHidden())
        self.assertFalse(row.enthalpy_field.isHidden())
        row.heat_factor_mode.setCurrentIndex(row.heat_factor_mode.findData(HeatFactorMode.MEASURED))
        self.assertFalse(row.measured_heat_factor_field.isHidden())
        self.assertFalse(row.heat_source_field.isHidden())
        self.assertNotIn("热力来源", row.status.text())

    def test_self_consumed_electricity_is_retained_and_excluded_from_formal_input(self) -> None:
        row = self.page._energy_family_rows["electricity"][0]
        row.amount.setText("2.5")
        row.attribute.setCurrentIndex(row.attribute.findData("SELF_CONSUMED_EXCLUDED"))
        self._set_source("CAR-SRC-PURCHASED-ELECTRICITY-001", EmissionSourceStatus.INVOLVED)
        self.assertEqual(self.page._electricity("enterprise.current", self.page._period(), render=False), ())
        self.assertEqual(row.amount.text(), "2.5")
        self.assertEqual(self.page._energy_row_state(row)["attribute"], "SELF_CONSUMED_EXCLUDED")

    def test_legacy_mixed_electricity_statuses_survive_state_restore(self) -> None:
        self._set_source("CAR-SRC-PURCHASED-ELECTRICITY-001", EmissionSourceStatus.NOT_INVOLVED)
        self._set_source("CAR-SRC-EXPORTED-ELECTRICITY-001", EmissionSourceStatus.INVOLVED)
        row = self.page._add_unified_energy_row(kind="exported_heat", line_id="heat-out-existing")
        row.amount.setText("1.75")
        state = self.page._capture_form_state()
        self.page._restore_form_state(state)
        self.assertFalse(self.page._source_is_enabled("CAR-SRC-PURCHASED-ELECTRICITY-001"))
        self.assertTrue(self.page._source_is_enabled("CAR-SRC-EXPORTED-ELECTRICITY-001"))
        restored = next(item for item in self.page._energy_rows if item.kind.currentData() == "exported_heat")
        self.assertEqual(restored.line_id.text(), "heat-out-existing")
        self.assertEqual(restored.amount.text(), "1.75")

    def test_first_fuel_row_cannot_be_removed_even_when_secondary_rows_exist(self) -> None:
        first = self.page._fuel_rows[0]
        self.page._add_fuel_row()
        self.assertEqual(len(self.page._fuel_rows), 2)
        self.page._remove_fuel_row(first)
        self.assertEqual(len(self.page._fuel_rows), 2)
        self.assertIs(self.page._fuel_rows[0], first)
        self.assertFalse(first.remove_button.isVisible())

    def test_direct_carbon_path_keeps_heat_defaults_and_full_decimal_precision(self) -> None:
        self.enterContext(patch_carbon_factors(*GAS_SCOPES))
        self.page.close()
        self.page = CarbonMaterialAccountingPage(catalog_service=CatalogQueryService(SQLiteCatalogRepository(self.catalog_path)))
        row = self.page._fuel_rows[0]
        row.fuel_type.setCurrentIndex(row.fuel_type.findData(FuelType.NATURAL_GAS))
        row.path.setCurrentIndex(row.path.findData(FuelPath.VOLUME))
        self.assertEqual(row.lower_heating_value.text(), "389.31")
        self.assertEqual(row.carbon.text(), "0.0138")
        self.assertIn("5.37", row.calculated_carbon_label.text())
        row.carbon_basis.setCurrentIndex(row.carbon_basis.findData("DIRECT"))
        row.carbon_direct.setText("0.001234567890123")
        self.page._refresh_fuel_row(row)
        self.assertEqual(row.lower_heating_value.text(), "389.31")
        self.assertEqual(row.carbon.text(), "0.0138")
        self.assertEqual(row.lhv_source.currentData(), "STANDARD_DEFAULT")
        self.assertEqual(row.direct_carbon_source.currentData(), "MEASURED")
        direct = self.page._fuel()[0]
        self.assertIsNone(direct.lower_heating_value)
        self.assertEqual(direct.carbon_content.value, Decimal("0.001234567890123"))
        self.assertEqual(direct.carbon_content.unit, "tC/10^4Nm3")
        self.assertIs(direct.carbon_content.source_kind, ParameterSourceKind.MEASURED)
        row.carbon_basis.setCurrentIndex(row.carbon_basis.findData("HEAT_CONTENT"))
        self.page._refresh_fuel_row(row)
        calculation = self.page._fuel()[0]
        self.assertEqual(calculation.lower_heating_value.value, Decimal("389.31"))
        self.assertEqual(calculation.carbon_content.value, Decimal("0.0138"))
        self.assertEqual(row.lower_heating_value.text(), "389.31")
        self.assertEqual(row.carbon.text(), "0.0138")

    def test_project_unit_controls_are_attached_and_folded_by_default(self) -> None:
        self.page.source_directory_toggle.click()
        self.assertTrue(self.page.source_directory.isHidden())
        self.page._scroll_to_widget(self.page.source_directory)
        self.assertFalse(self.page.source_directory.isHidden())
        self.assertTrue(self.page.project_unit_card.isHidden())
        self.page.project_unit_toggle.click()
        self.assertFalse(self.page.project_unit_card.isHidden())
        for widget in (
            self.page.project_name,
            self.page.save_project_button,
            self.page.unit_selector,
            self.page.manage_process_button,
        ):
            self.assertFalse(widget.isHidden())

    def test_fume_inputs_use_the_responsive_two_or_three_column_grid(self) -> None:
        row = self.page._process_rows["fume"][0]
        grid = row.get("responsive_fields")
        self.assertIsInstance(grid, ResponsiveFieldGrid)
        self.assertEqual(len(row["fields"]), 6)
        probe = ResponsiveFieldGrid(three_column_width=900)
        try:
            for index in range(6):
                probe.add_field(f"字段{index + 1}", QLineEdit(probe))
            probe.show()
            probe.resize(850, 240)
            self.app.processEvents()
            self.assertEqual(probe._columns, 2)
            probe.resize(900, 240)
            self.app.processEvents()
            self.assertEqual(probe._columns, 3)
        finally:
            probe.close()

    def test_source_status_uses_effective_directions_and_keeps_partial_entries(self) -> None:
        self.page._toggle_source_group("electricity")
        empty = {item.source_id: item.status for item in self.page._source_states()}
        self.assertIs(empty["CAR-SRC-PURCHASED-ELECTRICITY-001"], EmissionSourceStatus.NOT_INVOLVED)
        self.assertIs(empty["CAR-SRC-EXPORTED-ELECTRICITY-001"], EmissionSourceStatus.NOT_INVOLVED)

        row = self.page._energy_family_rows["electricity"][0]
        row.amount.setText("2.5")
        with_activity = {item.source_id: item.status for item in self.page._source_states()}
        self.assertIs(with_activity["CAR-SRC-PURCHASED-ELECTRICITY-001"], EmissionSourceStatus.INVOLVED)
        self.assertIs(with_activity["CAR-SRC-EXPORTED-ELECTRICITY-001"], EmissionSourceStatus.NOT_INVOLVED)

        row.amount.clear()
        row.factor_mode.setCurrentIndex(row.factor_mode.findData("MANUAL"))
        row.manual_factor.setText("0.5234567890123")
        partial = {item.source_id: item.status for item in self.page._source_states()}
        self.assertIs(partial["CAR-SRC-PURCHASED-ELECTRICITY-001"], EmissionSourceStatus.INVOLVED)
        self.assertEqual(self.page._electricity("enterprise.current", self.page._period(), render=False), ())

        row.attribute.setCurrentIndex(row.attribute.findData("SELF_CONSUMED_EXCLUDED"))
        row.amount.setText("2.5")
        excluded = {item.source_id: item.status for item in self.page._source_states()}
        self.assertIs(excluded["CAR-SRC-PURCHASED-ELECTRICITY-001"], EmissionSourceStatus.NOT_INVOLVED)
        self.assertIs(excluded["CAR-SRC-EXPORTED-ELECTRICITY-001"], EmissionSourceStatus.NOT_INVOLVED)

    def test_legacy_fossil_attribute_and_electricity_proof_survive_family_roundtrip(self) -> None:
        self.page._restore_unified_energy_rows([
            {
                "kind": "purchased_electricity",
                "line_id": "legacy-fossil-line",
                "amount": "1.25",
                "attribute": "FOSSIL",
                "legacy_attribute": "FOSSIL",
                "proof_type": "GEC",
                "proof_status": "VALID",
            },
            {"kind": "purchased_heat", "line_id": "heat-line-1"},
        ])
        first = self.page._energy_family_rows["electricity"][0]
        self.assertIs(first.legacy_attribute, ElectricityAttribute.FOSSIL)
        self.assertEqual(first.attribute.findData(ElectricityAttribute.FOSSIL), -1)
        self.assertEqual(first.legacy_proof_type.value, "GEC")
        self.assertEqual(first.legacy_proof_status.value, "VALID")
        self.page._restore_unified_energy_rows(self.page._capture_form_state()["energy_rows"])
        restored = self.page._energy_family_rows["electricity"][0]
        state = self.page._energy_row_state(restored)
        self.assertEqual(state["legacy_attribute"], "FOSSIL")
        self.assertEqual(state["proof_type"], "GEC")
        self.assertEqual(state["proof_status"], "VALID")
        self.assertEqual(state["line_id"], "legacy-fossil-line")

    def test_real_catalog_fuel_defaults_and_direct_measurement_keep_provenance(self) -> None:
        self.enterContext(patch_carbon_factors(*GAS_SCOPES))
        page = CarbonMaterialAccountingPage(
            catalog_service=CatalogQueryService(SQLiteCatalogRepository(self.catalog_path))
        )
        try:
            row = page._fuel_rows[0]
            option = next(item for item in page._fuel_catalog_options() if item.fuel_type is FuelType.NATURAL_GAS)
            row.fuel_type.setEditText(option.label)
            row.fuel_type.confirm_name(force=True)
            row.activity.setText("12.3456789012345")
            self.assertIs(FuelPath(row.path.currentData()), FuelPath.VOLUME)
            selected = page._fuel()[0]
            self.assertEqual(selected.activity.value, Decimal("12.3456789012345"))
            self.assertEqual(selected.lower_heating_value.value, Decimal("389.31"))
            self.assertEqual(selected.lower_heating_value.unit, "GJ/10⁴Nm³")
            self.assertIs(selected.lower_heating_value.source_kind, ParameterSourceKind.STANDARD_DEFAULT)
            self.assertIsNotNone(selected.lower_heating_value.factor_id)
            self.assertEqual(selected.carbon_content.value, Decimal("0.0138"))
            self.assertEqual(selected.carbon_content.unit, "tC/GJ")
            self.assertEqual(selected.oxidation_rate.value, Decimal("0.986"))
            self.assertIs(selected.carbon_content.source_kind, ParameterSourceKind.OFFICIAL_PUBLISHED)
            self.assertEqual(selected.carbon_content.factor_id, "test.factor.1")
            from packages.ui.compact_choices import SegmentedChoiceControl
            choices = next(control for control in row.findChildren(SegmentedChoiceControl)
                           if control.combo is row.oxidation_source)
            self.assertTrue(row.oxidation_source.isHidden())
            self.assertIs(choices.combo, row.oxidation_source)
            self.assertFalse(choices.isHidden())
            self.assertTrue(any(button.isEnabled() and not button.isHidden() for button in choices.group.buttons()))
            self.assertTrue(row.source_reference_control.isHidden())

            row.carbon_basis.setCurrentIndex(row.carbon_basis.findData("DIRECT"))
            row.carbon_direct.setText("0.001234567890123")
            direct = page._fuel()[0]
            self.assertIsNone(direct.lower_heating_value)
            self.assertEqual(direct.lower_heating_value, None)
            self.assertEqual(direct.carbon_content.value, Decimal("0.001234567890123"))
            self.assertEqual(direct.carbon_content.unit, "tC/10^4Nm3")
            self.assertIs(direct.carbon_content.source_kind, ParameterSourceKind.MEASURED)
            self.assertIsNone(direct.carbon_content.source_id)
            row.carbon_basis.setCurrentIndex(row.carbon_basis.findData("HEAT_CONTENT"))
            self.assertEqual(row.lower_heating_value.text(), "389.31")
            self.assertEqual(row.carbon.text(), "0.0138")
        finally:
            page.close()
            self.app.processEvents()


    def test_legacy_fuel_values_and_source_kinds_roundtrip_without_v2_overwrite(self) -> None:
        page = CarbonMaterialAccountingPage(
            catalog_service=CatalogQueryService(SQLiteCatalogRepository(self.catalog_path))
        )
        try:
            option = next(item for item in page._fuel_catalog_options() if item.fuel_type is FuelType.NATURAL_GAS)
            state = page._capture_form_state()
            state["fuel_rows"] = [{
                "row_key": "legacy-gas",
                "id": "legacy-gas-id",
                "type_value": FuelType.NATURAL_GAS.value,
                "fuel_name": option.label,
                "fuel_label": "",
                "path": 0,
                "carbon_basis": 1,
                "activity": "10.123456789",
                "lower_heating_value": "380",
                "carbon": "0.0153",
                "carbon_direct": "0.123456",
                "oxidation": "97.1234",
                "source_reference": "旧检测资料",
                # Previous four-choice source controls used 0=default, 1=calculated,
                # 2=measured, and 3=user-defined.
                "lhv_source": 2,
                "carbon_source": 2,
                "direct_carbon_source": 3,
                "oxidation_source": 2,
                "parameter_source": "MEASURED",
            }]
            page._restore_form_state(state)
            row = page._fuel_rows[0]
            self.assertEqual(row.lower_heating_value.text(), "380")
            self.assertEqual(row.oxidation.text(), "97.1234")
            self.assertEqual(row.carbon_direct.text(), "0.123456")
            self.assertEqual(page._fuel_source_mode(row, "lhv"), "MEASURED")
            self.assertEqual(page._fuel_source_mode(row, "carbon"), "MEASURED")
            self.assertEqual(page._fuel_source_mode(row, "direct_carbon"), "USER_DEFINED")
            self.assertEqual(page._fuel_source_mode(row, "oxidation"), "MEASURED")

            direct = page._fuel()[0]
            self.assertEqual(direct.path, FuelPath.VOLUME)
            self.assertIsNone(direct.lower_heating_value)
            self.assertEqual(row.lower_heating_value.text(), "380")
            self.assertEqual(direct.carbon_content.value, Decimal("0.123456"))
            self.assertIs(direct.carbon_content.source_kind, ParameterSourceKind.USER_DEFINED)
            self.assertEqual(direct.oxidation_rate.value, Decimal("0.971234"))
            self.assertIs(direct.oxidation_rate.source_kind, ParameterSourceKind.MEASURED)

            saved = page._capture_form_state()
            page._restore_form_state(saved)
            roundtrip = page._fuel()[0]
            self.assertIsNone(roundtrip.lower_heating_value)
            self.assertEqual(roundtrip.carbon_content.value, direct.carbon_content.value)
            self.assertEqual(roundtrip.oxidation_rate.value, direct.oxidation_rate.value)
            self.assertIs(roundtrip.carbon_content.source_kind, ParameterSourceKind.USER_DEFINED)

            row = page._fuel_rows[0]
            row.carbon_basis.setCurrentIndex(row.carbon_basis.findData("HEAT_CONTENT"))
            calculated = page._fuel()[0]
            self.assertEqual(calculated.lower_heating_value.value, Decimal("380"))
            self.assertIs(calculated.lower_heating_value.source_kind, ParameterSourceKind.MEASURED)
            self.assertEqual(calculated.carbon_content.value, Decimal("0.0153"))
            self.assertIs(calculated.carbon_content.source_kind, ParameterSourceKind.MEASURED)
            self.assertEqual(calculated.oxidation_rate.value, Decimal("0.971234"))
            row.carbon_basis.setCurrentIndex(row.carbon_basis.findData("DIRECT"))

            # A historical heat-activity path stays hidden in the chooser but
            # remains calculable with its saved C/GJ carbon content and sources.
            state = page._capture_form_state()
            state["fuel_rows"][0]["path"] = 2
            state["fuel_rows"][0]["carbon_basis"] = 0
            state["fuel_rows"][0].pop("path_value",None)
            state["fuel_rows"][0].pop("carbon_basis_value",None)
            page._restore_form_state(state)
            legacy_heat = page._fuel()[0]
            self.assertEqual(legacy_heat.path, FuelPath.HEAT)
            self.assertEqual(page._fuel_rows[0].lower_heating_value.text(), "380")
            self.assertIsNone(legacy_heat.lower_heating_value)
            self.assertEqual(legacy_heat.carbon_content.value, Decimal("0.0153"))
            self.assertIs(legacy_heat.carbon_content.source_kind, ParameterSourceKind.MEASURED)
            self.assertEqual(legacy_heat.oxidation_rate.value, Decimal("0.971234"))
            self.assertIs(legacy_heat.oxidation_rate.source_kind, ParameterSourceKind.MEASURED)
            self.assertTrue(page._fuel_rows[0].path.view().isRowHidden(2))
        finally:
            page.close()
            self.app.processEvents()


    def test_new_accounting_reset_keeps_one_row_per_energy_family(self) -> None:
        self.page._add_unified_energy_row(kind="exported_electricity", line_id="extra-power")
        self.page._add_unified_energy_row(kind="exported_heat", line_id="extra-heat")
        self.page._energy_family_rows["electricity"][0].amount.setText("99")
        self.page._energy_family_rows["heat"][0].amount.setText("88")
        self.page._reset_for_new_accounting()
        self.assertEqual(len(self.page._energy_family_rows["electricity"]), 1)
        self.assertEqual(len(self.page._energy_family_rows["heat"]), 1)
        self.assertEqual(self.page._energy_family_rows["electricity"][0].amount.text(), "")
        self.assertEqual(self.page._energy_family_rows["heat"][0].amount.text(), "")

    def test_source_directory_exposes_business_labels_and_status(self) -> None:
        directory = self.page.source_directory
        self.assertEqual(directory.minimumWidth(), 0)
        button = directory.buttons["heat"]
        self.assertIn("购入/输出热力", button.text())
        self.assertIn("未启用", button.accessibleDescription())

    def test_new_fuel_draft_uses_semantics_instead_of_legacy_positions(self):
        row=self.page._fuel_rows[0]
        row.fuel_type.setEditText("自定义燃料")
        row.fuel_type.confirm_name(force=True)
        row.path.setCurrentIndex(row.path.findData(FuelPath.MASS))
        row.carbon_basis.setCurrentIndex(row.carbon_basis.findData("DIRECT"))
        row.activity.setText("1.")
        state=self.page._capture_form_state()
        saved=state["fuel_rows"][0]
        self.assertEqual(saved["path_value"],"MASS")
        self.assertEqual(saved["carbon_basis_value"],"DIRECT")
        saved["path"]=0;saved["carbon_basis"]=0 # stale presentation indices must not override business values
        self.page._restore_form_state(state)
        row=self.page._fuel_rows[0]
        self.assertEqual(row.path.currentData(),"MASS")
        self.assertEqual(row.carbon_basis.currentData(),"DIRECT")
        self.assertEqual(row.activity.text(),"1.")

    def test_process_business_name_is_saved_and_restored_separately_from_id(self):
        row=self.page._process_rows["calcination"][0]
        identity=row["instance_id"]
        row["instance_name"].setText("一号煅烧窑 实际名称")
        state=self.page._capture_form_state()
        self.assertEqual(state["process_instances"]["calcination"][0]["instance_name"],"一号煅烧窑 实际名称")
        self.page._restore_form_state(state)
        restored=self.page._process_rows["calcination"][0]
        self.assertEqual(restored["instance_id"],identity)
        self.assertEqual(restored["instance_name"].text(),"一号煅烧窑 实际名称")
        value=self.page._process("calcination",CalcinationInput,restored)
        self.assertEqual(value.instance_id,identity)
        self.assertEqual(value.instance_name,"一号煅烧窑 实际名称")

    def test_resolver_lhv_unit_recommends_paths_and_unit_changes_preserve_raw_drafts(self) -> None:
        page = CarbonMaterialAccountingPage(
            catalog_service=CatalogQueryService(SQLiteCatalogRepository(self.catalog_path))
        )
        try:
            row = page._fuel_rows[0]
            options = page._fuel_catalog_options()
            anthracite = next(item for item in options if item.label == "无烟煤")
            natural_gas = next(item for item in options if item.label == "天然气")
            row.fuel_type.setEditText(anthracite.label)
            row.fuel_type.confirm_name(force=True)
            self.assertEqual(FuelPath(row.path.currentData()), FuelPath.MASS)
            row.activity.setText("10.123456789012345")
            row.path.setCurrentIndex(row.path.findData(FuelPath.MASS))
            self.assertEqual(row.activity.text(), "10.123456789012345")

            row.path.setCurrentIndex(row.path.findData(FuelPath.VOLUME))
            self.assertEqual(row.activity.text(), "")
            self.assertEqual(row._activity_drafts[f"{anthracite.label}|MASS"], "10.123456789012345")
            row.path.setCurrentIndex(row.path.findData(FuelPath.MASS))
            self.assertFalse(row.restore_activity_button.isHidden())
            row.restore_activity_button.click()
            self.assertEqual(row.activity.text(), "10.123456789012345")

            row.fuel_type.setEditText(natural_gas.label)
            row.fuel_type.confirm_name(force=True)
            self.assertEqual(FuelPath(row.path.currentData()), FuelPath.VOLUME)
            self.assertEqual(row.activity.text(), "")
            self.assertEqual(row._activity_drafts[f"{anthracite.label}|MASS"], "10.123456789012345")
            row.activity.setText("1.2500")
            row.path.setCurrentIndex(row.path.findData(FuelPath.VOLUME))
            self.assertEqual(row.activity.text(), "1.2500")
            row.path.setCurrentIndex(row.path.findData(FuelPath.MASS))
            self.assertEqual(row.activity.text(), "")
            self.assertEqual(row._activity_drafts[f"{natural_gas.label}|VOLUME"], "1.2500")
            self.assertIn("计量单位与低位发热量", row.activity.toolTip())
            row.path.setCurrentIndex(row.path.findData(FuelPath.VOLUME))
            self.assertFalse(row.restore_activity_button.isHidden())
            row.restore_activity_button.click()
            self.assertEqual(row.activity.text(), "1.2500")
        finally:
            page.close()
            self.app.processEvents()

    def test_direct_carbon_validation_target_uses_the_active_measured_field(self) -> None:
        row = self.page._fuel_rows[0]
        row.carbon_basis.setCurrentIndex(row.carbon_basis.findData("DIRECT"))
        field_id = f"CAR-FLD-F01-{row.internal_id.text()}-CARBON"
        self.assertEqual(self.page._validation_target_name(field_id, "CAR-SRC-FUEL-001"), "fuelMeasuredCarbonInput1")

    def test_process_input_preserves_historical_basis_component_and_evidence_controls(self) -> None:
        row = self.page._process_rows["calcination"][0]
        controls = self.page._material_controls[str(row["controls_key"])]
        for key, value in (
            ("mass_basis", MaterialBasis.DRY),
            ("composition_basis", MaterialBasis.DRY),
            ("normalized_basis", MaterialBasis.RECEIVED),
            ("fixed_carbon_component_kind", MaterialComponentKind.TOTAL_CARBON),
            ("volatile_matter_component_kind", MaterialComponentKind.VOLATILE_MATTER),
        ):
            widget = controls[key]
            widget.setCurrentIndex(widget.findData(value))
        controls["moisture_evidence"].setChecked(True)
        controls["conversion_evidence"].setChecked(True)
        controls["evidence_reference"].setText("旧工作区检测报告 2025-01")
        state = self.page._capture_form_state()
        self.page._restore_form_state(state)
        self._set_source("CAR-SRC-CALCINATION-001", EmissionSourceStatus.INVOLVED)

        calculation_input = self.page._input(increment=False, render_electricity=False)
        restored = calculation_input.calcinations[0]
        self.assertIs(restored.mass_basis, MaterialBasis.DRY)
        self.assertIs(restored.composition_basis, MaterialBasis.DRY)
        self.assertIs(restored.normalized_basis, MaterialBasis.RECEIVED)
        self.assertIs(restored.fixed_carbon_component_kind, MaterialComponentKind.TOTAL_CARBON)
        self.assertTrue(restored.moisture_evidence)
        self.assertTrue(restored.conversion_evidence)
        restored_controls = self.page._material_controls[str(self.page._process_rows["calcination"][0]["controls_key"])]
        self.assertEqual(restored_controls["evidence_reference"].text(), "旧工作区检测报告 2025-01")

    def test_editing_migrated_output_factor_drops_legacy_measured_provenance(self) -> None:
        legacy = self.page._output_electricity_rows[0]
        legacy["id"].setText("old-output-line")
        legacy["amount"].setText("2")
        legacy["measured"].setText("0.6")
        legacy["source"].setText("LAB-OUT-01")
        self.page._migrate_legacy_energy_rows()
        saved_state = self.page._capture_form_state()

        # An untouched restored legacy measurement retains its original provenance.
        self.page._restore_form_state(saved_state)
        unchanged = self.page._exported_electricity()[0].factor
        self.assertIs(unchanged.source_kind, ParameterSourceKind.MEASURED)
        self.assertEqual(unchanged.source_id, "USER-EXPORTED-ELECTRICITY-SOURCE")
        self.assertEqual(unchanged.source_version, "user-input")

        # Switching away from the old measurement path and back makes the value a
        # new V2 user entry, with no stale legacy source identity.
        self.page._restore_form_state(saved_state)
        row = next(item for item in self.page._energy_family_rows["electricity"] if item.kind.currentData() == "exported_electricity")
        row.factor_mode.setCurrentIndex(row.factor_mode.findData("LIBRARY"))
        row.factor_mode.setCurrentIndex(row.factor_mode.findData("MANUAL"))
        changed_mode = self.page._exported_electricity()[0].factor
        self.assertIs(changed_mode.source_kind, ParameterSourceKind.USER_DEFINED)
        self.assertIsNone(changed_mode.source_id)
        self.assertIsNone(changed_mode.source_version)

        # Directly changing the value has the same effect even if the mode remains manual.
        self.page._restore_form_state(saved_state)
        row = next(item for item in self.page._energy_family_rows["electricity"] if item.kind.currentData() == "exported_electricity")
        row.manual_factor.setText("0.7")
        changed_value = self.page._exported_electricity()[0].factor
        self.assertEqual(changed_value.value, Decimal("0.7"))
        self.assertIs(changed_value.source_kind, ParameterSourceKind.USER_DEFINED)
        self.assertIsNone(changed_value.source_id)
        self.assertIsNone(changed_value.source_version)

    def test_legacy_v1_self_consumed_fossil_electricity_keeps_canonical_semantics(self) -> None:
        legacy = self.page._electricity_rows[0]
        legacy.amount.setText("15")
        legacy.acquisition.setCurrentIndex(legacy.acquisition.findData(ElectricityAcquisitionMode.SELF_CONSUMED))
        legacy.attribute.setCurrentIndex(legacy.attribute.findData(ElectricityAttribute.FOSSIL))
        legacy.proof_type.setCurrentIndex(legacy.proof_type.findData(ElectricityProofType.GEC))
        legacy.proof_status.setCurrentIndex(legacy.proof_status.findData(ElectricityProofStatus.VALID))
        self._set_source("CAR-SRC-PURCHASED-ELECTRICITY-001", EmissionSourceStatus.INVOLVED)

        self.page._migrate_legacy_energy_rows()
        saved_state = self.page._capture_form_state()
        self.page._restore_form_state(saved_state)
        restored_input = self.page._input(increment=False, render_electricity=False)
        self.assertEqual(len(restored_input.electricity_details), 1)
        detail = restored_input.electricity_details[0]
        self.assertIs(detail.acquisition_mode, ElectricityAcquisitionMode.SELF_CONSUMED)
        self.assertIs(detail.attribute, ElectricityAttribute.FOSSIL)
        self.assertIs(detail.proof_type, ElectricityProofType.GEC)
        self.assertIs(detail.proof_status, ElectricityProofStatus.VALID)

    def test_legacy_output_electricity_measurement_keeps_measured_provenance(self) -> None:
        row = self.page._output_electricity_rows[0]
        row["id"].setText("old-output-line")
        row["amount"].setText("2")
        row["measured"].setText("0.6")
        row["source"].setText("LAB-OUT-01")
        self._set_source("CAR-SRC-EXPORTED-ELECTRICITY-001", EmissionSourceStatus.INVOLVED)

        self.page._migrate_legacy_energy_rows()
        self.page._restore_form_state(self.page._capture_form_state())
        output = self.page._input(increment=False, render_electricity=False).exported_electricity[0]
        self.assertEqual(output.factor.value, Decimal("0.6"))
        self.assertIs(output.factor.source_kind, ParameterSourceKind.MEASURED)
        self.assertEqual(output.factor.source_id, "USER-EXPORTED-ELECTRICITY-SOURCE")
        self.assertEqual(output.factor.source_version, "user-input")
        self.assertEqual(output.factor.source_location, "企业实测/检测资料编号：LAB-OUT-01")

    def test_search_completers_use_case_insensitive_contains(self) -> None:
        fuel = self.page._fuel_rows[0].fuel_type.completer()
        enterprise = self.page.enterprise_name.completer()
        for completer in (fuel, enterprise):
            self.assertEqual(completer.caseSensitivity(), Qt.CaseSensitivity.CaseInsensitive)
            self.assertEqual(completer.filterMode(), Qt.MatchFlag.MatchContains)

    def test_catalog_fch_can_be_edited_with_explicit_calculated_or_measured_source(self) -> None:
        from packages.standards.carbon_material_input_policy import InputOrigin
        self.enterContext(patch_carbon_factors(*GAS_SCOPES))
        self.page.close()
        self.page = CarbonMaterialAccountingPage(
            catalog_service=CatalogQueryService(SQLiteCatalogRepository(self.catalog_path))
        )
        row = self.page._fuel_rows[0]
        row.fuel_type.setCurrentIndex(row.fuel_type.findData(FuelType.NATURAL_GAS))
        row.activity.setText("10")
        self.assertTrue(row.carbon.isReadOnly())
        self.assertTrue(row.carbon.text())

        for mode, text, expected_kind in (
            ("CALCULATED", "0.03", ParameterSourceKind.CALCULATED),
            ("MEASURED", "0.015", ParameterSourceKind.MEASURED),
        ):
            with self.subTest(mode=mode):
                row.carbon_source.setCurrentIndex(row.carbon_source.findData(mode))
                self.assertFalse(row.carbon.isReadOnly())
                row.carbon.setText(text)
                row.source_reference.setText("企业单位热值含碳量依据")
                value = self.page._fuel()[0]
                self.assertIs(value.origin, InputOrigin.CATALOG)
                self.assertIs(value.fuel_type, FuelType.NATURAL_GAS)
                self.assertEqual(value.carbon_content.value, Decimal(text))
                self.assertIs(value.carbon_content.source_kind, expected_kind)
                self.assertIsNone(value.carbon_content.factor_id)

    def test_custom_carbonate_clears_defaults_and_does_not_claim_chemical_calculation(self) -> None:
        from packages.standards.carbon_material import FGDInput
        from packages.standards.carbon_material_input_policy import InputOrigin
        self.page.close()
        self.page = CarbonMaterialAccountingPage(
            catalog_service=CatalogQueryService(SQLiteCatalogRepository(self.catalog_path))
        )
        unit=self.page._process_rows["fgd"][0]
        unit["reagent_name"].setText("自定义脱硫剂")
        unit["group_amount"].setText("2")
        component=unit["components"][0]
        selector = component["carbonate_type"]
        selector.setEditText("自定义碳酸盐")
        selector.confirm_name(force=True)
        self.assertEqual(component["i"].text(), "90")
        self.assertEqual(component["tr"].text(), "100")
        for field in ("i","tr"):
            self.assertTrue(component[field].isReadOnly())
            self.assertEqual(component[field].text(), "90" if field == "i" else "100")
            source = component[field+"_source"]
            self.assertEqual(source.currentData(), "STANDARD_DEFAULT")
            source.setCurrentIndex(source.findData("MEASURED"))
            self.assertFalse(component[field].isReadOnly())
            self.assertEqual(component[field].text(), "")
        factor_source = component["ef1_source"]
        self.assertEqual(factor_source.currentData(), "MEASURED")
        self.assertEqual(component["ef1"].text(), "")
        self.assertFalse(component["ef1"].isReadOnly())
        component["i"].setText("80")
        component["ef1_source"].setCurrentIndex(component["ef1_source"].findData("MEASURED"))
        component["ef1"].setText("0.5")
        component["tr"].setText("90")
        value=self.page._process("fgd",FGDInput,unit).components[0]
        self.assertEqual(value.origin,InputOrigin.CUSTOM)
        for parameter in (value.carbonate_fraction,value.emission_factor,value.conversion_rate):
            self.assertEqual(parameter.source_kind,ParameterSourceKind.MEASURED)
            self.assertIsNone(parameter.factor_id)

    def test_current_standard_only_exposes_supported_steam_types(self) -> None:
        row=self.page._energy_family_rows["heat"][0]
        visible=[row.heat_kind.itemText(i) for i in range(row.heat_kind.count())
                 if not row.heat_kind.view().isRowHidden(i)]
        self.assertEqual(visible,["饱和蒸汽","过热蒸汽"])
        for i in (2,3):
            self.assertFalse(row.heat_kind.model().item(i).isEnabled())


if __name__ == "__main__":
    unittest.main()
