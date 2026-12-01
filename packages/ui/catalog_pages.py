"""G04 catalog pages backed by the application query service."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from enum import Enum
import logging

from PySide6.QtCore import QEvent, QTimer, QUrl, Qt, Signal, QRect, QSize
from PySide6.QtGui import QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from packages.application.catalog_queries import (
    CatalogQueryService, NATIONAL_REFERENCE_SOURCE_ID, NATIONAL_REFERENCE_SOURCE_LABEL,
    RETIRED_DEFAULT_NOTE, is_retired_default, national_reference_status,
)
from packages.application.source_display import format_source_reference, strip_source_page_numbers
from packages.core.models import ParameterSnapshot, ParameterType, ReviewStatus
from packages.core.models import ValueType
from packages.application.standard_registry import OfflineCapability, OfflineEdition, StandardRegistry
from packages.standards.national_default_factors import NationalFactorAssetError
from packages.standards.catalog import (
    CatalogStandardType,
    CatalogStatus,
    ParameterFactorResult,
    ParameterViewMode,
    StandardCatalogRecord,
    StandardDetail,
)

from .pages import BasePage, Navigate, _card
from .business_page_style import ReadableTable
from .standard_presentation import StandardPresentations
from .design_tokens import BORDER, CARD_BACKGROUND, PRIMARY_BRAND, PRIMARY_TEXT, SECONDARY_TEXT, SURFACE_MUTED
from .view_models import AppRoute


_LOGGER = logging.getLogger(__name__)
_NATIONAL_CATALOG_UNAVAILABLE = "当前国家库资料无法读取，请检查软件所附资料。"


def _date_text(value: object) -> str:
    return value.isoformat() if value is not None else "—"


def _decimal_text(value: Decimal | None) -> str:
    return format(value, "f") if value is not None else "—"


def _configure_table(table: QTableWidget, headers: Iterable[str]) -> None:
    header_values = tuple(headers)
    table.setColumnCount(len(header_values))
    table.setHorizontalHeaderLabels(header_values)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setAlternatingRowColors(False)
    table.verticalHeader().setVisible(False)
    table.horizontalHeader().setStretchLastSection(True)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    table.setWordWrap(True)
    table.setObjectName("catalogTable")


def _replace_layout_contents(layout: QVBoxLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.deleteLater()


def _detail_section(
    title: str,
    parent: QWidget,
    rows: Iterable[tuple[str, str] | tuple[str, str, str]],
) -> QFrame:
    card, layout = _card(title, parent)
    for row_data in rows:
        label_text, value_text = row_data[:2]
        full_value = row_data[2] if len(row_data) > 2 else None
        row = QWidget(card)
        row_layout = QGridLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setHorizontalSpacing(20)
        row_layout.setVerticalSpacing(8)
        label = QLabel(label_text, row)
        label.setObjectName("detailFieldLabel")
        value = QLabel(value_text or "—", row)
        value.setObjectName("detailFieldValue")
        value.setWordWrap(True)
        if full_value:
            value.setToolTip(full_value)
        row_layout.addWidget(label, 0, 0)
        row_layout.addWidget(value, 0, 1)
        row_layout.setColumnStretch(1, 1)
        layout.addWidget(row)
    return card


def show_record_national_references(
    parent: QWidget, service: CatalogQueryService, snapshots: tuple[ParameterSnapshot, ...],
) -> None:
    dialog = QDialog(parent)
    dialog.setWindowTitle("国家库采用依据")
    dialog.resize(770, 650)
    layout = QVBoxLayout(dialog)
    choice = QComboBox(dialog)
    choice.setAccessibleName("记录中的因子")
    choice.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    choice.setMinimumContentsLength(35)
    layout.addWidget(choice)
    scroll = QScrollArea(dialog)
    scroll.setWidgetResizable(True)
    host = QWidget(scroll)
    details = QVBoxLayout(host)
    scroll.setWidget(host)
    layout.addWidget(scroll, 1)
    close = QPushButton("关闭", dialog)
    close.clicked.connect(dialog.accept)
    layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
    adopted = tuple(snapshot for snapshot in snapshots if snapshot.national_factor is not None)
    for index, snapshot in enumerate(adopted, 1):
        evidence = snapshot.national_factor
        label = f"{index}. {snapshot.value_used} {snapshot.unit_used} · {evidence.verification_id}"
        choice.addItem(label)

    def show_revision(index: int) -> None:
        if index < 0:
            return
        _replace_layout_contents(details)
        snapshot = adopted[index]
        evidence = snapshot.national_factor
        details.addWidget(_detail_section("核算时采用的冻结依据", host, (
            ("采用值", f"{snapshot.value_used} {snapshot.unit_used}"),
            ("来源原值", f"{evidence.original_value} {evidence.original_unit}"),
            ("来源版本", snapshot.source_version or "未记录"),
            ("因子发布日期", _date_text(evidence.published_at)),
            ("原文定位", snapshot.source_location or "未记录"),
            ("条目编号及修订", f"{evidence.verification_id} · 第 {evidence.entry_revision} 版"),
            ("绑定编号及修订", f"{evidence.binding_id} · 第 {evidence.binding_revision} 版"),
            ("国家库资产版本", evidence.asset_version),
            ("国家库资产 SHA-256", evidence.asset_sha256),
        )))
        official = QPushButton("打开记录中的官方来源页面", host)
        official.clicked.connect(lambda _checked=False: QDesktopServices.openUrl(QUrl(evidence.source_url)))
        details.addWidget(official, alignment=Qt.AlignmentFlag.AlignLeft)

        try:
            entry_result, binding_result = service.find_national_reference_revision(evidence)
        except NationalFactorAssetError:
            _LOGGER.exception("Unable to resolve the saved national reference revisions")
            details.addWidget(_text_section("当前目录", host, _NATIONAL_CATALOG_UNAVAILABLE))
            details.addStretch(1)
            return
        current_rows = [("查询日期", service.as_of.isoformat())]
        if entry_result is None:
            current_rows.append(("条目修订", "当前目录未收录此修订"))
        else:
            entry, bound = entry_result
            current_rows.append(("条目修订", national_reference_status(bound, entry.lifecycle_status)))
            current_rows.append(("条目适用范围", entry.applicability))
        if binding_result is None:
            current_rows.append(("绑定修订", "当前目录未收录此修订"))
        else:
            scope, binding = binding_result
            current_rows.extend((
                ("绑定修订", national_reference_status(True, binding.lifecycle_status)),
                ("绑定地域", scope[3] or "—"),
                ("绑定方向", {"purchase": "购入", "export": "输出"}.get(scope[4], "—")),
                ("绑定适用期间", f"{_date_text(binding.valid_from)} 至 {_date_text(binding.valid_to)}"),
                ("适用性依据", binding.applicability_evidence),
            ))
            if binding.lifecycle_effective_from is not None:
                current_rows.append(("绑定状态生效日", _date_text(binding.lifecycle_effective_from)))
        details.addWidget(_detail_section("当前目录中的同一修订", host, current_rows))
        details.addStretch(1)

    choice.currentIndexChanged.connect(show_revision)
    show_revision(choice.currentIndex())
    dialog.exec()


def _text_section(title: str, parent: QWidget, text: str) -> QFrame:
    card, layout = _card(title, parent)
    description = QLabel(text, card)
    description.setObjectName("detailParagraph")
    description.setWordWrap(True)
    layout.addWidget(description)
    return card


def _enum_data(value: object, enum_type: type[Enum]) -> Enum | None:
    """Restore a domain enum after Qt converts str-enum user data to text."""

    if isinstance(value, enum_type):
        return value
    if isinstance(value, str):
        try:
            return enum_type(value)
        except ValueError:
            return None
    return None


class _WrappedSourceList(QListWidget):
    """Size full source names at the settled viewport width, including paint insets."""
    def _fit_items(self):
        if getattr(self, "_fitting_items", False):
            return
        self._fitting_items = True
        try:
            width = max(24, self.viewport().width() - 24)
            for row in range(self.count()):
                item = self.item(row)
                bounds = self.fontMetrics().boundingRect(
                    QRect(0, 0, width, 10000), Qt.TextFlag.TextWordWrap, item.text())
                item.setSizeHint(QSize(0, max(40, bounds.height() + 20)))
        finally:
            self._fitting_items = False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_items()

    def showEvent(self, event):
        super().showEvent(event)
        self._fit_items()


class _StandardLibraryTable(ReadableTable):
    """Keep the name readable with local scrolling when five columns cannot fit."""
    NAME_MIN_WIDTH = 240

    def fit_name_column(self):
        if self.columnCount() != 5 or getattr(self, "_fitting_name_column", False):
            return
        self._fitting_name_column = True
        try:
            remaining = self.viewport().width() - sum(self.columnWidth(i) for i in (0, 2, 3, 4))
            header = self.horizontalHeader()
            if remaining < self.NAME_MIN_WIDTH:
                header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
                self.setColumnWidth(1, self.NAME_MIN_WIDTH)
            else:
                header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        finally:
            self._fitting_name_column = False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_name_column()


class StandardLibraryPage(BasePage):
    """Searchable standard list and independent, read-only detail view."""

    accounting_requested = Signal(str, str)

    def __init__(
        self,
        service: CatalogQueryService,
        navigate: Navigate,
        parent: QWidget | None = None,
        standard_registry=None,
        standard_presentations: StandardPresentations | None = None,
    ) -> None:
        super().__init__(AppRoute.STANDARDS, parent)
        self._service = service
        self._standard_registry = standard_registry if standard_registry is not None else StandardRegistry(())
        self._standard_presentations = standard_presentations if standard_presentations is not None else {}
        self.selected_standard_id: str | None = None
        self._standards_by_id: dict[str, StandardCatalogRecord] = {}
        self._saved_list_scroll: tuple[int | None, int, int] | None = None
        self._build_page()
        self._refresh()

    def _build_page(self) -> None:
        from .business_page_style import ReadableTable
        self.add_header("标准库")
        self.page_title = self.findChild(QLabel, "pageTitle")
        self.page_description = self.findChild(QLabel, "pageDescription")
        self._apply_standard_library_style()

        self.view_stack = QStackedWidget(self)
        self.view_stack.setObjectName("standardViewStack")
        self.list_view = QWidget(self.view_stack)
        self.list_view.setObjectName("standardListView")
        list_layout = QVBoxLayout(self.list_view)
        list_layout.setContentsMargins(0, 0, 0, 0)
        list_layout.setSpacing(16)

        # A single task toolbar, not another titled card above the actual list.
        toolbar = QWidget(self.list_view)
        toolbar.setObjectName("standardSearchToolbar")
        toolbar_layout = QHBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(0, 0, 0, 0)
        toolbar_layout.setSpacing(12)
        self.search_input = QLineEdit(toolbar)
        self.search_input.setObjectName("standardSearch")
        self.search_input.setPlaceholderText("按标准编号、名称或适用对象搜索")
        self.search_input.setAccessibleName("搜索已登记标准")
        self.search_input.setClearButtonEnabled(True)
        toolbar_layout.addWidget(self.search_input, 1)
        self.status_filter = QComboBox(toolbar)
        self.status_filter.setObjectName("standardStatusFilter")
        self.status_filter.setAccessibleName("标准状态筛选")
        for status, label in (
            (CatalogStatus.ALL, "全部状态"),
            (CatalogStatus.CURRENT, "现行"),
            (CatalogStatus.UPCOMING, "即将实施"),
            (CatalogStatus.ABOLISHED, "已废止"),
            (CatalogStatus.UNKNOWN, "待核对"),
        ):
            self.status_filter.addItem(label, status)
        self.status_filter.setMinimumWidth(136)
        toolbar_layout.addWidget(self.status_filter)
        list_layout.addWidget(toolbar)

        list_card = QFrame(self.list_view)
        list_card.setObjectName("standardListSurface")
        list_card_layout = QVBoxLayout(list_card)
        list_card_layout.setContentsMargins(16, 16, 16, 12)
        list_card_layout.setSpacing(12)
        summary_row = QHBoxLayout()
        list_heading = QLabel("已登记标准", list_card)
        list_heading.setObjectName("standardListHeading")
        summary_row.addWidget(list_heading)
        summary_row.addStretch(1)
        self.result_summary = QLabel(list_card)
        self.result_summary.setObjectName("secondaryText")
        list_card_layout.addLayout(summary_row)

        self.standard_table = _StandardLibraryTable(list_card)
        _configure_table(self.standard_table,
            ("标准编号", "标准名称", "标准状态", "实施日期", "软件支持"))
        self.standard_table.setObjectName("standardLibraryTable")
        self.standard_table.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.standard_table.setShowGrid(False)
        self.standard_table.verticalHeader().setDefaultSectionSize(48)
        self.standard_table.verticalHeader().setMinimumSectionSize(44)
        # Keep the table's visual contract explicit for existing geometry tests.
        self.standard_table.setStyleSheet("""
            QTableWidget#standardLibraryTable { font-size: 14px; }
        """)
        header = self.standard_table.horizontalHeader()
        header.setStretchLastSection(False)
        for column, width in enumerate((180, 400, 104, 120, 160)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.standard_table.setColumnWidth(column, width)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.standard_table.setMouseTracking(True)
        self.standard_table.viewport().setMouseTracking(True)
        self.standard_table.viewport().installEventFilter(self)
        self.standard_table.setAccessibleName("标准列表")
        self.standard_table.setAccessibleDescription("选择标准编号或名称，再按 Enter 键打开标准详情。")
        self.standard_table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.standard_table.setMinimumHeight(300)
        list_card_layout.addWidget(self.standard_table, 1)
        from .business_page_style import InfoTip
        self.header_actions.addWidget(InfoTip("标准列表使用说明", "点击标准编号或名称查看详情，也可选中后按 Enter。软件支持与标准状态分别展示；已实现不代表已完成正式验收。配套通则作为行业核算配套规则使用，不单独发起核算；“—”表示未单独给出支持等级。", self))
        list_card_layout.addWidget(self.result_summary)
        list_layout.addWidget(list_card)
        list_layout.addStretch(1)
        self.view_stack.addWidget(self.list_view)

        self.detail_host = QWidget(self.view_stack)
        self.detail_host.setObjectName("standardDetailHost")
        self.detail_layout = QVBoxLayout(self.detail_host)
        self.detail_layout.setContentsMargins(0, 0, 0, 0)
        self.detail_layout.setSpacing(16)
        self.view_stack.addWidget(self.detail_host)
        self.view_stack.setCurrentWidget(self.list_view)
        self.body_layout.addWidget(self.view_stack)
        self.body_layout.addStretch(1)

        self.search_input.textChanged.connect(self._refresh)
        self.status_filter.currentIndexChanged.connect(self._refresh)
        self.standard_table.cellClicked.connect(self._open_detail_from_cell)
        self.standard_table.cellActivated.connect(self._open_detail_from_cell)

    def _standard_presentation(self, standard: StandardCatalogRecord):
        return self._standard_presentations.get((standard.standard_id, standard.version))

    def _can_account(self, standard: StandardCatalogRecord) -> bool:
        if (
            self._standard_presentation(standard) is None
            or not self._standard_registry.supports(standard.standard_id, standard.version)
        ):
            return False
        return self._standard_registry.require(standard.standard_id, standard.version).supports(
            OfflineEdition.DESKTOP_FULL, OfflineCapability.PREVIEW,
        )

    def _trial_formulas(self, standard: StandardCatalogRecord):
        presentation = self._standard_presentation(standard)
        return presentation.trial_formulas() if presentation is not None and presentation.trial_formulas else ()

    def _software_support_label(self, standard: StandardCatalogRecord) -> str:
        if self._can_account(standard) and standard.calculation_status == "IMPLEMENTED":
            return "已实现，待验收"
        if (
            standard.calculation_status == "COMMON_RULES_ONLY"
            and standard.standard_type is CatalogStandardType.COMMON_RULES
        ):
            return "—"
        return "可分项试算" if self._trial_formulas(standard) else "未开放"

    def _refresh(self) -> None:
        from PySide6.QtGui import QFontMetrics
        status = _enum_data(self.status_filter.currentData(), CatalogStatus)
        results = self._service.search_standards(
            self.search_input.text(),
            status=status if isinstance(status, CatalogStatus) else CatalogStatus.ALL,
        )
        self._standards_by_id = {
            standard.standard_id: standard for standard, _, _ in results
        }
        self.selected_standard_id = None
        self.standard_table.setRowCount(0)
        self._hovered_standard_cell = None
        for row_number, (standard, visible_status, _) in enumerate(results):
            self.standard_table.insertRow(row_number)
            values = (
                standard.standard_number,
                standard.standard_name + ("（配套通则）" if standard.standard_type is CatalogStandardType.COMMON_RULES else ""),
                self._service.status_label(visible_status),
                _date_text(standard.implementation_date),
                self._software_support_label(standard),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if column in (0, 1):
                    item.setData(Qt.ItemDataRole.UserRole, standard.standard_id)
                    item.setData(Qt.ItemDataRole.AccessibleTextRole,
                                 f"{value}，按 Enter 键打开标准详情")
                    font = item.font()
                    font.setUnderline(False)
                    font.setWeight(QFont.Weight.DemiBold if column == 0 else QFont.Weight.Normal)
                    item.setFont(font)
                    item.setForeground(QColor("#12618D"))
                    item.setToolTip(f"{value}\n点击打开标准详情")
                self.standard_table.setItem(row_number, column, item)
                if column == 2:
                    tone = {CatalogStatus.CURRENT: "current", CatalogStatus.UPCOMING: "upcoming"}.get(visible_status, "muted")
                    badge = self._standard_badge(value, "standardStatusBadge", tone, self.standard_table)
                    badge.setAccessibleName(f"标准状态：{value}")
                    self.standard_table.setCellWidget(row_number, column, badge)
                elif column == 4 and value == "已实现，待验收":
                    badge = self._standard_badge(value, "standardCalculationBadge", "implemented", self.standard_table)
                    badge.setAccessibleName("软件支持：已实现，待验收")
                    self.standard_table.setCellWidget(row_number, column, badge)
        self.standard_table.ensurePolished()
        number_width = max((QFontMetrics(self.standard_table.item(row, 0).font().resolve(
            self.standard_table.font())).horizontalAdvance(self.standard_table.item(row, 0).text())
            for row in range(len(results))), default=150)
        self.standard_table.setColumnWidth(0, number_width + 36)
        self.standard_table.fit_name_column()
        self.standard_table.resizeRowsToContents()
        content_height = self.standard_table.horizontalHeader().height() + self.standard_table.verticalHeader().length() + 6
        self.standard_table.setMinimumHeight(min(560, max(260, content_height)))
        self.result_summary.setText(f"共 {len(results)} 项标准" if results else "没有找到匹配的标准。")
        self.standard_table.clearSelection()

    def _set_standard_hover(self, row: int, column: int) -> None:
        previous = getattr(self, "_hovered_standard_cell", None)
        if previous is not None:
            old_item = self.standard_table.item(*previous)
            if old_item is not None:
                old_font = old_item.font()
                old_font.setUnderline(False)
                old_item.setFont(old_font)
                old_item.setForeground(QColor("#12618D"))
        self._hovered_standard_cell = None
        if row < 0 or column not in (0, 1):
            return
        item = self.standard_table.item(row, column)
        if item is not None:
            font = item.font()
            font.setUnderline(True)
            item.setFont(font)
            item.setForeground(QColor("#0B5F91"))
            self._hovered_standard_cell = (row, column)

    def eventFilter(self, watched: object, event: object) -> bool:  # type: ignore[override]
        if watched is self.standard_table.viewport():
            event_type = event.type()  # type: ignore[attr-defined]
            if event_type == QEvent.Type.MouseMove:
                position = event.position().toPoint()  # type: ignore[attr-defined]
                index = self.standard_table.indexAt(position)
                self._set_standard_hover(index.row(), index.column())
                self.standard_table.viewport().setCursor(
                    Qt.CursorShape.PointingHandCursor
                    if index.isValid() and index.column() in (0, 1)
                    else Qt.CursorShape.ArrowCursor
                )
            elif event_type == QEvent.Type.Leave:
                self._set_standard_hover(-1, -1)
                self.standard_table.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        return super().eventFilter(watched, event)  # type: ignore[arg-type]

    def _open_detail_from_cell(self, row: int, column: int) -> None:
        if column not in (0, 1):
            return
        item = self.standard_table.item(row, column)
        standard_id = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if not isinstance(standard_id, str):
            return
        detail = self._service.get_standard_detail(standard_id)
        if detail is None:
            return
        self.selected_standard_id = standard_id
        self._saved_list_scroll = self._capture_list_scroll()
        self._render_detail(detail)
        self.view_stack.setCurrentWidget(self.detail_host)
        self._schedule_scroll_restore(main_value=0)

    def _main_scroll_area(self) -> QScrollArea | None:
        return self.window().findChild(QScrollArea, "mainScrollArea")

    def _capture_list_scroll(self) -> tuple[int | None, int, int]:
        scroll_area = self._main_scroll_area()
        main_value = (
            scroll_area.verticalScrollBar().value()
            if scroll_area is not None
            else None
        )
        return (
            main_value,
            self.standard_table.verticalScrollBar().value(),
            self.standard_table.horizontalScrollBar().value(),
        )

    def _schedule_scroll_restore(
        self,
        *,
        main_value: int | None,
        table_vertical_value: int | None = None,
        table_horizontal_value: int | None = None,
    ) -> None:
        def restore() -> None:
            scroll_area = self._main_scroll_area()
            if scroll_area is not None and main_value is not None:
                scroll_bar = scroll_area.verticalScrollBar()
                scroll_bar.setValue(min(main_value, scroll_bar.maximum()))
            if table_vertical_value is not None:
                scroll_bar = self.standard_table.verticalScrollBar()
                scroll_bar.setValue(min(table_vertical_value, scroll_bar.maximum()))
            if table_horizontal_value is not None:
                scroll_bar = self.standard_table.horizontalScrollBar()
                scroll_bar.setValue(min(table_horizontal_value, scroll_bar.maximum()))

        # Let the stacked view and its ancestors process LayoutRequest events first.
        QTimer.singleShot(0, self, lambda: QTimer.singleShot(0, self, restore))

    def _return_to_list(self) -> None:
        self.view_stack.setCurrentWidget(self.list_view)
        if self.page_title is not None:
            self.page_title.setText("标准库")
        if self.page_description is not None:
            self.page_description.setText("查看已登记标准、适用范围与核算要求")
        saved = self._saved_list_scroll
        self._schedule_scroll_restore(
            main_value=saved[0] if saved is not None else 0,
            table_vertical_value=saved[1] if saved is not None else 0,
            table_horizontal_value=saved[2] if saved is not None else 0,
        )

    def _add_basic_information(self, detail: StandardDetail) -> None:
        # The hero already contains number/name/status/support: do not repeat them.
        standard = detail.standard
        card, layout = _card("基本信息", self.detail_host)
        layout.setContentsMargins(20, 16, 20, 18)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(12)
        rows = (
            ("版本", standard.version, "standardDetailVersion"),
            ("发布日期", _date_text(standard.publication_date), "standardPublicationDate"),
            ("实施日期", _date_text(standard.implementation_date), "standardImplementationDate"),
            ("废止日期", _date_text(standard.abolition_date), "standardAbolitionDate"),
        )
        for index, (label_text, value_text, object_name) in enumerate(rows):
            cell = QWidget(card)
            cell_layout = QHBoxLayout(cell)
            cell_layout.setContentsMargins(0, 0, 0, 0)
            cell_layout.setSpacing(16)
            caption = QLabel(label_text, cell)
            caption.setObjectName("standardMetaCaption")
            caption.setMinimumWidth(64)
            value = QLabel(value_text or "—", cell)
            value.setObjectName(object_name)
            value.setProperty("standardMetaValue", True)
            value.setWordWrap(True)
            value.setTextFormat(Qt.TextFormat.PlainText)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            cell_layout.addWidget(caption)
            cell_layout.addWidget(value, 1)
            grid.addWidget(cell, index // 2, index % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        self.detail_layout.addWidget(card)

    def _open_subcalculations(self, standard, formulas):
        from .industry_review import IndustryReviewDialog
        dialog = IndustryReviewDialog(standard, formulas, self)
        dialog.exec()
        dialog.deleteLater()

    def _render_detail(self, detail: StandardDetail) -> None:
        _replace_layout_contents(self.detail_layout)
        standard = detail.standard
        supported = (
            self._can_account(standard)
            and standard.calculation_status == "IMPLEMENTED"
        )
        if self.page_title is not None:
            self.page_title.setText("标准详情")
        if self.page_description is not None:
            self.page_description.setText("查看标准信息与适用范围，核对当前核算入口是否开放。")

        actions = QWidget(self.detail_host)
        actions.setObjectName("standardDetailActions")
        actions_layout = QHBoxLayout(actions)
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(12)
        back_button = QPushButton("返回标准列表", actions)
        back_button.setObjectName("backToStandardListButton")
        back_button.clicked.connect(self._return_to_list)
        actions_layout.addWidget(back_button)
        actions_layout.addStretch(1)
        formulas = self._trial_formulas(standard)
        if formulas:
            trial = QPushButton("分项试算", actions)
            trial.setObjectName("industryFormulaButton")
            trial.clicked.connect(lambda: self._open_subcalculations(standard, formulas))
            actions_layout.addWidget(trial)
        # Preserve the existing start-accounting gate, not a new UI policy.
        can_start = (
            self._can_account(standard)
            and detail.status is CatalogStatus.CURRENT
        )
        if can_start:
            accounting_label = "按此标准核算"
            accounting_tooltip = ""
        elif (
            standard.calculation_status == "COMMON_RULES_ONLY"
            and standard.standard_type is CatalogStandardType.COMMON_RULES
        ):
            accounting_label = "配套通则，不单独核算"
            accounting_tooltip = "通则作为配套规则使用，不单独发起核算。"
        elif self._can_account(standard):
            accounting_label = "当前状态下不可新建核算"
            accounting_tooltip = "当前标准状态不满足新建核算条件。"
        elif formulas:
            accounting_label = "企业核算待验证"
            accounting_tooltip = "已核对的活动可使用分项试算。"
        else:
            accounting_label = "当前配置未开放核算"
            accounting_tooltip = "当前配置仅提供该标准的目录资料。"
        accounting_button = QPushButton(accounting_label, actions)
        accounting_button.setObjectName("startAccountingButton")
        accounting_button.setEnabled(can_start)
        accounting_button.setProperty("standardId", standard.standard_id)
        if can_start:
            accounting_button.clicked.connect(
                lambda: self.accounting_requested.emit(standard.standard_id, standard.version)
            )
        else:
            accounting_button.setToolTip(accounting_tooltip)
        actions_layout.addWidget(accounting_button)
        self.detail_layout.addWidget(actions)

        hero = QFrame(self.detail_host)
        hero.setObjectName("standardDetailHero")
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(22, 20, 22, 20)
        hero_layout.setSpacing(12)
        number = QLabel(standard.standard_number, hero)
        number.setObjectName("standardDetailNumber")
        number.setTextFormat(Qt.TextFormat.PlainText)
        number.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        hero_layout.addWidget(number)
        name = QLabel(standard.standard_name + ("（配套通则）" if standard.standard_type is CatalogStandardType.COMMON_RULES else ""), hero)
        name.setObjectName("standardDetailName")
        name.setWordWrap(True)
        name.setTextFormat(Qt.TextFormat.PlainText)
        name.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        hero_layout.addWidget(name)
        badges = QHBoxLayout()
        badges.setSpacing(8)
        status_caption = QLabel("标准状态", hero)
        status_caption.setObjectName("standardMetaCaption")
        badges.addWidget(status_caption)
        status_text = self._service.status_label(detail.status)
        status = QLabel(status_text, hero)
        status.setObjectName("standardDetailStatus")
        status.setProperty("standardBadge", True)
        status.setProperty("tone", "current" if detail.status is CatalogStatus.CURRENT
                           else "upcoming" if detail.status is CatalogStatus.UPCOMING else "muted")
        badges.addWidget(status)
        badges.addSpacing(16)
        support_caption = QLabel("软件支持", hero)
        support_caption.setObjectName("standardMetaCaption")
        badges.addWidget(support_caption)
        support = QLabel(self._software_support_label(standard), hero)
        support.setObjectName("standardSoftwareSupport")
        support.setProperty("standardBadge", True)
        support.setProperty("tone", "implemented" if supported else "muted")
        badges.addWidget(support)
        if standard.standard_type is CatalogStandardType.COMMON_RULES:
            from .business_page_style import InfoTip
            badges.addWidget(InfoTip("配套通则支持说明", "作为行业核算配套规则使用，不单独发起核算；未单独给出支持等级。", hero))
        badges.addStretch(1)
        hero_layout.addLayout(badges)
        self.detail_layout.addWidget(hero)
        self._add_basic_information(detail)

        scope_text = (
            standard.notes
            if standard.notes.strip().startswith("适用于")
            else "当前目录尚未录入可核验的适用范围信息。"
        )
        scope_card = _text_section("适用范围", self.detail_host, scope_text)
        scope_card.layout().setContentsMargins(20, 16, 20, 18)
        self.detail_layout.addWidget(scope_card)
        requirements, requirements_layout = _card("标准要求", self.detail_host)
        requirements_layout.setContentsMargins(20, 16, 20, 18)
        requirements_layout.setSpacing(16)
        implementation_note = QLabel("以下为软件实现说明，不是标准原文要求；标准要求请以官方原文及已批准映射为准。", requirements)
        implementation_note.setObjectName("standardImplementationNote")
        implementation_note.setWordWrap(True)
        requirements_layout.addWidget(implementation_note)
        contribution = self._standard_presentation(standard)
        requirement_text = (
            (
                "配套通则，作为行业核算的通用规则依据。",
                "已登记的通则参数供行业核算按适用条件采用。",
                "不单独发起核算；报告使用行业核算的已保存记录。",
            )
            if standard.standard_type is CatalogStandardType.COMMON_RULES
            else contribution.requirements
            if supported and contribution is not None and contribution.requirements
            else (
                "按本行业的企业边界核算已覆盖的排放源。",
                "可逐笔填写活动数据，或导入本行业企业输入模板。",
                "成功核算后保存不可编辑的记录，可由记录生成 Word。",
            )
            if supported
            else (
                "已按本行业条款核对部分活动。",
                "选择分项即可查看所需数据、单位和条款，也可用模板批量预览。",
                "分项试算仅给出所选活动的结果。",
            )
            if formulas
            else (
                "当前仅显示目录信息，不提供正式业务核算。",
                "可查看标准信息、适用范围和官方原文链接。",
            )
        )
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(14)
        for row, (title, body) in enumerate(zip(("适用业务", "活动数据", "核算与报告"), requirement_text)):
            heading = QLabel(title, requirements)
            heading.setObjectName("standardRequirementTitle")
            heading.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            description = QLabel(body, requirements)
            description.setObjectName("standardRequirementText")
            description.setWordWrap(True)
            grid.addWidget(heading, row, 0)
            grid.addWidget(description, row, 1)
        grid.setColumnStretch(1, 1)
        requirements_layout.addLayout(grid)

        # Official text remains an action; do not create a source-information area.
        has_official_url = bool(standard.official_source_url)
        if not has_official_url:
            source_note = QLabel("当前目录未配置标准官方页面，暂不能打开原文。", actions)
            source_note.setObjectName("officialSourceUnavailable")
            source_note.setWordWrap(True)
            actions_layout.insertWidget(1, source_note, 1)
        source_button = QPushButton("查看标准原文", actions)
        source_button.setObjectName("viewOfficialSourceButton")
        source_button.setProperty("officialSourceUrl", standard.official_source_url or "")
        source_button.setEnabled(has_official_url)
        if standard.official_source_url:
            source_button.clicked.connect(
                lambda _checked=False, url=standard.official_source_url: QDesktopServices.openUrl(QUrl(url))
            )
        else:
            source_button.setToolTip("当前目录未配置标准官方页面，暂不能打开原文。")
        actions_layout.insertWidget(actions_layout.count() - 1, source_button)
        self.detail_layout.addWidget(requirements)
        self.detail_layout.addStretch(1)


    def _apply_standard_library_style(self) -> None:
        """Page-local styles: no application, Home, factor-page or shell changes."""
        self.setStyleSheet(f"""
            QFrame#standardListSurface, QFrame#standardDetailHero,
            QWidget#standardDetailHost QFrame#card {{
                background: {CARD_BACKGROUND}; border: 1px solid {BORDER};
                border-radius: 10px;
            }}
            QLabel#pageTitle {{ font-size: 24px; font-weight: 600; color: {PRIMARY_TEXT}; }}
            QLabel#pageDescription {{ font-size: 13px; color: {SECONDARY_TEXT}; }}
            QLabel#standardListHeading {{ font-size: 16px; font-weight: 600; color: {PRIMARY_TEXT}; }}
            QLabel#secondaryText, QLabel#standardListHint {{ font-size: 13px; color: {SECONDARY_TEXT}; }}
            QTableWidget#standardLibraryTable {{
                border: none; border-radius: 0; background: white;
                color: {PRIMARY_TEXT}; selection-background-color: #EAF4FB;
                selection-color: {PRIMARY_TEXT};
            }}
            QTableWidget#standardLibraryTable::item {{ padding: 10px 8px; border-bottom: 1px solid #EDF2F6; }}
            QTableWidget#standardLibraryTable::item:hover {{ background: #F5FAFE; }}
            QTableWidget#standardLibraryTable QHeaderView::section {{
                background: {SURFACE_MUTED}; color: #526B7E; border: none;
                border-bottom: 1px solid {BORDER}; padding: 10px 8px;
                font-size: 13px; font-weight: 600;
            }}
            QWidget#standardBadgeCell {{ background: transparent; }}
            QLabel[standardBadge="true"] {{
                border: none; border-radius: 5px; padding: 3px 7px;
                font-size: 12px; font-weight: 600; color: #607385; background: #F0F3F6;
            }}
            QLabel[standardBadge="true"][tone="current"] {{ color: #168268; background: #E7F6F0; }}
            QLabel[standardBadge="true"][tone="upcoming"] {{ color: #956420; background: #FFF5E1; }}
            QLabel[standardBadge="true"][tone="implemented"] {{ color: #166FA8; background: #E9F4FC; }}
            QLabel#standardDetailNumber {{ font-size: 14px; font-weight: 600; color: {PRIMARY_BRAND}; }}
            QLabel#standardDetailName {{ font-size: 20px; font-weight: 600; color: #18364F; }}
            QLabel#standardMetaCaption {{ font-size: 13px; color: {SECONDARY_TEXT}; }}
            QLabel[standardMetaValue="true"] {{ font-size: 14px; color: {PRIMARY_TEXT}; }}
            QWidget#standardDetailHost QLabel#cardTitle {{ font-size: 16px; font-weight: 600; }}
            QWidget#standardDetailHost QLabel#detailParagraph {{ font-size: 14px; color: {PRIMARY_TEXT}; }}
            QLabel#standardRequirementTitle {{ font-size: 14px; font-weight: 600; color: #28516E; }}
            QLabel#standardRequirementText {{ font-size: 14px; color: {PRIMARY_TEXT}; }}
            QLabel#standardSourceNote, QLabel#officialSourceUnavailable {{ font-size: 13px; color: {SECONDARY_TEXT}; }}
        """)

    def _standard_badge(self, text: str, name: str, tone: str,
                        parent: QWidget) -> QWidget:
        """A compact text badge inside a cell, not a full-cell colored block."""
        host = QWidget(parent)
        host.setObjectName("standardBadgeCell")
        layout = QHBoxLayout(host)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(0)
        badge = QLabel(text, host)
        badge.setObjectName(name)
        badge.setProperty("standardBadge", True)
        badge.setProperty("tone", tone)
        badge.setAccessibleName(text)
        badge.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addStretch(1)
        return host


class ParameterFactorLibraryPage(BasePage):
    """Browse source documents and search one shared reference-data library."""

    def __init__(
        self,
        service: CatalogQueryService,
        navigate: Navigate,
        parent: QWidget | None = None,
        *,
        preferred_source_id: str | None = None,
    ) -> None:
        super().__init__(AppRoute.FACTORS, parent)
        self._service = service
        self._navigate = navigate
        self._preferred_source_id = preferred_source_id
        self._search_results = ()
        self._build_page()
        self._refresh_sources()
        self._refresh_tables()

    def _build_page(self) -> None:
        from .business_page_style import ReadableTable
        from .business_page_style import surface
        self.body_layout.setSpacing(16)
        self.add_header("参数与因子库", "只读")
        from .business_page_style import InfoTip
        self.header_actions.addWidget(InfoTip("参数与因子库说明", "全库搜索与按来源浏览使用同一份只读登记数据；来源资料可在详情中展开。", self))
        self.national_notice = QLabel(self)
        self.national_notice.setWordWrap(True)
        self.national_notice.setTextFormat(Qt.TextFormat.PlainText)
        self.body_layout.addWidget(self.national_notice)

        mode_card, mode_layout = surface("", self, "referenceLibraryModeBar")
        mode_layout.setContentsMargins(0, 0, 0, 0)
        mode_row = QHBoxLayout()
        mode_row.setContentsMargins(0, 0, 0, 0)
        mode_row.setSpacing(10)
        mode_buttons = QWidget(mode_card)
        mode_buttons_layout = QHBoxLayout(mode_buttons)
        mode_buttons_layout.setContentsMargins(0, 0, 0, 0)
        mode_buttons_layout.setSpacing(4)
        self.mode_button_group = QButtonGroup(self)
        self.mode_button_group.setExclusive(True)
        self.search_mode_button = QPushButton("全库搜索", mode_buttons)
        self.search_mode_button.setObjectName("referenceLibraryModeButton")
        self.search_mode_button.setCheckable(True)
        self.search_mode_button.setAccessibleName("全库搜索")
        self.browse_mode_button = QPushButton("按来源浏览", mode_buttons)
        self.browse_mode_button.setObjectName("referenceLibraryModeButton")
        self.browse_mode_button.setCheckable(True)
        self.browse_mode_button.setAccessibleName("按来源浏览")
        self.mode_button_group.addButton(self.search_mode_button, 1)
        self.mode_button_group.addButton(self.browse_mode_button, 0)
        mode_buttons_layout.addWidget(self.search_mode_button)
        mode_buttons_layout.addWidget(self.browse_mode_button)
        mode_row.addWidget(mode_buttons, 0)
        mode_row.addStretch(1)
        mode_layout.addLayout(mode_row)
        self.search_tools = QWidget(mode_card)
        self.search_tools.setObjectName("referenceSearchTools")
        search_tools_layout = QHBoxLayout(self.search_tools)
        search_tools_layout.setContentsMargins(0, 0, 0, 0)
        search_tools_layout.setSpacing(12)

        self.search_input = QLineEdit(self.search_tools)
        self.search_input.setObjectName("referenceLibrarySearch")
        self.search_input.setPlaceholderText("搜索名称、条目编号、来源版本或发布日期")
        self.search_input.setAccessibleName("参数与因子搜索")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setMinimumWidth(180)
        search_tools_layout.addWidget(self.search_input, 1)
        self.search_category_filter = QComboBox(self.search_tools)
        self.search_category_filter.setObjectName("referenceLibraryCategoryFilter")
        self.search_category_filter.setAccessibleName("数据类别")
        for label, value in (
            ("全部类别", None),
            ("参数值", "parameter"),
            ("排放因子", "factor"),
            ("参考数据", "reference"),
        ):
            self.search_category_filter.addItem(label, value)
        self.search_category_filter.setMinimumWidth(112)
        search_tools_layout.addWidget(self.search_category_filter, 0)
        mode_layout.addWidget(self.search_tools)
        self.view_mode_filter = QComboBox(self)
        self.view_mode_filter.setObjectName("referenceLibraryMode")
        self.view_mode_filter.addItem("按标准/文件查看", "browse")
        self.view_mode_filter.addItem("全库搜索", "search")
        self.view_mode_filter.setAccessibleName("参数与因子库查看方式")
        self.view_mode_filter.hide()
        self.body_layout.addWidget(mode_card)

        self.browse_card, browse_layout = surface("按来源浏览登记资料", self, "referenceBrowseSurface")
        browse_layout.setSpacing(10)
        browse_filters = QHBoxLayout()
        browse_filters.setContentsMargins(0, 0, 0, 0)
        browse_filters.setSpacing(8)
        browse_filters.addWidget(QLabel("来源资料", self.browse_card))
        self.source_filter = QComboBox(self.browse_card)
        self.source_filter.setObjectName("sourceDocumentFilter")
        self.source_filter.setAccessibleName("来源资料")
        self.source_filter.setMinimumContentsLength(18)
        self.source_filter.setMinimumWidth(160)
        browse_filters.addWidget(self.source_filter, 2)
        browse_filters.addWidget(QLabel("表格", self.browse_card))
        self.table_filter = QComboBox(self.browse_card)
        self.table_filter.setObjectName("sourceTableFilter")
        self.table_filter.setAccessibleName("资料表格")
        self.table_filter.setMinimumContentsLength(18)
        self.table_filter.setMinimumWidth(160)
        browse_filters.addWidget(self.table_filter, 2)
        browse_layout.addLayout(browse_filters)
        self.browse_table_title = QLabel("", self.browse_card)
        self.browse_table_title.setObjectName("sourceTableTitle")
        self.browse_table_title.setWordWrap(True)
        browse_layout.addWidget(self.browse_table_title)
        self.browse_table_note = QLabel("", self.browse_card)
        self.browse_table_note.setObjectName("sourceTableNote")
        self.browse_table_note.setWordWrap(True)
        browse_layout.addWidget(self.browse_table_note)
        self.factor_table = QTableWidget(self.browse_card)
        self.factor_table.setObjectName("sourceTableView")
        self.factor_table.setAccessibleName("来源资料表")
        self.factor_table.setAccessibleDescription("按原登记表结构浏览参数与参考值；表格只读。")
        self.factor_table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.factor_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.factor_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.factor_table.verticalHeader().setVisible(False)
        self.factor_table.horizontalHeader().setStretchLastSection(True)
        self.factor_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.factor_table.setWordWrap(True)
        self.factor_table.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.factor_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.factor_table.setMinimumHeight(300)
        browse_layout.addWidget(self.factor_table)
        self.body_layout.addWidget(self.browse_card)

        self.search_card, search_layout = surface("", self, "referenceSearchSurface")
        search_layout.setSpacing(10)
        self.search_source_filter = QComboBox(self)
        self.search_source_filter.setObjectName("searchSourceDocumentFilter")
        self.search_source_filter.setAccessibleName("搜索范围：来源文件")
        self.search_source_filter.addItem("全部资料", None)
        self.search_source_filter.hide()
        self.result_summary = QLabel("", self.search_card)
        self.result_summary.setObjectName("referenceLibrarySummary")
        self.result_summary.setWordWrap(True)
        search_layout.addWidget(self.result_summary)
        self.search_splitter = QSplitter(Qt.Orientation.Horizontal, self.search_card)
        self.search_splitter.setObjectName("referenceLibrarySplitter")
        self.search_splitter.setChildrenCollapsible(False)
        self.search_source_panel, source_list_layout = surface("来源筛选", self.search_splitter, "referenceSourceSurface")
        source_list_layout.setContentsMargins(8, 10, 8, 10)
        self.search_source_panel.setMinimumWidth(164)
        self.search_source_panel.setMaximumWidth(210)
        self.search_source_list = _WrappedSourceList(self.search_source_panel)
        self.search_source_list.setObjectName("referenceLibrarySourceList")
        self.search_source_list.setAccessibleName("来源筛选")
        self.search_source_list.setAccessibleDescription("按资料来源筛选全库搜索结果。")
        self.search_source_list.setMinimumWidth(140)
        self.search_source_list.setMinimumHeight(260)
        self.search_source_list.setWordWrap(True)
        self.search_source_list.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.search_source_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.search_source_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        source_list_layout.addWidget(self.search_source_list)

        self.search_results_panel = QWidget(self.search_splitter)
        results_layout = QVBoxLayout(self.search_results_panel)
        results_layout.setContentsMargins(0, 0, 0, 0)
        results_layout.setSpacing(10)
        self.search_results_splitter = QSplitter(Qt.Orientation.Vertical, self.search_results_panel)
        self.search_results_splitter.setObjectName("referenceLibraryResultsSplitter")
        self.search_results_splitter.setChildrenCollapsible(False)
        self.search_result_table = ReadableTable(self.search_results_splitter, row_padding=12, wrapped_text_column=0)
        _configure_table(
            self.search_result_table,
            ("参数名称", "数值", "单位", "类别"),
        )
        self.search_result_table.setObjectName("catalogTable")
        self.search_result_table.setAccessibleName("参数与因子搜索结果")
        self.search_result_table.setAccessibleDescription("选择一行查看只读参数详情和完整来源追溯。")
        self.search_result_table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.search_result_table.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.search_result_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.search_result_table.setMinimumHeight(260)
        self.search_result_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for column, width in enumerate((280, 150, 112, 96)):
            self.search_result_table.setColumnWidth(column, width)
        self.search_result_table.horizontalHeader().setStretchLastSection(False)
        self.search_result_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.search_result_table.verticalHeader().setMinimumSectionSize(42)
        self.factor_detail_host = QWidget(self.search_results_splitter)
        self.factor_detail_host.setObjectName("parameterDetailHost")
        self.factor_detail_layout = QVBoxLayout(self.factor_detail_host)
        self.factor_detail_layout.setContentsMargins(12, 12, 12, 12)
        self.factor_detail_layout.setSpacing(12)
        self.factor_detail_scroll = QScrollArea(self.search_results_splitter)
        self.factor_detail_scroll.setObjectName("parameterDetailScroll")
        self.factor_detail_scroll.setMinimumWidth(240)
        self.factor_detail_scroll.setMinimumHeight(280)
        self.factor_detail_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.factor_detail_scroll.setWidgetResizable(True)
        self.factor_detail_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.factor_detail_scroll.setWidget(self.factor_detail_host)
        self.search_results_splitter.addWidget(self.search_result_table)
        self.search_results_splitter.addWidget(self.factor_detail_scroll)
        self.search_results_splitter.setStretchFactor(0, 3)
        self.search_results_splitter.setStretchFactor(1, 2)
        self.search_results_splitter.setSizes([420, 280])
        results_layout.addWidget(self.search_results_splitter)
        self.search_splitter.addWidget(self.search_source_panel)
        self.search_splitter.addWidget(self.search_results_panel)
        self.search_splitter.setStretchFactor(0, 0)
        self.search_splitter.setStretchFactor(1, 1)
        self.search_splitter.setSizes([180, 1000])
        search_layout.addWidget(self.search_splitter)
        self.body_layout.addWidget(self.search_card)
        self.body_layout.addStretch(1)

        self._apply_library_style()

        self.view_mode_filter.currentIndexChanged.connect(self._change_mode)
        self.mode_button_group.idClicked.connect(self.view_mode_filter.setCurrentIndex)
        self.source_filter.currentIndexChanged.connect(self._refresh_tables)
        self.table_filter.currentIndexChanged.connect(self._show_source_table)
        self.search_input.textChanged.connect(self._refresh_search)
        self.search_source_filter.currentIndexChanged.connect(self._refresh_search)
        self.search_category_filter.currentIndexChanged.connect(self._refresh_search)
        self.search_source_list.currentRowChanged.connect(self._select_search_source)
        self.search_result_table.itemSelectionChanged.connect(self._show_selected_search_detail)
        self._change_mode()

    def _apply_library_style(self) -> None:
        from .business_page_style import apply_business_page_style
        apply_business_page_style(self)
        self.setStyleSheet(self.styleSheet() + f"""
            QFrame#referenceLibraryModeBar {{ background:transparent; border:none; }}
            QPushButton#referenceLibraryModeButton {{ min-height:20px; padding:8px 14px;
                border:0; border-bottom:2px solid transparent; border-radius:0; font-size:14px; font-weight:400; background:transparent; }}
            QPushButton#referenceLibraryModeButton:checked {{ color:{PRIMARY_BRAND};
                background:transparent; border-bottom-color:{PRIMARY_BRAND}; font-weight:600; }}
            QPushButton#referenceLibraryModeButton:focus {{ border-color:{PRIMARY_BRAND}; }}
            QListWidget#referenceLibrarySourceList {{ background:transparent; border:none;
                font-size:13px; color:{SECONDARY_TEXT}; }}
            QListWidget#referenceLibrarySourceList::item {{ min-height:28px; padding:6px 8px; border-radius:5px; }}
            QListWidget#referenceLibrarySourceList::item:selected {{ background:#EAF4FC; color:{PRIMARY_BRAND}; }}
            QListWidget#referenceLibrarySourceList:focus {{ border:1px solid {PRIMARY_BRAND}; }}
            QLabel#sourceBrowseNotice {{ font-size:13px; color:{SECONDARY_TEXT}; }}
            QLabel#referenceLibrarySummary, QLabel#sourceTableNote {{ font-size:13px; color:{SECONDARY_TEXT}; }}
            QLabel#sourceTableTitle {{ font-size:16px; font-weight:600; color:{PRIMARY_TEXT}; }}
            QLabel#parameterReferenceValue {{ font-size:24px; font-weight:600; color:{PRIMARY_TEXT}; }}
            QLabel#parameterReferenceUnit {{ font-size:14px; color:{SECONDARY_TEXT}; }}
            QLabel#parameterDetailName {{ font-size:18px; font-weight:600; color:{PRIMARY_TEXT}; }}
            QScrollArea#parameterDetailScroll {{ border:1px solid {BORDER}; background:white; border-radius:6px; }}
            QToolButton#parameterDetailTraceToggle {{ min-height:20px; padding:6px 10px;
                border:1px solid {BORDER}; border-radius:6px; background:{SURFACE_MUTED};
                color:{PRIMARY_BRAND}; font-size:13px; text-align:left; }}
            QToolButton#parameterDetailTraceToggle:focus {{ border-color:{PRIMARY_BRAND}; }}
        """)

    def _refresh_sources(self) -> None:
        sources = self._service.list_sources()
        source_by_id = {source.source_id: source for source in sources}
        table_source_ids = {table.source_id for table in self._service.list_source_tables()}
        self.source_filter.clear()
        self.search_source_filter.blockSignals(True)
        self.search_source_filter.clear()
        self.search_source_filter.addItem("全部来源", None)
        self.search_source_list.blockSignals(True)
        self.search_source_list.clear()
        all_sources_item = QListWidgetItem("全部来源")
        all_sources_item.setData(Qt.ItemDataRole.UserRole, None)
        self.search_source_list.addItem(all_sources_item)
        for source in sources:
            index = self.search_source_filter.count()
            self.search_source_filter.addItem(source.document_no, source.source_id)
            self.search_source_filter.setItemData(
                index,
                f"{source.document_no} · {source.document_name}",
                Qt.ItemDataRole.ToolTipRole,
            )
            source_item = QListWidgetItem(f"{source.document_no}\n{source.document_name}")
            source_item.setData(Qt.ItemDataRole.UserRole, source.source_id)
            source_item.setToolTip(f"{source.document_no} · {source.document_name}")
            self.search_source_list.addItem(source_item)
            if source.source_id in table_source_ids:
                index = self.source_filter.count()
                self.source_filter.addItem(
                    f"{source.document_no} · {source.document_name}", source.source_id
                )
                self.source_filter.setItemData(
                    index,
                    f"{source.document_no} · {source.document_name} · {source.publisher}",
                    Qt.ItemDataRole.ToolTipRole,
                )
        for source_selector in (self.source_filter, self.search_source_filter):
            index = source_selector.count()
            source_selector.addItem(NATIONAL_REFERENCE_SOURCE_LABEL, NATIONAL_REFERENCE_SOURCE_ID)
            source_selector.setItemData(index, NATIONAL_REFERENCE_SOURCE_LABEL, Qt.ItemDataRole.ToolTipRole)
        national_item = QListWidgetItem(NATIONAL_REFERENCE_SOURCE_LABEL)
        national_item.setData(Qt.ItemDataRole.UserRole, NATIONAL_REFERENCE_SOURCE_ID)
        national_item.setToolTip(NATIONAL_REFERENCE_SOURCE_LABEL)
        self.search_source_list.addItem(national_item)
        try:
            has_bindings = any(bound for _, bound in self._service.national_reference_entries())
        except NationalFactorAssetError:
            _LOGGER.exception("Unable to load the national reference catalog")
            self.national_notice.setText(_NATIONAL_CATALOG_UNAVAILABLE)
        else:
            self.national_notice.setText(
                "新核算按活动、期间和地域匹配已核验国家库条目。历史缺省仅供追溯。"
                if has_bindings else "本软件范围暂无已核验的适用绑定。历史缺省仅供追溯。"
            )
        self.search_source_filter.blockSignals(False)
        self.search_source_list.setCurrentRow(0)
        self.search_source_list.blockSignals(False)
        self.search_source_list._fit_items()
        if self.source_filter.count():
            self.source_filter.setCurrentIndex(max(0, self.source_filter.findData(self._preferred_source_id)))
        if not source_by_id:
            self.browse_table_note.setText("当前没有可查看的标准资料。")

    def _change_mode(self, *_args: object) -> None:
        is_browse = self.view_mode_filter.currentData() != "search"
        self.browse_mode_button.setChecked(is_browse)
        self.search_mode_button.setChecked(not is_browse)
        # The search edits never imply filtering the currently displayed source table.
        # Values are retained when hidden; browsing itself does not clear the search.
        self.search_tools.setVisible(not is_browse)
        self.search_input.setVisible(not is_browse)
        self.search_category_filter.setVisible(not is_browse)
        self.browse_card.setVisible(is_browse)
        self.search_card.setVisible(not is_browse)
        if not is_browse:
            self._refresh_search()

    def _select_search_source(self, row: int) -> None:
        item = self.search_source_list.item(row) if row >= 0 else None
        source_id = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        index = self.search_source_filter.findData(source_id)
        if index >= 0 and self.search_source_filter.currentIndex() != index:
            self.search_source_filter.setCurrentIndex(index)

    def _refresh_tables(self, *_args: object) -> None:
        source_id = self.source_filter.currentData()
        self.table_filter.blockSignals(True)
        self.table_filter.clear()
        if source_id == NATIONAL_REFERENCE_SOURCE_ID:
            self.table_filter.addItem("已核验原始条目", NATIONAL_REFERENCE_SOURCE_ID)
        for table in self._service.list_source_tables(source_id if isinstance(source_id, str) else None):
            index = self.table_filter.count()
            self.table_filter.addItem(f"{table.display_number} · {table.title}", table.source_table_id)
            self.table_filter.setItemData(
                index,
                f"{table.display_number} · {table.title} · {table.source_location}",
                Qt.ItemDataRole.ToolTipRole,
            )
        self.table_filter.blockSignals(False)
        if self.table_filter.count():
            self.table_filter.setCurrentIndex(0)
            self._show_source_table()
        else:
            self.factor_table.clear()
            self.factor_table.setRowCount(0)
            self.browse_table_title.setText("")
            self.browse_table_note.setText("该资料没有登记可浏览的参数表。")

    def _show_source_table(self, *_args: object) -> None:
        table_id = self.table_filter.currentData()
        if not isinstance(table_id, str):
            return
        if table_id == NATIONAL_REFERENCE_SOURCE_ID:
            try:
                entries = self._service.national_reference_entries()
            except NationalFactorAssetError:
                self.factor_table.clear()
                self.factor_table.setRowCount(0)
                self.browse_table_title.setText("国家库")
                self.browse_table_note.setText(_NATIONAL_CATALOG_UNAVAILABLE)
                return
            self._show_reference_rows(
                ("原始条目", "原值及单位", "核算用途", "适用范围"),
                ((entry.source_location.partition("。")[0], f"{entry.value_text} {entry.original_unit}",
                  national_reference_status(bound, entry.lifecycle_status), entry.applicability)
                 for entry, bound in entries),
            )
            self.factor_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
            for column, width in enumerate((184, 124, 150, 230)):
                self.factor_table.setColumnWidth(column, width)
            self.factor_table.resizeRowsToContents()
            self.browse_table_title.setText(f"国家库已核验原始条目 · {len(entries)} 项")
            self.browse_table_note.setText(
                "还没有已核验的原始条目。" if not entries
                else "在全库搜索中选择条目，可查看官方链接和原文定位。"
            )
            self.browse_table_note.setToolTip("")
            return
        table = next((item for item in self._service.list_source_tables() if item.source_table_id == table_id), None)
        view = self._service.get_source_table_view(table_id)
        if table is None or view is None:
            return
        headers, rows, note = view
        source = next(
            (item for item in self._service.list_sources() if item.source_id == table.source_id),
            None,
        )
        source_name = (
            f"{source.document_no} · {source.document_name}"
            if source is not None
            else "标准资料"
        )
        self.factor_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._show_reference_rows(headers, rows, source_name, table.display_number)
        self.browse_table_title.setText(f"{table.display_number} · {table.title} · {len(rows)} 行")
        short_reference = format_source_reference(
            table.source_location,
            source_name,
            table_number=table.display_number,
        )
        visible_note = f"来源：{short_reference}。{strip_source_page_numbers(table.notes)}".strip()
        retired = self._service.source_table_retired_parameters(table_id)
        if retired:
            visible_note += "\n" + "、".join(retired) + "的" + RETIRED_DEFAULT_NOTE
        self.browse_table_note.setText(visible_note)
        self.browse_table_note.setToolTip(note)

    def _show_reference_rows(self, headers, rows, source_name=None, table_number=None):
        rows = tuple(rows)
        self.factor_table.clear()
        self.factor_table.setColumnCount(len(headers))
        self.factor_table.setHorizontalHeaderLabels(headers)
        self.factor_table.setRowCount(len(rows))
        for row_number, values in enumerate(rows):
            for column, value in enumerate(values):
                raw_value = str(value)
                display_value = raw_value
                if source_name and "定位" in headers[column]:
                    display_value = format_source_reference(
                        raw_value,
                        source_name,
                        table_number=table_number,
                    )
                item = QTableWidgetItem(display_value)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                item.setToolTip(raw_value)
                item.setData(
                    Qt.ItemDataRole.AccessibleTextRole,
                    f"{headers[column]}：{display_value}",
                )
                self.factor_table.setItem(row_number, column, item)
        self.factor_table.resizeRowsToContents()

    def _asset_display_name(self, result: object) -> str:
        asset = getattr(result, "asset", None)
        if asset is None:
            return getattr(result, "title", "—")
        parameter = self._display_parameters.get(asset.parameter_id)
        subject = self._display_subjects.get(asset.subject_id)
        if parameter is None:
            return getattr(result, "title", "—")
        return f"{parameter.name}（{subject.name}）" if subject else parameter.name

    def _asset_condition_text(self, result: object) -> str:
        asset = getattr(result, "asset", None)
        if asset is None:
            return "—"
        subject = self._display_subjects.get(asset.subject_id)
        parts: list[str] = []
        if subject is not None:
            parts.append(subject.name)
        regions = tuple(
            dict.fromkeys(
                binding.region
                for binding in getattr(result, "bindings", ())
                if binding.region
            )
        )
        if regions:
            parts.append("地区：" + "、".join(regions))
        years = tuple(
            dict.fromkeys(
                str(binding.factor_year)
                for binding in getattr(result, "bindings", ())
                if binding.factor_year
            )
        )
        if years:
            parts.append("年度：" + "、".join(years))
        periods = tuple(
            dict.fromkeys(
                f"{_date_text(binding.valid_from)} 至 {_date_text(binding.valid_to)}"
                for binding in getattr(result, "bindings", ())
                if binding.valid_from is not None or binding.valid_to is not None
            )
        )
        if periods:
            parts.append("有效期：" + "；".join(periods))
        return "；".join(parts) or "—"

    def _reference_category(self, result: object) -> str:
        if result.result_type == "national_factor":
            return "factor"
        if getattr(result, "result_type", "") != "asset":
            return "reference"
        asset = getattr(result, "asset", None)
        parameter = (
            self._display_parameters.get(asset.parameter_id)
            if asset is not None
            else None
        )
        factor_types = {
            ParameterType.EMISSION_FACTOR,
            ParameterType.ELECTRICITY_EMISSION_FACTOR,
            ParameterType.HEAT_EMISSION_FACTOR,
            ParameterType.PROCESS_CO2_FACTOR,
        }
        return (
            "factor"
            if parameter is not None and parameter.parameter_type in factor_types
            else "parameter"
        )

    def _refresh_search(self, *_args: object) -> None:
        # One read per refresh; these mappings only label the existing query results.
        self._display_parameters = {
            item.parameter_id: item for item in self._service.repository.list_parameters()
        }
        self._display_subjects = {
            item.subject_id: item for item in self._service.repository.list_subjects()
        }
        source_data = self.search_source_filter.currentData()
        source_id = source_data if isinstance(source_data, str) else None
        query = self.search_input.text()
        notice = ""
        try:
            results = self._service.search_reference_library(query, source_id=source_id)
        except NationalFactorAssetError:
            notice = _NATIONAL_CATALOG_UNAVAILABLE
            results = self._service.search_reference_library(query, source_id=source_id, include_national=False)
        category_filter = self.search_category_filter.currentData()
        self._search_results = tuple(
            result
            for result in results
            if category_filter is None or self._reference_category(result) == category_filter
        )
        self.search_result_table.setRowCount(0)
        for row_number, result in enumerate(self._search_results):
            self.search_result_table.insertRow(row_number)
            category = (
                {
                    "standard": "标准",
                    "source": "来源文件",
                    "table": "标准表",
                }.get(result.result_type, "资料")
                if self._reference_category(result) == "reference"
                else "排放因子"
                if self._reference_category(result) == "factor"
                else "参数值"
            )
            if result.national_entry is not None:
                category = "国家库条目"
            elif result.asset is not None and is_retired_default(result.asset.parameter_id, result.asset.value_type):
                category = "历史缺省"
            display_name = (
                self._asset_display_name(result)
                if result.result_type == "asset"
                else result.title
            )
            values = (
                display_name,
                result.value_text or "—",
                result.unit or "—",
                category,
            )
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, result.key)
                item.setToolTip(text)
                item.setData(
                    Qt.ItemDataRole.AccessibleTextRole,
                    f"{self.search_result_table.horizontalHeaderItem(column).text()}：{text}",
                )
                if column == 1:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.search_result_table.setItem(row_number, column, item)
        self.search_result_table.resizeRowsToContents()
        if len(self._search_results) <= 3:
            natural_height = self.search_result_table.horizontalHeader().height() + 6 + sum(
                max(self.search_result_table.rowHeight(row), self.search_result_table.sizeHintForRow(row)) + 12
                for row in range(self.search_result_table.rowCount())
            )
            height = min(260, max(76, natural_height))
            self.search_result_table.setMinimumHeight(height)
            self.search_result_table.setMaximumHeight(height)
            self.search_results_splitter.setSizes([height, max(280, self.search_results_splitter.height() - height)])
        else:
            self.search_result_table.setMaximumHeight(16777215)
            self.search_result_table.setMinimumHeight(180)
        summary = f"找到 {len(self._search_results)} 项资料或参数值"
        self.result_summary.setText(f"{summary}。{notice}" if notice else summary)
        if self._search_results:
            self.search_result_table.selectRow(0)
            self._show_selected_search_detail()
        else:
            self._clear_search_detail(notice or "没有找到匹配的资料或参数值。")

    def _show_selected_search_detail(self) -> None:
        row = self.search_result_table.currentRow()
        if row < 0 or row >= len(self._search_results):
            self._clear_search_detail("选择一项资料或参数值查看来源。")
            return
        self._render_search_detail(self._search_results[row])

    def _clear_search_detail(self, message: str) -> None:
        _replace_layout_contents(self.factor_detail_layout)
        label = QLabel(message, self.factor_detail_host)
        label.setObjectName("emptyStateDescription")
        label.setWordWrap(True)
        self.factor_detail_layout.addWidget(label)
        self.factor_detail_layout.addStretch(1)

    def _render_search_detail(self, result: object) -> None:
        _replace_layout_contents(self.factor_detail_layout)
        heading = QLabel(result.title, self.factor_detail_host)
        heading.setObjectName("parameterDetailName")
        heading.setWordWrap(True)
        self.factor_detail_layout.addWidget(heading)
        if result.national_entry is not None:
            entry = result.national_entry
            rows = (
                ("来源", NATIONAL_REFERENCE_SOURCE_LABEL),
                ("核算用途", national_reference_status(result.national_entry_bound, entry.lifecycle_status)),
                ("条目编号及修订", f"{entry.verification_id} · 第 {entry.entry_revision} 版"),
                ("来源版本", entry.source_version),
                ("因子发布日期", _date_text(entry.published_at)),
                ("原值", f"{entry.value_text} {entry.original_unit}"),
                ("适用范围", entry.applicability),
                ("原文定位", entry.source_location),
                ("因子基准年度", str(entry.factor_year) if entry.factor_year is not None else "官方条目未标明"),
            )
            self.factor_detail_layout.addWidget(_detail_section("国家库原始条目", self.factor_detail_host, rows))
            button = QPushButton("打开官方来源页面", self.factor_detail_host)
            button.setObjectName("openOfficialReferenceButton")
            button.clicked.connect(lambda _checked=False, target=entry.source_url: QDesktopServices.openUrl(QUrl(target)))
            self.factor_detail_layout.addWidget(button)
        elif result.standard is not None:
            standard = result.standard
            source = next((item for item in self._service.list_sources()
                           if item.source_id == standard.official_source_id), None)
            rows = (
                ("标准编号", standard.standard_number),
                ("标准名称", standard.standard_name),
                ("状态", self._service.status_label(self._service.standard_status(standard))),
                ("实施日期", _date_text(standard.implementation_date)),
                ("发布部门", standard.issuing_authority or "—"),
                ("官方资料", source.document_no if source else "—"),
            )
            self.factor_detail_layout.addWidget(_detail_section("标准信息", self.factor_detail_host, rows))
            url = standard.official_source_url or (source.official_url if source else None)
            if url:
                button = QPushButton("打开标准官方页面", self.factor_detail_host)
                button.setObjectName("openOfficialReferenceButton")
                button.clicked.connect(lambda _checked=False, target=url: QDesktopServices.openUrl(QUrl(target)))
                self.factor_detail_layout.addWidget(button)
        elif result.source is not None:
            source = result.source
            rows = (
                ("资料文件", source.document_no),
                ("资料名称", source.document_name),
                ("发布机构", source.publisher),
                ("发布日期", _date_text(source.publication_date)),
                ("生效日期", _date_text(source.effective_from)),
                ("资料核对", self._service.review_status_label(source.review_status)),
                (
                    "说明",
                    strip_source_page_numbers(source.notes) or "—",
                    source.notes or "",
                ),
            )
            self.factor_detail_layout.addWidget(_detail_section("来源文件", self.factor_detail_host, rows))
            if source.official_url:
                button = QPushButton("打开官方来源页面", self.factor_detail_host)
                button.setObjectName("openOfficialReferenceButton")
                button.clicked.connect(lambda _checked=False, target=source.official_url: QDesktopServices.openUrl(QUrl(target)))
                self.factor_detail_layout.addWidget(button)
        elif result.result_type == "table" and result.table is not None:
            source = next((item for item in self._service.list_sources() if item.source_id == result.table.source_id), None)
            source_name = (
                f"{source.document_no} · {source.document_name}"
                if source is not None
                else "标准资料"
            )
            short_locator = format_source_reference(
                result.table.source_location,
                source_name,
                table_number=result.table.display_number,
            )
            rows = (
                ("资料文件", source.document_no if source else "标准资料"),
                ("表格", f"{result.table.display_number} · {result.table.title}"),
                ("依据定位", short_locator, result.table.source_location),
                (
                    "说明",
                    strip_source_page_numbers(result.table.notes) or "—",
                    result.table.notes or "",
                ),
            )
            self.factor_detail_layout.addWidget(_detail_section("表格来源", self.factor_detail_host, rows))
            button = QPushButton("按原表结构查看", self.factor_detail_host)
            button.setObjectName("openRegisteredTableButton")
            button.clicked.connect(lambda: self._open_registered_table(result.table.source_table_id))
            self.factor_detail_layout.addWidget(button)
        elif result.asset is not None:
            asset = result.asset
            parameter = next((item for item in self._service.repository.list_parameters() if item.parameter_id == asset.parameter_id), None)
            subject = next((item for item in self._service.repository.list_subjects() if item.subject_id == asset.subject_id), None)
            asset_notes = asset.notes or (parameter.notes if parameter else "") or ""
            value_line = QWidget(self.factor_detail_host)
            value_layout = QHBoxLayout(value_line)
            value_layout.setContentsMargins(0, 0, 0, 0)
            value_layout.setSpacing(10)
            value_caption = QLabel("数值", value_line)
            value_caption.setObjectName("detailFieldLabel")
            value_label = QLabel(format(asset.value, "f"), value_line)
            value_label.setObjectName("parameterReferenceValue")
            value_label.setWordWrap(True)
            value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            unit_label = QLabel(asset.unit, value_line)
            unit_label.setObjectName("parameterReferenceUnit")
            unit_label.setWordWrap(True)
            value_layout.addWidget(value_caption)
            value_layout.addWidget(value_label)
            value_layout.addWidget(unit_label)
            value_layout.addStretch(1)
            self.factor_detail_layout.addWidget(value_line)
            rows = (
                ("参数", parameter.name if parameter else "—"),
                ("适用对象", subject.name if subject else "—"),
                *((("地区", "、".join(dict.fromkeys(binding.region for binding in result.bindings if binding.region))),) if any(binding.region for binding in result.bindings) else ()),
                ("适用条件", self._asset_condition_text(result)),
                ("数据类型", self._service.value_type_label(asset.value_type)),
                *((("核算用途", RETIRED_DEFAULT_NOTE),) if is_retired_default(asset.parameter_id, asset.value_type) else ()),
                ("说明", strip_source_page_numbers(asset_notes) or "—", asset_notes),
            )
            self.factor_detail_layout.addWidget(_detail_section("参数值", self.factor_detail_host, rows))

            trace_toggle = QToolButton(self.factor_detail_host)
            trace_toggle.setObjectName("parameterDetailTraceToggle")
            trace_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            trace_toggle.setCheckable(True)
            trace_toggle.setChecked(False)
            trace_toggle.setArrowType(Qt.ArrowType.RightArrow)
            trace_toggle.setText("查看完整来源、期间与定位")
            trace_toggle.setAccessibleName("完整来源、期间与定位")
            trace_toggle.setAccessibleDescription(
                "展开查看来源有效期、数据类型、精确定位、原始值及官方来源入口。"
            )
            self.factor_detail_layout.addWidget(trace_toggle)

            trace_host = QWidget(self.factor_detail_host)
            trace_host.setObjectName("parameterDetailTrace")
            trace_layout = QVBoxLayout(trace_host)
            trace_layout.setContentsMargins(0, 0, 0, 0)
            trace_layout.setSpacing(10)
            trace_host.setVisible(False)

            binding_rows = []
            tables = {item.source_table_id: item for item in self._service.list_source_tables()}
            sources = {item.source_id: item for item in self._service.list_sources()}
            for binding in result.bindings:
                table = tables.get(binding.source_table_id)
                source = sources.get(table.source_id) if table else None
                source_name = (
                    f"{source.document_no} · {source.document_name}"
                    if source is not None
                    else "标准资料"
                )
                short_location = format_source_reference(
                    binding.source_location,
                    source_name,
                    table_number=table.display_number if table else None,
                )
                binding_rows.append(("来源定位", short_location, binding.source_location))
            if binding_rows:
                trace_layout.addWidget(_detail_section("来源定位", trace_host, binding_rows))

            source_ids = tuple(
                dict.fromkeys(
                    tables[binding.source_table_id].source_id
                    for binding in result.bindings
                    if binding.source_table_id in tables
                )
            )
            source_rows = []
            for source_id in source_ids:
                source = sources.get(source_id)
                if source is None:
                    continue
                source_rows.extend(
                    (
                        ("来源文件", f"{source.document_no} · {source.document_name}"),
                        ("发布机构", source.publisher or "—"),
                        (
                            "来源有效期",
                            f"{_date_text(source.effective_from)} 至 {_date_text(source.effective_to)}",
                        ),
                        ("资料版本", source.version or "—"),
                        ("资料核对", self._service.review_status_label(source.review_status)),
                    )
                )
            if source_rows:
                trace_layout.addWidget(_detail_section("来源信息", trace_host, source_rows))

            standard_numbers = []
            standards = {
                item.standard_id: item
                for item in self._service.repository.list_standards()
            }
            if parameter is not None:
                standard_numbers = [
                    standards[standard_id].standard_number
                    for standard_id in parameter.applicable_standard_ids
                    if standard_id in standards
                ]
            period_rows = []
            binding_periods = tuple(
                dict.fromkeys(
                    f"{_date_text(binding.valid_from)} 至 {_date_text(binding.valid_to)}"
                    for binding in result.bindings
                    if binding.valid_from is not None or binding.valid_to is not None
                )
            )
            binding_years = tuple(
                dict.fromkeys(
                    str(binding.factor_year)
                    for binding in result.bindings
                    if binding.factor_year
                )
            )
            if binding_periods:
                period_rows.append(("因子适用期间", "；".join(binding_periods)))
            if binding_years:
                period_rows.append(("因子年度", "、".join(binding_years)))
            if standard_numbers:
                period_rows.append(("适用标准", "、".join(standard_numbers)))
            source_names = tuple(
                dict.fromkeys(
                    f"{sources[tables[binding.source_table_id].source_id].document_no} · "
                    f"{sources[tables[binding.source_table_id].source_id].document_name}"
                    for binding in result.bindings
                    if binding.source_table_id in tables
                    and tables[binding.source_table_id].source_id in sources
                )
            )
            parameter_source = "、".join(source_names) or "标准资料"
            parameter_location = parameter.source_location if parameter else ""
            short_parameter_location = format_source_reference(
                parameter_location,
                parameter_source,
            )
            period_rows.extend(
                (
                    ("参数定位", short_parameter_location, parameter_location),
                    (
                        "数据说明",
                        strip_source_page_numbers(asset.notes or (parameter.notes if parameter else "")) or "—",
                        asset.notes or (parameter.notes if parameter else "") or "",
                    ),
                    ("资源版本", asset.asset_version or "—"),
                    ("原始值", f"{format(asset.source_value, 'f')} {asset.source_unit}"),
                    ("归一化值", f"{format(asset.normalized_value, 'f')} {asset.normalized_unit}"),
                )
            )
            trace_layout.addWidget(_detail_section("参数追溯", trace_host, period_rows))

            for source_id in source_ids:
                source = sources.get(source_id)
                if source is None:
                    continue
                source_button = QPushButton(f"打开来源：{source.document_no}", trace_host)
                source_button.setObjectName("viewFactorSourceButton")
                source_button.setProperty("officialSourceUrl", source.official_url)
                source_button.setEnabled(bool(source.official_url))
                if source.official_url:
                    source_button.clicked.connect(lambda _checked=False, url=source.official_url: QDesktopServices.openUrl(QUrl(url)))
                else:
                    source_button.setToolTip("该资料尚未配置官方页面。")
                trace_layout.addWidget(source_button)

            self.factor_detail_layout.addWidget(trace_host)

            def toggle_trace(checked: bool) -> None:
                trace_host.setVisible(checked)
                trace_toggle.setArrowType(
                    Qt.ArrowType.DownArrow if checked else Qt.ArrowType.RightArrow
                )
                trace_toggle.setText(
                    "收起完整来源、期间与定位"
                    if checked
                    else "查看完整来源、期间与定位"
                )

            trace_toggle.toggled.connect(toggle_trace)
        self.factor_detail_layout.addStretch(1)

    def _open_registered_table(self, source_table_id: str) -> None:
        self.view_mode_filter.setCurrentIndex(0)
        for index in range(self.source_filter.count()):
            source_id = self.source_filter.itemData(index)
            if any(table.source_table_id == source_table_id and table.source_id == source_id
                   for table in self._service.list_source_tables()):
                self.source_filter.setCurrentIndex(index)
                break
        for index in range(self.table_filter.count()):
            if self.table_filter.itemData(index) == source_table_id:
                self.table_filter.setCurrentIndex(index)
                break
