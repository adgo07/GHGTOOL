"""Integration checks for the RS03 Excel preview and frozen-record export entrypoints."""

from __future__ import annotations

from tests.ui_tree_helpers import dispose_test_widget

from contextlib import closing
from dataclasses import asdict, replace
from datetime import date, datetime, timezone
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton
from docx import Document
from openpyxl import load_workbook

from apps.carbon_accounting_desktop.app import create_main_window
from apps.carbon_accounting_desktop.config import AppConfig
from packages.application.reporting import build_saved_record_report
from packages.application.project_workspaces import ProjectWorkspaceService
from packages.core.models import AccountingPeriod, PeriodType
from packages.excel.appendix_b import AppendixBImportContext, AppendixBWorkbookImporter
from packages.excel.templates import APPROVED_TEMPLATE_SHA256, ExcelTemplateService
from packages.persistence.projects_repository import ProjectRecordAssociationError, SQLiteProjectWorkspaceRepository
from packages.persistence import (
    SQLiteRecordRepository,
    build_catalog_database,
)
from packages.reference_data import DEFAULT_SOURCE_PATH
from packages.ui.view_models import AppRoute
from tests.carbon_national_fixture import GAS_SCOPES, patch_carbon_factors


FIXED_CALCULATED_AT = datetime(2024, 12, 31, 12, 34, 56, tzinfo=timezone.utc)
SNAPSHOT_GETTERS = {
    "raw_input": "get_raw_input_snapshot",
    "effective_rule_set": "get_effective_rule_set",
    "trace": "get_trace_snapshot",
    "provenance": "get_provenance_snapshot",
    "reporting": "get_reporting_snapshot",
    "qualification": "get_report_qualification",
}


class _FixedDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return FIXED_CALCULATED_AT if tz is not None else FIXED_CALCULATED_AT.replace(tzinfo=None)


