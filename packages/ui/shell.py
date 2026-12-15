"""Reusable public AppShell for the Windows desktop products."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
import logging

from PySide6.QtCore import QEvent, QTimer, QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from packages.application.formal_accounting import FormalCalculation, resolve_formal_record_repository
from packages.application.catalog_queries import CatalogQueryService
from packages.application.factor_library_context import FactorLibraryContext
from packages.core.repositories import RecordRepository
from packages.application.project_workspaces import ProjectWorkspaceService
from packages.application.standard_registry import OfflineCapability, StandardRegistry, StandardRuntime

from .design_tokens import (
    BRAND_AREA_HEIGHT,
    COMPACT_HOME_PAGE_SIDE_MARGIN,
    HOME_CANVAS_GRADIENT,
    HOME_CONTENT_MAX_WIDTH,
    HOME_PAGE_SIDE_MARGIN,
    MAIN_CONTENT_MAX_WIDTH,
    NAV_ITEM_HEIGHT,
    NAV_ITEM_RADIUS,
    PAGE_BACKGROUND,
    SIDEBAR_WIDTH,
    responsive_page_margin,
)
from .icons import load_tinted_icon
from .name_selector import normalized_name
from .branding import BrandLogo
from .project_feedback import project_recovery_ids
from .wheel_guard import protect_wheel_inputs
from .dialogs import InputDialog, MessageBox
from .page_factory import create_page
from .export_location import ExportLocationService
from .routing import PageRouter
from .standard_presentation import StandardPresentations
from .view_models import AppRoute, ShellViewModel


PageFactory = Callable[
    [AppRoute, ShellViewModel, Callable[[AppRoute], None], QWidget | None],
    QWidget,
]

_LOGGER = logging.getLogger(__name__)
_STANDARD_ROUTES = (AppRoute.NEW_ACCOUNTING, AppRoute.EXCEL_IMPORT)


_SIDEBAR_BACKGROUND = (
    "qlineargradient(x1:0, y1:0, x2:0, y2:1, "
    "stop:0 #E6F2FC, stop:0.48 #EDF6FD, stop:1 #E6F2FB)"
)
_SIDEBAR_MUTED_TEXT = "#516F86"
_SIDEBAR_ACTIVE = "#116FAE"
_SIDEBAR_ACTIVE_BACKGROUND = "#D6EBF9"


class ContentHost(QWidget):
    """Paint the canvas on a sibling of the pages, without repolishing editors."""

    def __init__(self) -> None:
        super().__init__()
        self.background_layer = QWidget(self)
        self.background_layer.setObjectName("scrollCanvas")
        self.background_layer.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.background_layer.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.background_layer.lower()

    def set_background(self, background: str) -> None:
        style = f"QWidget#scrollCanvas {{ background: {background}; }}"
        if self.background_layer.styleSheet() != style:
            self.background_layer.setStyleSheet(style)

    def resizeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().resizeEvent(event)
        self.background_layer.setGeometry(self.rect())
        self.background_layer.lower()


class ContentScrollArea(QScrollArea):
    """Scroll area that keeps the main content vertically scrollable only."""

    def resizeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().resizeEvent(event)
        central = self.window().centralWidget()
        if isinstance(central, AppShell):
            central.update_content_geometry()


class CurrentPageStack(QStackedWidget):
    """A page stack whose size hint follows the page currently being shown."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.currentChanged.connect(lambda _index: self.updateGeometry())

    def sizeHint(self) -> QSize:  # type: ignore[override]
        current = self.currentWidget()
        if current is None:
            return super().sizeHint()
        hint = current.sizeHint()
        minimum = current.minimumSizeHint()
        return QSize(max(hint.width(), minimum.width()), max(hint.height(), minimum.height()))

    def minimumSizeHint(self) -> QSize:  # type: ignore[override]
        current = self.currentWidget()
        if current is None:
            return super().minimumSizeHint()
        return current.minimumSizeHint()

    def event(self, event: QEvent) -> bool:  # type: ignore[override]
        handled = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest:
            central_widget = getattr(self.window(), "centralWidget", None)
            shell = central_widget() if callable(central_widget) else None
            if isinstance(shell, AppShell):
                shell.update_content_geometry()
        return handled


class _PageAccess(Mapping):
    """Compatibility mapping; reading a route explicitly creates its page."""
    def __init__(self, shell):
        self.shell = shell

    def __getitem__(self, route):
        if route not in tuple(self):
            raise KeyError(route)
        return self.shell._ensure_page(route)

    def __iter__(self):
        return (item.route for item in self.shell.view_model.navigation)

    def __len__(self):
        return len(self.shell.view_model.navigation)


