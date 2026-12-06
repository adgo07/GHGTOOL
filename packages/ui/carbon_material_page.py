"""Desktop page for hand-entered GB/T 32151.34 calculations."""

from __future__ import annotations

import logging
from dataclasses import replace
from decimal import Decimal, InvalidOperation
from weakref import ref

from PySide6.QtCore import QDate, QEvent, QSignalBlocker, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QApplication,
    QAbstractSpinBox,
    QComboBox,
    QLineEdit,
    QTreeWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
    QScrollArea,
    QDateEdit,
)
from shiboken6 import isValid

from packages.application.carbon_accounting import (
    CarbonAccountingUseCase,
    resolve_formal_record_repository,
    RecordPersistenceError,
    create_g06_parameter_resolver,
)
from packages.application.catalog_queries import CatalogQueryService
from packages.application.enterprise_history import list_enterprise_name_candidates
from packages.application.project_workspaces import (
    ProjectRecordAssociationError,
    ProjectWorkspaceService,
)
from packages.application.reporting.software_supplement import software_supplement_summary
from packages.application.catalog_parameter_queries import CatalogParameterQueries
from packages.core import DomainValidationError
from packages.core.models import RecordStatus
from packages.core.repositories import RecordRepository
from packages.standards.carbon_material import (
    STANDARD_ID,
    STANDARD_VERSION,
    CarbonMaterialCalculator,
    EmissionSourceStatus,
)
from packages.ui.dialogs import InputDialog as QInputDialog, MessageBox as QMessageBox

from .carbon_material_energy import _AccountingEnergy
from .carbon_material_feedback import _AccountingFeedback
from .carbon_material_form_fields import (
    _C2_CARBONATES as _C2_CARBONATES,
    _display_compact_decimal as _display_compact_decimal,
)
from .carbon_material_form_fields import _enum, _display_amount
from .carbon_material_fuel import _FuelRow
from .carbon_material_fuel_controls import _AccountingFuelControls
from .carbon_material_input import _AccountingInput
from .carbon_material_process_controls import _AccountingProcessControls
from .carbon_material_projects import _AccountingProjects
from .carbon_material_row_widgets import _ElectricityRow, _UnifiedEnergyRow
from .carbon_material_sections import _AccountingSections
from .carbon_material_state import _AccountingFormState
from .field_specs import SOURCE_LABELS
from .page_base import BasePage
from .project_feedback import project_association_notice
from .report_export import export_saved_record_report
from .source_cards import SourceCard, SourceHeaderSwitch
from .view_models import AppRoute


_LOGGER = logging.getLogger(__name__)
_ACCOUNTING_WHEEL_EVENT = QEvent.Type.Wheel


