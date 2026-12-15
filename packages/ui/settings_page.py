"""Desktop settings page."""

from __future__ import annotations

import logging

from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget

from packages.ui.dialogs import MessageBox as QMessageBox

from .export_location import service_for_parent
from .page_base import BasePage
from .view_models import AppRoute, ShellViewModel


_LOGGER = logging.getLogger(__name__)


class SettingsPage(BasePage):
    """Product-wide export settings."""

    def __init__(self, view_model: ShellViewModel, parent: QWidget | None = None) -> None:
        from .business_page_style import InfoTip, surface
        super().__init__(AppRoute.SETTINGS, parent)
        self.export_location_service = service_for_parent(self)
        self.add_header("设置")
        self.home_back_button = QPushButton("返回首页", self)
        self.home_back_button.setObjectName("settingsBackHomeButton")
        self.home_back_button.clicked.connect(lambda: self.window().centralWidget().navigate(AppRoute.HOME))
        self.header_actions.addWidget(self.home_back_button)
        self.home_back_button.hide()
        options, options_layout = surface("统一导出文件夹", self, "settingsExportSurface")
        export_heading = options_layout.itemAt(0).widget()
        row = QHBoxLayout()
        row.setSpacing(12)
        self.export_directory_path = QLineEdit(options)
        self.export_directory_path.setObjectName("exportDirectoryPath")
        self.export_directory_path.setReadOnly(True)
        export_heading.setBuddy(self.export_directory_path)
        self.export_directory_path.setAccessibleName(export_heading.text())
        row.addWidget(self.export_directory_path, 1)
        self.choose_export_directory_button = QPushButton("更改…", options)
        self.choose_export_directory_button.setObjectName("chooseExportDirectoryButton")
        self.choose_export_directory_button.clicked.connect(self._choose_export_directory)
        row.addWidget(self.choose_export_directory_button)
        row.addWidget(InfoTip(
            "导出位置说明",
            "Word 核算报告与 Excel 填报模板共用此文件夹。首次导出时创建文件夹。单次另存仅用于当前文件。",
            options,
        ))
        options_layout.addLayout(row)
        self.export_directory_status = QLabel(options)
        self.export_directory_status.setObjectName("exportDirectoryStatus")
        self.export_directory_status.setWordWrap(True)
        options_layout.addWidget(self.export_directory_status)
        self.body_layout.addWidget(options)
        if view_model.app_version:
            about, layout = surface(f"关于 · {view_model.product_name} {view_model.app_version}", self)
            for name, directory in view_model.data_locations:
                row = QHBoxLayout()
                row.addWidget(QLabel(f"{name}文件夹", about))
                path = QLineEdit(directory, about)
                path.setAccessibleName(f"{name}文件夹")
                path.setReadOnly(True)
                path.setCursorPosition(0)
                row.addWidget(path, 1)
                layout.addLayout(row)
            self.body_layout.addWidget(about)
        self.body_layout.addStretch(1)
        self._refresh_export_directory_display()


    def _refresh_export_directory_display(self) -> None:
        try:
            directory = self.export_location_service.display_directory()
        except Exception:
            _LOGGER.exception("Unable to read the preferred export directory")
            try:
                fallback_display = self.export_location_service.default_directory()
            except Exception:
                fallback_display = None
            self.export_directory_path.setText(str(fallback_display or ""))
            self.export_directory_path.setToolTip(self.export_directory_path.text())
            self.export_directory_path.setAccessibleDescription(self.export_directory_path.text())
            self.export_directory_path.setCursorPosition(0)
            can_save = self.export_location_service.settings_repository is not None
            self.choose_export_directory_button.setEnabled(can_save)
            self.export_directory_status.setText(
                "无法读取导出文件夹设置。请选择新位置后重试。"
                if can_save
                else "无法读取系统文档目录，且用户设置存储未配置。"
            )
            self.export_directory_status.show()
            return

        self.export_directory_path.setText(str(directory))
        self.export_directory_path.setToolTip(str(directory))
        self.export_directory_path.setAccessibleDescription(str(directory))
        self.export_directory_path.setCursorPosition(0)
        can_save = self.export_location_service.settings_repository is not None
        self.choose_export_directory_button.setEnabled(can_save)
        self.export_directory_status.setText("" if can_save else "当前路径可用于导出，但无法保存修改。")
        self.export_directory_status.setVisible(not can_save)

    def _choose_export_directory(self) -> None:
        if self.export_location_service.settings_repository is None:
            QMessageBox.warning(
                self,
                "无法保存设置",
                "用户设置存储未配置，无法保存统一导出文件夹。",
            )
            return
        selected = QFileDialog.getExistingDirectory(
            self,
            "选择统一导出文件夹",
            self.export_directory_path.text(),
        )
        if not selected:
            return
        try:
            self.export_location_service.set_preferred_directory(selected)
        except Exception:
            _LOGGER.exception("Unable to save the preferred export directory")
            QMessageBox.critical(
                self,
                "导出文件夹未更改",
                "无法保存统一导出文件夹设置。请检查用户设置数据库和所选路径后重试。",
            )
            self._refresh_export_directory_display()
            return
        self._refresh_export_directory_display()
