"""Shared user-selected location policy for exported files."""

from __future__ import annotations

from packages.ui.dialogs import MessageBox as QMessageBox

import logging
import os
import re
from datetime import date
from pathlib import Path
from typing import BinaryIO, Callable
from uuid import uuid4

from PySide6.QtCore import QStandardPaths, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QWidget

from packages.core.models import SettingEntry, Settings
from packages.core.repositories import SettingsRepository

_LOGGER = logging.getLogger(__name__)
EXPORT_DIRECTORY_SETTING_KEY = "export.directory"
EXPORT_PATH_OCCUPIED_MESSAGE = "目标位置已有同名文件。请重新选择保存位置。"
_INVALID_FILENAME_CHARACTERS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}


class ExportLocationError(RuntimeError):
    """Raised when an export location cannot be resolved safely."""


FileDialog = Callable[[QWidget, str, str, str], tuple[str, str]]


def open_exclusive_export_temporary_file(
    directory: Path, prefix: str, *, delete_on_close: bool = False,
) -> tuple[Path, BinaryIO]:
    """Open a sibling temporary file and retry only a filename collision."""
    flags = getattr(os, "O_TEMPORARY", 0) if delete_on_close else 0

    def opener(path: str, mode_flags: int) -> int:
        return os.open(path, mode_flags | flags, 0o600)

    for attempt in range(3):
        path = directory / f"{prefix}{uuid4().hex}.tmp"
        try:
            return path, open(path, "xb", opener=opener)
        except FileExistsError:
            if attempt == 2:
                raise


def sanitize_filename_component(
    value: object, *, fallback: str = "未命名", max_length: int = 80
) -> str:
    """Remove characters Windows cannot use in a filename."""
    text = _INVALID_FILENAME_CHARACTERS.sub("_", str(value or "").strip())
    text = re.sub(r"\s+", " ", text).strip(" .")
    if not text:
        text = fallback
    if text.upper() in _WINDOWS_RESERVED_NAMES:
        text = f"_{text}"
    return text[:max_length].rstrip(" .") or fallback


def report_export_filename(record: object) -> str:
    """Describe the enterprise, reporting period and accounting time."""
    snapshot = record.input_snapshot
    start, end = snapshot.period.start, snapshot.period.end
    start_text, end_text = str(start), str(end)
    period = f"{start_text}至{end_text}"
    if isinstance(start, date) and start == date(start.year, 1, 1) and end == date(start.year, 12, 31):
        period = f"{start.year}年度"
    enterprise = sanitize_filename_component(snapshot.enterprise_name, fallback="未填写企业", max_length=48)
    parts = ["温室气体排放核算报告", enterprise, period]
    created_at = getattr(record, "created_at", None)
    if created_at is not None:
        parts.append(created_at.astimezone().strftime("核算于%Y%m%d-%H%M%S"))
    return "_".join(parts) + "（编制稿）.docx"


def template_export_filename(
    standard_id: object, template_version: object, *, template_kind: str = "输入模板",
) -> str:
    """Build a Windows-safe input-template filename with its registered version."""
    standard = sanitize_filename_component(standard_id, fallback="标准", max_length=64)
    version = sanitize_filename_component(template_version, fallback="当前版本", max_length=24)
    kind = sanitize_filename_component(template_kind, fallback="输入模板", max_length=24)
    return f"{standard}_{kind}_v{version}.xlsx"


def _system_documents_location() -> Path | None:
    location = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.DocumentsLocation
    )
    return Path(location) if location else None


class ExportLocationService:
    """Resolve and persist the shared export directory preference.

    The default is resolved from the operating system Documents location. The
    directory is created only when an export is started, not when this service
    is constructed or when a setting is merely displayed.
    """

    def __init__(
        self,
        settings_repository: SettingsRepository | None = None,
        *,
        documents_location_provider: Callable[[], Path | None] | None = None,
    ) -> None:
        self.settings_repository = settings_repository
        self._documents_location_provider = (
            documents_location_provider or _system_documents_location
        )

    def documents_location(self) -> Path | None:
        return self._documents_location_provider()

    def default_directory(self) -> Path:
        documents = self.documents_location()
        if documents is None:
            raise ExportLocationError("系统未提供“文档”文件夹位置。")
        return documents / "青舟温室气体核算" / "导出文件"

    def preferred_directory(self) -> Path:
        if self.settings_repository is not None:
            settings = self.settings_repository.load()
            selected = next(
                (
                    entry.value
                    for entry in settings.entries
                    if entry.key == EXPORT_DIRECTORY_SETTING_KEY
                ),
                None,
            )
            if selected:
                directory = Path(selected).expanduser()
                if not directory.is_absolute():
                    raise ExportLocationError("已保存的请选择完整的导出文件夹路径。")
                return directory
        return self.default_directory()

    def display_directory(self) -> Path:
        """Return the active path for settings display without creating it."""
        return self.preferred_directory()

    def set_preferred_directory(self, directory: str | Path) -> Path:
        if self.settings_repository is None:
            raise ExportLocationError("无法读取本地导出设置。")
        value = str(directory).strip()
        if not value:
            raise ExportLocationError("请选择导出文件夹。")
        selected = Path(value).expanduser()
        if not selected.is_absolute():
            raise ExportLocationError("请选择完整的导出文件夹路径。")
        save_entry = getattr(self.settings_repository, "save_entry", None)
        if callable(save_entry):
            save_entry(SettingEntry(EXPORT_DIRECTORY_SETTING_KEY, str(selected)))
            return selected

        current = self.settings_repository.load()
        values = {entry.key: entry.value for entry in current.entries}
        values[EXPORT_DIRECTORY_SETTING_KEY] = str(selected)
        self.settings_repository.save(
            Settings(
                settings_id=current.settings_id,
                entries=tuple(
                    SettingEntry(key, item) for key, item in sorted(values.items())
                ),
            )
        )
        return selected

    def prepare_dialog_path(self, filename: str) -> Path:
        """Create the preferred directory for an export attempt and return its target."""
        directory = self.preferred_directory()
        directory.mkdir(parents=True, exist_ok=True)
        probe_path, probe = open_exclusive_export_temporary_file(directory, ".qz-export-check-", delete_on_close=True)
        probe.close()
        if not getattr(os, "O_TEMPORARY", 0):
            probe_path.unlink()
        filename_path = Path(filename).name
        stem = sanitize_filename_component(
            Path(filename_path).stem, fallback="导出文件", max_length=160
        )
        suffix = Path(filename_path).suffix
        if suffix and not re.fullmatch(r"\.[A-Za-z0-9]{1,10}", suffix):
            suffix = ""
        return directory / f"{stem}{suffix}"

    def explicit_browse_start_path(self, filename: str) -> str:
        """Start the explicit chooser in the OS Documents folder after a path failure."""
        documents = self.documents_location()
        if documents is not None:
            safe_name = sanitize_filename_component(
                Path(filename).stem, fallback="导出文件", max_length=160
            )
            suffix = Path(filename).suffix
            if suffix and not re.fullmatch(r"\.[A-Za-z0-9]{1,10}", suffix):
                suffix = ""
            return str(documents / f"{safe_name}{suffix}")
        return ""


