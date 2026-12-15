"""Home page and recent work."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPointF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPolygonF
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGraphicsDropShadowEffect,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    QSizePolicy,
)

from packages.application.project_workspaces import ProjectWorkspace, ProjectWorkspaceService
from packages.core.models import RecordStatus
from packages.core.record_summaries import RecordSummary
from packages.core.repositories import RecordRepository

from .branding import BrandLogo
from .design_tokens import (
    COMPACT_HOME_PAGE_SIDE_MARGIN,
    HOME_CANVAS_GRADIENT,
    HOME_PAGE_SIDE_MARGIN,
)
from .icons import load_tinted_icon, VectorIconLabel
from .page_base import BasePage, Navigate
from .project_feedback import project_recovery_ids
from .record_page_queries import (
    _summary_from_record,
    _summary_period_label,
    _record_repository_change_token,
)
from .record_presentation import status_label
from .industry_scope import INDUSTRY_SCOPE, edition_stage
from .view_models import AppRoute, NavigationItemViewModel, ShellViewModel


_LOGGER = logging.getLogger(__name__)


class _HomeHillsDecoration(QWidget):
    """Lightweight native decoration matching the V4 landing-page illustration."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("homeHillsDecoration")
        self.setFixedSize(295, 78)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.scale(self.width() / 295, self.height() / 78)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setOpacity(0.78)
        painter.setBrush(QColor("#b6d9ec"))
        painter.drawPolygon(QPolygonF((
            QPointF(0, 62), QPointF(44, 45), QPointF(70, 56),
            QPointF(131, 17), QPointF(180, 57), QPointF(228, 35),
            QPointF(270, 60), QPointF(295, 64), QPointF(295, 69),
            QPointF(0, 69),
        )))
        painter.setBrush(QColor("#9bccdc"))
        painter.drawPolygon(QPolygonF((
            QPointF(18, 64), QPointF(74, 54), QPointF(127, 65),
            QPointF(182, 29), QPointF(231, 62), QPointF(277, 54),
            QPointF(295, 65), QPointF(295, 69), QPointF(18, 69),
        )))
        painter.setBrush(QColor("#9bd6d5"))
        painter.drawPolygon(QPolygonF((
            QPointF(111, 63), QPointF(176, 48), QPointF(218, 58),
            QPointF(259, 42), QPointF(292, 64), QPointF(292, 69),
            QPointF(111, 69),
        )))
        painter.setBrush(QColor("#c9e6f3"))
        painter.drawEllipse(0, 65, 295, 12)
        painter.end()