class Rs03ExcelEntrypointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.enterContext(patch_carbon_factors(*GAS_SCOPES))
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.catalog = build_catalog_database(DEFAULT_SOURCE_PATH, self.root / "catalog.sqlite")
        self.records_path = self.root / "records.sqlite"
        self.repository = SQLiteRecordRepository(self.records_path)
        self.window = create_main_window(
            AppConfig(
                catalog_database=self.catalog,
                records_database=self.records_path,
                projects_database=self.root / "projects.sqlite",
            ),
            record_repository=self.repository,
        )
        self.window.show()
        self.shell = self.window.centralWidget()
        self.shell.navigate(AppRoute.NEW_ACCOUNTING)
        self.app.processEvents()
        self.page = self.shell.pages[AppRoute.NEW_ACCOUNTING]
        self.page.period_year.setValue(2025)
        self.page.enterprise_name.setText("RS03 集成验收企业")
        self.page.boundary_confirmed.setChecked(True)
        status = self.page._source_statuses["CAR-SRC-FUEL-001"]
        status.setCurrentIndex(status.findData("INVOLVED"))
        row = self.page._fuel_rows[0]
        row.fuel_type.setCurrentIndex(row.fuel_type.findData("NATURAL_GAS"))
        row.path.setCurrentIndex(row.path.findData("VOLUME"))
        row.activity.setText("1.25")

    def tearDown(self) -> None:
        self.window.close()
        dispose_test_widget(self.window)
        self.app.processEvents()
        self.directory.cleanup()

    @staticmethod
    def _set_import_context(page, year: int, enterprise_name: str = "RS03 集成验收企业") -> None:
        page.import_enterprise_name.setText(enterprise_name)
        page.import_period_type.setCurrentIndex(page.import_period_type.findData("ANNUAL"))
        page.import_period_start.setText(f"{year}-01-01")
        page.import_period_end.setText(f"{year}-12-31")
        page.import_boundary_confirmed.setChecked(True)

    @staticmethod
    def _context(year: int, enterprise_name: str = "RS03 集成验收企业") -> AppendixBImportContext:
        return AppendixBImportContext(
            period=AccountingPeriod(
                PeriodType.ANNUAL,
                date(year, 1, 1),
                date(year, 12, 31),
            ),
            enterprise_name=enterprise_name,
            boundary_confirmed=True,
        )

    def _workbook(self, year: int = 2025) -> Path:
        workbook = load_workbook(BytesIO(ExcelTemplateService.default().read_bytes()))
        fuel = workbook["B.2"]
        fuel["C14"] = "10⁴Nm³"
        fuel["A14"] = "天然气"
        fuel["B14"] = 1.25
        fuel['E14'] = "计算值"
        fuel['G14'] = "缺省值"
        fuel['J14'] = "缺省值"
        fuel['N14'] = "缺省值"
        destination = self.root / f"输入-{year}.xlsx"
        workbook.save(destination)
        workbook.close()
        return destination

    def _record_page(self, record_id: str):
        self.shell.navigate(AppRoute.RECORDS)
        self.app.processEvents()
        page = self.shell.pages[AppRoute.RECORDS]
        self.assertTrue(page.open_record(record_id))
        return page

    def _create_record(self):
        self.page.quick_calculate_button.click()
        self.app.processEvents()
        records = self.repository.list_all()
        self.assertEqual(len(records), 1)
        return records[0]

    def _frozen_state(self, record_id: str) -> dict[str, object]:
        record = self.repository.get(record_id)
        return {
            "record": asdict(record),
            **{
                key: getattr(self.repository, getter)(record_id)
                for key, getter in SNAPSHOT_GETTERS.items()
            },
        }

    def test_gui_preview_matches_formal_calculator_metadata_and_never_persists(self) -> None:
        workbook = self._workbook(year=2024)
        self.assertEqual(self.repository.list_all(), ())
        self.shell.navigate(AppRoute.EXCEL_IMPORT)
        self.app.processEvents()
        page = self.shell.pages[AppRoute.EXCEL_IMPORT]
        self.assertIs(page.calculation_use_case, self.page.calculation_use_case)
        self.assertIs(page.calculation_use_case.calculator, self.page.calculation_use_case.calculator)
        self._set_import_context(page, 2024)

        with (
            patch("packages.excel.appendix_b.datetime", _FixedDateTime),
            patch("packages.ui.pages.QFileDialog.getOpenFileName", return_value=(str(workbook), "")),
        ):
            page.selectFileButton.click()
            self.app.processEvents()
            self.assertIsNone(page._last_preview)
            page.preview_button.click()
            self.app.processEvents()

        preview = page._last_preview
        self.assertIsNotNone(preview)
        self.assertEqual(len(preview.units), 1)
        unit = preview.units[0]
        self.assertTrue(unit.can_calculate, unit.errors)
        self.assertIsNotNone(unit.calculation)
        actual = unit.calculation
        self.assertIsNone(actual.record)
        self.assertEqual(preview.provenance.imported_at, FIXED_CALCULATED_AT)
        self.assertEqual(actual.result.calculated_at, FIXED_CALCULATED_AT)

        calculator = self.page.calculation_use_case.calculator
        expected = calculator.calculate(unit.input_value, calculated_at=FIXED_CALCULATED_AT)
        self.assertEqual(asdict(actual), asdict(expected))
        self.assertEqual(actual.evidence.standard_version, calculator.standard_version)
        self.assertTrue(actual.parameter_snapshots)
        warning_codes = {
            problem.code for problem in actual.problems
            if getattr(problem.level, "value", problem.level) == "WARNING"
        }
        self.assertIn("CAR-VAL-STANDARD-IMPLEMENTATION-PERIOD", warning_codes)
        self.assertIn("CAR-VAL-STANDARD-IMPLEMENTATION-PERIOD", {message.code for message in unit.warnings})
        provenance = json.loads(actual.evidence.provenance_snapshot_json)
        expected_identity = calculator.reference_data_identity_provider()
        self.assertEqual(provenance["reference_data"], {"status": "CAPTURED", **expected_identity})
        self.assertEqual(self.repository.list_all(), ())

    def test_appendix_b_importer_uses_the_page_preview_calculator_and_context(self) -> None:
        self.shell.navigate(AppRoute.EXCEL_IMPORT)
        self.app.processEvents()
        page = self.shell.pages[AppRoute.EXCEL_IMPORT]
        preview_use_case = page.preview_use_case
        calculator = self.page.calculation_use_case.calculator
        self.assertIs(preview_use_case.calculator, calculator)
        importer = AppendixBWorkbookImporter(
            preview_use_case=preview_use_case,
            catalog_service=page.catalog_service,
        )
        self.assertIs(importer.preview_use_case, preview_use_case)
        self.assertIs(importer.resolver, calculator.parameter_resolver)

        preview = importer.import_preview(
            self._workbook(),
            context=self._context(2025),
        )
        self.assertEqual(len(preview.units), 1)
        self.assertTrue(preview.units[0].can_calculate, preview.units[0].errors)
        self.assertTrue(preview.units[0].calculation.parameter_snapshots)
        self.assertIsNone(preview.units[0].calculation.record)
        self.assertEqual(self.repository.list_all(), ())

    def test_open_mismatched_purchase_project_and_reimport_without_changing_frozen_record(self) -> None:
        self.shell.navigate(AppRoute.EXCEL_IMPORT)
        self.app.processEvents()
        page = self.shell.pages[AppRoute.EXCEL_IMPORT]
        page.project_service = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(self.root / "projects.sqlite"))
        workbook_path = self._workbook()
        workbook = load_workbook(workbook_path)
        workbook["B.8"]["B3"] = "电网电力"
        workbook["B.8"]["C3"] = 15
        workbook["B.8"]["D3"] = Decimal("0.41")
        workbook.save(workbook_path)
        workbook.close()

        importer = AppendixBWorkbookImporter(preview_use_case=page.preview_use_case, catalog_service=page.catalog_service)
        cell = "B.8!D3"
        reference = "本企业本期电量及因子台账"
        context = replace(self._context(2025), factor_source_overrides=frozenset({cell}),
                          factor_source_references={cell: reference})
        preview = importer.import_preview(workbook_path, context=context)
        unit, = preview.units
        self.assertTrue(unit.can_calculate, unit.errors)
        self.assertEqual(self.repository.list_all(), ())
        original = unit.input_value
        detail, = original.electricity_details
        wrong_period = self._context(2026).period
        mismatched = replace(original, electricity_details=(replace(detail, enterprise_id="enterprise.legacy-other",
                                                                   accounting_period=wrong_period),))

        # Reproduce the former check and version to freeze a genuinely mismatched historical input.
        with (
            patch("packages.standards.carbon_material._purchased_electricity_scope_problems", return_value=()),
            patch("packages.standards.carbon_material.ALGORITHM_VERSION", "CAR-SM01-2026-11-30-NCSC.1"),
        ):
            legacy = page.calculation_use_case.calculate(mismatched).record
        self.assertIsNotNone(legacy)
        self.assertEqual(legacy.algorithm_version, "CAR-SM01-2026-11-30-NCSC.1")
        frozen = self._frozen_state(legacy.record_id)
        report = build_saved_record_report(self.repository, legacy)
        saved = page.project_service.new_workspace("旧购电导入项目")
        saved = page.project_service.save(replace(saved, units=(
            replace(saved.units[0], canonical_input=mismatched, record_ids=(legacy.record_id,)),
        )))

        self.assertTrue(page.open_project(saved.project_id))
        self.assertIn("第 1 条购电明细的核算主体、期间", page.preview_text.toPlainText())
        self.assertIn("重新导入", page.preview_text.toPlainText())
        self.assertNotIn("enterprise.legacy-other", page.preview_text.toPlainText())
        page.calculate_button.click()
        self.assertIn("未生成正式记录", page.status_label.text())
        self.assertEqual(len(self.repository.list_all()), 1)

        with patch("packages.ui.pages.QFileDialog.getOpenFileName", return_value=(str(workbook_path), "")):
            page.selectFileButton.click()
        self._set_import_context(page, 2025)
        page.preview_button.click()
        presentation = page.excel_presentation
        choices = presentation.choices[cell]
        choices.setCurrentIndex(choices.findText("使用有据的其他合法来源"))
        presentation.factor_evidence_inputs[cell].setText(reference)
        presentation.retry_button.click()
        self.assertTrue(page._last_preview.units[0].can_calculate, page._last_preview.units[0].errors)
        page.save_project_button.click()
        self.assertEqual(len(self.repository.list_all()), 1)
        page.calculate_button.click()
        records = self.repository.list_all()
        self.assertEqual(len(records), 2, page.status_label.text())
        corrected = next(record for record in records if record.record_id != legacy.record_id)
        self.assertEqual(corrected.calculation_result.total_amount, legacy.calculation_result.total_amount)
        self.assertEqual(self._frozen_state(legacy.record_id), frozen)
        self.assertEqual(build_saved_record_report(self.repository, legacy), report)

    def test_word_export_reads_only_frozen_record_after_catalog_is_unavailable(self) -> None:
        record = self._create_record()
        record_before = self._frozen_state(record.record_id)
        supplementary = {
            "prepared_on": date(2026, 10, 7).isoformat(),
            "supplementary_note": "RS03 历史核算报告导出验证",
        }
        report_before = build_saved_record_report(
            self.repository,
            record,
            supplementary_info=supplementary,
        )
        self._record_page(record.record_id)
        page = self.shell.pages[AppRoute.RECORDS]
        destination = self.root / "历史核算报告.docx"
        archived_catalog = self.root / "catalog-unavailable.sqlite"
        self.catalog.rename(archived_catalog)

        with (
            patch.object(page, "_report_supplementary_dialog", return_value=supplementary),
            patch("packages.ui.report_export.choose_export_path", return_value=(str(destination), "")),
            patch("packages.ui.report_export.show_export_success") as success,
            patch("packages.ui.report_export.QMessageBox.critical") as failure,
            patch("packages.ui.report_export.QMessageBox.warning") as warning,
        ):
            page.export_word_button.click()
            self.app.processEvents()

        failure.assert_not_called()
        warning.assert_not_called()
        success.assert_called_once()
        self.assertTrue(destination.is_file())
        self.assertFalse(self.catalog.exists())
        self.assertTrue(archived_catalog.exists())
        parsed = Document(BytesIO(destination.read_bytes()))
        visible_text = "\n".join(
            [paragraph.text for paragraph in parsed.paragraphs]
            + [cell.text for table in parsed.tables for row in table.rows for cell in row.cells]
        )
        self.assertIn("B.1 温室气体排放量汇总", visible_text)
        self.assertIn("B.9 购入和输出热力", visible_text)
        self.assertEqual(parsed.tables[1].rows[-1].cells[2].text, "24.28")
        self.assertEqual(parsed.tables[1].rows[0].cells[2].text, "排放量ᵇ\ntCO₂")
        report_after = build_saved_record_report(
            self.repository,
            self.repository.get(record.record_id),
            supplementary_info=supplementary,
        )
        self.assertEqual(asdict(report_after), asdict(report_before))

        with closing(sqlite3.connect(self.records_path)) as connection:
            history = connection.execute(
                "SELECT format, document_sha256 FROM report_export_history WHERE record_id = ?",
                (record.record_id,),
            ).fetchall()
            audit = connection.execute(
                "SELECT action, details_json FROM audit_log WHERE record_id = ? AND action = 'REPORT_EXPORT'",
                (record.record_id,),
            ).fetchall()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0][0], "DOCX")
        digest = sha256(destination.read_bytes()).hexdigest().upper()
        self.assertEqual(history[0][1], digest)
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit[0][0], "REPORT_EXPORT")
        self.assertEqual(json.loads(audit[0][1])["document_sha256"], digest)
        self.assertEqual(self._frozen_state(record.record_id), record_before)

    def test_supplementary_read_failure_stops_before_file_dialog_and_audit(self) -> None:
        record = self._create_record()
        before = self._frozen_state(record.record_id)
        page = self._record_page(record.record_id)

        with (
            patch.object(
                page,
                "_report_supplementary_dialog",
                side_effect=RuntimeError("private supplementary metadata detail"),
            ),
            patch("packages.ui.report_export.choose_export_path") as file_dialog,
            patch("packages.ui.report_export.QMessageBox.critical") as failure,
            patch.object(self.repository, "record_report_export") as audit,
        ):
            page.export_word_button.click()
            self.app.processEvents()

        failure.assert_called_once()
        message = failure.call_args.args[2]
        self.assertIn("报告补充信息", message)
        self.assertIn("未生成或保存", message)
        self.assertNotIn("private supplementary metadata detail", message)
        file_dialog.assert_not_called()
        audit.assert_not_called()
        self.assertEqual(self._frozen_state(record.record_id), before)

    def test_word_generation_failure_preserves_existing_file_and_record(self) -> None:
        record = self._create_record()
        before = self._frozen_state(record.record_id)
        page = self._record_page(record.record_id)
        destination = self.root / "existing-report.docx"
        original = b"existing report content"
        destination.write_bytes(original)

        with (
            patch.object(page, "_report_supplementary_dialog", return_value={"prepared_on": "2026-10-07"}),
            patch("packages.ui.report_export.choose_export_path", return_value=(str(destination), "")),
            patch("packages.ui.report_export.render_report_docx", side_effect=RuntimeError("private renderer detail")),
            patch(
                "packages.ui.report_export.QMessageBox.question",
                return_value=QMessageBox.StandardButton.Yes,
            ),
            patch("packages.ui.report_export.QMessageBox.critical") as failure,
            patch("packages.ui.report_export.show_export_success") as success,
            patch("packages.ui.report_export.QMessageBox.warning") as warning,
        ):
            page.export_word_button.click()
            self.app.processEvents()

        failure.assert_called_once()
        success.assert_not_called()
        warning.assert_not_called()
        self.assertIn(str(destination), failure.call_args.args[2])
        self.assertNotIn("private renderer detail", failure.call_args.args[2])
        self.assertIn("文件未保存", failure.call_args.args[2])
        self.assertEqual(destination.read_bytes(), original)
        self.assertEqual(self._frozen_state(record.record_id), before)
        with closing(sqlite3.connect(self.records_path)) as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM report_export_history WHERE record_id = ?", (record.record_id,)).fetchone()[0],
                0,
            )
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM audit_log WHERE record_id = ? AND action = 'REPORT_EXPORT'",
                    (record.record_id,),
                ).fetchone()[0],
                0,
            )

    def test_word_write_failure_preserves_existing_file_and_record(self) -> None:
        record = self._create_record()
        before = self._frozen_state(record.record_id)
        page = self._record_page(record.record_id)
        destination = self.root / "existing-report.docx"
        original = b"existing report content"
        destination.write_bytes(original)

        with (
            patch.object(page, "_report_supplementary_dialog", return_value={"prepared_on": "2026-10-07"}),
            patch("packages.ui.report_export.choose_export_path", return_value=(str(destination), "")),
            patch("packages.infrastructure.export_files.os.replace", side_effect=OSError("private filesystem detail")),
            patch(
                "packages.ui.report_export.QMessageBox.question",
                return_value=QMessageBox.StandardButton.Yes,
            ),
            patch("packages.ui.report_export.QMessageBox.critical") as failure,
            patch("packages.ui.report_export.show_export_success") as success,
            patch("packages.ui.report_export.QMessageBox.warning") as warning,
        ):
            page.export_word_button.click()
            self.app.processEvents()

        failure.assert_called_once()
        success.assert_not_called()
        warning.assert_not_called()
        self.assertIn(str(destination), failure.call_args.args[2])
        self.assertNotIn("private filesystem detail", failure.call_args.args[2])
        self.assertIn("文件未保存", failure.call_args.args[2])
        self.assertEqual(destination.read_bytes(), original)
        self.assertEqual(tuple(self.root.glob(".ghg-report-*.tmp")), ())
        self.assertEqual(self._frozen_state(record.record_id), before)
        with closing(sqlite3.connect(self.records_path)) as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM report_export_history WHERE record_id = ?", (record.record_id,)).fetchone()[0],
                0,
            )
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM audit_log WHERE record_id = ? AND action = 'REPORT_EXPORT'",
                    (record.record_id,),
                ).fetchone()[0],
                0,
            )

    def test_word_audit_failure_reports_saved_path_without_claiming_completion(self) -> None:
        record = self._create_record()
        before = self._frozen_state(record.record_id)
        page = self._record_page(record.record_id)
        destination = self.root / "saved-without-audit.docx"
        with closing(sqlite3.connect(self.records_path)) as connection:
            connection.execute(
                "CREATE TRIGGER refuse_report_audit BEFORE INSERT ON audit_log "
                "WHEN NEW.action = 'REPORT_EXPORT' BEGIN SELECT RAISE(ABORT, 'private audit detail'); END"
            )

        with (
            patch.object(page, "_report_supplementary_dialog", return_value={"prepared_on": "2026-10-07"}),
            patch("packages.ui.report_export.choose_export_path", return_value=(str(destination), "")),
            patch("packages.ui.report_export.QMessageBox.warning") as warning,
            patch("packages.ui.report_export.show_export_success") as success,
            patch("packages.ui.report_export.QMessageBox.critical") as failure,
        ):
            page.export_word_button.click()
            self.app.processEvents()

        warning.assert_called_once()
        success.assert_not_called()
        failure.assert_not_called()
        message = warning.call_args.args[2]
        self.assertIn(str(destination), message)
        self.assertIn("已保存", message)
        self.assertIn("导出审计未完成", message)
        self.assertIn("正式记录未改", message)
        self.assertIn("保留该文件", message)
        self.assertNotIn("稍后重试", message)
        self.assertNotIn("private audit detail", message)
        self.assertTrue(destination.is_file())
        parsed = Document(BytesIO(destination.read_bytes()))
        self.assertTrue(parsed.paragraphs)
        self.assertEqual(self._frozen_state(record.record_id), before)
        with closing(sqlite3.connect(self.records_path)) as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM report_export_history WHERE record_id = ?", (record.record_id,)).fetchone()[0],
                0,
            )
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM audit_log WHERE record_id = ? AND action = 'REPORT_EXPORT'",
                    (record.record_id,),
                ).fetchone()[0],
                0,
            )

    def test_adjusted_word_suffix_collision_requires_confirmation(self) -> None:
        record = self._create_record()
        page = self._record_page(record.record_id)
        selected = self.root / "report.xlsx"
        final_path = self.root / "report.docx"
        original = b"keep this existing file"
        final_path.write_bytes(original)

        with (
            patch.object(page, "_report_supplementary_dialog", return_value={"prepared_on": "2026-10-07"}),
            patch("packages.ui.report_export.choose_export_path", return_value=(str(selected), "")),
            patch(
                "packages.ui.report_export.QMessageBox.question",
                return_value=QMessageBox.StandardButton.No,
            ) as question,
            patch("packages.ui.report_export.render_report_docx") as renderer,
        ):
            page.export_word_button.click()
            self.app.processEvents()

        question.assert_called_once()
        self.assertIn(str(final_path), question.call_args.args[2])
        renderer.assert_not_called()
        self.assertEqual(final_path.read_bytes(), original)

    def test_record_page_has_no_excel_result_export_and_approved_template_still_exports(self) -> None:
        record = self._create_record()
        record_page = self._record_page(record.record_id)
        self.assertTrue(record_page.export_word_button.isEnabled())
        self.assertFalse(hasattr(record_page, "export_excel_button"))
        self.assertIsNone(record_page.findChild(QPushButton, "exportExcelReportButton"))

        self.shell.navigate(AppRoute.EXCEL_IMPORT)
        self.app.processEvents()
        page = self.shell.pages[AppRoute.EXCEL_IMPORT]
        destination = self.root / "exported-Appendix-B-template.xlsx"
        with (
            patch("packages.ui.pages.choose_export_path", return_value=(str(destination), "")),
            patch("packages.ui.pages.show_export_success") as success,
        ):
            page.templateButton.click()
            self.app.processEvents()
        success.assert_called_once()
        self.assertTrue(destination.is_file())
        content = destination.read_bytes()
        self.assertEqual(content, ExcelTemplateService.default().read_bytes())
        self.assertEqual(sha256(content).hexdigest(), APPROVED_TEMPLATE_SHA256)



    def test_project_association_failures_explain_recovery_state_without_technical_details(self) -> None:
        self.shell.navigate(AppRoute.EXCEL_IMPORT)
        self.app.processEvents()
        page = self.shell.pages[AppRoute.EXCEL_IMPORT]
        page.project_service = ProjectWorkspaceService(
            SQLiteProjectWorkspaceRepository(self.root / "projects.sqlite")
        )
        page._refresh_saved_projects()
        self._set_import_context(page, 2025)
        page._preview_workbook(self._workbook())
        page.project_name.setText("关联恢复状态测试")
        page.save_project_button.click()
        self.app.processEvents()
        self.assertIsNotNone(page._workspace)
        self.assertTrue(page.calculate_button.isEnabled())

        expected_states = (
            (False, False, "恢复信息均未保存"),
            (True, False, "恢复信息已保留"),
            (True, True, "项目关联也已保存"),
        )
        for recovery_pending, association_saved, expected in expected_states:
            error = ProjectRecordAssociationError(
                "private repository detail",
                recovery_pending=recovery_pending,
                association_saved=association_saved,
            )
            with (
                patch.object(page.project_service, "save_after_record", side_effect=error),
                patch("packages.ui.pages.QMessageBox.warning") as warning,
            ):
                page.calculate_button.click()
                self.app.processEvents()
            message = page.status_label.text()
            self.assertIn(expected, message)
            self.assertNotIn("private repository detail", message)
            warning.assert_called_once()
            self.assertIn(expected, warning.call_args.args[2])
            self.assertEqual(len(self.repository.list_all()), expected_states.index((recovery_pending, association_saved, expected)) + 1)
            saved_records = self.repository.list_all()
            latest_id = page._selected_unit().record_ids[-1]
            self.assertEqual(page.unit_record_selector.currentData(), latest_id)
            requested = []
            handler = requested.append
            page.record_requested.connect(handler)
            page.open_record_button.click()
            self.assertEqual(requested, [latest_id])
            page.record_requested.disconnect(handler)
            self.assertEqual(self.repository.list_all(), saved_records)
            self.assertEqual(page.status_label.text(), message)

        with (
            patch.object(page.project_service, "save_after_record", side_effect=OSError("unknown private failure")),
            patch("packages.ui.pages.QMessageBox.warning") as warning,
        ):
            page.calculate_button.click()
            self.app.processEvents()
        message = page.status_label.text()
        self.assertIn("项目关联状态无法确认", message)
        self.assertNotIn("恢复信息已保留", message)
        self.assertNotIn("unknown private failure", message)
        warning.assert_called_once()
        self.assertIn("状态无法确认", warning.call_args.args[1])
        self.assertEqual(len(self.repository.list_all()), 4)


if __name__ == "__main__":
    unittest.main()
