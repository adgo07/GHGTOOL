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
from hashlib import sha256
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QWidget

from packages.application import CatalogQueryService, ProjectWorkspaceService
from packages.application.carbon_accounting import CarbonAccountingUseCase, create_g06_parameter_resolver
from packages.core import (
    ElectricityAcquisitionMode,
    ElectricityAttribute,
    ElectricityProofStatus,
    ElectricityProofType,
    PeriodType,
)
from packages.persistence import SQLiteCatalogRepository, SQLiteProjectWorkspaceRepository, build_catalog_database
from packages.persistence.in_memory_records import InMemoryRecordRepository
from packages.reference_data import DEFAULT_SOURCE_PATH
from packages.standards.carbon_material import (
    CarbonMaterialCalculator,
    EmissionSourceStatus,
    HeatFactorMode,
    MaterialBasis,
    MaterialComponentKind,
    FuelPath,
    FuelType,
    ParameterSourceKind,
)
from packages.standards.carbon_material_normalization import MaterialDataSource, MaterialRole
from packages.ui.carbon_material_page import CarbonMaterialAccountingPage
from tests.ui_tree_helpers import dispose_test_widget, tree_texts


F01 = "CAR-SRC-FUEL-001"


class AccountingProjectUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])
        # Only immutable catalog data is shared. Projects, records, services and
        # widgets are freshly constructed for every test, including reopen tests.
        cls.catalog_directory = tempfile.TemporaryDirectory()
        cls.catalog_path = build_catalog_database(
            DEFAULT_SOURCE_PATH, Path(cls.catalog_directory.name) / "catalog.sqlite"
        )
        cls.catalog_hash = sha256(cls.catalog_path.read_bytes()).hexdigest()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            if sha256(cls.catalog_path.read_bytes()).hexdigest() != cls.catalog_hash:
                raise AssertionError("共享只读目录夹具被修改")
        finally:
            cls.catalog_directory.cleanup()

    def setUp(self) -> None:
        from tests.carbon_national_fixture import PROJECT_SCOPES, patch_carbon_factors

        self.enterContext(patch_carbon_factors(*PROJECT_SCOPES))
        self.temp_directory = tempfile.TemporaryDirectory()
        root = Path(self.temp_directory.name)
        self.root = root
        self.catalog_service = CatalogQueryService(
            SQLiteCatalogRepository(self.catalog_path), as_of=date(2026, 9, 23)
        )
        self.project_service = ProjectWorkspaceService(
            SQLiteProjectWorkspaceRepository(root / "projects.sqlite")
        )
        self.records = InMemoryRecordRepository()
        self.page = self._new_page()

    def tearDown(self) -> None:
        self.page.close()
        dispose_test_widget(self.page)
        self.application.processEvents()
        self.temp_directory.cleanup()

    def _new_page(self) -> CarbonMaterialAccountingPage:
        calculator = CarbonMaterialCalculator(
            parameter_resolver=create_g06_parameter_resolver(self.catalog_service.repository)
        )
        return CarbonMaterialAccountingPage(
            catalog_service=self.catalog_service,
            record_repository=self.records,
            calculation_use_case=CarbonAccountingUseCase(calculator, self.records),
            project_service=self.project_service,
        )

    def _enable_fuel(self) -> None:
        toggle = self.page.source_directory.enable_buttons["fuel"]
        toggle.click()
        self.assertTrue(self.page._source_is_enabled(F01))

    def _fill_custom_fuel(self, row, activity: str, source_reference: str) -> None:
        row.fuel_type.setEditText("企业自定义燃料")
        row.fuel_type.confirm_name(force=True)
        row.path.setCurrentIndex(row.path.findData(FuelPath.MASS))
        row.carbon_basis.setCurrentIndex(row.carbon_basis.findData("DIRECT"))
        row.activity.setText(activity)
        row.carbon_direct.setText("0.2")
        row.direct_carbon_source.setCurrentIndex(row.direct_carbon_source.findData("MEASURED"))
        row.oxidation.setText("98")
        row.oxidation_source.setCurrentIndex(row.oxidation_source.findData("MEASURED"))
        row.source_reference.setText(source_reference)

    def test_damaged_recovery_marker_opens_carbon_project_read_only(self) -> None:
        self.page.project_name.setText("待恢复炭素项目")
        self.page.enterprise_name.setEditText("已保存企业")
        self.assertTrue(self.page._save_project())
        blocked = self.page._workspace
        with closing(sqlite3.connect(self.root / "projects.sqlite")) as connection:
            connection.execute(
                "INSERT INTO pending_record_links VALUES (?, ?, ?, ?, ?)",
                ("record.bad", blocked.project_id, blocked.active_unit_id, "{", "2026-12-02T00:00:00Z"),
            )
            connection.commit()

        self.assertTrue(self.page.open_project_from_home(blocked.project_id))
        self.assertIn("待恢复炭素项目", self.page.project_recovery_notice.summary.text())
        self.assertFalse(self.page.save_project_button.isEnabled())
        self.assertFalse(self.page.delete_project_button.isEnabled())
        self.assertFalse(self.page.calculate_button.isEnabled())
        self.assertEqual(self.page.enterprise_name.currentText(), "已保存企业")
        self.page.source_directory.activate("fuel")
        self.assertFalse(self.page._source_is_enabled(F01))
        with patch.object(self.page.calculation_use_case, "calculate") as calculate:
            self.page._run_calculation()
            calculate.assert_not_called()
        self.assertFalse(self.page._save_project())

        self.page.start_project_button.click()
        self.assertNotEqual(self.page._workspace.project_id, blocked.project_id)
        self.assertTrue(self.page.save_project_button.isEnabled())
        self.assertTrue(self.page._save_project())
        self.assertEqual(self.project_service.get(blocked.project_id), blocked)

    def test_portable_draft_reopens_incomplete_values_without_widget_state(self) -> None:
        self.page.project_name.setText("可恢复草稿")
        self.page.enterprise_name.setEditText("未完成企业")
        self.page.period_type.setCurrentIndex(3)
        self.page.reporting_fields["boundary_description"].setText("草稿边界")
        fuel = self.page._fuel_rows[0]
        fuel.activity.setText("12.")
        self.assertTrue(self.page._save_project())

        saved = self.project_service.get(self.page._workspace.project_id)
        unit = saved.units[0]
        self.assertIsNone(unit.canonical_input)
        self.assertIsNotNone(unit.portable_draft)
        self.assertNotIn("enterpriseNameInput", str(unit.portable_draft.payload))
        self.assertNotIn("accountingPeriodType", str(unit.portable_draft.payload))
        saved = self.project_service.save(replace(saved, units=(replace(unit, form_state={}),)))

        reopened = self._new_page()
        self.addCleanup(dispose_test_widget, reopened)
        self.assertTrue(reopened.open_project_from_home(saved.project_id))
        self.assertEqual(reopened.enterprise_name.currentText(), "未完成企业")
        self.assertEqual(reopened._period().start.month, 3)
        self.assertEqual(reopened._fuel_rows[0].activity.text(), "12.")
        self.assertEqual(reopened.reporting_fields["boundary_description"].text(), "草稿边界")
        self.assertEqual(self.records.list_all(), ())

    def test_saved_project_selection_preserves_only_real_edit_confirmation(self) -> None:
        older = self.project_service.save(self.project_service.new_workspace("较早手工草稿"))
        newer = self.project_service.save(self.project_service.new_workspace("较新手工草稿"))
        self.page._refresh_saved_projects()
        self.page.saved_projects.setCurrentIndex(self.page.saved_projects.findData(newer.project_id))
        self.assertFalse(self.page._project_dirty)

        with patch("packages.ui.carbon_material_page.QMessageBox.question", return_value=QMessageBox.StandardButton.Cancel) as confirm:
            self.assertTrue(self.page.open_project_from_home(older.project_id))
            confirm.assert_not_called()
            self.assertEqual(self.page._workspace.project_id, older.project_id)
            self.assertFalse(self.page._project_dirty)

            self.page.project_name.setText("真正修改的项目名称")
            self.assertTrue(self.page._project_dirty)
            self.page.open_project_from_home(newer.project_id)
            confirm.assert_called_once()
            self.assertEqual(self.page._workspace.project_id, older.project_id)
            self.assertEqual(self.page.project_name.text(), "真正修改的项目名称")
            self.assertTrue(self.page._project_dirty)

    def test_project_unit_controls_expand_and_expose_save_and_unit_management(self) -> None:
        toggle = self.page.findChild(QPushButton, "projectUnitControlsToggle")
        card = self.page.findChild(QWidget, "projectUnitControlsCard")
        self.assertIsNotNone(toggle)
        self.assertIsNotNone(card)
        assert toggle is not None and card is not None
        self.page.resize(1200, 900)
        self.page.show()
        self.application.processEvents()
        self.assertGreaterEqual(self.page.body_layout.indexOf(toggle), 0)
        self.assertGreaterEqual(self.page.body_layout.indexOf(card), 0)
        self.assertIs(card.parentWidget(), self.page)
        self.assertTrue(card.isHidden())
        toggle.click()
        self.application.processEvents()
        self.assertFalse(card.isHidden())
        self.assertGreater(card.geometry().y(), toggle.geometry().y())
        for object_name in (
            "saveAccountingProjectButton",
            "accountingUnitSelector",
            "manageProcessInstancesButton",
        ):
            control = self.page.findChild(QWidget, object_name)
            self.assertIsNotNone(control, object_name)
            assert control is not None
            self.assertFalse(control.isHidden(), object_name)

    def test_legacy_project_without_carbonate_selection_opens_and_blocks_recalculation(self) -> None:
        self.page.project_name.setText("旧版脱硫项目")
        self.page.enterprise_name.setText("旧项目企业")
        self.page.boundary_confirmed.setChecked(True)
        fgd_status = self.page._source_statuses["CAR-SRC-FGD-001"]
        fgd_status.setCurrentIndex(fgd_status.findData(EmissionSourceStatus.INVOLVED))
        fgd_unit = self.page._process_rows["fgd"][0]
        fgd_unit["group_amount"].setText("10")
        second_component = self.page._add_fgd_component(fgd_unit)
        second_component["cal"].setText("2")
        self.assertTrue(self.page._save_project())

        workspace = self.project_service.get(self.page._workspace.project_id)
        self.assertIsNotNone(workspace)
        assert workspace is not None
        unit = workspace.units[0]
        legacy_state = dict(unit.form_state)
        self.assertIn("fgdCarbonateTypeSelector", legacy_state)
        legacy_state.pop("fgdCarbonateTypeSelector")
        legacy_state["fgd_cal"] = "10"
        legacy_component_ids = legacy_state["process_instances"]["fgd"][0]["component_ids"]
        legacy_instance_id = legacy_state["process_instances"]["fgd"][0]["instance_id"]
        legacy_state[f"fgd_{legacy_instance_id}_{legacy_component_ids[1]}_cal"] = "2"
        legacy_state.pop("fgdGroupAmountInput", None)
        legacy_state.pop("fgdReagentNameInput", None)
        legacy_unit = replace(unit, form_state=legacy_state, portable_draft=None)
        legacy_workspace = replace(workspace, units=(legacy_unit,))
        self.project_service.save(legacy_workspace)

        self.page.close()
        dispose_test_widget(self.page)
        self.application.processEvents()
        self.page = self._new_page()
        saved_index = self.page.saved_projects.findData(workspace.project_id)
        self.assertGreaterEqual(saved_index, 0)
        self.page.saved_projects.setCurrentIndex(saved_index)
        self.page._open_selected_project()

        restored_unit = self.page._process_rows["fgd"][0]
        self.assertEqual(restored_unit["group_amount"].text(), "")
        self.assertTrue(restored_unit["legacy_component_amounts"])
        self.assertFalse(restored_unit["group_amount_row"].isHidden())
        self.assertIsNone(self.page._carbonate_type_selector.currentData())
        self.assertEqual(
            [component["cal"].text() for component in restored_unit["components"]],
            ["10", "2"],
        )
        self.assertEqual(
            [component["ef1"].text() for component in restored_unit["components"]],
            ["", ""],
        )

        self.page._run_calculation()
        validation_text = "\n".join(tree_texts(self.page.validation_list))
        self.assertIn("多组分碳酸盐含量不能沿用单组分缺省值", validation_text)
        self.assertTrue(self.page.result_card.isHidden())
        self.assertEqual(self.records.list_all(), ())

    def test_period_choices_map_to_annual_month_and_custom_domain_periods(self) -> None:
        self.assertIs(self.page._period().period_type, PeriodType.ANNUAL)
        self.assertNotIn("accountingPeriodMonth", self.page._capture_form_state())

        self.page.period_year.setValue(2026)
        self.page.period_type.setCurrentIndex(7)
        monthly = self.page._period()
        self.assertIs(monthly.period_type, PeriodType.MONTHLY)
        self.assertEqual((monthly.start.isoformat(), monthly.end.isoformat()), ("2026-07-01", "2026-07-31"))

        self.page.period_type.setCurrentIndex(13)
        self.page.period_start.setDate(QDate(2026, 3, 14))
        self.page.period_end.setDate(QDate(2026, 8, 22))
        custom = self.page._period()
        self.assertIs(custom.period_type, PeriodType.CUSTOM)
        self.assertEqual((custom.start.isoformat(), custom.end.isoformat()), ("2026-03-14", "2026-08-22"))

    def test_natural_gas_defaults_to_volume_and_displays_units_beside_labels(self) -> None:
        row = self.page._fuel_rows[0]
        row.fuel_type.setCurrentIndex(row.fuel_type.findData(FuelType.NATURAL_GAS))
        row.activity.setText("10")

        self.assertIs(FuelPath(row.path.currentData()), FuelPath.VOLUME)
        self.assertEqual(row.activity_label.text(), "活动数据")
        self.assertEqual(row.activity_unit.text(), "10⁴Nm³")
        self.assertEqual(row.lhv_unit.text(), "GJ/10⁴Nm³")
        self.assertEqual(row.carbon_unit.text(), "tC/GJ")
        self.assertEqual(row.activity.placeholderText(), "例如 1200.00")
        self.assertEqual(Decimal(row.oxidation.text()), Decimal("98.60"))
        self.assertIn("已取得适用低位发热量和国家因子库燃料参数。", row.parameter_summary.text())
        fuel = self.page._fuel()[0]
        self.assertEqual(fuel.carbon_content.parameter_id, "natural_gas_carbon_content")
        self.assertEqual(str(fuel.carbon_content.value), row.carbon.text())
        self.assertEqual(fuel.oxidation_rate.value, Decimal(".986"))

    def test_single_calculation_action_shows_domain_problem_then_creates_record(self) -> None:
        self.page.enterprise_name.setText("燃料预览企业")
        self.page.boundary_confirmed.setChecked(True)
        self._enable_fuel()
        card = self.page._source_cards[F01]
        action = self.page.calculate_button
        self.assertEqual(action.parentWidget().objectName(), "pageHeader")
        self.assertEqual(action.text(), "核算并生成记录")
        self.assertEqual(self.page.findChildren(type(action), "calculateAccountingButton"), [action])
        action.click()
        self.application.processEvents()
        validation_text = "\n".join(tree_texts(self.page.validation_list))
        self.assertIn("活动数据", validation_text)
        self.assertTrue(self.page.result_card.isHidden())
        self.assertEqual(self.records.list_all(), ())

        fuel = self.page._fuel_rows[0]
        fuel.fuel_type.setCurrentIndex(fuel.fuel_type.findText("天然气"))
        fuel.activity.setText("10")
        self.page.calculate_button.click()
        self.application.processEvents()
        self.assertFalse(self.page.result_card.isHidden())
        self.assertFalse(card.check_result_label.text())
        self.assertEqual(len(self.records.list_all()), 1)

    def test_unit_can_be_renamed_and_only_nonfinal_unit_can_be_deleted(self) -> None:
        with (
            patch("packages.ui.carbon_material_page.QInputDialog.getItem", return_value=("生产工序", True)),
            patch("packages.ui.carbon_material_page.QInputDialog.getText", return_value=("石墨化工序", True)),
        ):
            self.page._add_accounting_unit()
        self.assertEqual(len(self.page._workspace.units), 2)
        with patch(
            "packages.ui.carbon_material_page.QInputDialog.getText",
            return_value=("煅烧工序", True),
        ):
            self.page._rename_accounting_unit()
        self.assertEqual(self.page._unit().name, "煅烧工序")
        with patch(
            "packages.ui.carbon_material_page.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            self.page._delete_accounting_unit()
        self.assertEqual(len(self.page._workspace.units), 1)
        self.assertEqual(self.page._unit().name, "全厂")
        with patch("packages.ui.carbon_material_page.QMessageBox.information") as information:
            self.page._delete_accounting_unit()
        information.assert_called_once()
        self.assertEqual(len(self.page._workspace.units), 1)

    def test_close_requires_explicit_save_discard_or_cancel_choice(self) -> None:
        self.page.project_name.setText("关闭提示项目")
        self.page._project_dirty = True
        with patch(
            "packages.ui.carbon_material_page.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Cancel,
        ):
            self.assertFalse(self.page.confirm_project_close())
        self.assertEqual(self.project_service.list_all(), ())

        with patch(
            "packages.ui.carbon_material_page.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Discard,
        ):
            self.assertTrue(self.page.confirm_project_close())
        self.assertEqual(self.project_service.list_all(), ())

        with patch(
            "packages.ui.carbon_material_page.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Save,
        ):
            self.assertTrue(self.page.confirm_project_close())
        self.assertEqual(len(self.project_service.list_all()), 1)
        self.assertFalse(self.page._project_dirty)

    def test_deleting_active_project_resets_input_but_keeps_record_store_separate(self) -> None:
        self.page.project_name.setText("待删除的项目")
        self.page.enterprise_name.setText("不应残留的企业名称")
        self.assertTrue(self.page._save_project())
        deleted_id = self.page._workspace.project_id
        self.assertIsNotNone(self.project_service.get(deleted_id))
        with patch(
            "packages.ui.carbon_material_page.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            self.page._delete_selected_project()
        self.assertIsNone(self.project_service.get(deleted_id))
        self.assertNotEqual(self.page._workspace.project_id, deleted_id)
        self.assertEqual(self.page.enterprise_name.text(), "")
        self.assertFalse(self.page._project_dirty)
        self.assertEqual(self.records.list_all(), ())

    def test_electricity_rows_keep_stable_identity_through_delete_switch_and_reopen(self) -> None:
        self.page.project_name.setText("多条电力项目")
        rows = self.page._energy_family_rows["electricity"]
        middle = self.page._add_unified_energy_row(kind="purchased_electricity", line_id="electricity-b")
        self.page._add_unified_energy_row(kind="purchased_electricity", line_id="electricity-c")
        self.page._remove_unified_energy_row(middle)
        self.page._add_unified_energy_row(kind="purchased_electricity", line_id="electricity-d")
        expected = (
            ("electricity-a", "11", ElectricityAttribute.ORDINARY),
            ("electricity-c", "33", ElectricityAttribute.NONFOSSIL),
            ("electricity-d", "44", "SELF_CONSUMED_EXCLUDED"),
        )
        for row, (line_id, amount, attribute) in zip(rows, expected):
            row.line_id.setText(line_id)
            row.amount.setText(amount)
            row.attribute.setCurrentIndex(row.attribute.findData(attribute))
        row_keys = [row.row_key for row in rows]
        self.assertEqual(len(set(row_keys)), 3)

        toggle = self.page.source_directory.enable_buttons["electricity"]
        toggle.click()
        self.assertEqual(
            [item.detail_id for item in self.page._electricity("enterprise.project", self.page._period())],
            ["electricity-a", "electricity-c"],
        )
        first_unit_id = self.page._unit().unit_id
        with (
            patch("packages.ui.carbon_material_page.QInputDialog.getItem", return_value=("生产工序", True)),
            patch("packages.ui.carbon_material_page.QInputDialog.getText", return_value=("切换测试单元", True)),
        ):
            self.page._add_accounting_unit()
        self.page.unit_selector.setCurrentIndex(self.page.unit_selector.findData(first_unit_id))
        self.assertTrue(self.page._save_project())

        self.page.close()
        dispose_test_widget(self.page)
        self.application.processEvents()
        self.page = self._new_page()
        self.page._open_selected_project()
        first_index = self.page.unit_selector.findData(first_unit_id)
        self.page.unit_selector.setCurrentIndex(first_index)
        rows = self.page._energy_family_rows["electricity"]
        self.assertEqual([row.row_key for row in rows], row_keys)
        actual = tuple(
            (row.line_id.text(), row.amount.text(), row.attribute.currentData())
            for row in rows
        )
        self.assertEqual(actual, expected)
        self.assertEqual(
            [item.detail_id for item in self.page._electricity("enterprise.project", self.page._period())],
            ["electricity-a", "electricity-c"],
        )
    def test_multi_process_and_energy_lines_keep_identity_after_project_reopen(self) -> None:
        self.page.project_name.setText("多实例项目")
        self.page.enterprise_name.setText("多实例企业")
        self.page.boundary_confirmed.setChecked(True)
        calcination_toggle = self.page.source_directory.enable_buttons["calcination"]
        heat_toggle = self.page.source_directory.enable_buttons["heat"]
        electricity_toggle = self.page.source_directory.enable_buttons["electricity"]
        calcination_toggle.click()

        def fill_calcination(row, suffix: str, mass: str) -> tuple[str, str]:
            feed = next(
                item for item in row["materials"]
                if item["role"].currentData() == MaterialRole.CALCINATION_FEED
            )
            feed["role"].setCurrentIndex(feed["role"].findData(MaterialRole.CALCINATION_FEED))
            feed["name"].setText(f"原料{suffix}")
            feed["mass"].setText(mass)
            feed["fixed_carbon"].setText("50")
            feed["volatile_matter"].setText("10")
            product = self.page._add_material_line(row)
            product["role"].setCurrentIndex(product["role"].findData(MaterialRole.CALCINED_PRODUCT))
            product["name"].setText(f"煅后料{suffix}")
            product["mass"].setText("70")
            product["fixed_carbon"].setText("25")
            product["volatile_matter"].setText("2")
            return feed["line_id"], product["line_id"]

        first, = self.page._process_rows["calcination"]
        first_feed, first_product = fill_calcination(first, "甲", "100")
        second = self.page._add_process_row("calcination")
        fill_calcination(second, "乙", "200")
        third = self.page._add_process_row("calcination")
        third_feed, third_product = fill_calcination(third, "丙", "300")
        first_id = str(first["instance_id"])
        third_id = str(third["instance_id"])
        self.page._remove_process_row("calcination", str(second["instance_id"]))

        heat_toggle.click()
        first_heat = self.page._energy_family_rows["heat"][0]
        first_heat.line_id.setText("heat-source-a")
        first_heat.amount.setText("10")
        first_heat.enthalpy_mode.setCurrentIndex(first_heat.enthalpy_mode.findData("MANUAL"))
        first_heat.enthalpy.setText("2800")
        first_heat.heat_factor_mode.setCurrentIndex(first_heat.heat_factor_mode.findData(HeatFactorMode.MEASURED))
        first_heat.measured_heat_factor.setText("0.11")
        first_heat.heat_source.setText("热力实测-A")
        second_heat = self.page._add_unified_energy_row(kind="purchased_heat", line_id="heat-source-b")
        second_heat.amount.setText("20")
        second_heat.enthalpy_mode.setCurrentIndex(second_heat.enthalpy_mode.findData("MANUAL"))
        second_heat.enthalpy.setText("2900")
        second_heat.heat_factor_mode.setCurrentIndex(second_heat.heat_factor_mode.findData(HeatFactorMode.MEASURED))
        second_heat.measured_heat_factor.setText("0.20")
        second_heat.heat_source.setText("热力实测-B")

        electricity_toggle.click()
        first_power = self.page._add_unified_energy_row(kind="exported_electricity", line_id="power-source-a")
        first_power.amount.setText("5")
        first_power.factor_mode.setCurrentIndex(first_power.factor_mode.findData("MANUAL"))
        first_power.manual_factor.setText("0.50")
        first_power.electricity_source.setText("电力实测-A")
        second_power = self.page._add_unified_energy_row(kind="exported_electricity", line_id="power-source-b")
        second_power.amount.setText("8")
        second_power.factor_mode.setCurrentIndex(second_power.factor_mode.findData("MANUAL"))
        second_power.manual_factor.setText("0.25")
        second_power.electricity_source.setText("电力实测-B")
        self.assertTrue(self.page._save_project())
        project_id = self.page._workspace.project_id
        saved_workspace = self.project_service.get(project_id)
        self.assertIsNotNone(saved_workspace)
        assert saved_workspace is not None
        saved_state = saved_workspace.units[0].form_state
        self.assertEqual(
            [item["line_id"] for item in saved_state["energy_rows"] if item["kind"] == "purchased_heat"],
            ["heat-source-a", "heat-source-b"],
        )
        self.assertEqual(
            [item["line_id"] for item in saved_state["energy_rows"] if item["kind"] == "exported_electricity"],
            ["power-source-a", "power-source-b"],
        )

        self.page.close()
        dispose_test_widget(self.page)
        self.application.processEvents()
        self.page = self._new_page()
        saved_index = self.page.saved_projects.findData(project_id)
        self.assertGreaterEqual(saved_index, 0)
        self.page.saved_projects.setCurrentIndex(saved_index)
        self.page._open_selected_project()

        restored_processes = self.page._process_rows["calcination"]
        self.assertEqual([str(row["instance_id"]) for row in restored_processes], [first_id, third_id])
        self.assertEqual(
            [row["materials"][0]["line_id"] for row in restored_processes],
            [first_feed, third_feed],
        )
        self.assertEqual(
            [row["materials"][0]["mass"].text() for row in restored_processes], ["100", "300"]
        )
        domain_input = self.page._input()
        self.assertEqual([item.instance_id for item in domain_input.calcinations], [first_id, third_id])
        self.assertEqual(
            [item.material_rows[0].line_id for item in domain_input.calcinations], [first_feed, third_feed]
        )
        self.assertEqual([item.line_id for item in domain_input.purchased_heat], ["heat-source-a", "heat-source-b"])
        self.assertEqual([str(item.factor.value) for item in domain_input.purchased_heat], ["0.11", "0.20"])
        self.assertEqual([item.line_id for item in domain_input.exported_electricity], ["power-source-a", "power-source-b"])
        self.assertEqual([str(item.factor.value) for item in domain_input.exported_electricity], ["0.50", "0.25"])
        self.assertEqual(self.page._add_process_row("calcination")["instance_id"], "calcination-4")
    def test_legacy_dry_material_basis_and_evidence_round_trip_project_to_record(self) -> None:
        self.page.project_name.setText("历史干基项目")
        self.page.enterprise_name.setText("历史干基企业")
        self.page.boundary_confirmed.setChecked(True)
        self.page._source_statuses["CAR-SRC-CALCINATION-001"].setCurrentIndex(
            self.page._source_statuses["CAR-SRC-CALCINATION-001"].findData(EmissionSourceStatus.INVOLVED)
        )
        process_row = self.page._process_rows["calcination"][0]
        feed = next(
            item for item in process_row["materials"]
            if item["role"].currentData() == MaterialRole.CALCINATION_FEED
        )
        product = self.page._add_material_line(process_row)
        for material, role, name, mass, fixed, volatile in (
            (feed, MaterialRole.CALCINATION_FEED, "历史干基原料", "120", "82", "8"),
            (product, MaterialRole.CALCINED_PRODUCT, "历史干基产品", "100", "95", "2"),
        ):
            material["role"].setCurrentIndex(material["role"].findData(role))
            for field, value in (("name", name), ("mass", mass), ("fixed_carbon", fixed), ("volatile_matter", volatile)):
                material[field].setText(value)
        # Construct a historical persisted-source fixture; ordinary switches now
        # keep independent source drafts and must not relabel an existing value.
        self.page._restoring_workspace = True
        self.page._material_execution_version = "MATERIAL_V1"
        feed["fixed_carbon_source"].setCurrentIndex(
            feed["fixed_carbon_source"].findData(MaterialDataSource.CHEMICAL_CALCULATION)
        )
        product["volatile_matter_source"].setCurrentIndex(
            product["volatile_matter_source"].findData(MaterialDataSource.CHEMICAL_CALCULATION)
        )
        self.page._restoring_workspace = False
        feed_id, product_id = feed["line_id"], product["line_id"]
        controls = self.page._material_controls["calcination"]
        for field, value in (
            ("mass_basis", MaterialBasis.DRY),
            ("composition_basis", MaterialBasis.DRY),
            ("normalized_basis", MaterialBasis.RECEIVED),
            ("fixed_carbon_component_kind", MaterialComponentKind.FIXED_CARBON),
            ("volatile_matter_component_kind", MaterialComponentKind.VOLATILE_MATTER),
        ):
            controls[field].setCurrentIndex(controls[field].findData(value))
        controls["moisture_evidence"].setChecked(True)
        controls["conversion_evidence"].setChecked(True)
        controls["evidence_reference"].setText("旧项目水分及换算依据记录")

        self.assertTrue(self.page._save_project())
        project_id = self.page._workspace.project_id
        saved = self.project_service.get(project_id)
        self.assertIsNotNone(saved)
        assert saved is not None
        saved_state = saved.units[0].form_state
        self.assertEqual(saved_state[controls["mass_basis"].objectName()], controls["mass_basis"].currentIndex())
        self.assertEqual(saved_state[controls["composition_basis"].objectName()], controls["composition_basis"].currentIndex())
        self.assertEqual(saved_state[controls["normalized_basis"].objectName()], controls["normalized_basis"].currentIndex())
        self.assertEqual(saved_state[controls["fixed_carbon_component_kind"].objectName()], controls["fixed_carbon_component_kind"].currentIndex())
        self.assertEqual(saved_state[controls["volatile_matter_component_kind"].objectName()], controls["volatile_matter_component_kind"].currentIndex())
        self.assertEqual(saved_state[feed["fixed_carbon_source"].objectName()], feed["fixed_carbon_source"].currentIndex())
        self.assertEqual(saved_state[product["volatile_matter_source"].objectName()], product["volatile_matter_source"].currentIndex())
        self.assertEqual(saved_state[controls["moisture_evidence"].objectName()], True)
        self.assertEqual(saved_state[controls["conversion_evidence"].objectName()], True)
        self.assertEqual(saved_state[controls["evidence_reference"].objectName()], "旧项目水分及换算依据记录")

        self.page.close()
        dispose_test_widget(self.page)
        self.application.processEvents()
        self.page = self._new_page()
        saved_index = self.page.saved_projects.findData(project_id)
        self.assertGreaterEqual(saved_index, 0)
        self.page.saved_projects.setCurrentIndex(saved_index)
        self.page._open_selected_project()

        reopened_controls = self.page._material_controls["calcination"]
        self.assertFalse(self.page.material_rules_upgrade.isHidden())
        self.assertEqual(
            self.page.findChildren(type(self.page.material_rules_upgrade), "upgradeMaterialRulesButton"),
            [self.page.material_rules_upgrade],
        )
        self.assertEqual(reopened_controls["mass_basis"].currentData(), MaterialBasis.DRY)
        self.assertEqual(reopened_controls["composition_basis"].currentData(), MaterialBasis.DRY)
        self.assertEqual(reopened_controls["normalized_basis"].currentData(), MaterialBasis.RECEIVED)
        self.assertEqual(reopened_controls["fixed_carbon_component_kind"].currentData(), MaterialComponentKind.FIXED_CARBON)
        self.assertEqual(reopened_controls["volatile_matter_component_kind"].currentData(), MaterialComponentKind.VOLATILE_MATTER)
        self.assertTrue(reopened_controls["moisture_evidence"].isChecked())
        self.assertTrue(reopened_controls["conversion_evidence"].isChecked())
        self.assertEqual(reopened_controls["evidence_reference"].text(), "旧项目水分及换算依据记录")

        historical_process = self.page._input().calcinations[0]
        self.assertIs(historical_process.mass_basis, MaterialBasis.DRY)
        self.assertIs(historical_process.composition_basis, MaterialBasis.DRY)
        self.assertIs(historical_process.normalized_basis, MaterialBasis.RECEIVED)
        self.assertTrue(historical_process.moisture_evidence)
        self.assertTrue(historical_process.conversion_evidence)
        self.assertEqual([line.line_id for line in historical_process.material_rows], [feed_id, product_id])
        self.assertEqual(
            [(line.name, str(line.mass_t), str(line.fixed_carbon_percent), str(line.volatile_matter_percent),
              line.fixed_carbon_source, line.volatile_matter_source)
             for line in historical_process.material_rows],
            [("历史干基原料", "120", "82", "8", MaterialDataSource.CHEMICAL_CALCULATION, MaterialDataSource.MEASURED),
             ("历史干基产品", "100", "95", "2", MaterialDataSource.MEASURED, MaterialDataSource.CHEMICAL_CALCULATION)],
        )

        self.page._run_calculation()
        validation_text = "\n".join(tree_texts(self.page.validation_list))
        self.assertIn("升级旧版物料录入规则", validation_text)
        self.assertTrue(self.page.result_card.isHidden())
        self.assertEqual(self.records.list_all(), ())

        reopened_row = self.page._process_rows["calcination"][0]
        reopened_materials = {item["line_id"]: item for item in reopened_row["materials"]}
        for line_id, value_field, source_field, value in (
            (feed_id, "fixed_carbon", "fixed_carbon_source", "82"),
            (product_id, "volatile_matter", "volatile_matter_source", "2"),
        ):
            material = reopened_materials[line_id]
            source = material[source_field]
            value_input = material[value_field]
            self.assertEqual(source.currentData(), MaterialDataSource.CHEMICAL_CALCULATION.value)
            source.setCurrentIndex(source.findData(MaterialDataSource.MEASURED))
            self.assertEqual(value_input.text(), "")
            value_input.setText(value)

        confirmed_input = self.page._input()
        canonical_process = confirmed_input.calcinations[0]
        self.assertEqual(
            [(line.line_id, line.fixed_carbon_source, line.volatile_matter_source)
             for line in canonical_process.material_rows],
            [(feed_id, MaterialDataSource.MEASURED, MaterialDataSource.MEASURED),
             (product_id, MaterialDataSource.MEASURED, MaterialDataSource.MEASURED)],
        )
        self.page._run_calculation()
        records = self.records.list_all()
        self.assertEqual(len(records), 1, tree_texts(self.page.validation_list))
        record = records[0]
        raw = self.records.get_raw_input_snapshot(record.record_id)
        self.assertIsNotNone(raw)
        assert raw is not None
        record_process = raw["calcinations"][0]
        self.assertEqual(record_process["mass_basis"], canonical_process.mass_basis.value)
        self.assertEqual(record_process["composition_basis"], canonical_process.composition_basis.value)
        self.assertEqual(record_process["normalized_basis"], canonical_process.normalized_basis.value)
        self.assertEqual(record_process["moisture_evidence"], canonical_process.moisture_evidence)
        self.assertEqual(record_process["conversion_evidence"], canonical_process.conversion_evidence)
        self.assertEqual(record_process["fixed_carbon_component_kind"], canonical_process.fixed_carbon_component_kind.value)
        self.assertEqual(record_process["volatile_matter_component_kind"], canonical_process.volatile_matter_component_kind.value)
        self.assertEqual(
            [(line["line_id"], line["name"], line["mass_t"], line["fixed_carbon_percent"], line["volatile_matter_percent"],
              line["fixed_carbon_source"], line["volatile_matter_source"])
             for line in record_process["material_rows"]],
            [(line.line_id, line.name, str(line.mass_t), str(line.fixed_carbon_percent), str(line.volatile_matter_percent),
              line.fixed_carbon_source.value, line.volatile_matter_source.value)
             for line in canonical_process.material_rows],
        )
        reopened_materials[feed_id]["fixed_carbon"].setText("83")
        self.assertEqual(self.records.get_raw_input_snapshot(record.record_id), raw)

    def test_material_rows_keep_values_after_project_reopen(self) -> None:
        self.page.project_name.setText("多物料项目")
        self.page.enterprise_name.setText("多物料企业")
        self.page._source_statuses["CAR-SRC-CALCINATION-001"].setCurrentIndex(
            self.page._source_statuses["CAR-SRC-CALCINATION-001"].findData(EmissionSourceStatus.INVOLVED)
        )
        process_row = self.page._process_rows["calcination"][0]
        feed = next(
            item for item in process_row["materials"]
            if item["role"].currentData() == MaterialRole.CALCINATION_FEED
        )
        feed["name"].setText("原料甲")
        feed["mass"].setText("120")
        feed["fixed_carbon"].setText("82")
        feed["volatile_matter"].setText("8")
        product = self.page._add_material_line(process_row)
        product["role"].setCurrentIndex(product["role"].findData(MaterialRole.CALCINED_PRODUCT))
        product["name"].setText("煅后料甲")
        product["mass"].setText("100")
        product["fixed_carbon"].setText("95")
        product["volatile_matter"].setText("2")
        feed_id = feed["line_id"]
        product_id = product["line_id"]
        expected_material_ids = [item["line_id"] for item in process_row["materials"]]

        self.assertTrue(self.page._save_project())
        project_id = self.page._workspace.project_id
        saved = self.project_service.get(project_id)
        self.assertIsNotNone(saved)
        assert saved is not None
        saved_processes = saved.units[0].form_state["process_instances"]
        saved_material_ids = saved_processes["calcination"][0]["material_ids"]
        self.assertEqual(saved_material_ids, expected_material_ids)

        self.page.close()
        dispose_test_widget(self.page)
        self.application.processEvents()
        self.page = self._new_page()
        saved_index = self.page.saved_projects.findData(project_id)
        self.assertGreaterEqual(saved_index, 0)
        self.page.saved_projects.setCurrentIndex(saved_index)
        self.page._open_selected_project()

        restored = self.page._process_rows["calcination"][0]["materials"]
        self.assertEqual([row["line_id"] for row in restored], saved_material_ids)
        restored_by_id = {row["line_id"]: row for row in restored}
        self.assertEqual(restored_by_id[feed_id]["name"].text(), "原料甲")
        self.assertEqual(restored_by_id[feed_id]["mass"].text(), "120")
        self.assertEqual(restored_by_id[product_id]["name"].text(), "煅后料甲")
        normalized = self.page._input().calcinations[0]
        self.assertEqual([line.line_id for line in normalized.material_rows], [feed_id, product_id])

    def test_report_data_and_reusable_evidence_restore_from_project_form_state(self) -> None:
        self.page.project_name.setText("报告资料恢复项目")
        self.page.enterprise_name.setText("报告资料企业")
        self.page.boundary_confirmed.setChecked(True)
        self.page.report_data_toggle.setChecked(True)
        self.page.reporting_fields["industry"].setText("炭素材料制造")
        self.page.reporting_fields["social_credit_code"].setText("913300000000000000")
        self.page.activity_evidence_fields["source_reference"].setText("燃料台账第2页")
        self.page.activity_evidence_fields["monitoring_method"].setText("连续计量")
        self.page.activity_evidence_sources[F01].setChecked(True)
        self.page.factor_evidence_fields["source_reference"].setText("燃料检测报告第4页")
        self.page.factor_evidence_fields["testing_method"].setText("实验室检测")
        self.page.factor_evidence_sources[F01].setChecked(True)
        self.assertTrue(self.page._save_project())
        project_id = self.page._workspace.project_id

        self.page.close()
        dispose_test_widget(self.page)
        self.application.processEvents()
        self.page = self._new_page()
        saved_index = self.page.saved_projects.findData(project_id)
        self.assertGreaterEqual(saved_index, 0)
        self.page.saved_projects.setCurrentIndex(saved_index)
        self.page._open_selected_project()

        self.assertTrue(self.page.report_data_toggle.isChecked())
        self.assertEqual(self.page.reporting_fields["social_credit_code"].text(), "913300000000000000")
        self.assertEqual(self.page.activity_evidence_fields["source_reference"].text(), "燃料台账第2页")
        self.assertTrue(self.page.activity_evidence_sources[F01].isChecked())
        input_value = self.page._input()
        self.assertEqual(input_value.reporting_data.industry, "炭素材料制造")
        self.assertEqual(input_value.reporting_data.activity_evidence[0].source_reference, "燃料台账第2页")
        self.assertEqual(input_value.reporting_data.measured_factor_evidence[0].testing_method, "实验室检测")
        self.assertEqual(input_value.reporting_data.activity_evidence[0].source_ids, (F01,))

    def test_legacy_singleton_project_and_v1_fingerprint_migrate_without_stale_result(self) -> None:
        self.page.project_name.setText("旧版单过程项目")
        self.page.enterprise_name.setText("旧版单过程企业")
        self.page.boundary_confirmed.setChecked(True)
        self.page._source_statuses["CAR-SRC-CALCINATION-001"].setCurrentIndex(
            self.page._source_statuses["CAR-SRC-CALCINATION-001"].findData(EmissionSourceStatus.INVOLVED)
        )
        for field, value in {
            "gc": "100", "wfc": "0.008", "cc": "70", "ucc": "5", "du": "1",
            "wfc_c": "0.002", "wvar": "0.10", "wvar_c": "0.02",
        }.items():
            self.page._fields[f"calcination.{field}"].setText(value)
        self.page._run_calculation()
        self.assertEqual(len(self.records.list_all()), 1)
        historical_record = self.records.list_all()[0]
        historical_result = self.page._unit().result_snapshot
        self.assertIsNotNone(historical_result)
        self.assertIn("CAR-FML-CALCINATION-001", historical_result["trace_details"])

        workspace = self.project_service.get(self.page._workspace.project_id)
        self.assertIsNotNone(workspace)
        assert workspace is not None
        unit = workspace.units[0]
        legacy_state = dict(unit.form_state, accountingSourceNavigation=2)
        for key in (
            "business_fingerprint_version", "process_instances",
            "exported_electricity_line_ids", "heat_line_ids",
            "calcination_carbonOutputIncludedInInput", "baking_carbonOutputIncludedInInput",
            "graphitization_furnaceLossIncluded", "exportedElectricityFactorSelector",
            "exportedElectricityMeasuredFactor", "exportedElectricityFactorSource",
            "exportedHeatFactorSelector", "exportedHeatFactorReasonInput",
            "exportedHeatMeasuredFactorInput", "exportedHeatFactorSourceReferenceInput",
        ):
            legacy_state.pop(key, None)
        legacy_fingerprint = self.page._fingerprint_state(legacy_state)
        legacy_unit = replace(unit, form_state=legacy_state, portable_draft=None, input_fingerprint=legacy_fingerprint)
        self.project_service.save(replace(workspace, units=(legacy_unit,)))
        project_id = workspace.project_id

        self.page.close()
        dispose_test_widget(self.page)
        self.application.processEvents()
        self.page = self._new_page()
        saved_index = self.page.saved_projects.findData(project_id)
        self.assertGreaterEqual(saved_index, 0)
        self.page.saved_projects.setCurrentIndex(saved_index)
        self.page._open_selected_project()

        restored_input = self.page._input()
        self.assertEqual(len(restored_input.calcinations), 1)
        self.assertEqual(str(restored_input.calcinations[0].gc.value), "100")
        self.assertNotEqual(self.page._unit().input_fingerprint, legacy_fingerprint)
        self.assertEqual(self.page._unit().result_snapshot, historical_result)
        self.assertIn("上次核算结果", self.page.unit_result_summary.text())
        self.assertFalse(self.page.result_card.isHidden())
        self.assertEqual(self.records.list_all(), (historical_record,))

    def test_project_can_be_saved_and_reopened_without_enterprise_name(self) -> None:
        self.page.project_name.setText("无企业名称项目")
        self.page.enterprise_name.clear()
        self.page._process_rows["fgd"][0]["reagent_name"].setText("石灰石甲")
        self.assertTrue(self.page._save_project())
        project_id = self.page._workspace.project_id
        saved = self.project_service.get(project_id)
        self.assertIsNotNone(saved)
        assert saved is not None
        self.assertEqual(saved.units[0].form_state.get("enterpriseNameInput"), "")

        self.page.close()
        dispose_test_widget(self.page)
        self.application.processEvents()
        self.page = self._new_page()
        self.page.saved_projects.setCurrentIndex(self.page.saved_projects.findData(project_id))
        self.page._open_selected_project()
        self.assertEqual(self.page.enterprise_name.text(), "")
        self.assertEqual(self.page._process_rows["fgd"][0]["reagent_name"].text(), "石灰石甲")

    def test_measured_fuel_values_use_explicit_source_selection_and_remain_stable(self) -> None:
        self.page.project_name.setText("实测参数来源项目")
        row = self.page._fuel_rows[0]
        row.fuel_type.setEditText("企业实测混合燃料")
        row.fuel_type.confirm_name(force=True)
        row.path.setCurrentIndex(row.path.findData(FuelPath.MASS))
        row.carbon_basis.setCurrentIndex(row.carbon_basis.findData("DIRECT"))
        row.carbon_direct.setText("0.2")
        row.direct_carbon_source.setCurrentIndex(row.direct_carbon_source.findData("MEASURED"))
        row.activity.setText("10")
        row.oxidation.setText("98")
        row.oxidation_source.setCurrentIndex(row.oxidation_source.findData("MEASURED"))
        row.source_reference.setText("企业检测报告-EQUAL-01")
        before_row_key = row.row_key
        before = self.page._fuel()[0]
        self.assertIs(before.carbon_content.source_kind, ParameterSourceKind.MEASURED)
        self.assertIs(before.oxidation_rate.source_kind, ParameterSourceKind.MEASURED)
        saved_fuel_state = self.page._capture_form_state()["fuel_rows"][0]
        self.assertEqual(saved_fuel_state["carbon_direct"], "0.2")
        self.assertEqual(saved_fuel_state["oxidation"], "98")
        self.assertEqual(saved_fuel_state["carbon_basis"], row.carbon_basis.currentIndex())
        self.assertTrue(self.page._save_project())

        self.page.close()
        dispose_test_widget(self.page)
        self.application.processEvents()
        self.page = self._new_page()
        self.page._open_selected_project()
        restored_row = self.page._fuel_rows[0]
        after = self.page._fuel()[0]
        self.assertEqual(restored_row.row_key, before_row_key)
        self.assertEqual(restored_row.source_reference.text(), "企业检测报告-EQUAL-01")
        restored_fuel_state = self.page._capture_form_state()["fuel_rows"][0]
        self.assertEqual(restored_fuel_state["carbon_direct"], "0.2")
        self.assertEqual(restored_fuel_state["oxidation"], "98")
        self.assertEqual(after.carbon_content.parameter_id, before.carbon_content.parameter_id)
        self.assertEqual(after.oxidation_rate.parameter_id, before.oxidation_rate.parameter_id)
        self.assertIs(after.carbon_content.source_kind, ParameterSourceKind.MEASURED)
        self.assertIs(after.oxidation_rate.source_kind, ParameterSourceKind.MEASURED)

    def test_changed_input_marks_result_stale_after_switch_save_and_reopen(self) -> None:
        self.page.project_name.setText("结果过期项目")
        self.page.enterprise_name.setText("结果过期企业")
        self.page.boundary_confirmed.setChecked(True)
        self._enable_fuel()
        fuel = self.page._fuel_rows[0]
        self._fill_custom_fuel(fuel, "10", "结果过期检测报告")
        self.page._run_calculation()
        self.assertEqual(len(self.records.list_all()), 1)
        first_unit_id = self.page._unit().unit_id
        persisted = self.project_service.get(self.page._workspace.project_id)
        self.assertIsNotNone(persisted)
        assert persisted is not None
        self.assertEqual(persisted.units[0].record_ids, (self.records.list_all()[0].record_id,))

        fuel.activity.setText("12")
        self.assertIn("上次核算结果已过期", self.page.unit_result_summary.text())
        with (
            patch("packages.ui.carbon_material_page.QInputDialog.getItem", return_value=("生产工序", True)),
            patch("packages.ui.carbon_material_page.QInputDialog.getText", return_value=("过期状态切换单元", True)),
        ):
            self.page._add_accounting_unit()
        self.page.unit_selector.setCurrentIndex(self.page.unit_selector.findData(first_unit_id))
        self.assertIn("上次核算结果已过期", self.page.unit_result_summary.text())
        self.assertTrue(self.page._save_project())

        self.page.close()
        dispose_test_widget(self.page)
        self.application.processEvents()
        self.page = self._new_page()
        self.page._open_selected_project()
        self.page.unit_selector.setCurrentIndex(self.page.unit_selector.findData(first_unit_id))
        self.assertIn("上次核算结果已过期", self.page.unit_result_summary.text())
        self.assertTrue(self.page.result_card.isHidden())

    def test_report_only_change_keeps_calculation_result_and_new_record_freezes_updated_details(self) -> None:
        self.page.project_name.setText("报告资料变化项目")
        self.page.enterprise_name.setText("报告资料变化企业")
        self.page.boundary_confirmed.setChecked(True)
        self._enable_fuel()
        fuel = self.page._fuel_rows[0]
        self._fill_custom_fuel(fuel, "10", "报告资料变化测试燃料实测报告")
        self.page.reporting_fields["industry"].setText("首次填写行业")
        self.page._run_calculation()
        first_record = self.records.list_all()[0]
        first_result = self.page._unit().result_snapshot
        first_total = first_record.calculation_result.total_amount
        first_reporting = self.records.get_reporting_snapshot(first_record.record_id)
        self.assertEqual(first_reporting["industry"], "首次填写行业")

        self.page.reporting_fields["industry"].setText("更新后的行业信息")
        self.assertFalse(self.page._calculation_result_is_stale(self.page._unit()))
        self.assertFalse(self.page.result_card.isHidden())
        self.assertIn("上次核算结果", self.page.unit_result_summary.text())
        self.assertIn("报告资料已修改", self.page.report_changes_status.text())
        self.assertEqual(self.page._unit().result_snapshot["total"], first_result["total"])
        self.assertEqual(self.records.list_all(), (first_record,))

        self.assertTrue(self.page._save_project())
        self.page._run_calculation()
        records = self.records.list_all()
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0].calculation_result.total_amount, first_total)
        self.assertEqual(self.records.get_reporting_snapshot(first_record.record_id)["industry"], "首次填写行业")
        self.assertEqual(self.records.get_reporting_snapshot(records[1].record_id)["industry"], "更新后的行业信息")

    def test_record_link_save_does_not_persist_other_units_unfinished_input(self) -> None:
        self.page.project_name.setText("关联最小保存项目")
        first_unit_id = self.page._unit().unit_id
        with (
            patch("packages.ui.carbon_material_page.QInputDialog.getItem", return_value=("生产工序", True)),
            patch("packages.ui.carbon_material_page.QInputDialog.getText", return_value=("未完成单元", True)),
        ):
            self.page._add_accounting_unit()
        second_unit_id = self.page._unit().unit_id
        self.assertTrue(self.page._save_project())
        self.page.enterprise_name.setText("不得静默保存的未完成输入")
        self.page.unit_selector.setCurrentIndex(self.page.unit_selector.findData(first_unit_id))

        self.page.enterprise_name.setText("已完成核算企业")
        self.page.boundary_confirmed.setChecked(True)
        self._enable_fuel()
        fuel = self.page._fuel_rows[0]
        self._fill_custom_fuel(fuel, "10", "完成单元检测报告")
        self.page._run_calculation()
        self.assertEqual(len(self.records.list_all()), 1)

        persisted = self.project_service.get(self.page._workspace.project_id)
        self.assertIsNotNone(persisted)
        assert persisted is not None
        first = next(unit for unit in persisted.units if unit.unit_id == first_unit_id)
        second = next(unit for unit in persisted.units if unit.unit_id == second_unit_id)
        self.assertEqual(first.record_ids, (self.records.list_all()[0].record_id,))
        self.assertNotEqual(
            second.form_state.get("enterpriseNameInput"),
            "不得静默保存的未完成输入",
        )
        self.assertTrue(self.page._project_dirty)

    def test_corrupt_project_json_shows_safe_error_on_open_and_page_startup(self) -> None:
        self.page.project_name.setText("损坏项目提示")
        self.assertTrue(self.page._save_project())
        project_id = self.page._workspace.project_id
        connection = sqlite3.connect(self.root / "projects.sqlite")
        try:
            connection.execute(
                "UPDATE accounting_units SET form_state_json=? WHERE project_id=?",
                ("{broken-json", project_id),
            )
            connection.commit()
        finally:
            connection.close()

        with patch("packages.ui.carbon_material_page.QMessageBox.critical") as critical:
            self.assertFalse(self.page._open_selected_project())
        critical.assert_called_once()
        self.assertIn("打开项目失败", self.page.project_save_status.text())

        self.page.close()
        dispose_test_widget(self.page)
        self.application.processEvents()
        with patch("packages.ui.carbon_material_page.QMessageBox.critical") as critical:
            self.page = self._new_page()
        critical.assert_called_once()
        self.assertEqual(self.page.saved_projects.count(), 0)
        self.assertIn("项目数据格式异常", self.page.project_save_status.text())
        with patch("packages.ui.carbon_material_page.QMessageBox.critical"):
            self.assertFalse(self.page.open_project_from_home(project_id))
        self.assertIn("读取已保存项目失败", self.page.project_save_status.text())

    def test_project_list_does_not_hide_programming_errors(self) -> None:
        with patch.object(self.page.project_service, "list_all", side_effect=AttributeError("bug")):
            with self.assertRaises(AttributeError):
                self.page._refresh_saved_projects()

    def test_multiple_fuels_and_unit_results_restore_independently_after_reopen(self) -> None:
        self.page.project_name.setText("多单元燃料企业")
        self.page.enterprise_name.setText("多单元燃料企业")
        self.page.boundary_confirmed.setChecked(True)
        self.page.period_year.setValue(2026)
        self.page.period_type.setCurrentIndex(2)
        self._enable_fuel()

        first = self.page._fuel_rows[0]
        first.fuel_type.setCurrentIndex(first.fuel_type.findData(FuelType.DIESEL))
        first.path.setCurrentIndex(first.path.findData(FuelPath.MASS))
        first.activity.setText("10")

        self.page.add_fuel_button.click()
        middle = self.page._fuel_rows[1]
        middle.fuel_type.setCurrentIndex(middle.fuel_type.findData(FuelType.COAL))
        middle.path.setCurrentIndex(middle.path.findData(FuelPath.MASS))
        middle.custom_name.setText("其他煤种")
        middle.activity.setText("3")
        middle.lower_heating_value.setText("20")
        middle.carbon.setText("0.7")
        middle.oxidation.setText("95")
        middle.source_reference.setText("煤质检测报告-02")
        for combo in (middle.lhv_source, middle.carbon_source, middle.oxidation_source):
            combo.setCurrentIndex(combo.findData("MEASURED"))

        self.page.add_fuel_button.click()
        last = self.page._fuel_rows[2]
        last.fuel_type.setCurrentIndex(last.fuel_type.findData(FuelType.COKE_OVEN_GAS))
        last.path.setCurrentIndex(last.path.findData(FuelPath.VOLUME))
        last.activity.setText("4")
        middle.remove_button.click()
        self.assertEqual(len(self.page._fuel_rows), 2)
        self.assertEqual([row.activity.text() for row in self.page._fuel_rows], ["10", "4"])
        fuel_inputs = self.page._fuel()
        self.assertEqual([fuel.fuel_type for fuel in fuel_inputs], [FuelType.DIESEL, FuelType.COKE_OVEN_GAS])
        self.assertEqual(len({fuel.fuel_id for fuel in fuel_inputs}), 2)

        first_period = self.page._period()
        self.page._run_calculation()
        self.assertFalse(self.page.result_card.isHidden())
        self.assertEqual(len(self.records.list_all()), 1)
        first_unit_id = self.page._unit().unit_id
        first_result = self.page._unit().result_snapshot
        self.assertIsNotNone(first_result)

        with (
            patch("packages.ui.carbon_material_page.QInputDialog.getItem", return_value=("生产工序", True)),
            patch("packages.ui.carbon_material_page.QInputDialog.getText", return_value=("石墨化工序", True)),
        ):
            self.page._add_accounting_unit()
        self.assertNotEqual(self.page._unit().unit_id, first_unit_id)
        self.page.enterprise_name.setText("多单元燃料企业")
        self.page.boundary_confirmed.setChecked(True)
        self.page.period_year.setValue(2026)
        self.page.period_type.setCurrentIndex(13)
        self.page.period_start.setDate(QDate(2026, 3, 14))
        self.assertEqual(
            [combo.currentData() for combo in (self.page._fuel_rows[0].lhv_source, self.page._fuel_rows[0].carbon_source, self.page._fuel_rows[0].oxidation_source)],
            ["STANDARD_DEFAULT", "STANDARD_DEFAULT", "STANDARD_DEFAULT"],
        )
        self.page.period_end.setDate(QDate(2026, 8, 22))
        self._enable_fuel()
        second_fuel = self.page._fuel_rows[0]
        second_fuel.fuel_type.setCurrentIndex(second_fuel.fuel_type.findData(FuelType.DIESEL))
        second_fuel.path.setCurrentIndex(second_fuel.path.findData(FuelPath.MASS))
        second_fuel.activity.setText("1")
        self.page._run_calculation()
        self.assertFalse(
            self.page.result_card.isHidden(),
            tree_texts(self.page.validation_list),
        )
        self.assertEqual(len(self.records.list_all()), 2)
        second_unit_id = self.page._unit().unit_id
        second_result = self.page._unit().result_snapshot
        self.assertIsNotNone(second_result)
        self.assertNotEqual(first_result["total"], second_result["total"])

        self.assertTrue(self.page._save_project())
        persisted = self.project_service.get(self.page._workspace.project_id)
        self.assertIsNotNone(persisted)
        assert persisted is not None
        self.assertEqual(persisted.active_unit_id, second_unit_id)
        self.assertEqual(len(persisted.units), 2)
        first_saved = next(unit for unit in persisted.units if unit.unit_id == first_unit_id)
        self.assertEqual(first_saved.result_snapshot, first_result)
        self.assertEqual(len(first_saved.form_state["fuel_rows"]), 2)

        self.page.close()
        dispose_test_widget(self.page)
        self.application.processEvents()
        reopened = self._new_page()
        self.addCleanup(dispose_test_widget, reopened)
        self.page = reopened
        self.assertEqual(self.page.saved_projects.count(), 1)
        self.page._open_selected_project()
        self.assertEqual(self.page._unit().unit_id, second_unit_id)
        self.assertIs(self.page._period().period_type, PeriodType.CUSTOM)
        self.assertEqual(self.page._period().start.isoformat(), "2026-03-14")
        self.assertEqual(self.page._period().end.isoformat(), "2026-08-22")
        self.assertFalse(self.page.result_card.isHidden())
        self.assertEqual(self.page._unit().result_snapshot, second_result)

        first_index = self.page.unit_selector.findData(first_unit_id)
        self.page.unit_selector.setCurrentIndex(first_index)
        self.assertEqual(self.page._period(), first_period)
        self.assertEqual(len(self.page._fuel_rows), 2)
        self.assertEqual([row.activity.text() for row in self.page._fuel_rows], ["10", "4"])
        self.assertEqual(self.page._unit().result_snapshot, first_result)
        self.assertEqual(self.page.result_total.text(), f"温室气体排放总量：{first_result['total_display']}")
        self.assertEqual(len(self.records.list_all()), 2)

        second_index = self.page.unit_selector.findData(second_unit_id)
        self.page.unit_selector.setCurrentIndex(second_index)
        with patch(
            "packages.ui.carbon_material_page.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            self.page._delete_accounting_unit()
        self.assertEqual(len(self.page._workspace.units), 1)
        self.assertTrue(self.page._save_project())
        self.assertEqual(len(self.records.list_all()), 2)
        self.assertEqual(len(self.project_service.get(self.page._workspace.project_id).units), 1)


if __name__ == "__main__":
    unittest.main()
