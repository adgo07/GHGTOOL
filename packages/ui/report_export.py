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
from packages.application.reporting.supplementary import EXPORT_EVIDENCE_FIELDS, identity_fields, report_supplementary_fields, supplementary_defaults
from packages.core.models import AccountingRecord
from packages.user_copy import DRAFT_REPORT, DRAFT_REPORT_NOTICE, EXPORT_REPORT, RECORD_MISSING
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
    identity = report_supplementary_fields(record.standard_id) + identity_fields(record.standard_id)
    # Only fields without a place in the accounting form may be edited for this export.
    saved_fields = {"enterprise_name"}
    if record.standard_id == "gbt_32151_34_2024":
        saved_fields.update({
            "organization_nature", "industry", "social_credit_code", "legal_representative",
            "preparer_name", "phone", "products_and_process",
        })
    saved_fields.update(key for key, _ in identity if defaults.get(key) not in (None, ""))
    for key, _ in identity:
        if defaults.get(key) in (None, "") and key in previous:
            defaults[key] = previous[key]
    for key, _ in (*EXPORT_EVIDENCE_FIELDS, ("supplementary_note", "")):
        if key in previous:
            defaults[key] = previous[key]
    dialog = QDialog(parent)
    dialog.setWindowTitle(EXPORT_REPORT)
    layout = QVBoxLayout(dialog)
    scroll = QScrollArea(dialog)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    fields_panel = QWidget(scroll)
    form = QFormLayout(fields_panel)
    scroll.setWidget(fields_panel)
    layout.addWidget(scroll)
    period = record.input_snapshot.period
    context = QLabel(
        f"核算期间　{period.start} 至 {period.end}\n"
        "已保存的主体资料取自这条核算记录。修改项目资料后，请重新核算。\n"
        f"{DRAFT_REPORT_NOTICE}",
        dialog,
    )
    context.setWordWrap(True)
    form.addRow(context)
    editable: dict[str, QLineEdit] = {}
    for key, label in identity:
        if key not in saved_fields:
            continue
        edit = QLineEdit(dialog)
        edit.setAccessibleName(label)
        edit.setReadOnly(True)
        edit.setPlaceholderText(RECORD_MISSING)
        edit.setText(xml_display_text(str(defaults.get(key) or "")))
        form.addRow(label, edit)
    export_fields = tuple((key, label) for key, label in identity if key not in saved_fields)
    if export_fields:
        toggle = QPushButton("补充报告所需的其他资料（仅用于导出）", dialog)
        toggle.setCheckable(True)
        panel = QWidget(dialog)
        export_form = QFormLayout(panel)
        for key, label in export_fields:
            edit = QLineEdit(dialog)
            edit.setAccessibleName(label)
            edit.setText(xml_display_text(str(defaults.get(key) or "")))
            editable[key] = edit
            export_form.addRow(label, edit)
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
    buttons.button(ok).setText("选择保存位置")
    buttons.button(cancel).setText("取消")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    available = dialog.screen().availableGeometry()
    dialog.resize(min(560, available.width()), min(fields_panel.sizeHint().height() + buttons.sizeHint().height() + 40,
                                                   max(260, available.height() - 64)))
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    result: dict[str, object] = {
        key: xml_display_text(str(defaults[key])) for key in saved_fields if defaults.get(key) not in (None, "")
    }
    result.update((key, edit.text().strip()) for key, edit in editable.items())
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
            "编制稿未保存",
            "无法读取核算记录中的报告资料。请刷新核算记录列表后重试。",
        )
        return False
    if supplementary is None:
        return False
    fields = report_supplementary_fields(record.standard_id) + identity_fields(record.standard_id) + EXPORT_EVIDENCE_FIELDS
    for key, label in (*fields, ("prepared_on", "编制日期"), ("supplementary_note", "补充说明")):
        if character := unsupported_xml_character(supplementary.get(key)):
            QMessageBox.critical(parent, "编制稿未保存", f"{label}含不支持的字符 {character}，请删除该字符后重试。")
            return False

    suffix = ".docx"
    default_name = report_export_filename(record)
    location_service = export_location_service or service_for_parent(parent)
    target, _ = choose_export_path(
        parent,
        f"保存 {DRAFT_REPORT}",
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
            "编制稿未保存",
            f"无法生成 Word 文档。请核对编制信息后重试。\n所选位置：\n{path}",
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
                "编制稿已保存",
                f"已保存到：\n{path}\n系统未记录本次导出。请保留文件并联系维护人员。",
            )
        elif isinstance(error, FileExistsError):
            QMessageBox.critical(parent, "编制稿未保存", f"{EXPORT_PATH_OCCUPIED_MESSAGE}\n{path}")
        else:
            QMessageBox.critical(
                parent,
                "编制稿未保存",
                f"无法写入所选位置。请选择其他文件夹后重试。\n{path}",
            )
        return False
    show_export_success(
        parent,
        "编制稿已保存",
        f"已保存到：\n{path}\n\n正式提交前，请按编制稿中的提示补齐所需资料及附表。",
        path,
    )
    return True


def _show_record_deleted(parent: QWidget) -> None:
    QMessageBox.critical(parent, "编制稿未保存", "该核算记录已删除。请刷新核算记录列表。")


__all__ = [
    "export_saved_record_report",
    "report_supplementary_dialog",
    "write_report_atomically",
]
