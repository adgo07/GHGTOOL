"""Handle energy rows and their parameter selections."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from packages.application.factor_library_context import FactorLibraryContext
from packages.application.source_display import (
    format_source_reference,
    electricity_factor_short_labels,
)
from packages.core import (
    DomainValidationError,
    ElectricityAcquisitionMode,
    ElectricityAttribute,
    ElectricityConsumptionDetail,
    ParameterType,
)
from packages.core.parameter_resolution import (
    ParameterResolutionContext,
)
from packages.standards.carbon_material import (
    EmissionSourceStatus,
    HeatFactorMode,
    HeatInput,
    SteamKind,
)

from .carbon_material_form_fields import _value, _enum
from .carbon_material_row_widgets import _ElectricityRow, _UnifiedEnergyRow
from .field_specs import get_field_spec
from .typed_inputs import create_typed_input


class _AccountingEnergy:
    def _add_unified_energy_row(
        self,
        *,
        kind: str = "purchased_electricity",
        line_id: str | None = None,
    ) -> _UnifiedEnergyRow:
        legacy_self_consumed = kind == "self_consumed_electricity"
        if legacy_self_consumed:
            kind = "purchased_electricity"
        if kind in {value for _, value in _UnifiedEnergyRow.HEAT_KINDS}:
            family = "heat"
        elif kind in {value for _, value in _UnifiedEnergyRow.ELECTRICITY_KINDS}:
            family = "electricity"
        else:
            kind = "purchased_electricity"
            family = "electricity"
        rows_layout = self._unified_energy_rows_layouts.get(family)
        if rows_layout is None:
            raise RuntimeError("unified energy sections are not initialized")
        self._energy_row_serial += 1
        row = _UnifiedEnergyRow(self._energy_row_serial, family, self._remove_unified_energy_row, rows_layout.parentWidget())
        row.factor_library_button.clicked.connect(lambda: self._open_energy_factor_library(row))
        row.kind.setCurrentIndex(max(0, row.kind.findData(kind)))
        if legacy_self_consumed:
            row.attribute.setCurrentIndex(max(0, row.attribute.findData("SELF_CONSUMED_EXCLUDED")))
        if line_id:
            row.line_id.setText(line_id)
        self._energy_rows.append(row)
        self._energy_family_rows[family].append(row)
        rows_layout.addWidget(row)
        for widget in (
            row.kind, row.amount, row.attribute, row.geographic_level, row.region, row.factor_mode, row.factor_selector,
            row.manual_factor, row.electricity_source, row.heat_kind, row.pressure, row.temperature,
            row.enthalpy_mode, row.enthalpy, row.heat_factor_mode, row.measured_heat_factor, row.heat_source,
            row.heat_boundary, row.heat_fuel_accounted,
        ):
            self._wire_dirty_tracking(widget)
        row._electricity_direction_drafts = {}
        row._active_electricity_direction = row.kind.currentData()
        row.kind.currentIndexChanged.connect(lambda *_args, _row=row: self._on_energy_direction_changed(_row))
        row.kind.currentIndexChanged.connect(self._refresh_source_cards)
        row.geographic_level.currentIndexChanged.connect(
            lambda *_args, _row=row: self._on_energy_geographic_level_changed(_row)
        )
        row.region.currentIndexChanged.connect(lambda *_args, _row=row: self._refresh_energy_factor_options(_row))
        row.attribute.currentIndexChanged.connect(lambda *_args, _row=row: self._refresh_unified_energy_row(_row))
        row.factor_mode.currentIndexChanged.connect(lambda *_args, _row=row: self._clear_legacy_measured_factor_on_edit(_row))
        row.factor_mode.currentIndexChanged.connect(lambda *_args, _row=row: self._refresh_unified_energy_row(_row))
        row.manual_factor.textChanged.connect(lambda *_args, _row=row: self._clear_legacy_measured_factor_on_edit(_row))
        row.heat_special_toggle.toggled.connect(lambda *_args, _row=row: self._refresh_unified_energy_row(_row))
        row.heat_kind.currentIndexChanged.connect(lambda *_args, _row=row: self._refresh_unified_energy_row(_row))
        row.enthalpy_mode.currentIndexChanged.connect(lambda *_args, _row=row: self._refresh_unified_energy_row(_row))
        row.heat_factor_mode.currentIndexChanged.connect(lambda *_args, _row=row: self._refresh_unified_energy_row(_row))
        for combo in (row.heat_boundary, row.heat_fuel_accounted):
            combo.currentIndexChanged.connect(lambda *_args, _row=row: self._refresh_unified_energy_row(_row))
            combo.currentIndexChanged.connect(self._refresh_source_cards)
        if family == "heat":
            for edit in (row.pressure, row.temperature, row.enthalpy, row.measured_heat_factor):
                edit.editingFinished.connect(lambda _row=row: self._refresh_unified_energy_row_preview(_row))
        row.amount.textChanged.connect(lambda *_args: self._refresh_source_cards())
        row.amount.textChanged.connect(lambda *_args: self._refresh_electricity_rows())
        row.factor_selector.currentIndexChanged.connect(lambda *_args, _row=row: self._on_energy_factor_choice_changed(_row))
        self._refresh_energy_region_options(row)
        self._refresh_energy_factor_options(row)
        self._refresh_unified_energy_row(row)
        self._refresh_repeat_delete_controls()
        if hasattr(self, "result_card") and not self._restoring_workspace:
            self._mark_input_dirty()
        return row

    def _remove_unified_energy_row(self, row: QWidget, *, force: bool = False) -> None:
        if not isinstance(row, _UnifiedEnergyRow) or row not in self._energy_rows:
            return
        family_rows = self._energy_family_rows.get(row.family, [])
        if not force and (not family_rows or row is family_rows[0] or len(family_rows) <= 1):
            return
        self._energy_rows.remove(row)
        family_rows.remove(row)
        rows_layout = self._unified_energy_rows_layouts.get(row.family)
        if rows_layout is not None:
            rows_layout.removeWidget(row)
        row.setParent(None)
        row.deleteLater()
        self._refresh_repeat_delete_controls()
        self._refresh_source_cards()
        if hasattr(self, "result_card") and not self._restoring_workspace:
            self._mark_input_dirty()

    def _open_factor_library(
        self, focus: QWidget, *, activity: str | None = None,
        conditions: Mapping[str, object] | None = None, selected_factor_id: str | None = None,
    ) -> None:
        try:
            period = self._period()
        except DomainValidationError:
            period = None
        year = period.start.year if period is not None and period.start.year == period.end.year else None
        context = FactorLibraryContext(
            self.standard_id, self.standard_version, year, activity=activity,
            conditions={
                key: str(value) for key, value in (conditions or {}).items() if value is not None and value != ""
            },
            period_start=period.start if period is not None else None,
            period_end=period.end if period is not None else None,
            selected_factor_id=selected_factor_id,
        )
        self.factor_library_requested.emit(context, focus)

    def _open_energy_factor_library(self, row: _UnifiedEnergyRow) -> None:
        exported = row.kind.currentData() in {"exported_electricity", "exported_heat"}
        direction = "exported" if exported else "purchased"
        conditions = {"direction": direction}
        selected_factor_id = None
        if row.family == "electricity":
            attribute = ElectricityAttribute.ORDINARY if exported else row.legacy_attribute or self._energy_combo_value(row.attribute)
            normal_power = attribute == ElectricityAttribute.ORDINARY
            level = self._energy_combo_value(row.geographic_level) if normal_power else None
            mode = row.factor_mode.currentData() if normal_power else None
            option = row.factor_selector.currentData() if mode == "LIBRARY" else None
            factor = getattr(option, "factor", None)
            selected_factor_id = getattr(factor, "factor_id", None)
            conditions.update(
                electricity_attribute=attribute,
                geographic_level=level,
                region=row.region.currentData() if level not in (None, "全国") else None,
                factor_mode=mode,
                table_number=getattr(option, "table_number", None),
            )
        else:
            enthalpy_mode = row.enthalpy_mode.currentData()
            steam_kind = self._energy_combo_value(row.heat_kind)
            boundary = row.heat_boundary.currentData() if not exported else None
            accounted = row.heat_fuel_accounted.currentData() if not exported else None
            use_heat = (boundary != "INSIDE_ENTERPRISE" or accounted is not True)
            automatic = use_heat and enthalpy_mode == "AUTO"
            conditions.update(
                steam_kind=steam_kind if use_heat else None,
                pressure=row.pressure.text().strip() if automatic else None,
                temperature=row.temperature.text().strip() if automatic and steam_kind == SteamKind.SUPERHEATED else None,
                enthalpy_mode=enthalpy_mode if use_heat else None,
                heat_boundary=boundary,
                heat_fuel_accounted=accounted,
                factor_mode=self._energy_combo_value(row.heat_factor_mode) if use_heat else None,
            )
        self._open_factor_library(
            row.factor_library_button, activity=row.family, conditions=conditions,
            selected_factor_id=selected_factor_id,
        )

    def _energy_geographic_level_for_state(self, saved: Mapping[str, object]) -> str:
        stored_level = saved.get("geographic_level")
        if stored_level in {"全国", "区域", "省级"}:
            return str(stored_level)
        region = saved.get("region")
        if region in (None, "", "全国"):
            return "全国"
        try:
            regions = self._uat03_parameter_queries.electricity_regions_by_level(self._period())
        except (AttributeError, DomainValidationError, TypeError, ValueError):
            regions = {}
        region_text = str(region)
        if region_text in regions.get("区域", ()):
            return "区域"
        if region_text in regions.get("省级", ()):
            return "省级"
        # Older forms offered provincial choices only; retain an unknown legacy
        # value at that level so it cannot silently become a national choice.
        return "省级"

    def _on_energy_geographic_level_changed(self, row: _UnifiedEnergyRow) -> None:
        self._refresh_energy_region_options(row, preserve_unknown=False)
        self._refresh_energy_factor_options(row)

    def _refresh_energy_region_options(
        self,
        row: _UnifiedEnergyRow,
        *,
        region_value: object = ...,
        preserve_unknown: bool = True,
    ) -> None:
        combo = row.region
        old = combo.currentData() if region_value is ... else region_value
        if old == "全国":
            old = None
        level = str(row.geographic_level.currentData() or "全国")
        try:
            period = self._period()
            queries = self._uat03_parameter_queries
            direction = "exported" if row.kind.currentData() == "exported_electricity" else "purchased"
            regions_by_level = queries.electricity_regions_by_level(period, direction=direction) if queries is not None else {}
        except (AttributeError, DomainValidationError, TypeError, ValueError):
            regions_by_level = {}
        choices = tuple(regions_by_level.get(level, ())) if level != "全国" else ()

        blocker = QSignalBlocker(combo)
        combo.clear()
        if level == "全国":
            combo.addItem("全国", None)
        else:
            prompt = "选择区域" if level == "区域" else "选择省级地区"
            combo.addItem(prompt, None)
            for region in choices:
                combo.addItem(str(region), region)
            if preserve_unknown and old is not None and old not in choices:
                combo.addItem(f"历史地区（当前不适用）：{old}", old)
        index = combo.findData(old)
        combo.setCurrentIndex(index if index >= 0 else 0)
        del blocker
        selected_region = combo.currentData()
        row.region_not_applicable = level != "全国" and selected_region is not None and selected_region not in choices
        self._refresh_unified_energy_row(row)

    def _refresh_energy_factor_options(self, row: _UnifiedEnergyRow) -> None:
        selector = row.factor_selector
        old = selector.currentData()
        old_id = getattr(getattr(old, "factor", None), "factor_id", None) or getattr(row, "_unavailable_selected_factor_id", None)
        level = str(row.geographic_level.currentData() or "全国")
        region = None if level == "全国" else row.region.currentData()
        try:
            period = self._period()
            queries = self._uat03_parameter_queries
            direction = "exported" if row.kind.currentData() == "exported_electricity" else "purchased"
            options = queries.electricity_catalog_options(level, region, period, direction=direction) if queries is not None else ()
        except (AttributeError, DomainValidationError, TypeError, ValueError):
            options = ()
        blocker = QSignalBlocker(selector)
        selector.clear()
        selector.addItem("请选择适用因子口径", None)
        for option, short_label in zip(options, electricity_factor_short_labels(options)):
            factor = option.factor
            # Value first; keep every original option and its selectability.
            value_label = f"{factor.value} {factor.unit}"
            selector.addItem(f"{value_label} · {factor.factor_year or '年份未记录'} · {short_label.split('：', 1)[0]}", option)
            selector.setItemData(selector.count() - 1, f"{option.label}；年份：{factor.factor_year or '未记录'}；{factor.source_location or ''}", Qt.ItemDataRole.ToolTipRole)
            item = selector.model().item(selector.count() - 1)
            if item is not None and not option.selectable:
                item.setEnabled(False)
                item.setToolTip(option.unavailable_reason or "此因子仅供查阅。")
        if not options:
            selector.setItemText(0, "当前期间暂无适用目录候选")
        if old_id is not None:
            index = next((i for i in range(1, selector.count()) if getattr(getattr(selector.itemData(i), "factor", None), "factor_id", None) == old_id), 0)
            row._unavailable_selected_factor_id = old_id if index == 0 else None
            if index == 0:
                selector.setItemText(0, "原选因子当前不适用，请重新选择口径")
        else:
            # Preserve the established baseline only; never automatically adopt
            # the market-excluded or fossil-only national accounting basis.
            baseline_table = {"全国": "表1", "区域": "表2", "省级": "表3"}.get(level)
            index = next((i for i in range(1, selector.count()) if getattr(selector.itemData(i), "table_number", None) == baseline_table and getattr(selector.itemData(i), "selectable", False)), 0)
        selector.setCurrentIndex(index)
        selector.setEnabled(any(getattr(item, "selectable", False) for item in options))
        del blocker
        self._refresh_unified_energy_row(row)

    def _on_energy_factor_choice_changed(self, row: _UnifiedEnergyRow) -> None:
        if row.factor_selector.currentData() is not None:
            row._unavailable_selected_factor_id = None
        self._refresh_unified_energy_row(row)

    @staticmethod
    def _clear_legacy_measured_factor_on_edit(row: _UnifiedEnergyRow) -> None:
        row.legacy_measured_factor = False

    def _energy_direction_fields(self, row: _UnifiedEnergyRow) -> dict[str, object]:
        option = row.factor_selector.currentData()
        factor_id = getattr(getattr(option, "factor", None), "factor_id", None) or getattr(row, "_unavailable_selected_factor_id", None)
        return {
            "amount": row.amount.text(), "attribute": self._energy_combo_value(row.attribute),
            "geographic_level": self._energy_combo_value(row.geographic_level), "region": row.region.currentData(),
            "factor_mode": row.factor_mode.currentData(), "selected_factor_id": factor_id,
            "manual_factor": row.manual_factor.text(), "electricity_source": row.electricity_source.text(),
            "legacy_measured_factor": row.legacy_measured_factor,
            "legacy_attribute": getattr(row.legacy_attribute, "value", None),
            "legacy_acquisition_mode": getattr(row.legacy_acquisition_mode, "value", None),
        }

    def _on_energy_direction_changed(self, row: _UnifiedEnergyRow) -> None:
        if row.family != "electricity" or self._restoring_workspace:
            self._refresh_unified_energy_row(row)
            return
        current = row.kind.currentData()
        previous = getattr(row, "_active_electricity_direction", current)
        drafts = getattr(row, "_electricity_direction_drafts", {})
        if previous != current:
            drafts[previous] = self._energy_direction_fields(row)
            saved = drafts.get(current, {})
            row._active_electricity_direction = current
            row._electricity_direction_drafts = drafts
            blockers = [QSignalBlocker(widget) for widget in (
                row.attribute, row.geographic_level, row.region, row.factor_mode, row.factor_selector,
                row.amount, row.manual_factor, row.electricity_source)]
            row.amount.setText(str(saved.get("amount", "")))
            row.manual_factor.setText(str(saved.get("manual_factor", "")))
            row.electricity_source.setText(str(saved.get("electricity_source", "")))
            row.legacy_measured_factor = saved.get("legacy_measured_factor") is True
            for key, enum_type in (("legacy_attribute", ElectricityAttribute), ("legacy_acquisition_mode", ElectricityAcquisitionMode)):
                try:
                    setattr(row, key, enum_type(saved[key]) if saved.get(key) is not None else None)
                except (TypeError, ValueError):
                    setattr(row, key, None)
            attribute = saved.get("attribute", ElectricityAttribute.ORDINARY.value)
            try:
                attribute = ElectricityAttribute(attribute)
            except (TypeError, ValueError):
                pass
            index = row.attribute.findData(attribute)
            row.attribute.setCurrentIndex(index if index >= 0 else 0)
            row.geographic_level.setCurrentIndex(max(0, row.geographic_level.findData(saved.get("geographic_level", "全国"))))
            row.factor_mode.setCurrentIndex(max(0, row.factor_mode.findData(saved.get("factor_mode", "LIBRARY"))))
            row.factor_selector.setCurrentIndex(0)
            row._unavailable_selected_factor_id = None
            self._refresh_energy_region_options(row, region_value=saved.get("region"))
            self._refresh_energy_factor_options(row)
            selected = saved.get("selected_factor_id")
            if selected:
                index = next((i for i in range(row.factor_selector.count())
                              if getattr(getattr(row.factor_selector.itemData(i), "factor", None), "factor_id", None) == selected), -1)
                if index >= 0:
                    row.factor_selector.setCurrentIndex(index)
                else:
                    row.factor_selector.setCurrentIndex(0)
                    row._unavailable_selected_factor_id = selected
            blockers.clear()
        self._refresh_unified_energy_row(row)

    def _refresh_unified_energy_row(self, row: _UnifiedEnergyRow) -> None:
        kind = row.kind.currentData()
        electricity = row.family == "electricity"
        heat = row.family == "heat"
        output = kind in {"exported_electricity", "exported_heat"}
        row.electricity_details.setVisible(electricity)
        row.heat_details.setVisible(heat)
        is_electricity = row.family == "electricity"
        row.unit_label.setText("MWh" if is_electricity else "t")
        row.amount.setPlaceholderText("填写电量" if is_electricity else "填写热力量")
        row.amount.setProperty("fieldUnit", "MWh" if is_electricity else "t")

        attribute_data = row.attribute.currentData()
        self_consumed = attribute_data == "SELF_CONSUMED_EXCLUDED"
        try:
            attribute = _enum(attribute_data, ElectricityAttribute)
        except (TypeError, ValueError):
            attribute = ElectricityAttribute.ORDINARY
        show_attribute = electricity and not output and row.legacy_attribute is None and row.legacy_acquisition_mode is None
        row.attribute_field.setVisible(show_attribute)
        row.legacy_attribute_notice.setVisible(
            electricity and not output and (row.legacy_attribute is not None or row.legacy_acquisition_mode is not None)
        )
        needs_region = electricity and (output or (not self_consumed and attribute is ElectricityAttribute.ORDINARY))
        manual = row.factor_mode.currentData() == "MANUAL"
        row.geographic_level_field.setVisible(needs_region and not manual)
        row.region_field.setVisible(needs_region and not manual)
        row.region_group.setVisible(needs_region and not manual)
        row.attribute_group.setVisible(show_attribute or (electricity and not output and (row.legacy_attribute is not None or row.legacy_acquisition_mode is not None)))
        show_factor_controls = needs_region
        row.factor_mode_field.setVisible(show_factor_controls)
        row.factor_selector_field.setVisible(show_factor_controls and not manual)
        chosen = row.factor_selector.currentData()
        factor = getattr(chosen, "factor", None)
        row.factor_value.setText(f"所选候选：{factor.value} {factor.unit}" if factor is not None else "尚未选择适用因子")
        row.factor_explanation.setText(
            f"{getattr(chosen, 'label', '')}；年份：{factor.factor_year or '未记录'}；{factor.source_location or ''}"
            if factor is not None else "请选择适用因子；无适用候选时不自动借用其他地区或口径。"
        )
        row.manual_factor_field.setVisible(show_factor_controls and manual)
        row.electricity_source_field.setVisible(show_factor_controls and manual)

        purchased_heat = heat and row.kind.currentData() == "purchased_heat"
        boundary = row.heat_boundary.currentData()
        accounted = row.heat_fuel_accounted.currentData()
        signature = (kind, boundary, accounted)
        special = boundary != "OUTSIDE_ENTERPRISE" or accounted is not False
        if signature != row._heat_boundary_presentation_signature:
            row._heat_boundary_presentation_signature = signature
            if purchased_heat and special:
                row.heat_special_toggle.setChecked(True)
        expanded = purchased_heat and row.heat_special_toggle.isChecked()
        row.heat_special_toggle.setVisible(purchased_heat)
        row.heat_special_toggle.setText("特殊热源情况 −" if expanded else "特殊热源情况 +")
        row.heat_special_toggle.setAccessibleDescription("已展开" if expanded else "已收起")
        row.heat_boundary_group.setVisible(expanded)
        row.heat_boundary_field.setVisible(expanded)
        row.heat_fuel_accounted_field.setVisible(expanded)
        row.heat_boundary_summary.setVisible(heat)
        row.heat_boundary_summary.setText(
            "外购热力：边界外供热，供热燃料未计入本企业。" if purchased_heat and not special
            else f"热源情况：{row.heat_boundary.currentText()}；{row.heat_fuel_accounted.currentText()}" if purchased_heat
            else "输出热力按既有规则抵扣；原热源草稿保留。"
        )
        internal_accounted = (purchased_heat and row.heat_boundary.currentData() == "INSIDE_ENTERPRISE"
                              and row.heat_fuel_accounted.currentData() is True)
        heat = heat and not internal_accounted
        row.heat_kind_field.setVisible(heat)
        try:
            steam_kind = _enum(row.heat_kind.currentData(), SteamKind)
        except (TypeError, ValueError):
            steam_kind = SteamKind.SATURATED
        manual_enthalpy = row.enthalpy_mode.currentData() == "MANUAL"
        row.temperature_field.setVisible(heat and steam_kind is SteamKind.SUPERHEATED and not manual_enthalpy)
        row.enthalpy_mode_field.setVisible(heat)
        row.enthalpy_field.setVisible(heat and manual_enthalpy)
        row.pressure_field.setVisible(heat and not manual_enthalpy)
        row.heat_factor_mode_field.setVisible(heat)
        try:
            measured_heat = _enum(row.heat_factor_mode.currentData(), HeatFactorMode) is HeatFactorMode.MEASURED
        except (TypeError, ValueError):
            measured_heat = False
        row.measured_heat_factor_field.setVisible(heat and measured_heat)
        row.heat_source_field.setVisible(heat and measured_heat)

        if self_consumed:
            row.status.setText("自发自用电量保留在项目中，不计入本次正式核算输入。")
        elif electricity and needs_region:
            level = str(row.geographic_level.currentData() or "全国")
            region = row.region.currentData()
            if level != "全国" and region is None:
                row.status.setText("请选择具体区域或省级地区，再查看对应电力因子。")
            elif getattr(row, "region_not_applicable", False):
                row.status.setText("该历史地区在当前期间没有适用目录候选；已保留原地区，不会自动切换为全国。")
            elif not any(getattr(row.factor_selector.itemData(i), "factor", None) is not None for i in range(row.factor_selector.count())):
                row.status.setText("当前期间暂无适用目录候选；可切换为企业填写并补充因子来源说明。")
            else:
                row.status.setText("电力因子：待确认")
        elif electricity:
            row.status.setText("当前电力属性不应用该地区因子。")
        self._refresh_unified_energy_row_preview(row)

    def _refresh_unified_energy_row_preview(self, row: _UnifiedEnergyRow) -> None:
        if row.family != "heat":
            return
        purchased = row.kind.currentData() == "purchased_heat"
        if purchased and row.heat_boundary.currentData() == "INSIDE_ENTERPRISE" and row.heat_fuel_accounted.currentData() is True:
            status = "边界内供热燃料已计：保留燃料排放，本条不重复计购热。"
        elif purchased and (row.heat_boundary.currentData() == "UNCONFIRMED" or
                row.heat_boundary.currentData() == "INSIDE_ENTERPRISE" or row.heat_fuel_accounted.currentData() is True):
            status = "请核实热源边界和供热燃料是否已计入本企业，未明确前不能核算本条购热。"
        elif row.enthalpy_mode.currentData() == "MANUAL":
            status = "已知焓：待填写有依据的数值。" if not row.enthalpy.text().strip() else "采用独立已知焓，不查询自动物性或旧表。"
        else:
            problems = []
            try:
                kind = _enum(row.heat_kind.currentData(), SteamKind)
                line = HeatInput("heat-preview", None, manual_enthalpy=False, steam_kind=kind,
                    pressure_mpa=_value(row.pressure),
                    temperature_c=_value(row.temperature) if kind is SteamKind.SUPERHEATED else None)
                result = self.calculator._enthalpy(line, problems)
                status = ("IF97焓值：" + self.calculator.policy.format_for_display(result.value, 2) + " kJ/kg（仅显示修约）"
                          if result is not None else "自动焓：" + (problems[0].message if problems else "请核对蒸汽状态。"))
            except (ValueError, DomainValidationError, ArithmeticError):
                status = "自动焓：请核对蒸汽压力（绝压）和过热蒸汽温度。"
        if (_enum(row.heat_factor_mode.currentData(), HeatFactorMode) is HeatFactorMode.STANDARD_DEFAULT
                and not (purchased and row.heat_boundary.currentData() == "INSIDE_ENTERPRISE"
                         and row.heat_fuel_accounted.currentData() is True)):
            factor = self._canonical_default_factor(
                "heat_emission_factor_default", energy_direction="purchased_heat" if purchased else "exported_heat",
            )
            if factor is None:
                status += " 本期无适用的国家因子库热力缺省值。"
            else:
                status += f" 国家因子库：{factor.value} {factor.unit}。"
        row.status.setText(status)

    def _energy_source_is_enabled(self, source_id: str) -> bool:
        return source_id in self._source_statuses and _enum(
            self._source_statuses[source_id].currentData(), EmissionSourceStatus
        ) is EmissionSourceStatus.INVOLVED

    def _build_electricity_section(self, parent_layout: QVBoxLayout) -> None:
        label = QLabel("购入电力/多条电力明细（I01；取得方式与电力属性独立）", self)
        label.setObjectName("electricitySectionTitle")
        parent_layout.addWidget(label)
        header = QLabel(
            " | ".join(
                (
                    get_field_spec("electricity.detail_id").label,
                    get_field_spec("electricity.amount").label,
                    get_field_spec("electricity.acquisition").label,
                    get_field_spec("electricity.attribute").label,
                    get_field_spec("electricity.proof_type").label,
                    get_field_spec("electricity.proof_status").label,
                    "操作",
                )
            ),
            self,
        )
        header.setWordWrap(True)
        parent_layout.addWidget(header)
        rows_host = QWidget(self)
        self.electricity_rows_layout = QVBoxLayout(rows_host)
        self.electricity_rows_layout.setContentsMargins(0, 0, 0, 0)
        parent_layout.addWidget(rows_host)
        buttons = QHBoxLayout()
        add_button = QPushButton("新增电力明细", self)
        add_button.setObjectName("addElectricityButton")
        add_button.clicked.connect(self._add_electricity_row)
        remove_button = QPushButton("删除最后一条", self)
        remove_button.setObjectName("removeLastElectricityButton")
        remove_button.clicked.connect(lambda: self._remove_electricity_row(self._electricity_rows[-1]) if self._electricity_rows else None)
        buttons.addWidget(add_button)
        buttons.addWidget(remove_button)
        buttons.addStretch(1)
        parent_layout.addLayout(buttons)
        self._add_electricity_row()

    def _add_electricity_row(self, *, row_key: str | None = None) -> None:
        self._electricity_row_serial += 1
        row = _ElectricityRow(
            self._electricity_row_serial,
            self._remove_electricity_row,
            self,
            row_key=row_key,
        )
        self._electricity_rows.append(row)
        self.electricity_rows_layout.addWidget(row)
        row.detail_id.textChanged.connect(lambda _text: self._refresh_electricity_rows())
        row.amount.textChanged.connect(lambda _text: self._refresh_electricity_rows())
        for combo in (row.acquisition, row.attribute, row.proof_type, row.proof_status):
            combo.currentIndexChanged.connect(lambda _index: self._refresh_electricity_rows())
        row.detail_id.textChanged.connect(self._mark_input_dirty)
        row.amount.textChanged.connect(self._mark_input_dirty)
        row.detail_id.textChanged.connect(lambda _text: self._refresh_source_cards())
        row.amount.textChanged.connect(lambda _text: self._refresh_source_cards())
        for combo in (row.acquisition, row.attribute, row.proof_type, row.proof_status):
            combo.currentIndexChanged.connect(self._mark_input_dirty)
            combo.currentIndexChanged.connect(lambda _index: self._refresh_source_cards())
        if hasattr(self, "result_card") and not self._restoring_workspace:
            self._mark_input_dirty()

    def _remove_electricity_row(self, row: QWidget) -> None:
        if row in self._electricity_rows:
            self._electricity_rows.remove(row)
            self.electricity_rows_layout.removeWidget(row)
            row.setParent(None)
            row.deleteLater()
            self._refresh_source_cards()
            if hasattr(self, "result_card") and not self._restoring_workspace:
                self._mark_input_dirty()

    def _build_output_electricity_section(self, parent_layout: QVBoxLayout) -> None:
        label = QLabel("输出电力（从间接排放中抵扣）", self)
        label.setObjectName("exportedElectricitySectionTitle")
        parent_layout.addWidget(label)
        self._output_electricity_host = QWidget(self)
        self._output_electricity_layout = QVBoxLayout(self._output_electricity_host)
        self._output_electricity_layout.setContentsMargins(0, 0, 0, 0)
        parent_layout.addWidget(self._output_electricity_host)
        add_button = QPushButton("新增输出电力来源", self)
        add_button.setObjectName("addExportedElectricityButton")
        add_button.clicked.connect(lambda: self._add_output_electricity_row())
        parent_layout.addWidget(add_button)
        self._add_output_electricity_row(first=True)

    def _add_output_electricity_row(self, *, first: bool = False, line_id: str | None = None) -> dict[str, object]:
        existing_ids = {
            _value(row["id"]) or str(row["default_line_id"])
            for row in self._output_electricity_rows
        }
        if line_id is None:
            while True:
                self._output_electricity_row_serial += 1
                line_id = f"exported-electricity-{self._output_electricity_row_serial}"
                if line_id not in existing_ids:
                    break
        else:
            serial = line_id.rsplit("-", 1)
            if len(serial) == 2 and serial[0] == "exported-electricity" and serial[1].isdigit():
                self._output_electricity_row_serial = max(self._output_electricity_row_serial, int(serial[1]))
        row_widget = QWidget(self._output_electricity_host)
        row_widget.setObjectName("exportedElectricityRow" if first else f"exportedElectricityRow_{line_id}")
        form = QFormLayout(row_widget)
        object_suffix = "" if first else f"_{line_id}"
        line_id_widget = create_typed_input(
            row_widget, get_field_spec("exported_electricity_id"),
            "exportedElectricityLineIdInput" if first else f"exportedElectricityLineIdInput_{line_id}",
            "可选：填写来源名称或凭证编号",
        )
        amount_widget = create_typed_input(
            row_widget, get_field_spec("exported_electricity_amount"),
            "exportedElectricityAmountInput" if first else f"exportedElectricityAmountInput_{line_id}", "MWh",
        )
        factor_selector = QComboBox(row_widget)
        factor_selector.setObjectName(f"exportedElectricityFactorSelector{object_suffix}")
        factor_selector.addItem("自動采用适用标准因子", None)
        self._populate_factor_combo(factor_selector, "electricity_emission_factor_national")
        measured_value = QLineEdit(row_widget)
        measured_value.setObjectName(f"exportedElectricityMeasuredFactor{object_suffix}")
        measured_value.setPlaceholderText("可选：本来源实测排放因子（tCO₂/MWh）")
        source_reference = QLineEdit(row_widget)
        source_reference.setObjectName(f"exportedElectricityFactorSource{object_suffix}")
        source_reference.setPlaceholderText("填写实测来源编号")
        form.addRow("来源标识", line_id_widget)
        form.addRow("输出电量", amount_widget)
        form.addRow("适用排放因子", factor_selector)
        form.addRow("实测因子", measured_value)
        form.addRow("实测来源", source_reference)
        remove_button = QPushButton("删除本条来源", row_widget)
        remove_button.setObjectName(f"removeExportedElectricity{object_suffix}")
        remove_button.clicked.connect(lambda _checked=False, _row=row_widget: self._remove_output_electricity_row(_row))
        form.addRow(remove_button)
        self._output_electricity_layout.addWidget(row_widget)
        row = {
            "widget": row_widget,
            "id": line_id_widget,
            "default_line_id": line_id,
            "amount": amount_widget,
            "factor": factor_selector,
            "measured": measured_value,
            "source": source_reference,
        }
        self._output_electricity_rows.append(row)
        if first:
            self._fields["exported_electricity_id"] = line_id_widget
            self._fields["exported_electricity_amount"] = amount_widget
        for widget in row.values():
            if isinstance(widget, QWidget):
                self._wire_dirty_tracking(widget)
        self._refresh_source_cards()
        return row

    def _remove_output_electricity_row(self, widget: QWidget) -> None:
        if len(self._output_electricity_rows) <= 1:
            return
        for row in tuple(self._output_electricity_rows):
            if row.get("widget") is widget:
                self._output_electricity_rows.remove(row)
                widget.setParent(None)
                widget.deleteLater()
        self._bind_output_electricity_aliases()
        self._refresh_source_cards()

    def _bind_output_electricity_aliases(self) -> None:
        if not self._output_electricity_rows:
            return
        self._fields["exported_electricity_id"] = self._output_electricity_rows[0]["id"]  # type: ignore[assignment]
        self._fields["exported_electricity_amount"] = self._output_electricity_rows[0]["amount"]  # type: ignore[assignment]

    def _populate_factor_combo(self, selector: QComboBox, parameter_id: str) -> None:
        factors = sorted(self.catalog_service.list_parameter_factors(parameter_id), key=lambda item: (-(item.factor_year or 0), item.factor_id))
        for item in factors:
            selector.addItem(f"{item.normalized_value} {item.normalized_unit} · {item.factor_id}", item.factor_id)

    def _build_heat_section(self, parent_layout: QVBoxLayout) -> None:
        parent_layout.addWidget(QLabel("购入热力/动力", self))
        self.heat_rows_host = QWidget(self)
        self.heat_rows_layout = QVBoxLayout(self.heat_rows_host)
        self.heat_rows_layout.setContentsMargins(0, 0, 0, 0)
        row = self._create_heat_row("heat", first=True, line_id="heat-1")
        self.heat_rows_layout.addWidget(row["widget"])
        parent_layout.addWidget(self.heat_rows_host)
        self._heat_rows["heat"].append(row)
        self._bind_heat_aliases("heat")
        add_button = QPushButton("新增购入热力来源", self)
        add_button.setObjectName("addPurchasedHeatButton")
        add_button.clicked.connect(lambda: self._add_heat_row("heat"))
        parent_layout.addWidget(add_button)
        self._build_legacy_heat_parameter_controls("heat", row["widget"])
        row["factor"] = self.heat_factor_selector
        row["reason"] = self.heat_factor_selection_reason
        self._populate_heat_factor_selector()

    def _build_output_heat_section(self, parent_layout: QVBoxLayout) -> None:
        parent_layout.addWidget(QLabel("输出热力/动力（从间接排放中抵扣）", self))
        self.exported_heat_rows_host = QWidget(self)
        self.exported_heat_rows_layout = QVBoxLayout(self.exported_heat_rows_host)
        self.exported_heat_rows_layout.setContentsMargins(0, 0, 0, 0)
        row = self._create_heat_row("exported_heat", first=True, line_id="exported-heat-1")
        self.exported_heat_rows_layout.addWidget(row["widget"])
        parent_layout.addWidget(self.exported_heat_rows_host)
        self._heat_rows["exported_heat"].append(row)
        self._bind_heat_aliases("exported_heat")
        self._build_legacy_heat_parameter_controls("exported_heat", row["widget"])
        row["factor"] = self.exported_heat_factor_selector
        row["reason"] = self.exported_heat_factor_reason
        add_button = QPushButton("新增输出热力来源", self)
        add_button.setObjectName("addExportedHeatButton")
        add_button.clicked.connect(lambda: self._add_heat_row("exported_heat"))
        parent_layout.addWidget(add_button)
        self._populate_heat_factor_selector()

    def _build_legacy_heat_parameter_controls(self, prefix: str, parent: QWidget) -> None:
        """Keep legacy factor controls hidden so saved Project state still restores."""
        compatibility = QWidget(parent)
        compatibility.setObjectName(f"{prefix}LegacyParameterControls")
        if prefix == "heat":
            self.heat_factor_selector = QComboBox(compatibility)
            self.heat_factor_selector.setObjectName("heatFactorSelector")
            self.heat_factor_selector.setProperty("fieldSpecKey", "heat_factor")
            self.heat_factor_selector.currentIndexChanged.connect(self._refresh_heat_factor_details)
            self.heat_factor_selection_reason = QLineEdit(compatibility)
            self.heat_factor_selection_reason.setObjectName("heatFactorSelectionReasonInput")
        else:
            self.exported_heat_factor_selector = QComboBox(compatibility)
            self.exported_heat_factor_selector.setObjectName("exportedHeatFactorSelector")
            self.exported_heat_factor_reason = QLineEdit(compatibility)
            self.exported_heat_factor_reason.setObjectName("exportedHeatFactorReasonInput")
        for widget in compatibility.findChildren(QWidget):
            self._wire_dirty_tracking(widget)
        compatibility.hide()

    def _populate_heat_combo(self, selector: QComboBox) -> None:
        selector.clear()
        for factor_id, record in self._heat_factor_records.items():
            category = self.catalog_service.value_category(record)
            category_label = self.catalog_service.value_category_label(category)
            selector.addItem(f"{category_label}：{record.normalized_value} {record.normalized_unit}", factor_id)
        if not selector.count():
            selector.addItem("暂无可用的标准热力参数", None)
            selector.setEnabled(False)

    def _create_heat_row(self, prefix: str, *, first: bool, line_id: str) -> dict[str, object]:
        line_prefix = prefix.replace("_", "-")
        container = QWidget(self)
        container.setObjectName(f"{prefix}Line_{line_id}")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 6, 0, 6)
        form = QFormLayout()
        layout.addLayout(form)
        names = {
            "heat": ("heat_id", "heat_amount", "heat_enthalpy", "heat_pressure", "heat_temperature", "heat_steam_kind"),
            "exported_heat": ("exported_heat_id", "exported_heat_amount", "exported_heat_enthalpy", "exported_heat_pressure", "exported_heat_temperature", "exported_heat_steam_kind"),
        }[prefix]
        keys = names
        if first:
            object_names = {
                "heat": ("heat_idInput", "heat_amountInput", "heat_enthalpyInput", "heat_pressureInput", "heat_temperatureInput", "heatSteamKindSelector"),
                "exported_heat": ("exportedHeatLineIdInput", "exportedHeatAmountInput", "exportedHeatEnthalpyInput", "exportedHeatPressureInput", "exportedHeatTemperatureInput", "exportedHeatSteamKindSelector"),
            }[prefix]
        else:
            object_names = (
                f"{prefix}LineId_{line_id}", f"{prefix}Amount_{line_id}",
                f"{prefix}Enthalpy_{line_id}", f"{prefix}Pressure_{line_id}",
                f"{prefix}Temperature_{line_id}", f"{prefix}SteamKind_{line_id}",
            )
        visible_name = "购入热力来源1" if prefix == "heat" and first else "输出热力来源1" if first else ""
        source_name = create_typed_input(container, get_field_spec(keys[0]), object_names[0], visible_name)
        source_name.setPlaceholderText("可选：填写来源名称或用途")
        amount = create_typed_input(container, get_field_spec(keys[1]), object_names[1])
        amount.setPlaceholderText("例如：12.5")
        pressure = create_typed_input(container, get_field_spec(keys[3]), object_names[3])
        pressure.setPlaceholderText("例如：1.4")
        temperature = create_typed_input(container, get_field_spec(keys[4]), object_names[4])
        temperature.setPlaceholderText("例如：250")
        enthalpy = create_typed_input(container, get_field_spec(keys[2]), object_names[2])
        enthalpy.setPlaceholderText("例如：2810")
        steam = QComboBox(container)
        steam.setObjectName(object_names[5])
        steam.addItem("饱和蒸汽", SteamKind.SATURATED)
        steam.addItem("过热蒸汽", SteamKind.SUPERHEATED)
        enthalpy_mode = QComboBox(container)
        enthalpy_mode.setObjectName(f"{prefix}EnthalpyMode_{line_id}" if not first else ("heatEnthalpyModeSelector" if prefix == "heat" else "exportedHeatEnthalpyModeSelector"))
        enthalpy_mode.addItem("自动计算", "AUTO")
        enthalpy_mode.addItem("手动填写焓值", "MANUAL")
        factor_mode = QComboBox(container)
        factor_mode.setObjectName(f"{prefix}FactorMode_{line_id}" if not first else ("heatFactorModeSelector" if prefix == "heat" else "exportedHeatFactorModeSelector"))
        factor_mode.addItem("国家因子库缺省值", HeatFactorMode.STANDARD_DEFAULT)
        factor_mode.addItem("使用实测值", HeatFactorMode.MEASURED)
        measured = QLineEdit(container)
        measured_name = (
            "heatMeasuredFactorInput" if prefix == "heat" and first else
            "exportedHeatMeasuredFactorInput" if prefix == "exported_heat" and first else
            f"{prefix}MeasuredFactor_{line_id}"
        )
        if prefix == "heat" and not first:
            measured_name = f"heatMeasuredFactor_{line_id}"
        measured.setObjectName(measured_name)
        measured.setPlaceholderText("填写该热力来源的实测因子")
        factor_source = QLineEdit(container)
        factor_source_name = (
            "heatFactorSourceReferenceInput" if prefix == "heat" and first else
            "exportedHeatFactorSourceReferenceInput" if prefix == "exported_heat" and first else
            f"{prefix}FactorSource_{line_id}"
        )
        if prefix == "heat" and not first:
            factor_source_name = f"heatFactorSource_{line_id}"
        factor_source.setObjectName(factor_source_name)
        factor_source.setPlaceholderText("可选：简短来源说明")
        preview = QLabel("自动计算焓值：请填写蒸汽压力（绝压）。", container)
        preview.setObjectName(f"{prefix}EnthalpyPreview_{line_id}")
        preview.setWordWrap(True)
        form.addRow("来源名称（可选）", source_name)
        form.addRow("蒸汽类型", steam)
        form.addRow("蒸汽量（t）", amount)
        form.addRow("蒸汽压力（MPa，绝压）", pressure)
        form.addRow("蒸汽温度（℃）", temperature)
        form.addRow("焓值方式", enthalpy_mode)
        enthalpy_label = QLabel("手动填写焓值（kJ/kg）", container)
        form.addRow(enthalpy_label, enthalpy)
        form.addRow("自动参考值", preview)
        form.addRow("热力排放因子", factor_mode)
        form.addRow("实测排放因子（tCO₂/GJ）", measured)
        form.addRow("实测来源说明（可选）", factor_source)
        enthalpy.hide()
        enthalpy_label.hide()
        temperature_label = form.labelForField(temperature)
        if temperature_label is not None:
            temperature_label.hide()
        temperature.hide()
        measured_label = form.labelForField(measured)
        source_label = form.labelForField(factor_source)
        measured.hide()
        factor_source.hide()
        if measured_label is not None:
            measured_label.hide()
        if source_label is not None:
            source_label.hide()

        row: dict[str, object] = {
            "widget": container,
            "id": source_name,
            "default_line_id": line_id,
            "amount": amount,
            "enthalpy": enthalpy,
            "enthalpy_label": enthalpy_label,
            "pressure": pressure,
            "temperature": temperature,
            "temperature_label": temperature_label,
            "steam": steam,
            "enthalpy_mode": enthalpy_mode,
            "preview": preview,
            "factor_mode": factor_mode,
            "measured": measured,
            "measured_label": measured_label,
            "source": factor_source,
            "source_label": source_label,
            "factor": None,
            "reason": None,
            "legacy_factor_override": False,
        }
        if not first:
            compatibility = QWidget(container)
            compatibility_layout = QFormLayout(compatibility)
            selector = QComboBox(compatibility)
            selector.setObjectName(
                f"heatFactorSelector_{line_id}" if prefix == "heat"
                else f"exported_heatFactorSelector_{line_id}"
            )
            reason = QLineEdit(compatibility)
            reason.setObjectName(
                f"heatFactorReason_{line_id}" if prefix == "heat"
                else f"exported_heatFactorReason_{line_id}"
            )
            compatibility_layout.addRow(selector)
            compatibility_layout.addRow(reason)
            compatibility.hide()
            row["factor"] = selector
            row["reason"] = reason
        if not first:
            remove = QPushButton("删除本条来源", container)
            remove.setObjectName(f"remove_{prefix}_{line_id}")
            remove.clicked.connect(lambda _checked=False, _prefix=prefix, _widget=container: self._remove_heat_row(_prefix, _widget))
            layout.addWidget(remove)
        for widget in (source_name, amount, pressure, temperature, enthalpy, steam, enthalpy_mode, factor_mode, measured, factor_source):
            self._wire_dirty_tracking(widget)
        for widget in (pressure, temperature, steam, enthalpy_mode, factor_mode):
            if isinstance(widget, QLineEdit):
                widget.textChanged.connect(lambda *_args, _row=row: self._refresh_heat_row_presentation(_row))
            elif isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(lambda *_args, _row=row: self._refresh_heat_row_presentation(_row))
        factor_mode.currentIndexChanged.connect(lambda *_args, _row=row: _row.__setitem__("legacy_factor_override", False))
        self._refresh_heat_row_presentation(row)
        return row

    def _refresh_heat_row_presentation(self, row: dict[str, object]) -> None:
        mode = row.get("enthalpy_mode")
        manual = isinstance(mode, QComboBox) and mode.currentData() == "MANUAL"
        enthalpy = row.get("enthalpy")
        enthalpy_label = row.get("enthalpy_label")
        if isinstance(enthalpy_label, QWidget):
            enthalpy_label.setVisible(manual)
        if isinstance(enthalpy, QWidget):
            enthalpy.setVisible(manual)
        steam = row.get("steam")
        try:
            steam_kind = _enum(steam.currentData(), SteamKind) if isinstance(steam, QComboBox) else None
        except ValueError:
            steam_kind = None
        superheated = steam_kind is SteamKind.SUPERHEATED
        temperature = row.get("temperature")
        temperature_label = row.get("temperature_label")
        if isinstance(temperature, QWidget):
            temperature.setVisible(superheated)
        if isinstance(temperature_label, QWidget):
            temperature_label.setVisible(superheated)
        factor_mode = row.get("factor_mode")
        try:
            selected_factor_mode = _enum(factor_mode.currentData(), HeatFactorMode) if isinstance(factor_mode, QComboBox) else None
        except ValueError:
            selected_factor_mode = None
        measured_mode = selected_factor_mode is HeatFactorMode.MEASURED
        for key in ("measured", "measured_label", "source", "source_label"):
            part = row.get(key)
            if isinstance(part, QWidget):
                part.setVisible(measured_mode)
        self._refresh_heat_row_preview(row)

    def _refresh_heat_row_preview(self, row: dict[str, object]) -> None:
        preview = row.get("preview")
        pressure_widget = row.get("pressure")
        temperature_widget = row.get("temperature")
        steam_widget = row.get("steam")
        mode_widget = row.get("enthalpy_mode")
        if not isinstance(preview, QLabel) or not isinstance(pressure_widget, QLineEdit) or not isinstance(steam_widget, QComboBox):
            return
        manual = isinstance(mode_widget, QComboBox) and mode_widget.currentData() == "MANUAL"
        if manual:
            preview.setText("独立已知焓：采用填写值，不查询自动物性或旧表参考。")
            return
        try:
            kind = _enum(steam_widget.currentData(), SteamKind)
            line = HeatInput("legacy-heat-preview", None, manual_enthalpy=False, steam_kind=kind,
                pressure_mpa=_value(pressure_widget),
                temperature_c=_value(temperature_widget) if kind is SteamKind.SUPERHEATED and isinstance(temperature_widget,QLineEdit) else None)
            problems = []
            result = self.calculator._enthalpy(line,problems)
            if result is None:
                preview.setText("自动焓：" + (problems[0].message if problems else "请核对蒸汽状态。"))
            else:
                preview.setText("IF97自动焓：" + self.calculator.policy.format_for_display(result.value,2) + " kJ/kg（仅显示修约）")
        except (ValueError, ArithmeticError, DomainValidationError):
            preview.setText("自动焓：请核对蒸汽压力（绝压）和过热蒸汽温度。")

    def _refresh_all_heat_enthalpy_previews(self) -> None:
        for rows in self._heat_rows.values():
            for row in rows:
                self._refresh_heat_row_presentation(row)

    def _convert_legacy_steam_amounts_to_tonnes(self) -> None:
        policy = self.calculator.policy
        for rows in self._heat_rows.values():
            for row in rows:
                amount = row.get("amount")
                if not isinstance(amount, QLineEdit) or not amount.text().strip():
                    continue
                try:
                    tonnes = policy.divide(policy.parse(amount.text().strip()), Decimal("1000"))
                except (InvalidOperation, ValueError, DomainValidationError):
                    continue
                amount.setText(format(tonnes, "f"))

    def _set_legacy_heat_factor_mode(self, row: dict[str, object]) -> None:
        mode = row.get("factor_mode")
        measured = row.get("measured")
        selector = row.get("factor")
        if isinstance(mode, QComboBox):
            selected_mode = HeatFactorMode.MEASURED if _value(measured) is not None else HeatFactorMode.STANDARD_DEFAULT
            mode.setCurrentIndex(max(0, mode.findData(selected_mode)))
        selected_factor = selector.currentData() if isinstance(selector, QComboBox) else None
        default_factor = self._canonical_default_factor("heat_emission_factor_default")
        default_id = getattr(default_factor, "factor_id", None)
        row["legacy_factor_override"] = isinstance(selected_factor, str) and selected_factor != default_id
        self._refresh_heat_row_presentation(row)

    def _add_heat_row(self, prefix: str, *, line_id: str | None = None) -> dict[str, object]:
        rows = self._heat_rows[prefix]
        line_prefix = prefix.replace("_", "-")
        existing_ids = {_value(row["id"]) or str(row["default_line_id"]) for row in rows}
        if line_id is None:
            while True:
                self._heat_row_serials[prefix] += 1
                line_id = f"{line_prefix}-{self._heat_row_serials[prefix]}"
                if line_id not in existing_ids:
                    break
        else:
            serial = line_id.rsplit("-", 1)
            if len(serial) == 2 and serial[0] == line_prefix and serial[1].isdigit():
                self._heat_row_serials[prefix] = max(self._heat_row_serials[prefix], int(serial[1]))
        host = self.heat_rows_layout if prefix == "heat" else self.exported_heat_rows_layout
        row = self._create_heat_row(prefix, first=False, line_id=line_id)
        container = row["widget"]
        selector = row.get("factor")
        if isinstance(selector, QComboBox):
            self._populate_heat_combo(selector)
        host.addWidget(container)
        rows.append(row)
        self._refresh_source_cards()
        return row

    def _remove_heat_row(self, prefix: str, widget: QWidget) -> None:
        rows = self._heat_rows[prefix]
        if len(rows) <= 1:
            return
        for row in tuple(rows):
            if row.get("widget") is widget:
                rows.remove(row)
                widget.setParent(None)
                widget.deleteLater()
        self._bind_heat_aliases(prefix)
        self._refresh_source_cards()

    def _bind_heat_aliases(self, prefix: str) -> None:
        if not self._heat_rows[prefix]:
            return
        field_names = ("heat_id", "heat_amount", "heat_enthalpy", "heat_pressure", "heat_temperature") if prefix == "heat" else ("exported_heat_id", "exported_heat_amount", "exported_heat_enthalpy", "exported_heat_pressure", "exported_heat_temperature")
        for key, value in zip(field_names, ("id", "amount", "enthalpy", "pressure", "temperature")):
            self._fields[key] = self._heat_rows[prefix][0][value]  # type: ignore[assignment]

    def _populate_heat_factor_selector(self) -> None:
        records = sorted(
            self.catalog_service.list_parameter_factors("heat_emission_factor_default"),
            key=lambda item: (-(item.factor_year or 0), item.factor_id),
        )
        self._heat_factor_records = {item.factor_id: item for item in records}
        for rows in self._heat_rows.values():
            for row in rows:
                selector = row.get("factor")
                if isinstance(selector, QComboBox):
                    self._populate_heat_combo(selector)
        if hasattr(self, "heat_factor_selector") and not self._heat_rows["heat"]:
            self._populate_heat_combo(self.heat_factor_selector)
        if hasattr(self, "exported_heat_factor_selector") and not self._heat_rows["exported_heat"]:
            self._populate_heat_combo(self.exported_heat_factor_selector)
        self._refresh_heat_factor_details()

    def _heat_resolution_context(self, *, energy_direction: str = "purchased_heat", confirmed_factor_id: str | None = None, confirmation_reason: str | None = None) -> ParameterResolutionContext:
        return ParameterResolutionContext(
            parameter_id="heat_emission_factor_default",
            standard_id=self.standard_id,
            accounting_period=self._period(),
            parameter_type=ParameterType.HEAT_EMISSION_FACTOR,
            subject_id="purchased_heat",
            emission_source_type=energy_direction,
            confirmed_factor_id=confirmed_factor_id,
            confirmation_reason=confirmation_reason,
            extra_context=(("energy_direction", energy_direction),),
        )

    def _refresh_heat_factor_details(self) -> None:
        if not hasattr(self, "heat_factor_selector"):
            return
        factor_id = self.heat_factor_selector.currentData()
        if factor_id is None or factor_id not in self._heat_factor_records or self._parameter_resolver is None:
            return
        try:
            resolution = self._parameter_resolver.resolve(self._heat_resolution_context())
        except (DomainValidationError, ValueError):
            return
        if (resolution.recommended is not None and resolution.recommended.factor_id == factor_id
                and not self.heat_factor_selection_reason.text().strip()):
            self.heat_factor_selection_reason.setText(resolution.selection_reason)

    def _refresh_electricity_rows(self) -> None:
        try:
            self._electricity("enterprise.current", self._period())
        except (DomainValidationError, InvalidOperation, ValueError) as exc:
            self._electricity_resolution_states.clear()
            message = (
                self._sanitize_business_message(str(exc)) if isinstance(exc, DomainValidationError)
                else "请核对电量、核算期间及因子选项。"
            )
            for row in self._energy_family_rows.get("electricity", ()):
                if row.kind.currentData() == "purchased_electricity" and row.attribute.currentData() != "SELF_CONSUMED_EXCLUDED" and row.amount.text().strip():
                    self._electricity_resolution_states[row.line_id.text().strip()] = "ERROR"
                    row.status.setText(f"电力因子：需要处理 · {message}")
            self._refresh_source_cards()

    def _render_electricity_parameter_states(self, details: tuple[ElectricityConsumptionDetail, ...]) -> None:
        self._electricity_resolution_states.clear()
        energy_rows = {
            row.line_id.text().strip(): row for row in self._energy_family_rows.get("electricity", ())
            if row.kind.currentData() == "purchased_electricity" and row.attribute.currentData() != "SELF_CONSUMED_EXCLUDED"
        }
        for row in energy_rows.values():
            row.status.setText("电力因子：待录入")
        if not details:
            return
        if self._parameter_resolver is None:
            for detail in details:
                row = energy_rows.get(detail.detail_id)
                self._electricity_resolution_states[detail.detail_id] = "ERROR"
                if row is not None:
                    row.status.setText("电力因子：当前参数服务不可用")
            return
        try:
            resolutions = self._parameter_resolver.resolve_electricity_details(
                details,
                snapshot_at=datetime.now(timezone.utc),
            )
        except (DomainValidationError, InvalidOperation, KeyError, ValueError) as exc:
            message = (
                self._sanitize_business_message(str(exc)) if isinstance(exc, DomainValidationError)
                else "请检查因子选项后重试。"
            )
            for detail in details:
                row = energy_rows.get(detail.detail_id)
                self._electricity_resolution_states[detail.detail_id] = "ERROR"
                if row is not None:
                    row.status.setText(f"电力因子：暂未确定 · {message}")
            return
        for resolution in resolutions:
            detail_id = resolution.detail.detail_id
            row = energy_rows.get(detail_id)
            if resolution.route.value == "DELEGATE_DIRECT_FUEL_PATH":
                self._electricity_resolution_states[detail_id] = "DELEGATED"
                if row is not None:
                    row.status.setText("电力因子：自发自用化石能源电力转入直接燃料排放路径")
                continue
            selected = resolution.parameter_resolution.recommended if resolution.parameter_resolution else None
            snapshot = resolution.snapshot
            if selected is not None and snapshot is not None:
                self._electricity_resolution_states[detail_id] = "RESOLVED"
                if row is not None:
                    factor = selected.factor
                    category_value = getattr(selected.category, "value", selected.category)
                    is_user_provided = category_value == "USER_PROVIDED"
                    category = "用户手动填写" if is_user_provided else self.catalog_service.value_category_label(selected.category)
                    display_value = self.calculator.policy.format_for_display(Decimal(str(factor.value)), 2)
                    source_summary = (
                        factor.source_location or ("本次用户填写" if is_user_provided else "来源资料见记录快照")
                    )
                    row.status.setToolTip(source_summary)
                    selected_option = row.factor_selector.currentData()
                    source_name = ("本次用户填写" if is_user_provided else
                                   getattr(selected_option, "source_document_name", None) or "来源名称未记录")
                    clause_summary = format_source_reference(
                        source_summary, source_name=source_name,
                        table_number=getattr(selected_option, "table_number", None),
                    )
                    row.status.setText(
                        f"电力因子：已确定 {display_value} {factor.unit} · {category} · {clause_summary}"
                    )
                continue
            self._electricity_resolution_states[detail_id] = "BLOCKED"
            if row is not None:
                problem = resolution.problems[0] if resolution.problems else None
                message = getattr(problem, "message", "当前明细未形成可用参数快照")
                row.status.setText(f"电力因子：需要处理 · {message}")
