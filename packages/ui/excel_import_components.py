"""Presentation-only components for the Appendix B workbook import page."""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .design_tokens import (
    BORDER,
    CARD_BACKGROUND,
    PRIMARY_TEXT,
    SECONDARY_TEXT,
    STATUS_ABOLISHED,
    STATUS_CURRENT,
    STATUS_UPCOMING,
    SURFACE_MUTED,
)


class ExcelImportPreviewPanel(QFrame):
    """Show workbook/unit checks and cell-location details without business logic."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("excelImportPreviewPanel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.summary = QLabel("尚未检查工作簿。", self)
        self.summary.setObjectName("excelImportSummary")
        self.summary.setWordWrap(True)
        self.summary.setAccessibleName("工作簿检查状态")
        layout.addWidget(self.summary)

        self.units = QTableWidget(0, 3, self)
        self.units.setObjectName("excelImportUnitTable")
        self.units.setHorizontalHeaderLabels(("核算单元", "检查状态", "预览排放总量"))
        self.units.verticalHeader().setVisible(False)
        self.units.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.units.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.units.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.units.setAlternatingRowColors(True)
        self.units.setWordWrap(True)
        self.units.setMinimumHeight(86)
        self.units.setMaximumHeight(300)
        header = self.units.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.units.setStyleSheet(
            f"QTableWidget#excelImportUnitTable {{ background: {CARD_BACKGROUND}; border: 1px solid {BORDER}; gridline-color: {BORDER}; selection-background-color: {SURFACE_MUTED}; selection-color: {PRIMARY_TEXT}; }}\n"
            f"QTableWidget#excelImportUnitTable QHeaderView::section {{ background: {SURFACE_MUTED}; color: {SECONDARY_TEXT}; border: none; border-bottom: 1px solid {BORDER}; padding: 6px; font-weight: 600; }}"
        )
        self.units.setAccessibleName("核算单元检查结果")
        self.units.setAccessibleDescription("每行显示一个核算单元的检查状态和非正式预览总量；选择行可查看错误位置和提醒。")
        layout.addWidget(self.units)

        self.details = QTextEdit(self)
        self.details.setObjectName("excelImportPreview")
        self.details.setReadOnly(True)
        self.details.setMinimumHeight(160)
        self.details.setMaximumHeight(280)
        self.details.setPlaceholderText("选择核算单元后，这里显示需要修正的单元格位置和导入提醒。")
        self.details.setAccessibleName("导入检查详情")
        self.details.setStyleSheet(
            f"QTextEdit#excelImportPreview {{ background: {SURFACE_MUTED}; border: 1px solid {BORDER}; border-radius: 6px; padding: 10px; min-height: 160px; max-height: 280px; font-size: 14px; color: {PRIMARY_TEXT}; }}"
        )
        layout.addWidget(self.details)

        self.technical_toggle = QToolButton(self)
        self.technical_toggle.setText("技术详情")
        self.technical_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.technical_toggle.setCheckable(True)
        self.technical_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.technical_toggle.hide()
        layout.addWidget(self.technical_toggle, alignment=Qt.AlignmentFlag.AlignLeft)
        self.technical_details = QLabel(self)
        self.technical_details.setTextFormat(Qt.TextFormat.PlainText)
        self.technical_details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.technical_details.setWordWrap(True)
        self.technical_details.hide()
        layout.addWidget(self.technical_details)
        self.technical_toggle.toggled.connect(self._toggle_technical_details)

    def set_summary(self, text: str, *, state: str = "info") -> None:
        self.summary.setText(text)
        color = {
            "success": STATUS_CURRENT,
            "error": STATUS_ABOLISHED,
            "warning": STATUS_UPCOMING,
        }.get(state, SECONDARY_TEXT)
        self.summary.setStyleSheet(f"color: {color}; font-weight: 600; padding: 2px 0;")

    def set_units(
        self,
        rows: Iterable[tuple[str, str, str]],
        *,
        selectable: bool = True,
    ) -> None:
        values = tuple(rows)
        self.units.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
            if selectable
            else QAbstractItemView.SelectionMode.NoSelection
        )
        self.units.setVisible(bool(values))
        self.units.setRowCount(len(values))
        for row_index, row_values in enumerate(values):
            for column_index, text in enumerate(row_values):
                item = QTableWidgetItem(text)
                flags = Qt.ItemFlag.ItemIsEnabled
                if selectable:
                    flags |= Qt.ItemFlag.ItemIsSelectable
                item.setFlags(flags)
                self.units.setItem(row_index, column_index, item)
            self.units.setRowHeight(row_index, 42)
        self.units.setFixedHeight(min(300, 86 + max(0, len(values) - 1) * 42))
        self.units.clearSelection()
        if values and selectable:
            self.units.selectRow(0)

    def set_empty(self, message: str, *, state: str = "info") -> None:
        self.set_summary(message, state=state)
        self.set_units(())
        self.details.clear()
        self.details.hide()
        self.set_technical_details("")

    def set_details(self, text: str) -> None:
        self.details.setVisible(bool(text))
        self.details.setPlainText(text)

    def set_technical_details(self, text: str) -> None:
        self.technical_toggle.setChecked(False)
        self.technical_details.setText(text)
        self.technical_toggle.setVisible(bool(text))

    def _toggle_technical_details(self, expanded: bool) -> None:
        self.technical_details.setVisible(expanded)
        self.technical_toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)


__all__ = ["ExcelImportPreviewPanel"]
