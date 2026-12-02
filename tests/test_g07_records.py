from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton, QTableWidget

from apps.carbon_accounting_desktop.app import create_main_window
from apps.carbon_accounting_desktop.config import AppConfig
from packages.application import CatalogQueryService
from packages.core import (
    AccountingInput,
    AccountingPeriod,
    AccountingRecord,
    DomainValidationError,
    ActivityData,
    ActivityDataSource,
    CalculationLine,
    CalculationResult,
    IssueLevel,
    ParameterSelectionMethod,
    ParameterSnapshot,
    PeriodType,
    RecordStatus,
    ValidationProblem,
)
from packages.persistence import (
    RecordRepositoryError,
    SQLiteCatalogRepository,
    SQLiteRecordRepository,
    build_catalog_database,
)
from packages.reference_data import DEFAULT_SOURCE_PATH
from packages.application.carbon_accounting import CarbonAccountingUseCase
from packages.persistence.in_memory_records import InMemoryRecordRepository
from packages.standards.carbon_material import CarbonMaterialCalculator, CarbonMaterialInput
from packages.ui.pages import RecordLibraryPage
from packages.ui.view_models import AppRoute
from tests.ui_tree_helpers import dispose_test_widget


STANDARD_ID = "gbt_32151_34_2024"
NOW = datetime(2026, 9, 19, 12, 0, tzinfo=timezone.utc)
PERIOD = AccountingPeriod(PeriodType.ANNUAL, date(2025, 1, 1), date(2025, 12, 31))


def _record(record_id: str, *, warning: bool = False) -> AccountingRecord:
    problem = ValidationProblem(
        "GEN-WARN-DEFAULT",
        IssueLevel.WARNING,
        "采用标准缺省值。",
        "parameter.example",
    )
    accounting_input = AccountingInput(
        input_id=f"input.{record_id}",
        standard_id=STANDARD_ID,
        period=PERIOD,
        enterprise_name="G07 示例企业",
        boundary_component_ids=("boundary.main",),
        activities=(ActivityData("activity.power", "10", "MWh", ActivityDataSource.METER),),
    )
    result = CalculationResult(
        result_id=f"result.{record_id}",
        standard_id=STANDARD_ID,
        algorithm_version="CAR-SM01-G07-TEST",
        lines=(CalculationLine(f"line.{record_id}", "source.energy", "CO2", "1.25", "tCO2"),),
        total_amount="1.25",
        total_unit="tCO2",
        calculated_at=NOW,
        problems=(problem,) if warning else (),
    )
    snapshot = ParameterSnapshot(
        snapshot_id=f"snapshot.{record_id}",
        parameter_id="parameter.example",
        factor_id="factor.example.2026",
        value_used="0.125",
        unit_used="tCO2/MWh",
        source_id="source.example",
        source_version="2026",
        selection_method=ParameterSelectionMethod.SYSTEM_RECOMMENDED,
        selection_reason="G07 测试选择理由。",
        standard_id=STANDARD_ID,
        snapshot_at=NOW,
        factor_version="2026",
        source_location="测试来源第1条",
        factor_year=2026,
    )
    return AccountingRecord(
        record_id=record_id,
        standard_id=STANDARD_ID,
        algorithm_version="CAR-SM01-G07-TEST",
        created_at=NOW,
        input_snapshot=accounting_input,
        calculation_result=result,
        status=RecordStatus.COMPLETED_WITH_WARNINGS if warning else RecordStatus.COMPLETED,
        parameter_snapshots=(snapshot,),
        standard_version="2024",
    )


def _business_basis_text(page: RecordLibraryPage) -> str:
    return "\n".join(label.text() for label in page.input_basis_view.business_basis_labels)


def _table_text(page: RecordLibraryPage, table_id: str, *, summary: bool = False) -> str:
    pane = page.summary_view if summary else page.input_basis_view
    card = next(
        card for card in pane.report_table_cards
        if card.table_widget.property("reportTableId") == table_id
    )
    return "\n".join(
        card.table_widget.item(row, column).text()
        for row in range(card.table_widget.rowCount())
        for column in range(card.table_widget.columnCount())
        if card.table_widget.item(row, column) is not None
    )


