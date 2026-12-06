"""Desktop pages for home, settings, saved records and workbook import."""

from __future__ import annotations

from packages.ui.dialogs import MessageBox as QMessageBox

from collections.abc import Callable, Mapping
from dataclasses import fields, is_dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
import hashlib
import json
import logging
from pathlib import Path
from typing import Any
from uuid import uuid4

from PySide6.QtCore import QEvent, QSignalBlocker, QPointF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,

    QTextEdit,
    QTabWidget,
    QToolButton,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
    QSizePolicy,
)

from packages.application.catalog_queries import CatalogQueryService
from packages.application.canonical_input_codec import encode_canonical_input
from packages.application.factor_library_context import FactorLibraryContext
from packages.application.project_workspaces import (
    AccountingUnitWorkspace,
    ProjectRecordAssociationError,
    ProjectWorkspace,
    ProjectWorkspaceReadOnlyError,
    ProjectWorkspaceRepositoryError,
    ProjectWorkspaceService,
)
from packages.core.models import AccountingPeriod, AccountingRecord, PeriodType, RecordStatus
from packages.core.record_summaries import RecordSummary
from packages.core.repositories import RecordRepository
from packages.application.formal_accounting import (
    FormalCalculation,
    RecordPersistenceError,
    resolve_formal_record_repository,
)
from packages.application.standard_registry import OfflineCapability, StandardRegistry
from packages.excel.ingress import WorkbookFatalError
from .report_export import export_saved_record_report, report_supplementary_dialog
from .export_location import (
    EXPORT_PATH_OCCUPIED_MESSAGE,
    choose_export_path,
    confirm_export_overwrite,
    service_for_parent,
    show_export_success,
    template_export_filename,
)
from .record_presentation import (
    SnapshotState,
    build_record_report_model,
    format_amount,
    status_label,
    snapshot_state,
    standard_label,
)
from .standard_presentation import StandardPresentations
from .branding import BrandLogo
from .project_feedback import (
    ProjectRecoveryNotice, assert_project_writable, project_association_notice,
    project_recovery_ids, workspace_revision_merged,
)

from .design_tokens import (
    COMPACT_HOME_PAGE_SIDE_MARGIN,
    HOME_CANVAS_GRADIENT,
    HOME_CONTENT_MAX_WIDTH,
    HOME_PAGE_SIDE_MARGIN,
    WIDE_PAGE_MARGIN,
)
from .excel_import_components import ExcelImportPreviewPanel
from .icons import load_tinted_icon, VectorIconLabel
from .view_models import AppRoute, NavigationItemViewModel, ShellViewModel


Navigate = Callable[[AppRoute], None]
_LOGGER = logging.getLogger(__name__)


def _summary_from_record(record: AccountingRecord, reporting: object = None) -> RecordSummary:
    reporting = reporting if isinstance(reporting, dict) else {}
    period = record.input_snapshot.period
    return RecordSummary(
        record_id=record.record_id,
        standard_id=record.standard_id,
        standard_version=record.standard_version,
        created_at=record.created_at,
        enterprise_name=record.input_snapshot.enterprise_name,
        boundary_component_ids=record.input_snapshot.boundary_component_ids,
        boundary_description=reporting.get("boundary_description") or "",
        social_credit_code=reporting.get("social_credit_code") or "",
        period_type=period.period_type,
        period_start=period.start,
        period_end=period.end,
        total_amount=record.calculation_result.total_amount,
        total_unit=record.calculation_result.total_unit,
        status=record.status,
    )


def _summary_period_label(summary: RecordSummary) -> str:
    if summary.period_type is PeriodType.ANNUAL:
        return f"{summary.period_start.year}年度"
    if summary.period_type is PeriodType.MONTHLY:
        return f"{summary.period_start.year}年{summary.period_start.month:02d}月"
    return f"自定义期间 {summary.period_start.isoformat()} 至 {summary.period_end.isoformat()}"


def _record_repository_change_token(repository: object | None) -> object | None:
    if repository is None:
        return None
    token = getattr(repository, "change_token", None)
    if callable(token):
        return token()
    if token is not None:
        return token
    return getattr(repository, "revision", None)