class CarbonMaterialAccountingPage(
    _AccountingSections,
    _AccountingFormState,
    _AccountingProjects,
    _AccountingEnergy,
    _AccountingFuelControls,
    _AccountingProcessControls,
    _AccountingInput,
    _AccountingFeedback,
    BasePage,
):
    """Long, scrollable G06 work sheet for the only implemented industry standard."""

    record_created = Signal(str)
    record_requested = Signal(str)
    canonical_project_requested = Signal(str)
    factor_library_requested = Signal(object, object)

    def __init__(
        self,
        catalog_service: CatalogQueryService | None = None,
        calculator: CarbonMaterialCalculator | None = None,
        record_repository: RecordRepository | None = None,
        standard_id: str = STANDARD_ID,
        project_service: ProjectWorkspaceService | None = None,
        parent: QWidget | None = None,
        calculation_use_case: CarbonAccountingUseCase | None = None,
        standard_version: str | None = None,
    ) -> None:
        super().__init__(AppRoute.NEW_ACCOUNTING, parent)
        self.catalog_service = catalog_service or CatalogQueryService.empty()
        self.project_service = project_service
        self.calculation_use_case = calculation_use_case
        self.record_repository = resolve_formal_record_repository(calculation_use_case, record_repository)
        use_case_calculator = getattr(calculation_use_case, "calculator", None)
        parameter_calculator = use_case_calculator or calculator
        resolver = (
            parameter_calculator.parameter_resolver
            if isinstance(parameter_calculator, CarbonMaterialCalculator)
            else getattr(parameter_calculator, "parameter_resolver", None)
        )
        if resolver is None and calculator is None and calculation_use_case is None:
            try:
                resolver = create_g06_parameter_resolver(self.catalog_service.repository)
            except (AttributeError, KeyError, TypeError, ValueError):
                resolver = None
        self._parameter_resolver = resolver
        try:
            self._uat03_parameter_queries = CatalogParameterQueries(self.catalog_service, resolver) if resolver is not None else None
        except (AttributeError, KeyError, TypeError, ValueError):
            _LOGGER.warning("UAT03 catalog parameter choices are unavailable", exc_info=True)
            self._uat03_parameter_queries = None
        standard_implementation_date = self.catalog_service.standard_implementation_date(standard_id)
        if use_case_calculator is not None:
            calculator = use_case_calculator
        elif calculator is None:
            catalog_version = self.catalog_service.standard_version(standard_id)
            calculator = CarbonMaterialCalculator(
                parameter_resolver=resolver,
                standard_version=catalog_version or STANDARD_VERSION,
                standard_implementation_date=standard_implementation_date,
                reference_data_identity_provider=self.catalog_service.reference_data_identity,
            )
        self.calculator = calculator
        self.standard_id = standard_id
        self.standard_version = standard_version or getattr(calculator, 'standard_version', None) or STANDARD_VERSION
        self._calculation_index = 0
        self._latest_record_id: str | None = None
        self._latest_record = None
        self._latest_record_fingerprint: str | None = None
        self._electricity_rows: list[_ElectricityRow] = []
        self._electricity_row_serial = 0
        self._energy_rows: list[_UnifiedEnergyRow] = []
        self._energy_family_rows: dict[str, list[_UnifiedEnergyRow]] = {"electricity": [], "heat": []}
        self._energy_row_serial = 0
        self._unified_energy_cards: dict[str, QWidget] = {}
        self._unified_energy_rows_layouts: dict[str, QVBoxLayout] = {}
        self._fuel_rows: list[_FuelRow] = []
        self._fuel_row_serial = 0
        self._process_rows: dict[str, list[dict[str, object]]] = {
            key: [] for key in ("calcination", "baking", "graphitization", "fume", "fgd")
        }
        self._process_row_serials = {key: 0 for key in self._process_rows}
        self._process_rows_layout: dict[str, QVBoxLayout] = {}
        self._process_sections: dict[str, tuple[str, tuple[str, ...]]] = {}
        self._output_electricity_row_serial = 0
        self._output_electricity_rows: list[dict[str, object]] = []
        self._heat_row_serials = {"heat": 1, "exported_heat": 1}
        self._heat_rows: dict[str, list[dict[str, object]]] = {"heat": [], "exported_heat": []}
        self._source_statuses: dict[str, QComboBox] = {}
        self._source_cards: dict[str, SourceCard] = {}
        self._source_header_buttons: dict[str, list[SourceHeaderSwitch]] = {}
        self._source_toggle_groups: tuple[tuple[str, str, tuple[str, ...]], ...] = (
            ("fuel", SOURCE_LABELS["CAR-SRC-FUEL-001"], ("CAR-SRC-FUEL-001",)),
            ("calcination", SOURCE_LABELS["CAR-SRC-CALCINATION-001"], ("CAR-SRC-CALCINATION-001",)),
            ("baking", SOURCE_LABELS["CAR-SRC-BAKING-001"], ("CAR-SRC-BAKING-001",)),
            ("graphitization", SOURCE_LABELS["CAR-SRC-GRAPHITIZATION-001"], ("CAR-SRC-GRAPHITIZATION-001",)),
            ("fume", SOURCE_LABELS["CAR-SRC-FUME-INCINERATION-001"], ("CAR-SRC-FUME-INCINERATION-001",)),
            ("fgd", SOURCE_LABELS["CAR-SRC-FGD-001"], ("CAR-SRC-FGD-001",)),
            ("electricity", "购入/输出电力", ("CAR-SRC-PURCHASED-ELECTRICITY-001", "CAR-SRC-EXPORTED-ELECTRICITY-001")),
            ("heat", "购入/输出热力/动力", ("CAR-SRC-PURCHASED-HEAT-001", "CAR-SRC-EXPORTED-HEAT-001")),
        )
        self._advanced_process_buttons: list[QPushButton] = []
        self._fields: dict[str, QLineEdit] = {}
        self._material_controls: dict[str, dict[str, QWidget]] = {}
        self._heat_factor_records = {}
        # Presentation-only feedback from the existing G05/Domain paths.
        # These caches never become part of CarbonMaterialInput or persistence.
        self._electricity_resolution_states: dict[str, str] = {}
        self._known_source_errors: set[str] = set()
        self._validation_count_override: tuple[int, int] | None = None
        self._calculation_has_result = False
        self._stale_result_notice = False
        self._workspace = ProjectWorkspaceService.new_workspace(
            standard_id=self.standard_id, standard_version=self.standard_version,
        )
        self._active_unit_index = 0
        self._project_dirty = False
        self._project_read_only = False
        self._restoring_workspace = False
        self._geometry_refresh_pending = False
        self._application_event_filter_installed = False
        self._build_page()
        for combo in self.findChildren(QComboBox):
            self._mark_search_combo_input(combo)
        self._default_form_state = self._capture_form_state()
        self._input_dirty = False
        self._project_dirty = False
        self._install_dirty_tracking()

    def showEvent(self, event: QEvent) -> None:  # type: ignore[override]
        super().showEvent(event)
        application = QApplication.instance()
        if application is not None and not self._application_event_filter_installed:
            application.installEventFilter(self)
            self._application_event_filter_installed = True

    def hideEvent(self, event: QEvent) -> None:  # type: ignore[override]
        application = QApplication.instance()
        if application is not None and self._application_event_filter_installed:
            application.removeEventFilter(self)
            self._application_event_filter_installed = False
        super().hideEvent(event)

    def eventFilter(self, watched: object, event: QEvent) -> bool:  # type: ignore[override]
        """Open selectors from their input area and keep the page wheel-scrollable."""

        # QWidget's default filter returns False. Avoid ancestry traversal and
        # a Python/C++ delegate round trip for the many unrelated layout/paint
        # events; this filter handles only wheel events while the page is shown.
        if event.type() != _ACCOUNTING_WHEEL_EVENT:
            return False
        if not isinstance(watched, QWidget) or not self.isAncestorOf(watched):
            return False
        control = watched
        while control is not None and control is not self:
            if isinstance(control, (QComboBox, QAbstractSpinBox)):
                break
            control = control.parentWidget()
        if control is None or control is self or not self.isAncestorOf(control):
            return super().eventFilter(watched, event)
        if isinstance(control, QComboBox) and control.view().isVisible():
            return super().eventFilter(watched, event)
        if isinstance(control, QDateEdit) and control.calendarWidget().isVisible():
            return super().eventFilter(watched, event)
        scroll_area = self.window().findChild(QScrollArea, "mainScrollArea")
        if scroll_area is None:
            return super().eventFilter(watched, event)
        delta = event.pixelDelta().y() or event.angleDelta().y() / 120 * 3 * scroll_area.verticalScrollBar().singleStep()
        scrollbar = scroll_area.verticalScrollBar()
        scrollbar.setValue(scrollbar.value() - round(delta))
        event.accept()
        return True

    def _schedule_layout_refresh(self) -> None:
        if self._geometry_refresh_pending:
            return
        self._geometry_refresh_pending = True
        QTimer.singleShot(0, self, self._refresh_content_geometry)

    def _refresh_content_geometry(self) -> None:
        self._geometry_refresh_pending = False
        layout = self.layout()
        if layout is not None:
            layout.invalidate()
            layout.activate()
        # The page stack owns our size. Resizing the page independently
        # briefly reflows the editor at an intermediate width.
        self.updateGeometry()
        central = getattr(self.window(), "centralWidget", None)
        shell = central() if callable(central) else None
        refresh = getattr(shell, "update_content_geometry", None)
        if callable(refresh):
            refresh()

    @staticmethod
    def _mark_search_combo_input(combo: QComboBox) -> None:
        if not combo.isEditable():
            return
        line_edit = combo.lineEdit()
        if line_edit is not None:
            line_edit.setProperty("openComboPopupOnClick", False)

    def _refresh_enterprise_candidates(self) -> None:
        combo = getattr(self, "enterprise_name", None)
        if not isinstance(combo, QComboBox):
            return
        current = combo.currentText()
        candidates = list_enterprise_name_candidates(self.record_repository, self.project_service)
        blocker = QSignalBlocker(combo)
        line_blocker = QSignalBlocker(combo.lineEdit())
        QComboBox.clear(combo)
        combo.addItems(candidates)
        combo.setEditText(current)
        if combo.completer() is not None:
            combo.completer().setFilterMode(Qt.MatchFlag.MatchContains)
            combo.completer().setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        del line_blocker
        del blocker

    def _toggle_result_line_details(self) -> None:
        visible = not self.result_line_details.isVisible()
        self.result_line_details.setVisible(visible)
        self.view_breakdown_button.setText("收起分项结果" if visible else "查看分项结果")

    def _open_latest_record(self) -> None:
        record_id = self._latest_record_id
        if record_id:
            self.record_requested.emit(record_id)

    def _record_for_report(self):
        record = self._latest_record
        if record is not None and getattr(record, "record_id", None) == self._latest_record_id:
            return record
        record_id = self._latest_record_id
        getter = getattr(self.record_repository, "get", None)
        if record_id and callable(getter):
            try:
                return getter(record_id)
            except Exception:
                _LOGGER.warning("Unable to load the saved record for report export", exc_info=True)
        return None

    def _sync_report_export_gate(self) -> None:
        button = getattr(self, "export_report_button", None)
        if button is None:
            return
        record = self._record_for_report()
        current = self._current_business_fingerprint() if record is not None else None
        fresh = bool(
            self._calculation_has_result
            and not self._stale_result_notice
            and record is not None
            and current is not None
            and self._latest_record_fingerprint is not None
            and current == self._latest_record_fingerprint
        )
        button.setEnabled(fresh)

    def _export_latest_record_report(self) -> None:
        self._sync_report_export_gate()
        if not self.export_report_button.isEnabled():
            return
        record = self._record_for_report()
        if record is not None:
            export_saved_record_report(self, self.record_repository, record)

    def _scroll_to_widget(self, widget: QWidget, *, focus: bool = False) -> None:
        self._scroll_request_generation = getattr(self, "_scroll_request_generation", 0) + 1
        generation = self._scroll_request_generation
        if not isValid(widget):
            return
        ancestor = widget.parentWidget()
        while ancestor is not None:
            disclosure = getattr(ancestor, "_disclosure_button", None)
            if isinstance(disclosure, QPushButton) and disclosure.isCheckable():
                disclosure.setChecked(True)
            ancestor = ancestor.parentWidget()
        if hasattr(self, "source_directory"):
            self.source_directory.reveal(widget)
        scroll_area = self.window().findChild(QScrollArea, "mainScrollArea")
        if scroll_area is None:
            if focus:
                widget.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        target_ref, scroll_ref = ref(widget), ref(scroll_area)
        directory = getattr(self, "source_directory", None)
        revision = getattr(directory, "_selection_revision", 0)
        owner = scroll_area.parentWidget()
        while owner is not None and not hasattr(owner, "_content_geometry_refresh_pending"):
            owner = owner.parentWidget()
        previous = None
        focused = False

        def reveal_frame(area, target, horizontal_margin, vertical_margin):
            area.ensureWidgetVisible(target, horizontal_margin, vertical_margin)
            viewport = area.viewport()
            rectangle = target.rect().translated(target.mapTo(viewport, target.rect().topLeft()))
            # Qt can expose only a line edit's cursor rectangle. Correct both
            # nested and outer scroll areas so the entire input frame fits.
            for bar, first, last, length, available, preferred in (
                (area.verticalScrollBar(), rectangle.top(), rectangle.bottom(), rectangle.height(), viewport.height(), vertical_margin),
                (area.horizontalScrollBar(), rectangle.left(), rectangle.right(), rectangle.width(), viewport.width(), horizontal_margin),
            ):
                if length <= available:
                    margin = min(preferred, max(0, (available - length) // 2))
                    if first < margin:
                        bar.setValue(bar.value() + first - margin)
                    elif last >= available - margin:
                        bar.setValue(bar.value() + last - available + margin + 1)

        def settle(turn: int = 0) -> None:
            nonlocal previous, focused
            target, scroll = target_ref(), scroll_ref()
            if (generation != self._scroll_request_generation or target is None or scroll is None
                    or not isValid(target) or not isValid(scroll) or not self.isVisible()
                    or (target is not self and not self.isAncestorOf(target))
                    or not target.isVisibleTo(self)):
                return
            if directory is not None and (not isValid(directory)
                    or revision != directory._selection_revision):
                return
            # Revealing a long source/disclosure posts layout and shell-range work.
            # Recheck in bounded event turns, then verify once after focus changes.
            # Compact source editors have their own clipped viewport. Reveal
            # the target there first, then position it in the outer page.
            ancestor = target.parentWidget()
            while ancestor is not None and ancestor is not scroll:
                if isinstance(ancestor, QScrollArea) and ancestor.widget() is not None:
                    reveal_frame(ancestor, target, 8, 16)
                ancestor = ancestor.parentWidget()
            reveal_frame(scroll, target, 16, 24)
            position = target.mapTo(scroll.widget(), target.rect().topLeft())
            viewport = scroll.viewport()
            geometry = (position.x(), position.y(), target.width(), target.height(),
                        scroll.verticalScrollBar().maximum(), scroll.widget().height(),
                        viewport.width(), viewport.height())
            rectangle = target.rect().translated(target.mapTo(viewport, target.rect().topLeft()))
            fits = (viewport.rect().contains(rectangle) if rectangle.width() <= viewport.width()
                    and rectangle.height() <= viewport.height() else viewport.rect().intersects(rectangle))
            pending = owner is not None and isValid(owner) and owner._content_geometry_refresh_pending
            ready = turn >= 3 and previous == geometry and fits and not pending
            previous = geometry
            if ready:
                if not focus or focused:
                    return
                target.setFocus(Qt.FocusReason.OtherFocusReason)
                focused = True
            if turn < 11:
                QTimer.singleShot(0, self, lambda: settle(turn + 1))

        QTimer.singleShot(0, self, settle)

    def _focus_validation_item(self, item: QTreeWidgetItem, _column: int = 0) -> None:
        target_name = item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(target_name, str):
            return
        source_id = item.data(0, Qt.ItemDataRole.UserRole + 1)
        card = self._source_cards.get(source_id) if isinstance(source_id, str) else None
        if card is not None:
            card.set_expanded(True)
        widget = self.findChild(QWidget, target_name)
        if widget is None and card is not None:
            widget = card
        if widget is not None:
            self._scroll_to_widget(widget, focus=True)

    def _focus_first_error(self) -> None:
        for index in range(self.validation_list.topLevelItemCount()):
            root = self.validation_list.topLevelItem(index)
            if root.data(0, Qt.ItemDataRole.UserRole + 2) != "必须修正":
                continue
            item = root
            while item.childCount():
                item = item.child(0)
            self._focus_validation_item(item)
            return
        self._scroll_to_widget(self.quality_card)

    def _acknowledge_out_of_scope_activities(self) -> None:
        # Historical callback: disclosure only, never clears enterprise declarations.
        self.scope_exclusion_notice.setVisible(False)

    def _refresh_external_controls(self):
        enabled = self.external_included.isChecked()
        self.external_amount.setEnabled(enabled)
        self.external_label.setEnabled(enabled)
        text = '勾选即声明同边界、同期且未重复计入；软件不审核外部计算。' if enabled else '未纳入；草稿保留但不参加合计。'
        if not self._external_state_recorded:
            text = '该历史项目未记录外部补充状态；不补造0或纳入决定。'
        self.external_state_hint.setText(text)

    def _on_external_include_changed(self, _checked):
        if not getattr(self, '_restoring_workspace', False):
            self._external_state_recorded = True
            self._mark_input_dirty()
        self._refresh_external_controls()

    def _on_external_draft_changed(self, _text):
        if not getattr(self, '_restoring_workspace', False):
            self._external_state_recorded = True
            self._mark_input_dirty()

    def _set_external_result(self, record_id):
        getter = getattr(self.record_repository, 'get_trace_snapshot', None)
        text = ''
        if record_id and callable(getter):
            text = software_supplement_summary(getter(record_id))
        self.external_result_summary.setText(text)
        self.external_result_summary.setVisible(bool(text))

    def _activate_source_group(self, group_id: str) -> None:
        group = next((item for item in self._source_toggle_groups if item[0] == group_id), None)
        if group is None:  # Software supplement has its own explicit declaration.
            return
        if not all(self._source_is_enabled(source_id) for source_id in group[2]):
            self._toggle_source_group(group_id)

    def _toggle_source_group(self, group_id: str) -> None:
        if self._project_read_only:
            return
        group = next((item for item in self._source_toggle_groups if item[0] == group_id), None)
        if group is None:
            return
        source_ids = group[2]
        current = [
            _enum(self._source_statuses[source_id].currentData(), EmissionSourceStatus) is EmissionSourceStatus.INVOLVED
            for source_id in source_ids if source_id in self._source_statuses
        ]
        # A partially restored legacy group is made consistently enabled by a
        # deliberate click; a fully enabled group is deliberately disabled.
        target_enabled = not bool(current) or not all(current)
        if target_enabled and hasattr(self, "source_directory"):
            self.source_directory.select(group_id)
        target = EmissionSourceStatus.INVOLVED if target_enabled else EmissionSourceStatus.NOT_INVOLVED
        for source_id in source_ids:
            combo = self._source_statuses.get(source_id)
            if combo is not None:
                index = combo.findData(target)
                if index >= 0:
                    combo.setCurrentIndex(index)
        self._mark_input_dirty()
        self._refresh_source_cards()

    def _refresh_source_group_states(self) -> None:
        for group_id, _label, source_ids in self._source_toggle_groups:
            states = [
                _enum(self._source_statuses[source_id].currentData(), EmissionSourceStatus) is EmissionSourceStatus.INVOLVED
                for source_id in source_ids if source_id in self._source_statuses
            ]
            enabled_count = sum(states)
            if enabled_count == len(states) and states:
                state = "已启用"
            elif enabled_count:
                state = "部分启用"
            elif any(_enum(self._source_statuses[source_id].currentData(), EmissionSourceStatus) is EmissionSourceStatus.UNCONFIRMED
                     for source_id in source_ids if source_id in self._source_statuses):
                state = "待确认"
            else:
                state = "未启用"
            if hasattr(self, "source_directory"):
                self.source_directory.set_state(group_id, state)
            for header_switch in self._source_header_buttons.get(group_id, ()):
                header_switch.set_source_state(state)

    def _on_period_choice_changed(self, index: int) -> None:
        is_custom = index == 13
        self.custom_period_row.setVisible(is_custom)
        self.custom_period_label.setVisible(is_custom)
        if 1 <= index <= 12:
            blocker = QSignalBlocker(self.period_month)
            self.period_month.setValue(index)
            del blocker
        self._refresh_heat_factor_details()
        self._refresh_fuel_defaults()
        self._refresh_energy_parameters()

    def _sync_period_choice_from_month(self, month: int) -> None:
        if 1 <= month <= 12:
            blocker = QSignalBlocker(self.period_type)
            self.period_type.setCurrentIndex(month)
            del blocker
            self.custom_period_row.setVisible(False)
            self.custom_period_label.setVisible(False)
        self._refresh_heat_factor_details()
        self._refresh_fuel_defaults()
        self._refresh_energy_parameters()

    def _install_dirty_tracking(self) -> None:
        for widget in self.findChildren(QWidget):
            if widget is self.saved_projects:
                # Choosing a destination project does not edit the current draft.
                continue
            if widget.objectName() in {"showProfessionalDetailsCheckBox", "compactSourceDirectory"}:
                continue
            self._wire_dirty_tracking(widget)

    def _mark_input_dirty(self, *_args: object) -> None:
        if self._restoring_workspace or self._project_read_only:
            return
        self._input_dirty = True
        self._project_dirty = True
        self._validation_count_override = None
        self._known_source_errors.clear()
        if hasattr(self, "validation_list"):
            self.validation_list.clear()
            self.quality_card.setVisible(False)
            for card in self._source_cards.values():
                card.check_result_label.clear()
        unit = self._unit()
        calculation_stale = unit.result_snapshot is None or self._calculation_result_is_stale(unit)
        self._stale_result_notice = calculation_stale and unit.result_snapshot is not None
        self._calculation_has_result = not calculation_stale
        if hasattr(self, "result_card") and calculation_stale:
            self.result_card.setVisible(False)
            self.result_line_details.setVisible(False)
            self.view_breakdown_button.setText("查看分项结果")
        elif hasattr(self, "result_card"):
            self.report_changes_status.setText("报告资料已修改，需重新计算生成正式记录才能固化这些变化。")
        if calculation_stale and hasattr(self, "report_changes_status"):
            self.report_changes_status.clear()
        self._sync_report_export_gate()
        self._refresh_unit_result_summary()
        self._refresh_live_feedback()

    def _reset_for_new_accounting(self) -> None:
        self._external_state_recorded = True
        self._external_known_facts = {}
        self.external_included.setChecked(False)
        self.external_amount.clear()
        self.external_label.clear()
        self._refresh_external_controls()
        self._material_execution_version = "MATERIAL_V2"
        self._fume_execution_version = "FUME_V2"
        self._fume_upgrade_original_state = None
        """Restore every G06 control to the initial new-accounting state."""

        self._calculation_index = 0
        self.enterprise_name.setText("")
        self._refresh_enterprise_candidates()
        self.period_type.setCurrentIndex(0)
        self.period_year.setValue(2025)
        self.period_month.setValue(1)
        self.period_start.setDate(QDate(2025, 1, 1))
        self.period_end.setDate(QDate(2025, 12, 31))
        self.boundary_confirmed.setChecked(True)
        self.other_activity_present.setChecked(False)
        self.transport_present.setChecked(False)
        for combo in self._source_statuses.values():
            combo.setCurrentIndex(0)
        # Remove stale secondary entries so the next form starts with one row.
        for row in tuple(self._fuel_rows[1:]):
            self._remove_fuel_row(row)
        for prefix, rows in self._process_rows.items():
            while len(rows) > 1:
                self._remove_process_row(prefix, str(rows[-1]["instance_id"]))
            for row in rows:
                flags = row.get("flags", {})
                if isinstance(flags, dict):
                    for flag in flags.values():
                        if isinstance(flag, QCheckBox):
                            flag.setChecked(False)
            if prefix == "fgd" and rows:
                components = rows[0].get("components", [])
                if isinstance(components, list):
                    while len(components) > 1:
                        self._remove_fgd_component(rows[0], str(components[-1]["component_id"]))
                    if not components:
                        self._add_fgd_component(rows[0])
        while len(self._output_electricity_rows) > 1:
            widget = self._output_electricity_rows[-1]["widget"]
            if isinstance(widget, QWidget):
                self._remove_output_electricity_row(widget)
        for prefix, rows in self._heat_rows.items():
            while len(rows) > 1:
                widget = rows[-1]["widget"]
                if isinstance(widget, QWidget):
                    self._remove_heat_row(prefix, widget)
        for widget in self._fields.values():
            if isinstance(widget, QLineEdit):
                widget.clear()
            elif isinstance(widget, QComboBox):
                widget.setCurrentIndex(0)
        for row in self._fuel_rows:
            row.lower_heating_value.clear()
            row.source_reference.clear()
            row.custom_name.clear()
            for combo in (row.lhv_source, row.carbon_source, row.oxidation_source):
                combo.setCurrentIndex(0)
            self._on_fuel_type_changed(row, initialize_defaults=True)
        for edit in (*self.reporting_fields.values(), *self.activity_evidence_fields.values(), *self.factor_evidence_fields.values()):
            edit.clear()
        self.report_data_toggle.setChecked(False)
        for check in (*self.activity_evidence_sources.values(), *self.factor_evidence_sources.values()):
            check.setChecked(False)
        for row in self._output_electricity_rows:
            row["id"].setText("exported-electricity-1")  # type: ignore[union-attr]
            row["factor"].setCurrentIndex(0)  # type: ignore[union-attr]
            row["measured"].clear()  # type: ignore[union-attr]
            row["source"].clear()  # type: ignore[union-attr]
        for prefix, rows in self._heat_rows.items():
            default_id = "heat-1" if prefix == "heat" else "exported-heat-1"
            for row in rows:
                row["id"].setText(default_id)  # type: ignore[union-attr]
                row["factor"].setCurrentIndex(0)  # type: ignore[union-attr]
                row["reason"].clear()  # type: ignore[union-attr]
                row["measured"].clear()  # type: ignore[union-attr]
                row["source"].clear()  # type: ignore[union-attr]
        for controls in self._material_controls.values():
            for key in ("mass_basis", "composition_basis", "normalized_basis", "fixed_carbon_component_kind", "volatile_matter_component_kind"):
                controls[key].setCurrentIndex(0)  # type: ignore[union-attr]
            controls["moisture_evidence"].setChecked(False)  # type: ignore[union-attr]
            controls["conversion_evidence"].setChecked(False)  # type: ignore[union-attr]
            controls["evidence_reference"].clear()  # type: ignore[union-attr]
        self._electricity_resolution_states.clear()
        self._known_source_errors.clear()
        self._validation_count_override = None
        self._calculation_has_result = False
        self._stale_result_notice = False
        self.heat_factor_selection_reason.clear()
        for row in tuple(self._electricity_rows):
            self._remove_electricity_row(row)
        self._add_electricity_row()
        self._restore_unified_energy_rows(self._default_form_state.get("energy_rows", []))
        self.custom_period_row.setVisible(False)
        self.custom_period_label.setVisible(False)
        self._refresh_heat_factor_details()
        self.validation_list.clear()
        self.quality_card.setVisible(False)
        self.result_card.setVisible(False)
        self._latest_record_id = None
        self._latest_record = None
        self._latest_record_fingerprint = None
        self.view_record_button.setEnabled(False)
        self.export_report_button.setEnabled(False)
        self.result_total.setText("未计算")
        self.result_status.setText("核算状态：尚未计算")
        self.report_qualification_status.setText("年度报告资格：尚未计算")
        self.report_changes_status.clear()
        self.result_breakdown.clear()
        self.result_line_details.clear()
        self.result_line_details.setVisible(False)
        self.view_breakdown_button.setText("查看分项结果")
        self.parameter_snapshot_summary.setText("尚未计算，暂无参数快照。")
        self.scope_exclusion_notice.hide()
        self._input_dirty = False
        self._refresh_live_feedback()

    def _run_calculation(self) -> None:
        if not self._can_write_project("计算排放量"):
            return
        self._stale_result_notice = False
        self.validation_list.clear()
        self._known_source_errors.clear()
        self._validation_count_override = None
        self._calculation_has_result = False
        self._latest_record_id = None
        self._latest_record = None
        self._latest_record_fingerprint = None
        self.view_record_button.setEnabled(False)
        self.export_report_button.setEnabled(False)
        self.result_card.setVisible(False)
        self.quality_card.setVisible(False)
        self.result_line_details.setVisible(False)
        self.view_breakdown_button.setText("查看分项结果")
        self.result_total.setText("未生成结果")
        self.result_status.setText("核算状态：尚未生成记录")
        for card in self._source_cards.values():
            card.check_result_label.clear()
        self._refresh_source_cards()
        technical_lines: list[str] = []
        if self.calculation_use_case is None:
            self._show_formal_calculation_error(
                "正式核算服务尚未配置，无法计算并保存核算记录。"
            )
            return
        try:
            outcome = self.calculation_use_case.calculate(self._input())
        except RecordPersistenceError as exc:
            _LOGGER.exception("Formal carbon-accounting record persistence failed: %s", exc)
            self._show_formal_calculation_error("无法写入核算记录。请检查记录数据位置是否可写后重试。")
            return
        except (DomainValidationError, InvalidOperation, ValueError) as exc:
            raw_message = str(exc)
            _LOGGER.error("Carbon-material calculation input validation failed: %s", raw_message)
            message = (
                self._sanitize_business_message(raw_message) if isinstance(exc, DomainValidationError)
                else "核算输入格式无效。请检查核算期间和已录入的数值。"
            )
            root = self._validation_root("必须修正")
            source = self._validation_child(root, "核算信息", ("source", "general"))
            source.addChild(QTreeWidgetItem([message]))
            self._update_validation_root_labels()
            self.validation_list.expandAll()
            self.quality_card.setVisible(True)
            self._validation_count_override = (1, 0)
            self._refresh_live_feedback()
            self._schedule_layout_refresh()
            QTimer.singleShot(0, self, self._focus_first_error)
            return
        self._known_source_errors = self._source_ids_for_domain_errors(outcome.problems)
        error_count = 0
        reminder_count = 0
        source_problem_counts: dict[str, int] = {}
        for problem in outcome.problems:
            self._add_validation_problem(problem, technical_lines)
            level = str(getattr(getattr(problem, "level", None), "value", "ERROR"))
            if level == "ERROR":
                error_count += 1
            elif level in {"WARNING", "INFO"}:
                reminder_count += 1
            source_id = self._source_id_for_problem_field(getattr(problem, "field_id", None))
            if source_id is not None:
                source_problem_counts[source_id] = source_problem_counts.get(source_id, 0) + 1
        if technical_lines:
            _LOGGER.warning("Carbon-material calculation validation: %s", " | ".join(technical_lines))
        self.quality_card.setVisible(bool(outcome.problems))
        self._validation_count_override = (error_count, reminder_count)
        self._refresh_source_cards()
        for source_id, card in self._source_cards.items():
            count = source_problem_counts.get(source_id, 0)
            card.check_result_label.setText(f"{count} 项待处理" if count else "")
        if outcome.result is None or outcome.blocked:
            self.result_total.setText("未生成结果")
            self.result_status.setText("核算状态：请按上方问题修正后重新计算")
            self.quality_card.setVisible(True)
            if self.validation_list.topLevelItemCount():
                self.validation_list.expandAll()
            self._refresh_live_feedback()
            self._schedule_layout_refresh()
            QTimer.singleShot(0, self, self._focus_first_error)
            return
        if outcome.record is None:
            self._show_formal_calculation_error(
                "未能保存核算记录：当前正式核算服务未返回已保存的核算记录。"
            )
            return
        self._calculation_has_result = True
        self.result_card.setVisible(True)
        self._set_external_result(outcome.record.record_id)
        self.result_total.setText(
            f"温室气体排放总量：{_display_amount(outcome.result.total_amount, outcome.result.total_unit)}"
        )
        by_id = {line.line_id: line.amount for line in outcome.result.lines}
        status_label = (
            "已完成（含提醒）"
            if outcome.record is not None and outcome.record.status is RecordStatus.COMPLETED_WITH_WARNINGS
            else "已完成"
            if outcome.record is not None
            else "已计算但存在需要处理的问题"
        )
        self.result_status.setText(f"核算状态：{status_label}")
        qualification = outcome.report_qualification
        qualification_text = (
            ("符合年度报告周期要求。" if qualification.eligible else "不符合年度报告周期要求。")
            + qualification.message
            if qualification is not None else "历史信息未保存。"
        )
        self.report_qualification_status.setText(
            "年度报告资格：" + qualification_text
        )
        self.report_changes_status.clear()
        self.result_breakdown.setText(
            f"直接排放量：{_display_amount(by_id.get('CAR-FLD-DIRECT-RESULT', Decimal('0')), outcome.result.total_unit)}；"
            f"购入/输出能源对应的净间接排放量：{_display_amount(by_id.get('CAR-FLD-INDIRECT-RESULT', Decimal('0')), outcome.result.total_unit)}；"
            f"记录：{'已生成不可编辑核算记录' if outcome.record is not None else '未生成记录'}\n"
            "需要查看标准报告资料时，可打开正式核算记录。"
        )
        line_details = []
        for line in outcome.result.lines:
            if line.line_id in {
                "CAR-FLD-DIRECT-RESULT",
                "CAR-FLD-INDIRECT-RESULT",
                "CAR-FLD-TOTAL-RESULT",
            }:
                continue
            source_label = SOURCE_LABELS.get(line.emission_source_id, "其他排放源")
            line_details.append(f"{source_label}：{_display_amount(line.amount, line.unit)}")
        for trace in outcome.traces:
            if trace.formula_id not in {"CAR-FML-PURCHASED-HEAT-001", "CAR-FML-EXPORTED-HEAT-001"}:
                continue
            provenance = dict(trace.provenance)
            used = provenance.get("enthalpy_used_kj_per_kg")
            if used is None:
                continue
            source_label = "购入热力" if trace.formula_id == "CAR-FML-PURCHASED-HEAT-001" else "输出热力"
            used_display = self.calculator.policy.format_for_display(used, 1)
            table = provenance.get("table", "C.4/C.5")
            source = provenance.get("enthalpy_source", "标准表自动确定")
            if source == "用户手动填写":
                description = f"来源：用户手动填写；本次按您填写的 {used_display} kJ/kg 计算。"
                reference = provenance.get("automatic_reference_enthalpy_kj_per_kg")
                if reference is not None:
                    description += f"按当前蒸汽状态依据附录 {table} 计算的参考值为 {self.calculator.policy.format_for_display(reference, 1)} kJ/kg。"
            else:
                description = f"来源：根据 GB/T 32151.34—2024 附录 {table} 自动确定。"
            line_details.append(f"{source_label}蒸汽焓值：{used_display} kJ/kg；{description}")
            warnings = [
                problem.message for problem in outcome.problems
                if problem.code == "CAR-VAL-STEAM-MANUAL-DEVIATION"
                and isinstance(problem.field_id, str)
                and trace.trace_id in problem.field_id
            ]
            line_details.extend(f"提醒：{message}" for message in warnings)
        self.result_line_details.setText(
            "分项结果：\n" + "\n".join(line_details) if line_details else "分项结果：本次没有单独排放源明细。"
        )
        self.parameter_snapshot_summary.setText(f"已形成 {len(outcome.parameter_snapshots)} 条参数快照（只读）。")
        if outcome.record is not None:
            self._input_dirty = False
            self._latest_record_id = outcome.record.record_id
            self._latest_record = outcome.record
            self._latest_record_fingerprint = self._fingerprint_business_input(outcome.input)
            self.view_record_button.setEnabled(True)
            self._refresh_enterprise_candidates()
            self._sync_report_export_gate()
            self.record_created.emit(outcome.record.record_id)
        trace_lines = [
            f"{trace.formula_id}：{trace.substitution} = {_display_amount(trace.amount, 'tCO2')}"
            for trace in outcome.traces
        ]
        if outcome.record is not None:
            fingerprint = self._fingerprint_business_input(outcome.input)
            calculation_fingerprint = self._fingerprint_business_input(outcome.input, scope="calculation")
            reporting_fingerprint = self._fingerprint_business_input(outcome.input, scope="reporting")
            active = self._unit_with_current_draft(self._unit())
            result_snapshot = {
                "total": str(outcome.result.total_amount),
                "total_display": _display_amount(outcome.result.total_amount, outcome.result.total_unit),
                "status_label": status_label,
                "breakdown": self.result_breakdown.text(),
                "line_details": self.result_line_details.text(),
                "trace_details": "\n".join(trace_lines) if trace_lines else "无可展示计算过程。",
                "parameter_snapshot_summary": self.parameter_snapshot_summary.text(),
                "record_id": outcome.record.record_id,
                "report_qualification": qualification_text,
                "calculation_fingerprint": calculation_fingerprint,
                "reporting_fingerprint": reporting_fingerprint,
            }
            units = list(self._workspace.units)
            units[self._active_unit_index] = active
            self._workspace = ProjectWorkspaceService.with_record_link(
                replace(self._workspace, units=tuple(units)), active.unit_id, outcome.record.record_id,
                result_snapshot=result_snapshot, input_fingerprint=fingerprint,
            )
            updated_unit = self._unit()
            self._project_dirty = True
            self._refresh_unit_result_summary()
            if self.project_service is not None:
                try:
                    association_workspace = self._workspace_for_record_link(updated_unit)
                    persisted = self.project_service.save_after_record(
                        association_workspace, outcome.record.record_id,
                    )
                except Exception as error:
                    _LOGGER.exception("Unable to complete project association for a saved record")
                    status, guidance = project_association_notice(error, editor_can_save=True)
                    if isinstance(error, ProjectRecordAssociationError) and error.persisted_workspace is not None:
                        if self._adopt_project_link_revision(error.persisted_workspace):
                            guidance += "项目已在其他位置更新，请重新打开已保存版本后再修改。"
                    self.project_save_status.setText(status)
                    QMessageBox.critical(self, "核算记录关联失败", f"{status}\n\n{guidance}")
                else:
                    if self._adopt_project_link_revision(persisted):
                        self.project_save_status.setText(
                            "核算记录已生成并关联到当前核算单元。项目已在其他位置更新，请重新打开已保存版本后再修改。"
                        )
                    else:
                        self.project_save_status.setText(
                            "核算记录已生成并关联到当前核算单元。"
                            + ("其他未保存的项目修改仍需点击“保存项目”。" if self._project_dirty else "")
                        )
                    self._refresh_saved_projects()
            else:
                self.project_save_status.setText("核算记录已生成；当前项目未配置持久化服务。")
            self._refresh_unit_result_summary()
        QTimer.singleShot(0, self, lambda: self._scroll_to_widget(self.result_card))
        self._refresh_live_feedback()
        self._schedule_layout_refresh()

    def _show_formal_calculation_error(self, message: str) -> None:
        """Show a workflow or persistence failure without presenting a result."""

        root = self._validation_root("未能保存核算记录")
        section = self._validation_child(root, "核算记录", ("record", "persistence"))
        section.addChild(QTreeWidgetItem([self._sanitize_business_message(message)]))
        self._update_validation_root_labels()
        self.validation_list.expandAll()
        self.result_total.setText("未生成结果")
        self.result_status.setText("核算状态：未能保存核算记录")
        self.project_save_status.setText("未建立新的项目关联。")
        self.quality_card.setVisible(True)
        self._validation_count_override = (1, 0)
        self._refresh_live_feedback()
        self._schedule_layout_refresh()


NewAccountingPage = CarbonMaterialAccountingPage


__all__ = ["CarbonMaterialAccountingPage", "NewAccountingPage"]
