"""Handle fuel controls and source selection."""

from __future__ import annotations

import logging
from decimal import InvalidOperation

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import QComboBox, QLineEdit, QPushButton, QVBoxLayout, QWidget

from packages.application.carbon_material_input_sources import confirmed_fuel_option, resolve_bound_default_factor
from packages.core import DomainValidationError
from packages.standards.carbon_material import FuelPath, FuelType
from packages.standards.carbon_material_business_policy import fuel_source_context
from packages.standards.carbon_material_input_policy import (
    InputOrigin,
    parameter_source_policy,
    FUEL_QUANTITIES,
    match_fuel_option,
)

from .carbon_material_form_fields import (
    _FUEL_C1_ACTIVITY_PATH,
    _enum,
    _domain_unit,
)
from .carbon_material_fuel import _FuelRow
from .compact_choices import SegmentedChoiceControl
from .name_selector import normalized_name
from .typed_inputs import NumericLineEdit


_LOGGER = logging.getLogger(__name__)


class _AccountingFuelControls:
    def _build_fuel_section(self, parent_layout: QVBoxLayout) -> None:
        self.fuel_rows_host = QWidget(self)
        self.fuel_rows_layout = QVBoxLayout(self.fuel_rows_host)
        self.fuel_rows_layout.setContentsMargins(0, 0, 0, 0)
        parent_layout.addWidget(self.fuel_rows_host)
        self.add_fuel_button = QPushButton("添加燃料", self)
        self.add_fuel_button.setObjectName("addFuelButton")
        self.add_fuel_button.clicked.connect(lambda: self._add_and_reveal_entry(self._add_fuel_row))
        parent_layout.addWidget(self.add_fuel_button, 0, Qt.AlignmentFlag.AlignLeft)
        self._add_fuel_row()

    def _fuel_catalog_options(self) -> tuple[object, ...]:
        queries = self._uat03_parameter_queries
        if queries is None:
            return ()
        try:
            return tuple(queries.fuel_options())
        except (AttributeError, KeyError, TypeError, ValueError):
            _LOGGER.warning("Unable to list C.1 fuel choices", exc_info=True)
            return ()

    def _bind_fuel_aliases(self, row: _FuelRow | None) -> None:
        if row is None:
            return
        direct = row.carbon_basis.currentData() == "DIRECT"
        self._fields.update({
            "fuel_id": row.internal_id,
            "fuel_path": row.path,  # type: ignore[dict-item]
            "fuel_activity": row.activity,
            "fuel_carbon": row.carbon_direct if direct else row.carbon,
            "fuel_oxidation": row.oxidation,
        })

    def _add_fuel_row(self) -> None:
        self._fuel_row_serial += 1
        row = _FuelRow(
            self._fuel_row_serial,
            self._remove_fuel_row,
            self,
            fuel_options=self._fuel_catalog_options(),
        )
        row.setProperty("layoutSample", True)
        row.factor_library_button.clicked.connect(lambda: self._open_fuel_factor_library(row))
        self._mark_search_combo_input(row.fuel_type)
        self._fuel_rows.append(row)
        self.fuel_rows_layout.addWidget(row)
        row.remove_button.setVisible(len(self._fuel_rows) > 1)
        self._bind_fuel_aliases(self._fuel_rows[0])
        row.fuel_type.name_confirmed.connect(lambda _text, _row=row: self._on_fuel_type_changed(_row, initialize_defaults=True))
        row.path.currentIndexChanged.connect(lambda _index, _row=row: self._on_fuel_path_changed(_row))
        row.restore_activity_button.clicked.connect(lambda _checked=False, _row=row: self._restore_fuel_activity_draft(_row))
        row.activity.textChanged.connect(lambda *_args, _row=row: self._refresh_fuel_activity_notice(_row))
        row.carbon_basis.currentIndexChanged.connect(lambda _index, _row=row: self._on_fuel_basis_changed(_row))
        for source_key, combo in (
            ("lhv", row.lhv_source),
            ("carbon", row.carbon_source),
            ("direct_carbon", row.direct_carbon_source),
            ("oxidation", row.oxidation_source),
        ):
            combo.currentIndexChanged.connect(
                lambda _index, _row=row, _key=source_key: self._on_fuel_source_mode_changed(_row, _key)
            )
            combo.currentIndexChanged.connect(self._mark_input_dirty)
        row.source_reference.textChanged.connect(self._mark_input_dirty)
        row.source_reference.textChanged.connect(lambda *_args: self._refresh_source_cards())
        for widget in (row.activity, row.carbon, row.carbon_direct, row.oxidation, row.lower_heating_value):
            if isinstance(widget, QLineEdit):
                if isinstance(widget, NumericLineEdit):
                    widget.defer_range_validation_to_domain()
                widget.textChanged.connect(self._mark_input_dirty)
                widget.textChanged.connect(lambda *_args: self._refresh_source_cards())
        row.fuel_type.currentIndexChanged.connect(self._mark_input_dirty)
        row.fuel_type.editTextChanged.connect(self._mark_input_dirty)
        row.path.currentIndexChanged.connect(self._mark_input_dirty)
        row.carbon_basis.currentIndexChanged.connect(self._mark_input_dirty)
        row.path.currentIndexChanged.connect(lambda *_args: self._refresh_source_cards())
        if hasattr(self, "result_card") and not self._restoring_workspace:
            self._mark_input_dirty()
        self._refresh_repeat_delete_controls()
        self._refresh_fuel_row(row, initialize_defaults=True)
        self._schedule_layout_refresh()

    def _open_fuel_factor_library(self, row: _FuelRow) -> None:
        fuel = self._fuel_option_for_row(row)
        self._open_factor_library(row.factor_library_button, activity="fuel", conditions={
            "fuel_type": row._committed_name,
            "fuel_subject_id": getattr(fuel, "subject_id", None),
            "fuel_path": self._energy_combo_value(row.path),
            "carbon_basis": row.carbon_basis.currentData(),
        })

    def _fuel_option_for_row(self, row: _FuelRow):
        return confirmed_fuel_option(
            row._fuel_options,
            row._committed_name,
            legacy_custom_identity=row._legacy_custom_identity,
        )

    @staticmethod
    def _fuel_source_mode(row: _FuelRow, source_key: str) -> str | None:
        return row._legacy_source_modes.get(source_key) or {
            "lhv": row.lhv_source,
            "carbon": row.carbon_source,
            "direct_carbon": row.direct_carbon_source,
            "oxidation": row.oxidation_source,
        }[source_key].currentData()

    @staticmethod
    def _restore_fuel_source_mode(row: _FuelRow, source_key: str, mode: str | None) -> None:
        combo = {
            "lhv": row.lhv_source,
            "carbon": row.carbon_source,
            "direct_carbon": row.direct_carbon_source,
            "oxidation": row.oxidation_source,
        }[source_key]
        index = combo.findData(mode)
        if index >= 0:
            if source_key == "oxidation":
                combo.view().setRowHidden(row._legacy_oxidation_source_index, mode != "USER_DEFINED")
            combo.setCurrentIndex(index)
            row._legacy_source_modes.pop(source_key, None)
        elif mode:
            row._legacy_source_modes[source_key] = mode

    def _fuel_draft_context(self, row: _FuelRow) -> tuple[str, str, str]:
        option = self._fuel_option_for_row(row)
        identity = "CATALOG:" + option.subject_id if option is not None else "CUSTOM:" + normalized_name(row._committed_name)
        return identity or "UNCONFIRMED", str(getattr(row.path.currentData(), "value", row.path.currentData())), "HEAT_CONTENT"

    @staticmethod
    def _fuel_draft_scope(context, field):
        return context[0], context[1], "DIRECT" if field == "direct_carbon" else "COMMON" if field == "oxidation" else "HEAT_CONTENT"

    def _capture_fuel_parameter_context(self, row: _FuelRow) -> None:
        context = getattr(row, "_parameter_draft_context", self._fuel_draft_context(row))
        for field, edit in (("lhv", row.lower_heating_value), ("carbon", row.carbon),
                            ("direct_carbon", row.carbon_direct), ("oxidation", row.oxidation)):
            mode = self._fuel_source_mode(row, field)
            scope = self._fuel_draft_scope(context, field)
            row.parameter_drafts.remember_selection(*scope, field, mode)
            if mode is not None:
                row.parameter_drafts.save(*scope, field, str(mode), edit.text())
        row.parameter_drafts.save(context[0], context[1], "COMMON", "source_reference", "TEXT", row.source_reference.text())

    def _activate_fuel_parameter_context(self, row: _FuelRow) -> None:
        context = self._fuel_draft_context(row)
        row._parameter_draft_context = context
        row._legacy_source_modes.clear()
        row._draft_explicit_unselected = set()
        for field, combo, edit in (("lhv", row.lhv_source, row.lower_heating_value),
                ("carbon", row.carbon_source, row.carbon), ("direct_carbon", row.direct_carbon_source, row.carbon_direct),
                ("oxidation", row.oxidation_source, row.oxidation)):
            scope = self._fuel_draft_scope(context, field)
            mode = row.parameter_drafts.selection(*scope, field)
            if mode == "":
                row._draft_explicit_unselected.add(field)
            blocker = QSignalBlocker(combo)
            combo.setCurrentIndex(-1)
            if mode:
                self._restore_fuel_source_mode(row, field, mode)
            edit.setText(row.parameter_drafts.load(*scope, field, mode) or "" if mode else "")
            del blocker
        row.source_reference.setText(row.parameter_drafts.load(context[0], context[1], "COMMON", "source_reference", "TEXT") or "")

    def _fuel_policy_context(self, row: _FuelRow, field_id: str):
        option = self._fuel_option_for_row(row)
        return fuel_source_context(
            field_id, resolver=self.calculator.parameter_resolver,
            origin=InputOrigin.CATALOG if option is not None else InputOrigin.CUSTOM,
            subject_id=option.subject_id if option is not None else None, accounting_period=self._period(),
        )

    def _on_fuel_source_mode_changed(self, row: _FuelRow, source_key: str) -> None:
        if self._restoring_workspace:
            return
        combo, edit = {
            "lhv": (row.lhv_source, row.lower_heating_value),
            "carbon": (row.carbon_source, row.carbon),
            "direct_carbon": (row.direct_carbon_source, row.carbon_direct),
            "oxidation": (row.oxidation_source, row.oxidation),
        }[source_key]
        previous = row._active_source_modes.get(source_key)
        current = combo.currentData()
        if previous != current and previous is not None:
            scope = self._fuel_draft_scope(getattr(row, "_parameter_draft_context", self._fuel_draft_context(row)), source_key)
            row.parameter_drafts.save(*scope, source_key, str(previous), edit.text())
            if current != "STANDARD_DEFAULT":
                edit.setText(row.parameter_drafts.load(*scope, source_key, str(current)) or "")
        row._legacy_source_modes.pop(source_key, None)
        if source_key == "oxidation":
            row.oxidation_source.view().setRowHidden(
                row._legacy_oxidation_source_index,
                row.oxidation_source.currentData() != "USER_DEFINED",
            )
        self._refresh_fuel_row(row)

    def _on_fuel_basis_changed(self, row: _FuelRow) -> None:
        self._bind_fuel_aliases(self._fuel_rows[0] if self._fuel_rows else None)
        # Switching carbon basis only changes the active input path. Catalog
        # values and the hidden calculated-path inputs remain intact for return.
        self._refresh_fuel_row(row)
        self._mark_input_dirty()

    def _recommended_fuel_activity_path(self, row: _FuelRow) -> FuelPath | None:
        option = self._fuel_option_for_row(row)
        if option is None:
            return None
        queries = self._uat03_parameter_queries
        if queries is not None:
            try:
                defaults = queries.fuel_defaults(option.subject_id, self._period())
                factor = defaults.lower_heating_value.factor if defaults.lower_heating_value is not None else None
            except (AttributeError, DomainValidationError, KeyError, TypeError, ValueError):
                factor = None
            if factor is None:
                return None
            unit = _domain_unit(str(factor.unit)).casefold()
            if unit == _domain_unit("GJ/t").casefold():
                return FuelPath.MASS
            if unit in {_domain_unit("GJ/10⁴Nm³").casefold(), _domain_unit("GJ/10⁴ Nm³").casefold()}:
                return FuelPath.VOLUME
            return None
        # Compatibility fallback for standalone pages without a Catalog/Resolver.
        fuel_type = getattr(option, "fuel_type", None)
        return _FUEL_C1_ACTIVITY_PATH.get(fuel_type) if isinstance(fuel_type, FuelType) else None

    def _preserve_fuel_activity_for_unit_change(self, row: _FuelRow, new_path: object, *, old_name: str | None = None) -> None:
        new_value = getattr(new_path, "value", new_path)
        if not self._restoring_workspace and new_value != row._last_path and row.activity.text().strip():
            key = f"{old_name or row._committed_name}|{row._last_path}"
            row._activity_drafts[key] = row.activity.text()
            row.activity.clear()
        row._last_path = new_value
        self._refresh_fuel_activity_notice(row)

    def _refresh_fuel_activity_notice(self, row: _FuelRow) -> None:
        key = f"{row._committed_name}|{getattr(row.path.currentData(), 'value', row.path.currentData())}"
        pending = bool(row._activity_drafts) and not row.activity.text().strip()
        row.activity_draft_notice.setText("计量方式已改变，请重新填写活动量；原值及原单位已保存在草稿中。" if pending else "")
        row.activity_draft_notice.setVisible(pending)
        row.activity_draft_notice.setToolTip("\n".join(f"{name}: {amount}" for name,amount in row._activity_drafts.items()))
        row.restore_activity_button.setVisible(pending and key in row._activity_drafts)

    def _restore_fuel_activity_draft(self, row: _FuelRow) -> None:
        key = f"{row._committed_name}|{getattr(row.path.currentData(), 'value', row.path.currentData())}"
        if key in row._activity_drafts:row.activity.setText(str(row._activity_drafts[key]))

    def _on_fuel_path_changed(self, row: _FuelRow) -> None:
        if self._restoring_workspace:return
        self._capture_fuel_parameter_context(row)
        self._preserve_fuel_activity_for_unit_change(row, row.path.currentData())
        self._activate_fuel_parameter_context(row)
        self._refresh_fuel_row(row, initialize_defaults=True)

    def _on_fuel_type_changed(self, row: _FuelRow, *, initialize_defaults: bool = False) -> None:
        if self._restoring_workspace:return
        old_name = row._committed_name
        new_name = row.fuel_type.currentText().strip()
        old_option = self._fuel_option_for_row(row)
        new_option = match_fuel_option(row._fuel_options, new_name)
        same_identity = (old_option is not None and new_option is not None and old_option.subject_id == new_option.subject_id) or (
            old_option is None and new_option is None and normalized_name(old_name) == normalized_name(new_name))
        if same_identity:
            row._committed_name = new_name
            self._refresh_fuel_row(row)
            return
        self._capture_fuel_parameter_context(row)
        if row.activity.text().strip():
            row._activity_drafts[f"{old_name}|{row._last_path}"] = row.activity.text()
        row.activity.clear()
        row._committed_name = new_name
        row._legacy_custom_identity = False
        standard_path = self._recommended_fuel_activity_path(row)
        blockers = [QSignalBlocker(combo) for combo in (row.path, row.carbon_basis)]
        if standard_path is not None:
            row.path.setCurrentIndex(row.path.findData(standard_path))
        row.carbon_basis.setCurrentIndex(row.carbon_basis.findData("HEAT_CONTENT"))
        blockers.clear()
        row._last_path = getattr(row.path.currentData(), "value", row.path.currentData())
        self._activate_fuel_parameter_context(row)
        self._refresh_fuel_row(row, initialize_defaults=True)
        self._refresh_fuel_activity_notice(row)
        self._mark_input_dirty()

    def _remove_fuel_row(self, row: QWidget) -> None:
        if row not in self._fuel_rows or not self._fuel_rows or row is self._fuel_rows[0]:
            return
        self._fuel_rows.remove(row)  # type: ignore[arg-type]
        self.fuel_rows_layout.removeWidget(row)
        row.setParent(None)
        row.deleteLater()
        self.fuel_rows_layout.invalidate()
        self.fuel_rows_host.updateGeometry()
        self._bind_fuel_aliases(self._fuel_rows[0])
        self._fuel_rows[0].remove_button.hide()
        self._mark_input_dirty()
        self._refresh_source_cards()
        self._schedule_layout_refresh()

    def _canonical_default_factor(self, parameter_id: str, *, energy_direction: str = "purchased_heat") -> object | None:
        resolver = self.calculator.parameter_resolver
        if resolver is None:
            return None
        try:
            context = self._heat_resolution_context(energy_direction=energy_direction)
            return resolve_bound_default_factor(resolver, parameter_id, context)
        except (AttributeError, TypeError, ValueError, DomainValidationError):
            return None

    def _fuel_default_factors(self, row: _FuelRow) -> tuple[object | None, object | None, object | None] | None:
        option = self._fuel_option_for_row(row)
        queries = self._uat03_parameter_queries
        if option is None or queries is None:
            row._default_selection_reasons = {}
            return None
        try:
            defaults = queries.fuel_defaults(option.subject_id, self._period())
        except (AttributeError, DomainValidationError, KeyError, TypeError, ValueError):
            row._default_selection_reasons = {}
            return None
        resolved = {
            "lhv": defaults.lower_heating_value,
            "carbon": defaults.carbon_content_per_heat,
            "oxidation": defaults.oxidation_rate,
        }
        row._default_selection_reasons = {
            key: item.selection_reason for key, item in resolved.items() if item is not None
        }
        factors = {key: item.factor if item is not None else None for key, item in resolved.items()}
        try:
            path = _enum(row.path.currentData(), FuelPath)
        except (TypeError, ValueError):
            return None
        lhv = factors["lhv"]
        if lhv is not None:
            expected_unit = {
                FuelPath.VOLUME: "GJ/10⁴Nm³",
                FuelPath.MASS: "GJ/t",
                FuelPath.HEAT: "GJ/GJ",
            }[path]
            if _domain_unit(str(lhv.unit)) != _domain_unit(expected_unit):
                factors["lhv"] = None
        if not any(factors.values()):
            return None
        return factors["lhv"], factors["carbon"], factors["oxidation"]

    def _refresh_energy_parameters(self) -> None:
        for row in tuple(self._energy_family_rows.get("electricity", ())):
            self._refresh_energy_region_options(row)
            self._refresh_energy_factor_options(row)
        self._refresh_carbonate_options()

    def _refresh_fuel_defaults(self) -> None:
        try:
            period = self._period()
        except (DomainValidationError, TypeError, ValueError):
            return
        if period.start > period.end:
            return
        for row in getattr(self, "_fuel_rows", ()):
            self._refresh_fuel_row(row)

    @staticmethod
    def _apply_source_policy(combo: QComboBox, control: QWidget, policy: object) -> None:
        allowed = {str(getattr(value, "value", value)) for value in policy.allowed_sources}
        blocker = QSignalBlocker(combo)
        for index in range(combo.count()):
            value = combo.itemData(index)
            value = str(getattr(value, "value", value))
            enabled = value in allowed
            item = combo.model().item(index) if hasattr(combo.model(), "item") else None
            if item is not None:
                item.setEnabled(enabled)
            combo.view().setRowHidden(index, not enabled)
        del blocker
        for choices in control.findChildren(SegmentedChoiceControl):
            if choices.combo is combo:
                choices.set_allowed_values(allowed)

    @staticmethod
    def _set_fuel_source_visibility(combo: QComboBox, visible: bool) -> None:
        """Hide only a data combo owned by the visible compact choice adapter."""
        owner = combo.parentWidget()
        adapted = isinstance(owner, SegmentedChoiceControl) and owner.combo is combo
        combo.setVisible(visible and not adapted)

    def _refresh_fuel_row(self, row: _FuelRow, *, initialize_defaults: bool = False) -> None:
        # Compatibility-only source kinds must remain visible as pending values,
        # rather than leaving a "实测值" label selected over different provenance.
        for key, combo in (("lhv", row.lhv_source), ("carbon", row.carbon_source),
                           ("oxidation", row.oxidation_source), ("direct_carbon", row.direct_carbon_source)):
            legacy = row._legacy_source_modes.get(key)
            if legacy is not None and combo.currentData() != legacy:
                blocker = QSignalBlocker(combo)
                index = combo.findData(legacy)
                if index < 0:
                    label = {"OFFICIAL_PUBLISHED": "官方公布来源", "PROJECT_SPECIFIED": "项目指定来源"}.get(legacy, "历史来源")
                    combo.addItem(f"{label}（需确认）", legacy)
                    index = combo.count() - 1
                combo.setCurrentIndex(index)
                del blocker
        try:
            path = _enum(row.path.currentData(), FuelPath)
        except (TypeError, ValueError):
            path = FuelPath.MASS
        direct = row.carbon_basis.currentData() == "DIRECT"
        origin = InputOrigin.CATALOG if self._fuel_option_for_row(row) else InputOrigin.CUSTOM
        factors = self._fuel_default_factors(row)
        lhv_factor, carbon_factor, oxidation_factor = factors if factors is not None else (None, None, None)
        default_values = {
            "lhv": "" if lhv_factor is None else str(lhv_factor.value),
            "carbon": "" if carbon_factor is None else str(carbon_factor.value),
            "oxidation": "" if oxidation_factor is None else str(
                self.calculator.policy.multiply(oxidation_factor.value, 100)
            ),
        }
        modes = {
            "lhv": self._fuel_source_mode(row, "lhv"),
            "carbon": self._fuel_source_mode(row, "carbon"),
            "oxidation": self._fuel_source_mode(row, "oxidation"),
            "direct_carbon": self._fuel_source_mode(row, "direct_carbon"),
        }
        previous = row._last_default_values or ("", "", "")
        current = {
            "lhv": row.lower_heating_value.text().strip(),
            "carbon": row.carbon.text().strip(),
            "oxidation": row.oxidation.text().strip(),
        }
        factors_by_key = {"lhv": lhv_factor, "carbon": carbon_factor, "oxidation": oxidation_factor}
        edits = {"lhv": row.lower_heating_value, "carbon": row.carbon, "oxidation": row.oxidation}
        combos = {"lhv": row.lhv_source, "carbon": row.carbon_source, "oxidation": row.oxidation_source}

        for key in ("lhv", "carbon", "oxidation"):
            factor = factors_by_key[key]
            source_combo = combos[key]
            edit = edits[key]
            has_legacy_mode = key in row._legacy_source_modes
            mode = modes[key]
            field_id = {"lhv": "fuel.lhv", "carbon": "fuel.fch", "oxidation": "fuel.oxidation"}[key]
            source_policy = parameter_source_policy(
                field_id, origin=origin, has_resolver_binding=factor is not None,
                resolved_context=self._fuel_policy_context(row, field_id), business_source=mode,
            )
            if initialize_defaults and mode is None and key not in getattr(row, "_draft_explicit_unselected", set()):
                mode = source_policy.default_source
                blocker = QSignalBlocker(source_combo)
                source_combo.setCurrentIndex(source_combo.findData(mode) if mode is not None else -1)
                del blocker
                modes[key] = mode
            self._apply_source_policy(source_combo, getattr(row, {"lhv": "lhv_control", "carbon": "carbon_control", "oxidation": "oxidation_control"}[key]), source_policy)
            user_index = source_combo.findData("USER_DEFINED")
            if user_index >= 0:
                source_combo.view().setRowHidden(user_index, True)
            if (
                initialize_defaults and factor is not None and not has_legacy_mode
                and mode in {None, "STANDARD_DEFAULT"}
                and (not current[key] or current[key] == previous[("lhv", "carbon", "oxidation").index(key)])
            ):
                mode = "STANDARD_DEFAULT"
                self._restore_fuel_source_mode(row, key, mode)
                modes[key] = mode
            if mode == "STANDARD_DEFAULT" and factor is not None:
                if not self._restoring_workspace and edit.text().strip() != default_values[key]:
                    edit.setText(default_values[key])
                edit.setReadOnly(True)
            elif mode == "STANDARD_DEFAULT" and factor is None:
                # A newly selected unmatched/custom fuel must not keep stale
                # catalog defaults. Legacy source selections, however, retain
                # the saved values and provenance verbatim for old projects.
                if not has_legacy_mode:
                    previous_value = previous[("lhv", "carbon", "oxidation").index(key)]
                    if previous_value and edit.text().strip() == previous_value:
                        edit.clear()
                edit.setReadOnly(source_policy.value_locked)
            else:
                edit.setReadOnly(source_policy.value_locked)

        if initialize_defaults and modes["direct_carbon"] is None and "direct_carbon" not in getattr(row, "_draft_explicit_unselected", set()):
            direct_policy = parameter_source_policy("fuel.direct_carbon", origin=origin)
            blocker = QSignalBlocker(row.direct_carbon_source)
            row.direct_carbon_source.setCurrentIndex(row.direct_carbon_source.findData(direct_policy.default_source))
            del blocker
            modes["direct_carbon"] = direct_policy.default_source
        self._apply_source_policy(
            row.direct_carbon_source, row.direct_carbon_control,
            parameter_source_policy("fuel.direct_carbon", origin=origin, business_source=modes["direct_carbon"]),
        )
        row._parameter_draft_context = self._fuel_draft_context(row)
        row._active_source_modes = {key: self._fuel_source_mode(row, key) for key in ("lhv", "carbon", "oxidation", "direct_carbon")}
        for control in row.findChildren(SegmentedChoiceControl):control._sync()

        direct_mode = modes["direct_carbon"]
        if direct_mode is None:
            direct_mode = "MEASURED"
        # Source combos remain data adapters; the visible choice controls own interaction.
        self._set_fuel_source_visibility(row.direct_carbon_source, direct)
        self._set_fuel_source_visibility(row.oxidation_source, True)
        row.parameter_summary.hide()
        row.carbon_basis_label.show()

        quantity = FUEL_QUANTITIES[path.value]
        activity_unit, lhv_unit, direct_carbon_unit = quantity.display_unit, quantity.lhv_unit, quantity.direct_carbon_unit.replace("10^4Nm3", "10⁴Nm³")
        row.carbon_basis.setEnabled(path in {FuelPath.VOLUME, FuelPath.MASS})
        row.lhv_control.setVisible(path is not FuelPath.HEAT)
        row.lhv_control.setEnabled(not direct and path is not FuelPath.HEAT)
        self._set_fuel_source_visibility(row.lhv_source, not direct and path is not FuelPath.HEAT)
        row.carbon_control.setEnabled(not direct)
        self._set_fuel_source_visibility(row.carbon_source, not direct)
        row.carbon_calc_cell.setVisible(not direct)
        row.carbon_direct_cell.setVisible(direct)
        row.refresh_parameter_visibility()
        active_source_keys = ["oxidation"]
        if direct:
            active_source_keys.append("direct_carbon")
        else:
            active_source_keys.append("carbon")
            if path is not FuelPath.HEAT:
                active_source_keys.append("lhv")
        has_measured_parameter = any(
            self._fuel_source_mode(row, key) in {"MEASURED", "CALCULATED", "USER_DEFINED"}
            for key in active_source_keys
        )
        row.source_reference_control.setVisible(has_measured_parameter or origin is InputOrigin.CUSTOM)
        row.refresh_parameter_visibility()
        row.lower_heating_value.setEnabled(not direct and path is not FuelPath.HEAT)
        row.activity_label.setText(f"活动量（{activity_unit}）")
        row.activity.setProperty("fieldUnit", activity_unit)
        row.lhv_label.setText(f"低位发热量（{lhv_unit}）")
        row.carbon_label.setText("单位热值含碳量（tC/GJ）")
        direct_name = quantity.direct_carbon_name
        row.direct_carbon_label.setText(f"{direct_name}（{direct_carbon_unit}）")
        row.carbon_label.setVisible(True)
        row.direct_carbon_label.setVisible(True)
        row.carbon_direct.setProperty("fieldUnit", direct_carbon_unit)

        expected_path = self._recommended_fuel_activity_path(row)
        unit_mismatch = bool(
            not direct and expected_path is not None and path in {FuelPath.VOLUME, FuelPath.MASS}
            and path is not expected_path
        )
        mismatch_message = "当前计量单位与低位发热量的计量基准不同，请核实单位或选择直接实测。"
        row.activity.setToolTip(mismatch_message if unit_mismatch else "")
        if not direct:
            try:
                lhv_text = row.lower_heating_value.text().strip()
                carbon_text = row.carbon.text().strip()
                if lhv_text and carbon_text:
                    policy = self.calculator.policy
                    derived = policy.multiply(policy.parse(lhv_text), policy.parse(carbon_text))
                    result_text = policy.format_for_display(derived, 2)
                else:
                    result_text = ""
            except (DomainValidationError, InvalidOperation, ValueError):
                result_text = ""
            row.calculated_carbon_label.setText(result_text)
            row.calculated_carbon_label.setToolTip(mismatch_message if unit_mismatch else "")
        else:
            row.calculated_carbon_label.setText("")
            row.calculated_carbon_label.setToolTip("")

        effective_modes = (
            modes["lhv"] if not direct and path is not FuelPath.HEAT else None,
            modes["carbon"] if not direct else direct_mode,
            modes["oxidation"],
        )
        if direct:
            row.parameter_summary.setText("直接实测单位活动量含碳量；氧化率采用可用缺省值或按需填写。")
        elif factors is None:
            row.parameter_summary.setText("本期有燃料参数缺少适用缺省值，请补充对应实测数据。")
        elif all(mode == "STANDARD_DEFAULT" for mode in effective_modes):
            row.parameter_summary.setText("已取得适用低位发热量和国家因子库燃料参数。")
        else:
            row.parameter_summary.setText("按各项所选来源采用燃料参数。")
        row.parameter_source = "STANDARD_DEFAULT" if all(mode in {"STANDARD_DEFAULT", None} for mode in effective_modes) and "STANDARD_DEFAULT" in effective_modes else (
            "MEASURED" if "MEASURED" in effective_modes else "USER_DEFINED" if "USER_DEFINED" in effective_modes else "AUTO"
        )
        row._last_default_values = (
            default_values["lhv"], default_values["carbon"], default_values["oxidation"],
        )
        self._bind_fuel_aliases(self._fuel_rows[0] if self._fuel_rows else None)
        self._refresh_source_cards()