class HomePage(BasePage):
    """Task-first, standard-neutral home backed by saved projects and records."""

    record_requested = Signal(str)
    project_requested = Signal(str)
    project_manager_requested = Signal()

    def __init__(
        self,
        view_model: ShellViewModel,
        navigate: Navigate,
        parent: QWidget | None = None,
        record_repository: RecordRepository | None = None,
        project_service: ProjectWorkspaceService | None = None,
        logo_path: Path | None = None,
        icon_directory: Path | None = None,
    ) -> None:
        super().__init__(AppRoute.HOME, parent)
        self.record_repository = record_repository
        self.project_service = project_service
        self._icon_directory = icon_directory
        self._navigate = navigate
        self.entry_buttons: dict[AppRoute, QPushButton] = {}
        self.project_layout: QVBoxLayout
        self.recent_layout: QVBoxLayout
        self.body_layout.setSpacing(0)
        self.body_layout.setContentsMargins(
            HOME_PAGE_SIDE_MARGIN, 36, HOME_PAGE_SIDE_MARGIN, 25
        )
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(
            f"QWidget#page_home {{ background: {HOME_CANVAS_GRADIENT}; }}"
        )

        self.body_layout.addWidget(
            self._build_home_header(view_model, logo_path, navigate)
        )
        self.body_layout.addSpacing(25)
        self.body_layout.addWidget(self._build_entry_cards(view_model, navigate))
        QWidget.setTabOrder(next(reversed(self.entry_buttons.values())), self.home_settings_button)
        self.body_layout.addSpacing(20)
        self.body_layout.addWidget(self._build_recent_work(navigate))
        self.body_layout.addStretch(1)
        self._project_data_dirty = True
        self._record_data_dirty = True
        self._loaded_record_token: object | None = None

    def set_page_margin(self, margin: int) -> None:
        self.home_decoration.setVisible(self.width() >= 1100)
        compact = margin == COMPACT_HOME_PAGE_SIDE_MARGIN
        self.body_layout.setContentsMargins(
            margin,
            26 if compact else 36,
            margin,
            23 if compact else 25,
        )

    def _icon_label(
        self,
        name: str,
        color: str,
        size: int,
        parent: QWidget,
    ) -> QLabel:
        icon = load_tinted_icon(self._icon_directory / f"{name}.svg", color, size) if self._icon_directory else QIcon()
        return VectorIconLabel(icon, size, parent)

    @staticmethod
    def _apply_home_shadow(widget: QWidget, alpha: int = 14) -> None:
        shadow = QGraphicsDropShadowEffect(widget)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(39, 81, 113, alpha))
        widget.setGraphicsEffect(shadow)

    def _build_home_header(
        self,
        view_model: ShellViewModel,
        logo_path: Path | None,
        navigate: Navigate,
    ) -> QWidget:
        header = QWidget(self)
        header.setObjectName("homeHeader")
        header.setMinimumHeight(130)
        header.setMaximumHeight(130)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(30)

        title_row = QWidget(header)
        title_row.setObjectName("homeTitleRow")
        title_layout = QHBoxLayout(title_row)
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(21)

        logo_label = BrandLogo(logo_path, title_row)
        logo_label.setObjectName("homeLogo")
        title_layout.addWidget(logo_label)

        divider = QFrame(title_row)
        divider.setObjectName("homeBrandDivider")
        divider.setFixedSize(1, 60)
        divider.setStyleSheet(
            "QFrame#homeBrandDivider { background: #bad0e0; border: none; }"
        )
        title_layout.addWidget(divider)

        title = QLabel(view_model.home_title, title_row)
        title.setObjectName("pageTitle")
        title.setWordWrap(True)
        title.setStyleSheet("font-size: 30px; font-weight: 800; color: #183c57;")
        title_layout.addWidget(title, 1)
        header_layout.addWidget(title_row, 1)
        actions = QVBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(0)
        settings_item = next(
            item for item in view_model.navigation if item.route is AppRoute.SETTINGS
        )
        self.home_settings_button = self._build_home_settings(settings_item, header, navigate)
        actions.addWidget(self.home_settings_button, 0, Qt.AlignmentFlag.AlignRight)
        self.home_decoration = _HomeHillsDecoration(header)
        actions.addWidget(self.home_decoration, 0, Qt.AlignmentFlag.AlignRight)
        header_layout.addLayout(actions)
        return header

    def _build_entry_cards(
        self,
        view_model: ShellViewModel,
        navigate: Navigate,
    ) -> QWidget:
        workspace = QWidget(self)
        workspace.setObjectName("primaryWorkspace")
        layout = QHBoxLayout(workspace)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        entries = [
            item
            for item in view_model.navigation
            if item.route not in {AppRoute.HOME, AppRoute.SETTINGS}
        ]
        for item in entries:
            primary = item.route is AppRoute.NEW_ACCOUNTING
            label = item.label
            button = QPushButton(label, workspace)
            button.setObjectName("homeEntryButton")
            button.setProperty("route", item.route.value)
            button.setProperty("primary", primary)
            button.setAccessibleName(label)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button_layout = QVBoxLayout(button)
            button_layout.setContentsMargins(18, 18, 18, 18)
            button_layout.setSpacing(0)

            icon_box = QFrame(button)
            icon_box.setObjectName("homeActionIcon")
            icon_box.setFixedSize(43, 43)
            icon_box_layout = QVBoxLayout(icon_box)
            icon_box_layout.setContentsMargins(0, 0, 0, 0)
            entry_icon = self._icon_label(
                item.icon_name,
                "#FFFFFF" if primary else "#197cc2",
                24,
                icon_box,
            )
            entry_icon.setObjectName("homeEntryIcon")
            icon_box_layout.addWidget(entry_icon)
            button_layout.addWidget(icon_box)
            button_layout.addSpacing(12)

            title = QLabel(label, button)
            title.setObjectName("homeEntryTitle")
            title.setWordWrap(True)
            button_layout.addWidget(title)

            button.setStyleSheet("""
                QPushButton#homeEntryButton {
                    background: #FFFFFF; border: 2px solid #dae7f1; border-radius: 14px;
                    min-height: 114px; padding: 0; color: transparent; text-align: left;
                }
                QPushButton#homeEntryButton:hover {
                    border-color: #a7cce9; background: #FFFFFF;
                }
                QPushButton#homeEntryButton:focus {
                    border: 2px solid #4a9fd5;
                }
                QPushButton#homeEntryButton:disabled {
                    background: #FFFFFF;
                }
                QPushButton#homeEntryButton[primary="true"] {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                        stop:0 #116FAE, stop:1 #116FAE);
                    border: 2px solid #116FAE;
                }
                QPushButton#homeEntryButton[primary="true"]:hover {
                    border-color: #348fc2;
                }
                QLabel#homeEntryTitle {
                    color: #18364f; font-size: 17px; font-weight: 700;
                }
                QPushButton#homeEntryButton[primary="true"] QLabel#homeEntryTitle {
                    color: #FFFFFF;
                }
                QFrame#homeActionIcon {
                    background: #e9f4fd; border: none; border-radius: 12px;
                }
                QPushButton#homeEntryButton[primary="true"] QFrame#homeActionIcon {
                    background: rgba(255, 255, 255, 0.19);
                }
            """)
            button.setMinimumHeight(118)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.clicked.connect(
                lambda _checked=False, route=item.route: navigate(route)
            )
            layout.addWidget(
                button,
                147 if primary else 100,
            )
            self.entry_buttons[item.route] = button
            self._apply_home_shadow(
                button,
                alpha=19 if primary else 11,
            )
        return workspace

    def _create_home_card(
        self,
        object_name: str,
        title: str,
        icon_name: str,
        action_text: str,
        action,
    ) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame(self)
        card.setObjectName(object_name)
        card.setMinimumHeight(279)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(22, 20, 22, 20)
        card_layout.setSpacing(14)

        heading = QWidget(card)
        heading.setObjectName("homeCardHeader")
        heading_layout = QHBoxLayout(heading)
        heading_layout.setContentsMargins(0, 0, 0, 0)
        heading_layout.setSpacing(8)
        icon = self._icon_label(icon_name, "#18364f", 18, heading)
        icon.setFixedSize(20, 20)
        heading_layout.addWidget(icon)
        title_label = QLabel(title, heading)
        title_label.setObjectName("homeCardTitle")
        heading_layout.addWidget(title_label)
        heading_layout.addStretch(1)
        action_button = QPushButton(action_text, heading)
        action_button.setObjectName("homeCardAction")
        action_button.setAccessibleName(action_text)
        action_button.setCursor(Qt.CursorShape.PointingHandCursor)
        action_button.clicked.connect(
            lambda _checked=False: action()
        )
        heading_layout.addWidget(action_button)
        card_layout.addWidget(heading)

        content = QWidget(card)
        content.setObjectName(f"{object_name}Content")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        card_layout.addWidget(content, 1)
        card.setStyleSheet("""
            QFrame#recentProjectsCard, QFrame#recentRecordsCard {
                background: #FFFFFF; border: 2px solid #dae7f1; border-radius: 14px;
            }
            QLabel#homeCardTitle {
                color: #18364f; font-size: 17px; font-weight: 700;
            }
            QPushButton#homeCardAction {
                border: none; background: transparent; color: #12649a;
                font-size: 13px; font-weight: 600; padding: 4px 2px;
            }
            QPushButton#homeCardAction:hover { text-decoration: underline; }
            QPushButton#homeCardAction:focus {
                border: 2px solid #4a9fd5; border-radius: 4px;
            }
        """)
        self._apply_home_shadow(card)
        if object_name == "recentProjectsCard":
            self.project_layout = content_layout
        else:
            self.recent_layout = content_layout
        return card, content_layout

    def _build_recent_work(self, navigate: Navigate) -> QWidget:
        recent_work = QWidget(self)
        recent_work.setObjectName("recentWorkCard")
        layout = QHBoxLayout(recent_work)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        projects_card, _ = self._create_home_card(
            "recentProjectsCard",
            "最近项目",
            "new",
            "查看全部项目",
            lambda: self.project_manager_requested.emit(),
        )
        records_card, _ = self._create_home_card(
            "recentRecordsCard",
            "最近核算记录",
            "records",
            "查看全部记录",
            lambda: navigate(AppRoute.RECORDS),
        )
        layout.addWidget(projects_card, 94)
        layout.addWidget(records_card, 135)
        return recent_work

    def _build_home_settings(
        self,
        settings_item: NavigationItemViewModel,
        parent: QWidget,
        navigate: Navigate,
    ) -> QPushButton:
        settings_button = QPushButton(settings_item.label, parent)
        settings_button.setObjectName("homeSettingsButton")
        settings_button.setProperty("route", settings_item.route.value)
        settings_button.setAccessibleName(settings_item.label)
        settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_button.setMinimumHeight(32)
        if self._icon_directory is not None:
            settings_button.setIcon(
                load_tinted_icon(
                    self._icon_directory / f"{settings_item.icon_name}.svg",
                    "#197cc2",
                    size=16,
                )
            )
        settings_button.setIconSize(QSize(18, 18))

        settings_button.clicked.connect(
            lambda _checked=False: navigate(AppRoute.SETTINGS)
        )
        return settings_button

    def _clear_layout(self, layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _show_project_empty(self, title: str, description: str) -> None:
        self._clear_layout(self.project_layout)
        title_label = QLabel(title)
        title_label.setObjectName("projectRecentStateTitle")
        title_label.setWordWrap(True)
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_label.setStyleSheet("color: #213a4f; font-size: 16px; font-weight: 700;")
        unavailable = "不可用" in title
        title_label.setText(description if unavailable else title)
        self.project_layout.addStretch(1)
        self.project_layout.addWidget(title_label)
        action = QPushButton("重试" if unavailable else "新建核算", self)
        action.setObjectName("projectRecentStateAction")
        action.clicked.connect(lambda _checked=False: self.refresh_recent_records() if unavailable else self._navigate(AppRoute.NEW_ACCOUNTING))
        self.project_layout.addWidget(action, 0, Qt.AlignmentFlag.AlignCenter)
        self.project_layout.addStretch(2)

    def _show_record_empty(self, title: str, description: str) -> None:
        self._clear_layout(self.recent_layout)
        title_label = QLabel(title)
        title_label.setObjectName("recordRecentStateTitle")
        title_label.setWordWrap(True)
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_label.setStyleSheet("color: #213a4f; font-size: 16px; font-weight: 700;")
        unavailable = "不可用" in title
        title_label.setText(description if unavailable else title)
        self.recent_layout.addStretch(1)
        self.recent_layout.addWidget(title_label)
        action = QPushButton("重试" if unavailable else "新建核算", self)
        action.setObjectName("recordRecentStateAction")
        action.clicked.connect(lambda _checked=False: self.refresh_recent_records() if unavailable else self._navigate(AppRoute.NEW_ACCOUNTING))
        self.recent_layout.addWidget(action, 0, Qt.AlignmentFlag.AlignCenter)
        self.recent_layout.addStretch(2)

    def _build_project_resume_card(
        self,
        workspace: ProjectWorkspace,
        updated_at: datetime | None,
        *,
        read_only: bool = False,
    ) -> QWidget:
        resume = QFrame()
        resume.setObjectName("resumeProjectCard")
        resume.setStyleSheet("""
            QFrame#resumeProjectCard {
                background: #f1faf9; border: 1px solid #cbe7e5; border-radius: 12px;
            }
            QFrame#homeProjectIconBox {
                background: #e0f3ef; border: none; border-radius: 12px;
            }
            QLabel#recentProjectLabel {
                color: #213a4f; font-size: 14px; font-weight: 700;
            }
            QLabel#homeProjectUpdated, QLabel#homeProjectDescription {
                color: #526A7D; font-size: 12px;
            }
            QPushButton#resumeProjectButton {
                background: #197cc2; border: 1px solid #197cc2; border-radius: 8px;
                color: #FFFFFF; padding: 0 12px; min-height: 34px;
                font-size: 12px; font-weight: 650;
            }
            QPushButton#resumeProjectButton:hover {
                background: #12649a; border-color: #12649a;
            }
            QPushButton#resumeProjectButton:focus { border: 2px solid #7ec4ed; }
        """)
        layout = QHBoxLayout(resume)
        layout.setContentsMargins(16, 15, 16, 15)
        layout.setSpacing(12)

        icon_box = QFrame(resume)
        icon_box.setObjectName("homeProjectIconBox")
        icon_box.setFixedSize(46, 46)
        icon_layout = QVBoxLayout(icon_box)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon_layout.addWidget(self._icon_label("new", "#168268", 24, icon_box))
        layout.addWidget(icon_box, 0, Qt.AlignmentFlag.AlignTop)

        details = QWidget(resume)
        details_layout = QVBoxLayout(details)
        details_layout.setContentsMargins(0, 0, 0, 0)
        details_layout.setSpacing(4)
        name = QLabel(workspace.name, details)
        name.setObjectName("recentProjectLabel")
        name.setWordWrap(True)
        name.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        details_layout.addWidget(name)

        if updated_at is not None:
            updated = QLabel(
                f"最近修改：{updated_at.astimezone().strftime('%Y-%m-%d %H:%M')}",
                details,
            )
            updated.setObjectName("homeProjectUpdated")
            details_layout.addWidget(updated)

        scope = INDUSTRY_SCOPE.get(workspace.standard_identity)
        industry = f"{scope[1]} · " if scope else ""
        description = QLabel(
            f"{industry}{len(workspace.units)} 个核算单元" + (" · 待恢复，只读" if read_only else ""),
            details,
        )
        description.setObjectName("homeProjectDescription")
        description.setWordWrap(True)
        details_layout.addWidget(description)
        layout.addWidget(details, 1)

        button_label = "查看项目" if read_only else "继续编辑"
        button = QPushButton(button_label, resume)
        button.setObjectName("resumeProjectButton")
        button.setAccessibleName(f"{button_label}：{workspace.name}")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(
            lambda _checked=False, project_id=workspace.project_id:
                self.project_requested.emit(project_id)
        )
        layout.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
        return resume

    def _build_recent_record_table(
        self,
        records: tuple[RecordSummary, ...],
    ) -> QTableWidget:
        table = QTableWidget(len(records), 5)
        table.setObjectName("homeRecentTable")
        table.setAccessibleName("最近核算记录")
        table.setAccessibleDescription(
            "显示最近三条正式核算记录；选择打开可查看不可变记录详情。"
        )
        table.setHorizontalHeaderLabels(
            ("企业 / 项目", "周期", "状态", "日期", "操作")
        )
        table.verticalHeader().setVisible(False)
        table.setShowGrid(False)
        table.setAlternatingRowColors(False)
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        header = table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setDefaultAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        header.setMinimumSectionSize(62)
        for column, width in enumerate((190, 108, 140, 108, 80)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            table.setColumnWidth(column, width)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        operation_header = table.horizontalHeaderItem(4)
        if operation_header is not None:
            operation_header.setTextAlignment(
                Qt.AlignmentFlag.AlignCenter
            )
        table.setTextElideMode(Qt.TextElideMode.ElideRight)
        table.setStyleSheet("""
            QTableWidget#homeRecentTable {
                border: none; background: transparent; color: #213a4f;
                font-size: 12px; outline: none;
            }
            QTableWidget#homeRecentTable QHeaderView::section {
                background: #f4f8fc; color: #597187; border: none;
                padding: 9px 8px; font-size: 11px; font-weight: 650;
            }
            QTableWidget#homeRecentTable::item {
                border-bottom: 1px solid #edf2f6; padding: 8px;
            }
            QTableWidget#homeRecentTable::item:hover { background: #f9fcff; }
        """)
        table.verticalHeader().setDefaultSectionSize(50)

        for row, record in enumerate(records):
            enterprise = record.enterprise_name or "未填写企业"
            period = _summary_period_label(record)
            name_item = QTableWidgetItem(enterprise)
            name_item.setTextAlignment(
                Qt.AlignmentFlag.AlignCenter
            )
            name_item.setToolTip(enterprise)
            table.setItem(row, 0, name_item)
            period_item = QTableWidgetItem(period)
            period_item.setTextAlignment(
                Qt.AlignmentFlag.AlignCenter
            )
            table.setItem(row, 1, period_item)

            status_text = status_label(record.status)
            stage = edition_stage(record.standard_id, record.standard_version)
            if stage:
                status_text = f"{stage} · {status_text}"
            status = QLabel(status_text)
            status.setObjectName("homeRecordStatus")
            status.setAlignment(
                Qt.AlignmentFlag.AlignCenter
            )
            status.setAccessibleName(f"核算状态：{status_text}")
            is_warning = record.status is RecordStatus.COMPLETED_WITH_WARNINGS
            status_color = (
                "background: #fff5e1; color: #956420;"
                if is_warning
                else "background: #e7f6f0; color: #168268;"
            )
            status.setStyleSheet(
                f"QLabel {{ border-radius: 7px; padding: 3px 8px; font-size: 11px; {status_color} }}"
            )
            table.setCellWidget(row, 2, status)

            date_item = QTableWidgetItem(
                record.created_at.astimezone().date().isoformat()
            )
            date_item.setTextAlignment(
                Qt.AlignmentFlag.AlignCenter
            )
            table.setItem(row, 3, date_item)

            action = QPushButton("打开  ›")
            action.setObjectName("openRecentRecordButton")
            action.setAccessibleName(f"打开{enterprise} {period}的核算记录")
            action.setCursor(Qt.CursorShape.PointingHandCursor)
            action.setStyleSheet("""
                QPushButton#openRecentRecordButton {
                    border: none; background: transparent; color: #12649a;
                    min-height: 24px; max-height: 24px;
                    padding: 2px; font-size: 12px; font-weight: 600;
                    text-align: left;
                }
                QPushButton#openRecentRecordButton:hover { text-decoration: underline; }
                QPushButton#openRecentRecordButton:focus {
                    border: 2px solid #4a9fd5; border-radius: 4px;
                }
            """)
            action.clicked.connect(
                lambda _checked=False, record_id=record.record_id:
                    self.record_requested.emit(record_id)
            )
            action.setFixedHeight(28)
            action_cell = QWidget(table)
            action_layout = QHBoxLayout(action_cell)
            action_layout.setContentsMargins(4, 0, 4, 0)
            action_layout.setSpacing(0)
            action_layout.addWidget(
                action, 0, Qt.AlignmentFlag.AlignCenter
            )
            table.setCellWidget(row, 4, action_cell)
        table.resizeRowsToContents()
        for row in range(table.rowCount()):
            table.setRowHeight(row, 44)
        return table

    def invalidate_project_data(self) -> None:
        self._project_data_dirty = True

    def invalidate_record_views(self, *, projects: bool = False) -> None:
        self._record_data_dirty = True
        if projects:
            self._project_data_dirty = True

    def refresh_if_dirty(self) -> None:
        change_token = _record_repository_change_token(self.record_repository)
        if change_token is not None and change_token != self._loaded_record_token:
            self._record_data_dirty = True
        if self._record_data_dirty or self._project_data_dirty:
            self.refresh_recent_records(force_reload=False)

    def refresh_recent_records(self, *, force_reload: bool = True) -> None:
        """Refresh dirty home projections while keeping list reads lightweight."""

        if force_reload:
            self._project_data_dirty = True
            self._record_data_dirty = True
        if self._project_data_dirty:
            project_refresh_succeeded = False
            if self.project_service is None:
                self._show_project_empty("项目暂不可用", "当前无法读取已保存项目。")
                project_refresh_succeeded = True
            else:
                try:
                    projects = tuple(self.project_service.list_all())
                    recovery_ids = project_recovery_ids(self.project_service)
                    reader = getattr(self.project_service, "list_updated_at_by_project_id", None)
                    timestamps = reader() if callable(reader) else {}
                    projects = tuple(sorted(
                        projects,
                        key=lambda project: (
                            timestamps[project.project_id].timestamp()
                            if isinstance(timestamps.get(project.project_id), datetime)
                            else 0
                        ),
                        reverse=True,
                    ))
                    project_refresh_succeeded = True
                except Exception:
                    _LOGGER.exception("Unable to read saved projects for the home page")
                    projects = None
                    timestamps = {}
                if projects is None:
                    self._show_project_empty("项目暂不可用", "本地项目数据当前无法读取。")
                elif not projects:
                    self._show_project_empty(
                        "暂无已保存项目",
                        "保存后的项目会显示在这里，点击“继续编辑”即可打开。",
                    )
                else:
                    latest = projects[0]
                    self._clear_layout(self.project_layout)
                    updated_at = timestamps.get(latest.project_id)
                    self.project_layout.addWidget(
                        self._build_project_resume_card(
                            latest,
                            updated_at if isinstance(updated_at, datetime) else None,
                            read_only=latest.project_id in recovery_ids,
                        )
                    )
                    self.project_layout.addStretch(1)
            self._project_data_dirty = not project_refresh_succeeded

        if not self._record_data_dirty:
            return
        if self.record_repository is None:
            self._show_record_empty("记录暂不可用", "当前无法读取核算记录。")
            self._record_data_dirty = False
            self._loaded_record_token = None
            return
        try:
            summaries_reader = getattr(self.record_repository, "list_summaries", None)
            if callable(summaries_reader):
                records = tuple(summaries_reader(limit=3))
            else:
                records = tuple(sorted(
                    (_summary_from_record(record) for record in self.record_repository.list_all()),
                    key=lambda record: (record.created_at, record.record_id),
                    reverse=True,
                )[:3])
        except Exception:
            _LOGGER.exception("Unable to read formal record summaries for the home page")
            records = None
        if records is None:
            self._show_record_empty("记录暂不可用", "本地核算记录当前无法读取。")
            return
        self._record_data_dirty = False
        self._loaded_record_token = _record_repository_change_token(self.record_repository)
        if not records:
            self._show_record_empty(
                "暂无核算记录",
                "完成一次正式核算后，记录会显示在这里。",
            )
            return
        self._clear_layout(self.recent_layout)
        self.recent_layout.addWidget(self._build_recent_record_table(records))
