"""Presentation-only components for the Appendix B workbook import page."""

from __future__ import annotations

from collections.abc import Iterable
from html import escape
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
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

    def set_empty(self, message: str) -> None:
        self.set_summary(message)
        self.set_units(())
        self.details.clear()
        self.details.hide()

    def set_details(self, text: str) -> None:
        self.details.setVisible(bool(text))
        self.details.setPlainText(text)

    def set_unit_details(self, summary, diagnostics):
        paragraphs = "".join(f"<p>{escape(line)}</p>" for line in summary)
        if diagnostics:
            header = "".join(f"<th>{label}</th>" for label in ("状态", "工作表与行号", "单元格", "填报项", "处理说明"))
            rows = []
            for severity, item, message in diagnostics:
                address = item.location or ""
                cell = re.fullmatch(r"(.+)!([A-Z]+)([0-9]+)", address)
                origin = f"{cell[1]} 第 {cell[3]} 行" if cell else "工作簿或核算信息"
                values = (severity, origin, address or "—", item.field_label or "—", message)
                rows.append("<tr>" + "".join(f"<td>{escape(v)}</td>" for v in values) + "</tr>")
            paragraphs += f"<table border='1' cellspacing='0' cellpadding='4'><tr>{header}</tr>{''.join(rows)}</table>"
        self.details.setHtml(paragraphs)
        self.details.show()


__all__ = ["ExcelImportPreviewPanel"]
