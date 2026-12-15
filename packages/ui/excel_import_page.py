"""Workbook preview, import and formal record actions."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Mapping
from dataclasses import fields, is_dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QSignalBlocker, Qt, Signal, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QScrollArea,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QToolButton,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from packages.application.canonical_input_codec import encode_canonical_input
from packages.application.catalog_queries import CatalogQueryService
from packages.application.factor_library_context import FactorLibraryContext
from packages.application.formal_accounting import (
    FormalCalculation,
    RecordPersistenceError,
    resolve_formal_record_repository,
)
from packages.application.project_workspaces import (
    AccountingUnitWorkspace,
    ProjectRecordAssociationError,
    ProjectWorkspace,
    ProjectWorkspaceReadOnlyError,
    ProjectWorkspaceRepositoryError,
    ProjectWorkspaceService,
)
from packages.core.models import AccountingPeriod, PeriodType
from packages.core.repositories import RecordRepository
from packages.excel.ingress import WorkbookFatalError
from packages.ui.dialogs import MessageBox as QMessageBox

from .excel_import_components import ExcelImportPreviewPanel
from .export_location import (
    EXPORT_PATH_OCCUPIED_MESSAGE,
    choose_export_path,
    confirm_export_overwrite,
    service_for_parent,
    show_export_success,
    template_export_filename,
)
from .page_base import BasePage
from .project_feedback import (
    ProjectRecoveryNotice,
    assert_project_writable,
    project_association_notice,
    project_recovery_ids,
    workspace_revision_merged,
)
from .record_presentation import format_amount
from .view_models import AppRoute


_LOGGER = logging.getLogger(__name__)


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
        self._pending_preview = False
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

    def confirm_project_close(self) -> bool:
        if not self._pending_preview:
            return True
        buttons = QMessageBox.StandardButton
        return QMessageBox.question(
            self, "导入预览尚未保存",
            f"放弃“{self._chosen_workbook_path.name}”的未保存预览和导入设置？原工作簿不会改变。",
            buttons.Discard | buttons.Cancel, buttons.Cancel,
            button_texts={buttons.Discard: "放弃预览", buttons.Cancel: "返回"},
        ) == buttons.Discard

    def _reveal_preview(self):
        if not self.isVisible():
            return
        summary = self.preview_panel.summary
        summary.setFocus(Qt.FocusReason.OtherFocusReason)
        area = self.parentWidget()
        while area and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area:
            area.ensureWidgetVisible(summary, 0, 64)

    def _select_workbook(self, path: Path) -> None:
        if not self.confirm_project_close():
            return
        self._pending_preview = False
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

        self._pending_preview = True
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

        QTimer.singleShot(0, self, self._reveal_preview)

    def _show_preview_failure(self, path: Path, message: str) -> None:
        QTimer.singleShot(0, self, self._reveal_preview)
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

    @classmethod
    def _format_import_message(cls, message) -> str:
        display = cls._friendly_import_message(message.message)
        location = getattr(message, "location", None)
        field_label = getattr(message, "field_label", None)
        parts = [str(part) for part in (location, field_label) if part]
        if parts and not all(part in display for part in parts):
            return f"{' · '.join(parts)}：{display}"
        return display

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
        else:
            lines.append("状态：需要修正；该单元不会保存到项目。")
        if unit.errors:
            lines.append("\n需要修正")
            lines.extend(f"- {self._format_import_message(item)}" for item in unit.errors)
        if unit.warnings:
            lines.append("\n单元提醒")
            lines.extend(f"- {self._format_import_message(item)}" for item in unit.warnings)
        if self._preview_workbook_warnings:
            lines.append("\n工作簿提醒")
            lines.extend(
                f"- {self._format_import_message(item)}"
                for item in self._preview_workbook_warnings
            )
        self.preview_panel.set_details("\n".join(lines))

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
        self._pending_preview = False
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
        for workspace in workspaces:
            if self._workspace_matches(workspace) and self._supports_project_units(
                [unit for unit in workspace.units if unit.canonical_input is not None]
            ):
                suffix = "（待恢复，只读）" if workspace.project_id in recovery_ids else ""
                self.saved_projects.addItem(workspace.name + suffix, workspace.project_id)
        index = self.saved_projects.findData(previous)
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

        if not self.confirm_project_close():
            return False
        self._pending_preview = False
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
        self.calculate_button.setVisible(self._workspace is not None)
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
        from .business_page_style import InfoTip, surface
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
        self.preview_panel.summary.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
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
        saved_project_caption = QLabel("已保存项目", self.existing_project_panel)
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
