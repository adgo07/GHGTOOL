"""Handle accounting projects, units and saved results."""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from dataclasses import fields as dataclass_fields, is_dataclass, replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import Enum
from uuid import uuid4

from PySide6.QtCore import QSignalBlocker

from packages.application.project_workspaces import (
    AccountingUnitType,
    AccountingUnitWorkspace,
    ProjectWorkspaceConflictError,
    ProjectWorkspaceReadOnlyError,
    ProjectWorkspaceDataError,
    ProjectWorkspaceRepositoryError,
    ProjectWorkspace,
    ProjectWorkspaceService,
)
from packages.core import DomainValidationError
from packages.standards.carbon_material import PURCHASED_GREEN_REPORT_FIELDS
from packages.ui.dialogs import MessageBox as QMessageBox, InputDialog as QInputDialog

from .project_feedback import (
    assert_project_writable,
    project_recovery_ids,
    workspace_revision_merged,
)


_LOGGER = logging.getLogger(__name__)


class _AccountingProjects:
    def _unit(self) -> AccountingUnitWorkspace:
        return self._workspace.units[self._active_unit_index]

    def _refresh_unit_selector(self, selected_unit_id: str | None = None) -> None:
        blocker = QSignalBlocker(self.unit_selector)
        self.unit_selector.clear()
        for unit in self._workspace.units:
            label = {
                AccountingUnitType.WHOLE_SITE: "全厂",
                AccountingUnitType.PROCESS: "生产工序",
                AccountingUnitType.OTHER: "其他核算范围",
            }[unit.unit_type]
            self.unit_selector.addItem(f"{unit.name}（{label}）", unit.unit_id)
        target = selected_unit_id or self._workspace.active_unit_id
        index = self.unit_selector.findData(target)
        self.unit_selector.setCurrentIndex(max(0, index))
        self._active_unit_index = self.unit_selector.currentIndex()
        del blocker
        self._refresh_unit_result_summary()

    def invalidate_project_data(self) -> None:
        self._projects_dirty = True

    def refresh_if_dirty(self) -> None:
        if self._projects_dirty:
            self._refresh_saved_projects()

    def _refresh_saved_projects(self) -> bool:
        blocker = QSignalBlocker(self.saved_projects)
        current_id = self.saved_projects.currentData()
        self.saved_projects.clear()
        read_ok = True
        self._recovery_project_ids = set()
        if self.project_service is not None:
            try:
                workspaces = self.project_service.list_all()
                self._recovery_project_ids = project_recovery_ids(self.project_service)
            except (ProjectWorkspaceRepositoryError, OSError) as exc:
                self._show_project_store_error("读取已保存项目", exc)
                read_ok = False
                workspaces = ()
            for workspace in workspaces:
                if workspace.standard_identity == self._workspace.standard_identity:
                    suffix = "（待恢复，只读）" if workspace.project_id in self._recovery_project_ids else ""
                    self.saved_projects.addItem(workspace.name + suffix, workspace.project_id)
        index = self.saved_projects.findData(current_id)
        if index >= 0:
            self.saved_projects.setCurrentIndex(index)
        del blocker
        enabled = self.project_service is not None and self.saved_projects.count() > 0
        self.open_project_button.setEnabled(enabled)
        self._update_delete_project_button()
        if hasattr(self, "_project_input_sections") and read_ok:
            self._show_project_recovery()
        self._projects_dirty = not read_ok
        return read_ok

    def _update_delete_project_button(self) -> None:
        project_id = self.saved_projects.currentData()
        self.delete_project_button.setEnabled(bool(project_id) and project_id not in self._recovery_project_ids)

    def _show_project_recovery(self) -> None:
        self._project_read_only = self.project_recovery_notice.refresh(
            self.project_service, self._workspace.project_id, self._workspace.name,
        )
        self.start_project_button.setVisible(self._project_read_only)
        self.project_name.setReadOnly(self._project_read_only)
        for control in (
            *self._project_input_sections, self.save_project_button, self.calculate_button,
            self.quick_calculate_button, self.add_unit_button, self.rename_unit_button,
            self.delete_unit_button, self.manage_process_button,
        ):
            control.setEnabled(not self._project_read_only)
        self.source_directory.set_read_only(self._project_read_only)

    def _can_write_project(self, action: str, project_id: str | None = None) -> bool:
        target = project_id or self._workspace.project_id
        try:
            assert_project_writable(self.project_service, target)
        except ProjectWorkspaceReadOnlyError:
            if target == self._workspace.project_id:
                self._show_project_recovery()
            else:
                self._refresh_saved_projects()
            self.project_save_status.setText("项目有待恢复的核算记录关联，仅可查看。")
            return False
        except (ProjectWorkspaceRepositoryError, OSError) as exc:
            self._show_project_store_error(action, exc)
            return False
        return True

    def _show_project_store_error(self, action: str, error: Exception) -> None:
        _LOGGER.exception("Unable to access saved project data")
        if isinstance(error, ProjectWorkspaceDataError):
            reason = "已保存的项目数据格式异常。请从备份恢复项目数据。"
        elif isinstance(error, PermissionError):
            reason = "请检查项目数据文件的访问权限，然后重试。"
        else:
            reason = "请重试。若问题持续，请查看应用日志中的错误详情。"
        message = f"{action}失败。{reason}"
        self.project_save_status.setText(message)
        QMessageBox.critical(self, "核算项目数据无法使用", message)

    def _unit_with_current_draft(self, unit: AccountingUnitWorkspace) -> AccountingUnitWorkspace:
        state = self._capture_form_state()
        return replace(
            unit,
            form_state=state,
            portable_draft=self._capture_portable_draft(state),
        )

    def _workspace_with_current_form(self) -> ProjectWorkspace:
        units = list(self._workspace.units)
        units[self._active_unit_index] = self._unit_with_current_draft(units[self._active_unit_index])
        return replace(
            self._workspace,
            name=self.project_name.text().strip() or self._workspace.name,
            active_unit_id=units[self._active_unit_index].unit_id,
            units=tuple(units),
        )

    def _workspace_for_record_link(self, completed_unit: AccountingUnitWorkspace) -> ProjectWorkspace:
        """Build the smallest durable snapshot needed to recover one record link.

        Other units keep their last explicitly saved state. Unsaved input from
        unrelated units is deliberately not persisted by a successful calculation.
        """

        if self.project_service is None:
            return self._workspace
        persisted = self.project_service.get(self._workspace.project_id)
        if persisted is None:
            only_unit = replace(completed_unit, position=0)
            return replace(
                self._workspace,
                name=self.project_name.text().strip() or self._workspace.name,
                active_unit_id=only_unit.unit_id,
                units=(only_unit,),
            )
        units = list(persisted.units)
        for index, saved_unit in enumerate(units):
            if saved_unit.unit_id == completed_unit.unit_id:
                units[index] = replace(
                    saved_unit,
                    form_state=completed_unit.form_state,
                    portable_draft=completed_unit.portable_draft,
                    result_snapshot=completed_unit.result_snapshot,
                    record_ids=completed_unit.record_ids,
                    input_fingerprint=completed_unit.input_fingerprint,
                )
                break
        else:
            units.append(replace(completed_unit, position=len(units)))
        return replace(
            persisted,
            revision=self._workspace.revision,
            active_unit_id=completed_unit.unit_id,
            units=tuple(units),
        )

    def _switch_unit(self, index: int) -> None:
        if self._restoring_workspace or index < 0 or index >= len(self._workspace.units):
            return
        if index == self._active_unit_index:
            return
        if self._project_read_only:
            self._active_unit_index = index
            self._restore_saved_unit(self._unit())
            return
        self._workspace = self._workspace_with_current_form()
        selected = self._workspace.units[index]
        self._active_unit_index = index
        self._workspace = replace(self._workspace, active_unit_id=selected.unit_id)
        self._restore_saved_unit(selected)
        self._project_dirty = True
        self.project_save_status.setText(f"项目有未保存的修改（当前单元：{selected.name}）。")

    def _add_accounting_unit(self) -> None:
        if self._project_read_only:
            return
        kinds = ("全厂", "生产工序", "其他核算范围")
        kind, accepted = QInputDialog.getItem(self, "添加核算单元", "单元类型", kinds, 1, False, confirm_text="下一步")
        if not accepted:
            return
        name, accepted = QInputDialog.getText(self, "添加核算单元", "核算单元名称", confirm_text="添加")
        if not accepted or not name.strip():
            return
        self._workspace = self._workspace_with_current_form()
        unit = AccountingUnitWorkspace(
            unit_id=f"unit.{uuid4().hex}",
            name=name.strip(),
            unit_type={"全厂": AccountingUnitType.WHOLE_SITE, "生产工序": AccountingUnitType.PROCESS, "其他核算范围": AccountingUnitType.OTHER}[kind],
            position=len(self._workspace.units),
            form_state={},
        )
        self._workspace = replace(self._workspace, active_unit_id=unit.unit_id, units=(*self._workspace.units, unit))
        self._refresh_unit_selector(unit.unit_id)
        self._restore_saved_unit(unit)
        for row in self._fuel_rows:
            self._refresh_fuel_row(row, initialize_defaults=True)
        self._project_dirty = True
        self.project_save_status.setText("项目有未保存的修改。")

    def _rename_accounting_unit(self) -> None:
        if self._project_read_only:
            return
        unit = self._unit()
        name, accepted = QInputDialog.getText(self, "修改核算单元名称", "核算单元名称", text=unit.name, confirm_text="保存名称")
        if not accepted or not name.strip():
            return
        units = list(self._workspace.units)
        units[self._active_unit_index] = replace(unit, name=name.strip())
        self._workspace = replace(self._workspace, units=tuple(units))
        self._refresh_unit_selector(unit.unit_id)
        self._project_dirty = True
        self.project_save_status.setText("项目有未保存的修改。")

    def _delete_accounting_unit(self) -> None:
        if self._project_read_only:
            return
        if len(self._workspace.units) <= 1:
            QMessageBox.information(self, "无法删除", "项目必须至少保留一个核算单元。")
            return
        unit = self._unit()
        answer = QMessageBox.question(self, "删除核算单元", f"删除“{unit.name}”的未保存项目数据？历史核算记录不会删除。", button_texts={QMessageBox.StandardButton.Yes: "删除"})
        if answer != QMessageBox.StandardButton.Yes:
            return
        units = [item for item in self._workspace.units if item.unit_id != unit.unit_id]
        target = units[max(0, self._active_unit_index - 1)]
        self._workspace = replace(self._workspace, active_unit_id=target.unit_id, units=tuple(units))
        self._refresh_unit_selector(target.unit_id)
        self._restore_saved_unit(target)
        self._project_dirty = True
        self.project_save_status.setText("项目有未保存的修改。历史核算记录未删除。")

    def _save_project(self) -> bool:
        if not self._can_write_project("保存项目"):
            return False
        name = self.project_name.text().strip()
        if not name:
            QMessageBox.warning(self, "项目名称不能为空", "请填写项目名称后再保存。")
            return False
        self._workspace = self._workspace_with_current_form()
        if self.project_service is not None:
            try:
                self._workspace = self.project_service.save(self._workspace)
            except ProjectWorkspaceConflictError:
                message = "项目已在其他位置更新或删除。请重新打开已保存版本后再修改，当前输入仍保留在此页面。"
                self.project_save_status.setText(message)
                QMessageBox.warning(self, "项目保存冲突", message)
                return False
            except ProjectWorkspaceReadOnlyError:
                self._show_project_recovery()
                return False
            except (ProjectWorkspaceRepositoryError, OSError) as exc:
                self._show_project_store_error("保存项目", exc)
                return False
        self._project_dirty = False
        self._input_dirty = False
        self.project_save_status.setText("项目已保存。")
        self._refresh_saved_projects()
        self._refresh_enterprise_candidates()
        return True

    def _open_selected_project(self) -> bool:
        if self.project_service is None:
            return False
        project_id = self.saved_projects.currentData()
        try:
            workspace = self.project_service.get(str(project_id)) if project_id else None
        except (ProjectWorkspaceRepositoryError, OSError) as exc:
            self._show_project_store_error("打开项目", exc)
            return False
        if workspace is None:
            return False
        if workspace.standard_identity != self._workspace.standard_identity:
            self.project_save_status.setText("所选项目使用另一核算标准或版本，请从首页打开。")
            return False
        if self._project_dirty and not self._confirm_save_discard_cancel("打开其他项目"):
            return False
        if any(unit.canonical_input is not None for unit in workspace.units):
            self.canonical_project_requested.emit(workspace.project_id)
            return True
        self._workspace = workspace
        self.project_name.setText(workspace.name)
        self._active_unit_index = next(i for i, unit in enumerate(workspace.units) if unit.unit_id == workspace.active_unit_id)
        self._refresh_unit_selector(workspace.active_unit_id)
        self._restore_saved_unit(workspace.units[self._active_unit_index])
        self._refresh_enterprise_candidates()
        self._project_dirty = False
        self.project_save_status.setText("项目已打开。")
        self._show_project_recovery()
        return True

    def open_project_from_home(self, project_id: str) -> bool:
        """Open a saved project selected from the standard-neutral home page."""

        if not self._refresh_saved_projects():
            return False
        index = self.saved_projects.findData(project_id)
        if index < 0:
            self.project_save_status.setText("未找到所选项目；请刷新项目列表后重试。")
            return False
        self.saved_projects.setCurrentIndex(index)
        return self._open_selected_project()

    def show_project_manager(self) -> None:
        """Expand the existing project controls for the home-page shortcut."""

        self.project_unit_toggle.setChecked(True)

    def _delete_selected_project(self) -> None:
        if self.project_service is None:
            return
        project_id = self.saved_projects.currentData()
        if not project_id:
            return
        if not self._can_write_project("删除项目", str(project_id)):
            return
        answer = QMessageBox.question(
            self,
            "删除项目",
            f"删除项目“{self.saved_projects.currentText()}”及其输入？既有核算记录和审计日志将保留。",
            button_texts={QMessageBox.StandardButton.Yes: "删除项目"},
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            deleted = self.project_service.delete(str(project_id))
        except ProjectWorkspaceReadOnlyError:
            self._refresh_saved_projects()
            return
        except (ProjectWorkspaceRepositoryError, OSError) as exc:
            self._show_project_store_error("删除项目", exc)
            return
        if deleted and str(project_id) == self._workspace.project_id:
            self._reset_project()
            self.project_save_status.setText("项目已删除；历史核算记录和审计未删除。")
        self._refresh_saved_projects()

    def _start_project_from_read_only(self) -> None:
        if self._project_dirty and not self._confirm_save_discard_cancel("新建项目"):
            return
        self._reset_project()
        self.project_save_status.setText("项目尚未保存。")

    def _reset_project(self) -> None:
        self._workspace = ProjectWorkspaceService.new_workspace(
            standard_id=self.standard_id, standard_version=self.standard_version,
        )
        self.project_name.setText(self._workspace.name)
        self._active_unit_index = 0
        self._refresh_unit_selector(self._workspace.active_unit_id)
        self._restore_form_state({})
        self._project_dirty = False
        self._input_dirty = False
        self._show_project_recovery()

    def _refresh_unit_result_summary(self) -> None:
        if not hasattr(self, "unit_result_summary"):
            return
        unit = self._workspace.units[self._active_unit_index]
        if unit.result_snapshot is None:
            self.unit_result_summary.setText(f"{unit.name}：尚无成功计算结果。")
            return
        is_calculation_stale = self._calculation_result_is_stale(unit)
        current_fingerprint = self._current_business_fingerprint() if hasattr(self, "enterprise_name") else None
        report_changed = current_fingerprint is None or current_fingerprint != unit.input_fingerprint
        if is_calculation_stale:
            state = "计算输入已变更，上一计算结果已过期"
        elif report_changed:
            state = "报告信息已修改，需重新生成正式记录才能固化这些变化"
        else:
            state = "上次成功结果"
        self.unit_result_summary.setText(
            f"{unit.name}：{state} {unit.result_snapshot.get('total_display', '—')}。重新计算会新增记录，不覆盖历史记录。"
        )

    @staticmethod
    def _fingerprint_state(state: dict[str, object]) -> str:
        payload = json.dumps(state, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @classmethod
    def _fingerprint_business_input(cls, input_value: object, *, scope: str = "all") -> str:
        tuple_sort_keys = {
            "source_states": "source_id",
            "fuel_inputs": "fuel_id",
            "electricity_details": "detail_id",
            "exported_electricity": "line_id",
            "purchased_heat": "line_id",
            "exported_heat": "line_id",
            "calcinations": "instance_id",
            "bakings": "instance_id",
            "graphitizations": "instance_id",
            "fume_incinerations": "instance_id",
            "fgd_units": "instance_id",
        }
        legacy_process_aliases = {"calcination", "baking", "graphitization", "fume_incineration", "fgd"}
        presentation_metadata = {
            "source_reference", "source_location", "selection_reason", "evidence_ref_ids",
        }

        def normalize(
            value: object,
            field_name: str | None = None,
            *,
            root: bool = False,
            numeric_value: bool = False,
            report_payload: bool = False,
        ) -> object:
            if value is None or isinstance(value, (str, bool, int)):
                if numeric_value and isinstance(value, str):
                    try:
                        decimal = Decimal(value)
                        rendered = format(decimal, "f")
                        if "." in rendered:
                            rendered = rendered.rstrip("0").rstrip(".")
                        return "0" if rendered in {"-0", ""} else rendered
                    except InvalidOperation:
                        return value
                return value
            if isinstance(value, Decimal):
                if not value.is_finite():
                    raise ValueError("business input contains a non-finite Decimal")
                rendered = format(value, "f")
                if "." in rendered:
                    rendered = rendered.rstrip("0").rstrip(".")
                return "0" if rendered in {"-0", ""} else rendered
            if isinstance(value, float):
                raise TypeError("business fingerprints do not accept float values")
            if isinstance(value, Enum):
                return value.value
            if isinstance(value, (date, datetime)):
                return value.isoformat()
            if is_dataclass(value):
                result: dict[str, object] = {}
                wrapper_fields = {item.name for item in dataclass_fields(value)}
                is_value_wrapper = "value" in wrapper_fields and bool(wrapper_fields & {"unit", "source_kind"})
                for data_field in dataclass_fields(value):
                    if (report_payload and data_field.name in PURCHASED_GREEN_REPORT_FIELDS
                            and getattr(value, data_field.name) is None):
                        continue
                    if root and data_field.name == "external_co2" and getattr(value, data_field.name) is None:
                        # PR52 projects have no supplement field; absence remains absence.
                        continue
                    if root and data_field.name == "input_id":
                        continue
                    if root and data_field.name in legacy_process_aliases:
                        continue
                    if root and scope == "calculation" and data_field.name == "reporting_data":
                        continue
                    if root and scope == "reporting" and data_field.name != "reporting_data":
                        continue
                    if scope == "calculation" and data_field.name in presentation_metadata:
                        continue
                    if scope == "reporting" and not root and not report_payload and data_field.name not in presentation_metadata:
                        continue
                    result[data_field.name] = normalize(
                        getattr(value, data_field.name), data_field.name,
                        numeric_value=is_value_wrapper and data_field.name == "value",
                        report_payload=report_payload or (root and data_field.name == "reporting_data"),
                    )
                return result
            if isinstance(value, Mapping):
                result = {}
                is_value_wrapper = "value" in value and bool({"unit", "source_kind"} & set(value))
                for key, item in value.items():
                    key_text = str(key)
                    if report_payload and key_text in PURCHASED_GREEN_REPORT_FIELDS and item is None:
                        continue
                    if root and key_text == "external_co2" and item is None:
                        continue
                    if root and key_text == "input_id":
                        continue
                    if root and key_text in legacy_process_aliases:
                        continue
                    if root and scope == "calculation" and key_text == "reporting_data":
                        continue
                    if root and scope == "reporting" and key_text != "reporting_data":
                        continue
                    if scope == "calculation" and key_text in presentation_metadata:
                        continue
                    if scope == "reporting" and not root and not report_payload and key_text not in presentation_metadata:
                        continue
                    result[key_text] = normalize(
                        item, key_text, numeric_value=is_value_wrapper and key_text == "value",
                        report_payload=report_payload or (root and key_text == "reporting_data"),
                    )
                return result
            if isinstance(value, (tuple, list)):
                normalized_values = [normalize(item) for item in value]
                sort_key = tuple_sort_keys.get(field_name or "")
                if sort_key:
                    normalized_values.sort(key=lambda item: str(item.get(sort_key, "")) if isinstance(item, dict) else "")
                elif field_name == "components":
                    normalized_values.sort(
                        key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                    )
                return normalized_values
            raise TypeError(f"unsupported business fingerprint value: {type(value).__name__}")

        payload = json.dumps(normalize(input_value, root=True), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _current_business_fingerprint(self) -> str | None:
        try:
            return self._fingerprint_business_input(self._input(increment=False, render_electricity=False))
        except (DomainValidationError, InvalidOperation, TypeError, ValueError):
            return None

    def _current_calculation_fingerprint(self) -> str | None:
        try:
            return self._fingerprint_business_input(
                self._input(increment=False, render_electricity=False), scope="calculation",
            )
        except (DomainValidationError, InvalidOperation, TypeError, ValueError):
            return None

    def _saved_calculation_fingerprint(self, unit) -> str | None:
        result = unit.result_snapshot or {}
        saved = result.get("calculation_fingerprint")
        if isinstance(saved, str) and saved:
            return saved
        record_id = result.get("record_id")
        if not isinstance(record_id, str) or not record_id:
            record_id = unit.record_ids[-1] if unit.record_ids else None
        getter = getattr(self.record_repository, "get_raw_input_snapshot", None)
        if not record_id or not callable(getter):
            return None
        try:
            raw_snapshot = getter(record_id)
            if isinstance(raw_snapshot, Mapping):
                return self._fingerprint_business_input(raw_snapshot, scope="calculation")
        except Exception:
            return None
        return None

    def _saved_business_fingerprint(self, unit) -> str | None:
        result = unit.result_snapshot or {}
        record_id = result.get("record_id")
        if not isinstance(record_id, str) or not record_id:
            record_id = unit.record_ids[-1] if unit.record_ids else None
        getter = getattr(self.record_repository, "get_raw_input_snapshot", None)
        if not record_id or not callable(getter):
            return None
        try:
            raw_snapshot = getter(record_id)
            if isinstance(raw_snapshot, Mapping):
                return self._fingerprint_business_input(raw_snapshot)
        except Exception:
            return None
        return None

    def _calculation_result_is_stale(self, unit) -> bool:
        current = self._current_calculation_fingerprint()
        saved = self._saved_calculation_fingerprint(unit)
        if current is not None and saved is not None:
            return current != saved
        full = self._current_business_fingerprint()
        return not unit.input_fingerprint or full is None or full != unit.input_fingerprint

    def _restore_unit_result(self) -> None:
        result = self._unit().result_snapshot
        if not result:
            self._stale_result_notice = False
            self.result_card.setVisible(False)
            self._calculation_has_result = False
            self._refresh_unit_result_summary()
            return
        unit = self._unit()
        if self._calculation_result_is_stale(unit):
            self._stale_result_notice = True
            self.result_card.setVisible(False)
            self._calculation_has_result = False
            self._refresh_unit_result_summary()
            return
        self._stale_result_notice = False
        self.result_card.setVisible(True)
        self.result_total.setText(f"温室气体排放总量：{result.get('total_display', '—')}")
        self.result_status.setText(f"核算状态：{result.get('status_label', '已完成')}")
        self.result_breakdown.setText(str(result.get("breakdown", "")))
        self.report_qualification_status.setText(
            "年度报告资格：" + str(result.get("report_qualification", "历史记录未保存该信息。"))
        )
        self.report_changes_status.setText("")
        self.result_line_details.setText(str(result.get("line_details", "")))
        self.parameter_snapshot_summary.setText(
            str(result.get("parameter_snapshot_summary", "历史参数快照已保留在核算记录中。"))
        )
        self.result_line_details.setVisible(bool(result.get("show_breakdown", False)))
        self._calculation_has_result = True
        self._latest_record_id = result.get("record_id") or (unit.record_ids[-1] if unit.record_ids else None)
        self._set_external_result(self._latest_record_id)
        self._latest_record = self._record_for_report()
        self._latest_record_fingerprint = self._saved_business_fingerprint(unit)
        self.view_record_button.setEnabled(bool(self._latest_record_id))
        self._sync_report_export_gate()
        if self._current_business_fingerprint() != unit.input_fingerprint:
            self.report_changes_status.setText("报告资料已修改，需重新计算生成正式记录才能固化这些变化。")
        self._refresh_unit_result_summary()

    def _confirm_save_discard_cancel(self, action: str) -> bool:
        answer = QMessageBox.question(
            self,
            "退出软件" if action == "关闭软件" else "保存项目修改？",
            "当前项目有未保存的修改。是否保存后退出？" if action == "关闭软件" else f"当前核算项目有未保存修改。是否先保存再{action}？",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
            button_texts={QMessageBox.StandardButton.Save: "保存后退出" if action == "关闭软件" else f"保存后{action}",
                          QMessageBox.StandardButton.Discard: "不保存退出" if action == "关闭软件" else f"不保存{action}"},
            informative_text="已生成的核算记录不会受影响。",
        )
        if answer == QMessageBox.StandardButton.Save:
            return self._save_project()
        return answer == QMessageBox.StandardButton.Discard

    def confirm_project_close(self) -> bool:
        if self.project_service is None or not self._project_dirty:
            return True
        return self._confirm_save_discard_cancel("关闭软件")

    def _adopt_project_link_revision(self, persisted: ProjectWorkspace) -> bool:
        """Keep local edits and accept the new revision only when no merge was needed."""
        if workspace_revision_merged(self._workspace, persisted):
            return True
        self._project_dirty = persisted != self._workspace
        self._workspace = replace(self._workspace, revision=persisted.revision)
        return False
