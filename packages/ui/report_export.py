"""Shared Word export flow for immutable saved accounting records."""

from __future__ import annotations

from packages.ui.dialogs import MessageBox as QMessageBox

from contextlib import contextmanager
from datetime import date
import hashlib
import logging
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QScrollArea,
    QVBoxLayout,
    QFormLayout,
    QLineEdit,
    QPushButton,
    QLabel,
    QTextEdit,
    QWidget,
)

from packages.application.standard_registry import StandardRegistry
from packages.application.reporting import ReportModel, build_saved_record_report
from packages.application.reporting.supplementary import CARBON_REVIEW_KEYS, CARBON_STANDARD, EXPORT_EVIDENCE_FIELDS, identity_fields, report_supplementary_fields, supplementary_defaults
from packages.core.models import AccountingRecord
from packages.core.repositories import RecordRepository, ReportRecordUnavailableError
from packages.core.xml_text import unsupported_xml_character, xml_display_text
from packages.infrastructure.export_files import publish_export_file
from packages.infrastructure.reporting import render_report_docx
from .export_location import (
    EXPORT_PATH_OCCUPIED_MESSAGE,
    ExportLocationService,
    choose_export_path,
    confirm_export_overwrite,
    open_exclusive_export_temporary_file,
    report_export_filename,
    service_for_parent,
    show_export_success,
)

_LOGGER = logging.getLogger(__name__)


class SupplementaryDialog(Protocol):
    def __call__(self, record: AccountingRecord) -> dict[str, object] | None: ...


class FileDialog(Protocol):
    def __call__(self, parent: QWidget, title: str, default_name: str, filter_text: str) -> tuple[str, str]: ...


class Renderer(Protocol):
    def __call__(self, model: ReportModel) -> bytes: ...


def write_report_atomically(path: Path, content: bytes, *, overwrite: bool = True) -> None:
    """Publish a target only after the complete report has been written."""
    with _staged_report(path, content) as temporary_path:
        publish_export_file(temporary_path, path, overwrite=overwrite)


@contextmanager
def _staged_report(path: Path, content: bytes):
    temporary_path: Path | None = None
    try:
        temporary_path, temporary_file = open_exclusive_export_temporary_file(path.parent, ".ghg-report-")
        with temporary_file:
            temporary_file.write(content)
            temporary_file.flush()
        yield temporary_path
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                _LOGGER.exception("Unable to remove temporary report file %s", temporary_path)


