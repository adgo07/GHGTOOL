"""Opt-in, presentation-only styles for the reference/import/record/settings pages.

Not an application theme. Styles are applied once; table reflow stays local.
No business state, assets, dependencies, locale, or business policy.
"""
from __future__ import annotations
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QTimer, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QApplication, QCheckBox, QFrame, QLabel, QStyle, QStyleOptionButton, QStyledItemDelegate,
    QStyleOptionViewItem, QTableWidget, QVBoxLayout, QWidget, QToolButton, QMenu, QWidgetAction, QPushButton)
from .design_tokens import (BORDER, CARD_BACKGROUND, PRIMARY_BRAND, PRIMARY_TEXT, SECONDARY_TEXT, SURFACE_MUTED,
    TABLE_CELL_HORIZONTAL_PADDING, TABLE_CELL_VERTICAL_PADDING)


class _CellWidgetDelegate(QStyledItemDelegate):
    """Keep model/accessibility text, but paint it only once under cell widgets."""
    def paint(self, painter, option, index):
        if self.parent().indexWidget(index) is None:
            return super().paint(painter, option, index)
        cell = QStyleOptionViewItem(option)
        self.initStyleOption(cell, index)
        cell.text = ""
        style = cell.widget.style() if cell.widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, cell, painter, cell.widget)


class ReadableTable(QTableWidget):
    """Reflow wrapped rows after the header settles on actual column widths."""
    def __init__(self, parent=None, *, row_padding=0, wrapped_text_column=None):
        super().__init__(parent)
        self._row_padding = row_padding
        self._wrapped_text_column = wrapped_text_column
        self._fitting_rows = False
        self._pending_row_fit = QTimer(self)
        self._pending_row_fit.setSingleShot(True)
        self._pending_row_fit.timeout.connect(self._fit_rows)
        self.verticalHeader().setMinimumSectionSize(44)
        self.verticalHeader().setDefaultSectionSize(48)
        self.setItemDelegate(_CellWidgetDelegate(self))
        self.horizontalHeader().sectionResized.connect(self._schedule_row_fit)

    def _schedule_row_fit(self, *_args):
        if not self._pending_row_fit.isActive():
            self._pending_row_fit.start(0)

    def resizeRowsToContents(self):
        self._fit_rows()

    def _fit_rows(self):
        if self._fitting_rows:
            return
        self._fitting_rows = True
        try:
            self._pending_row_fit.stop()
            super().resizeRowsToContents()
            # Qt's wrapped-item hint can omit stylesheet paint insets.
            # Keep space for the last line instead of clipping at the grid edge.
            for row in range(self.rowCount()):
                # Stretch headers can settle during the native resize pass.
                # Include the hint at the final width before adding paint space.
                height = max(48, self.rowHeight(row), self.sizeHintForRow(row))
                self.setRowHeight(row, max(height + self._row_padding, self._wrapped_text_height(row)))
        finally:
            self._fitting_rows = False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._schedule_row_fit()

    def showEvent(self, event):
        super().showEvent(event)
        self._fit_rows()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._schedule_row_fit()

    def _wrapped_text_height(self, row):
        column = self._wrapped_text_column
        if column is None or not self.wordWrap() or self.isColumnHidden(column):
            return 0
        item = self.item(row, column)
        if item is None:
            return 0
        width = max(1, self.columnWidth(column) - 2 * TABLE_CELL_HORIZONTAL_PADDING)
        metrics = QFontMetrics(item.font().resolve(self.font()), self)
        bounds = metrics.boundingRect(QRect(0, 0, width, 0), int(Qt.TextFlag.TextWordWrap), item.text())
        return bounds.height() + 2 * TABLE_CELL_VERTICAL_PADDING + int(self.showGrid())


def surface(title: str, parent: QWidget, name: str = "businessSurface") -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame(parent)
    frame.setObjectName(name)
    frame.setProperty("businessSurface", True)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(20, 18, 20, 18)
    layout.setSpacing(12)
    if title:
        heading = QLabel(title, frame)
        heading.setObjectName("cardTitle")
        heading.setWordWrap(True)
        layout.addWidget(heading)
    return frame, layout


def apply_business_page_style(page: QWidget) -> None:
    """Append scoped UI styles once; do not restyle on navigation/input/refresh."""
    if page.property("businessVisualApplied"):
        return
    page.setProperty("businessVisualApplied", True)



class BusinessCheckBox(QCheckBox):
    """Locally reinforce the checked indicator; native focus and events remain intact."""
    def paintEvent(self, event):
        super().paintEvent(event)
        checked = self.checkState() != Qt.CheckState.Unchecked
        if not checked and not self.hasFocus():
            return
        option = QStyleOptionButton()
        self.initStyleOption(option)
        box = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if checked:
            fill = QColor(PRIMARY_BRAND if self.isEnabled() else "#A7BAC8")
            painter.setPen(QPen(fill, 1))
            painter.setBrush(fill)
            painter.drawRoundedRect(QRectF(box).adjusted(.5, .5, -.5, -.5), 4, 4)
            painter.setPen(QPen(QColor("#FFFFFF"), 2.0, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            points = ((.22, .50), (.78, .50)) if self.checkState() == Qt.CheckState.PartiallyChecked else ((.22, .50), (.43, .72), (.79, .28))
            painter.drawPolyline(QPolygonF([QPointF(box.x()+box.width()*x, box.y()+box.height()*y) for x,y in points]))
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(PRIMARY_BRAND), 1, Qt.PenStyle.DashLine))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 3, 3)
        painter.end()


class InfoTip(QToolButton):
    """Nearby supplementary help with native popup and keyboard dismissal."""
    def __init__(self, name: str, text: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("informationTip")
        self.setText(name)
        self.setAccessibleName(name)
        self.setAccessibleDescription(text)
        self.setToolTip(text)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumWidth(40)
        self.setFixedHeight(40)
        self.popup = QMenu(self)
        self.popup.setAccessibleName(name)
        panel = QWidget(self.popup)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 12, 16, 12)
        content = QLabel(text, panel)
        content.setTextFormat(Qt.TextFormat.PlainText)
        content.setWordWrap(True)
        content.setMaximumWidth(340)
        content.setAccessibleName(text)
        layout.addWidget(content)
        self.close_button = QPushButton("关闭说明", panel)
        self.close_button.clicked.connect(self.popup.close)
        layout.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignRight)
        action = QWidgetAction(self.popup)
        action.setDefaultWidget(panel)
        self.popup.addAction(action)
        self.clicked.connect(self._toggle_popup)
        self.popup.aboutToHide.connect(self.setFocus)

    def _toggle_popup(self):
        if self.popup.isVisible():
            self.popup.close()
        else:
            self.popup.popup(self.mapToGlobal(QPoint(0, self.height())))
            self.close_button.setFocus()