def service_for_parent(parent: QWidget) -> ExportLocationService:
    """Read the service installed by desktop composition, with a system default."""
    current: QWidget | None = parent
    while current is not None:
        service = getattr(current, "export_location_service", None)
        if isinstance(service, ExportLocationService):
            return service
        current = current.parentWidget()
    return ExportLocationService()


def _save_file_dialog(parent: QWidget, title: str, filename: str, filter_text: str) -> tuple[str, str]:
    """Defer overwrite decisions to the caller so every target is confirmed once."""
    return QFileDialog.getSaveFileName(
        parent,
        title,
        filename,
        filter_text,
        options=QFileDialog.Option.DontConfirmOverwrite,
    )


def choose_export_path(
    parent: QWidget,
    title: str,
    filename: str,
    filter_text: str,
    *,
    location_service: ExportLocationService | None = None,
    file_dialog: FileDialog | None = None,
) -> tuple[str, str]:
    """Open a save dialog with the shared path and make failures explicit."""
    service = location_service or service_for_parent(parent)
    try:
        initial_path = service.prepare_dialog_path(filename)
    except Exception:
        _LOGGER.warning("Preferred export directory is unavailable", exc_info=True)
        QMessageBox.warning(
            parent,
            "默认导出位置不可用",
            "无法创建或访问默认导出文件夹。请在随后打开的窗口中选择可以保存文件的位置。",
        )
        initial_path = service.explicit_browse_start_path(filename)
    dialog = file_dialog or _save_file_dialog
    return dialog(parent, title, str(initial_path), filter_text)


def confirm_export_overwrite(parent: QWidget, path: Path, file_type: str) -> bool | None:
    """Return whether replacement was approved, or None if the user cancelled."""
    if not os.path.lexists(path):
        return False
    if QMessageBox.question(
        parent,
        "确认覆盖文件",
        f"同名 {file_type} 已存在：\n{path}\n是否覆盖？",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
        button_texts={QMessageBox.StandardButton.Yes: "替换"},
    ) == QMessageBox.StandardButton.Yes:
        return True
    return None


def choose_excel_template_path(parent: QWidget, title: str, filename: str) -> tuple[Path, bool] | None:
    """Choose a template target and confirm replacing an existing workbook."""
    target, _ = choose_export_path(parent, title, filename, "Excel 工作簿 (*.xlsx)")
    if not target:
        return None
    path = Path(target)
    if path.suffix.lower() != ".xlsx":
        path = path.with_suffix(".xlsx")
    overwrite = confirm_export_overwrite(parent, path, "Excel 模板")
    if overwrite is None:
        return None
    return path, overwrite


def open_export_directory(directory: str | Path) -> bool:
    """Ask Windows to open the folder containing a saved export."""
    return bool(QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(directory).resolve()))))


def show_export_success(
    parent: QWidget,
    title: str,
    message: str,
    path: str | Path,
) -> bool:
    """Show the saved path and offer a direct action to open its folder."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Information)
    box.setWindowTitle(title)
    box.setText(message)
    open_button = box.addButton("打开文件夹", QMessageBox.ButtonRole.AcceptRole)
    box.addButton(QMessageBox.StandardButton.Close)
    box.exec()
    if box.clickedButton() == open_button:
        return open_export_directory(Path(path).parent)
    return False


__all__ = [
    "EXPORT_DIRECTORY_SETTING_KEY",
    "EXPORT_PATH_OCCUPIED_MESSAGE",
    "ExportLocationError",
    "ExportLocationService",
    "choose_excel_template_path",
    "choose_export_path",
    "confirm_export_overwrite",
    "open_export_directory",
    "report_export_filename",
    "sanitize_filename_component",
    "service_for_parent",
    "show_export_success",
    "template_export_filename",
]