def report_supplementary_dialog(
    parent: QWidget,
    record_repository: RecordRepository,
    record: AccountingRecord,
) -> dict[str, object] | None:
    """Collect per-export details without changing the saved record."""
    reporting_getter = getattr(record_repository, "get_reporting_snapshot", None)
    reporting = reporting_getter(record.record_id) if callable(reporting_getter) else {}
    reporting = reporting if isinstance(reporting, dict) else {}
    history_getter = getattr(record_repository, "get_latest_report_export_supplementary", None)
    previous = history_getter(record.record_id) if callable(history_getter) else {}
    previous = previous if isinstance(previous, dict) else {}
    defaults = supplementary_defaults(record, reporting, date.today().isoformat())
    defaults.update(previous)
    dialog = QDialog(parent)
    dialog.setWindowTitle("报告补充信息")
    layout = QVBoxLayout(dialog)
    scroll = QScrollArea(dialog)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    fields_panel = QWidget(scroll)
    form = QFormLayout(fields_panel)
    scroll.setWidget(fields_panel)
    layout.addWidget(scroll)
    period = record.input_snapshot.period
    heading = QLabel("Word 核算报告", dialog)
    heading.setObjectName("cardTitle")
    form.addRow(heading)
    context = QLabel(f"核算期间　{period.start} 至 {period.end}\n以下信息用于本次报告，核算数据取自已保存记录。", dialog)
    context.setWordWrap(True)
    form.addRow(context)
    widgets: dict[str, QLineEdit] = {}
    def add_fields(target, definitions):
        for key, label in definitions:
            edit = QLineEdit(dialog)
            edit.setAccessibleName(label)
            edit.setText(xml_display_text(str(defaults.get(key) or "")))
            widgets[key] = edit
            target.addRow(label, edit)

    add_fields(form, report_supplementary_fields(record.standard_id))
    extra = identity_fields(record.standard_id)
    if extra:
        toggle = QPushButton("填写表 B.1 的登记、联系方式与核算边界", dialog)
        toggle.setCheckable(True)
        panel = QWidget(dialog)
        add_fields(QFormLayout(panel), extra)
        panel.setVisible(False)
        toggle.toggled.connect(panel.setVisible)
        form.addRow(toggle)
        form.addRow(panel)
    evidence_widgets = {}
    for key, label in EXPORT_EVIDENCE_FIELDS:
        edit = QTextEdit(dialog)
        edit.setAccessibleName(label)
        edit.setMaximumHeight(90)
        edit.setPlainText(xml_display_text(str(defaults.get(key) or "")))
        evidence_widgets[key] = edit
        form.addRow(label, edit)
    prepared_on = QDateEdit(dialog)
    prepared_on.setAccessibleName("编制日期")
    prepared_on.setCalendarPopup(True)
    prepared_on.setDisplayFormat("yyyy-MM-dd")
    try:
        parsed_date = QDate.fromString(str(defaults["prepared_on"] or ""), "yyyy-MM-dd")
        prepared_on.setDate(parsed_date if parsed_date.isValid() else QDate.currentDate())
    except ValueError:
        prepared_on.setDate(QDate.currentDate())
    form.addRow("编制日期", prepared_on)
    note = QTextEdit(dialog)
    note.setAccessibleName("补充说明")
    note.setMaximumHeight(90)
    note.setPlainText(xml_display_text(str(defaults["supplementary_note"] or "")))
    form.addRow("补充说明", note)
    ok = QDialogButtonBox.StandardButton.Ok
    cancel = QDialogButtonBox.StandardButton.Cancel
    buttons = QDialogButtonBox(ok | cancel, dialog)
    buttons.button(ok).setProperty("visualRole", "primary")
    buttons.button(ok).setText("继续导出")
    buttons.button(cancel).setText("取消")
    def review_and_accept():
        if record.standard_id == CARBON_STANDARD:
            missing = [edit for key, edit in widgets.items() if key in CARBON_REVIEW_KEYS and not edit.text().strip()]
            warnings = list(dict.fromkeys(problem.message for problem in (*record.problems, *record.calculation_result.problems)
                                          if problem.code.startswith("CAR-REVIEW-")))
            messages = []
            if missing:
                messages.append("以下报告资料尚未填写：" + "、".join(edit.accessibleName() for edit in missing) + "。继续导出时相应项目将留空或显示破折号。")
            if warnings:
                messages.append("本次核算还有以下事项待核对：" + "\n" + "\n".join(warnings))
            if messages:
                yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
                answer = QMessageBox.question(dialog, "报告完整性检查", "\n\n".join(messages), yes | no, no,
                                              button_texts={no: "返回补充", yes: "仍然导出"})
                if answer != yes:
                    if missing:
                        missing[0].setFocus()
                        scroll.ensureWidgetVisible(missing[0])
                    return
        dialog.accept()

    buttons.accepted.connect(review_and_accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    available = dialog.screen().availableGeometry()
    dialog.resize(min(560, available.width()), min(fields_panel.sizeHint().height() + buttons.sizeHint().height() + 40,
                                                   max(260, available.height() - 64)))
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    result: dict[str, object] = {key: edit.text().strip() for key, edit in widgets.items()}
    result.update((key, edit.toPlainText().strip()) for key, edit in evidence_widgets.items())
    result["prepared_on"] = prepared_on.date().toString("yyyy-MM-dd")
    result["supplementary_note"] = note.toPlainText().strip()
    return result


def export_saved_record_report(
    parent: QWidget,
    record_repository: RecordRepository,
    record: AccountingRecord,
    *,
    supplementary_dialog: SupplementaryDialog | None = None,
    file_dialog: FileDialog | None = None,
    export_location_service: ExportLocationService | None = None,
    renderer: Renderer | None = None,
    standard_registry: StandardRegistry | None = None,
) -> bool:
    """Run the shared collect, render, atomic-save, and audit flow for one Record."""
    collect = supplementary_dialog or (
        lambda selected: report_supplementary_dialog(parent, record_repository, selected)
    )
    try:
        supplementary = collect(record)
    except Exception:
        _LOGGER.exception("Unable to read report supplementary information for record %s", record.record_id)
        QMessageBox.critical(
            parent,
            "报告未导出",
            "无法读取报告补充信息，报告未生成或保存，正式记录未修改。请检查后重试。",
        )
        return False
    if supplementary is None:
        return False
    fields = report_supplementary_fields(record.standard_id) + identity_fields(record.standard_id) + EXPORT_EVIDENCE_FIELDS
    for key, label in (*fields, ("prepared_on", "编制日期"), ("supplementary_note", "补充说明")):
        if character := unsupported_xml_character(supplementary.get(key)):
            QMessageBox.critical(parent, "报告未导出", f"{label}含不支持的字符 {character}，请删除该字符后重试。")
            return False

    suffix = ".docx"
    default_name = report_export_filename(record)
    location_service = export_location_service or service_for_parent(parent)
    target, _ = choose_export_path(
        parent,
        "保存 Word 核算报告",
        default_name,
        "Word 文档 (*.docx)",
        location_service=location_service,
        file_dialog=file_dialog,
    )
    if not target:
        return False
    path = Path(target)
    if path.suffix.lower() != suffix:
        path = path.with_suffix(suffix)
    overwrite = confirm_export_overwrite(parent, path, "Word 文件")
    if overwrite is None:
        return False

    try:
        report = build_saved_record_report(
            record_repository, record,
            supplementary_info=supplementary, standard_registry=standard_registry,
        )
        document_bytes = (renderer or render_report_docx)(report)
    except ReportRecordUnavailableError:
        _show_record_deleted(parent)
        return False
    except Exception:
        _LOGGER.exception("Unable to generate Word report for record %s", record.record_id)
        QMessageBox.critical(
            parent,
            "报告文件未保存",
            f"无法生成 Word 核算报告，文件未保存。\n目标位置：\n{path}\n请检查后重试。",
        )
        return False
    event = dict(
        export_id=f"report-export.{uuid4().hex}",
        format="DOCX",
        template_version=report.schema_version,
        document_filename=path.name,
        document_sha256=hashlib.sha256(document_bytes).hexdigest(),
        supplementary_info=supplementary,
        actor="current_user",
    )
    publisher = getattr(record_repository, "publish_report_export", None)
    history_writer = getattr(record_repository, "record_report_export", None)
    published = False
    try:
        if callable(publisher):
            with _staged_report(path, document_bytes) as temporary_path:
                def publish() -> None:
                    nonlocal published
                    publish_export_file(temporary_path, path, overwrite=overwrite)
                    published = True

                publisher(record.record_id, publish, **event)
        else:
            write_report_atomically(path, document_bytes, overwrite=overwrite)
            published = True
            if not callable(history_writer):
                raise RuntimeError("report export audit writer is unavailable")
            history_writer(record.record_id, **event)
    except ReportRecordUnavailableError:
        _show_record_deleted(parent)
        return False
    except Exception as error:
        _LOGGER.exception("Unable to complete Word report export for record %s at %s", record.record_id, path)
        if published:
            QMessageBox.warning(
                parent,
                "报告已保存，审计未完成",
                f"Word 核算报告已保存到：\n{path}\n该文件可使用；导出审计未完成，正式记录未改。请保留该文件，并保存诊断信息以便排查。",
            )
        elif isinstance(error, FileExistsError):
            QMessageBox.critical(parent, "报告文件未保存", f"{EXPORT_PATH_OCCUPIED_MESSAGE}\n{path}")
        else:
            QMessageBox.critical(
                parent,
                "报告文件未保存",
                f"无法完成 Word 核算报告导出，文件未保存。\n目标位置：\n{path}\n请检查后重试。",
            )
        return False
    show_export_success(
        parent,
        "报告已导出",
        f"Word 核算报告已保存到：\n{path}",
        path,
    )
    return True


def _show_record_deleted(parent: QWidget) -> None:
    QMessageBox.critical(parent, "报告未导出", "该核算记录已删除，报告文件未保存。请刷新核算记录列表。")


__all__ = [
    "export_saved_record_report",
    "report_supplementary_dialog",
    "write_report_atomically",
]
