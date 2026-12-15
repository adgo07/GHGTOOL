"""Saved record library and record details."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import fields
from datetime import datetime

from PySide6.QtCore import QEvent, QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QTabWidget,
    QPushButton,
    QStackedWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    QSizePolicy,
)

from packages.application.catalog_queries import CatalogQueryService
from packages.application.standard_registry import StandardRegistry
from packages.core.models import AccountingRecord, RecordStatus
from packages.core.record_summaries import RecordSummary
from packages.core.repositories import RecordRepository
from packages.ui.dialogs import MessageBox as QMessageBox

from .page_base import BasePage, Navigate
from .record_page_queries import (
    _summary_from_record,
    _summary_period_label,
    _record_repository_change_token,
)
from .record_presentation import (
    SnapshotState,
    build_record_report_model,
    format_amount,
    status_label,
    snapshot_state,
    standard_label,
)
from .report_export import export_saved_record_report, report_supplementary_dialog
from .industry_scope import INDUSTRY_SCOPE, edition_stage
from .standard_presentation import StandardPresentations
from .view_models import AppRoute


_LOGGER = logging.getLogger(__name__)


class RecordLibraryPage(BasePage):
    """Snapshot-backed business views over immutable calculation records."""

    PAGE_SIZE = 50

    def _edition_label(self, summary, *, multiline=False):
        key = summary.standard_id, summary.standard_version
        scope = INDUSTRY_SCOPE.get(key)
        if not scope:
            return standard_label(*key, self.standard_registry)
        separator = "\n" if multiline else " · "
        return f"{edition_stage(*key)} · {scope[1]}{separator}{scope[0]}"

    def __init__(
        self,
        record_repository: RecordRepository | None,
        parent: QWidget | None = None,
        project_service=None,
        navigate: Navigate | None = None,
        standard_registry=None,
        standard_presentations: StandardPresentations | None = None,
        catalog_service: CatalogQueryService | None = None,
    ) -> None:
        from .business_page_style import ReadableTable, surface
        super().__init__(AppRoute.RECORDS, parent)
        self.catalog_service = catalog_service or CatalogQueryService.empty()
        self.record_repository = record_repository
        self.project_service = project_service
        self._navigate = navigate
        self.standard_registry = standard_registry if standard_registry is not None else StandardRegistry(())
        self.standard_presentations = standard_presentations if standard_presentations is not None else {}
        self._page_index = 0
        self._filtered_records: tuple[RecordSummary, ...] = ()
        self._records: tuple[RecordSummary, ...] = ()
        self._all_summaries: tuple[RecordSummary, ...] = ()
        self._summaries_dirty = True
        self._loaded_record_token: object | None = None
        self._associations_dirty = True
        self._association_cache: dict[str, tuple[str, str]] = {}
        self._record_read_failed = False
        self._detail_record_id: str | None = None
        self._detail_record: AccountingRecord | None = None
        self.add_header("核算记录")
        self.page_title = self.findChild(QLabel, "pageTitle")
        self.view_stack = QStackedWidget(self)
        self.view_stack.setObjectName("recordPageStack")
        self.list_view = QWidget(self.view_stack)
        list_layout = QVBoxLayout(self.list_view)
        list_layout.setContentsMargins(0, 0, 0, 0)
        list_layout.setSpacing(16)

        filter_card, filter_layout = surface("", self.list_view, "recordFilterToolbar")
        filter_layout.setContentsMargins(0, 0, 0, 0)
        filter_card.setProperty("businessSurface", False)
        filter_row = QHBoxLayout()
        filter_row.setSpacing(12)
        self.search_input = QLineEdit(filter_card)
        self.search_input.setObjectName("recordSearchInput")
        self.search_input.setAccessibleName("搜索核算记录")
        self.search_input.setPlaceholderText("搜索企业、项目、核算单元、期间或记录编号")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._apply_filters)
        filter_row.addWidget(self.search_input, 1)
        self.status_filter = QComboBox(filter_card)
        self.status_filter.setObjectName("recordStatusFilter")
        self.status_filter.setAccessibleName("核算状态筛选")
        self.status_filter.addItem("全部状态", "ALL")
        self.status_filter.addItem("已完成", RecordStatus.COMPLETED.value)
        self.status_filter.addItem("含提醒", RecordStatus.COMPLETED_WITH_WARNINGS.value)
        self.status_filter.currentIndexChanged.connect(self._apply_filters)
        filter_row.addWidget(self.status_filter)
        filter_layout.addLayout(filter_row)
        scope_row = QHBoxLayout()
        self.year_filter = QComboBox(filter_card)
        self.year_filter.setAccessibleName("核算期间起始年份")
        self.standard_filter = QComboBox(filter_card)
        self.standard_filter.setAccessibleName("记录标准版次")
        self.standard_filter.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.standard_filter.setMinimumContentsLength(12)
        for combo in (self.year_filter, self.standard_filter):
            scope_row.addWidget(combo)
            combo.currentIndexChanged.connect(self._apply_filters)
        scope_row.addStretch(1)
        filter_layout.addLayout(scope_row)
        list_layout.addWidget(filter_card)

        records_card, records_layout = surface("", self.list_view, "recordListSurface")
        self.result_count = QLabel(records_card)
        self.result_count.setObjectName("recordResultCount")
        self.record_list = ReadableTable(records_card)
        self.record_list.installEventFilter(self)
        self.record_list.setObjectName("recordTable")
        self.record_list.setAccessibleName("核算记录列表")
        self.record_list.setAccessibleDescription(
            "按 Enter 打开所选记录。"
        )
        self.record_list.setColumnCount(7)
        self.record_list.setHorizontalHeaderLabels(
            ("企业 / 项目", "核算期间", "标准", "排放总量", "状态", "日期", "操作")
        )
        self.record_list.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.record_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.record_list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.record_list.setAlternatingRowColors(True)
        self.record_list.setWordWrap(True)
        self.record_list.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.record_list.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.record_list.setTabKeyNavigation(True)
        self.record_list.verticalHeader().setVisible(False)
        self.record_list.verticalHeader().setMinimumSectionSize(44)
        self.record_list.verticalHeader().setDefaultSectionSize(48)
        self.record_list.horizontalHeader().setStretchLastSection(True)
        self.record_list.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for column, width in enumerate((220, 88, 170, 110, 140, 104, 80)):
            self.record_list.setColumnWidth(column, width)
        self.record_list.horizontalHeader().setStretchLastSection(False)
        self.record_list.horizontalHeader().setMinimumSectionSize(64)
        self.record_list.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.record_list.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.record_list.setShowGrid(False)
        self.record_list.setMinimumHeight(340)
        self.record_list.cellActivated.connect(
            lambda row, _column: self._open_record_row(row)
        )
        self.record_list.cellDoubleClicked.connect(
            lambda row, _column: self._open_record_row(row)
        )
        records_layout.addWidget(self.record_list, 1)
        pagination = QHBoxLayout()
        pagination.addWidget(self.result_count, 1)
        self.previous_page = QPushButton("上一页", records_card)
        self.next_page = QPushButton("下一页", records_card)
        self.previous_page.clicked.connect(lambda: self._apply_filters(target_page=self._page_index - 1))
        self.next_page.clicked.connect(lambda: self._apply_filters(target_page=self._page_index + 1))
        pagination.addWidget(self.previous_page)
        pagination.addWidget(self.next_page)
        records_layout.addLayout(pagination)
        self.empty_action = QPushButton("清除筛选", records_card)
        self.empty_action.setObjectName("recordEmptyAction")
        self.empty_action.clicked.connect(self._empty_action)
        records_layout.addWidget(self.empty_action, 0, Qt.AlignmentFlag.AlignCenter)
        self.empty_action.hide()
        list_layout.addWidget(records_card, 1)
        self.view_stack.addWidget(self.list_view)

        self.detail_view = QWidget(self.view_stack)
        detail_layout = QVBoxLayout(self.detail_view)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.setSpacing(16)
        detail_header = QHBoxLayout()
        self.back_to_records_button = QPushButton("返回记录列表", self.detail_view)
        self.back_to_records_button.setObjectName("backToRecordListButton")
        self.back_to_records_button.clicked.connect(self._back_to_list)
        detail_header.addWidget(self.back_to_records_button)
        self.detail_heading = QLabel("核算记录详情", self.detail_view)
        self.detail_heading.setObjectName("recordDetailHeading")
        self.detail_heading.setWordWrap(True)
        detail_header.addWidget(self.detail_heading, 1)
        detail_layout.addLayout(detail_header)
        from .business_page_style import surface
        detail_card, detail_card_layout = surface("", self.detail_view, "recordDetailSurface")
        detail_card_layout.setContentsMargins(14, 12, 14, 12)
        detail_card_layout.setSpacing(10)
        self.record_total_caption = QLabel("排放总量", detail_card)
        self.record_total_caption.setObjectName("detailFieldLabel")
        self.record_total_value = QLabel("—", detail_card)
        self.record_total_value.setObjectName("recordFrozenTotal")
        self.record_total_value.setWordWrap(True)
        self.record_total_value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.record_identity = QLabel("", detail_card)
        self.record_identity.setObjectName("recordFrozenIdentity")
        self.record_identity.setWordWrap(True)
        result_header = QHBoxLayout()
        result_header.setSpacing(18)
        total_column = QVBoxLayout()
        total_column.setSpacing(3)
        total_column.addWidget(self.record_total_caption)
        total_column.addWidget(self.record_total_value)
        result_header.addLayout(total_column)
        self.record_identity.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.record_identity.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        result_header.addWidget(self.record_identity, 1)
        detail_card_layout.addLayout(result_header)
        self.detail_tabs = QTabWidget(detail_card)
        self.detail_tabs.setObjectName("recordDetailTabs")
        from .record_tables import RecordReportTab

        self.summary_view = RecordReportTab("recordSummaryView", include_audit=False, parent=self.detail_tabs)
        self.input_basis_view = RecordReportTab("recordInputBasisView", include_audit=False, searchable=True, parent=self.detail_tabs)
        self.detail_tabs.addTab(self.summary_view, "基本信息与结果")
        self.detail_tabs.addTab(self.input_basis_view, "输入数据与计算依据")
        detail_card_layout.addWidget(self.detail_tabs, 1)

        actions = QHBoxLayout()
        self.delete_button = QPushButton("删除记录", detail_card)
        self.delete_button.setObjectName("deleteRecordButton")
        self.delete_button.clicked.connect(self._delete_selected)
        actions.addWidget(self.delete_button)
        self.history_button = QPushButton("操作留痕", detail_card)
        self.history_button.clicked.connect(self._show_record_history)
        actions.addWidget(self.history_button)
        self.national_reference_button = QPushButton("查看国家库采用依据", detail_card)
        self.national_reference_button.setObjectName("recordNationalReferenceButton")
        self.national_reference_button.clicked.connect(self._show_national_references)
        self.national_reference_button.hide()
        actions.addStretch(1)
        actions.addWidget(self.national_reference_button)
        self.export_word_button = QPushButton("导出报告（Word）", detail_card)
        self.export_word_button.setObjectName("exportWordReportButton")
        self.export_word_button.clicked.connect(self._export_selected_report)
        detail_header.addWidget(self.export_word_button)
        detail_card_layout.addLayout(actions)
        detail_layout.addWidget(detail_card, 1)
        self.view_stack.addWidget(self.detail_view)
        self.body_layout.addWidget(self.view_stack, 1)

        self.refresh_records(force_reload=True)

    def _read_snapshot(self, method_name: str, record_id: str) -> tuple[object, bool]:
        getter = getattr(self.record_repository, method_name, None)
        if not callable(getter):
            return None, False
        try:
            return getter(record_id), False
        except Exception:
            return None, True

    def invalidate_project_associations(self) -> None:
        self._associations_dirty = True

    def invalidate_record_views(self, *, projects: bool = False) -> None:
        self._summaries_dirty = True
        if projects:
            self._associations_dirty = True

    def refresh_if_dirty(self) -> None:
        change_token = _record_repository_change_token(self.record_repository)
        if change_token is not None and change_token != self._loaded_record_token:
            self._summaries_dirty = True
        if self._summaries_dirty or self._associations_dirty:
            self.refresh_records(force_reload=self._summaries_dirty)

    def refresh_records(
        self,
        *_args: object,
        select_record_id: str | None = None,
        force_reload: bool = True,
    ) -> None:
        if force_reload:
            self._summaries_dirty = True
            self._associations_dirty = True
        if self._summaries_dirty:
            self._record_read_failed = False
            try:
                summaries_reader = getattr(self.record_repository, "list_summaries", None)
                if self.record_repository is None:
                    all_summaries = ()
                elif callable(summaries_reader):
                    all_summaries = tuple(summaries_reader())
                else:
                    all_summaries = tuple(
                        _summary_from_record(record)
                        for record in self.record_repository.list_all()
                    )
            except Exception:
                _LOGGER.exception("Unable to read formal record summaries")
                self._record_read_failed = True
                all_summaries = ()
            self._all_summaries = tuple(sorted(
                all_summaries,
                key=lambda record: (record.created_at, record.record_id),
                reverse=True,
            ))
            self._refresh_scope_filters()
            self._loaded_record_token = _record_repository_change_token(self.record_repository)
            self._summaries_dirty = False
        self._apply_filters(select_record_id=select_record_id)

    def _refresh_scope_filters(self) -> None:
        years = sorted({s.period_start.year for s in self._all_summaries}, reverse=True)
        editions = {(s.standard_id, s.standard_version) for s in self._all_summaries}
        standards = sorted(
            ((standard_label(sid, version, self.standard_registry), (sid, version))
             for sid, version in editions), key=lambda item: item[0],
        )
        for combo, label, choices in (
            (self.year_filter, "全部起始年份", [(str(year), year) for year in years]),
            (self.standard_filter, "全部标准版次", standards),
        ):
            selected = combo.currentData()
            with QSignalBlocker(combo):
                combo.clear()
                combo.addItem(label, None)
                for text, value in choices:
                    combo.addItem(text, value)
                    if selected == value:
                        combo.setCurrentIndex(combo.count() - 1)

    def _apply_filters(
        self,
        *filter_signal: object,
        select_record_id: str | None = None,
        target_page: int | None = None,
    ) -> None:
        change_token = _record_repository_change_token(self.record_repository)
        if not self._record_read_failed and change_token is not None and change_token != self._loaded_record_token:
            self._summaries_dirty = True
            self.refresh_records(force_reload=False, select_record_id=select_record_id)
            return
        selected_before = select_record_id or (
            self.record_list.item(self.record_list.currentRow(), 0).data(Qt.ItemDataRole.UserRole)
            if self.record_list.currentRow() >= 0
            and self.record_list.item(self.record_list.currentRow(), 0) is not None
            else None
        )
        query = self.search_input.text().strip().casefold()
        status = self.status_filter.currentData()
        year = self.year_filter.currentData()
        edition = self.standard_filter.currentData()
        associations_changed = self._associations_dirty
        associations = self._workspace_associations()
        records = tuple(
            record
            for record in self._all_summaries
            if (status == "ALL" or record.status.value == status)
            and (year is None or year == record.period_start.year)
            and (edition is None or edition == (record.standard_id, record.standard_version))
            and (
                not query
                or query in " ".join((
                    record.enterprise_name or "",
                    *associations.get(record.record_id, ()),
                    _summary_period_label(record),
                    standard_label(record.standard_id, record.standard_version, self.standard_registry),
                    format_amount(record.total_amount, record.total_unit),
                    status_label(record.status),
                    record.record_id,
                    record.standard_id,
                    record.period_start.isoformat(),
                    record.period_end.isoformat(),
                )).casefold()
            )
        )
        # A keystroke that leaves the matching rows unchanged needs no Qt rebuild.
        if filter_signal and not associations_changed and records == self._filtered_records:
            return
        self._filtered_records = records
        if select_record_id:
            position = next((i for i, record in enumerate(records) if record.record_id == select_record_id), 0)
            target_page = position // self.PAGE_SIZE
        elif filter_signal:
            target_page = 0
        last_page = max(0, (len(records) - 1) // self.PAGE_SIZE)
        self._page_index = min(max(0, self._page_index if target_page is None else target_page), last_page)
        start = self._page_index * self.PAGE_SIZE
        self._records = records[start:start + self.PAGE_SIZE]
        self.previous_page.setVisible(last_page > 0)
        self.next_page.setVisible(last_page > 0)
        self.previous_page.setEnabled(self._page_index > 0)
        self.next_page.setEnabled(self._page_index < last_page)
        self.record_list.setUpdatesEnabled(False)
        try:
            self.record_list.clearSpans()
            self.record_list.clearContents()
            self.record_list.setRowCount(len(self._records))
            selected_row = -1
            for index, summary in enumerate(self._records):
                company = summary.enterprise_name or "未填写企业名称"
                project_parts = associations.get(summary.record_id, ("未关联项目",))
                subline = " / ".join(dict.fromkeys(name for name in project_parts if name and name != company))
                total = format_amount(summary.total_amount, summary.total_unit)
                created = summary.created_at.astimezone().date().isoformat()
                period = _summary_period_label(summary)
                values = (
                    f"{company}\n{subline}" if subline else company,
                    period,
                    self._edition_label(summary, multiline=True),
                    total,
                    status_label(summary.status),
                    created,
                    "",
                )
                tooltip_suffix = (
                    f"核算时间：{summary.created_at.isoformat(timespec='seconds')}"
                )
                for column, value in enumerate(values):
                    item = QTableWidgetItem(value)
                    item.setToolTip(f"{value}\n{tooltip_suffix}" if value else tooltip_suffix)
                    if column == 0:
                        item.setData(Qt.ItemDataRole.UserRole, summary.record_id)
                    item.setData(
                        Qt.ItemDataRole.AccessibleTextRole,
                        f"{self.record_list.horizontalHeaderItem(column).text()}：{value or '打开记录'}",
                    )
                    item.setTextAlignment((Qt.AlignmentFlag.AlignRight if column == 3 else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignVCenter)
                    self.record_list.setItem(index, column, item)
                status_badge = QLabel(status_label(summary.status), self.record_list)
                status_badge.setObjectName("recordStatusBadge")
                warning = summary.status is RecordStatus.COMPLETED_WITH_WARNINGS
                status_badge.setProperty("warning", "true" if warning else "false")
                status_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
                status_badge.setAccessibleName(f"记录状态：{status_label(summary.status)}")
                status_host = QWidget(self.record_list)
                status_host.setObjectName("recordBadgeCell")
                status_layout = QHBoxLayout(status_host)
                status_layout.setContentsMargins(4, 0, 4, 0)
                status_badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
                status_layout.addWidget(status_badge, 0, Qt.AlignmentFlag.AlignCenter)
                status_badge.ensurePolished()
                status_badge.setMinimumWidth(status_badge.fontMetrics().horizontalAdvance(status_badge.text()) + 16)
                self.record_list.setColumnWidth(4, max(self.record_list.columnWidth(4), status_badge.minimumWidth() + 12))
                self.record_list.setCellWidget(index, 4, status_host)
                open_button = QPushButton("查看详情  ›", self.record_list)
                open_button.setObjectName("openRecordRowButton")
                open_button.setAccessibleName(f"打开 {company} 的核算记录详情")
                open_button.clicked.connect(
                    lambda _checked=False, selected=index: self._open_record_row(selected)
                )
                self.record_list.setCellWidget(index, 6, open_button)
                self.record_list.setRowHeight(index, 48)
                if summary.record_id == selected_before:
                    selected_row = index
            self.record_list.resizeRowsToContents()
            for row in range(len(self._records)):
                self.record_list.setRowHeight(row, max(48, self.record_list.rowHeight(row)))
            count_text = f"{len(records)} 条记录 / 共 {len(self._all_summaries)} 条 · 历史记录只读"
            if last_page:
                count_text = f"第 {self._page_index + 1} / {last_page + 1} 页 · {count_text}"
            self.result_count.setText("记录数量暂不可用" if self._record_read_failed else count_text)
            self.delete_button.setEnabled(bool(self._records))
            self.export_word_button.setEnabled(bool(self._records))
            self.empty_action.setVisible(not self._records and (self._record_read_failed or bool(self._all_summaries) or self._navigate is not None))
            self.empty_action.setText("重试" if self._record_read_failed else "清除筛选" if self._all_summaries else "新建核算")
            if self._records:
                selected_row = selected_row if selected_row >= 0 else 0
                self.record_list.setCurrentCell(selected_row, 0)
                self.record_list.selectRow(selected_row)
            else:
                self.record_list.insertRow(0)
                empty = QTableWidgetItem("记录读取失败" if self._record_read_failed else "没有匹配的记录" if self._all_summaries else "暂无核算记录")
                empty.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.record_list.setItem(0, 0, empty)
                self.record_list.setSpan(0, 0, 1, self.record_list.columnCount())
                self.record_list.setRowHeight(0, 80)
                self._clear_details("暂无符合条件的核算记录。")
        finally:
            self.record_list.setUpdatesEnabled(True)
        if self.view_stack.currentWidget() is self.detail_view:
            detail_row = next(
                (index for index, item in enumerate(self._records) if item.record_id == self._detail_record_id),
                -1,
            )
            if detail_row >= 0:
                self._show_selected_record(detail_row)
            else:
                self._back_to_list()

    def eventFilter(self, watched, event):
        if (watched is self.record_list and event.type() == QEvent.Type.KeyPress
                and event.modifiers() == Qt.KeyboardModifier.ControlModifier
                and event.key() in (Qt.Key.Key_Home, Qt.Key.Key_End)
                and len(self._filtered_records) > self.PAGE_SIZE):
            last = event.key() == Qt.Key.Key_End
            page = (len(self._filtered_records) - 1) // self.PAGE_SIZE if last else 0
            self._apply_filters(target_page=page)
            self.record_list.setCurrentCell(len(self._records) - 1 if last else 0, 0)
            return True
        return super().eventFilter(watched, event)

    def _empty_action(self):
        if self._record_read_failed:
            self.refresh_records(force_reload=True)
        elif not self._all_summaries and self._navigate is not None:
            self._navigate(AppRoute.NEW_ACCOUNTING)
        else:
            self.search_input.clear()
            self.status_filter.setCurrentIndex(0)
            self.year_filter.setCurrentIndex(0)
            self.standard_filter.setCurrentIndex(0)

    def _workspace_associations(self) -> dict[str, tuple[str, str]]:
        if not self._associations_dirty:
            return self._association_cache
        associations: dict[str, tuple[str, str]] = {}
        if self.project_service is None:
            self._association_cache = associations
            self._associations_dirty = False
            return self._association_cache
        try:
            for workspace in self.project_service.list_all():
                for unit in workspace.units:
                    for record_id in unit.record_ids:
                        associations.setdefault(record_id, (workspace.name, unit.name))
        except Exception:
            self._association_cache = {}
            return self._association_cache
        self._association_cache = associations
        self._associations_dirty = False
        return self._association_cache

    def open_record(self, record_id: str) -> bool:
        self.search_input.blockSignals(True)
        self.search_input.clear()
        self.search_input.blockSignals(False)
        for combo in (self.status_filter, self.year_filter, self.standard_filter):
            with QSignalBlocker(combo):
                combo.setCurrentIndex(0)
        record_is_cached = any(item.record_id == record_id for item in self._all_summaries)
        change_token = _record_repository_change_token(self.record_repository)
        records_changed = (
            change_token is not None
            and change_token != self._loaded_record_token
        )
        if self._summaries_dirty or records_changed or not record_is_cached:
            self.refresh_records(force_reload=True, select_record_id=record_id)
        else:
            self._apply_filters(select_record_id=record_id)
        row = self._row_for_record(record_id)
        if row >= 0:
            self._open_record_row(row)
            if self._detail_record_id == record_id:
                return True
        self._clear_details("这条记录已无法读取；请刷新列表后重试。")
        self._back_to_list()
        return False

    def _row_for_record(self, record_id: str) -> int:
        for row in range(len(self._records)):
            item = self.record_list.item(row, 0)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == record_id:
                return row
        return -1

    def _back_to_list(self) -> None:
        self._detail_record_id = None
        self._detail_record = None
        self.view_stack.setCurrentWidget(self.list_view)
        self.record_list.setFocus()
        if self.page_title is not None:
            self.page_title.setText("核算记录")

    def _open_selected_record(self) -> None:
        row = self.record_list.currentRow()
        self._open_record_row(row)

    def _open_record_row(self, row: int) -> None:
        if not 0 <= row < len(self._records):
            return
        self.record_list.setCurrentCell(row, 0)
        self.record_list.selectRow(row)
        self._show_selected_record(row)
        self.detail_tabs.setCurrentIndex(0)
        if self.page_title is not None:
            self.page_title.setText("核算记录详情")
        self.view_stack.setCurrentWidget(self.detail_view)
        self.back_to_records_button.setFocus()

    def _clear_details(self, message: str) -> None:
        self._detail_record_id = None
        self._detail_record = None
        self.record_total_value.setText("—")
        self.record_identity.clear()
        self.delete_button.setEnabled(False)
        self.history_button.setEnabled(False)
        self.export_word_button.setEnabled(False)
        self.national_reference_button.hide()
        self.summary_view.clear(message)
        self.input_basis_view.clear(message)

    def _load_detail_record(self, record_id: str) -> AccountingRecord | None:
        if self._detail_record_id == record_id and self._detail_record is not None:
            return self._detail_record
        if self.record_repository is None:
            return None
        getter = getattr(self.record_repository, "get", None)
        try:
            if callable(getter):
                record = getter(record_id)
            else:
                record = next(
                    (item for item in self.record_repository.list_all() if item.record_id == record_id),
                    None,
                )
        except Exception:
            _LOGGER.exception("Unable to read selected formal record")
            return None
        self._detail_record_id = record_id if record is not None else None
        self._detail_record = record
        return record

    def _show_selected_record(self, row: int) -> None:
        if row < 0 or row >= len(self._records):
            self._clear_details("请选择一条核算记录。")
            return
        summary = self._records[row]
        record = self._load_detail_record(summary.record_id)
        if record is None:
            self._clear_details("这条记录已无法读取；请刷新列表后重试。")
            return
        self._detail_record_id = summary.record_id
        self._detail_record = record
        self.delete_button.setEnabled(callable(getattr(self.record_repository, "delete", None)))
        self.history_button.setEnabled(callable(getattr(self.record_repository, "list_audit", None)))
        self.national_reference_button.setVisible(any(
            snapshot.national_factor is not None for snapshot in record.parameter_snapshots
        ))
        has_report = (
            self.standard_registry.supports(record.standard_id, record.standard_version)
            and self.standard_registry.require(record.standard_id, record.standard_version).report_factory is not None
        )
        self.export_word_button.setEnabled(has_report)
        contribution = self.standard_presentations.get((record.standard_id, record.standard_version))
        presentation = contribution.record_view() if contribution is not None and contribution.record_view else None
        self.record_total_caption.setText(
            presentation.total_caption if presentation is not None else "排放总量"
        )
        self.record_total_value.setText(format_amount(summary.total_amount, summary.total_unit))
        self.record_identity.setText(
            f"{self._edition_label(summary)}\n{status_label(summary.status)} · {_summary_period_label(summary)}"
        )
        getters = {
            "raw": "get_raw_input_snapshot",
            "rules": "get_effective_rule_set",
            "trace": "get_trace_snapshot",
            "provenance": "get_provenance_snapshot",
            "reporting": "get_reporting_snapshot",
            "qualification": "get_report_qualification",
        }
        values: dict[str, object] = {}
        errors: dict[str, bool] = {}
        for key, method in getters.items():
            values[key], errors[key] = self._read_snapshot(method, record.record_id)
        schema_getter = getattr(self.record_repository, "get_snapshot_schema_version", None)
        try:
            schema_available = bool(schema_getter(record.record_id)) if callable(schema_getter) else False
        except Exception:
            schema_available = any(errors.values())
        states = {
            key: snapshot_state(values[key], schema_available, read_error=errors[key])
            for key in ("raw", "trace", "provenance", "reporting", "qualification")
        }
        if not schema_available and not errors["raw"]:
            states["raw"] = SnapshotState.LEGACY
        qualification_state = states["qualification"]
        trace = values["trace"] if states["trace"] is SnapshotState.PRESENT else None
        reporting = values["reporting"] if states["reporting"] is SnapshotState.PRESENT else None
        raw = values["raw"] if states["raw"] is SnapshotState.PRESENT else None
        if states["raw"] is SnapshotState.LEGACY:
            report_notice="该历史记录生成时尚未保存完整业务输入；以下仅列出已冻结的信息。"
        elif states["raw"] is SnapshotState.CORRUPT:
            report_notice="无法读取该历史记录的业务输入快照；以下仅列出其他可取得的冻结信息。"
        else:
            report_notice=""
        fallback_inputs, sections, professional, full_basis = (
            presentation.business_sections(record, values, states, schema_available)
            if presentation is not None else ((), (), None, None)
        )
        model = None
        if has_report:
            try:
                model = build_record_report_model(
                    record, raw, trace, reporting, provenance=values["provenance"],
                    qualification=values["qualification"], standard_registry=self.standard_registry,
                )
            except ValueError:
                pass
        if model is None:
            fallback = (
                "此历史记录未提供业务报告表式；以下仍可查看保存时的业务结果、输入和依据。"
                if has_report else "当前配置无法生成此历史记录的报告，仍可查看冻结核算结果。"
            )
            self.summary_view.set_sections((), notices=(fallback,), business_sections=((
                "冻结核算结果",
                f"企业：{record.input_snapshot.enterprise_name or '未填写'}\n"
                f"核算标准：{standard_label(record.standard_id, record.standard_version, self.standard_registry)}\n"
                f"冻结排放总量：{format_amount(record.calculation_result.total_amount, record.calculation_result.total_unit)}",
            ),))
            self.input_basis_view.set_sections((), notices=(report_notice,) if report_notice else (),
                                               business_sections=(*fallback_inputs, *sections))
        else:
            summary_ids = presentation.summary_sections if presentation is not None else frozenset({"enterprise"})
            summary_sections = tuple(section for section in model.sections if section.section_id in summary_ids)
            detail_sections = tuple(section for section in model.sections if section.section_id not in summary_ids)
            detail_notices = [report_notice] if report_notice else []
            if presentation is not None:
                detail_notices.append(presentation.detail_notice(states, detail_sections))
            if not summary_sections:
                summary_sections, detail_sections = detail_sections, ()
            source_tooltip = presentation.source_tooltip if presentation is not None else None
            pending = tuple(note for section in model.sections if section.section_id == "pending-annexes"
                            for note in section.notes)
            self.summary_view.set_sections(summary_sections, notices=(*pending, *model.notices), source_tooltip=source_tooltip)
            self.input_basis_view.set_sections(
                detail_sections,
                notices=detail_notices,
                source_tooltip=source_tooltip,
                business_sections=(
                    *(fallback_inputs if states["raw"] is not SnapshotState.PRESENT or states["trace"] is not SnapshotState.PRESENT else ()),
                    *sections,
                ),
            )
        if full_basis is not None:
            for label in self.input_basis_view.business_basis_labels:
                if label.text() == professional:
                    label.setToolTip(full_basis)
                    label.setAccessibleDescription(full_basis)
        self.detail_heading.setText(record.input_snapshot.enterprise_name or "未填写企业名称")

    def _show_record_history(self) -> None:
        record = self._detail_record
        if record is None:
            return
        entries, failed = self._read_snapshot("list_audit", record.record_id)
        if failed:
            QMessageBox.warning(self, "操作留痕", "暂时无法读取这条记录的操作日志，请重试。")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("操作留痕")
        dialog.resize(550, 360)
        layout = QVBoxLayout(dialog)
        heading = QLabel(record.input_snapshot.enterprise_name or "核算记录", dialog)
        heading.setTextFormat(Qt.TextFormat.PlainText)
        heading.setObjectName("cardTitle")
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)
        layout.addWidget(heading)
        order = QLabel("操作时间（本地时间） · 最近操作在前", dialog)
        layout.addWidget(order)
        events = QListWidget(dialog)
        events.setObjectName("recordHistoryEvents")
        events.setAccessibleName("操作留痕，最近的操作在前")
        events.setWordWrap(True)
        events.setAlternatingRowColors(True)
        layout.addWidget(events)
        for entry in reversed(entries or ()):
            fields = entry if isinstance(entry, Mapping) else {
                key: getattr(entry, key, None) for key in ("action", "occurred_at", "actor", "details")
            }
            action = fields.get("action")
            timestamp = fields.get("occurred_at")
            if timestamp is None and action == "CREATE":
                timestamp = record.created_at
            when = timestamp.astimezone().strftime("%Y-%m-%d %H:%M:%S") if isinstance(timestamp, datetime) else "时间未记录"
            actor = fields.get("actor")
            who = {"system": "系统", "current_user": "本机用户"}.get(actor, actor or "操作人未记录")
            title = {"CREATE": "生成核算记录", "REPORT_EXPORT": "导出报告", "DELETE": "删除记录"}.get(action, "记录操作")
            details = fields.get("details") or {}
            lines = [f"{when}　{title}", str(who)]
            if action == "REPORT_EXPORT" and details.get("document_filename"):
                lines.append(str(details["document_filename"]))
            item = QListWidgetItem("\n".join(lines), events)
            item.setToolTip(item.text())
        if not events.count():
            events.addItem("该记录尚无可显示的操作日志。")
        close = QPushButton("关闭", dialog)
        close.clicked.connect(dialog.accept)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
        dialog.exec()
        dialog.deleteLater()

    def _show_national_references(self) -> None:
        if self._detail_record is not None:
            from .record_factor_details import show_record_national_references
            show_record_national_references(self, self._detail_record.parameter_snapshots)

    def _delete_selected(self) -> None:
        summary = next(
            (item for item in self._records if item.record_id == self._detail_record_id),
            None,
        )
        delete = getattr(self.record_repository, "delete", None)
        if summary is None or not callable(delete):
            return
        answer = QMessageBox.question(
            self,
            "确认删除核算记录",
            f"将删除 {summary.enterprise_name or '未填写企业'} 的 {summary.period_start} 至 {summary.period_end} 核算记录。"
            "删除后无法在软件中查看该记录，审计信息仍会保留。是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
            button_texts={QMessageBox.StandardButton.Yes: "删除"},
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            deleted = delete(summary.record_id, actor="current_user", reason="用户二次确认删除")
        except Exception:
            _LOGGER.exception("Unable to delete selected formal record")
            QMessageBox.warning(self, "记录删除失败", "无法删除所选记录。请检查本地记录数据后重试。")
            return
        if not deleted:
            QMessageBox.information(self, "记录不可用", "所选记录已无法读取，记录列表将刷新。")
        self._detail_record = None
        self._detail_record_id = None
        self.invalidate_record_views()
        self.refresh_records(force_reload=False)
        self._back_to_list()

    def _report_supplementary_dialog(self, record: AccountingRecord) -> dict[str, object] | None:
        if self.record_repository is None:
            return None
        return report_supplementary_dialog(self, self.record_repository, record)

    def _export_selected_report(self) -> None:
        if self._detail_record_id is None or self.record_repository is None:
            return
        record = self._load_detail_record(self._detail_record_id)
        if record is None:
            return
        export_saved_record_report(
            self,
            self.record_repository,
            record,
            supplementary_dialog=self._report_supplementary_dialog,
            standard_registry=self.standard_registry,
        )
