"""Capture and restore carbon accounting project form state."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date

from PySide6.QtCore import QDate, QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QLineEdit,
    QTreeWidgetItem,
    QPushButton,
    QSpinBox,
    QWidget,
    QDateEdit,
)

from packages.application.project_workspaces import AccountingUnitWorkspace, InputDraft
from packages.core import (
    ElectricityAcquisitionMode,
    ElectricityAttribute,
    ElectricityProofStatus,
    ElectricityProofType,
)
from packages.standards.carbon_material import FuelType, HeatFactorMode, SteamKind
from packages.standards.carbon_material_input_policy import InputOrigin
from packages.standards.carbon_material_process_inputs import (
    PROCESS_MATERIAL_ROLES as _PROCESS_MATERIAL_ROLES,
)

from .carbon_material_form_fields import _value, _enum
from .carbon_material_legacy_state import legacy_fuel_type, legacy_fuel_path, legacy_carbon_basis
from .carbon_material_row_widgets import _UnifiedEnergyRow
from .name_selector import NameSelector, normalized_name, chemical_label


class _AccountingFormState:
    @staticmethod
    def _energy_combo_value(combo: QComboBox) -> str | None:
        value = combo.currentData()
        return getattr(value, "value", value) if value is not None else None

    def _energy_row_state(self, row: _UnifiedEnergyRow) -> dict[str, object]:
        kind = row.kind.currentData()
        direction = self._energy_direction_fields(row)
        if row.family == "electricity":
            row._electricity_direction_drafts[kind] = direction
        return {
            **direction,
            "row_key": row.row_key,
            "direction_drafts": {key: dict(value) for key, value in getattr(row, "_electricity_direction_drafts", {}).items()},
            "family": row.family,
            "line_id": row.line_id.text(),
            "kind": kind,
            "attribute": direction["legacy_attribute"] if row.legacy_attribute is not None else direction["attribute"],
            "proof_type": row.legacy_proof_type.value if row.legacy_proof_type is not None else None,
            "proof_status": row.legacy_proof_status.value if row.legacy_proof_status is not None else None,
            "geographic_level": direction["geographic_level"] or "全国",
            "factor_id": direction["selected_factor_id"],
            "heat_kind": self._energy_combo_value(row.heat_kind),
            "pressure": row.pressure.text(),
            "temperature": row.temperature.text(),
            "enthalpy_mode": row.enthalpy_mode.currentData(),
            "enthalpy": row.enthalpy.text(),
            "heat_factor_mode": self._energy_combo_value(row.heat_factor_mode),
            "measured_heat_factor": row.measured_heat_factor.text(),
            "heat_source": row.heat_source.text(),
            "heat_boundary": row.heat_boundary.currentData(),
            "heat_fuel_accounted": row.heat_fuel_accounted.currentData(),
        }

    def _restore_unified_energy_rows(self, saved_rows: object) -> None:
        if not isinstance(saved_rows, list):
            saved_rows = []
        for old_row in tuple(self._energy_rows):
            self._remove_unified_energy_row(old_row, force=True)
        normalized: list[dict[str, object]] = []
        for item in saved_rows:
            if not isinstance(item, dict):
                continue
            saved = dict(item)
            kind = str(saved.get("kind", "purchased_electricity"))
            if kind == "self_consumed_electricity":
                saved["kind"] = kind = "purchased_electricity"
                # Preserve a stored legacy Canonical acquisition/attribute pair.
                # Previous V2 rows already marked as excluded stay on the V2 path.
                legacy_attribute = saved.get("legacy_attribute", saved.get("attribute"))
                if saved.get("attribute") != "SELF_CONSUMED_EXCLUDED" and legacy_attribute is not None:
                    saved.setdefault("legacy_acquisition_mode", ElectricityAcquisitionMode.SELF_CONSUMED.value)
                    saved.setdefault("legacy_attribute", legacy_attribute)
            if kind not in {value for _, value in _UnifiedEnergyRow.ELECTRICITY_KINDS + _UnifiedEnergyRow.HEAT_KINDS}:
                continue
            normalized.append(saved)
        if not normalized:
            normalized = [{"kind": "purchased_electricity"}, {"kind": "purchased_heat"}]
        present_families = {
            "heat" if str(saved.get("kind", "")).endswith("heat") else "electricity"
            for saved in normalized
        }
        if "electricity" not in present_families:
            normalized.append({"kind": "purchased_electricity"})
        if "heat" not in present_families:
            normalized.append({"kind": "purchased_heat"})
        for saved in normalized:
            kind = str(saved.get("kind", "purchased_electricity"))
            line_id = saved.get("line_id")
            row = self._add_unified_energy_row(kind=kind, line_id=str(line_id) if line_id else None)
            row_key = saved.get("row_key")
            if isinstance(row_key, str) and row_key:
                row.row_key = row_key
            saved_drafts = saved.get("direction_drafts", {})
            row._electricity_direction_drafts = {key: dict(value) for key, value in saved_drafts.items()
                if key in {"purchased_electricity", "exported_electricity"} and isinstance(value, dict)} if isinstance(saved_drafts, dict) else {}
            row._active_electricity_direction = kind
            row.amount.setText(str(saved.get("amount", "")))
            attribute = saved.get("attribute")
            attribute_index = row.attribute.findData(attribute)
            if attribute_index < 0:
                try:
                    attribute_index = row.attribute.findData(ElectricityAttribute(attribute))
                except (TypeError, ValueError):
                    attribute_index = -1
            if attribute_index >= 0:
                row.attribute.setCurrentIndex(attribute_index)
            legacy_attribute = saved.get("legacy_attribute", attribute)
            try:
                legacy_value = ElectricityAttribute(legacy_attribute)
            except (TypeError, ValueError):
                legacy_value = None
            if legacy_value is ElectricityAttribute.FOSSIL:
                row.legacy_attribute = legacy_value
            raw_acquisition = saved.get("legacy_acquisition_mode")
            try:
                row.legacy_acquisition_mode = ElectricityAcquisitionMode(raw_acquisition) if raw_acquisition is not None else None
            except (TypeError, ValueError):
                row.legacy_acquisition_mode = None
            legacy_measured_factor = saved.get("legacy_measured_factor") is True
            for key, enum_type, attr_name in (
                ("proof_type", ElectricityProofType, "legacy_proof_type"),
                ("proof_status", ElectricityProofStatus, "legacy_proof_status"),
            ):
                raw = saved.get(key)
                try:
                    setattr(row, attr_name, enum_type(raw) if raw is not None else None)
                except (TypeError, ValueError):
                    pass
            geographic_level = self._energy_geographic_level_for_state(saved)
            geographic_index = row.geographic_level.findData(geographic_level)
            if geographic_index >= 0:
                blocker = QSignalBlocker(row.geographic_level)
                row.geographic_level.setCurrentIndex(geographic_index)
                del blocker
            self._refresh_energy_region_options(
                row, region_value=saved.get("region"), preserve_unknown=True
            )
            mode_index = row.factor_mode.findData(saved.get("factor_mode"))
            if mode_index >= 0:
                row.factor_mode.setCurrentIndex(mode_index)
            row.manual_factor.setText(str(saved.get("manual_factor", "")))
            row.electricity_source.setText(str(saved.get("electricity_source", "")))
            self._refresh_energy_factor_options(row)
            selected_factor_id = saved.get("selected_factor_id", saved.get("factor_id"))
            if selected_factor_id:
                factor_index = next(
                    (i for i in range(row.factor_selector.count())
                     if getattr(getattr(row.factor_selector.itemData(i), "factor", None), "factor_id", None) == selected_factor_id),
                    -1,
                )
                if factor_index >= 0:
                    row.factor_selector.setCurrentIndex(factor_index)
                else:
                    row._unavailable_selected_factor_id = selected_factor_id
                    row.factor_selector.setCurrentIndex(0)
                    row.factor_selector.setItemText(0, "原选因子当前不适用，请重新选择口径")
            try:
                heat_kind_value = SteamKind(saved.get("heat_kind"))
                heat_index = row.heat_kind.findData(heat_kind_value)
                if heat_index >= 0:
                    row.heat_kind.setCurrentIndex(heat_index)
            except (TypeError, ValueError):
                pass
            row.pressure.setText(str(saved.get("pressure", "")))
            row.temperature.setText(str(saved.get("temperature", "")))
            mode_index = row.enthalpy_mode.findData(saved.get("enthalpy_mode"))
            if mode_index >= 0:
                row.enthalpy_mode.setCurrentIndex(mode_index)
            row.enthalpy.setText(str(saved.get("enthalpy", "")))
            try:
                factor_mode = HeatFactorMode(saved.get("heat_factor_mode"))
                factor_index = row.heat_factor_mode.findData(factor_mode)
                if factor_index >= 0:
                    row.heat_factor_mode.setCurrentIndex(factor_index)
            except (TypeError, ValueError):
                pass
            row.measured_heat_factor.setText(str(saved.get("measured_heat_factor", "")))
            row.heat_source.setText(str(saved.get("heat_source", "")))
            row.heat_boundary.setCurrentIndex(max(0, row.heat_boundary.findData(saved.get("heat_boundary", "UNCONFIRMED"))))
            row.heat_fuel_accounted.setCurrentIndex(max(0, row.heat_fuel_accounted.findData(saved.get("heat_fuel_accounted"))))
            # Restore programmatic edits first, then reinstate the migration marker.
            # User edits after restoration clear it through the connected signals.
            row.legacy_measured_factor = legacy_measured_factor
            self._refresh_energy_factor_options(row)
            self._refresh_unified_energy_row(row)
        self._refresh_repeat_delete_controls()

    def _migrate_legacy_energy_rows(self) -> None:
        migrated: list[dict[str, object]] = []
        for row in self._electricity_rows:
            amount = row.amount.text().strip()
            detail_id = row.detail_id.text().strip()
            attr = _enum(row.attribute.currentData(), ElectricityAttribute)
            acquisition = _enum(row.acquisition.currentData(), ElectricityAcquisitionMode)
            if not amount and detail_id in {"", "electricity-detail-1"} and attr is ElectricityAttribute.ORDINARY:
                continue
            migrated.append({
                "kind": "purchased_electricity",
                "line_id": detail_id or f"legacy-electricity-{len(migrated) + 1}",
                "amount": amount,
                "attribute": attr.value,
                "legacy_attribute": attr.value if attr is ElectricityAttribute.FOSSIL else None,
                "legacy_acquisition_mode": acquisition.value if acquisition is ElectricityAcquisitionMode.SELF_CONSUMED else None,
                "proof_type": _enum(row.proof_type.currentData(), ElectricityProofType).value,
                "proof_status": _enum(row.proof_status.currentData(), ElectricityProofStatus).value,
            })
        for row in self._output_electricity_rows:
            amount = _value(row.get("amount"))
            line_id = _value(row.get("id")) or str(row.get("default_line_id", ""))
            factor = row.get("factor")
            factor_id = factor.currentData() if isinstance(factor, QComboBox) else None
            measured = _value(row.get("measured"))
            source = _value(row.get("source"))
            if amount is None and not factor_id and measured is None and line_id == "exported-electricity-1":
                continue
            migrated.append({
                "kind": "exported_electricity", "line_id": line_id or f"legacy-exported-electricity-{len(migrated)+1}",
                "amount": "" if amount is None else str(amount),
                "factor_id": factor_id,
                "factor_mode": "MANUAL" if measured is not None else "LIBRARY",
                "manual_factor": "" if measured is None else str(measured),
                "electricity_source": source or "",
                "legacy_measured_factor": measured is not None,
            })
        for prefix, kind in (("heat", "purchased_heat"), ("exported_heat", "exported_heat")):
            for row in self._heat_rows[prefix]:
                amount = _value(row.get("amount"))
                pressure = _value(row.get("pressure"))
                temperature = _value(row.get("temperature"))
                enthalpy = _value(row.get("enthalpy"))
                measured = _value(row.get("measured"))
                source = _value(row.get("source"))
                line_id = _value(row.get("id")) or str(row.get("default_line_id", ""))
                default_id = "heat-1" if prefix == "heat" else "exported-heat-1"
                if all(value is None for value in (amount, pressure, temperature, enthalpy, measured)) and line_id == default_id:
                    continue
                steam = row.get("steam")
                steam_kind = _enum(steam.currentData(), SteamKind).value if isinstance(steam, QComboBox) else SteamKind.SATURATED.value
                enthalpy_mode = row.get("enthalpy_mode")
                factor_mode = row.get("factor_mode")
                migrated.append({
                    "kind": kind, "line_id": line_id or f"legacy-{kind}-{len(migrated)+1}",
                    "amount": "" if amount is None else str(amount),
                    "heat_kind": steam_kind,
                    "pressure": "" if pressure is None else str(pressure),
                    "temperature": "" if temperature is None else str(temperature),
                    "enthalpy": "" if enthalpy is None else str(enthalpy),
                    "enthalpy_mode": enthalpy_mode.currentData() if isinstance(enthalpy_mode, QComboBox) else "AUTO",
                    "heat_factor_mode": self._energy_combo_value(factor_mode) if isinstance(factor_mode, QComboBox) else HeatFactorMode.STANDARD_DEFAULT.value,
                    "measured_heat_factor": "" if measured is None else str(measured),
                    "heat_source": source or "",
                })
        self._restore_unified_energy_rows(migrated)

    @staticmethod
    def _draft_choice(data):
        if isinstance(data, (tuple, list)):
            return [_AccountingFormState._draft_choice(item) for item in data]
        return getattr(data, "value", data)

    @classmethod
    def _restore_draft_choice(cls, combo: QComboBox, value: object) -> None:
        for index in range(combo.count()):
            if cls._draft_choice(combo.itemData(index)) == value:
                combo.setCurrentIndex(index)
                break

    def _draft_controls(self):
        """Map business field paths to the current editor's controls."""
        identity = {
            "enterprise_name": self.enterprise_name,
            "period_type": self.period_type,
            "period_year": self.period_year,
            "period_start": self.period_start,
            "period_end": self.period_end,
            "other_activity_present": self.other_activity_present,
            "transport_present": self.transport_present,
        }
        external = {
            "included": self.external_included,
            "amount": self.external_amount,
            "label": self.external_label,
        }
        for scope, controls in (
            ("identity", identity),
            ("source_status", self._source_statuses),
            ("external", external),
            ("reporting", self.reporting_fields),
            ("activity_evidence", self.activity_evidence_fields),
            ("factor_evidence", self.factor_evidence_fields),
            ("activity_evidence_sources", self.activity_evidence_sources),
            ("factor_evidence_sources", self.factor_evidence_sources),
        ):
            for key, control in controls.items():
                yield (scope, key), control
        for prefix, rows in self._process_rows.items():
            for row in rows:
                scope = ("process", prefix, str(row["instance_id"]))
                for key, control in row.get("fields", {}).items():
                    yield (*scope, "activity", key), control
                for key, control in row.get("flags", {}).items():
                    yield (*scope, "boundary", key), control
                for key in ("instance_name", "reagent_name", "group_amount", "segment_start", "segment_end", "duration_unit"):
                    if key in row:
                        yield (*scope, "details", key), row[key]
                for key, control in self._material_controls.get(row.get("controls_key"), {}).items():
                    yield (*scope, "material_basis", key), control
                for material in row.get("materials", ()):
                    for key, control in material.items():
                        yield (*scope, "material", str(material["line_id"]), key), control
                for component in row.get("components", ()):
                    for key, control in component.items():
                        if key == "carbonate_type" or key.startswith("_"):
                            continue
                        yield (*scope, "component", str(component["component_id"]), key), control
        for index, row in enumerate(self._output_electricity_rows):
            for key, control in row.items():
                yield ("exported_electricity", str(index), key), control
        for prefix, rows in self._heat_rows.items():
            for index, row in enumerate(rows):
                for key, control in row.items():
                    yield ("heat", prefix, str(index), key), control
        for key, attribute in (
            ("purchased_heat_factor", "heat_factor_selector"),
            ("purchased_heat_selection_reason", "heat_factor_selection_reason"),
            ("exported_heat_factor", "exported_heat_factor_selector"),
            ("exported_heat_selection_reason", "exported_heat_factor_reason"),
        ):
            yield ("legacy_heat", key), getattr(self, attribute)

    @staticmethod
    def _draft_field_key(parts: tuple[str, ...]) -> str:
        # Encode each component separately so user-defined IDs cannot create aliases.
        return json.dumps(parts, ensure_ascii=False, separators=(",", ":"))

    _PORTABLE_DRAFT_STRUCTURE = (
        "external_state_recorded", "external_known_facts", "energy_rows", "process_instances",
        "fgd_carbonate_texts", "fgd_carbonate_confirmations", "fgd_factor_provenance",
        "fgd_ratio_modes", "fgd_legacy_amount_groups", "fgd_legacy_missing_reagent_names",
        "exported_electricity_line_ids", "heat_line_ids", "heat_legacy_factor_overrides",
        "material_execution_version", "material_source_drafts", "fgd_source_drafts",
        "fgd_identities", "fume_execution_version", "fume_identities",
    )

    def _capture_portable_draft(self, state: dict[str, object]) -> InputDraft:
        structure = {key: state[key] for key in self._PORTABLE_DRAFT_STRUCTURE if key in state}
        old_fuel_choices = {"type", "path", "carbon_basis", "lhv_source", "carbon_source", "direct_carbon_source", "oxidation_source"}
        structure["fuel_rows"] = [
            {key: value for key, value in row.items() if key not in old_fuel_choices}
            for row in state["fuel_rows"]
        ]
        structure["electricity_rows"] = [
            {
                "row_key": row.row_key,
                "detail_id": row.detail_id.text(),
                "amount": row.amount.text(),
                "choices": {
                    key: self._draft_choice(getattr(row, key).currentData())
                    for key in ("acquisition", "attribute", "proof_type", "proof_status")
                },
            }
            for row in self._electricity_rows
        ]
        values = {}
        for parts, control in self._draft_controls():
            if isinstance(control, QComboBox):
                value = control.currentText() if control is self.enterprise_name else self._draft_choice(control.currentData())
                if not (value is None or isinstance(value, (str, bool, int, list))):
                    continue
            elif isinstance(control, QLineEdit):
                value = control.text()
            elif isinstance(control, QCheckBox):
                value = control.isChecked()
            elif isinstance(control, QSpinBox):
                value = control.value()
            elif isinstance(control, QDateEdit):
                value = control.date().toString("yyyy-MM-dd")
            else:
                continue
            values[self._draft_field_key(parts)] = value
        return InputDraft(1, {"structure": structure, "values": values})

    def _restore_portable_values(self, values: dict[str, object]) -> None:
        for parts, control in self._draft_controls():
            key = self._draft_field_key(parts)
            if key not in values:
                continue
            value = values[key]
            if control is self.enterprise_name and isinstance(value, str):
                control.setEditText(value)
            elif isinstance(control, QComboBox):
                self._restore_draft_choice(control, value)
            else:
                self._restore_draft_field(control, value)

    @staticmethod
    def _restore_draft_field(control: QWidget, value: object) -> None:
        if isinstance(control, QLineEdit) and isinstance(value, str):
            control.setText(value)
        elif isinstance(control, QCheckBox) and isinstance(value, bool):
            control.setChecked(value)
        elif isinstance(control, QSpinBox) and type(value) is int:
            control.setValue(value)
        elif isinstance(control, QDateEdit) and isinstance(value, str):
            date = QDate.fromString(value, "yyyy-MM-dd")
            if date.isValid():
                control.setDate(date)

    def _restore_saved_unit(self, unit: AccountingUnitWorkspace) -> None:
        draft = unit.portable_draft
        if draft is None:
            self._restore_form_state(unit.form_state)
            return
        structure = draft.payload.get("structure")
        values = draft.payload.get("values")
        if draft.version != 1 or not isinstance(structure, dict) or not isinstance(values, dict):
            raise ValueError("项目的未完成输入格式无效。")
        state = {
            key: unit.form_state[key] for key in (
                "material_upgrade_original_state", "fgd_upgrade_original_state", "fume_upgrade_original_state",
                "material_legacy_values_unresolved", "fgd_legacy_unresolved",
                "reportDataDetailsToggle",
            )
            if key in unit.form_state
        }
        for key in (*self._PORTABLE_DRAFT_STRUCTURE, "fuel_rows", "electricity_rows"):
            if key in structure:
                state[key] = structure[key]
        state.update(business_fingerprint_version=2, steam_input_version=2)
        self._restore_form_state(state, portable_values=values)

    def _capture_form_state(self) -> dict[str, object]:
        values: dict[str, object] = {"external_state_recorded": self._external_state_recorded, "external_known_facts": dict(self._external_known_facts)}
        excluded = {
            "accountingProjectName", "savedAccountingProjects", "accountingUnitSelector",
            "showProfessionalDetailsCheckBox", "accountingPeriodMonth", "compactSourceDirectory",
        }
        for widget in self.findChildren(QWidget):
            name = widget.objectName()
            if not name or name in excluded:
                continue
            if (
                name.startswith("fuel")
                or name.startswith("removeFuelButton")
                or name.startswith("electricity")
                or name.startswith("removeElectricityButton")
            ):
                continue
            if isinstance(widget, QLineEdit):
                values[name] = widget.text()
            elif isinstance(widget, QComboBox):
                values[name] = widget.currentText() if name == "enterpriseNameInput" else widget.currentIndex()
            elif isinstance(widget, QSpinBox):
                values[name] = widget.value()
            elif isinstance(widget, QCheckBox):
                values[name] = widget.isChecked()
            elif isinstance(widget, QDateEdit):
                values[name] = widget.date().toString("yyyy-MM-dd")
        values["energy_rows"] = [self._energy_row_state(row) for row in self._energy_rows]
        values["electricity_rows"] = [
            {
                "row_key": row.row_key,
                "detail_id": row.detail_id.text(),
                "amount": row.amount.text(),
                "acquisition": row.acquisition.currentIndex(),
                "attribute": row.attribute.currentIndex(),
                "proof_type": row.proof_type.currentIndex(),
                "proof_status": row.proof_status.currentIndex(),
            }
            for row in self._electricity_rows
        ]
        # Retain the count for projects saved by the first Post-V1 implementation.
        values["electricity_row_count"] = len(self._electricity_rows)
        values["fuel_rows"] = [
            {
                "row_key": row.row_key,
                "id": row.internal_id.text(),
                "type": row.fuel_type.currentIndex(),
                "type_value": row.fuel_type.currentData().value if isinstance(row.fuel_type.currentData(), FuelType) else None,
                "fuel_name": row.fuel_type.currentText(),
                "fuel_subject_id": row.fuel_type.currentData(Qt.ItemDataRole.UserRole + 1),
                "path": row.path.currentIndex(),
                "path_value": getattr(row.path.currentData(),"value",row.path.currentData()),
                "carbon_basis": row.carbon_basis.currentIndex(),
                "carbon_basis_value": row.carbon_basis.currentData(),
                "activity": row.activity.text(),
                "carbon": row.carbon.text(),
                "carbon_direct": row.carbon_direct.text(),
                "oxidation": row.oxidation.text(),
                "lower_heating_value": row.lower_heating_value.text(),
                "source_reference": row.source_reference.text(),
                "fuel_label": row.custom_name.text(),
                "legacy_custom_identity": row._legacy_custom_identity,
                "confirmed_name": row._committed_name,
                "activity_drafts": dict(row._activity_drafts),
                "parameter_source_drafts": row.parameter_drafts.export(),
                # Keep the legacy numeric indices for old workspace readers and
                # persist the actual semantic source modes for V2 round-trips.
                "lhv_source": row.lhv_source.currentIndex(),
                "carbon_source": row.carbon_source.currentIndex(),
                "direct_carbon_source": row.direct_carbon_source.currentIndex(),
                "oxidation_source": row.oxidation_source.currentIndex(),
                "lhv_source_kind": self._fuel_source_mode(row, "lhv"),
                "carbon_source_kind": self._fuel_source_mode(row, "carbon"),
                "direct_carbon_source_kind": self._fuel_source_mode(row, "direct_carbon"),
                "oxidation_source_kind": self._fuel_source_mode(row, "oxidation"),
                "parameter_source": row.parameter_source,
            }
            for row in self._fuel_rows
        ]
        values["fgd_carbonate_texts"] = {
            self._fgd_state_key(unit, component): component["carbonate_type"].currentText()
            for unit in self._process_rows.get("fgd", ())
            for component in unit.get("components", ())
            if isinstance(component, dict) and component.get("component_id") and isinstance(component.get("carbonate_type"), QComboBox)
        }
        values["fgd_carbonate_confirmations"] = {
            self._fgd_state_key(unit, component): {
                "confirmed_name": component.get("confirmed_name", ""),
                "legacy_custom_identity": bool(component.get("legacy_custom_identity")),
            }
            for unit in self._process_rows.get("fgd", ())
            for component in unit.get("components", ())
            if isinstance(component, dict) and component.get("component_id")
        }
        values["fgd_factor_provenance"] = {
            self._fgd_state_key(unit, component): {
                "mode": component.get("factor_mode"),
                "factor_id": component.get("catalog_factor_id"),
                "legacy_custom_identity": bool(component.get("legacy_custom_identity")),
            }
            for unit in self._process_rows.get("fgd", ())
            for component in unit.get("components", ())
            if isinstance(component, dict) and component.get("component_id")
        }
        values["fgd_ratio_modes"] = {
            self._fgd_state_key(unit, component): {
                field: mode.currentData()
                for field in ("i", "tr")
                if isinstance((mode := component.get(f"{field}_source")), QComboBox)
            }
            for unit in self._process_rows.get("fgd", ())
            for component in unit.get("components", ())
            if isinstance(component, dict) and component.get("component_id")
        }
        values["fgd_legacy_amount_groups"] = [
            str(unit.get("instance_id"))
            for unit in self._process_rows.get("fgd", ())
            if unit.get("legacy_component_amounts")
        ]
        values["fgd_legacy_missing_reagent_names"] = [
            str(unit.get("instance_id"))
            for unit in self._process_rows.get("fgd", ())
            if unit.get("legacy_missing_reagent_name")
        ]
        values["process_instances"] = {
            prefix: [
                {
                    "instance_id": str(row["instance_id"]),
                    "instance_name": row["instance_name"].text() if isinstance(row.get("instance_name"),QLineEdit) else None,
                    "component_ids": [
                        str(component["component_id"])
                        for component in row.get("components", [])
                        if isinstance(component, dict) and component.get("component_id")
                    ],
                    "material_ids": [
                        str(material["line_id"])
                        for material in row.get("materials", [])
                        if isinstance(material, dict) and material.get("line_id")
                    ],
                }
                for row in rows
            ]
            for prefix, rows in self._process_rows.items()
        }
        values["exported_electricity_line_ids"] = [
            str(_value(row["id"]) or row["default_line_id"])
            for row in self._output_electricity_rows
        ]
        values["heat_line_ids"] = {
            prefix: [str(_value(row["id"]) or row["default_line_id"]) for row in rows]
            for prefix, rows in self._heat_rows.items()
        }
        values["heat_legacy_factor_overrides"] = {
            prefix: [bool(row.get("legacy_factor_override")) for row in rows]
            for prefix, rows in self._heat_rows.items()
        }
        values["business_fingerprint_version"] = 2
        values["steam_input_version"] = 2
        values["material_execution_version"] = getattr(self, "_material_execution_version", "MATERIAL_V2")
        original_material = getattr(self, "_material_upgrade_original_state", None)
        if original_material is not None:
            values["material_upgrade_original_state"] = original_material
        values["material_source_drafts"] = {
            "version": 2,
            "processes": {
                prefix: {str(process["instance_id"]): {
                    str(material["line_id"]): {
                        key: dict(material[key].property("materialDrafts") or {})
                        for key in ("fixed_carbon_source", "volatile_matter_source")
                    } for material in process.get("materials", ())
                } for process in self._process_rows.get(prefix, ())}
                for prefix in _PROCESS_MATERIAL_ROLES
            },
            "unresolved": getattr(self, "_material_drafts_unresolved", {}),
        }
        values["material_legacy_values_unresolved"] = getattr(self, "_material_legacy_values_unresolved", {})
        values["fgd_legacy_unresolved"] = getattr(self, "_fgd_legacy_unresolved", {})
        values["fgd_upgrade_original_state"] = getattr(self, "_fgd_upgrade_original_state", None)
        values["fgd_source_drafts"] = {str(unit["instance_id"]): {
            str(component["component_id"]): {"source_drafts": component.get("source_drafts", {}),
                "identity_drafts": component.get("identity_drafts", {}), "business_touched": bool(component.get("business_touched"))}
            for component in unit.get("components", ())} for unit in self._process_rows.get("fgd", ())}
        values["fgd_identities"] = {str(unit["instance_id"]): {"facility_id": unit.get("facility_id"),
            "facility_name": unit["facility_selector"].currentText() or unit.get("facility_name"),
            "batch_id": unit.get("batch_id"), "execution_version": unit.get("execution_version", "FGD_V1")}
            for unit in self._process_rows.get("fgd", ())}
        values["fume_execution_version"] = getattr(self, "_fume_execution_version", "FUME_V2")
        values["fume_upgrade_original_state"] = getattr(self, "_fume_upgrade_original_state", None)
        values["fume_identities"] = {str(row["instance_id"]): {
            "source_id": row["source_selector"].currentData(), "source_name": row["source_selector"].currentText(),
            "boundary_id": row["boundary_selector"].currentData(), "boundary_name": row["boundary_selector"].currentText(),
            "segment_id": row["segment_id"], "business_touched": bool(row.get("business_touched"))} for row in self._process_rows.get("fume", ())}
        return values

    @staticmethod
    def _fgd_state_key(unit, component):
        return json.dumps([str(unit["instance_id"]), str(component["component_id"])], separators=(",", ":"))

    def _fgd_saved_entry(self, saved, unit, component, default=None):
        key = self._fgd_state_key(unit, component)
        if key in saved:
            return saved[key]
        old = str(component["component_id"])
        count = sum(str(item["component_id"]) == old for row in self._process_rows.get("fgd", ()) for item in row.get("components", ()))
        if count == 1:
            return saved.get(old, default)
        if old in saved:
            unresolved = dict(getattr(self, "_fgd_legacy_unresolved", {}) or {})
            projections = list(unresolved.get("projections", ()))
            if saved not in projections:
                projections.append(dict(saved))
            unresolved["projections"] = projections
            self._fgd_legacy_unresolved = unresolved
            component["_widget"].setToolTip("历史脱硫来源与多个批次组分存在重复对应，原信息已保留待核实，未自动采用。")
        return default

    def _rebuild_fgd_facility_choices(self):
        """Rebuild Presentation choices from all saved/used stable identities."""
        rows = self._process_rows.get("fgd", ())
        known_names = {}
        for unit in rows:
            selector = unit.get("facility_selector")
            if isinstance(selector, QComboBox):
                for index in range(selector.count()):
                    known_names.setdefault(selector.itemData(index), selector.itemText(index))
        facilities = {}
        for unit in rows:
            identifier = unit.get("facility_id")
            if not identifier or identifier in facilities:
                continue
            name = unit.get("facility_name") or known_names.get(identifier)
            unresolved = not bool(name)
            facilities[identifier] = (name or f"已保存脱硫设施 {len(facilities)+1}（名称待核实）", unresolved)
        for unit in rows:
            selector = unit.get("facility_selector")
            if not isinstance(selector, QComboBox):
                continue
            blocker = QSignalBlocker(selector)
            selector.clear()
            for identifier, (name, _unresolved) in facilities.items():
                selector.addItem(name, identifier)
            selector.setCurrentIndex(selector.findData(unit.get("facility_id")))
            del blocker
            selected = facilities.get(unit.get("facility_id"))
            selector.setToolTip("旧项目未保存设施名称，原设施对应关系已保留，请核实名称。" if selected and selected[1] else "")
            unit["facility_name"] = selector.currentText() or None

    def _restore_fgd_form_modes(self, state: dict[str, object]) -> None:
        self._fgd_upgrade_original_state = state.get("fgd_upgrade_original_state")
        saved_modes = state.get("fgd_ratio_modes")
        if not isinstance(saved_modes, dict):
            saved_modes = {}
        saved_legacy_amounts = state.get("fgd_legacy_amount_groups", [])
        if not isinstance(saved_legacy_amounts, list):
            saved_legacy_amounts = []
        saved_legacy_names = state.get("fgd_legacy_missing_reagent_names", [])
        if not isinstance(saved_legacy_names, list):
            saved_legacy_names = []
        legacy_project = bool(state and isinstance(state.get("process_instances"), dict))
        # Assign all identities before building any selector, including facilities
        # whose first owning batch was deleted. Do not select an unrelated first item.
        for unit in self._process_rows.get("fgd", ()):
            identity = state.get("fgd_identities", {}).get(str(unit.get("instance_id", "")), {})
            unit.update({"facility_id": identity.get("facility_id"), "facility_name": identity.get("facility_name"),
                         "batch_id": identity.get("batch_id"), "execution_version": identity.get("execution_version", "FGD_V1")})
        self._rebuild_fgd_facility_choices()
        for unit in self._process_rows.get("fgd", ()):
            instance_id = str(unit.get("instance_id", ""))
            group_amount = unit.get("group_amount")
            name_widget = unit.get("reagent_name")
            if instance_id in saved_legacy_names:
                unit["legacy_missing_reagent_name"] = True
            elif (
                legacy_project
                and isinstance(name_widget, QLineEdit)
                and name_widget.objectName() not in state
            ):
                old_amounts = [
                    component["cal"].text().strip()
                    for component in unit.get("components", [])
                    if isinstance(component, dict) and isinstance(component.get("cal"), QLineEdit)
                ]
                group_value = group_amount.text().strip() if isinstance(group_amount, QLineEdit) else ""
                if group_value or any(old_amounts):
                    unit["legacy_missing_reagent_name"] = True
            if isinstance(group_amount, QLineEdit):
                amount_key = group_amount.objectName()
                if instance_id in saved_legacy_amounts:
                    self._set_fgd_legacy_amounts(unit, True)
                elif legacy_project and amount_key not in state:
                    components = unit.get("components", [])
                    amounts = [
                        component["cal"].text().strip()
                        for component in components
                        if isinstance(component, dict) and isinstance(component.get("cal"), QLineEdit)
                    ]
                    present = [value for value in amounts if value]
                    if present and (len(present) != len(amounts) or len(set(present)) > 1):
                        self._set_fgd_legacy_amounts(unit, True)
                    elif present and len(present) == len(amounts):
                        group_amount.setText(present[0])
            identity = state.get("fgd_identities", {}).get(instance_id, {})
            unit.update({"facility_id": identity.get("facility_id"), "batch_id": identity.get("batch_id"),
                         "execution_version": identity.get("execution_version", "FGD_V1")})
            if isinstance(unit.get("upgrade_button"), QPushButton):
                unit["upgrade_button"].setVisible(unit["execution_version"] != "FGD_V2")
            facility = unit.get("facility_selector")
            if isinstance(facility, QComboBox):
                index = facility.findData(unit["facility_id"])
                facility.setCurrentIndex(index)
            components = unit.get("components", [])
            for component in components:
                if not isinstance(component, dict):
                    continue
                component_id = str(component.get("component_id", ""))
                stored_drafts = state.get("fgd_source_drafts", {}).get(instance_id, {}).get(component_id, {})
                component["source_drafts"] = stored_drafts.get("source_drafts", {})
                component["identity_drafts"] = stored_drafts.get("identity_drafts", {})
                component["business_touched"] = stored_drafts.get("business_touched") is True
                saved = self._fgd_saved_entry(saved_modes, unit, component)
                for field in ("i", "tr"):
                    mode_combo = component.get(f"{field}_source")
                    edit = component.get(field)
                    if not isinstance(mode_combo, QComboBox) or not isinstance(edit, QLineEdit):
                        continue
                    mode = saved.get(field) if isinstance(saved, dict) else None
                    has_saved_mode = isinstance(saved, dict) and field in saved
                    if mode not in {"STANDARD_DEFAULT", "CALCULATED", "MEASURED", "USER_DEFINED", "STD", "CALC", "CATALOG"}:
                        mode = "USER_DEFINED" if legacy_project and not has_saved_mode and edit.text().strip() else None
                    blocker = QSignalBlocker(mode_combo)
                    mode_combo.setCurrentIndex(mode_combo.findData(mode) if mode is not None else -1)
                    del blocker
                    component[f"{field}_source_mode"] = mode
                    self._refresh_fgd_ratio_control(component, field)
                    self._refresh_fgd_factor_reference(component)

    def _restore_form_state(
        self,
        state: dict[str, object],
        *,
        portable_values: dict[str, object] | None = None,
    ) -> None:
        self._fgd_legacy_unresolved = state.get("fgd_legacy_unresolved", {})
        self._material_execution_version = state.get("material_execution_version", "MATERIAL_V1")
        self._material_upgrade_original_state = state.get("material_upgrade_original_state")
        self._restoring_workspace = True
        self._external_state_recorded = bool(state.get("external_state_recorded", not bool(state)))
        self._external_known_facts = dict(state.get("external_known_facts", {}))
        active_before_restore = self._unit() if self._workspace.units else None
        legacy_fingerprint_matches = bool(
            active_before_restore is not None
            and active_before_restore.input_fingerprint
            and state.get("business_fingerprint_version") != 2
            and active_before_restore.input_fingerprint == self._fingerprint_state(state)
        )
        default_state = self._default_form_state
        self._restore_legacy_electricity_rows(state, default_state)
        self._restore_fuel_rows(state, default_state)
        self._restore_process_rows(state, default_state)
        self._restore_legacy_energy_line_ids(state, default_state)
        material_owners = self._restore_form_values(state, default_state, portable_values)
        self._restore_carbonate_confirmations(state, default_state)
        self._restore_fume_identities(state)
        self._restore_energy_form_values(state, default_state)
        self._refresh_external_controls()
        self.boundary_confirmed.setChecked(True)
        self.scope_exclusion_notice.setVisible(
            self.other_activity_present.isChecked() or self.transport_present.isChecked()
        )
        self.validation_list.clear()
        self.quality_card.setVisible(False)
        self.result_card.setVisible(False)
        self.result_line_details.setVisible(False)
        self._calculation_has_result = False
        for card in self._source_cards.values():
            card.check_result_label.clear()
        self._restore_material_drafts(state, material_owners)
        self._restoring_workspace = False
        self._input_dirty = False
        self._refresh_heat_factor_details()
        self._refresh_electricity_rows()
        self._refresh_source_cards()
        if legacy_fingerprint_matches and active_before_restore is not None and active_before_restore.result_snapshot is not None:
            migrated_fingerprint = self._current_business_fingerprint()
            if migrated_fingerprint is not None:
                current_unit = self._unit()
                units = list(self._workspace.units)
                units[self._active_unit_index] = replace(
                    current_unit,
                    form_state=self._capture_form_state(),
                    input_fingerprint=migrated_fingerprint,
                )
                self._workspace = replace(self._workspace, units=tuple(units))
        self._restore_unit_result()

    def _restore_legacy_electricity_rows(self, state: dict[str, object], default_state: dict[str, object]) -> None:
        for row in tuple(self._electricity_rows):
            self._remove_electricity_row(row)
        self._electricity_row_serial = 0
        stored_electricity_rows = state.get("electricity_rows")
        if isinstance(stored_electricity_rows, list):
            for stored in stored_electricity_rows or [{}]:
                row_key = str(stored.get("row_key", "")) if isinstance(stored, dict) else ""
                self._add_electricity_row(row_key=row_key or None)
            for row, stored in zip(self._electricity_rows, stored_electricity_rows):
                if not isinstance(stored, dict):
                    continue
                row.detail_id.setText(str(stored.get("detail_id", row.detail_id.text())))
                row.amount.setText(str(stored.get("amount", "")))
                for combo, key in (
                    (row.acquisition, "acquisition"),
                    (row.attribute, "attribute"),
                    (row.proof_type, "proof_type"),
                    (row.proof_status, "proof_status"),
                ):
                    choices = stored.get("choices")
                    if isinstance(choices, dict) and key in choices:
                        self._restore_draft_choice(combo, choices[key])
                        continue
                    index = stored.get(key)
                    if isinstance(index, int) and 0 <= index < combo.count():
                        combo.setCurrentIndex(index)
        else:
            electricity_count = state.get("electricity_row_count", default_state.get("electricity_row_count", 1))
            try:
                electricity_count = max(1, int(electricity_count))
            except (TypeError, ValueError):
                electricity_count = 1
            for _ in range(electricity_count):
                self._add_electricity_row()

    def _restore_fuel_rows(self, state: dict[str, object], default_state: dict[str, object]) -> None:
        for row in tuple(self._fuel_rows):
            self.fuel_rows_layout.removeWidget(row)
            row.setParent(None)
            row.deleteLater()
        self._fuel_rows.clear()
        self._fuel_row_serial = 0
        self._fields.pop("fuel_id", None)
        self._fields.pop("fuel_path", None)
        self._fields.pop("fuel_activity", None)
        self._fields.pop("fuel_carbon", None)
        self._fields.pop("fuel_oxidation", None)
        stored_fuel_rows = state.get("fuel_rows", default_state.get("fuel_rows", []))
        if not isinstance(stored_fuel_rows, list):
            stored_fuel_rows = default_state.get("fuel_rows", [])
        if not isinstance(stored_fuel_rows, list):
            stored_fuel_rows = []
        for _ in range(max(1, len(stored_fuel_rows))):
            self._add_fuel_row()
        for row, stored in zip(self._fuel_rows, stored_fuel_rows):
            if not isinstance(stored, dict):
                continue
            stored_row_key = stored.get("row_key")
            if isinstance(stored_row_key, str) and stored_row_key:
                row.row_key = stored_row_key
            row.internal_id.setText(str(stored.get("id", row.internal_id.text())))
            fuel_name = stored.get("fuel_name")
            type_value = stored.get("type_value")
            selected_fuel_type = None
            if isinstance(type_value, str):
                try:
                    selected_fuel_type = FuelType(type_value)
                except ValueError:
                    selected_fuel_type = None
            if selected_fuel_type is None:
                old_index = stored.get("type")
                selected_fuel_type = legacy_fuel_type(old_index)
            if isinstance(fuel_name, str):
                row.fuel_type.setEditText(fuel_name)
            elif selected_fuel_type is not None:
                selected_index = row.fuel_type.findData(selected_fuel_type)
                if selected_index >= 0:
                    row.fuel_type.setCurrentIndex(selected_index)
                else:
                    row.fuel_type.setEditText(str(stored.get("fuel_label", "")))
            for key,combo,legacy_reader in (("path",row.path,legacy_fuel_path),("carbon_basis",row.carbon_basis,legacy_carbon_basis)):
                value = stored.get(f"{key}_value") or legacy_reader(stored.get(key))
                index = combo.findData(value)
                if index >= 0:
                    combo.setCurrentIndex(index)
            for widget, key in ((row.activity, "activity"), (row.carbon, "carbon"),
                                (row.carbon_direct, "carbon_direct"),
                                (row.oxidation, "oxidation"), (row.lower_heating_value, "lower_heating_value"),
                                (row.source_reference, "source_reference")):
                widget.setText(str(stored.get(key, "")))
            row.custom_name.setText(str(stored.get("fuel_label", "")))
            row._legacy_custom_identity = bool(stored.get("legacy_custom_identity", stored.get("custom_mode", False)))
            row._committed_name = str(stored.get("confirmed_name", row.fuel_type.currentText().strip()))
            row.fuel_type.restore_confirmation(row._committed_name)
            row._last_path = getattr(row.path.currentData(), "value", row.path.currentData())
            row._activity_drafts = dict(stored.get("activity_drafts", {})) if isinstance(stored.get("activity_drafts", {}), dict) else {}
            saved_source_drafts = stored.get("parameter_source_drafts", [])
            legacy_context = self._fuel_draft_context(row)
            if isinstance(saved_source_drafts, list):
                saved_source_drafts = [
                    {**draft, "identity": legacy_context[0], "path": legacy_context[1],
                     "basis": self._fuel_draft_scope(legacy_context, draft.get("field"))[2]}
                    if isinstance(draft, dict) and "identity" not in draft else draft
                    for draft in saved_source_drafts
                ]
            row.parameter_drafts.restore(saved_source_drafts, legacy_context=legacy_context)
            row._parameter_draft_context = legacy_context
            row._legacy_source_modes.clear()
            source_controls = (
                ("lhv", row.lhv_source),
                ("carbon", row.carbon_source),
                ("direct_carbon", row.direct_carbon_source),
                ("oxidation", row.oxidation_source),
            )
            legacy_source_indexes = {
                0: "STANDARD_DEFAULT", 1: "CALCULATED", 2: "MEASURED", 3: "USER_DEFINED",
            }
            for source_key, combo in source_controls:
                stored_index_key = f"{source_key}_source"
                # Direct carbon had a separate control in intermediate V2 state;
                # its historical four-item order is still understood here.
                stored_kind = stored.get(f"{source_key}_source_kind")
                if stored_kind not in {
                    "STANDARD_DEFAULT", "CALCULATED", "MEASURED", "USER_DEFINED",
                    "OFFICIAL_PUBLISHED", "PROJECT_SPECIFIED",
                }:
                    index = stored.get(stored_index_key)
                    stored_kind = legacy_source_indexes.get(index) if isinstance(index, int) else None
                if stored_kind is None and source_key == "direct_carbon":
                    basis_index = stored.get("carbon_basis")
                    if basis_index == 1:
                        legacy_carbon_index = stored.get("carbon_source")
                        stored_kind = legacy_source_indexes.get(legacy_carbon_index) if isinstance(legacy_carbon_index, int) else None
                if stored_kind is None:
                    continue
                combo_index = combo.findData(stored_kind)
                if combo_index >= 0:
                    combo.setCurrentIndex(combo_index)
                    row._legacy_source_modes.pop(source_key, None)
                else:
                    row._legacy_source_modes[source_key] = str(stored_kind)
            stored_source = stored.get("parameter_source")
            if stored_source in {"AUTO", "MEASURED", "STANDARD_DEFAULT"}:
                row.parameter_source = str(stored_source)
            if not any(
                key in stored for key in (
                    "lhv_source", "carbon_source", "oxidation_source", "direct_carbon_source",
                    "lhv_source_kind", "carbon_source_kind", "oxidation_source_kind", "direct_carbon_source_kind",
                )
            ):
                legacy_factors = self._fuel_default_factors(row)
                legacy_factor_map = dict(zip(("lhv", "carbon", "oxidation"), legacy_factors or (None, None, None)))
                legacy_inputs = {
                    "lhv": row.lower_heating_value.text().strip(),
                    "carbon": row.carbon.text().strip(),
                    "oxidation": row.oxidation.text().strip(),
                }
                legacy_defaults = {
                    "lhv": "" if legacy_factor_map["lhv"] is None else str(legacy_factor_map["lhv"].value),
                    "carbon": "" if legacy_factor_map["carbon"] is None else str(legacy_factor_map["carbon"].value),
                    "oxidation": "" if legacy_factor_map["oxidation"] is None else str(
                        self.calculator.policy.multiply(legacy_factor_map["oxidation"].value, 100)
                    ),
                }
                for key, combo in (("lhv", row.lhv_source), ("carbon", row.carbon_source), ("oxidation", row.oxidation_source)):
                    value = legacy_inputs[key]
                    if not value and legacy_factor_map[key] is not None:
                        mode = "STANDARD_DEFAULT"
                    elif value and value == legacy_defaults[key] and not row.source_reference.text().strip():
                        mode = "STANDARD_DEFAULT"
                    elif value:
                        mode = "MEASURED"
                    else:
                        mode = None
                    self._restore_fuel_source_mode(row, key, mode)
            row._update_custom_name_visibility()
            self._refresh_fuel_row(row)

    def _restore_process_rows(self, state: dict[str, object], default_state: dict[str, object]) -> None:
        stored_processes = state.get("process_instances", default_state.get("process_instances", {}))
        if not isinstance(stored_processes, dict):
            stored_processes = default_state.get("process_instances", {})
        for prefix, rows in self._process_rows.items():
            for old_row in tuple(rows):
                old_widget = old_row.get("widget")
                if isinstance(old_widget, QWidget):
                    old_widget.setParent(None)
                    old_widget.deleteLater()
            rows.clear()
            self._material_controls.pop(prefix, None)
            for key in tuple(self._material_controls):
                if key.startswith(f"{prefix}@"):
                    self._material_controls.pop(key, None)
            for key in tuple(self._fields):
                if key.startswith(f"{prefix}@") or key.startswith(f"{prefix}."):
                    self._fields.pop(key, None)
            saved_rows = stored_processes.get(prefix, []) if isinstance(stored_processes, dict) else []
            if not isinstance(saved_rows, list):
                saved_rows = []
            for saved in saved_rows:
                if not isinstance(saved, dict):
                    continue
                instance_id = saved.get("instance_id")
                if not isinstance(instance_id, str) or not instance_id:
                    continue
                component_ids = saved.get("component_ids", [])
                if not isinstance(component_ids, list) or any(not isinstance(value, str) for value in component_ids):
                    component_ids = []
                material_ids = saved.get("material_ids")
                if material_ids is not None and (
                    not isinstance(material_ids, list)
                    or any(not isinstance(value, str) for value in material_ids)
                ):
                    material_ids = None
                self._add_process_row(
                    prefix,
                    instance_id=instance_id,
                    instance_name=str(saved.get("instance_name") or "") or None,
                    component_ids=tuple(component_ids),
                    material_ids=tuple(material_ids) if material_ids is not None else None,
                    default_material_categories=False,
                )
            self._bind_process_aliases(prefix)

    def _restore_legacy_energy_line_ids(self, state: dict[str, object], default_state: dict[str, object]) -> None:
        stored_output_ids = state.get("exported_electricity_line_ids", default_state.get("exported_electricity_line_ids", []))
        if not isinstance(stored_output_ids, list) or any(not isinstance(item, str) for item in stored_output_ids):
            stored_output_ids = default_state.get("exported_electricity_line_ids", [])
        if not stored_output_ids:
            stored_output_ids = ["exported-electricity-1"]
        while len(self._output_electricity_rows) > len(stored_output_ids):
            row = self._output_electricity_rows[-1]
            widget = row["widget"]
            if isinstance(widget, QWidget):
                self._remove_output_electricity_row(widget)
        while len(self._output_electricity_rows) < len(stored_output_ids):
            self._add_output_electricity_row(line_id=stored_output_ids[len(self._output_electricity_rows)])
        for row, line_id in zip(self._output_electricity_rows, stored_output_ids):
            if line_id:
                row["default_line_id"] = line_id
        self._bind_output_electricity_aliases()

        stored_heat_ids = state.get("heat_line_ids", default_state.get("heat_line_ids", {}))
        if not isinstance(stored_heat_ids, dict):
            stored_heat_ids = default_state.get("heat_line_ids", {})
        for prefix, rows in self._heat_rows.items():
            saved_ids = stored_heat_ids.get(prefix, []) if isinstance(stored_heat_ids, dict) else []
            if not isinstance(saved_ids, list) or any(not isinstance(item, str) for item in saved_ids):
                saved_ids = default_state.get("heat_line_ids", {}).get(prefix, [])
            if not saved_ids:
                saved_ids = [f"{prefix.replace('_', '-')}-1"]
            while len(rows) > len(saved_ids):
                row_widget = rows[-1]["widget"]
                if isinstance(row_widget, QWidget):
                    self._remove_heat_row(prefix, row_widget)
            while len(rows) < len(saved_ids):
                self._add_heat_row(prefix, line_id=saved_ids[len(rows)])
            for row, line_id in zip(rows, saved_ids):
                if line_id:
                    row["default_line_id"] = line_id
            self._bind_heat_aliases(prefix)

    def _restore_form_values(
        self, state: dict[str, object], default_state: dict[str, object],
        portable_values: dict[str, object] | None,
    ) -> dict[str, list[tuple[str, dict[str, object], dict[str, object]]]]:
        by_name: dict[str, QWidget] = {}
        for widget in self.findChildren(QWidget):
            if widget.objectName():
                by_name[widget.objectName()] = widget
        material_owners = {}
        for prefix in _PROCESS_MATERIAL_ROLES:
            for process in self._process_rows.get(prefix, ()):
                for material in process.get("materials", ()):
                    material_owners.setdefault(str(material["line_id"]), []).append((prefix, process, material))
        self._material_legacy_values_unresolved = dict(state.get("material_legacy_values_unresolved", {}) or {})
        for line_id, owners in material_owners.items():
            for prefix, process, material in owners:
                scope = f"{prefix}_{process['instance_id']}_"
                for control in material.values():
                    if not isinstance(control, (QLineEdit, QComboBox)):
                        continue
                    legacy_name = control.objectName().replace(scope, f"{prefix}_", 1)
                    if len(owners) == 1:
                        by_name.setdefault(legacy_name, control)
                    elif legacy_name in state:
                        self._material_legacy_values_unresolved[legacy_name] = state[legacy_name]
        def apply_values(values: dict[str, object]) -> None:
            for name, value in values.items():
                widget = by_name.get(name)
                if widget is None:
                    continue
                if isinstance(widget, QComboBox) and name == "enterpriseNameInput" and isinstance(value, str):
                    widget.setEditText(value)
                elif isinstance(widget, QComboBox) and isinstance(value, int) and 0 <= value < widget.count():
                    widget.setCurrentIndex(value)
                else:
                    if isinstance(widget, QSpinBox) and isinstance(value, bool):
                        value = int(value)  # Historical widget state accepted bool as int.
                    self._restore_draft_field(widget, value)

        # A blank unit must not inherit controls from the previously active unit.
        apply_values(default_state)
        apply_values(state)
        if portable_values is not None:
            self._restore_portable_values(portable_values)
        return material_owners

    def _restore_carbonate_confirmations(self, state: dict[str, object], default_state: dict[str, object]) -> None:
        c2_texts = state.get("fgd_carbonate_texts", default_state.get("fgd_carbonate_texts", {}))
        c2_confirmations = state.get("fgd_carbonate_confirmations", {})
        c2_provenance = state.get("fgd_factor_provenance", {})
        if not isinstance(c2_confirmations, dict):
            c2_confirmations = {}
        if not isinstance(c2_provenance, dict):
            c2_provenance = {}
        if isinstance(c2_texts, dict):
            for unit in self._process_rows.get("fgd", ()):
                for component in unit.get("components", ()):
                    if not isinstance(component, dict):
                        continue
                    selector = component.get("carbonate_type")
                    component_id = component.get("component_id")
                    component_key = str(component_id) if component_id else ""
                    text = self._fgd_saved_entry(c2_texts, unit, component, "")
                    saved_confirmation = self._fgd_saved_entry(c2_confirmations, unit, component, {})
                    saved = self._fgd_saved_entry(c2_provenance, unit, component, {})
                    if not isinstance(saved_confirmation, dict):
                        saved_confirmation = {}
                    if not isinstance(saved, dict):
                        saved = {}
                    saved_confirmed_name = saved_confirmation.get("confirmed_name")
                    legacy_identity = saved_confirmation.get("legacy_custom_identity")
                    if legacy_identity is None:
                        legacy_identity = saved.get("legacy_custom_identity")
                    if legacy_identity is None and component_key:
                        legacy_identity = state.get(f"fgdCustomMode_{component_key}", False)
                    legacy_identity = legacy_identity is True
                    if not isinstance(text, str):
                        text = selector.currentText() if isinstance(selector, NameSelector) else ""
                    if text == "未选择碳酸盐种类":
                        text = ""
                    if isinstance(selector, NameSelector):
                        match_name = saved_confirmed_name if isinstance(saved_confirmed_name, str) else text
                        option = None if legacy_identity else self._carbonate_option_for_text(match_name)
                        if isinstance(saved_confirmed_name, str):
                            confirmed_name = saved_confirmed_name
                        elif option is not None:
                            confirmed_name = str(option.label)
                        else:
                            confirmed_name = text
                        unconfirmed_draft = bool(
                            text and confirmed_name
                            and normalized_name(text) != normalized_name(confirmed_name)
                        )
                        selector.setProperty("legacyCustomIdentity", legacy_identity)
                        selector.setProperty("confirmedName", confirmed_name)
                        blocker = QSignalBlocker(selector)
                        if unconfirmed_draft or legacy_identity or option is None:
                            selector.setEditText(text or "未选择碳酸盐种类")
                            display_confirmation = confirmed_name or "未选择碳酸盐种类"
                        else:
                            index = next(
                                (i for i in range(1, selector.count())
                                 if getattr(selector.itemData(i), "subject_id", None) == option.subject_id),
                                -1,
                            )
                            selector.setCurrentIndex(index if index >= 0 else 0)
                            display_confirmation = chemical_label(str(option.label))
                            confirmed_name = str(option.label)
                        del blocker
                        selector.restore_confirmation(display_confirmation)
                        component["confirmed_name"] = confirmed_name
                        component["legacy_custom_identity"] = legacy_identity
                        component["input_origin"] = (
                            InputOrigin.CATALOG if option is not None and not legacy_identity
                            else InputOrigin.CUSTOM if confirmed_name else None
                        )
                    factor_widget = component.get("ef1")
                    factor_source = component.get("ef1_source")
                    mode = saved.get("mode")
                    factor_id = saved.get("factor_id")
                    has_saved_mode = "mode" in saved
                    if mode not in {"STANDARD_DEFAULT", "CALCULATED", "MEASURED", "USER_DEFINED", "STD", "CALC", "CATALOG"} and not has_saved_mode and isinstance(factor_widget, QLineEdit) and factor_widget.text().strip():
                        # Older workspaces persisted a factor amount without a
                        # source selection. Preserve its previous measured-value
                        # meaning; never relabel it as a catalog default.
                        mode = "MEASURED"
                    else:
                        mode = mode if mode in {"STANDARD_DEFAULT", "CALCULATED", "MEASURED", "USER_DEFINED", "STD", "CALC", "CATALOG"} else None
                    if isinstance(factor_source, QComboBox):
                        blocker = QSignalBlocker(factor_source)
                        factor_source.setCurrentIndex(factor_source.findData(mode) if mode is not None else -1)
                        del blocker
                    component["factor_mode"] = mode
                    component["catalog_factor_id"] = factor_id if mode in {"STANDARD_DEFAULT", "STD", "CATALOG"} else None
                    if isinstance(factor_widget, QLineEdit):
                        factor_widget.setReadOnly(mode != "MEASURED")
                    self._refresh_fgd_factor_reference(component)
        self._restore_fgd_form_modes(state)

    def _restore_fume_identities(self, state: dict[str, object]) -> None:
        self._fume_execution_version = state.get("fume_execution_version", "FUME_V1")
        self._fume_upgrade_original_state = state.get("fume_upgrade_original_state")
        saved_fumes = state.get("fume_identities", {})
        for row in self._process_rows.get("fume", ()):
            identity = saved_fumes.get(str(row["instance_id"]), {})
            if identity:
                row["segment_id"] = identity["segment_id"]
                row["business_touched"] = bool(identity.get("business_touched"))
                for key in ("source", "boundary"):
                    combo = row[key+"_selector"]
                    with QSignalBlocker(combo):
                        combo.clear()
                        combo.addItem(identity[key+"_name"], identity[key+"_id"])
            self._refresh_fume_row_mode(row)
        self._rebuild_fume_choices()
        for unit in self._process_rows.get("fgd", ()):
            for component in unit.get("components", ()):
                combo = component.get("ef1_source")
                if isinstance(combo, QComboBox):
                    self._apply_source_policy(combo, component["_widget"], self._fgd_source_policy(component, "ef1"))

    def _restore_energy_form_values(self, state: dict[str, object], default_state: dict[str, object]) -> None:
        legacy_steam_state = not isinstance(state.get("steam_input_version"), int) or state.get("steam_input_version", 0) < 2
        if legacy_steam_state:
            self._convert_legacy_steam_amounts_to_tonnes()
            for prefix, rows in self._heat_rows.items():
                for row in rows:
                    enthalpy = row.get("enthalpy")
                    mode = row.get("enthalpy_mode")
                    if isinstance(enthalpy, QLineEdit) and enthalpy.text().strip() and isinstance(mode, QComboBox):
                        mode.setCurrentIndex(mode.findData("MANUAL"))
                    self._set_legacy_heat_factor_mode(row)
        else:
            legacy_overrides = state.get("heat_legacy_factor_overrides", {})
            if isinstance(legacy_overrides, dict):
                for prefix, rows in self._heat_rows.items():
                    values = legacy_overrides.get(prefix, [])
                    if isinstance(values, list):
                        for row, value in zip(rows, values):
                            row["legacy_factor_override"] = value is True
        self._refresh_all_heat_enthalpy_previews()
        if isinstance(state.get("energy_rows"), list):
            self._restore_unified_energy_rows(state.get("energy_rows"))
        elif not state and isinstance(default_state.get("energy_rows"), list):
            self._restore_unified_energy_rows(default_state.get("energy_rows"))
        else:
            self._migrate_legacy_energy_rows()

    def _restore_material_drafts(
        self, state: dict[str, object],
        material_owners: dict[str, list[tuple[str, dict[str, object], dict[str, object]]]],
    ) -> None:
        drafts = state.get("material_source_drafts", {})
        drafts = drafts if isinstance(drafts, dict) else {}
        scoped = drafts.get("version") == 2 and isinstance(drafts.get("processes"), dict)
        self._material_drafts_unresolved = dict(drafts.get("unresolved", {}) or {}) if scoped else dict(drafts)
        for line_id, owners in material_owners.items():
            for prefix, process, material in owners:
                if scoped:
                    saved = drafts["processes"].get(prefix, {}).get(str(process["instance_id"]), {}).get(line_id, {})
                elif len(owners) == 1:
                    saved = drafts.get(line_id, {})
                    self._material_drafts_unresolved.pop(line_id, None)
                else:
                    saved = {}
                saved = saved if isinstance(saved, dict) else {}
                for key in ("fixed_carbon_source", "volatile_matter_source"):
                    source = material[key]
                    source.setProperty("materialDrafts", dict(saved.get(key, {}) or {}))
                    source.setProperty("materialPreviousSource", getattr(source.currentData(), "value", source.currentData()))
                    pending = self._material_drafts_unresolved.get(line_id, {})
                    if isinstance(pending, dict) and isinstance(pending.get(key), dict):
                        labels = {"MEASURED": "实测值", "CHEMICAL_CALCULATION": "计算值"}
                        facts = "；".join(f"{labels.get(k, '历史来源')}：{v}" for k, v in pending[key].items())
                        source.setToolTip("历史来源草稿有多条物料对应，未自动采用，请核实：" + facts)
        if self._material_drafts_unresolved or self._material_legacy_values_unresolved:
            self.quality_card.setVisible(True)
            self.validation_list.addTopLevelItem(QTreeWidgetItem(["部分历史物料草稿无法唯一对应，已保留但未自动采用；请查看来源提示并核实原输入。"]))
