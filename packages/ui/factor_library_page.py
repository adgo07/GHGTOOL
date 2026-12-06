"""Search reference parameters and emission factors."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QSignalBlocker, QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from packages.application.catalog_queries import CatalogQueryService, national_reference_status
from packages.application.factor_library import (
    NO_MATCH,
    AnnualFactorLibraryAssetError,
    FactorLibraryQuery,
    NationalLibraryRow,
    StandardLibraryRow,
)
from packages.standards.national_default_factors import (
    NationalFactorAssetError,
    VerifiedNationalFactorEntry,
)

from .business_page_style import InfoTip, ReadableTable, surface
from .catalog_page_widgets import (
    _date_text,
    _configure_table,
    _replace_layout_contents,
    _text_section,
)
from .design_tokens import (
    BORDER,
    CARD_BACKGROUND,
    PRIMARY_BRAND,
    PRIMARY_TEXT,
    SECONDARY_TEXT,
    SURFACE_MUTED,
)
from .page_base import BasePage, Navigate, _card
from .view_models import AppRoute

if TYPE_CHECKING:
    from packages.application.factor_library_context import FactorLibraryContext


_LOGGER = logging.getLogger("packages.ui.catalog_pages")
_NATIONAL_CATALOG_UNAVAILABLE = "当前国家库资料无法读取，请检查软件所附资料。"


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
        value.setTextFormat(Qt.TextFormat.PlainText)
        if full_value:
            value.setToolTip(full_value)
        row_layout.addWidget(label, 0, 0)
        row_layout.addWidget(value, 0, 1)
        row_layout.setColumnStretch(1, 1)
        layout.addWidget(row)
    return card


class _FactorResultTable(ReadableTable):
    def fit_columns(self) -> None:
        if self.columnCount() != 4:
            return
        width = self.viewport().width()
        narrow = width < 490
        self.setColumnHidden(1, narrow)
        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column, ratio in ((1, .17), (2, .24 if narrow else .20), (3, .31 if narrow else .25)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.setColumnWidth(column, max(70, int(width * ratio)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_columns()


class _LibraryStack(QStackedWidget):
    def sizeHint(self):
        current = self.currentWidget()
        return current.sizeHint() if current is not None else super().sizeHint()

    def minimumSizeHint(self):
        current = self.currentWidget()
        return current.minimumSizeHint() if current is not None else super().minimumSizeHint()


class ParameterFactorLibraryPage(BasePage):
    """Read-only lookup of national releases and standard-specific requirements."""

    _PAGE_SIZE = 50

    def __init__(
        self, service: CatalogQueryService, navigate: Navigate, parent: QWidget | None = None,
    ) -> None:
        super().__init__(AppRoute.FACTORS, parent)
        self._query = FactorLibraryQuery(service)
        self._standards = {item.standard_id: item for item in self._query.standards()}
        self._context: FactorLibraryContext | None = None
        self._return_to_accounting: Callable[[], None] | None = None
        self._conditions: dict[str, str] = {}
        self._browse_state = None
        self._mode = 0
        self._use_context_search = False
        self._selected_parameter: str | None = None
        self._page_number = 0
        self._results = ()
        self._visible_results = ()
        self._detail_return_result: StandardLibraryRow | None = None
        self._build_page(service.as_of.year)
        self._refresh()

    def _build_page(self, current_year: int) -> None:
        self.body_layout.setSpacing(14)
        self.add_header("参数与因子库")
        self.return_to_accounting_button = QPushButton("返回核算", self)
        self.return_to_accounting_button.setObjectName("factorLibraryReturnToAccounting")
        self.return_to_accounting_button.clicked.connect(self._on_return_to_accounting)
        self.return_to_accounting_button.hide()
        self.header_actions.addWidget(self.return_to_accounting_button)
        self.header_actions.addWidget(InfoTip(
            "因子取值说明",
            "缺省排放因子采用同口径的国家因子库条目。实测、供方数据、合规零因子、全球变暖潜势（GWP）"
            "及固定系数按标准取值。国家库缺项时，请按标准核对其他取值路径。历史缺省仅供追溯。",
            self,
        ))

        self.view_stack = _LibraryStack(self)
        self.view_stack.currentChanged.connect(self.view_stack.updateGeometry)
        self.body_layout.addWidget(self.view_stack, 1)
        self.list_page = QWidget(self.view_stack)
        list_layout = QVBoxLayout(self.list_page)
        list_layout.setContentsMargins(0, 0, 0, 0)
        list_layout.setSpacing(12)
        self.view_stack.addWidget(self.list_page)

        bar = QHBoxLayout()
        bar.setSpacing(12)
        self.mode_buttons = QButtonGroup(self)
        self.national_mode_button = QPushButton("国家排放因子", self.list_page)
        self.standard_mode_button = QPushButton("标准参数与取值要求", self.list_page)
        for index, button in enumerate((self.national_mode_button, self.standard_mode_button)):
            button.setObjectName("referenceLibraryModeButton")
            button.setCheckable(True)
            self.mode_buttons.addButton(button, index)
            bar.addWidget(button)
        bar.addStretch(1)
        list_layout.addLayout(bar)
        self.national_mode_button.setChecked(True)

        filters, filters_layout = surface("", self.list_page)
        self.context_notice = self._label("", filters, "secondaryText")
        self.context_notice.hide()
        filters_layout.addWidget(self.context_notice)
        self.national_scope_button = QPushButton("按核算工况查询", filters)
        self.national_scope_button.setObjectName("factorLibraryScopeSearch")
        self.national_scope_button.setCheckable(True)
        filters_layout.addWidget(self.national_scope_button, alignment=Qt.AlignmentFlag.AlignLeft)

        self.filter_stack = _LibraryStack(filters)
        self.filter_stack.currentChanged.connect(self.filter_stack.updateGeometry)
        self.national_panel = QWidget(self.filter_stack)
        self.standard_panel = QWidget(self.filter_stack)
        self.filter_stack.addWidget(self.national_panel)
        self.filter_stack.addWidget(self.standard_panel)
        filters_layout.addWidget(self.filter_stack)
        list_layout.addWidget(filters)

        national = self._filter_grid(self.national_panel)
        self.national_search = self._search_entry(
            self.national_panel, "按条目编号、名称、发布版本或日期查询",
        )
        self.release_filter = self._combo(self.national_panel)
        self.category_filter = self._combo(self.national_panel)
        self.binding_filter = self._combo(self.national_panel)
        self.binding_filter.addItem("全部条目（已绑定优先）", None)
        self.binding_filter.addItem("仅看本软件已绑定", True)
        self.binding_filter.addItem("仅看未绑定条目", False)
        self._grid_field(national, "搜索", self.national_search, 0, 0, 2)
        self._grid_field(national, "国家库发布版次", self.release_filter, 2, 0)
        self._grid_field(national, "条目类别", self.category_filter, 2, 1)
        self._grid_field(national, "软件绑定", self.binding_filter, 4, 0, 2)
        self.release_filter.addItem("全部版次", None)
        self.category_filter.addItem("全部类别", None)
        try:
            for year in self._query.national_releases():
                self.release_filter.addItem(f"{year} 年版", year)
            for category in self._query.national_categories():
                self.category_filter.addItem(category, category)
        except NationalFactorAssetError:
            _LOGGER.exception("Unable to load national library filters")

        standard = self._filter_grid(self.standard_panel)
        self.standard_filter = self._combo(self.standard_panel)
        self.accounting_year_filter = self._combo(self.standard_panel)
        self.activity_filter = self._combo(self.standard_panel)
        self.standard_search = self._search_entry(self.standard_panel, "按活动、参数名称或条款查询")
        self._grid_field(standard, "标准版次", self.standard_filter, 0, 0, 2)
        self._grid_field(standard, "核算年度", self.accounting_year_filter, 2, 0)
        self._grid_field(standard, "活动", self.activity_filter, 2, 1)
        self._grid_field(standard, "搜索", self.standard_search, 4, 0, 2)
        self.standard_filter.addItem("请选择标准版次", None)
        for item in self._standards.values():
            text = f"{item.standard_number}  {item.standard_name}"
            self.standard_filter.addItem(text, item.standard_id)
            self.standard_filter.setItemData(
                self.standard_filter.count() - 1, text, Qt.ItemDataRole.ToolTipRole,
            )
        self.accounting_year_filter.addItem("未指定", None)
        for year in range(current_year, 1989, -1):
            self.accounting_year_filter.addItem(str(year), year)
        self.activity_filter.addItem("全部活动", None)
        self.activity_filter.setEnabled(False)

        self.condition_panel = QWidget(self.standard_panel)
        self.condition_panel.setObjectName("factorLibraryConditionPanel")
        self.condition_grid = self._filter_grid(self.condition_panel)
        standard.addWidget(self.condition_panel, 6, 0, 1, 2)
        self.condition_panel.hide()

        results, results_layout = surface("", self.list_page)
        toolbar = QHBoxLayout()
        self.result_summary = self._label("", results, "referenceLibrarySummary")
        toolbar.addWidget(self.result_summary, 1)
        self.detail_button = QPushButton("查看详情", results)
        self.detail_button.setObjectName("factorLibraryShowDetail")
        self.detail_button.setEnabled(False)
        toolbar.addWidget(self.detail_button)
        results_layout.addLayout(toolbar)
        self.selection_basis = self._label("", results, "factorLibrarySelectionBasis")
        self.selection_basis.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.selection_basis.hide()
        results_layout.addWidget(self.selection_basis)

        self.result_table = _FactorResultTable(results, row_padding=8, wrapped_text_column=0)
        self.result_table.setAccessibleName("参数与因子查询结果")
        self.result_table.setAccessibleDescription("按 Enter 打开所选条目的详情。")
        self.result_table.setMinimumHeight(240)
        self.result_table.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.result_table.installEventFilter(self)
        results_layout.addWidget(self.result_table, 1)
        self.empty_message = self._label("", results, "emptyStateDescription")
        results_layout.addWidget(self.empty_message, 1)
        self.pagination = QWidget(results)
        pagination_layout = QHBoxLayout(self.pagination)
        pagination_layout.setContentsMargins(0, 0, 0, 0)
        pagination_layout.addStretch(1)
        self.previous_button = QPushButton("上一页", self.pagination)
        self.page_indicator = QLabel(self.pagination)
        self.page_jump = QSpinBox(self.pagination)
        self.page_jump.setAccessibleName("跳转到页")
        self.page_jump.setPrefix("跳至 ")
        self.page_jump.setSuffix(" 页")
        self.page_jump.setKeyboardTracking(False)
        self.next_button = QPushButton("下一页", self.pagination)
        pagination_layout.addWidget(self.previous_button)
        pagination_layout.addWidget(self.page_indicator)
        pagination_layout.addWidget(self.page_jump)
        pagination_layout.addWidget(self.next_button)
        results_layout.addWidget(self.pagination)
        list_layout.addWidget(results, 1)

        self.detail_page = QWidget(self.view_stack)
        detail_layout = QVBoxLayout(self.detail_page)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.setSpacing(12)
        self.detail_back_button = QPushButton("返回查询结果", self.detail_page)
        self.detail_back_button.setObjectName("factorLibraryReturnToResults")
        self.detail_back_button.setShortcut(Qt.Key.Key_Escape)
        detail_layout.addWidget(self.detail_back_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.detail_scroll = QScrollArea(self.detail_page)
        self.detail_scroll.setObjectName("parameterDetailScroll")
        self.detail_scroll.setWidgetResizable(True)
        self.detail_scroll.setMinimumHeight(420)
        self.detail_host = QWidget(self.detail_scroll)
        self.detail_host.setObjectName("factorLibraryDetailHost")
        self.detail_host.setAutoFillBackground(False)
        self.detail_layout = QVBoxLayout(self.detail_host)
        self.detail_layout.setContentsMargins(0, 0, 0, 0)
        self.detail_layout.setSpacing(12)
        self.detail_scroll.setWidget(self.detail_host)
        detail_layout.addWidget(self.detail_scroll, 1)
        self.view_stack.addWidget(self.detail_page)

        self._apply_library_style()
        self.mode_buttons.idClicked.connect(self._set_mode)
        self.national_scope_button.toggled.connect(self._set_scope_search)
        self.standard_filter.currentIndexChanged.connect(self._standard_changed)
        self.activity_filter.currentIndexChanged.connect(self._activity_changed)
        self.accounting_year_filter.currentIndexChanged.connect(self._accounting_year_changed)
        self.release_filter.currentIndexChanged.connect(self._refresh)
        self.category_filter.currentIndexChanged.connect(self._refresh)
        self.binding_filter.currentIndexChanged.connect(self._refresh)
        self.national_search.textChanged.connect(self._refresh)
        self.standard_search.textChanged.connect(self._standard_search_changed)
        self.result_table.itemSelectionChanged.connect(self._update_detail_button)
        self.result_table.itemDoubleClicked.connect(self._open_result)
        self.detail_button.clicked.connect(self._open_result)
        self.detail_back_button.clicked.connect(self._close_detail)
        self.previous_button.clicked.connect(lambda: self._turn_page(-1))
        self.next_button.clicked.connect(lambda: self._turn_page(1))
        self.page_jump.valueChanged.connect(self._go_to_page)

    @staticmethod
    def _label(text: str, parent: QWidget, object_name: str) -> QLabel:
        label = QLabel(text, parent)
        label.setObjectName(object_name)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        return label

    @staticmethod
    def _filter_grid(panel: QWidget) -> QGridLayout:
        grid = QGridLayout(panel)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        return grid

    @staticmethod
    def _grid_field(grid: QGridLayout, name: str, field: QWidget, row: int, column: int, span: int = 1) -> None:
        label = QLabel(name, grid.parentWidget())
        label.setBuddy(field)
        field.setAccessibleName(name)
        grid.addWidget(label, row, column, 1, span)
        grid.addWidget(field, row + 1, column, 1, span)

    @staticmethod
    def _combo(parent: QWidget) -> QComboBox:
        combo = QComboBox(parent)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        combo.setMinimumContentsLength(8)
        return combo

    @staticmethod
    def _search_entry(parent: QWidget, placeholder: str) -> QLineEdit:
        field = QLineEdit(parent)
        field.setPlaceholderText(placeholder)
        field.setAccessibleDescription(placeholder)
        field.setClearButtonEnabled(True)
        return field

    def _apply_library_style(self) -> None:
        self.setStyleSheet(f"""
            QPushButton#referenceLibraryModeButton {{
                padding:8px 14px; border:1px solid {BORDER}; border-radius:6px;
                color:{PRIMARY_TEXT}; background:{CARD_BACKGROUND}; font-size:14px; }}
            QPushButton#referenceLibraryModeButton:checked {{
                color:{PRIMARY_BRAND}; background:{SURFACE_MUTED};
                border-color:{PRIMARY_BRAND}; font-weight:600; }}
            QPushButton#referenceLibraryModeButton:focus,
            QToolButton#parameterDetailTraceToggle:focus {{
                border-color:{PRIMARY_BRAND}; outline:1px solid {PRIMARY_BRAND}; }}
            QLabel#referenceLibrarySummary, QLabel#secondaryText {{
                color:{SECONDARY_TEXT}; }}
            QLabel#factorLibrarySelectionBasis {{
                color:{PRIMARY_TEXT}; background:{SURFACE_MUTED}; border-radius:6px; padding:8px 10px; }}
            QLabel#parameterReferenceValue {{ color:{PRIMARY_TEXT}; font-size:24px; font-weight:600; }}
            QLabel#parameterDetailName {{ color:{PRIMARY_TEXT}; font-size:18px; font-weight:600; }}
            QScrollArea#parameterDetailScroll, QWidget#factorLibraryDetailHost {{
                border:none; background:transparent; }}
            QToolButton#parameterDetailTraceToggle {{
                padding:7px 11px; border:1px solid {BORDER}; border-radius:6px;
                color:{PRIMARY_BRAND}; background:{SURFACE_MUTED}; text-align:left; }}
        """)

    def _is_release_search(self) -> bool:
        return self._mode == 0 and not self._use_context_search

    def _set_mode(self, index: int) -> None:
        if self._mode != index:
            self._mode = index
            self.mode_buttons.button(index).setChecked(True)
            self._sync_filter_panel()
            self._refresh()

    def _set_scope_search(self, enabled: bool) -> None:
        self._use_context_search = enabled
        self._sync_filter_panel()
        self._refresh()
        if enabled:
            self.standard_filter.setFocus()
        else:
            self.national_search.setFocus()

    def _sync_filter_panel(self) -> None:
        self.national_scope_button.setVisible(self._mode == 0)
        self.national_scope_button.setText(
            "返回发布资料查询" if self._use_context_search else "按核算工况查询",
        )
        self.filter_stack.setCurrentIndex(0 if self._is_release_search() else 1)

    def _standard_changed(self, *_args: object) -> None:
        self._selected_parameter = None
        self._conditions.clear()
        self._populate_activities()
        self._populate_conditions()
        self._refresh()

    def _standard_search_changed(self, *_args: object) -> None:
        self._selected_parameter = None
        self._refresh()

    def _populate_activities(self, selected: str | None = None) -> None:
        standard_id = self.standard_filter.currentData()
        with QSignalBlocker(self.activity_filter):
            self.activity_filter.clear()
            self.activity_filter.addItem("全部活动", None)
            try:
                activities = self._query.activities(standard_id) if standard_id else ()
            except AnnualFactorLibraryAssetError:
                activities = ()
            for activity in activities:
                self.activity_filter.addItem(activity, activity)
            self.activity_filter.setEnabled(bool(activities))
            self.activity_filter.setCurrentIndex(max(0, self.activity_filter.findData(selected)))

    def _accounting_year_changed(self, *_args: object) -> None:
        for key in ("period_start", "period_end", "selected_factor_id"):
            self._conditions.pop(key, None)
        self._refresh()

    def _activity_changed(self, *_args: object) -> None:
        self._selected_parameter = None
        self._conditions = {
            key: self._conditions[key] for key in ("period_start", "period_end") if key in self._conditions
        }
        self._populate_conditions()
        self._refresh()

    def _populate_conditions(self) -> None:
        while self.condition_grid.count():
            item = self.condition_grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        standard_id = self.standard_filter.currentData()
        activity = self.activity_filter.currentData()
        try:
            fields = self._query.condition_fields(standard_id, activity, self._conditions) if standard_id and activity else ()
        except AnnualFactorLibraryAssetError:
            _LOGGER.exception("Unable to load the factor library conditions for the selected activity")
            fields = ()
        self.condition_panel.setVisible(bool(fields))
        for index, (key, label, options) in enumerate(fields):
            if options:
                field = self._combo(self.condition_panel)
                field.addItem("未指定", None)
                for value, caption in options:
                    field.addItem(caption, value)
                selected = self._conditions.get(key)
                if selected and field.findData(selected) < 0:
                    field.addItem(selected, selected)
                field.setCurrentIndex(max(0, field.findData(selected)))
                field.currentIndexChanged.connect(
                    lambda _index, name=key, control=field: self._set_option_condition(name, control.currentData()),
                )
            else:
                field = self._search_entry(self.condition_panel, "按项目实际情况填写")
                field.setText(self._conditions.get(key, ""))
                field.textChanged.connect(lambda value, name=key: self._set_condition(name, value))
            field.setProperty("conditionKey", key)
            self._grid_field(self.condition_grid, label, field, (index // 2) * 2, index % 2)

    def _set_condition(self, key: str, value: str | None) -> None:
        if self._conditions.get(key) != value:
            self._conditions.pop("selected_factor_id", None)
        if value:
            self._conditions[key] = value
        else:
            self._conditions.pop(key, None)
        self._refresh()

    def _set_option_condition(self, key: str, value: str | None) -> None:
        self._set_condition(key, value)
        self._populate_conditions()
        for field in self.condition_panel.findChildren(QComboBox):
            if field.property("conditionKey") == key and field.isVisible():
                field.setFocus()
                break

    def _refresh(self, *_args: object) -> None:
        self._page_number = 0
        self._results = ()
        self._empty_message = "没有符合查询条件的条目。"
        try:
            if self._is_release_search():
                self._results = self._query.national_entries(
                    self.national_search.text(),
                    release_year=self.release_filter.currentData(),
                    source_category=self.category_filter.currentData(),
                    bound=self.binding_filter.currentData(),
                )
                self._results = tuple(sorted(self._results, key=lambda row: not row.bound))
            elif (standard_id := self.standard_filter.currentData()) is not None:
                self._results = self._query.standard_entries(
                    standard_id,
                    accounting_year=self.accounting_year_filter.currentData(),
                    activity=self.activity_filter.currentData(),
                    query=self.standard_search.text(),
                    conditions=self._conditions,
                    parameter=self._selected_parameter,
                )
                if self._mode == 0:
                    self._results = tuple(row for row in self._results if row.audit_status)
            else:
                self._empty_message = "选择标准版次后查看参数、因子适用情况和取值要求。"
        except AnnualFactorLibraryAssetError as error:
            _LOGGER.exception("Unable to read annual factor applicability")
            self._empty_message = error.user_message
        except NationalFactorAssetError:
            _LOGGER.exception("Unable to read the factor library")
            self._empty_message = _NATIONAL_CATALOG_UNAVAILABLE
        self._render_result_page()

    def _turn_page(self, direction: int) -> None:
        self._page_number += direction
        self._render_result_page()

    def _go_to_page(self, number: int) -> None:
        self._page_number = number - 1
        self._render_result_page()

    def _render_result_page(self) -> None:
        start = self._page_number * self._PAGE_SIZE
        self._visible_results = self._results[start:start + self._PAGE_SIZE]
        table = self.result_table
        with QSignalBlocker(table):
            table.clear()
            if self._is_release_search():
                headers = ("国家库条目", "发布版次", "值及单位", "采用状态")
                rows = (
                    (
                        result.name,
                        f"{result.entry.edition_year} 年版" if result.entry.edition_year else "—",
                        f"{result.entry.value_text} {result.entry.original_unit}",
                        result.status.removeprefix("已核验来源 · "),
                    )
                    for result in self._visible_results
                )
            else:
                headers = ("参数或取值项", "活动", "值及单位", "状态与来源")
                rows = (
                    (result.parameter, result.activity, f"{result.value} {result.unit}".strip() if result.value else "—",
                     self._standard_result_status(result))
                    for result in self._visible_results
                )
            _configure_table(table, headers)
            header = table.horizontalHeader()
            header.setStretchLastSection(False)
            table.fit_columns()
            table.setRowCount(len(self._visible_results))
            for row, values in enumerate(rows):
                for column, value in enumerate(values):
                    item = QTableWidgetItem(value or "—")
                    item.setToolTip(item.text())
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    table.setItem(row, column, item)
            table.clearSelection()
            table.scrollToTop()
            table.resizeRowsToContents()
        self._update_detail_button()

        total = len(self._results)
        page_count = (total + self._PAGE_SIZE - 1) // self._PAGE_SIZE
        self.result_summary.setText(f"共 {total} 条")
        self.result_table.setVisible(bool(total))
        self.empty_message.setText(self._empty_message if not total else "")
        self.empty_message.setVisible(not total)
        self.pagination.setVisible(page_count > 1)
        with QSignalBlocker(self.page_jump):
            self.page_jump.setRange(1, max(1, page_count))
            self.page_jump.setValue(self._page_number + 1)
        self.page_indicator.setText(f"第 {self._page_number + 1} 页，共 {page_count} 页")
        self.previous_button.setEnabled(self._page_number > 0)
        self.next_button.setEnabled(self._page_number + 1 < page_count)

    @staticmethod
    def _standard_result_status(result: StandardLibraryRow) -> str:
        source = "国家因子库" if result.national_entry_key is not None else result.source
        return f"{result.status}\n{source}" if source else result.status

    def _update_detail_button(self) -> None:
        indexes = self.result_table.selectionModel().selectedRows()
        self.detail_button.setEnabled(bool(indexes))
        basis = ""
        if indexes and not self._is_release_search():
            result = self._visible_results[indexes[0].row()]
            if not result.national_entry_key:
                basis = self._standard_selection_basis(result)
        self.selection_basis.setText(basis)
        self.selection_basis.setVisible(bool(basis))

    @staticmethod
    def _standard_selection_basis(result: StandardLibraryRow) -> str:
        location = result.source_location
        if result.source:
            location = " · ".join(
                part for part in (result.source, location if location not in result.source else "") if part
            )
        explanation = result.evidence or result.notes
        if result.status == NO_MATCH:
            explanation = "当前工况没有匹配的国家库条目。请按所选标准核对是否允许其他取值路径。"
        return "\n".join(filter(None, (location, explanation)))

    def eventFilter(self, watched: object, event: object) -> bool:  # type: ignore[override]
        if watched is self.result_table and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.detail_button.isEnabled():
                self._open_result()
                return True
        return super().eventFilter(watched, event)

    def _open_result(self, *_args: object) -> None:
        indexes = self.result_table.selectionModel().selectedRows()
        if not indexes:
            return
        result = self._visible_results[indexes[0].row()]
        self._detail_return_result = None
        self._show_detail(result)

    def _show_detail(self, result: NationalLibraryRow | StandardLibraryRow) -> None:
        _replace_layout_contents(self.detail_layout)
        if isinstance(result, NationalLibraryRow):
            self._show_national_detail(result)
        else:
            self._show_standard_detail(result)
        self.detail_back_button.setText(
            "返回取值详情" if self._detail_return_result is not None else "返回查询结果",
        )
        self.detail_layout.addStretch(1)
        self.view_stack.setCurrentWidget(self.detail_page)
        self.detail_scroll.verticalScrollBar().setValue(0)
        self.detail_back_button.setFocus()

    def _close_detail(self) -> None:
        if self._detail_return_result is not None:
            result, self._detail_return_result = self._detail_return_result, None
            self._show_detail(result)
            return
        self.view_stack.setCurrentWidget(self.list_page)
        self.result_table.setFocus()

    def _add_detail_heading(self, name: str, value: str, unit: str, status: str) -> None:
        card, layout = surface("", self.detail_host)
        layout.addWidget(self._label(name, card, "parameterDetailName"))
        if value:
            number = self._label(value, card, "parameterReferenceValue")
            number.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(number)
            if unit:
                layout.addWidget(self._label(unit, card, "parameterReferenceUnit"))
        layout.addWidget(self._label(status, card, "referenceLibrarySummary"))
        self.detail_layout.addWidget(card)

    def _add_detail_fields(self, title: str, rows: Iterable[tuple[str, str]]) -> None:
        self.detail_layout.addWidget(_detail_section(title, self.detail_host, rows))

    def _add_reference_links(self, references: Iterable[tuple[str, str | None]], layout: QVBoxLayout) -> None:
        for label, url in dict.fromkeys(references):
            if not url:
                continue
            button = QPushButton(label, layout.parentWidget())
            button.setObjectName("openOfficialReferenceButton")
            button.clicked.connect(lambda _checked=False, link=url: QDesktopServices.openUrl(QUrl(link)))
            layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)

    def _show_national_detail(self, result: NationalLibraryRow) -> None:
        entry = result.entry
        self._add_detail_heading(result.name, entry.value_text, entry.original_unit, result.status)
        self._add_detail_fields("适用条件", (
            ("条目类别", result.category),
            ("官方适用说明", entry.applicability or "官方条目未标明"),
            ("因子数据年度", str(entry.factor_year) if entry.factor_year else "官方条目未标明"),
        ))
        self._add_detail_fields("发布依据", (
            ("官方条目编号", result.official_number or "官方条目未标明"),
            ("来源版本", entry.source_version),
            ("国家库发布版次", f"{entry.edition_year} 年版" if entry.edition_year else "官方条目未标明"),
            ("因子发布日期", _date_text(entry.published_at)),
            ("可用起始日期", _date_text(entry.available_from)),
            ("官方出处", entry.source_location),
        ))
        self._add_reference_links((
            ("打开国家库官方条目", entry.source_url),
            ("打开因子发布公告", entry.publication_source_url),
            ("打开国家库发布公告", entry.database_release_source_url),
        ), self.detail_layout)
        self._add_national_audit(entry)

    def _add_national_audit(self, entry: VerifiedNationalFactorEntry) -> None:
        toggle = QToolButton(self.detail_host)
        toggle.setObjectName("parameterDetailTraceToggle")
        toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toggle.setCheckable(True)
        toggle.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        toggle.setText("核验与修订依据")
        toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.detail_layout.addWidget(toggle, alignment=Qt.AlignmentFlag.AlignLeft)
        host = QWidget(self.detail_host)
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        self.detail_layout.addWidget(host)
        host.hide()

        def toggle_audit(opened: bool) -> None:
            host.setVisible(opened)
            toggle.setArrowType(Qt.ArrowType.DownArrow if opened else Qt.ArrowType.RightArrow)
            if not opened or layout.count():
                return
            layout.addWidget(_detail_section("核验资料", host, (
                ("核验日期", _date_text(entry.checked_at)),
                ("登记编号", entry.verification_id),
                ("条目修订", str(entry.entry_revision)),
                ("离线数据版本", entry.asset_version),
                ("离线数据 SHA-256", entry.asset_sha256),
            )))
            try:
                history = self._query.national_history(entry)
            except NationalFactorAssetError:
                _LOGGER.exception("Unable to read national factor binding revisions")
                layout.addWidget(_text_section("采用依据", host, _NATIONAL_CATALOG_UNAVAILABLE))
                return
            if history:
                self._add_binding_history(host, layout, history)
        toggle.toggled.connect(toggle_audit)

    def _add_binding_history(self, host: QWidget, layout: QVBoxLayout, history) -> None:
        card, choice_layout = surface("软件登记的适用工况", host)
        choice = self._combo(card)
        choice.setAccessibleName("适用的标准版次和工况")
        choice.addItem("选择标准版次和工况", None)
        directions = {"purchase": "购入", "export": "输出"}
        for scope, binding in history:
            standard = self._standards.get(scope[0])
            standard_number = standard.standard_number if standard else "所选产品配置之外"
            direction = directions.get(scope[4], "")
            caption = " · ".join(filter(None, (
                standard_number, direction, scope[3],
                national_reference_status(True, binding.lifecycle_status), f"修订 {binding.binding_revision}",
            )))
            choice.addItem(caption)
            choice.setItemData(choice.count() - 1, binding.applicability_evidence, Qt.ItemDataRole.ToolTipRole)
        choice_layout.addWidget(choice)
        revision_layout = QVBoxLayout()
        revision_layout.setContentsMargins(0, 0, 0, 0)
        choice_layout.addLayout(revision_layout)
        layout.addWidget(card)

        def show_binding(index: int) -> None:
            _replace_layout_contents(revision_layout)
            if index < 1:
                return
            scope, binding = history[index - 1]
            revision_layout.addWidget(_detail_section("取值与修订依据", card, (
                ("采用依据", binding.applicability_evidence),
                ("状态", national_reference_status(True, binding.lifecycle_status)),
                ("适用期间", f"{_date_text(binding.valid_from)} 至 {_date_text(binding.valid_to)}"),
                ("状态生效日", _date_text(binding.lifecycle_effective_from)),
                ("地域", scope[3] or "—"),
                ("购售方向", directions.get(scope[4], "—")),
                ("绑定编号", binding.binding_id),
                ("绑定修订", str(binding.binding_revision)),
            )))

        choice.currentIndexChanged.connect(show_binding)

    def _show_standard_detail(self, result: StandardLibraryRow) -> None:
        self._add_detail_heading(result.parameter, result.value, result.unit, result.status)
        standard = self._standards.get(self.standard_filter.currentData())
        rows = [
            ("标准版次", standard.standard_number if standard else "—"),
            ("活动", result.activity),
            ("参数类型", result.kind),
            ("计量单位", result.unit),
        ]
        if result.direction:
            rows.append(("购售方向", result.direction))
        if result.required_conditions:
            rows.append(("需要核对的条件", "、".join(label for _, label in result.required_conditions)))
        if result.notes:
            rows.append(("取值与证明要求", result.notes))
        if result.evidence:
            rows.append(("核对依据", result.evidence))
        self._add_detail_fields("标准取值要求", rows)
        self._add_detail_fields("依据", (
            ("取值来源", result.source),
            ("资料定位", result.source_location),
            ("核对状态", result.audit_status),
        ))
        self._add_reference_links(result.references, self.detail_layout)
        if result.national_entry_key is not None:
            reference = QPushButton("查看国家库发布依据", self.detail_host)
            reference.clicked.connect(lambda: self._open_matching_national_detail(result))
            self.detail_layout.addWidget(reference, alignment=Qt.AlignmentFlag.AlignLeft)

    def _open_matching_national_detail(self, result: StandardLibraryRow) -> None:
        for row in self._query.national_entries(result.national_entry_key[0]):
            if (row.entry.verification_id, row.entry.entry_revision) == result.national_entry_key:
                self._detail_return_result = result
                self._show_detail(row)
                return

    def set_context(
        self,
        context: FactorLibraryContext | None,
        *,
        return_to_accounting: Callable[[], None] | None = None,
    ) -> None:
        if context is None and self._context is None:
            return
        if context is not None and self._context is None:
            self._browse_state = (
                self._mode, self.standard_filter.currentData(),
                self.accounting_year_filter.currentData(), self.activity_filter.currentData(),
                self.standard_search.text(), self._conditions.copy(), self._use_context_search,
            )
        self._context = context
        self._return_to_accounting = return_to_accounting
        self.return_to_accounting_button.setVisible(return_to_accounting is not None)
        self.context_notice.setVisible(context is not None)
        self.view_stack.setCurrentWidget(self.list_page)
        if context is not None:
            standard = self._standards.get(context.standard_id)
            standard_id = context.standard_id if standard and standard.version == context.standard_version else None
            notice = [standard.standard_number] if standard_id else ["当前产品配置未收录项目所选标准版次"]
            conditions = dict(context.conditions)
            if context.period_start and context.period_end:
                start, end = context.period_start.isoformat(), context.period_end.isoformat()
                conditions.update(period_start=start, period_end=end)
                notice.append(f"{start} 至 {end}")
            elif context.accounting_year:
                notice.append(f"{context.accounting_year} 年")
            if context.selected_factor_id:
                conditions["selected_factor_id"] = context.selected_factor_id
            activities = ()
            if standard_id and context.activity:
                try:
                    activities = tuple(dict.fromkeys(
                        row.activity for row in self._query.standard_entries(
                            standard_id, activity=context.activity, conditions=conditions,
                            parameter=context.parameter,
                        )
                    ))
                except AnnualFactorLibraryAssetError:
                    pass
            activity = activities[0] if len(activities) == 1 else None
            if activity:
                notice.append(activity)
            self.context_notice.setText("核算项目 · " + " · ".join(notice))
            self._selected_parameter = context.parameter
            self._set_standard_filters(
                1, standard_id, context.accounting_year,
                activity, "", conditions, True,
            )
            self.standard_filter.setFocus()
        elif self._browse_state is not None:
            self._selected_parameter = None
            self._set_standard_filters(*self._browse_state)
            self._browse_state = None

    def _set_standard_filters(self, mode, standard_id, year, activity, query, conditions, use_scope_search) -> None:
        self._mode = mode
        self._use_context_search = use_scope_search
        self.mode_buttons.button(mode).setChecked(True)
        with QSignalBlocker(self.national_scope_button):
            self.national_scope_button.setChecked(use_scope_search)
        self._sync_filter_panel()
        with (
            QSignalBlocker(self.standard_filter), QSignalBlocker(self.accounting_year_filter),
            QSignalBlocker(self.standard_search),
        ):
            self.standard_filter.setCurrentIndex(max(0, self.standard_filter.findData(standard_id)))
            if year and self.accounting_year_filter.findData(year) < 0:
                self.accounting_year_filter.addItem(str(year), year)
            self.accounting_year_filter.setCurrentIndex(max(0, self.accounting_year_filter.findData(year)))
            self.standard_search.setText(query)
        self._conditions = conditions
        self._populate_activities(activity)
        self._populate_conditions()
        self._refresh()

    def _on_return_to_accounting(self) -> None:
        if self._return_to_accounting is not None:
            self._return_to_accounting()
