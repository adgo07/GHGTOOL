"""Search the standards catalog and inspect an edition."""

from __future__ import annotations

from enum import Enum

from PySide6.QtCore import QEvent, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from packages.application.catalog_queries import CatalogQueryService
from packages.application.standard_registry import (
    OfflineCapability,
    OfflineEdition,
    StandardRegistry,
)
from packages.standards.catalog import (
    CatalogStandardType,
    CatalogStatus,
    StandardCatalogRecord,
    StandardDetail,
)

from .business_page_style import InfoTip, ReadableTable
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
from .standard_presentation import STANDARD_TESTING_LABEL, StandardPresentations
from .view_models import AppRoute


_STANDARD_IMPLEMENTED_LABEL = "已实现，待验收"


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
        self._saved_list_scroll: tuple[int | None, int, int] | None = None
        self._build_page()
        self._refresh()

    def _build_page(self) -> None:
        from .business_page_style import InfoTip, ReadableTable, surface
        self.add_header("标准库")
        self.page_title = self.findChild(QLabel, "pageTitle")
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
        self.header_actions.addWidget(InfoTip(
            "软件支持说明",
            "“测试”表示已开放核算测试，正式支持待验收。配套通则随行业标准使用，“—”表示无单独支持等级。",
            self,
        ))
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
            return STANDARD_TESTING_LABEL if self._standard_presentation(standard).testing else _STANDARD_IMPLEMENTED_LABEL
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
                elif column == 4 and value in (_STANDARD_IMPLEMENTED_LABEL, STANDARD_TESTING_LABEL):
                    tone = "testing" if value == STANDARD_TESTING_LABEL else "implemented"
                    badge = self._standard_badge(value, "standardCalculationBadge", tone, self.standard_table)
                    badge.setAccessibleName(f"软件支持：{value}")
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
        implemented = (
            self._can_account(standard)
            and standard.calculation_status == "IMPLEMENTED"
        )
        contribution = self._standard_presentation(standard)
        testing = implemented and contribution is not None and contribution.testing
        if self.page_title is not None:
            self.page_title.setText("标准详情")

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
        can_start = (
            self._can_account(standard)
            and detail.status is CatalogStatus.CURRENT
        )
        if can_start:
            accounting_label = f"按此标准核算（{STANDARD_TESTING_LABEL}）" if testing else "按此标准核算"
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
        support.setProperty("tone", "testing" if testing else "implemented" if implemented else "muted")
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
        implementation_note = QLabel(
            "软件测试范围，正式支持待验收。" if testing else "以下是软件实现说明，不是标准原文要求。",
            requirements,
        )
        implementation_note.setObjectName("standardImplementationNote")
        implementation_note.setWordWrap(True)
        requirements_layout.addWidget(implementation_note)
        requirement_text = (
            (
                "配套通则，作为行业核算的通用规则依据。",
                "已登记的通则参数供行业核算按适用条件采用。",
                "不单独发起核算；报告使用行业核算的已保存记录。",
            )
            if standard.standard_type is CatalogStandardType.COMMON_RULES
            else contribution.requirements
            if implemented and contribution is not None and contribution.requirements
            else (
                "企业年度边界内已覆盖的排放源。",
                "逐笔填报或导入企业输入模板。",
                "计算成功后生成不可编辑的记录，可导出 Word 报告。",
            )
            if implemented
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
        headings = ("适用业务", "活动数据", "核算与报告")
        if implemented and contribution and contribution.testing and contribution.requirements:
            headings = ("可核算工况", "需准备资料", "暂缓或边界")
        for row, (title, body) in enumerate(zip(headings, requirement_text)):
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
            QLabel[standardBadge="true"][tone="testing"] {{ color: #956420; background: #FFF5E1; }}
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
