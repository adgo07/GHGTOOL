"""Compact Qt views for the frozen business report tables on saved records."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from html import escape
from math import ceil
import re

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QAbstractTextDocumentLayout, QKeySequence, QShortcut, QTextDocument, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from packages.application.reporting.types import ReportCell, ReportSection, ReportTable


def _cell_text(cell: ReportCell) -> str:
    value = cell.value
    if cell.unit:
        value = f"{value} {cell.unit}".strip()
    if cell.source:
        value = f"{value}（{cell.source}）" if value else cell.source
    return value


def _header_rows(report: ReportTable) -> tuple[tuple[ReportCell, ...], ...]:
    if report.header_rows:
        return tuple(row.cells for row in report.header_rows)
    return (tuple(ReportCell(value) for value in report.columns),)


def _covered_cells(merges: Iterable[tuple[int, int, int, int]]) -> set[tuple[int, int]]:
    return {
        (row, column)
        for top, left, bottom, right in merges
        for row in range(top, bottom + 1)
        for column in range(left, right + 1)
        if (row, column) != (top, left)
    }


def _apply_merges(
    widget: QTableWidget,
    merges: Iterable[tuple[int, int, int, int]],
    *,
    row_offset: int = 0,
) -> None:
    for top, left, bottom, right in merges:
        widget.setSpan(top + row_offset, left, bottom - top + 1, right - left + 1)


def _column_labels(report: ReportTable) -> tuple[str, ...]:
    rows = _header_rows(report)
    labels: list[str] = []
    for column in range(len(report.columns)):
        label = next(
            (row[column].value for row in reversed(rows) if column < len(row) and row[column].value),
            report.columns[column],
        )
        labels.append(label)
    return tuple(labels)



_FOOTNOTE_MARKERS = {"ᵃ": "a", "ᵇ": "b"}

def _footnote_html(text: str) -> str:
    """Draw the existing footnote markers with ordinary Latin glyphs, not a new font."""
    text = text.replace("\u2028", "\n").replace("\u2029", "\n")
    rendered = escape(text).replace("\n", "<br>")
    for marker, letter in _FOOTNOTE_MARKERS.items():
        rendered = rendered.replace(marker, f"<sup>{letter}</sup>")
    return rendered


def _set_frozen_label(label: QLabel, text: str) -> None:
    label.setProperty("frozenText", text)
    label.setTextFormat(Qt.TextFormat.RichText if any(marker in text for marker in _FOOTNOTE_MARKERS) else Qt.TextFormat.PlainText)
    label.setText(_footnote_html(text) if any(marker in text for marker in _FOOTNOTE_MARKERS) else text)
    accessible = text
    for marker, letter in _FOOTNOTE_MARKERS.items():
        accessible = accessible.replace(marker, f"，脚注 {letter}")
    label.setAccessibleName(accessible)


class FrozenFootnoteDelegate(QStyledItemDelegate):
    """Keep the frozen model text; paint its footnote markers as a typographic superscript."""
    def _document(self, option):
        document = QTextDocument()
        document.setDocumentMargin(0)
        document.setDefaultFont(option.font)
        document.setHtml('<div align="center">' + _footnote_html(option.text) + '</div>')
        return document

    def paint(self, painter, option, index):
        cell = QStyleOptionViewItem(option)
        self.initStyleOption(cell, index)
        if not any(marker in cell.text for marker in _FOOTNOTE_MARKERS):
            return super().paint(painter, option, index)
        widget = cell.widget if cell.widget is not None else self.parent()
        style = widget.style()
        region = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, cell, widget)
        document = self._document(cell)
        document.setTextWidth(max(1, region.width()))
        cell.text = ""
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, cell, painter, widget)
        context = QAbstractTextDocumentLayout.PaintContext()
        context.palette = cell.palette
        if cell.state & QStyle.StateFlag.State_Selected:
            context.palette.setColor(QPalette.ColorRole.Text, cell.palette.color(QPalette.ColorRole.HighlightedText))
        painter.save()
        painter.setClipRect(region)
        painter.translate(region.x(), region.y() + max(0, (region.height() - document.size().height()) / 2))
        document.documentLayout().draw(painter, context)
        painter.restore()

    def sizeHint(self, option, index):
        native = super().sizeHint(option, index)
        cell = QStyleOptionViewItem(option)
        self.initStyleOption(cell, index)
        if not any(marker in cell.text for marker in _FOOTNOTE_MARKERS):
            return native
        document = self._document(cell)
        table = self.parent()
        span = table.columnSpan(index.row(), index.column())
        width = sum(table.columnWidth(column) for column in range(index.column(), index.column() + span))
        document.setTextWidth(max(1, width - 16))
        return QSize(native.width(), max(native.height(), ceil(document.size().height()) + 16))


class ReportTableCard(QFrame):
    """A report table rendered with its frozen headings, merges, and notes."""

    def __init__(self, report: ReportTable, parent: QWidget | None = None, *, source_tooltip=None) -> None:
        from PySide6.QtGui import QColor
        super().__init__(parent)
        self.report = report
        self.setObjectName("recordReportTableCard")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            "QFrame#recordReportTableCard { border: 1px solid #DCE7EF; border-radius: 7px; background: white; }"
            "QLabel#recordReportTableTitle { color: #18364F; font-size: 16px; font-weight: 600; }"
            "QLabel#recordReportContext { color: #5B7287; font-size: 13px; }"
            "QLabel#recordReportFootnote { color: #5B6874; font-size: 13px; }"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        if report.context_label:
            context = QLabel(report.context_label, self)
            context.setObjectName("recordReportContext")
            context.setWordWrap(True)
            layout.addWidget(context)
        title = QLabel(self)
        _set_frozen_label(title, report.title)
        title.setObjectName("recordReportTableTitle")
        title.setWordWrap(True)
        layout.addWidget(title)

        headers = _header_rows(report)
        header_count = len(headers)
        row_count = header_count + len(report.rows)
        column_count = len(report.columns)
        table = QTableWidget(row_count, column_count, self)
        table.setObjectName("recordBusinessTable")
        table.setItemDelegate(FrozenFootnoteDelegate(table))
        table.setProperty("reportTableId", report.table_id)
        table.setAccessibleName(report.title)
        table.setAccessibleDescription("来自已保存核算记录的只读报告表。来源类别和依据可通过单元格提示及本页业务依据查看。")
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        table.setTabKeyNavigation(False)
        table.setAlternatingRowColors(True)
        table.setWordWrap(True)
        table.setTextElideMode(Qt.TextElideMode.ElideNone)
        table.verticalHeader().setVisible(False)
        table.setHorizontalHeaderLabels(_column_labels(report))
        table.horizontalHeader().setVisible(False)
        table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        table.setStyleSheet(
            "QTableWidget#recordBusinessTable { font-size: 14px; gridline-color: #DCE5EC; border: 1px solid #DCE5EC; }"
            "QTableWidget#recordBusinessTable::item { padding: 7px 8px; }"
            "QTableWidget#recordBusinessTable::item:selected { background: #EDF5FA; color: #18364F; }"
        )

        hidden_header_cells = _covered_cells(report.header_merges)
        for row_index, row in enumerate(headers):
            for column_index in range(column_count):
                if (row_index, column_index) in hidden_header_cells:
                    continue
                cell = row[column_index] if column_index < len(row) else ReportCell()
                item = QTableWidgetItem(_cell_text(cell))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                item.setBackground(QColor("#F2F7FB"))
                table.setItem(row_index, column_index, item)

        hidden_body_cells = _covered_cells(report.body_merges)
        visible_headers = _column_labels(report)
        for row_index, row in enumerate(report.rows):
            for column_index in range(column_count):
                if (row_index, column_index) in hidden_body_cells:
                    continue
                cell = row.cells[column_index] if column_index < len(row.cells) else ReportCell()
                item = QTableWidgetItem(_cell_text(cell))
                numeric = re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?", cell.value)
                align = Qt.AlignmentFlag.AlignRight if numeric else Qt.AlignmentFlag.AlignLeft
                item.setTextAlignment(align | Qt.AlignmentFlag.AlignVCenter)
                if numeric:
                    font = table.font()
                    font.setFamilies(["Consolas", "Microsoft YaHei UI"])
                    item.setFont(font)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                row_context = " / ".join(
                    value.value for value in row.cells[: min(3, len(row.cells))]
                    if value.value and value.value not in {"—", "不适用"}
                )
                accessible_text = f"{visible_headers[column_index]}：{_cell_text(cell)}"
                if row_context:
                    accessible_text = f"{row_context}；{accessible_text}"
                item.setData(Qt.ItemDataRole.AccessibleTextRole, accessible_text)
                if cell.source_detail:
                    shown = source_tooltip(cell.source_detail) if source_tooltip is not None else cell.source_detail
                    item.setToolTip(shown)
                    item.setData(
                        Qt.ItemDataRole.AccessibleDescriptionRole,
                        shown,
                    )
                table.setItem(header_count + row_index, column_index, item)

        _apply_merges(table, report.header_merges)
        _apply_merges(table, report.body_merges, row_offset=header_count)
        weights = report.column_weights or tuple(1.0 for _ in range(column_count))
        total_weight = sum(max(0.1, value) for value in weights)
        target_width = max(620, min(1280, 92 * column_count))
        table.ensurePolished()
        metrics = table.fontMetrics()
        for column, weight in enumerate(weights):
            width = max(66, min(240, round(target_width * max(0.1, weight) / total_weight)))
            # Preserve frozen header text and merges; size only the visual cell.
            header_width = max((metrics.horizontalAdvance(line)
                for row in range(header_count)
                if table.item(row, column) is not None and table.columnSpan(row, column) == 1
                for line in table.item(row, column).text().splitlines()), default=0)
            width = max(width, min(240, header_width + 40))
            table.setColumnWidth(column, width)
        if column_count <= 3:
            table.horizontalHeader().setStretchLastSection(True)
        table.setMinimumWidth(0)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        table.resizeRowsToContents()
        content_height = table.horizontalHeader().height() + table.verticalHeader().length() + 6
        scrollbar_height = table.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent)
        table.setMinimumHeight(max(90, content_height + scrollbar_height))
        table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout.addWidget(table)
        self.table_widget = table

        for footnote in (*report.footnotes, *(row.note for row in report.rows if row.note)):
            label = QLabel(self)
            _set_frozen_label(label, footnote)
            label.setObjectName("recordReportFootnote")
            label.setWordWrap(True)
            layout.addWidget(label)


class RecordReportTab(QWidget):
    """Scrollable read-only report table pane, with a collapsed audit section."""

    def __init__(
        self,
        object_name: str,
        *,
        include_audit: bool,
        searchable: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.include_audit = include_audit
        self.report_table_cards: list[ReportTableCard] = []
        self.business_basis_labels: list[QLabel] = []
        self.setObjectName(object_name)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self._match_index = -1
        self.find_field = None
        if searchable:
            toolbar = QHBoxLayout()
            self.find_field = QLineEdit(self)
            self.find_field.setPlaceholderText("查找本页字段、数值或依据")
            self.find_field.setAccessibleName("查找冻结记录内容")
            self.find_field.setClearButtonEnabled(True)
            next_match = QPushButton("下一处", self)
            self.find_status = QLabel(self)
            toolbar.addWidget(self.find_field, 1)
            toolbar.addWidget(next_match)
            toolbar.addWidget(self.find_status)
            outer.addLayout(toolbar)
            self.find_field.textChanged.connect(self._restart_find)
            self.find_field.returnPressed.connect(self._find_next)
            next_match.clicked.connect(self._find_next)
            find_shortcut = QShortcut(QKeySequence.StandardKey.Find, self)
            find_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            find_shortcut.activated.connect(self.find_field.setFocus)
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName(f"{object_name}ScrollArea")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.content = QWidget(self.scroll_area)
        self.content.setObjectName(f"{object_name}Content")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(8, 8, 8, 8)
        self.content_layout.setSpacing(10)
        self.scroll_area.setWidget(self.content)
        outer.addWidget(self.scroll_area)
        self.audit_text: QTextEdit | None = None
        self.audit_table: QTableWidget | None = None
        self.audit_panel: QWidget | None = None
        self.audit_toggle: QToolButton | None = None
        self._clear_layout()

    def isReadOnly(self) -> bool:
        """Expose the pane's read-only contract to accessibility and UI tests."""
        return True

    def _clear_layout(self) -> None:
        if self.find_field is not None:
            self.find_field.clear()
        while (item := self.content_layout.takeAt(0)) is not None:
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self.report_table_cards = []
        self._section_toggles = {}
        self.business_basis_labels = []
        self.audit_text = None
        self.audit_table = None
        self.audit_panel = None
        self.audit_toggle = None

    def _restart_find(self) -> None:
        self._match_index = -1
        self.find_status.clear()

    def _find_next(self) -> None:
        query = self.find_field.text().strip()
        if not query:
            return
        matches = []
        for card in self.report_table_cards:
            matches.extend(card.table_widget.findItems(query, Qt.MatchFlag.MatchContains))
        matches.extend(label for label in self.business_basis_labels if query.casefold() in label.text().casefold())
        if not matches:
            self.find_status.setText("未找到")
            return
        self._match_index = (self._match_index + 1) % len(matches)
        self.find_status.setText(f"{self._match_index + 1} / {len(matches)}")
        match = matches[self._match_index]
        if isinstance(match, QTableWidgetItem):
            table = match.tableWidget()
            toggle = self._section_toggles.get(table)
            if toggle is not None:
                toggle.setChecked(True)
            table.setCurrentItem(match)
            table.scrollToItem(match)
            point = table.viewport().mapTo(self.content, table.visualItemRect(match).center())
            self.scroll_area.ensureVisible(point.x(), point.y())
        else:
            self.scroll_area.ensureWidgetVisible(match)

    def clear(self, message: str) -> None:
        self._clear_layout()
        label = QLabel(message, self.content)
        label.setObjectName("recordReportEmptyMessage")
        label.setWordWrap(True)
        self.content_layout.addWidget(label)
        self.content_layout.addStretch(1)

    def set_sections(
        self,
        sections: Sequence[ReportSection],
        *,
        notices: Sequence[str] = (),
        notice_actions=None,
        audit_sections: Sequence[tuple[str, str]] = (),
        audit_tables: Sequence[ReportTable] = (),
        business_sections: Sequence[tuple[str, str]] = (),
        source_tooltip=None,
        summary_widget: QWidget | None = None,
    ) -> None:
        self._clear_layout()
        sections = tuple(sections)
        seen_notices = set()
        for index, notice in enumerate(notices):
            if not notice or notice in seen_notices:
                continue
            seen_notices.add(notice)
            label = QLabel(notice, self.content)
            label.setObjectName("recordReportNotice")
            label.setWordWrap(True)
            label.setStyleSheet(
                "QLabel#recordReportNotice { padding: 8px 10px; color: #765316; "
                "background: #FFF7E8; border: 1px solid #F0D9A8; border-radius: 6px; }"
            )
            action = (notice_actions or {}).get(index)
            if action:
                row = QWidget(self.content)
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(0, 0, 0, 0)
                row_layout.addWidget(label, 1)
                caption, open_basis = action
                button = QPushButton(caption, row)
                button.setObjectName("recordNoticeEvidenceButton")
                button.setAccessibleDescription(notice)
                button.clicked.connect(lambda checked=False, show=open_basis: show())
                row_layout.addWidget(button)
                self.content_layout.addWidget(row)
            else:
                self.content_layout.addWidget(label)

        if summary_widget is not None:
            self.content_layout.addWidget(summary_widget)

        all_tables = tuple(audit_tables) or tuple(table for section in sections for table in section.tables)
        appendix_ids = {f"b{i}" for i in range(2, 10)}
        carbon_appendix = appendix_ids.issubset(section.section_id for section in sections)
        for section in sections:
            body_layout = self.content_layout
            toggle = None
            if section.title:
                if carbon_appendix and section.section_id in appendix_ids:
                    body = QWidget(self.content)
                    body_layout = QVBoxLayout(body)
                    body_layout.setContentsMargins(0, 0, 0, 0)
                    toggle = QToolButton(self.content)
                    toggle.setCheckable(True)
                    number, _, title = section.title.partition(" ")
                    caption = f"{title}  ·  {number}" if title else number
                    toggle.setText(caption)
                    toggle.setObjectName("recordAppendixSectionButton")
                    toggle.setAccessibleName("展开或收起" + section.title)
                    toggle.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                    toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
                    toggle.setStyleSheet(
                        "QToolButton { text-align: left; padding: 7px; color: #18364F; font-weight: 600; }"
                        "QToolButton:hover { background-color: #EAF2F8; }"
                    )
                    toggle.toggled.connect(body.setVisible)
                    def set_arrow(expanded, button=toggle):
                        button.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
                    toggle.toggled.connect(set_arrow)
                    expanded = section.section_id == "b2"
                    toggle.setChecked(expanded)
                    set_arrow(expanded)
                    body.setVisible(expanded)
                    self.content_layout.addWidget(toggle)
                    self.content_layout.addWidget(body)
                else:
                    heading = QLabel(section.title, self.content)
                    heading.setObjectName("recordReportSectionTitle")
                    heading.setWordWrap(True)
                    heading.setStyleSheet("font-size: 17px; font-weight: 600; color: #18364F; padding-top: 3px;")
                    self.content_layout.addWidget(heading)
            for report in section.tables:
                card = ReportTableCard(report, self.content, source_tooltip=source_tooltip)
                self.report_table_cards.append(card)
                body_layout.addWidget(card)
                if toggle is not None:
                    self._section_toggles[card.table_widget] = toggle
            for note in section.notes:
                note_label = QLabel(note, self.content)
                note_label.setObjectName("recordReportSectionNote")
                note_label.setWordWrap(True)
                note_label.setStyleSheet("color: #536A7B; font-size: 13px; padding: 1px 3px;")
                body_layout.addWidget(note_label)

        for title, content in business_sections:
            if not content:
                continue
            heading = QLabel(title, self.content)
            heading.setObjectName("recordBusinessBasisHeading")
            heading.setWordWrap(True)
            heading.setStyleSheet("font-size: 16px; font-weight: 600; color: #18364F; padding-top: 8px;")
            self.content_layout.addWidget(heading)
            label = QLabel(content, self.content)
            label.setObjectName("recordBusinessBasisText")
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            label.setStyleSheet("font-size: 14px; color: #233749; padding: 3px;")
            self.content_layout.addWidget(label)
            self.business_basis_labels.append(label)
        if self.include_audit:
            self._add_audit_panel(all_tables, audit_sections)
        self.content_layout.addStretch(1)

    def _add_audit_panel(
        self,
        tables: Sequence[ReportTable],
        audit_sections: Sequence[tuple[str, str]],
    ) -> None:
        audit_rows: list[tuple[str, str, str, str]] = []
        for report in tables:
            header_labels = _column_labels(report)
            for row in report.rows:
                row_label = " / ".join(
                    cell.value for cell in row.cells[: min(3, len(row.cells))]
                    if cell.value and cell.value not in {"—", "不适用"}
                ) or "本表记录"
                for column, cell in enumerate(row.cells):
                    if cell.source_detail:
                        audit_rows.append((
                            report.title,
                            row_label,
                            header_labels[column] if column < len(header_labels) else report.columns[column],
                            cell.source_detail,
                        ))

        toggle = QToolButton(self.content)
        toggle.setObjectName("recordReportAuditToggle")
        toggle.setCheckable(True)
        toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toggle.setArrowType(Qt.ArrowType.RightArrow)
        toggle.setText(f"查看来源与计算审计（{len(audit_rows)} 项来源明细）")
        toggle.setAccessibleName("展开来源与计算审计")
        toggle.setStyleSheet(
            "QToolButton#recordReportAuditToggle { color: #12649A; border: none; padding: 8px 3px; "
            "font-size: 12px; font-weight: 650; text-align: left; }"
        )
        self.content_layout.addWidget(toggle)

        panel = QWidget(self.content)
        panel.setObjectName("recordReportAuditPanel")
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(6, 2, 6, 8)
        panel_layout.setSpacing(8)
        if audit_rows:
            audit_table = QTableWidget(len(audit_rows), 4, panel)
            audit_table.setObjectName("recordReportAuditTable")
            audit_table.setHorizontalHeaderLabels(("业务表", "行项目", "项目", "来源及依据"))
            audit_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            audit_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
            audit_table.setWordWrap(True)
            audit_table.setAlternatingRowColors(True)
            audit_table.verticalHeader().setVisible(False)
            audit_table.horizontalHeader().setStretchLastSection(True)
            audit_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            audit_table.horizontalHeaderItem(3).setText("来源及依据")
            for row_index, values in enumerate(audit_rows):
                for column, value in enumerate(values):
                    item = QTableWidgetItem(value)
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                    audit_table.setItem(row_index, column, item)
            audit_table.resizeRowsToContents()
            audit_height = audit_table.horizontalHeader().height() + audit_table.verticalHeader().length() + 6
            audit_table.setMinimumHeight(max(100, audit_height))
            panel_layout.addWidget(audit_table)
            self.audit_table = audit_table
        if audit_sections:
            audit_text = QTextEdit(panel)
            audit_text.setObjectName("recordAuditText")
            audit_text.setReadOnly(True)
            audit_text.setMinimumHeight(120)
            audit_text.setMaximumHeight(300)
            audit_text.setPlainText("\n\n".join(
                f"{title}\n{content}" for title, content in audit_sections if content
            ))
            panel_layout.addWidget(audit_text)
            self.audit_text = audit_text
        if not audit_rows and not audit_sections:
            empty = QLabel("该记录没有可展开的额外来源审计信息。", panel)
            empty.setWordWrap(True)
            panel_layout.addWidget(empty)
        panel.setVisible(False)
        self.content_layout.addWidget(panel)
        toggle.toggled.connect(lambda checked: self._toggle_audit(checked, toggle, panel))
        self.audit_panel = panel
        self.audit_toggle = toggle

    @staticmethod
    def _toggle_audit(checked: bool, toggle: QToolButton, panel: QWidget) -> None:
        panel.setVisible(checked)
        toggle.setArrowType(Qt.ArrowType.DownArrow if checked else Qt.ArrowType.RightArrow)
        toggle.setAccessibleName("收起来源与计算审计" if checked else "展开来源与计算审计")


__all__ = ["RecordReportTab", "ReportTableCard"]