class BasePage(QWidget):
    """Page base with the common title/body layout and responsive margin hook."""

    def __init__(self, route: AppRoute, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.route = route
        self.setObjectName(f"page_{route.value}")
        self.body_layout = QVBoxLayout(self)
        self.body_layout.setContentsMargins(
            WIDE_PAGE_MARGIN,
            WIDE_PAGE_MARGIN,
            WIDE_PAGE_MARGIN,
            WIDE_PAGE_MARGIN,
        )
        self.body_layout.setSpacing(22)

    def set_page_margin(self, margin: int) -> None:
        self.body_layout.setContentsMargins(margin, margin, margin, margin)

    def add_header(self, title: str, description: str = "") -> None:
        header = QWidget(self)
        header.setObjectName("pageHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(16)
        heading = QVBoxLayout()
        heading.setContentsMargins(0, 0, 0, 0)
        heading.setSpacing(8)
        title_label = QLabel(title, header)
        title_label.setObjectName("pageTitle")
        title_label.setWordWrap(True)
        heading.addWidget(title_label)
        if description:
            description_label = QLabel(description, header)
            description_label.setObjectName("pageDescription")
            description_label.setWordWrap(True)
            heading.addWidget(description_label)
        header_layout.addLayout(heading, 1)
        self.header_actions = QHBoxLayout()
        self.header_actions.setContentsMargins(0, 0, 0, 0)
        self.header_actions.setSpacing(12)
        header_layout.addLayout(self.header_actions)
        self.body_layout.addWidget(header)



def _card(title: str, parent: QWidget) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame(parent)
    card.setObjectName("card")
    card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(22, 19, 22, 19)
    layout.setSpacing(12)
    title_label = QLabel(title, card)
    title_label.setObjectName("cardTitle")
    layout.addWidget(title_label)
    return card, layout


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
            primary = item.route is AppRoute.NEW_ACCOUNTING and not item.reserved
            label = f"{item.label}（暂未开放）" if item.reserved else item.label
            button = QPushButton(label, workspace)
            button.setObjectName("homeEntryButton")
            button.setProperty("route", item.route.value)
            button.setProperty("primary", primary)
            button.setAccessibleName(label)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.setCursor(
                Qt.CursorShape.ArrowCursor
                if item.reserved
                else Qt.CursorShape.PointingHandCursor
            )
            button.setEnabled(not item.reserved)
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

        description = QLabel(
            f"{len(workspace.units)} 个核算单元" + (" · 待恢复，只读" if read_only else ""),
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
                        "保存后的项目会显示在这里，可从新建核算中继续编辑。",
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


class SettingsPage(BasePage):
    """Product-wide export settings."""

    def __init__(self, view_model: ShellViewModel, parent: QWidget | None = None) -> None:
        from .business_page_style import InfoTip, apply_business_page_style, surface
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
        self.body_layout.addStretch(1)
        apply_business_page_style(self)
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


def _record_total(summary: RecordSummary) -> str:
    from packages.application.enterprise_accounting import INDUSTRIES
    from packages.application.reporting.industry_display import display_amount

    if summary.standard_id in INDUSTRIES and summary.total_amount is not None:
        return f"{display_amount(summary.total_amount)} {summary.total_unit}"
    return format_amount(summary.total_amount, summary.total_unit)


class RecordLibraryPage(BasePage):
    """Snapshot-backed business views over immutable calculation records."""

    PAGE_SIZE = 50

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
        from .business_page_style import ReadableTable, apply_business_page_style, surface
        super().__init__(AppRoute.RECORDS, parent)
        self.catalog_service = catalog_service or CatalogQueryService.empty()
        self.record_repository = record_repository
        self.project_service = project_service
        self._navigate = navigate
        self.standard_registry = standard_registry if standard_registry is not None else StandardRegistry(())
        self.standard_presentations = standard_presentations if standard_presentations is not None else {}
        self._page_index = 0
        self._review_period = None
        self._filtered_records: tuple[RecordSummary, ...] = ()
        self._latest_filtered_records: tuple[RecordSummary, ...] = ()
        self._records: tuple[RecordSummary, ...] = ()
        self._all_summaries: tuple[RecordSummary, ...] = ()
        self._summaries_dirty = True
        self._loaded_record_token: object | None = None
        self._associations_dirty = True
        self._association_cache: dict[str, tuple[str, str]] = {}
        self._unit_keys: dict[str, tuple[str, str]] = {}
        self._record_read_failed = False
        self._detail_record_id: str | None = None
        self._detail_record: AccountingRecord | None = None
        self.add_header("企业核算结果清单")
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
        self.revision_filter = QComboBox(filter_card)
        self.revision_filter.setObjectName("recordRevisionFilter")
        self.revision_filter.setAccessibleName("同期记录版本")
        self.revision_filter.addItem("全部记录", "all")
        self.revision_filter.addItem("仅看同期最新", "latest")
        for combo in (self.year_filter, self.standard_filter, self.revision_filter):
            scope_row.addWidget(combo)
            combo.currentIndexChanged.connect(self._apply_filters)
        self.clear_review_period = QPushButton(filter_card)
        self.clear_review_period.clicked.connect(self._clear_review_period)
        self.clear_review_period.hide()
        scope_row.addWidget(self.clear_review_period)
        scope_row.addStretch(1)
        filter_layout.addLayout(scope_row)
        list_layout.addWidget(filter_card)

        records_card, records_layout = surface("", self.list_view, "recordListSurface")
        self.result_count = QLabel(records_card)
        self.result_count.setObjectName("recordResultCount")
        self.result_count.setTextFormat(Qt.TextFormat.RichText)
        self.result_count.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        self.result_count.linkActivated.connect(self._toggle_warning_filter)
        self._status_before_warnings = "ALL"
        summary_actions = QHBoxLayout()
        self.summary_preview_button = QPushButton("预览当前筛选汇总", records_card)
        self.summary_preview_button.setObjectName("recordSummaryPreviewButton")
        self.summary_preview_button.setProperty("visualRole", "primary")
        self.summary_preview_button.clicked.connect(self._show_summary_preview)
        self.preview_scope_label = QLabel(records_card)
        self.preview_scope_label.setWordWrap(True)
        self.preview_scope_label.setObjectName("recordPreviewScope")
        summary_actions.addWidget(self.summary_preview_button)
        summary_actions.addWidget(self.preview_scope_label, 1)
        records_layout.addLayout(summary_actions)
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
        self.record_list.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.record_list.setShowGrid(False)
        self.record_list.setMinimumHeight(340)
        self.record_list.cellActivated.connect(
            lambda row, _column: self._open_record_row(row)
        )
        self.record_list.cellDoubleClicked.connect(
            lambda row, _column: self._open_record_row(row)
        )
        self.result_count.setWordWrap(True)
        records_layout.addWidget(self.result_count)
        records_layout.addWidget(self.record_list, 1)
        pagination = QHBoxLayout()
        pagination.addStretch(1)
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
        self.previous_enterprise = QPushButton("上一家", self.detail_view)
        self.next_enterprise = QPushButton("下一家", self.detail_view)
        self.previous_enterprise.clicked.connect(lambda: self._move_review(-1))
        self.next_enterprise.clicked.connect(lambda: self._move_review(1))
        self.review_progress = QLabel(self.detail_view)
        self.review_progress.setToolTip("按当前筛选顺序核对同一期间的记录。企业、标准版次、已记录边界或关联核算单元不同，分别核对。同期重复记录取筛选结果中最新一条。")
        detail_header.addWidget(self.previous_enterprise)
        detail_header.addWidget(self.review_progress)
        detail_header.addWidget(self.next_enterprise)
        self.show_period_enterprises = QPushButton("清除搜索，查看同期企业", self.detail_view)
        self.show_period_enterprises.setToolTip("返回清单，清除搜索词并限定当前核算期间。状态、起始年份、标准版次和版本筛选保持原选择。")
        self.show_period_enterprises.clicked.connect(self._show_period_enterprises)
        self.show_period_enterprises.hide()
        detail_header.addWidget(self.show_period_enterprises)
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

        apply_business_page_style(self)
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
                    reporting_reader = getattr(self.record_repository, "get_reporting_snapshot", None)
                    all_summaries = tuple(
                        _summary_from_record(record, reporting_reader(record.record_id) if reporting_reader else None)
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
        related = {}
        for entry in reversed(self._all_summaries):
            key = (self._review_scope(entry), entry.period_type, entry.period_start, entry.period_end)
            peers = related.setdefault(key, {})
            peers[entry.record_id] = len(peers) + 1
        latest_ids = {next(reversed(peers)) for peers in related.values()}
        latest_only = self.revision_filter.currentData() == "latest"
        records = tuple(
            record
            for record in self._all_summaries
            if (not latest_only or record.record_id in latest_ids)
            and (status == "ALL" or record.status.value == status)
            and (year is None or year == record.period_start.year)
            and (self._review_period is None or self._review_period ==
                 (record.period_type, record.period_start, record.period_end))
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
        self._latest_filtered_records = tuple(record for record in records if record.record_id in latest_ids)
        self.summary_preview_button.setEnabled(not self._record_read_failed and bool(records))
        latest_count = len(self._latest_filtered_records)
        scope_text = f"纳入 {latest_count} 条同期最新记录"
        if latest_count != len(records):
            scope_text += f" / 共 {len(records)} 条筛选记录"
        self.preview_scope_label.setText("" if self._record_read_failed else scope_text + " · 按期间、标准和单位分组")
        # A keystroke that leaves the matching rows unchanged needs no Qt rebuild.
        if (filter_signal and isinstance(filter_signal[0], str)
                and not associations_changed and records == self._filtered_records):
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
        self._repeat_labels = {}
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
                total = _record_total(summary)
                local_time = summary.created_at.astimezone()
                created = local_time.strftime("%Y-%m-%d\n%H:%M:%S")
                period = _summary_period_label(summary)
                peer_ids = related.get((self._review_scope(summary), summary.period_type, summary.period_start, summary.period_end), {})
                if len(peer_ids) > 1:
                    revision = f"同期第 {peer_ids[summary.record_id]} 条"
                    period += "\n" + revision
                    self._repeat_labels[summary.record_id] = revision
                values = (
                    f"{company}\n{subline}" if subline else company,
                    period,
                    standard_label(summary.standard_id, summary.standard_version, self.standard_registry),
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
            enterprise_count = len({entry.enterprise_name for entry in records if entry.enterprise_name})
            warning_count = sum(entry.status == RecordStatus.COMPLETED_WITH_WARNINGS for entry in records)
            warnings_only = status == RecordStatus.COMPLETED_WITH_WARNINGS.value
            warning_link = f"{warning_count} 条含提醒" + ("（取消筛选）" if warnings_only else "")
            count_text = (f"按名称计 {enterprise_count} 家企业 · {len(records)} 条记录 · "
                          f'<a href="warnings">{warning_link}</a> · 全库共 {len(self._all_summaries)} 条')
            if not warnings_only:
                self._status_before_warnings = status
            self.result_count.setToolTip("点击含提醒数量，可切换核算状态筛选。")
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
            self.revision_filter.setCurrentIndex(0)
            self._clear_review_period()

    def _toggle_warning_filter(self, link: str) -> None:
        if link == "warnings":
            warnings = RecordStatus.COMPLETED_WITH_WARNINGS.value
            target = self._status_before_warnings if self.status_filter.currentData() == warnings else warnings
            self.status_filter.setCurrentIndex(self.status_filter.findData(target))

    def _show_summary_preview(self) -> None:
        self._apply_filters()
        if self._record_read_failed:
            return
        dialog = QDialog(self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setWindowTitle("企业汇总预览")
        dialog.setObjectName("recordSummaryPreview")
        dialog.resize(900, 520)
        layout = QVBoxLayout(dialog)
        guidance = QLabel("仅列当前筛选下已核算企业的同期最新记录。各核算边界分别披露排放量。", dialog)
        guidance.setWordWrap(True)
        layout.addWidget(guidance)
        tree = QTreeWidget(dialog)
        tree.setObjectName("recordSummaryTree")
        tree.setHeaderLabels(("核算期间 / 企业", "标准版次 / 核算边界", "记录数 / 排放量", "提醒"))
        tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tree.setAlternatingRowColors(True)
        tree.header().setStretchLastSection(False)
        tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for column in (0, 2, 3):
            tree.header().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        groups = {}
        for row in self._latest_filtered_records:
            key = (row.period_type, row.period_start, row.period_end,
                   row.standard_id, row.standard_version, row.total_unit)
            groups.setdefault(key, []).append(row)
        for entries in groups.values():
            first = entries[0]
            companies = {entry.enterprise_name for entry in entries if entry.enterprise_name}
            warnings = sum(entry.status == RecordStatus.COMPLETED_WITH_WARNINGS for entry in entries)
            group = QTreeWidgetItem(tree, (
                _summary_period_label(first),
                standard_label(first.standard_id, first.standard_version, self.standard_registry),
                f"{len(companies)} 家企业 · {len(entries)} 条记录（{first.total_unit.replace('CO2', 'CO₂')}）",
                f"{warnings} 条含提醒",
            ))
            for entry in entries:
                unit_names = self._association_cache.get(entry.record_id, ())
                boundary = " / ".join(dict.fromkeys(x for x in (*unit_names, entry.boundary_description) if x))
                child = QTreeWidgetItem(group, (
                    entry.enterprise_name or "未填写企业名称", boundary or "未填写边界说明",
                    _record_total(entry), status_label(entry.status),
                ))
                child.setData(0, Qt.ItemDataRole.UserRole, entry.record_id)
                child.setToolTip(1, child.text(1))
                child.setToolTip(2, f"{entry.total_amount} {entry.total_unit}")
            group.setExpanded(True)
        if not groups:
            guidance.setText("当前筛选下没有可汇总的同期最新记录。范围仅限已核算企业。")
        layout.addWidget(tree)
        actions = QHBoxLayout()
        actions.addStretch(1)
        open_detail = QPushButton("查看所选企业记录", dialog)
        open_detail.setEnabled(False)
        close = QPushButton("关闭", dialog)
        actions.addWidget(open_detail)
        actions.addWidget(close)
        layout.addLayout(actions)

        def open_selected():
            item = tree.currentItem()
            record_id = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None
            if record_id:
                dialog.accept()
                self.open_record(record_id)

        tree.currentItemChanged.connect(lambda item, _: open_detail.setEnabled(
            item is not None and bool(item.data(0, Qt.ItemDataRole.UserRole))))
        tree.itemActivated.connect(lambda *_: open_selected())
        open_detail.clicked.connect(open_selected)
        close.clicked.connect(dialog.reject)
        dialog.open()

    def _workspace_associations(self) -> dict[str, tuple[str, str]]:
        if not self._associations_dirty:
            return self._association_cache
        associations: dict[str, tuple[str, str]] = {}
        self._unit_keys.clear()
        if self.project_service is None:
            self._association_cache = associations
            self._associations_dirty = False
            return self._association_cache
        try:
            for workspace in self.project_service.list_all():
                for unit in workspace.units:
                    for record_id in unit.record_ids:
                        associations.setdefault(record_id, (workspace.name, unit.name))
                        self._unit_keys.setdefault(record_id, (getattr(workspace, "project_id", workspace.name),
                                                               getattr(unit, "unit_id", unit.name)))
        except Exception:
            self._association_cache = {}
            return self._association_cache
        self._association_cache = associations
        self._associations_dirty = False
        return self._association_cache

    def _review_scope(self, item: RecordSummary) -> tuple:
        return (item.enterprise_name or item.record_id, item.social_credit_code,
                item.standard_id, item.standard_version, tuple(sorted(item.boundary_component_ids)),
                item.boundary_description, self._unit_keys.get(item.record_id))

    def _update_review_navigation(self, current: RecordSummary) -> None:
        period = current.period_type, current.period_start, current.period_end
        first_by_scope = {}
        for item in self._filtered_records:
            if (item.period_type, item.period_start, item.period_end) == period:
                first_by_scope.setdefault(self._review_scope(item), item.record_id)
        self._review_ids = tuple(first_by_scope.values())
        self._review_index = tuple(first_by_scope).index(self._review_scope(current))
        self.review_progress.setText(f"同期核对 {self._review_index + 1} / {len(self._review_ids)}")
        single = len(self._review_ids) == 1
        has_search = bool(self.search_input.text().strip())
        if single:
            self.review_progress.setText("当前筛选仅此一家")
        self.show_period_enterprises.setVisible(single and has_search)
        self.previous_enterprise.setVisible(not (single and has_search))
        self.next_enterprise.setVisible(not (single and has_search))
        self.back_to_records_button.setText("返回筛选清单" if (
            has_search or self._review_period or self.status_filter.currentIndex() > 0
            or self.year_filter.currentIndex() > 0 or self.standard_filter.currentIndex() > 0
            or self.revision_filter.currentIndex() > 0
        ) else "返回记录列表")
        self.previous_enterprise.setEnabled(self._review_index > 0)
        self.next_enterprise.setEnabled(self._review_index + 1 < len(self._review_ids))

    def _show_period_enterprises(self) -> None:
        summary = next((item for item in self._records if item.record_id == self._detail_record_id), None)
        if summary is None:
            return
        self._review_period = (summary.period_type, summary.period_start, summary.period_end)
        self.clear_review_period.setText(f"{_summary_period_label(summary)} ×")
        self.clear_review_period.setAccessibleName("清除同期核算期间筛选")
        self.clear_review_period.setToolTip("清除同期限制，查看其他核算期间")
        self.clear_review_period.show()
        self._back_to_list()
        with QSignalBlocker(self.search_input):
            self.search_input.clear()
        self._apply_filters(select_record_id=summary.record_id)

    def _clear_review_period(self) -> None:
        self._review_period = None
        self.clear_review_period.hide()
        self._apply_filters()

    def _move_review(self, offset: int) -> None:
        target = self._review_index + offset
        if not 0 <= target < len(self._review_ids):
            return
        record_id = self._review_ids[target]
        tab = self.detail_tabs.currentIndex()
        if self._row_for_record(record_id) < 0:
            self._apply_filters(select_record_id=record_id)
        row = self._row_for_record(record_id)
        if row < 0:
            self._back_to_list()
            return
        self._open_record_row(row)
        self.detail_tabs.setCurrentIndex(tab)
        button = self.next_enterprise if offset > 0 else self.previous_enterprise
        if button.isEnabled():
            button.setFocus()

    def open_record(self, record_id: str) -> bool:
        if not any(item.record_id == record_id for item in self._filtered_records):
            self._review_period = None
            self.clear_review_period.hide()
            with QSignalBlocker(self.search_input):
                self.search_input.clear()
            for combo in (self.status_filter, self.year_filter, self.standard_filter, self.revision_filter):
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
            self.page_title.setText("企业核算结果清单")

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
        self.review_progress.clear()
        self.show_period_enterprises.hide()
        self.previous_enterprise.setEnabled(False)
        self.next_enterprise.setEnabled(False)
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
        self.record_total_value.setText(_record_total(summary))
        local_time = summary.created_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
        detail = self.catalog_service.get_standard_detail(summary.standard_id)
        edition = detail.standard.standard_number if detail else standard_label(summary.standard_id, summary.standard_version, self.standard_registry)
        revision = self._repeat_labels.get(summary.record_id)
        period = _summary_period_label(summary)
        if revision:
            period += " · " + revision
        unit_names = self._association_cache.get(summary.record_id, ())
        boundary = " / ".join(dict.fromkeys(value for value in (*unit_names, summary.boundary_description) if value))
        if boundary:
            period += f" · {boundary}"
        self.record_identity.setText(f"{period} · {status_label(summary.status)}\n{edition}　·　{local_time}")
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
            schema_available = False
        states = {
            key: snapshot_state(values[key], schema_available, read_error=errors[key])
            for key in ("raw", "trace", "provenance", "reporting", "qualification")
        }
        if not schema_available and not errors["raw"]:
            states["raw"] = SnapshotState.LEGACY
        qualification_state = states["qualification"]
        caption = getattr(presentation, "qualification_caption", None)
        if caption:
            self.record_identity.setText(self.record_identity.text() + "\n" + caption(values["qualification"], qualification_state))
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
            make_summary = getattr(presentation, "source_summary", None)
            summary_widget = make_summary(record, self.summary_view.content) if make_summary else None
            make_actions = getattr(presentation, "parameter_notice_actions", None)
            notice_actions = make_actions(model, record, self) if make_actions else {}
            if make_actions and model.notice_parameter_positions:
                count = len(model.notice_parameter_positions)
                self.record_identity.setText(self.record_identity.text() + f"　参数来源待核对：{count} 项")
            self.summary_view.set_sections(summary_sections, notices=model.notices, source_tooltip=source_tooltip,
                                           summary_widget=summary_widget, notice_actions=notice_actions)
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
        self._update_review_navigation(summary)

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

class ExcelImportPage(BasePage):
    """Workbook import, saved canonical projects, formal calculation and record access."""

    record_created = Signal(str)
    record_requested = Signal(str)
    factor_library_requested = Signal(object, object)

    def __init__(
        self,
        parent: QWidget | None = None,
        catalog_service: CatalogQueryService | None = None,
        calculation_use_case: FormalCalculation | None = None,
        project_service: ProjectWorkspaceService | None = None,
        record_repository: RecordRepository | None = None,
        standard_runtime=None,
        standard_id: str | None = None,
        standard_version: str | None = None,
        excel_presentation_factory: Callable | None = None,
    ) -> None:
        super().__init__(AppRoute.EXCEL_IMPORT, parent)
        self.calculation_use_case = calculation_use_case
        self.project_service = project_service
        self.record_repository = resolve_formal_record_repository(calculation_use_case, record_repository)
        self.catalog_service = catalog_service or CatalogQueryService.empty()
        if standard_runtime is None:
            raise ValueError("表格导入页面需要已装配的核算标准。")
        self.standard_runtime = standard_runtime
        self.standard_id = standard_id or self.standard_runtime.registry.default_standard_id
        self.implementation = self.standard_runtime.registry.require(self.standard_id, standard_version)
        self.standard_version = self.implementation.version
        _calculator, self.calculation_use_case, self.preview_use_case = self.standard_runtime.services(self.standard_id, self.standard_version)
        self.excel_adapter = self.standard_runtime.excel(self.standard_id, self.standard_version)
        self._last_preview = None
        self._last_workbook_path: Path | None = None
        self._chosen_workbook_path: Path | None = None
        self._preview_units: tuple[object, ...] = ()
        self._preview_workbook_warnings: tuple[object, ...] = ()
        self._workspace: ProjectWorkspace | None = None
        self._selected_unit_id: str | None = None
        self.excel_presentation = excel_presentation_factory(self.excel_adapter) if excel_presentation_factory else None
        self._preview_context_key: tuple[object, ...] | None = None

        self.add_header("表格导入")
        self.project_factor_library = QPushButton("查看参数与因子", self)
        self.project_factor_library.setObjectName("importFactorLibrary")
        self.project_factor_library.clicked.connect(self._open_factor_library)
        self.header_actions.addWidget(self.project_factor_library)

        self._build_import_workspace()

        self._refresh_saved_projects()
        self._update_controls()
        if self.calculation_use_case is None:
            self.status_label.setText("正式核算尚未配置；当前可以预览工作簿并保存项目。")
        elif self.project_service is None:
            self.status_label.setText("项目存储尚未配置；正式计算按钮保持禁用。")

    def _open_factor_library(self) -> None:
        unit = self._selected_unit()
        value = unit.canonical_input if unit is not None else None
        if value is None and self._preview_units:
            row = self.preview_panel.units.currentRow()
            if 0 <= row < len(self._preview_units):
                value = self._preview_units[row].input_value
        conditions = {}
        if value is not None:
            period = value.period
            factor_conditions = getattr(self.excel_presentation, "saved_factor_conditions", None)
            if callable(factor_conditions):
                conditions = factor_conditions(value)
        else:
            try:
                period = self._period_for_import()
            except ValueError:
                period = None
            factor_conditions = getattr(self.excel_presentation, "factor_conditions", None)
            if callable(factor_conditions):
                conditions = factor_conditions()
        year = period.start.year if period is not None and period.start.year == period.end.year else None
        context = FactorLibraryContext(
            self.standard_id, self.standard_version, year, conditions=conditions,
            period_start=period.start if period is not None else None,
            period_end=period.end if period is not None else None,
        )
        self.factor_library_requested.emit(context, self.project_factor_library)

    @property
    def import_boundary_confirmed(self):
        return self.excel_presentation.boundary

    @property
    def import_region(self):
        return self.excel_presentation.region

    def _download_template(self) -> None:
        try:
            template_service = self.excel_adapter.templates
            template = template_service.get(self.standard_id)
        except Exception:
            _LOGGER.exception("Unable to read workbook template")
            QMessageBox.warning(self, "模板不可用", "无法读取此标准的 Excel 模板。请检查应用安装后重试。")
            return
        filename = template_export_filename(
            template.standard_id,
            template.template_version,
            template_kind=getattr(self.excel_presentation, "template_kind", "输入模板"),
        )
        location_service = service_for_parent(self)
        target, _ = choose_export_path(
            self,
            getattr(self.excel_adapter, "template_dialog_title", "保存 Excel 模板"),
            filename,
            "Excel 工作簿 (*.xlsx)",
            location_service=location_service,
        )
        if not target:
            return
        path = Path(target)
        if path.suffix.lower() != ".xlsx":
            path = path.with_suffix(".xlsx")
        overwrite = confirm_export_overwrite(self, path, "Excel 模板")
        if overwrite is None:
            return
        try:
            template_service.copy_to(path, standard_id=self.standard_id, overwrite=overwrite)
        except FileExistsError:
            QMessageBox.critical(self, "模板未保存", f"{EXPORT_PATH_OCCUPIED_MESSAGE}\n{path}")
            return
        except Exception:
            _LOGGER.exception("Unable to copy workbook template")
            QMessageBox.critical(
                self,
                "模板未保存",
                f"无法保存 Excel 模板。\n目标位置：\n{path}\n请检查文件夹和权限后重试。",
            )
            return
        show_export_success(
            self,
            "模板已保存",
            f"{self.implementation.title} Excel 模板（模板版本 {template.template_version}）已保存到：\n{path}",
            path,
        )

    def _choose_workbook(self) -> None:
        target, _ = QFileDialog.getOpenFileName(
            self, "选择 Excel 工作簿", "", "Excel 工作簿 (*.xlsx)"
        )
        if target:
            self._select_workbook(Path(target))

    def _select_workbook(self, path: Path) -> None:
        self._detach_active_project_for_import()
        self._chosen_workbook_path = path
        self.selected_file_label.setText(path.name)
        self.selected_file_label.setToolTip(str(path))
        self.project_name.setText(path.stem)
        self.preview_panel.set_empty(
            self.excel_presentation.preview_prompt if self.excel_presentation is not None
            else "填写核算信息后检查并预览。"
        )
        self.status_label.clear()
        self._update_controls()

    def _run_selected_workbook_preview(self) -> None:
        if self._chosen_workbook_path is None:
            self.status_label.setText("请先选择 Excel 工作簿。")
            self.preview_panel.set_summary("尚未选择工作簿。", state="warning")
            return
        if self.excel_presentation is not None and self.excel_presentation.choices_ready():
            self._repreview_with_choices()
        else:
            self._preview_workbook(self._chosen_workbook_path)

    def _period_for_import(self) -> AccountingPeriod:
        period_value = self.import_period_type.currentData()
        try:
            period_type = PeriodType(period_value)
        except (TypeError, ValueError) as exc:
            raise ValueError("请选择核算期间类型。") from exc
        try:
            start = date.fromisoformat(self.import_period_start.text().strip())
            end = date.fromisoformat(self.import_period_end.text().strip())
        except ValueError as exc:
            raise ValueError("请按 YYYY-MM-DD 填写开始日期和结束日期。") from exc
        try:
            return AccountingPeriod(period_type=period_type, start=start, end=end)
        except ValueError as exc:
            period_labels = {
                PeriodType.ANNUAL: "年度期间应覆盖同一自然年的 1 月 1 日至 12 月 31 日。",
                PeriodType.MONTHLY: "月度期间应覆盖同一自然月的首日至末日。",
                PeriodType.CUSTOM: "自定义期间的结束日期不能早于开始日期。",
            }
            raise ValueError(period_labels.get(period_type, "核算期间无效。")) from exc

    def _build_import_context(self):
        extras = self.excel_presentation.context_values() if self.excel_presentation is not None else {}
        return self.excel_adapter.context(
            period=self._period_for_import(),
            enterprise_name=self.import_enterprise_name.text().strip() or None,
            **extras,
        )

    def _clear_import_choices(self, *, reset=False):
        if self.excel_presentation is not None:
            self.excel_presentation.clear_choices(reset=reset)

    def _repreview_with_choices(self):
        if self._last_workbook_path is not None:
            self.excel_presentation.apply_choices()
            self._preview_workbook(self._last_workbook_path, preserve_overrides=True)

    def _invalidate_import_choice(self, message):
        if self._last_preview is not None:
            self._last_preview = None
            self._preview_context_key = None
            self.preview_panel.set_summary(message, state="warning")
            self.status_label.setText(message)
            self._update_controls()

    def _import_context_key(self) -> tuple[object, ...] | None:
        try:
            period = self._period_for_import()
        except ValueError:
            return None
        extras = self.excel_presentation.context_key() if self.excel_presentation is not None else ()
        return (
            period.period_type.value,
            period.start.isoformat(),
            period.end.isoformat(),
            self.import_enterprise_name.text().strip() or None,
            extras,
        )

    def _import_context_changed(self, *_args) -> None:
        if self._last_preview is None or self._preview_context_key is None:
            return
        if self._import_context_key() == self._preview_context_key:
            return
        self._last_preview = None
        self._preview_context_key = None
        self._preview_units = ()
        self._preview_workbook_warnings = ()
        self.preview_panel.set_summary("导入信息已变化，需要重新检查工作簿。", state="warning")
        self.preview_panel.set_units(())
        self.preview_panel.set_details(
            "导入所需的核算信息已修改，请重新检查并预览。"
        )
        self.status_label.setText("导入信息已修改；请重新检查并预览后再保存项目。")
        self._update_controls()

    def _detach_active_project_for_import(self) -> None:
        self._workspace = None
        self._selected_unit_id = None
        self._last_preview = None
        self._last_workbook_path = None
        self._chosen_workbook_path = None
        self._preview_context_key = None
        self._preview_units = ()
        self._preview_workbook_warnings = ()
        self.project_name.setReadOnly(False)
        blocker = QSignalBlocker(self.unit_selector)
        self.unit_selector.clear()
        del blocker
        self.unit_record_selector.clear()
        self._clear_import_choices()
        self.preview_panel.set_units(())
        self._update_controls()

    def _preview_workbook(self, path: Path, *, preserve_overrides: bool = False) -> None:
        same_source = path == self._last_workbook_path
        if not preserve_overrides or not same_source:
            self._clear_import_choices(reset=True)
        self._detach_active_project_for_import()
        self._chosen_workbook_path = path
        self.selected_file_label.setText(path.name)
        self.selected_file_label.setToolTip(str(path))
        self.project_name.setText(path.stem)
        try:
            self._period_for_import()
        except ValueError as error:
            message = str(error)  # Validation messages from the period controls.
            self._show_preview_failure(path, message)
            return
        try:
            context = self._build_import_context()
        except ValueError as error:
            self._show_preview_failure(path, str(error))
            return
        try:
            preview = self.excel_adapter.import_preview(path, context=context)
            preview_context_key = self._import_context_key()
        except WorkbookFatalError as error:
            self._show_preview_failure(path, f"无法预览：{self._friendly_import_message(str(error))}")
            return
        except Exception:
            _LOGGER.exception("Unable to preview selected workbook")
            self._show_preview_failure(path, "无法读取工作簿。请确认文件可打开并使用所选标准的模板。")
            return

        self._last_preview = preview
        self._last_workbook_path = path
        self._chosen_workbook_path = path
        self._preview_context_key = preview_context_key
        self.selected_file_label.setText(path.name)
        self.selected_file_label.setToolTip(str(path))
        if self.excel_presentation is not None:
            self.excel_presentation.show_choices(preview)
        self._workspace = None
        self._selected_unit_id = None
        self.project_name.setReadOnly(False)
        self.project_name.setText(path.stem)
        blocker = QSignalBlocker(self.unit_selector)
        self.unit_selector.clear()
        del blocker
        self.unit_record_selector.clear()
        self._render_import_preview(preview)
        valid_count = sum(1 for unit in preview.units if unit.can_calculate)
        self.status_label.setText(
            "" if valid_count else "请修正工作簿后重新预览。"
        )
        self._update_controls()

    def _show_preview_failure(self, path: Path, message: str) -> None:
        self._last_preview = None
        self._preview_context_key = None
        self._last_workbook_path = None
        self._chosen_workbook_path = path
        self._preview_units = ()
        self._preview_workbook_warnings = ()
        self.preview_panel.set_summary("工作簿检查未完成。", state="error")
        self.preview_panel.set_units(())
        self.preview_panel.set_details(message)
        self.status_label.setText(message)
        self._update_controls()

    @staticmethod
    def _friendly_import_message(message: str) -> str:
        import re

        return re.sub(r"(?:CAR|GEN)-(?:FLD|VAL|PAR|FML|SRC|RULE)-[A-Z0-9_.-]+", "对应数据项", message)

    def _render_import_preview(self, preview) -> None:
        self._preview_units = tuple(preview.units)
        unit_warnings = tuple(message for unit in preview.units for message in unit.warnings)
        self._preview_workbook_warnings = tuple(
            message for message in preview.warnings if message not in unit_warnings
        )
        valid_count = sum(
            1 for unit in preview.units if unit.can_calculate and unit.input_value is not None
        )
        invalid_count = len(preview.units) - valid_count
        reminder_count = len(unit_warnings) + len(self._preview_workbook_warnings)
        self.preview_panel.set_summary(
            f"检查完成：{len(preview.units)} 个核算单元，{valid_count} 个可保存"
            f" · {invalid_count} 个需修正 · {reminder_count} 条提醒。",
            state="error" if invalid_count and not valid_count else (
                "warning" if invalid_count or reminder_count else "success"
            ),
        )
        type_names = {"WHOLE_SITE": "全厂", "PROCESS": "工序", "OTHER": "其他"}
        rows = []
        for unit in self._preview_units:
            unit_type = type_names.get(unit.unit_type.value, "核算单元")
            valid = unit.can_calculate and unit.input_value is not None
            total = (
                format_amount(unit.result.total_amount, unit.result.total_unit)
                if valid and unit.result is not None
                else "—"
            )
            rows.append((f"{unit.name}（{unit_type}）", "可保存" if valid else "需修正", total))
        self.preview_panel.set_units(rows, selectable=True)
        self._preview_unit_selection_changed(self.preview_panel.units.currentRow(), 0, -1, -1)

    def _preview_unit_selection_changed(self, current_row: int, *_args) -> None:
        if not self._preview_units:
            return
        row = current_row if 0 <= current_row < len(self._preview_units) else 0
        unit = self._preview_units[row]
        type_names = {"WHOLE_SITE": "全厂", "PROCESS": "工序", "OTHER": "其他"}
        lines = [
            f"核算单元：{unit.name}（{type_names.get(unit.unit_type.value, '核算单元')}）",
            f"模板版本：{self._last_preview.provenance.template_version if self._last_preview else '未识别'}",
        ]
        valid = unit.can_calculate and unit.input_value is not None
        if valid and unit.result is not None:
            lines.append(
                "状态：有效，可保存为项目。预览排放总量："
                f"{format_amount(unit.result.total_amount, unit.result.total_unit)}"
            )
            factor_lines = getattr(self.excel_presentation, "preview_factor_lines", None)
            if callable(factor_lines):
                lines.extend(factor_lines(unit.calculation))
        else:
            lines.append("状态：需要修正；该单元不会保存到项目。")
        diagnostics = [
            (severity, item, self._friendly_import_message(item.message))
            for severity, messages in (
                ("需修正", unit.errors),
                ("单元提醒", unit.warnings),
                ("工作簿提醒", self._preview_workbook_warnings),
            )
            for item in messages
        ]
        self.preview_panel.set_unit_details(lines, diagnostics)

    @staticmethod
    def _plain_json_value(value):
        if isinstance(value, Enum):
            return ExcelImportPage._plain_json_value(value.value)
        if value is None or isinstance(value, (bool, int, str)):
            return value
        if isinstance(value, float):
            return str(value)
        if isinstance(value, Decimal):
            return str(value)
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        if is_dataclass(value):
            result = {"type": type(value).__name__}
            result.update({field.name: ExcelImportPage._plain_json_value(getattr(value, field.name)) for field in fields(value)})
            return result
        if isinstance(value, Mapping):
            return {str(key): ExcelImportPage._plain_json_value(item) for key, item in value.items()}
        if isinstance(value, (tuple, list)):
            return [ExcelImportPage._plain_json_value(item) for item in value]
        return str(value)

    @staticmethod
    def _collect_source_evidence(value, path: str = "input") -> list[dict[str, object]]:
        evidence_fields = {
            "source_reference", "source_type", "source_kind", "source_ids", "evidence_ref_ids",
            "source_location", "monitoring_location", "applies_to", "source_level", "source_version",
            "source_id", "factor_id", "reason", "note",
        }
        found: list[dict[str, object]] = []
        if is_dataclass(value):
            value_fields = fields(value)
            names = {item.name for item in value_fields}
            if names & evidence_fields:
                found.append({
                    "path": path,
                    "type": type(value).__name__,
                    "values": ExcelImportPage._plain_json_value(value),
                })
            for item in value_fields:
                found.extend(ExcelImportPage._collect_source_evidence(getattr(value, item.name), f"{path}.{item.name}"))
        elif isinstance(value, Mapping):
            for key, item in value.items():
                found.extend(ExcelImportPage._collect_source_evidence(item, f"{path}.{key}"))
        elif isinstance(value, (tuple, list)):
            for index, item in enumerate(value):
                found.extend(ExcelImportPage._collect_source_evidence(item, f"{path}[{index}]"))
        return found

    def _numeric_cell_evidence_for_unit(self, preview, unit) -> list[dict[str, object]]:
        return [
            {
                "sheet": item.sheet,
                "cell": item.cell,
                "raw_cell_type": item.raw_cell_type,
                "workbook_value_repr": item.workbook_value_repr,
                "raw_numeric_lexical": item.serialized_numeric_text,
                "normalized_decimal_lexical": str(item.normalized_decimal),
                "accounting_unit_id": item.accounting_unit_id,
            }
            for item in preview.numeric_evidence
            if item.accounting_unit_id in (None, unit.unit_id)
        ]

    def _build_ingress_provenance(self, preview, unit) -> dict[str, object]:
        source_path = self._last_workbook_path
        return {
            "source": self.excel_presentation.ingress_source if self.excel_presentation is not None else "EXCEL",
            "workbook": {
                "sha256": preview.provenance.workbook_sha256,
                "file_name": source_path.name if source_path is not None else None,
                "template_id": preview.provenance.template_id,
                "template_version": preview.provenance.template_version,
                "standard_id": preview.provenance.standard_id,
                "standard_version": preview.provenance.standard_version,
                "ingress_policy_id": preview.provenance.ingress_policy_id,
                "imported_at": preview.provenance.imported_at.isoformat(),
                **({"template_master_sha256": preview.provenance.template_master_sha256}
                   if getattr(preview.provenance,"template_master_sha256",None) is not None else {}),
                **(
                    {"canonical_path": preview.provenance.canonical_path}
                    if getattr(preview.provenance, "canonical_path", None) is not None
                    else {}
                ),
            },
            "accounting_unit": {
                "importer_unit_id": unit.unit_id,
                "name": unit.name,
                "unit_type": unit.unit_type.value,
            },
            "numeric_cell_evidence": self._numeric_cell_evidence_for_unit(preview, unit),
            "canonical_source_evidence": self._collect_source_evidence(unit.input_value),
            "unit_warnings": [self._plain_json_value(message) for message in unit.warnings],
            "workbook_warnings": [self._plain_json_value(message) for message in preview.warnings],
        }

    def _save_preview_as_project(self) -> None:
        if self.project_service is None:
            self.status_label.setText("项目存储尚未配置，无法保存项目。")
            return
        preview = self._last_preview
        if preview is None:
            self.status_label.setText("请先选择并预览工作簿。")
            return
        if self._preview_context_key is None or self._import_context_key() != self._preview_context_key:
            self._import_context_changed()
            self.status_label.setText("导入信息已修改；请重新预览后再保存项目。")
            return
        valid_units = [unit for unit in preview.units if unit.can_calculate and unit.input_value is not None]
        if not valid_units:
            self.status_label.setText("没有有效核算单元；项目未保存，也未生成正式记录。")
            return
        name = self.project_name.text().strip()
        if not name:
            name = self._last_workbook_path.stem if self._last_workbook_path is not None else "Excel 导入项目"
        try:
            units = tuple(
                AccountingUnitWorkspace(
                    unit_id=f"unit.{uuid4().hex}",
                    name=unit.name,
                    unit_type=unit.unit_type,
                    position=index,
                    form_state={},
                    canonical_input=unit.input_value,
                    ingress_provenance=self._build_ingress_provenance(preview, unit),
                    input_fingerprint=hashlib.sha256(
                        self._encode_input(unit.input_value).encode("utf-8")
                    ).hexdigest(),
                )
                for index, unit in enumerate(valid_units)
            )
            workspace = ProjectWorkspace(
                project_id=f"project.{uuid4().hex}",
                name=name,
                active_unit_id=units[0].unit_id,
                units=units,
                standard_id=self.standard_id,
                standard_version=self.standard_version,
            )
            workspace = self.project_service.save(workspace) or workspace
        except Exception:
            _LOGGER.exception("Unable to save workbook project")
            self.status_label.setText("项目保存失败；请检查项目数据位置是否可写后重试。")
            QMessageBox.warning(self, "项目保存失败", self.status_label.text())
            return
        self._last_preview = None
        self._preview_context_key = None
        self._workspace = workspace
        self._refresh_saved_projects(workspace.project_id)
        self.open_project(workspace.project_id)
        invalid_count = len(preview.units) - len(valid_units)
        self.status_label.setText(
            f"项目“{name}”已保存，包含 {len(valid_units)} 个有效单元；"
            f"{invalid_count} 个无效单元未保存。尚未生成正式核算记录。"
        )

    def _supports_project_units(self, canonical_units) -> bool:
        accepts_input = self.implementation.accepts_input
        return bool(canonical_units) and accepts_input is not None and all(
            accepts_input(unit.canonical_input) for unit in canonical_units
        )

    def invalidate_project_data(self) -> None:
        self._projects_dirty = True

    def refresh_if_dirty(self) -> None:
        if self._projects_dirty:
            self._refresh_saved_projects()
            self._update_controls()

    def _refresh_saved_projects(self, selected_project_id: str | None = None) -> None:
        blocker = QSignalBlocker(self.saved_projects)
        previous = selected_project_id or self.saved_projects.currentData()
        self.saved_projects.clear()
        self._projects_dirty = False
        workspaces = ()
        recovery_ids = set()
        placeholder = "项目存储不可用"
        if self.project_service is not None:
            try:
                workspaces = self.project_service.list_all()
                recovery_ids = project_recovery_ids(self.project_service)
                placeholder = "暂无已保存项目"
            except Exception:
                _LOGGER.exception("Unable to list workbook projects")
                self._projects_dirty = True
                placeholder = "无法读取项目"
                self.status_label.setText("无法读取已保存项目。请检查本地项目数据后重试。")
        self.saved_projects.setPlaceholderText(placeholder)
        self.empty_saved_projects.setText(placeholder)
        for workspace in workspaces:
            if self._workspace_matches(workspace) and self._supports_project_units(
                [unit for unit in workspace.units if unit.canonical_input is not None]
            ):
                suffix = "（待恢复，只读）" if workspace.project_id in recovery_ids else ""
                self.saved_projects.addItem(workspace.name + suffix, workspace.project_id)
        index = self.saved_projects.findData(previous)
        has_projects = self.saved_projects.count() > 0
        self.empty_saved_projects.setVisible(not has_projects)
        self.saved_projects.setVisible(has_projects)
        self.saved_projects_caption.setVisible(has_projects)
        self.open_project_button.setVisible(has_projects)
        if self.saved_projects.count():
            self.saved_projects.setCurrentIndex(max(index, 0))
        del blocker
        self.open_project_button.setEnabled(self.project_service is not None and self.saved_projects.count() > 0)

    def _open_selected_project(self) -> None:
        project_id = self.saved_projects.currentData()
        if project_id:
            self.open_project(str(project_id))

    def open_project(self, project_id: str) -> bool:
        if self.project_service is None:
            self.status_label.setText("项目存储尚未配置，无法打开项目。")
            return False
        try:
            workspace = self.project_service.get(project_id)
        except Exception:
            _LOGGER.exception("Unable to open workbook project")
            self.status_label.setText("无法打开所选项目。请检查本地项目数据后重试。")
            QMessageBox.warning(self, "项目打开失败", self.status_label.text())
            return False
        if workspace is None:
            self.status_label.setText("未找到所选项目；请刷新项目列表后重试。")
            return False
        if not self._workspace_matches(workspace):
            self.status_label.setText("所选项目使用另一核算标准或版本，请从首页打开。")
            return False
        return self._load_saved_workspace(workspace)

    def _load_saved_workspace(self, workspace: ProjectWorkspace) -> bool:
        canonical_units = [unit for unit in workspace.units if unit.canonical_input is not None]
        if not canonical_units:
            self.status_label.setText("所选项目没有可打开的 Excel 核算单元。")
            return False
        if not self._supports_project_units(canonical_units):
            self.status_label.setText("项目中的核算单元与当前标准不一致，请核对所选标准。")
            return False

        self._workspace = workspace
        self._last_preview = None
        self._last_workbook_path = None
        self._chosen_workbook_path = None
        self._preview_context_key = None
        self._preview_units = ()
        self._preview_workbook_warnings = ()
        self.selected_file_label.setText("使用已保存的核算数据")
        self.selected_file_label.setToolTip("")
        self._clear_import_choices()
        self.project_name.setText(workspace.name)
        self.project_name.setReadOnly(True)
        self._selected_unit_id = workspace.active_unit_id if any(unit.unit_id == workspace.active_unit_id for unit in canonical_units) else canonical_units[0].unit_id
        blocker = QSignalBlocker(self.unit_selector)
        self.unit_selector.clear()
        for index, unit in enumerate(canonical_units, 1):
            self.unit_selector.addItem(f"{unit.name}（核算单元 {index}）", unit.unit_id)
        selected_index = self.unit_selector.findData(self._selected_unit_id)
        if selected_index >= 0:
            self.unit_selector.setCurrentIndex(selected_index)
        del blocker
        self._update_controls()
        self._selected_unit_changed()
        self.status_label.clear()
        return True

    def _workspace_matches(self, workspace: ProjectWorkspace) -> bool:
        return (workspace.standard_id, workspace.standard_version) == (self.standard_id, self.standard_version)

    def _encode_input(self, value):
        return encode_canonical_input(
            value, standard_registry=self.standard_runtime.registry,
            expected_standard=(self.standard_id, self.standard_version),
        )

    def _selected_unit(self):
        if self._workspace is None:
            return None
        unit_id = self.unit_selector.currentData()
        if not unit_id:
            return None
        return next((unit for unit in self._workspace.units if unit.unit_id == unit_id), None)

    def _selected_unit_changed(self, *_args, preferred_record_id: str | None = None) -> None:
        unit = self._selected_unit()
        previous = self.unit_record_selector.currentData()
        previous_unit = getattr(self, "_record_selection_unit_id", None)
        blocker = QSignalBlocker(self.unit_record_selector)
        self.unit_record_selector.clear()
        if unit is not None:
            for index, record_id in enumerate(unit.record_ids, 1):
                self.unit_record_selector.addItem(f"第 {index} 次正式核算", record_id)
            target = preferred_record_id
            if target is None and previous_unit == unit.unit_id and previous in unit.record_ids:
                target = previous
            if target not in unit.record_ids:
                target = unit.record_ids[-1] if unit.record_ids else None
            selected_index = self.unit_record_selector.findData(target)
            if selected_index >= 0:
                self.unit_record_selector.setCurrentIndex(selected_index)
        self._record_selection_unit_id = unit.unit_id if unit is not None else None
        del blocker
        self._update_controls()
        if unit is None or unit.canonical_input is None:
            self.preview_panel.set_summary("请先打开包含核算单元的已保存项目。")
            self.preview_panel.set_units((), selectable=False)
            self.preview_panel.set_details("")
            return
        try:
            outcome = self.preview_use_case.calculate(unit.canonical_input)
        except Exception:
            _LOGGER.exception("Unable to preview saved workbook unit")
            self.preview_panel.set_summary("已保存项目中的单元暂时无法预览。", state="error")
            self.preview_panel.set_units(((unit.name, "无法预览", "—"),), selectable=False)
            self.preview_panel.set_details("请检查项目输入及应用日志后重试。")
            return
        lines = [
            f"核算单元：{unit.name}",
            f"核算期间：{unit.canonical_input.period.start.isoformat()} 至 {unit.canonical_input.period.end.isoformat()}",
        ]
        if outcome.successful and outcome.result is not None:
            total = format_amount(outcome.result.total_amount, outcome.result.total_unit)
            self.preview_panel.set_summary(
                "已完成预览，可正式核算。",
                state="success",
            )
            self.preview_panel.set_units(((unit.name, "可正式核算", total),), selectable=False)
            lines.append(f"预览排放总量：{total}")
            factor_lines = getattr(self.excel_presentation, "preview_factor_lines", None)
            if callable(factor_lines):
                lines.extend(factor_lines(outcome, saved=True))
        else:
            self.preview_panel.set_summary("当前核算单元需要修正。", state="warning")
            self.preview_panel.set_units(((unit.name, "需修正", "—"),), selectable=False)
        for problem in outcome.problems:
            lines.append(f"- {self._friendly_import_message(problem.message)}")
        provenance = unit.ingress_provenance or {}
        workbook = provenance.get("workbook")
        if isinstance(workbook, dict):
            lines.append(f"导入工作簿：{workbook.get('file_name') or '来源名称未记录'}")
            lines.append(f"已保留数值来源单元格：{len(provenance.get('numeric_cell_evidence', []))}")
        self.preview_panel.set_details("\n".join(lines))

    def _update_controls(self) -> None:
        if self._workspace is None:
            self.project_recovery_notice.set_issue(None)
            read_only = False
        else:
            read_only = self.project_recovery_notice.refresh(
                self.project_service, self._workspace.project_id, self._workspace.name,
            )
        can_upgrade = getattr(self.excel_adapter, "can_upgrade_workspace", None)
        if self.material_upgrade_button is not None:
            self.material_upgrade_button.setVisible(
                bool(self._workspace is not None and callable(can_upgrade) and can_upgrade(self._workspace))
            )
            self.material_upgrade_button.setEnabled(not read_only)
        for control in (
            self.import_enterprise_name, self.import_period_type,
            self.import_period_start, self.import_period_end,
            *self._extended_import_fields,
        ):
            control.setEnabled(self._workspace is None)
        valid_import = self._last_preview is not None and any(unit.can_calculate for unit in self._last_preview.units)
        self.save_project_button.setEnabled(self.project_service is not None and valid_import)
        self.preview_button.setVisible(self._workspace is None)
        for button, primary in ((self.preview_button, not valid_import), (self.save_project_button, valid_import)):
            role = "primary" if primary else "secondary"
            if button.property("visualRole") != role:
                button.setProperty("visualRole", role)
                button.style().unpolish(button)
                button.style().polish(button)
        unit = self._selected_unit()
        can_calculate = (
            self.calculation_use_case is not None
            and self.project_service is not None
            and not read_only
            and unit is not None
            and unit.canonical_input is not None
        )
        self.calculate_button.setEnabled(can_calculate)
        has_records = self.record_repository is not None and unit is not None and bool(unit.record_ids)
        self.open_record_button.setEnabled(has_records)
        created = getattr(self, "_created_record_by_unit", {})
        is_current = bool(unit is not None and unit.record_ids and created.get(unit.unit_id) == unit.record_ids[-1])
        self.open_record_button.setText("查看本次记录" if is_current else "查看最新记录")
        for button, primary in ((self.open_record_button, has_records), (self.calculate_button, not has_records)):
            role = "primary" if primary else "secondary"
            if button.property("visualRole") != role:
                button.setProperty("visualRole", role)
                button.style().unpolish(button)
                button.style().polish(button)
        self.open_history_record_button.setEnabled(has_records)
        self.open_record_button.setVisible(bool(unit is not None and unit.record_ids))
        self.import_context_panel.setVisible(self._workspace is None)
        self.saved_context_label.setVisible(self._workspace is not None)
        if unit is not None and unit.canonical_input is not None:
            value = unit.canonical_input
            extra_lines = self.excel_presentation.saved_context(value) if self.excel_presentation is not None else ()
            self.saved_context_label.setText("\n".join((
                f"当前项目：{self._workspace.name} · {unit.name}",
                f"企业：{value.enterprise_name or '未填写'}",
                f"保存期间：{value.period.start.isoformat()} 至 {value.period.end.isoformat()}",
                *extra_lines,
            )))
        self.calculate_button.setText("再次核算并新增记录" if unit is not None and unit.record_ids else "核算并生成记录")
        self.unit_selector.setVisible(self._workspace is not None)
        self.calculate_button.setVisible(True)
        self.calculate_button.setToolTip("请先保存或打开项目，再正式核算。" if self._workspace is None else "")
        self.unit_record_selector.setVisible(bool(unit is not None and unit.record_ids))
        self.open_history_record_button.setVisible(bool(unit is not None and unit.record_ids))
        for field, label in self._import_action_labels.items():
            label.setVisible(self._workspace is None if field is self.project_name else not field.isHidden())
        self.project_name.setVisible(self._workspace is None)
        self.save_project_button.setVisible(self._workspace is None)
        if self._last_preview is not None:
            valid_count = sum(item.can_calculate and item.input_value is not None for item in self._last_preview.units)
            excluded_count = len(self._last_preview.units) - valid_count
            scope = f"将保存 {valid_count} 个有效单元。"
            if excluded_count:
                scope += f"另有 {excluded_count} 个需修正单元将被跳过。"
            self.save_scope_label.setText(scope if valid_count else "")
        elif can_calculate:
            self.save_scope_label.setText("核算成功后将新增一条不可编辑的正式记录。")
        elif self._workspace is None:
            self.save_scope_label.setText("请先保存或打开项目，再正式核算。")
        else:
            self.save_scope_label.clear()
        self.save_scope_label.setVisible(bool(self.save_scope_label.text()))
        self.open_project_button.setEnabled(self.project_service is not None and self.saved_projects.count() > 0)
        self.preview_button.setEnabled(
            self._chosen_workbook_path is not None and self._workspace is None
        )

    def _upgrade_material_project(self) -> None:
        upgrade = getattr(self.excel_adapter, "upgrade_workspace", None)
        if self._workspace is None or self.project_service is None or not callable(upgrade):
            return
        if not self._can_write_project():
            return
        answer = QMessageBox.question(self, "确认输入规则升级",
            self.excel_presentation.upgrade_confirmation,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            upgraded = upgrade(self._workspace)
            self.project_service.save(upgraded)
        except ProjectWorkspaceReadOnlyError:
            self._update_controls()
            return
        except Exception:
            _LOGGER.exception("Unable to save upgraded workspace")
            self.status_label.setText("升级未完成，原项目保持不变。")
            return
        self._refresh_saved_projects()
        self.open_project(upgraded.project_id)
        self.status_label.setText(self.excel_presentation.upgrade_completed)

    def _can_write_project(self) -> bool:
        try:
            assert_project_writable(self.project_service, self._workspace.project_id)
        except ProjectWorkspaceReadOnlyError:
            self._update_controls()
            self.status_label.setText("项目有待恢复的核算记录关联，仅可查看。")
            return False
        except (ProjectWorkspaceRepositoryError, OSError):
            _LOGGER.exception("Unable to check whether the workbook project is writable")
            self.status_label.setText("无法检查项目是否可写。请检查本地项目数据后重试。")
            return False
        return True

    def _calculate_selected_unit(self) -> None:
        unit = self._selected_unit()
        if self.calculation_use_case is None or self.project_service is None or self._workspace is None or unit is None or unit.canonical_input is None:
            self.status_label.setText("正式核算未配置或尚未打开已保存的核算单元。")
            self._update_controls()
            return
        if not self._can_write_project():
            return
        try:
            fingerprint = hashlib.sha256(
                self._encode_input(unit.canonical_input).encode("utf-8")
            ).hexdigest()
            outcome = self.calculation_use_case.calculate(
                unit.canonical_input,
                ingress_provenance=unit.ingress_provenance,
            )
        except RecordPersistenceError:
            _LOGGER.exception("Unable to persist formal record for the selected Excel unit")
            self.status_label.setText("正式记录保存失败；本次未标记为完成。请检查核算记录页面后重试；如仍失败，请保存诊断信息以便排查。")
            QMessageBox.warning(self, "正式记录保存失败", self.status_label.text())
            return
        except Exception:
            _LOGGER.exception("Formal calculation failed for the selected Excel unit")
            self.status_label.setText("正式核算未能完成；请检查核算记录页面后再决定是否重试。")
            QMessageBox.warning(self, "正式核算未完成", self.status_label.text())
            return
        if not outcome.successful:
            messages = "；".join(self._friendly_import_message(problem.message) for problem in outcome.problems)
            self.status_label.setText(f"本次核算未通过校验，未生成正式记录。{messages}")
            return
        record = outcome.record
        if record is None:
            self.status_label.setText("计算结果未附带已保存的正式记录；请检查正式核算配置。")
            return
        if not hasattr(self, "_created_record_by_unit"):
            self._created_record_by_unit = {}
        self._created_record_by_unit[unit.unit_id] = record.record_id

        self.record_created.emit(record.record_id)
        result = outcome.result
        result_snapshot = {
            "record_id": record.record_id,
            "total_amount": str(result.total_amount) if result is not None else str(record.calculation_result.total_amount),
            "total_unit": result.total_unit if result is not None else record.calculation_result.total_unit,
            "status": record.status.value,
            "calculated_at": record.created_at.isoformat(),
        }
        updated_workspace = self.project_service.with_record_link(
            replace(self._workspace, active_unit_id=unit.unit_id),
            unit.unit_id, record.record_id, result_snapshot=result_snapshot,
            input_fingerprint=fingerprint,
        )
        self._workspace = updated_workspace
        try:
            persisted = self.project_service.save_after_record(updated_workspace, record.record_id)
        except Exception as error:
            _LOGGER.exception("Unable to complete project association for a saved record")
            if isinstance(error, ProjectRecordAssociationError) and error.persisted_workspace is not None:
                self._adopt_project_link_workspace(updated_workspace, error.persisted_workspace)
            status, guidance = project_association_notice(error)
            self.status_label.setText(f"{status}{guidance}")
            title = "核算记录关联待处理" if isinstance(error, ProjectRecordAssociationError) else "项目关联状态无法确认"
            QMessageBox.warning(self, title, self.status_label.text())
            self._selected_unit_changed(preferred_record_id=record.record_id)
            return

        self._adopt_project_link_workspace(updated_workspace, persisted)
        self.status_label.setText("正式核算已完成并新增一条不可编辑记录；项目已保存该记录关联。")
        self._selected_unit_changed(preferred_record_id=record.record_id)

    def _adopt_project_link_workspace(self, before: ProjectWorkspace, saved: ProjectWorkspace) -> None:
        if workspace_revision_merged(before, saved):
            self._load_saved_workspace(saved)
        else:
            self._workspace = saved

    def _open_latest_record(self) -> None:
        unit = self._selected_unit()
        if unit is not None and unit.record_ids and self.record_repository is not None:
            self.record_requested.emit(str(unit.record_ids[-1]))

    def _open_selected_record(self) -> None:
        record_id = self.unit_record_selector.currentData()
        if not record_id:
            self.status_label.setText("所选核算单元尚无正式记录。")
            return
        if self.record_repository is None:
            self.status_label.setText("记录存储尚未配置，无法打开正式记录。")
            return
        self.record_requested.emit(str(record_id))


    def _build_import_workspace(self) -> None:
        from .business_page_style import InfoTip, apply_business_page_style, surface
        self.body_layout.setSpacing(16)
        template_section, template_layout = surface("模板与项目", self, "excelImportTemplateSection")
        template_layout.setContentsMargins(16, 12, 16, 12)
        template_row = QHBoxLayout()
        self.templateButton = QPushButton(self.excel_adapter.template_button_label, template_section)
        self.templateButton.setObjectName("templateButton")
        self.templateButton.clicked.connect(self._download_template)
        template_row.addWidget(self.templateButton)
        template_row.addWidget(InfoTip("填报模板说明", self.excel_adapter.template_description, template_section))
        template_layout.addLayout(template_row)
        self.body_layout.addWidget(template_section)

        file_section, file_layout = surface("工作簿", self, "excelImportFileSection")
        file_row = QHBoxLayout()
        file_row.setSpacing(12)
        self.selectFileButton = QPushButton("选择 Excel 文件", file_section)
        self.selectFileButton.setObjectName("selectFileButton")
        self.selectFileButton.clicked.connect(self._choose_workbook)
        file_row.addWidget(self.selectFileButton)
        self.selected_file_label = QLabel("尚未选择工作簿", file_section)
        self.selected_file_label.setObjectName("selectedExcelFile")
        self.selected_file_label.setAccessibleName("已选择的 Excel 工作簿")
        self.selected_file_label.setWordWrap(True)
        file_row.addWidget(self.selected_file_label, 1)
        self.preview_button = QPushButton("检查并预览", file_section)
        self.preview_button.setObjectName("previewExcelWorkbookButton")
        self.preview_button.setProperty("visualRole", "primary")
        self.preview_button.setToolTip("预览只检查和试算工作簿。")
        self.preview_button.setAccessibleDescription(self.preview_button.toolTip())
        self.preview_button.clicked.connect(self._run_selected_workbook_preview)
        file_layout.addLayout(file_row)
        self.import_context_panel = QWidget(file_section)
        context_layout = QVBoxLayout(self.import_context_panel)
        context_layout.setContentsMargins(0, 0, 0, 0)
        context_layout.setSpacing(8)
        file_layout.addWidget(self.import_context_panel)
        self.saved_context_label = QLabel(file_section)
        self.saved_context_label.setObjectName("savedImportContext")
        self.saved_context_label.setWordWrap(True)
        self.saved_context_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        file_layout.addWidget(self.saved_context_label)

        self.import_enterprise_name = QLineEdit(file_section)
        self.import_enterprise_name.setObjectName("importEnterpriseName")
        self.import_enterprise_name.setPlaceholderText("可留空")
        self.import_period_type = QComboBox(file_section)
        self.import_period_type.setObjectName("importPeriodType")
        for label, value in (("请选择", None), ("年度", PeriodType.ANNUAL.value),
                             ("月度", PeriodType.MONTHLY.value), ("自定义期间", PeriodType.CUSTOM.value)):
            self.import_period_type.addItem(label, value)
        self.import_period_start = QLineEdit(file_section)
        self.import_period_start.setObjectName("importPeriodStart")
        self.import_period_start.setPlaceholderText("YYYY-MM-DD")
        self.import_period_end = QLineEdit(file_section)
        self.import_period_end.setObjectName("importPeriodEnd")
        self.import_period_end.setPlaceholderText("YYYY-MM-DD")
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)
        for label_text, widget, row, column, span in (
            ("企业名称（可选）", self.import_enterprise_name, 0, 0, 2),
            ("期间类型", self.import_period_type, 0, 2, 1),
            ("开始日期", self.import_period_start, 2, 0, 1),
            ("结束日期", self.import_period_end, 2, 1, 1),
        ):
            label = QLabel(label_text, file_section)
            label.setObjectName("detailFieldLabel")
            label.setBuddy(widget)
            widget.setAccessibleName(label_text)
            grid.addWidget(label, row, column, 1, span)
            grid.addWidget(widget, row + 1, column, 1, span)
        for column in range(3):
            grid.setColumnStretch(column, 1)
        context_layout.addLayout(grid)
        self._extended_import_fields = ()
        if self.excel_presentation is not None:
            self._extended_import_fields = self.excel_presentation.add_controls(
                file_section, grid, context_layout, file_layout,
                period=self._period_for_import, invalidate=self._invalidate_import_choice,
                context_changed=self._import_context_changed, retry=self._repreview_with_choices,
            )
            self.import_period_type.currentIndexChanged.connect(self.excel_presentation.refresh_choices)
            self.import_period_start.editingFinished.connect(self.excel_presentation.refresh_choices)
            self.import_period_end.editingFinished.connect(self.excel_presentation.refresh_choices)
        check_row = QHBoxLayout()
        check_row.addStretch(1)
        check_row.addWidget(self.preview_button)
        file_layout.addLayout(check_row)
        tab_order = (
            self.selectFileButton, self.import_enterprise_name, self.import_period_type,
            self.import_period_start, self.import_period_end, *self._extended_import_fields, self.preview_button,
        )
        for before, after in zip(tab_order, tab_order[1:]):
            QWidget.setTabOrder(before, after)
        self.import_period_type.currentIndexChanged.connect(self._import_context_changed)
        self.import_period_start.textChanged.connect(self._import_context_changed)
        self.import_period_end.textChanged.connect(self._import_context_changed)
        self.import_enterprise_name.textChanged.connect(self._import_context_changed)
        self.body_layout.addWidget(file_section)

        preview_section, preview_layout = surface("检查结果", self, "excelImportCheckSection")
        self.preview_panel = ExcelImportPreviewPanel(preview_section)
        self.preview_panel.units.currentCellChanged.connect(self._preview_unit_selection_changed)
        self.preview_panel.set_empty("尚未检查工作簿。")
        self.preview_text = self.preview_panel.details
        preview_layout.addWidget(self.preview_panel)
        self.body_layout.addWidget(preview_section)

        action_section, project_layout = surface("项目与记录", self, "excelImportActionSection")
        self.project_recovery_notice = ProjectRecoveryNotice(action_section)
        self.project_recovery_notice.record_requested.connect(self.record_requested)
        project_layout.addWidget(self.project_recovery_notice)
        self._import_action_labels = {}
        actions = QGridLayout()
        actions.setHorizontalSpacing(12)
        actions.setVerticalSpacing(12)
        self.project_name = QLineEdit(action_section)
        self.project_name.setObjectName("excelProjectName")
        self.save_project_button = QPushButton("保存有效核算单元为项目", action_section)
        self.save_project_button.setObjectName("saveExcelProjectButton")
        self.save_project_button.setToolTip("保存项目后可为所选单元执行正式核算。")
        self.save_project_button.setAccessibleDescription(self.save_project_button.toolTip())
        self.save_project_button.clicked.connect(self._save_preview_as_project)
        self.saved_projects = QComboBox(action_section)
        self.saved_projects.setObjectName("savedExcelProjects")
        self.open_project_button = QPushButton("打开项目", action_section)
        self.open_project_button.setObjectName("openExcelProjectButton")
        self.open_project_button.clicked.connect(self._open_selected_project)
        self.unit_selector = QComboBox(action_section)
        self.unit_selector.setObjectName("canonicalUnitSelector")
        self.unit_selector.currentIndexChanged.connect(self._selected_unit_changed)
        self.calculate_button = QPushButton("核算并生成记录", action_section)
        self.calculate_button.setObjectName("formalCalculateButton")
        self.calculate_button.setProperty("visualRole", "primary")
        self.calculate_button.setAccessibleDescription("核算成功后新增一条不可编辑的正式记录。")
        self.calculate_button.clicked.connect(self._calculate_selected_unit)
        self.unit_record_selector = QComboBox(action_section)
        self.unit_record_selector.setObjectName("unitRecordSelector")
        self.open_record_button = QPushButton("查看最新记录", action_section)
        self.open_record_button.setObjectName("openUnitRecordButton")
        self.open_record_button.clicked.connect(self._open_latest_record)
        self.open_history_record_button = QPushButton("查看所选记录", action_section)
        self.open_history_record_button.setObjectName("openHistoricalUnitRecordButton")
        self.open_history_record_button.clicked.connect(self._open_selected_record)
        self.existing_project_toggle = QToolButton(template_section)
        self.existing_project_toggle.setText("打开已保存项目")
        self.existing_project_toggle.setObjectName("openExistingExcelProjectToggle")
        self.existing_project_toggle.setArrowType(Qt.ArrowType.DownArrow)
        self.existing_project_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.existing_project_toggle.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.existing_project_toggle.toggled.connect(lambda expanded: self.existing_project_toggle.setArrowType(
            Qt.ArrowType.UpArrow if expanded else Qt.ArrowType.DownArrow))
        self.existing_project_toggle.setCheckable(True)
        self.existing_project_panel = QWidget(template_section)
        existing_row = QHBoxLayout(self.existing_project_panel)
        existing_row.setContentsMargins(0, 0, 0, 0)
        self.empty_saved_projects = QLabel(self.existing_project_panel)
        existing_row.addWidget(self.empty_saved_projects)
        saved_project_caption = self.saved_projects_caption = QLabel("已保存项目", self.existing_project_panel)
        saved_project_caption.setBuddy(self.saved_projects)
        self.saved_projects.setAccessibleName(saved_project_caption.text())
        existing_row.addWidget(saved_project_caption)
        existing_row.addWidget(self.saved_projects, 1)
        existing_row.addWidget(self.open_project_button)
        self.existing_project_panel.hide()
        self.existing_project_toggle.toggled.connect(self.existing_project_panel.setVisible)
        template_row.addStretch(1)
        template_row.addWidget(self.existing_project_toggle)
        template_layout.addWidget(self.existing_project_panel)
        for row, (caption, field, button) in enumerate((
            ("项目名称", self.project_name, self.save_project_button),
            ("核算单元", self.unit_selector, self.calculate_button),
            ("历史核算记录", self.unit_record_selector, self.open_history_record_button),
        )):
            label = QLabel(caption, action_section)
            label.setObjectName("detailFieldLabel")
            label.setBuddy(field)
            field.setAccessibleName(caption)
            self._import_action_labels[field] = label
            actions.addWidget(label, row, 0)
            actions.addWidget(field, row, 1)
            actions.addWidget(button, row, 2)
        actions.setColumnStretch(1, 1)
        project_layout.addLayout(actions)
        self.save_scope_label = QLabel(action_section)
        self.save_scope_label.setWordWrap(True)
        project_layout.addWidget(self.save_scope_label)
        project_layout.addWidget(self.open_record_button, 0, Qt.AlignmentFlag.AlignRight)
        self.material_upgrade_button = None
        if self.excel_presentation is not None and hasattr(self.excel_presentation, "upgrade_confirmation"):
            self.material_upgrade_button = QPushButton("升级输入规则副本", action_section)
            self.material_upgrade_button.setObjectName("upgradeMaterialProjectButton")
            self.material_upgrade_button.clicked.connect(self._upgrade_material_project)
            project_layout.addWidget(self.material_upgrade_button, 0, Qt.AlignmentFlag.AlignRight)
        self.status_label = QLabel(action_section)
        self.status_label.setObjectName("excelWorkflowStatus")
        self.status_label.setWordWrap(True)
        self.status_label.setAccessibleName("表格导入操作结果")
        project_layout.addWidget(self.status_label)
        self.body_layout.addWidget(action_section)
        self.body_layout.addStretch(1)
        apply_business_page_style(self)

def create_page(
    route: AppRoute,
    view_model: ShellViewModel,
    navigate: Navigate,
    parent: QWidget | None = None,
    catalog_service: CatalogQueryService | None = None,
    record_repository: RecordRepository | None = None,
    project_service=None,
    calculation_use_case: FormalCalculation | None = None,
    logo_path: Path | None = None,
    icon_directory: Path | None = None,
    standard_runtime=None,
    standard_id: str | None = None,
    standard_version: str | None = None,
    standard_presentations: StandardPresentations | None = None,
) -> QWidget:
    """Create exactly one page for a validated public route."""

    if route is AppRoute.HOME:
        return HomePage(
            view_model,
            navigate,
            parent,
            record_repository=record_repository,
            project_service=project_service,
            logo_path=logo_path,
            icon_directory=icon_directory,
        )
    if route in (AppRoute.NEW_ACCOUNTING, AppRoute.EXCEL_IMPORT):
        catalog = catalog_service or CatalogQueryService.empty()
        if standard_runtime is None or standard_presentations is None:
            raise ValueError("核算页面需要已装配的核算标准及界面。")
        runtime = standard_runtime
        implementation = runtime.registry.require(standard_id or runtime.registry.default_standard_id, standard_version)
        presentation = standard_presentations.get(implementation.identity)
        factory = presentation.page_factory(route) if presentation is not None else None
        capability = OfflineCapability.EXCEL if route is AppRoute.EXCEL_IMPORT else OfflineCapability.PREVIEW
        if factory is None or not runtime.supports(*implementation.identity, capability):
            raise ValueError("所选标准尚未配置此核算界面。")
        return factory(
            runtime, implementation.standard_id, standard_version=implementation.version, route=route,
            parent=parent, project_service=project_service, catalog_service=catalog,
            record_repository=record_repository, calculation_use_case=calculation_use_case,
            **({"presentation": presentation} if presentation.testing else {}),
        )
    if route is AppRoute.STANDARDS:
        from .catalog_pages import StandardLibraryPage

        return StandardLibraryPage(catalog_service or CatalogQueryService.empty(), navigate, parent,
                                   standard_registry=getattr(standard_runtime, "registry", None),
                                   standard_presentations=standard_presentations)
    if route is AppRoute.FACTORS:
        from .catalog_pages import ParameterFactorLibraryPage

        return ParameterFactorLibraryPage(
            catalog_service or CatalogQueryService.empty(), navigate, parent,
        )
    if route is AppRoute.RECORDS:
        return RecordLibraryPage(
            record_repository, parent, project_service=project_service, navigate=navigate,
            catalog_service=catalog_service,
            standard_registry=getattr(standard_runtime, "registry", None),
            standard_presentations=standard_presentations,
        )
    if route is AppRoute.SETTINGS:
        return SettingsPage(view_model, parent)

    raise ValueError(f"unsupported route: {route!r}")