class G07RecordRepositoryTests(unittest.TestCase):
    def test_custom_accounting_period_round_trips_in_record_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = SQLiteRecordRepository(Path(directory) / "records.sqlite")
            record = _record("record.custom-period")
            custom_period = AccountingPeriod(
                PeriodType.CUSTOM,
                date(2025, 3, 12),
                date(2025, 4, 8),
            )
            record = replace(
                record,
                input_snapshot=replace(record.input_snapshot, period=custom_period),
            )

            repository.create(record)

            restored = repository.get(record.record_id)
            self.assertIsNotNone(restored)
            self.assertEqual(restored.input_snapshot.period, custom_period)
            self.assertEqual(restored, record)

    def test_successful_statuses_and_all_snapshots_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = SQLiteRecordRepository(Path(directory) / "records.sqlite")
            complete = _record("record.complete")
            warned = _record("record.warned", warning=True)
            repository.create_with_details(
                complete,
                raw_input={"enterprise_name": "G07 示例企业", "source_judgment": "all"},
                effective_rule_set=("CAR-RULE-BASE-001", "CAR-RULE-POWER-001"),
            )
            repository.create(warned)

            self.assertEqual(repository.get(complete.record_id), complete)
            self.assertEqual(repository.get(warned.record_id), warned)
            self.assertEqual(
                tuple(record.record_id for record in repository.list_all()),
                ("record.warned", "record.complete"),
            )
            self.assertEqual(
                repository.get_raw_input_snapshot(complete.record_id),
                {"enterprise_name": "G07 示例企业", "source_judgment": "all"},
            )
            connection = sqlite3.connect(repository.path)
            try:
                row = connection.execute(
                    "SELECT standard_id, standard_version, parameter_snapshot_json, warnings_json, effective_rule_set_json "
                    "FROM accounting_records WHERE record_id=?",
                    (complete.record_id,),
                ).fetchone()
            finally:
                connection.close()
            self.assertEqual(row[0], STANDARD_ID)
            self.assertEqual(row[1], "2024")
            self.assertIn("factor.example.2026", row[2])
            self.assertEqual(json.loads(row[3]), [])
            self.assertEqual(
                json.loads(row[4])["rule_ids"],
                ["CAR-RULE-BASE-001", "CAR-RULE-POWER-001"],
            )

    def test_failed_audit_insert_rolls_back_record_insert(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = SQLiteRecordRepository(Path(directory) / "records.sqlite")
            connection = sqlite3.connect(repository.path)
            try:
                connection.execute(
                    "CREATE TRIGGER reject_g07_audit AFTER INSERT ON audit_log "
                    "BEGIN SELECT RAISE(ABORT, 'forced G07 audit failure'); END"
                )
                connection.commit()
            finally:
                connection.close()
            with self.assertRaises(RecordRepositoryError):
                repository.create(_record("record.rollback"))
            connection = sqlite3.connect(repository.path)
            try:
                count = connection.execute(
                    "SELECT COUNT(*) FROM accounting_records WHERE record_id='record.rollback'"
                ).fetchone()[0]
            finally:
                connection.close()
            self.assertEqual(count, 0)

    def test_soft_delete_is_audited_and_never_reuses_record_id(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = SQLiteRecordRepository(Path(directory) / "records.sqlite")
            record = _record("record.delete")
            repository.create(record)
            self.assertTrue(repository.delete(record.record_id, actor="tester", reason="验收删除"))
            self.assertIsNone(repository.get(record.record_id))
            self.assertEqual(repository.list_all(), ())
            audit = repository.list_audit(record.record_id)
            self.assertEqual([item.action for item in audit], ["CREATE", "DELETE"])
            self.assertEqual(audit[-1].details["reason"], "验收删除")
            with self.assertRaises(DomainValidationError):
                repository.create(record)

    def test_same_input_creates_new_record_and_error_creates_none(self) -> None:
        repository = InMemoryRecordRepository()
        use_case = CarbonAccountingUseCase(CarbonMaterialCalculator(), repository)
        input_value = CarbonMaterialInput(
            input_id="input.same",
            enterprise_id="enterprise.g07",
            enterprise_name="G07 计算企业",
            period=PERIOD,
            boundary_confirmed=True,
        )
        first = use_case.calculate(input_value, calculated_at=NOW)
        second = use_case.calculate(input_value, calculated_at=NOW)
        self.assertTrue(first.successful)
        self.assertTrue(second.successful)
        self.assertNotEqual(first.record.record_id, second.record.record_id)
        self.assertEqual(len(repository.list_all()), 2)

        blocked = use_case.calculate(
            CarbonMaterialInput(
                input_id="input.error",
                enterprise_id="enterprise.g07",
                enterprise_name="G07 错误企业",
                period=PERIOD,
                boundary_confirmed=False,
            ),
            calculated_at=NOW,
        )
        self.assertTrue(blocked.blocked)
        self.assertIsNone(blocked.record)
        self.assertEqual(len(repository.list_all()), 2)


    def test_calculator_writes_sqlite_record_and_full_raw_input_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = SQLiteRecordRepository(Path(directory) / "records.sqlite")
            use_case = CarbonAccountingUseCase(CarbonMaterialCalculator(), repository)
            input_value = CarbonMaterialInput(
                input_id="input.sqlite",
                enterprise_id="enterprise.g07",
                enterprise_name="G07 持久化企业",
                period=PERIOD,
                boundary_confirmed=True,
            )
            outcome = use_case.calculate(input_value, calculated_at=NOW)
            self.assertTrue(outcome.successful)
            self.assertIsNotNone(outcome.record)
            self.assertEqual(len(repository.list_all()), 1)
            raw = repository.get_raw_input_snapshot(outcome.record.record_id)
            self.assertEqual(raw["input_id"], "input.sqlite")
            self.assertEqual(raw["enterprise_name"], "G07 持久化企业")

class G07UiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.repository = SQLiteRecordRepository(Path(self.directory.name) / "records.sqlite")
        self.repository.create(_record("record.ui.one"))
        self.repository.create(_record("record.ui.two", warning=True))
        self.window = create_main_window(
            AppConfig(records_database=Path(self.directory.name) / "records.sqlite"),
            catalog_service=CatalogQueryService.empty(),
            record_repository=self.repository,
        )
        self.window.show()
        self.application.processEvents()
        self.records_page = self.window.centralWidget().pages[AppRoute.RECORDS]
        self.home_page = self.window.centralWidget().pages[AppRoute.HOME]

    def tearDown(self) -> None:
        self.window.close()
        dispose_test_widget(self.window)
        self.application.processEvents()
        self.directory.cleanup()

    def test_record_list_search_filter_and_read_only_detail(self) -> None:
        self.assertIsInstance(self.records_page, RecordLibraryPage)
        self.assertEqual(self.records_page.record_list.rowCount(), 2)
        self.records_page.search_input.setText("G07 示例企业")
        self.application.processEvents()
        self.assertEqual(self.records_page.record_list.rowCount(), 2)
        self.records_page.status_filter.setCurrentIndex(2)
        self.application.processEvents()
        self.assertEqual(self.records_page.record_list.rowCount(), 1)
        self.records_page.record_list.cellWidget(0, 6).click()
        self.assertTrue(self.records_page.input_basis_view.isReadOnly())
        self.assertIn("G07 示例企业", _table_text(self.records_page, "basic-info", summary=True))
        self.assertIn("G07 测试选择理由", _business_basis_text(self.records_page))
        home_recent = self.home_page.findChild(QTableWidget, "homeRecentTable")
        self.assertIsNotNone(home_recent)
        assert home_recent is not None
        self.assertEqual(home_recent.rowCount(), 2)

    def test_leaving_uncomputed_page_preserves_every_input_without_confirmation(self) -> None:
        shell = self.window.centralWidget()
        shell.navigate(AppRoute.NEW_ACCOUNTING)
        page = shell.pages[AppRoute.NEW_ACCOUNTING]
        page.enterprise_name.setText("未计算企业")
        page.period_type.setCurrentIndex(1)
        page.period_year.setValue(2030)
        page.period_month.setValue(7)
        page.boundary_confirmed.setChecked(True)
        page.other_activity_present.setChecked(True)
        page._source_statuses["CAR-SRC-FUEL-001"].setCurrentIndex(1)
        page._fields["fuel_id"].setText("fuel-before-navigation")
        page.findChild(QPushButton, "addElectricityButton").click()
        self.assertEqual(len(page._electricity_rows), 2)
        page._electricity_rows[1].amount.setText("12.5")

        with patch("packages.ui.carbon_material_page.QMessageBox.question") as question:
            shell.navigate(AppRoute.RECORDS)
        question.assert_not_called()
        self.assertEqual(shell.current_route, AppRoute.RECORDS)

        shell.navigate(AppRoute.NEW_ACCOUNTING)
        self.assertEqual(page.enterprise_name.text(), "未计算企业")
        self.assertEqual(page.period_type.currentIndex(), 7)
        self.assertEqual(page.period_year.value(), 2030)
        self.assertEqual(page.period_month.value(), 7)
        self.assertTrue(page.boundary_confirmed.isChecked())
        self.assertTrue(page.other_activity_present.isChecked())
        self.assertEqual(page._source_statuses["CAR-SRC-FUEL-001"].currentIndex(), 1)
        self.assertEqual(page._fields["fuel_id"].text(), "fuel-before-navigation")
        self.assertEqual(len(page._electricity_rows), 2)
        self.assertEqual(page._electricity_rows[1].amount.text(), "12.5")

    def test_read_only_detail_shows_actual_input_snapshot_and_standard_version(self) -> None:
        record = _record("record.ui.snapshot")
        self.repository.create_with_details(
            record,
            raw_input={
                "activity_amount": "12345.678",
                "source_states": [
                    {"source_id": "CAR-SRC-PURCHASED-ELECTRICITY-001", "status": "INVOLVED"}
                ],
                "electricity_details": [
                    {
                        "detail_id": "electricity-detail-1",
                        "electricity_amount": "88.25",
                        "electricity_unit": "MWh",
                        "acquisition_mode": "PURCHASED",
                        "attribute": "ORDINARY",
                        "proof_type": "NONE",
                        "proof_status": "NOT_PROVIDED",
                    }
                ],
                "proof": "PROOF-X",
                "other_activity_present": False,
            },
            effective_rule_set=("CAR-RULE-POWER-HEAT-001",),
        )
        self.records_page.search_input.setText("record.ui.snapshot")
        self.application.processEvents()
        self.records_page.record_list.cellWidget(
            self.records_page.record_list.currentRow(), 6
        ).click()
        detail = _business_basis_text(self.records_page)
        self.assertIn("核算标准：GB/T 32151.34—2024", detail)
        self.assertIn("标准版本：2024", detail)
        self.assertIn("【活动数据】", detail)
        self.assertIn("【排放源】", detail)
        self.assertIn("【电力明细】", detail)
        self.assertIn("【证明状态】", detail)
        self.assertIn("【其他输入】", detail)
        self.assertIn("活动量：12345.678", detail)
        self.assertIn("用电量：88.25 MWh", detail)
        self.assertIn("常规电力", detail)
        self.assertIn("未提供", detail)
        self.assertIn("PROOF-X", detail)
        self.assertNotIn("electricity-detail-1", detail)
        self.assertNotIn('"electricity_details"', detail)
        self.assertNotIn('"activity_amount"', detail)
        self.assertNotIn("原始输入快照字段：", detail)
        self.assertTrue(self.records_page.input_basis_view.isReadOnly())

    def test_legacy_record_explicitly_reports_missing_trace_without_catalog_lookup(self) -> None:
        legacy = _record("record.ui.legacy-trace")
        self.repository.create(legacy)
        self.records_page.search_input.setText(legacy.record_id)
        self.application.processEvents()
        with patch(
            "packages.persistence.catalog_repository.SQLiteCatalogRepository",
            side_effect=AssertionError("historical record rendering must not look up the current catalog"),
        ):
            self.records_page.refresh_records()
            self.application.processEvents()
        self.records_page.record_list.cellWidget(
            self.records_page.record_list.currentRow(), 6
        ).click()
        detail = _business_basis_text(self.records_page)
        self.assertIn("该记录生成时未保存完整计算过程快照。", detail)
        self.assertIn("历史记录未保存该信息。", detail)
        self.assertTrue(self.records_page.input_basis_view.isReadOnly())

    def test_historical_snapshot_stays_stable_after_catalog_parameter_change(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog_path = build_catalog_database(
                DEFAULT_SOURCE_PATH,
                root / "catalog.sqlite",
                app_version="g07-history-stability",
            )
            config = AppConfig(
                catalog_database=catalog_path,
                records_database=root / "records.sqlite",
                projects_database=root / "projects.sqlite",
                user_database=root / "user.sqlite",
                log_directory=root / "logs",
            )
            records = SQLiteRecordRepository(config.resolved_records_database())
            catalog_repository = SQLiteCatalogRepository(catalog_path)
            current_parameter = catalog_repository.list_parameters()[0]
            base_record = _record("record.ui.catalog-stable")
            historical_parameter = replace(
                base_record.parameter_snapshots[0],
                parameter_id=current_parameter.parameter_id,
                unit_used=current_parameter.canonical_unit,
            )
            record = replace(base_record, parameter_snapshots=(historical_parameter,))
            records.create_with_details(
                record,
                raw_input={
                    "activity_amount": "12345.678",
                    "electricity_details": [
                        {
                            "detail_id": "history-electricity-1",
                            "electricity_amount": "88.25",
                            "electricity_unit": "MWh",
                            "proof_status": "VALID",
                        }
                    ],
                },
                effective_rule_set=("CAR-RULE-HISTORY-001",),
            )
            def render_history(expected_name, expected_location):
                window = create_main_window(config)
                try:
                    shell = window.centralWidget()
                    self.assertIsNot(shell.record_repository, records)
                    self.assertEqual(shell.record_repository.get(record.record_id), record)
                    current = next(
                        item for item in shell.catalog_service.repository.list_parameters()
                        if item.parameter_id == current_parameter.parameter_id
                    )
                    self.assertEqual(current.name, expected_name)
                    self.assertEqual(current.source_location, expected_location)
                    window.show()
                    shell.navigate(AppRoute.RECORDS)
                    page = shell.pages[AppRoute.RECORDS]
                    page.search_input.setText(record.record_id)
                    self.application.processEvents()
                    page.record_list.cellWidget(page.record_list.currentRow(), 6).click()
                    return _business_basis_text(page)
                finally:
                    window.close()
                    dispose_test_widget(window)
                    self.application.processEvents()

            before = render_history(current_parameter.name, current_parameter.source_location)
            self.assertIn("G07 测试选择理由", before)
            self.assertIn("12345.678", before)

            connection = sqlite3.connect(catalog_path)
            try:
                connection.execute(
                    "UPDATE parameter_definitions SET name=?, source_location=? WHERE parameter_id=?",
                    ("已变更的当前 Catalog 参数", "当前目录的新定位", current_parameter.parameter_id),
                )
                connection.commit()
            finally:
                connection.close()
            after = render_history("已变更的当前 Catalog 参数", "当前目录的新定位")
            self.assertEqual(after, before)
            self.assertIn("12345.678", after)
            self.assertNotIn("已变更的当前 Catalog 参数", after)
            self.assertNotIn("当前目录的新定位", after)

    def test_default_application_uses_records_sqlite_across_restart(self) -> None:
        with patch.dict(os.environ, {"LOCALAPPDATA": self.directory.name}, clear=False):
            config = AppConfig(log_directory=Path(self.directory.name) / "logs")
            first_window = create_main_window(config)
            first_window.show()
            self.application.processEvents()
            first_shell = first_window.centralWidget()
            self.assertIsInstance(first_shell.record_repository, SQLiteRecordRepository)
            page = first_shell.pages[AppRoute.NEW_ACCOUNTING]
            outcome = page.calculation_use_case.calculate(
                CarbonMaterialInput(
                    input_id="input.default-app",
                    enterprise_id="enterprise.default-app",
                    enterprise_name="默认持久化企业",
                    period=PERIOD,
                    boundary_confirmed=True,
                ),
                calculated_at=NOW,
            )
            self.assertTrue(outcome.successful)
            self.assertEqual(outcome.record.standard_version, "2024")
            first_window.close()
            first_window.deleteLater()
            self.application.processEvents()

            second_window = create_main_window(config)
            second_window.show()
            self.application.processEvents()
            second_shell = second_window.centralWidget()
            second_records = second_shell.pages[AppRoute.RECORDS]
            self.assertIsInstance(second_shell.record_repository, SQLiteRecordRepository)
            self.assertEqual(second_records.record_list.rowCount(), 1)
            second_records.record_list.cellWidget(0, 6).click()
            detail = _business_basis_text(second_records)
            self.assertIn("默认持久化企业", detail)
            self.assertIn("标准版本：2024", detail)
            second_window.close()
            second_window.deleteLater()
            self.application.processEvents()

    def test_closing_uncomputed_page_closes_without_confirmation(self) -> None:
        shell = self.window.centralWidget()
        shell.navigate(AppRoute.NEW_ACCOUNTING)
        page = shell.pages[AppRoute.NEW_ACCOUNTING]
        page.enterprise_name.setText("关闭前未计算企业")
        with patch("packages.ui.carbon_material_page.QMessageBox.question") as question:
            self.assertTrue(self.window.close())
        question.assert_not_called()
        self.assertFalse(self.window.isVisible())

    def test_ui_delete_requires_confirmation_and_refreshes_active_list(self) -> None:
        self.records_page.search_input.clear()
        self.records_page.record_list.setCurrentCell(0, 0)
        selected_id = self.records_page._records[0].record_id
        self.records_page.record_list.cellWidget(
            self.records_page.record_list.currentRow(), 6
        ).click()
        with patch(
            "packages.ui.pages.QMessageBox.question",
            return_value=int(QMessageBox.StandardButton.Yes),
        ) as question:
            self.records_page.delete_button.click()
        question.assert_called_once()
        self.assertIsNone(self.repository.get(selected_id))
        self.assertEqual(self.records_page.record_list.rowCount(), 1)
        self.assertEqual(self.repository.list_audit(selected_id)[-1].action, "DELETE")


if __name__ == "__main__":
    unittest.main()
