"""Software review regressions through frozen SQLite records and real DOCX files."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import date
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from decimal import Decimal
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from docx import Document
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QWidget

from packages.application.catalog_queries import CatalogQueryService
from packages.application.carbon_accounting import CarbonAccountingUseCase
from packages.application.enterprise_accounting import EnterpriseInput, industry_module
from packages.application.reporting import build_saved_record_report
from packages.application.standard_registry import StandardRuntime
from packages.core.models import AccountingPeriod, PeriodType
from packages.infrastructure.reporting import render_report_docx
from packages.persistence import SQLiteRecordRepository
from packages.standards.carbon_material import CarbonMaterialCalculator, CarbonMaterialInput, CarbonReportingData
from packages.ui import report_export
from tests.annual_source_fixture import isolated_source_bindings, reviewed_test_input
from tests.test_remaining_annual_boundaries import boundary_example, required_boundary_data


GYPSUM = "gbt_32151_39_2025"
CHEMICAL = "gbt_32151_10_2023"
POWER = "gbt_32151_1_2015"
CARBON_FIXTURE = Path(__file__).parent / "fixtures" / "pr52_saved_heat_project"


def document_rows(document):
    return [tuple(cell.text for cell in row.cells) for table in document.tables for row in table.rows]


class ReportExportReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.parent = QWidget()
        self.addCleanup(self.parent.deleteLater)
        self.path = self.root / "records.sqlite"

    def annual(self, standard, name="原始企业", **header_overrides):
        repository = SQLiteRecordRepository(self.path)
        runtime = StandardRuntime(CatalogQueryService.empty(), record_repository=repository)
        _, formal, _ = runtime.services(standard)
        if standard == GYPSUM:
            header, tables = required_boundary_data(standard, boundary_example(39)[0])
        elif standard == POWER:
            header = {"year": 2026}
            tables = {"purchased_power": [{"quantity": "10", "factor": "0.5", "region": "西北"}]}
        else:
            header, tables = {"year": 2026, "nitric_activity": "否"}, {}
        header.update(enterprise_name=name, scope_confirmed=True, **header_overrides)
        case, bindings = reviewed_test_input(
            standard, {"header": header, "tables": tables}, industry_module(standard).FORM_SPEC,
        )
        with isolated_source_bindings(bindings):
            outcome = formal.calculate(EnterpriseInput.make(standard, "review.input", case["header"], case["tables"]))
        return repository, outcome

    def carbon(self):
        proof = json.loads((CARBON_FIXTURE / "proof.json").read_text(encoding="utf-8"))
        shutil.copyfile(CARBON_FIXTURE / "records.sqlite", self.path)
        repository = SQLiteRecordRepository(self.path)
        return repository, repository.get(proof["record_id"])

    def export(self, repository, record, destination, supplementary, renderer=None, file_dialog=None):
        with (
            patch.object(report_export, "choose_export_path", side_effect=file_dialog, return_value=(str(destination), "")),
            patch.object(report_export, "show_export_success") as success,
            patch.object(report_export.QMessageBox, "critical") as critical,
            patch.object(report_export.QMessageBox, "warning") as warning,
            patch.object(report_export.QMessageBox, "question", return_value=report_export.QMessageBox.StandardButton.Yes),
        ):
            exported = report_export.export_saved_record_report(
                self.parent, repository, record, supplementary_dialog=lambda _: supplementary, renderer=renderer,
            )
        return exported, success, critical, warning

    def test_annual_supplementary_fields_reach_docx_and_audit(self):
        supplementary = {
            "enterprise_name": "报告企业", "social_credit_code": "测试信用代码", "legal_representative": "报告法定代表人",
            "address": "报告地址", "contact_person": "报告联系人", "preparer_name": "报告编制人", "phone": "12345678",
            "products_and_process": "报告工艺", "prepared_on": "2026-09-09", "supplementary_note": "报告说明",
        }
        for standard in (GYPSUM, CHEMICAL):
            with self.subTest(standard=standard):
                repository, outcome = self.annual(standard)
                self.assertTrue(outcome.successful, outcome.problems)
                record = outcome.record
                frozen = repository.get_raw_input_snapshot(record.record_id)
                destination = self.root / f"{standard}.docx"
                exported, success, critical, warning = self.export(repository, record, destination, supplementary)
                self.assertTrue(exported)
                success.assert_called_once()
                critical.assert_not_called()
                warning.assert_not_called()
                document = Document(destination)
                body = "\n".join([*(p.text for p in document.paragraphs), *(" ".join(row) for row in document_rows(document))])
                for value in supplementary.values():
                    self.assertIn(value, body)
                self.assertEqual(repository.get_latest_report_export_supplementary(record.record_id), supplementary)
                self.assertEqual(repository.list_audit(record.record_id)[-1].details["document_sha256"], sha256(destination.read_bytes()).hexdigest().upper())
                self.assertEqual(repository.get_raw_input_snapshot(record.record_id), frozen)
                self.assertEqual(repository.get(record.record_id), record)

    def test_carbon_latest_supplementary_defaults_and_process_override(self):
        repository, record = self.carbon()
        reporting = repository.get_reporting_snapshot(record.record_id)
        supplementary = {"enterprise_name": "本次主体", "products_and_process": "补充工艺", "contact_person": "", "prepared_on": "2026-09-09"}
        destination = self.root / "carbon.docx"
        self.assertTrue(self.export(repository, record, destination, supplementary)[0])
        rows = document_rows(Document(destination))
        self.assertIn(("主要产品及工艺", "补充工艺"), rows)
        self.assertEqual(repository.get_reporting_snapshot(record.record_id), reporting)

        def inspect(dialog):
            form = dialog.findChild(QFormLayout)
            fields = [
                (form.itemAt(row, QFormLayout.ItemRole.LabelRole).widget().text(), field.text(), field.accessibleName())
                for row in range(form.rowCount())
                if (item := form.itemAt(row, QFormLayout.ItemRole.FieldRole)) and isinstance(field := item.widget(), QLineEdit)
            ]
            self.assertIn(("企业名称", "本次主体", "企业名称"), fields)
            self.assertIn(("联系人", "", "联系人"), fields)
            self.assertIn(("主要产品及工艺", "补充工艺", "主要产品及工艺"), fields)
            buttons = dialog.findChild(QDialogButtonBox)
            self.assertEqual(buttons.button(QDialogButtonBox.StandardButton.Ok).text(), "继续导出")
            self.assertEqual(buttons.button(QDialogButtonBox.StandardButton.Cancel).text(), "取消")
            return QDialog.DialogCode.Rejected

        with patch.object(QDialog, "exec", new=inspect):
            self.assertIsNone(report_export.report_supplementary_dialog(self.parent, repository, record))

    def test_delete_during_dialog_or_render_never_replaces_destination_or_audits(self):
        for phase in ("dialog", "render"):
            with self.subTest(phase=phase):
                self.path = self.root / f"{phase}.sqlite"
                repository, record = self.carbon()
                other = SQLiteRecordRepository(self.path)
                destination = self.root / "existing.docx"
                destination.write_bytes(b"existing report")

                def delete():
                    self.assertTrue(other.delete(record.record_id, actor="second-window", reason="复核"))

                def dialog(*args, **kwargs):
                    delete()
                    return str(destination), ""

                def render(model):
                    content = render_report_docx(model)
                    self.assertTrue(any("2800" in value for row in document_rows(Document(BytesIO(content))) for value in row))
                    delete()
                    return content

                succeeded, success, critical, warning = self.export(
                    repository, record, destination, {"prepared_on": "2026-09-09"},
                    renderer=render if phase == "render" else None, file_dialog=dialog if phase == "dialog" else None,
                )
                self.assertFalse(succeeded)
                success.assert_not_called()
                critical.assert_called_once()
                self.assertIn("已删除", critical.call_args.args[2])
                warning.assert_not_called()
                self.assertEqual(destination.read_bytes(), b"existing report")
                self.assertEqual([item.action for item in repository.list_audit(record.record_id)], ["CREATE", "DELETE"])
                with closing(sqlite3.connect(self.path)) as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM report_export_history").fetchone()[0], 0)

    def test_export_that_acquires_the_write_lock_is_audited_before_concurrent_delete(self):
        repository, record = self.carbon()
        other = SQLiteRecordRepository(self.path)
        destination = self.root / "export-wins.docx"
        destination.write_bytes(b"existing report")
        began_delete = Event()
        connect_other = other._connection
        replace_file = os.replace
        deletion = None

        def connection_with_trace():
            connection = connect_other()
            connection.set_trace_callback(lambda sql: began_delete.set() if sql == "BEGIN IMMEDIATE" else None)
            return connection

        with ThreadPoolExecutor(max_workers=1) as executor:
            def publish(source, target):
                nonlocal deletion
                deletion = executor.submit(other.delete, record.record_id, actor="second-window", reason="复核")
                self.assertTrue(began_delete.wait(3))
                self.assertFalse(deletion.done())
                replace_file(source, target)

            with patch.object(other, "_connection", side_effect=connection_with_trace), patch.object(os, "replace", side_effect=publish):
                self.assertTrue(self.export(repository, record, destination, {})[0])
                self.assertTrue(deletion.result(timeout=5))

        self.assertTrue(any("2800" in value for row in document_rows(Document(destination)) for value in row))
        audit = repository.list_audit(record.record_id)
        self.assertEqual([entry.action for entry in audit], ["CREATE", "REPORT_EXPORT", "DELETE"])
        self.assertLessEqual(audit[1].occurred_at, audit[2].occurred_at)
        self.assertEqual(audit[1].details["document_sha256"], sha256(destination.read_bytes()).hexdigest().upper())

    def test_export_collision_after_path_selection_preserves_file_and_omits_audit(self):
        repository, record = self.carbon()
        destination = self.root / "new-name.docx"
        original_audit = repository.list_audit(record.record_id)

        def render(model):
            self.assertFalse(destination.exists())
            destination.write_bytes(b"another process's report")
            return render_report_docx(model)

        exported, success, critical, warning = self.export(repository, record, destination, {}, renderer=render)

        self.assertFalse(exported)
        self.assertEqual(destination.read_bytes(), b"another process's report")
        self.assertEqual(repository.list_audit(record.record_id), original_audit)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM report_export_history").fetchone()[0], 0)
        self.assertEqual(list(self.root.glob(".ghg-report-*.tmp")), [])
        success.assert_not_called()
        warning.assert_not_called()
        critical.assert_called_once()
        self.assertIn("目标位置已有同名文件", critical.call_args.args[2])

    def test_power_report_uses_frozen_external_sales_and_gross_purchase(self):
        for sold in (None, "0", "50"):
            with self.subTest(sold=sold):
                repository, outcome = self.annual(POWER, sold_power_mwh=sold)
                self.assertTrue(outcome.successful, outcome.problems)
                self.assertEqual(outcome.record.calculation_result.total_amount, Decimal("5"))
                report = build_saved_record_report(repository, outcome.record)
                rows = document_rows(Document(BytesIO(render_report_docx(report))))
                self.assertEqual([row for row in rows if row[0] == "外售电量"], [] if sold is None else [("外售电量", sold, "MWh")])

    def test_new_invalid_annual_text_is_located_and_never_persisted(self):
        repository, outcome = self.annual(GYPSUM, "甲\v乙")
        self.assertTrue(outcome.blocked)
        self.assertIn("企业名称", outcome.problems[0].message)
        self.assertIn("U+000B", outcome.problems[0].message)
        self.assertEqual(repository.list_all(), ())

    def test_new_invalid_carbon_reporting_text_is_located_and_never_persisted(self):
        period = AccountingPeriod(PeriodType.ANNUAL, date(2026, 1, 1), date(2026, 12, 31))
        value = CarbonMaterialInput(
            "carbon.input", "carbon.enterprise", "炭素企业", period, boundary_confirmed=True,
            reporting_data=CarbonReportingData(products_and_process="甲\v乙"),
        )
        repository = SQLiteRecordRepository(self.path)
        outcome = CarbonAccountingUseCase(CarbonMaterialCalculator(), repository).calculate(value)
        self.assertTrue(outcome.blocked)
        self.assertIn("主要产品及工艺", outcome.problems[0].message)
        self.assertIn("U+000B", outcome.problems[0].message)
        self.assertEqual(repository.list_all(), ())

    def test_invalid_new_supplementary_text_never_creates_a_file_or_audit(self):
        repository, outcome = self.annual(GYPSUM)
        destination = self.root / "invalid.docx"
        exported, success, critical, warning = self.export(
            repository, outcome.record, destination, {"supplementary_note": "甲\v乙"},
        )
        self.assertFalse(exported)
        self.assertFalse(destination.exists())
        self.assertEqual([entry.action for entry in repository.list_audit(outcome.record.record_id)], ["CREATE"])
        self.assertIn("补充说明", critical.call_args.args[2])
        self.assertIn("U+000B", critical.call_args.args[2])

    def test_legacy_xml_unsafe_record_exports_without_changing_frozen_text(self):
        repository, outcome = self.annual(GYPSUM)
        record = outcome.record
        snapshot = repository.get_raw_input_snapshot(record.record_id)
        snapshot["header"]["enterprise_name"] = "旧甲\v旧乙"
        legacy = replace(record, record_id="legacy.review", input_snapshot=replace(record.input_snapshot, enterprise_name="旧甲\v旧乙"))
        repository.create_with_details(
            legacy, raw_input=snapshot, trace_snapshot=repository.get_trace_snapshot(record.record_id),
            provenance_snapshot=repository.get_provenance_snapshot(record.record_id),
            reporting_snapshot=repository.get_reporting_snapshot(record.record_id),
        )
        destination = self.root / "legacy.docx"
        self.assertTrue(self.export(repository, legacy, destination, {})[0])
        document = Document(destination)
        body = "\n".join([*(p.text for p in document.paragraphs), *(" ".join(row) for row in document_rows(document))])
        self.assertIn("旧甲", body)
        self.assertIn("旧乙", body)
        self.assertIn("U+000B", body)
        self.assertEqual(repository.get_raw_input_snapshot(legacy.record_id), snapshot)
        self.assertEqual(repository.get(legacy.record_id), legacy)