class AppShell(QWidget):
    """Route-driven shell with a sidebar on business pages only."""

    def __init__(
        self,
        view_model: ShellViewModel,
        logo_path: Path,
        icon_directory: Path,
        page_factory: PageFactory | None = None,
        parent: QWidget | None = None,
        catalog_service: CatalogQueryService | None = None,
        record_repository: RecordRepository | None = None,
        project_service: ProjectWorkspaceService | None = None,
        calculation_use_case: FormalCalculation | None = None,
        standard_runtime=None,
        export_location_service: ExportLocationService | None = None,
        standard_presentations: StandardPresentations | None = None,
        default_standard_identity: tuple[str, str] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("appShell")
        self.view_model = view_model
        self._logo_path = logo_path
        self._icon_directory = icon_directory
        self.catalog_service = catalog_service or CatalogQueryService.empty()
        self.record_repository = resolve_formal_record_repository(calculation_use_case, record_repository)
        self.project_service = project_service
        self._injected_calculation_use_case = calculation_use_case
        self.standard_runtime = standard_runtime or StandardRuntime(self.catalog_service, registry=StandardRegistry(()))
        self.standard_presentations = standard_presentations if standard_presentations is not None else {}
        self.default_standard_identity = default_standard_identity
        self.export_location_service = export_location_service
        self.selected_standard_id: str | None = None
        self.selected_standard_version: str | None = None
        self._custom_page_factory = page_factory
        self._navigation_buttons: dict[AppRoute, QPushButton] = {}
        self._icon_names: dict[AppRoute, str] = {}
        self._navigation_icon_cache: dict[tuple[AppRoute, bool], QIcon] = {}
        self._scroll_positions: dict[AppRoute, int] = {}
        self._visible_route: AppRoute | None = None
        self._settings_from_home = False
        self._pages: dict[AppRoute, QWidget] = {}
        self._standard_pages: dict[tuple[AppRoute, str, str], QWidget] = {}
        self._content_geometry_refresh_pending = False
        self._pending_route_scroll_restore = False
        self.router = PageRouter((item.route for item in view_model.navigation), self)
        self.router.route_changed.connect(self._show_route)

        root_layout = QHBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self._sidebar = self._build_sidebar()
        root_layout.addWidget(self._sidebar)
        root_layout.addWidget(self._build_main_content(), 1)

        if self._custom_page_factory is not None:
            for item in view_model.navigation:
                self._ensure_page(item.route)

        self.router.navigate(AppRoute.HOME)
        QTimer.singleShot(0, self, self.update_content_geometry)

    def _ensure_page(self, route: AppRoute) -> QWidget:
        standard_key = None
        if self._custom_page_factory is None and route in _STANDARD_ROUTES:
            implementation = self._selected_implementation()
            contribution = self.standard_presentations.get(implementation.identity)
            if contribution is None or contribution.page_factory(route) is None:
                raise ValueError("所选标准尚未配置此核算界面。")
            standard_key = (contribution.page_cache_route(route), *implementation.identity)
            cached = self._standard_pages.get(standard_key)
            if cached is not None:
                self._pages[route] = cached
                return cached
        elif route in self._pages:
            return self._pages[route]
        if self._custom_page_factory is None:
            page = create_page(
                route,
                self.view_model,
                self._home_action if route is AppRoute.HOME else self.navigate,
                self.page_stack if route is AppRoute.NEW_ACCOUNTING else self,
                catalog_service=self.catalog_service,
                record_repository=self.record_repository,
                project_service=self.project_service,
                calculation_use_case=self._injected_calculation_use_case,
                logo_path=self._logo_path,
                icon_directory=self._icon_directory,
                standard_runtime=self.standard_runtime,
                standard_id=standard_key[1] if standard_key is not None else None,
                standard_version=standard_key[2] if standard_key is not None else None,
                standard_presentations=self.standard_presentations,
            )
        else:
            page = self._custom_page_factory(route, self.view_model, self.navigate, self)
        self._pages[route] = page
        if standard_key is not None:
            self._standard_pages[standard_key] = page
        if hasattr(page, "project_state_changed"):
            page.project_state_changed.connect(self._refresh_project_context)
            page.content_changed.connect(self.update_content_geometry)
        protect_wheel_inputs(page)
        self.page_stack.addWidget(page)
        accounting_requested = getattr(page, "accounting_requested", None)
        if accounting_requested is not None:
            accounting_requested.connect(self._request_standard_accounting)
        record_created = getattr(page, "record_created", None)
        if record_created is not None:
            record_created.connect(self._refresh_record_views)
        record_requested = getattr(page, "record_requested", None)
        if record_requested is not None:
            record_requested.connect(self._request_record_view)
        project_requested = getattr(page, "project_requested", None)
        if project_requested is not None:
            project_requested.connect(self._request_home_project)
        project_manager_requested = getattr(page, "project_manager_requested", None)
        if project_manager_requested is not None:
            project_manager_requested.connect(self._request_home_project_manager)
        canonical_project_requested = getattr(page, "canonical_project_requested", None)
        if canonical_project_requested is not None:
            canonical_project_requested.connect(self._request_canonical_project)
        factor_library_requested = getattr(page, "factor_library_requested", None)
        if factor_library_requested is not None:
            factor_library_requested.connect(self._open_factor_library)
        return page

    @property
    def navigation_buttons(self) -> dict[AppRoute, QPushButton]:
        return dict(self._navigation_buttons)

    @property
    def pages(self) -> Mapping[AppRoute, QWidget]:
        return _PageAccess(self)

    @property
    def calculation_use_case(self):
        """Compatibility access explicitly requests the selected formal service."""
        implementation = self._selected_implementation()
        return self.standard_runtime.services(implementation.standard_id, implementation.version)[1]

    @property
    def current_route(self) -> AppRoute | None:
        return self.router.current_route

    def confirm_before_close(self) -> bool:
        """Offer explicit save, discard or cancel for unsaved project changes."""

        pages = set(self._standard_pages.values())
        for page in pages:
            prompt = getattr(page, "confirm_project_close", None)
            if callable(prompt) and not prompt():
                return False
        return True

    def _home_action(self, route: AppRoute) -> None:
        if route not in _STANDARD_ROUTES:
            self.navigate(route)
            return

        def enter(implementation):
            self.selected_standard_id, self.selected_standard_version = implementation.identity
            existing = self._standard_pages.get((route, *implementation.identity))
            self.navigate(route)
            if route is AppRoute.NEW_ACCOUNTING and existing is not None:
                start = getattr(existing, "new_project", None)
                if start:
                    start()

        choices = self._standard_choices(route)
        if not choices:
            self.navigate(route)
        elif len(choices) == 1:
            enter(choices[0])
        elif self.selected_standard_id is None or route is AppRoute.NEW_ACCOUNTING:
            dialog = self._standard_choice_dialog(choices, enter)
            dialog.finished.connect(dialog.deleteLater)
            dialog.open()
        else:
            self.navigate(route)

    def navigate(self, route: AppRoute) -> None:
        """Switch pages without discarding the active new-accounting input."""

        if route is AppRoute.FACTORS:
            set_context = getattr(self._ensure_page(route), "set_context", None)
            if callable(set_context):
                set_context(None)
        if self._custom_page_factory is None and route in _STANDARD_ROUTES and not self._select_standard_for(route):
            return
        if self.router.current_route is route and route in _STANDARD_ROUTES:
            page = self._ensure_page(route)
            if page is not self.page_stack.currentWidget():
                self._show_route(route)
        else:
            self.router.navigate(route)

    def _open_factor_library(self, context: FactorLibraryContext, fallback_focus: QWidget) -> None:
        origin_route = self.current_route
        origin_page = self.page_stack.currentWidget()
        if origin_route not in _STANDARD_ROUTES or origin_page is None or not origin_page.isAncestorOf(fallback_focus):
            return
        library = self._ensure_page(AppRoute.FACTORS)
        set_context = getattr(library, "set_context", None)
        if not callable(set_context):
            return
        focus = QApplication.focusWidget()
        if focus is None or not origin_page.isAncestorOf(focus) or not focus.isVisible():
            focus = fallback_focus
        origin_identity = self.selected_standard_id, self.selected_standard_version
        origin_scroll = self.main_scroll_area.verticalScrollBar().value()

        def restore_focus() -> None:
            if self.page_stack.currentWidget() is not origin_page:
                return
            if focus.isVisible() and focus.isEnabled():
                focus.setFocus(Qt.FocusReason.OtherFocusReason)
            self._restore_content_scroll_position(origin_route)

        def return_to_accounting() -> None:
            if self.current_route is not AppRoute.FACTORS:
                return
            self.selected_standard_id, self.selected_standard_version = origin_identity
            self._scroll_positions[origin_route] = origin_scroll
            self.router.navigate(origin_route)
            QTimer.singleShot(0, self, restore_focus)

        set_context(context, return_to_accounting=return_to_accounting)
        self.router.navigate(AppRoute.FACTORS)

    def _selected_implementation(self):
        registry = self.standard_runtime.registry
        if self.selected_standard_id is None:
            if self.default_standard_identity is not None:
                return registry.require(*self.default_standard_identity)
            return registry.default_implementation
        return registry.require(self.selected_standard_id, self.selected_standard_version)

    def _supports_standard_route(self, implementation, route: AppRoute) -> bool:
        capability = OfflineCapability.EXCEL if route is AppRoute.EXCEL_IMPORT else OfflineCapability.PREVIEW
        presentation = self.standard_presentations.get(implementation.identity)
        return (
            presentation is not None and presentation.page_factory(route) is not None
            and implementation.supports(self.standard_runtime.edition, capability)
        )

    def _standard_choices(self, route: AppRoute):
        return tuple(
            item for item in self.standard_runtime.registry.implementations
            if self._supports_standard_route(item, route)
        )

    def _standard_choice_label(self, implementation) -> str:
        label = implementation.title
        if not label.endswith(f"—{implementation.version}"):
            label = f"{label} · {implementation.version}"
        return self.standard_presentations[implementation.identity].display_title(label)

    def _standard_choice_dialog(self, choices, on_choose):
        dialog = QDialog(self)
        dialog.setObjectName("standardChoiceDialog")
        dialog.setWindowTitle("选择核算行业")
        dialog.resize(620, 460)
        layout = QVBoxLayout(dialog)
        search = QLineEdit(dialog)
        search.setObjectName("standardChoiceSearch")
        search.setAccessibleName("搜索行业名称或标准编号")
        search.setPlaceholderText("搜索行业名称或标准编号")
        search.setClearButtonEnabled(True)
        layout.addWidget(search)
        options = QListWidget(dialog)
        options.setObjectName("standardChoiceList")
        options.setAccessibleName("可选择的核算行业")
        options.setWordWrap(True)
        layout.addWidget(options, 1)
        empty = QLabel("没有匹配的行业，请尝试更短的名称或标准编号。", dialog)
        empty.setWordWrap(True)
        layout.addWidget(empty)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, dialog
        )
        confirm = buttons.button(QDialogButtonBox.StandardButton.Ok)
        confirm.setText("选择")
        confirm.setProperty("visualRole", "primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        choices_by_identity = {item.identity: item for item in choices}
        standards = {(standard.standard_id, standard.version): standard
                     for standard, _, _ in self.catalog_service.search_standards()}
        dashes = str.maketrans("—–‐‑−", "-----")
        items = []
        for identity in dict.fromkeys((*standards, *choices_by_identity)):
            implementation = choices_by_identity.get(identity)
            if implementation is None:
                continue
            standard = standards.get(identity)
            label = self._standard_choice_label(implementation)
            if standard is not None:
                title = implementation.title if implementation.title != standard.standard_number else standard.standard_name
                label = self.standard_presentations[identity].display_title(f"{standard.standard_number} · {title}")
            item = QListWidgetItem(label, options)
            item.setData(Qt.ItemDataRole.UserRole, identity)
            name = standard.standard_name if standard is not None else ""
            searchable = normalized_name(f"{label} {name}").translate(dashes)
            items.append((item, searchable.replace(" ", "")))
        current_identity = self.selected_standard_id, self.selected_standard_version

        def filter_choices(query):
            tokens = normalized_name(query).replace("碳素", "炭素").translate(dashes).split()
            matches = []
            for item, searchable in items:
                match = all(token in searchable for token in tokens)
                item.setHidden(not match)
                if match:
                    matches.append(item)
            current = next((item for item in matches if item.data(Qt.ItemDataRole.UserRole) == current_identity), None)
            options.setCurrentItem(current if current is not None else next(iter(matches), None))
            empty.setVisible(not matches)
            confirm.setEnabled(bool(matches))

        def accept_item(item):
            if item is None or item.isHidden():
                return
            identity = item.data(Qt.ItemDataRole.UserRole)
            selected = choices_by_identity[tuple(identity)]
            dialog.accept()
            on_choose(selected)

        search.textChanged.connect(filter_choices)
        confirm.setDefault(True)
        buttons.accepted.connect(lambda: accept_item(options.currentItem()))
        options.itemActivated.connect(accept_item)
        filter_choices("")
        search.setFocus()
        return dialog

    def _choose_standard(self, choices):
        selected = None

        def remember(implementation):
            nonlocal selected
            selected = implementation

        dialog = self._standard_choice_dialog(choices, remember)
        try:
            dialog.exec()
            return selected
        finally:
            dialog.deleteLater()

    def _search_standard(self) -> None:
        route = self.current_route
        if route not in _STANDARD_ROUTES:
            return
        def switch(implementation):
            self.selected_standard_id, self.selected_standard_version = implementation.identity
            self.navigate(route)

        dialog = self._standard_choice_dialog(self._standard_choices(route), switch)
        dialog.finished.connect(dialog.deleteLater)
        dialog.open()

    def _select_standard_for(self, route: AppRoute) -> bool:
        registry = self.standard_runtime.registry
        choices = self._standard_choices(route)
        if not choices:
            MessageBox.information(self, "功能暂不可用", "当前没有开放此功能的核算标准。")
            return False
        if any((item.standard_id, item.version) == (self.selected_standard_id, self.selected_standard_version)
               for item in choices):
            return True
        if len(choices) == 1:
            selected = choices[0]
        elif self.selected_standard_id is None and self.default_standard_identity in {item.identity for item in choices}:
            selected = registry.require(*self.default_standard_identity)
        else:
            selected = self._choose_standard(choices)
            if selected is None:
                return False
        self.selected_standard_id = selected.standard_id
        self.selected_standard_version = selected.version
        return True

    def _refresh_record_views(self, _record_id: str | None = None) -> None:
        for page in set((*self._pages.values(), *self._standard_pages.values())):
            invalidate = getattr(page, "invalidate_record_views", None)
            if callable(invalidate):
                invalidate(projects=True)
        current = self._pages.get(self.router.current_route)
        refresh = getattr(current, "refresh_if_dirty", None)
        if callable(refresh):
            refresh()

    def _invalidate_project_views(self) -> None:
        for page in set((*self._pages.values(), *self._standard_pages.values())):
            invalidate_projects = getattr(page, "invalidate_project_data", None)
            if callable(invalidate_projects):
                invalidate_projects()
            invalidate_associations = getattr(page, "invalidate_project_associations", None)
            if callable(invalidate_associations):
                invalidate_associations()

    def _request_record_view(self, record_id: str) -> None:
        page = self._ensure_page(AppRoute.RECORDS)
        open_record = getattr(page, "open_record", None)
        unavailable = callable(open_record) and open_record(record_id) is False
        self.navigate(AppRoute.RECORDS)
        if unavailable:
            MessageBox.warning(page, "记录打开失败", "所选记录已无法读取。请在核算记录列表中核对。")

    def _request_canonical_project(self, project_id: str) -> None:
        self._request_home_project(project_id)

    def _request_home_project(self, project_id: str) -> None:
        if not project_id or self.project_service is None:
            return
        try:
            workspace = self.project_service.get(project_id)
        except Exception:
            _LOGGER.exception("Unable to read saved project")
            MessageBox.warning(self, "项目打开失败", "无法读取所选项目。请检查本地项目数据后重试。")
            return
        if workspace is None:
            MessageBox.warning(self, "项目打开失败", "未找到所选项目。请刷新项目列表后重试。")
            return
        registry = self.standard_runtime.registry
        if not registry.supports(workspace.standard_id, workspace.standard_version):
            MessageBox.warning(self, "项目打开失败", "当前版本暂未开放该项目使用的核算标准或版本。")
            return
        implementation = registry.require(workspace.standard_id, workspace.standard_version)
        presentation = self.standard_presentations.get(implementation.identity)
        route = presentation.project_route(workspace) if presentation is not None else AppRoute.NEW_ACCOUNTING
        if not self._supports_standard_route(implementation, route):
            MessageBox.warning(self, "项目打开失败", "当前配置无法打开该项目使用的核算界面。")
            return
        self.selected_standard_id = implementation.standard_id
        self.selected_standard_version = implementation.version
        self.navigate(route)
        page = self._pages.get(route)
        open_project = getattr(page, "open_project_from_home", None) or getattr(page, "open_project", None)
        if callable(open_project):
            open_project(project_id)

    def _request_home_project_manager(self) -> None:
        projects = ()
        recovery_ids = set()
        if self.project_service is not None:
            try:
                projects = self.project_service.list_all()
                recovery_ids = project_recovery_ids(self.project_service)
            except Exception:
                _LOGGER.exception("Unable to list saved projects")
                MessageBox.warning(self, "项目列表无法打开", "无法读取本地项目。请检查项目数据后重试。")
                return
        registry = self.standard_runtime.registry
        selected = self.default_standard_identity
        if self.selected_standard_id is not None:
            selected = (self.selected_standard_id, self.selected_standard_version)
        elif selected is None and len(registry.implementations) == 1:
            selected = registry.implementations[0].identity
        identities = {project.standard_identity for project in projects}
        if identities and identities != {selected}:
            labels = []
            for index, project in enumerate(projects, 1):
                if registry.supports(*project.standard_identity):
                    implementation = registry.require(*project.standard_identity)
                    standard = f"{implementation.title} · {implementation.version}"
                else:
                    standard = f"{project.standard_version} 版（当前不可打开）"
                suffix = "（待恢复，只读）" if project.project_id in recovery_ids else ""
                presentation = self.standard_presentations.get(project.standard_identity)
                describe = presentation.project_label if presentation is not None else None
                name = describe(project) if describe else project.name
                labels.append(f"{index}　{name}{suffix} · {standard}")
            label, accepted = InputDialog.getItem(
                self, "全部项目", "已保存项目", labels, editable=False, confirm_text="打开项目",
            )
            if accepted:
                self._request_home_project(projects[labels.index(label)].project_id)
            return

        self.navigate(AppRoute.NEW_ACCOUNTING)
        if self.current_route is not AppRoute.NEW_ACCOUNTING:
            return
        page = self._pages.get(AppRoute.NEW_ACCOUNTING)
        show_manager = getattr(page, "show_project_manager", None)
        if not callable(show_manager):
            return
        show_manager()

        card = getattr(page, "project_unit_card", None)
        if card is not None:
            QTimer.singleShot(
                0,
                self,
                lambda: self.main_scroll_area.ensureWidgetVisible(card, 0, 18),
            )

    def _request_standard_accounting(self, standard_id: str, standard_version: str | None = None) -> None:
        """Open the registered editor for the selected standard and version."""

        registry = self.standard_runtime.registry
        if not registry.supports(standard_id, standard_version):
            return
        implementation = registry.require(standard_id, standard_version)
        if not self._supports_standard_route(implementation, AppRoute.NEW_ACCOUNTING):
            return
        self.selected_standard_id = implementation.standard_id
        self.selected_standard_version = implementation.version
        self.navigate(AppRoute.NEW_ACCOUNTING)

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame(self)
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(SIDEBAR_WIDTH)
        sidebar.setStyleSheet(
            f"""
            QFrame#sidebar {{ background: {_SIDEBAR_BACKGROUND}; }}
            QWidget#brandArea, QLabel#brandLogo, QLabel#sidebarProductName {{ background: transparent; }}
            QLabel#sidebarProductName {{ color: {_SIDEBAR_MUTED_TEXT}; font-size: 11px; font-weight: 650; }}
            QPushButton#navButton {{
                background: transparent; min-height:44px; max-height:44px; border:1px solid transparent; border-radius: {NAV_ITEM_RADIUS}px;
                color: {_SIDEBAR_MUTED_TEXT}; font-size: 13px; font-weight: 600;
                padding: 0 13px; text-align: left;
            }}
            QPushButton#navButton:hover {{ background: rgba(255, 255, 255, 0.78); color: #0F6DA7; }}
            QPushButton#navButton:checked {{
                background: {_SIDEBAR_ACTIVE_BACKGROUND}; border-left: 3px solid #298CCB;
                color: {_SIDEBAR_ACTIVE}; font-weight: 700; padding-left: 10px;
            }}
            QPushButton#navButton:focus {{ border: 1px solid {_SIDEBAR_ACTIVE}; }}
            """
        )
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 24, 0, 18)
        sidebar_layout.setSpacing(0)

        brand_area = QWidget(sidebar)
        brand_area.setObjectName("brandArea")
        brand_area.setFixedHeight(BRAND_AREA_HEIGHT)
        brand_layout = QVBoxLayout(brand_area)
        brand_layout.setContentsMargins(7, 10, 7, 19)
        brand_layout.setSpacing(6)

        logo_label = BrandLogo(self._logo_path, brand_area)
        logo_label.setObjectName("brandLogo")
        brand_layout.addWidget(logo_label)

        product_label = QLabel(self.view_model.product_name, brand_area)
        product_label.setObjectName("sidebarProductName")
        product_label.setWordWrap(True)
        brand_layout.addWidget(product_label)
        sidebar_layout.addWidget(brand_area)

        navigation = QWidget(sidebar)
        navigation.setObjectName("navigationArea")
        navigation_layout = QVBoxLayout(navigation)
        navigation_layout.setContentsMargins(12, 0, 12, 0)
        navigation_layout.setSpacing(4)
        for item in self.view_model.navigation:
            label = "核算录入" if item.route is AppRoute.NEW_ACCOUNTING else item.label
            button = QPushButton(label, navigation)
            button.setObjectName("navButton")
            button.setAccessibleName(label)
            button.setProperty("route", item.route.value)
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setFixedHeight(NAV_ITEM_HEIGHT)
            self._icon_names[item.route] = item.icon_name
            muted_icon = load_tinted_icon(
                self._icon_directory / f"{item.icon_name}.svg",
                _SIDEBAR_MUTED_TEXT,
            )
            self._navigation_icon_cache[(item.route, False)] = muted_icon
            button.setIcon(muted_icon)
            button.setIconSize(QSize(18, 18))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, route=item.route: self._navigation_clicked(route))
            navigation_layout.addWidget(button)
            self._navigation_buttons[item.route] = button
        sidebar_layout.addWidget(navigation)
        sidebar_layout.addStretch(1)

        settings_row = QWidget(sidebar)
        settings_layout = QVBoxLayout(settings_row)
        settings_row.setStyleSheet("QWidget { border-top: 1px solid #D4E5F1; }")
        settings_layout.setContentsMargins(12, 12, 12, 0)
        settings_layout.setSpacing(0)
        settings_button = self._navigation_buttons[AppRoute.SETTINGS]
        navigation_layout.removeWidget(settings_button)
        settings_button.setParent(settings_row)
        settings_layout.addWidget(settings_button)
        sidebar_layout.addWidget(settings_row)
        return sidebar

    def _build_main_content(self) -> QFrame:
        main_content = QFrame(self)
        main_content.setObjectName("mainContent")
        main_layout = QVBoxLayout(main_content)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.standard_toolbar = QWidget(main_content)
        toolbar_layout = QHBoxLayout(self.standard_toolbar)
        toolbar_layout.setContentsMargins(16, 8, 16, 0)
        selector_label = QLabel("当前核算行业", self.standard_toolbar)
        toolbar_layout.addWidget(selector_label)
        self.standard_selector = QComboBox(self.standard_toolbar)
        self.standard_selector.setAccessibleName("当前核算行业")
        self.standard_selector.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.standard_selector.setMinimumContentsLength(14)
        self.standard_selector.activated.connect(self._switch_standard)
        selector_label.setBuddy(self.standard_selector)
        toolbar_layout.addWidget(self.standard_selector, 1)
        self.standard_search_button = QPushButton("搜索并切换行业…", self.standard_toolbar)
        self.standard_search_button.clicked.connect(self._search_standard)
        toolbar_layout.addWidget(self.standard_search_button)
        main_layout.addWidget(self.standard_toolbar)
        self.project_context = QLabel(main_content)
        self.project_context.setTextFormat(Qt.TextFormat.PlainText)
        self.project_context.setWordWrap(True)
        self.project_context.setContentsMargins(16, 4, 16, 0)
        self.project_context.hide()
        main_layout.addWidget(self.project_context)
        self.main_scroll_area = ContentScrollArea(main_content)
        self.main_scroll_area.setObjectName("mainScrollArea")
        self.main_scroll_area.setWidgetResizable(True)
        self.main_scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.main_scroll_area.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )

        scroll_host = ContentHost()
        scroll_host.setObjectName("scrollHost")
        self.scroll_host = scroll_host
        scroll_layout = QVBoxLayout(scroll_host)
        scroll_layout.setContentsMargins(0, 0, 0, 0)
        scroll_layout.setSpacing(0)
        self.page_stack = CurrentPageStack(scroll_host)
        self.page_stack.setObjectName("pageStack")
        self.page_stack.setSizePolicy(
            QSizePolicy.Policy.Fixed,
            QSizePolicy.Policy.Preferred,
        )
        scroll_layout.addWidget(
            self.page_stack,
            0,
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
        )
        scroll_layout.addStretch(1)
        self.main_scroll_area.setWidget(scroll_host)
        main_layout.addWidget(self.main_scroll_area)
        return main_content

    def _switch_standard(self, index):
        route = self.current_route
        standard_id = self.standard_selector.itemData(index)
        version = self.standard_selector.itemData(index, Qt.ItemDataRole.UserRole + 1)
        if route in _STANDARD_ROUTES and standard_id is not None and version is not None:
            self.selected_standard_id = standard_id
            self.selected_standard_version = version
            self.navigate(route)

    def _navigation_clicked(self, route: AppRoute) -> None:
        self.navigate(route)
        button = self._navigation_buttons.get(route)
        if button is not None:
            button.setChecked(self.router.current_route is route)

    def _navigation_icon(self, route: AppRoute, active: bool) -> QIcon:
        key = (route, active)
        icon = self._navigation_icon_cache.get(key)
        if icon is None:
            color = _SIDEBAR_ACTIVE if active else _SIDEBAR_MUTED_TEXT
            icon = load_tinted_icon(
                self._icon_directory / f"{self._icon_names[route]}.svg",
                color,
            )
            self._navigation_icon_cache[key] = icon
        return icon

    def _refresh_project_context(self):
        current = self.page_stack.currentWidget()
        context = getattr(current, "project_context", "")
        other = sum(bool(getattr(page, "unsaved", False)) for page in set(self._standard_pages.values()) if page is not current)
        if other:
            context += ("　" if context else "") + f"后台有 {other} 个年度项目未保存"
        self.project_context.setText(context)
        self.project_context.setVisible(bool(context))
        window = self.window()
        if window is not self:
            if not hasattr(self, "_base_title"):
                self._base_title = window.windowTitle()
            window.setWindowTitle(f"{context} — {self._base_title}" if context else self._base_title)

    def _show_route(self, route: AppRoute) -> None:
        previous_route = self._visible_route
        if previous_route is not None and previous_route is not route:
            self._scroll_positions[previous_route] = self.main_scroll_area.verticalScrollBar().value()
            if previous_route in (AppRoute.NEW_ACCOUNTING, AppRoute.EXCEL_IMPORT):
                self._invalidate_project_views()
        page = self._ensure_page(route)
        choices = self._standard_choices(route) if route in _STANDARD_ROUTES and self._custom_page_factory is None else ()
        self.standard_selector.clear()
        selected_identity = self.selected_standard_id, self.selected_standard_version
        for index, item in enumerate(choices):
            self.standard_selector.addItem(self._standard_choice_label(item), item.standard_id)
            self.standard_selector.setItemData(index, item.version, Qt.ItemDataRole.UserRole + 1)
            if item.identity == selected_identity:
                self.standard_selector.setCurrentIndex(index)
        self.standard_toolbar.setVisible(len(choices) > 1)
        background = HOME_CANVAS_GRADIENT if route is AppRoute.HOME else PAGE_BACKGROUND
        self.scroll_host.set_background(background)
        if route is AppRoute.SETTINGS and previous_route is not AppRoute.SETTINGS:
            self._settings_from_home = previous_route is AppRoute.HOME
        self._sidebar.setVisible(route is not AppRoute.HOME and not (
            route is AppRoute.SETTINGS and self._settings_from_home))
        if route is AppRoute.SETTINGS:
            back = getattr(page, "home_back_button", None)
            if back is not None:
                back.setVisible(self._settings_from_home)
        self.page_stack.setCurrentWidget(page)
        self._refresh_project_context()
        self._visible_route = route
        if previous_route is AppRoute.FACTORS and route is not AppRoute.FACTORS:
            set_context = getattr(self._pages.get(AppRoute.FACTORS), "set_context", None)
            if callable(set_context):
                set_context(None)
        for item_route, button in self._navigation_buttons.items():
            is_active = item_route is route
            button.setChecked(is_active)
            button.setIcon(self._navigation_icon(item_route, is_active))
        refresh = getattr(page, "refresh_if_dirty", None)
        if callable(refresh):
            refresh()
        self._pending_route_scroll_restore = True
        self.update_content_geometry()
        self._restore_content_scroll_position(route)

    def _restore_content_scroll_position(self, route: AppRoute | None = None) -> None:
        if not hasattr(self, "main_scroll_area"):
            return
        active_route = route or self._visible_route
        if active_route is None:
            return
        scrollbar = self.main_scroll_area.verticalScrollBar()
        target = self._scroll_positions.get(active_route, scrollbar.minimum())
        scrollbar.setValue(max(scrollbar.minimum(), min(target, scrollbar.maximum())))

    def update_content_geometry(self) -> None:
        if not hasattr(self, "page_stack"):
            return
        self._apply_content_geometry()
        if self._content_geometry_refresh_pending:
            return
        self._content_geometry_refresh_pending = True
        QTimer.singleShot(0, self, self._settle_content_geometry)

    def _settle_content_geometry(self) -> None:
        """Coalesce layout settling and restore the active route's scroll position."""

        self._content_geometry_refresh_pending = False
        self._apply_content_geometry()
        if self._pending_route_scroll_restore:
            self._pending_route_scroll_restore = False
            self._restore_content_scroll_position()
            if self._visible_route is AppRoute.EXCEL_IMPORT:
                focus_import = getattr(self.page_stack.currentWidget(), "focus_workbook_import", None)
                if callable(focus_import):
                    focus_import()

    def _apply_content_geometry(self) -> None:
        if not hasattr(self, "page_stack"):
            return
        available_width = max(0, self.main_scroll_area.viewport().width())
        current_route = self.router.current_route
        content_max_width = (
            HOME_CONTENT_MAX_WIDTH
            if current_route is AppRoute.HOME
            else MAIN_CONTENT_MAX_WIDTH + 2 * responsive_page_margin(available_width)
        )
        content_width = min(content_max_width, available_width)
        self.page_stack.setFixedWidth(content_width)
        route = self.router.current_route
        page = self.page_stack.currentWidget()
        setter = getattr(page, "set_page_margin", None)
        if setter is not None:
            if route is AppRoute.HOME:
                margin = (
                    COMPACT_HOME_PAGE_SIDE_MARGIN
                    if self.width() <= 1240
                    else HOME_PAGE_SIDE_MARGIN
                )
            else:
                margin = responsive_page_margin(available_width)
            setter(margin)
        available_height = max(0, self.main_scroll_area.viewport().height())
        self.page_stack.setMinimumHeight(available_height)
        self.page_stack.adjustSize()
        content_height = max(available_height, self.page_stack.sizeHint().height())
        self.scroll_host.setFixedHeight(content_height)

    def resizeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().resizeEvent(event)
        self.update_content_geometry()
