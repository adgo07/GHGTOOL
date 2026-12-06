"""Render carbon accounting source states and validation feedback."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QLineEdit, QTreeWidgetItem, QWidget

from packages.core import ElectricityAttribute
from packages.standards.carbon_material import (
    EmissionSourceStatus,
    FuelPath,
    HeatFactorMode,
    MaterialBasis,
    MaterialComponentKind,
    SteamKind,
)
from packages.standards.carbon_material_normalization import normalize_material_inputs
from packages.standards.carbon_material_process_inputs import (
    PROCESS_MATERIAL_ROLES as _PROCESS_MATERIAL_ROLES,
)

from .carbon_material_form_fields import _INTERNAL_TOKEN_RE, _INTERNAL_VARIABLE_RE, _value, _enum
from .carbon_material_row_widgets import _UnifiedEnergyRow
from .field_specs import SOURCE_LABELS, get_field_spec
from .source_cards import SourceCardPresentationState


class _AccountingFeedback:
    def _source_id_for_problem_field(self, field_id: str | None) -> str | None:
        """Map an existing Domain problem field to a Presentation source card.

        This is ownership metadata for the UI only.  It does not decide whether
        a problem exists or reproduce any Domain validation rule.  Dynamic line
        IDs are resolved from the current page input so errors such as
        ``heat-1`` remain attributable to the correct card.
        """

        if not field_id:
            return None
        source_ids = tuple(self._source_cards)
        for source_id in source_ids:
            if field_id == source_id or field_id.startswith(f"{source_id}."):
                return source_id

        dynamic_field_owners: dict[str, str] = {}
        process_owners = {
            "calcination": "CAR-SRC-CALCINATION-001",
            "baking": "CAR-SRC-BAKING-001",
            "graphitization": "CAR-SRC-GRAPHITIZATION-001",
            "fume": "CAR-SRC-FUME-INCINERATION-001",
            "fgd": "CAR-SRC-FGD-001",
        }
        for prefix, source_id in process_owners.items():
            for row in self._process_rows.get(prefix, ()):
                instance_id = str(row.get("instance_id", ""))
                if instance_id and instance_id in field_id:
                    return source_id
        for row in self._energy_rows:
            line_id = row.line_id.text().strip()
            if not line_id:
                continue
            kind = row.kind.currentData()
            if kind == "exported_electricity":
                dynamic_field_owners[line_id] = "CAR-SRC-EXPORTED-ELECTRICITY-001"
            elif kind == "exported_heat":
                dynamic_field_owners[line_id] = "CAR-SRC-EXPORTED-HEAT-001"
            elif row.family == "heat":
                dynamic_field_owners[line_id] = "CAR-SRC-PURCHASED-HEAT-001"
            else:
                dynamic_field_owners[line_id] = "CAR-SRC-PURCHASED-ELECTRICITY-001"
        for row in self._electricity_rows:
            detail_id = row.detail_id.text().strip()
            if detail_id:
                dynamic_field_owners[detail_id] = "CAR-SRC-PURCHASED-ELECTRICITY-001"
        for row in self._output_electricity_rows:
            line_id = _value(row.get("id"))
            if line_id:
                dynamic_field_owners[line_id] = "CAR-SRC-EXPORTED-ELECTRICITY-001"
        for prefix, source_id in (("heat", "CAR-SRC-PURCHASED-HEAT-001"), ("exported_heat", "CAR-SRC-EXPORTED-HEAT-001")):
            for row in self._heat_rows[prefix]:
                line_id = _value(row.get("id"))
                if line_id:
                    dynamic_field_owners[line_id] = source_id
        for field_key, source_id, default_id in (
            ("heat_id", "CAR-SRC-PURCHASED-HEAT-001", "heat-1"),
            ("exported_electricity_id", "CAR-SRC-EXPORTED-ELECTRICITY-001", "exported-electricity-1"),
            ("exported_heat_id", "CAR-SRC-EXPORTED-HEAT-001", "exported-heat-1"),
        ):
            if self._field_has_value(f"{field_key}") or self._field_has_value(f"{field_key.replace('_id', '_amount')}"):
                dynamic_field_owners[_value(self._fields[field_key]) or default_id] = source_id

        for dynamic_id, source_id in dynamic_field_owners.items():
            if field_id == dynamic_id or field_id.startswith(f"{dynamic_id}."):
                return source_id
            if source_id in {
                "CAR-SRC-PURCHASED-HEAT-001",
                "CAR-SRC-EXPORTED-HEAT-001",
            } and field_id.startswith(f"CAR-FLD-HEAT-{dynamic_id}-"):
                return source_id

        field_prefix_owners = (
            ("CAR-FLD-F01-", "CAR-SRC-FUEL-001"),
            ("CAR-FLD-P01-", "CAR-SRC-CALCINATION-001"),
            ("CAR-FLD-P02-", "CAR-SRC-BAKING-001"),
            ("CAR-FLD-P03-", "CAR-SRC-GRAPHITIZATION-001"),
            ("CAR-FLD-P04A-", "CAR-SRC-FUME-INCINERATION-001"),
            ("CAR-FLD-P04B-", "CAR-SRC-FGD-001"),
            ("CAR-FLD-PWR-PURCHASED-", "CAR-SRC-PURCHASED-ELECTRICITY-001"),
            ("CAR-FLD-POWER-EXPORTED-", "CAR-SRC-EXPORTED-ELECTRICITY-001"),
            ("CAR-FLD-HEAT-PURCHASED-", "CAR-SRC-PURCHASED-HEAT-001"),
            ("CAR-FLD-HEAT-EXPORTED-", "CAR-SRC-EXPORTED-HEAT-001"),
        )
        return next((source_id for prefix, source_id in field_prefix_owners if field_id.startswith(prefix)), None)

    def _source_ids_for_domain_errors(self, problems: tuple[object, ...]) -> set[str]:
        return {
            source_id
            for problem in problems
            if getattr(getattr(problem, "level", None), "value", None) == "ERROR"
            for source_id in (self._source_id_for_problem_field(getattr(problem, "field_id", None)),)
            if source_id is not None
        }

    @staticmethod
    def _input_has_value(widget: QWidget | None) -> bool:
        return isinstance(widget, QLineEdit) and bool(widget.text().strip())

    def _field_has_value(self, key: str) -> bool:
        return self._input_has_value(self._fields.get(key))

    def _process_card_profile(self, prefix: str, fields: tuple[str, ...]) -> tuple[bool, bool, bool]:
        active = 0
        all_complete = True
        any_invalid = False
        for row in self._process_rows.get(prefix, ()):
            row_fields = row.get("fields", {})
            if prefix == "fgd":
                components = row.get("components", [])
                assert isinstance(components, list)
                active_components = [
                    component for component in components
                    if any(self._input_has_value(component.get(field)) for field in ("cal", "i", "ef1", "tr"))
                    or (
                        isinstance(component.get("carbonate_type"), QComboBox)
                        and bool(component["carbonate_type"].currentText().strip())
                        and component["carbonate_type"].currentText().strip() != "未选择碳酸盐种类"
                    )
                ]
                if not active_components:
                    continue
                active += 1
                legacy_amounts = bool(row.get("legacy_component_amounts"))
                for component in active_components:
                    amount = component.get("cal") if legacy_amounts else row.get("group_amount")
                    factor = component.get("ef1")
                    selector = component.get("carbonate_type")
                    carbonate_text = selector.currentText().strip() if isinstance(selector, QComboBox) else ""
                    option = self._carbonate_option_for_text(carbonate_text)
                    catalog_selected = (
                        option is not None
                        and component.get("factor_mode") == "CATALOG"
                        and component.get("catalog_factor_id") == option.factor.factor_id
                    )
                    type_or_factor = (
                        (option is not None and (catalog_selected or self._input_has_value(factor)))
                        or bool(carbonate_text and self._input_has_value(factor))
                    )
                    fields_complete = self._input_has_value(amount) and type_or_factor
                    checked_fields = ("i", "ef1", "tr", "cal") if legacy_amounts else ("i", "ef1", "tr")
                    fields_invalid = any(
                        isinstance(component.get(key), QLineEdit)
                        and component[key].text().strip()
                        and not component[key].hasAcceptableInput()
                        for key in checked_fields
                    )
                    all_complete = all_complete and fields_complete
                    any_invalid = any_invalid or fields_invalid
                continue
            assert isinstance(row_fields, dict)
            material_rows = self._material_inputs(row) if prefix in _PROCESS_MATERIAL_ROLES else ()
            material_active = any(
                any(value is not None and str(value).strip() for value in (
                    line.name, line.mass_t, line.fixed_carbon_percent, line.volatile_matter_percent,
                ))
                for line in material_rows
            )
            if material_active:
                normalized = normalize_material_inputs(prefix, material_rows, policy=self.calculator.policy)
                active += 1
                all_complete = all_complete and not normalized.problems
                any_invalid = any_invalid or bool(normalized.problems)
                continue
            controls_key = str(row.get("controls_key", prefix))
            present_fields = [self._input_has_value(row_fields.get(field)) for field in fields]
            if not any(present_fields):
                continue
            active += 1
            row_complete = all(present_fields)
            row_invalid = any(
                isinstance(row_fields.get(field), QLineEdit)
                and row_fields[field].text().strip()
                and not row_fields[field].hasAcceptableInput()
                for field in fields
            )
            controls = self._material_controls.get(controls_key)
            if controls is not None:
                basis_keys = ("mass_basis", "composition_basis", "normalized_basis")
                component_keys = ("fixed_carbon_component_kind", "volatile_matter_component_kind")
                basis_defaults = {key: MaterialBasis.RECEIVED for key in basis_keys}
                component_defaults = {
                    "fixed_carbon_component_kind": MaterialComponentKind.FIXED_CARBON,
                    "volatile_matter_component_kind": MaterialComponentKind.VOLATILE_MATTER,
                }
                row_complete = row_complete and all(
                    (
                        self._material_basis_value(controls, key, basis_defaults[key])
                        if key in basis_defaults
                        else self._material_component_value(controls, key, component_defaults[key])
                    ) is not None
                    for key in basis_keys + component_keys
                )
            all_complete = all_complete and row_complete
            any_invalid = any_invalid or row_invalid
        return active > 0, active > 0 and all_complete, any_invalid

    def _active_heat_rows(self, kind: str) -> list[_UnifiedEnergyRow]:
        return [
            row for row in self._energy_family_rows.get("heat", ())
            if row.kind.currentData() == kind
            and (
                bool(row.amount.text().strip())
                or bool(row.pressure.text().strip())
                or bool(row.temperature.text().strip())
                or bool(row.enthalpy.text().strip())
                or row.enthalpy_mode.currentData() == "MANUAL"
                or row.heat_kind.currentData() == SteamKind.SUPERHEATED
                or _enum(row.heat_factor_mode.currentData(), HeatFactorMode) is HeatFactorMode.MEASURED
                or bool(row.measured_heat_factor.text().strip())
                or bool(row.heat_source.text().strip())
                or row.heat_boundary.currentData() != "UNCONFIRMED"
                or row.heat_fuel_accounted.currentData() is not None
            )
        ]

    def _derive_source_card_state(self, source_id: str) -> tuple[SourceCardPresentationState, str]:
        status = _enum(self._source_statuses[source_id].currentData(), EmissionSourceStatus)
        if status is EmissionSourceStatus.NOT_INVOLVED:
            return SourceCardPresentationState.NOT_INVOLVED, "未启用"
        if status is EmissionSourceStatus.UNCONFIRMED:
            return SourceCardPresentationState.UNCONFIRMED, "待确认"

        present = False
        complete = False
        invalid = False
        summary = "尚未录入活动数据"
        if source_id == "CAR-SRC-FUEL-001":
            active_rows = [row for row in self._fuel_rows if row.activity.text().strip()]
            present = bool(active_rows)
            row_ready: list[bool] = []
            row_invalid: list[bool] = []
            for row in active_rows:
                direct = row.carbon_basis.currentData() == "DIRECT"
                carbon_edit = row.carbon_direct if direct else row.carbon
                carbon_ready = bool(carbon_edit.text().strip()) and carbon_edit.hasAcceptableInput()
                try:
                    path = _enum(row.path.currentData(), FuelPath)
                except (TypeError, ValueError):
                    path = FuelPath.MASS
                if not direct and path is not FuelPath.HEAT:
                    lhv_ready = bool(row.lower_heating_value.text().strip()) and row.lower_heating_value.hasAcceptableInput()
                else:
                    lhv_ready = True
                oxidation_ready = bool(row.oxidation.text().strip()) and row.oxidation.hasAcceptableInput()
                row_ready.append(bool(row.fuel_type.currentText().strip()) and carbon_ready and lhv_ready and oxidation_ready)
                row_invalid.append(
                    not row.activity.hasAcceptableInput()
                    or bool(carbon_edit.text().strip() and not carbon_edit.hasAcceptableInput())
                    or bool(row.lower_heating_value.text().strip() and not row.lower_heating_value.hasAcceptableInput())
                    or bool(row.oxidation.text().strip() and not row.oxidation.hasAcceptableInput())
                )
            complete = present and all(row_ready)
            invalid = any(row_invalid)
            summary = f"{len(active_rows)} 条燃料明细" if present else "尚未录入燃料"
        elif source_id in {
            "CAR-SRC-CALCINATION-001",
            "CAR-SRC-BAKING-001",
            "CAR-SRC-GRAPHITIZATION-001",
            "CAR-SRC-FUME-INCINERATION-001",
            "CAR-SRC-FGD-001",
        }:
            process_by_source = {
                "CAR-SRC-CALCINATION-001": ("calcination", ("gc", "wfc", "cc", "ucc", "du", "wfc_c", "wvar", "wvar_c")),
                "CAR-SRC-BAKING-001": ("baking", ("bpm", "bpmfc", "bg", "bgfc", "bwt", "bp", "bpfc", "bpmvar", "bgvar")),
                "CAR-SRC-GRAPHITIZATION-001": ("graphitization", ("gpm", "gpmfc", "gta", "gtafc", "gwt", "gp", "gpfc", "gpmvar")),
                "CAR-SRC-FUME-INCINERATION-001": ("fume", ("q", "qvar", "hm", "fch", "fox", "duration")),
                "CAR-SRC-FGD-001": ("fgd", ("cal", "i", "ef1", "tr")),
            }
            prefix, fields = process_by_source[source_id]
            present, complete, invalid = self._process_card_profile(prefix, fields)
            summary = f"{len(self._process_rows[prefix])} 条过程实例 · 已录入活动数据" if present else "尚未录入活动数据"
        elif source_id == "CAR-SRC-PURCHASED-ELECTRICITY-001":
            active_rows = [
                row for row in self._energy_family_rows.get("electricity", ())
                if row.kind.currentData() == "purchased_electricity"
                and row.attribute.currentData() != "SELF_CONSUMED_EXCLUDED"
                and (
                    bool(row.amount.text().strip())
                    or row.attribute.currentData() != ElectricityAttribute.ORDINARY
                    or row.factor_mode.currentData() == "MANUAL"
                    or bool(row.manual_factor.text().strip())
                    or bool(row.electricity_source.text().strip())
                )
            ]
            present = bool(active_rows)
            complete = present and all(
                bool(row.amount.text().strip())
                and row.amount.hasAcceptableInput()
                and self._electricity_resolution_states.get(row.line_id.text().strip()) == "RESOLVED"
                for row in active_rows
            )
            invalid = any(
                (bool(row.amount.text().strip()) and not row.amount.hasAcceptableInput())
                or self._electricity_resolution_states.get(row.line_id.text().strip()) in {"BLOCKED", "DELEGATED", "ERROR"}
                for row in active_rows
            )
            summary = f"{len(active_rows)} 条电力明细" if active_rows else "尚未录入电力明细"
        elif source_id == "CAR-SRC-PURCHASED-HEAT-001":
            active_rows = self._active_heat_rows("purchased_heat")
            present = bool(active_rows)
            complete = present and all(
                ((row.heat_boundary.currentData() == "INSIDE_ENTERPRISE" and row.heat_fuel_accounted.currentData() is True)
                 or bool(row.amount.text().strip()) and row.amount.hasAcceptableInput())
                and self._unified_heat_row_profile_complete(row)
                for row in active_rows
            )
            invalid = any(
                (bool(row.amount.text().strip()) and not row.amount.hasAcceptableInput())
                or not self._unified_heat_row_profile_complete(row)
                for row in active_rows
            )
            summary = f"{len(active_rows)} 条热力来源" if present else "尚未录入热力活动数据"
        elif source_id == "CAR-SRC-EXPORTED-ELECTRICITY-001":
            active_rows = [
                row for row in self._energy_family_rows.get("electricity", ())
                if row.kind.currentData() == "exported_electricity"
            ]
            present = bool(active_rows)
            complete = present and all(
                bool(row.amount.text().strip())
                and row.amount.hasAcceptableInput()
                and (
                    row.factor_mode.currentData() != "MANUAL"
                    or (bool(row.manual_factor.text().strip()) and row.manual_factor.hasAcceptableInput())
                )
                for row in active_rows
            )
            invalid = any(
                (bool(row.amount.text().strip()) and not row.amount.hasAcceptableInput())
                or (row.factor_mode.currentData() == "MANUAL" and bool(row.manual_factor.text().strip()) and not row.manual_factor.hasAcceptableInput())
                for row in active_rows
            )
            summary = f"{len(active_rows)} 条输出电力来源" if active_rows else "尚未录入输出电力"
        elif source_id == "CAR-SRC-EXPORTED-HEAT-001":
            active_rows = self._active_heat_rows("exported_heat")
            present = bool(active_rows)
            complete = present and all(
                bool(row.amount.text().strip())
                and row.amount.hasAcceptableInput()
                and self._unified_heat_row_profile_complete(row)
                for row in active_rows
            )
            invalid = any(
                (bool(row.amount.text().strip()) and not row.amount.hasAcceptableInput())
                or not self._unified_heat_row_profile_complete(row)
                for row in active_rows
            )
            summary = f"{len(active_rows)} 条输出热力来源" if active_rows else "尚未录入输出热力"

        # A card may only report completed after a real existing validation run
        # has stopped reporting a source-scoped error.  This deliberately
        # consumes Domain feedback instead of reproducing Domain rules here.
        if source_id in self._known_source_errors:
            invalid = True
        if invalid or not present or (present and not complete):
            return SourceCardPresentationState.NEEDS_ATTENTION, f"{summary} · 需要处理"
        if complete:
            return SourceCardPresentationState.COMPLETED, f"{summary} · 已完成"
        return SourceCardPresentationState.NEEDS_ATTENTION, f"{summary} · 需要处理"

    @staticmethod
    def _unified_heat_row_profile_complete(row: _UnifiedEnergyRow) -> bool:
        if row.kind.currentData() == "purchased_heat":
            boundary = row.heat_boundary.currentData()
            accounted = row.heat_fuel_accounted.currentData()
            if boundary == "INSIDE_ENTERPRISE" and accounted is True:
                return True
            if boundary != "OUTSIDE_ENTERPRISE" or accounted is True:
                return False
        if row.enthalpy_mode.currentData() == "MANUAL":
            enthalpy_ready = bool(row.enthalpy.text().strip()) and row.enthalpy.hasAcceptableInput()
        else:
            enthalpy_ready = bool(row.pressure.text().strip()) and row.pressure.hasAcceptableInput()
            if _enum(row.heat_kind.currentData(), SteamKind) is SteamKind.SUPERHEATED:
                enthalpy_ready = enthalpy_ready and bool(row.temperature.text().strip()) and row.temperature.hasAcceptableInput()
        factor_ready = (_enum(row.heat_factor_mode.currentData(), HeatFactorMode) is not HeatFactorMode.MEASURED
                        or bool(row.measured_heat_factor.text().strip()) and row.measured_heat_factor.hasAcceptableInput())
        return enthalpy_ready and factor_ready

    def _refresh_source_cards(self, *_args: object) -> None:
        if not self._source_cards or not hasattr(self, "heat_factor_selector"):
            return
        visibility_changed = False
        for source_id, card in self._source_cards.items():
            state, summary = self._derive_source_card_state(source_id)
            card.set_presentation_state(state, summary, show_summary=False)
            is_energy_adapter = source_id in {
                "CAR-SRC-PURCHASED-ELECTRICITY-001", "CAR-SRC-EXPORTED-ELECTRICITY-001",
                "CAR-SRC-PURCHASED-HEAT-001", "CAR-SRC-EXPORTED-HEAT-001",
            }
            visible = (
                not is_energy_adapter
                and _enum(self._source_statuses[source_id].currentData(), EmissionSourceStatus) is EmissionSourceStatus.INVOLVED
            )
            if card.isHidden() == visible:
                card.setVisible(visible)
                visibility_changed = True
        energy_families = {
            "electricity": ("CAR-SRC-PURCHASED-ELECTRICITY-001", "CAR-SRC-EXPORTED-ELECTRICITY-001"),
            "heat": ("CAR-SRC-PURCHASED-HEAT-001", "CAR-SRC-EXPORTED-HEAT-001"),
        }
        for family, source_ids in energy_families.items():
            card = self._unified_energy_cards.get(family)
            if card is not None:
                visible = any(self._energy_source_is_enabled(source_id) for source_id in source_ids)
                if card.isHidden() == visible:
                    card.setVisible(visible)
                    visibility_changed = True
        if hasattr(self, "source_directory"):
            self.source_directory.refresh()
        self._refresh_source_group_states()
        self._refresh_entry_titles()
        self._refresh_live_feedback()
        if visibility_changed:
            self._schedule_layout_refresh()

    def _refresh_live_feedback(self) -> None:
        """Show the most recent Domain feedback without duplicating its rules."""

        if not hasattr(self, "confirmed_source_count"):
            return
        confirmed = sum(
            _enum(combo.currentData(), EmissionSourceStatus) is EmissionSourceStatus.INVOLVED
            for combo in self._source_statuses.values()
        )
        if self._validation_count_override is not None:
            errors, reminders = self._validation_count_override
        else:
            errors = 0
            reminders = 0
        self.confirmed_source_count.setText(f"已确认排放源：{confirmed}")
        self.error_count.setText(f"错误：{errors}")
        self.reminder_count.setText(f"提醒：{reminders}")
        if errors:
            self.calculation_status_hint.setText(f"未完成：请修正{errors}项问题。点击问题可定位到输入项。")
        elif reminders:
            self.calculation_status_hint.setText(
                f"已生成核算记录，含{reminders}项非致命提醒。"
                if self._calculation_has_result else "仍有待确认或未完成的排放源；可继续填写后计算。"
            )
        elif self._stale_result_notice:
            self.calculation_status_hint.setText("输入已修改，原核算结果已过期；请重新计算，新记录不会覆盖旧记录。")
        elif self._calculation_has_result:
            self.calculation_status_hint.setText("结果已生成；如修改输入，请重新计算以形成新的记录。")
        else:
            self.calculation_status_hint.setText("计算通过后自动新增正式记录。")

    @classmethod
    def _sanitize_business_message(cls, message: str) -> str:
        business_message = message.replace(
            "非收到基数据缺少水分/换算证据",
            "非收到基数据缺少数据来源记录或换算依据",
        )
        business_message = business_message.replace("换算证据", "换算依据")
        business_message = business_message.replace("证据", "数据来源或换算依据")
        business_message = business_message.replace("G05", "电力参数规则")
        business_message = business_message.replace("resolver", "参数服务")
        business_message = business_message.replace("candidate", "适用值")
        business_message = _INTERNAL_TOKEN_RE.sub("相关业务项目", business_message)
        business_message = _INTERNAL_VARIABLE_RE.sub("参数规则", business_message)
        return business_message

    def _business_problem_message(self, problem: object) -> str:
        code = str(getattr(problem, "code", ""))
        if code == "CAR-VAL-FACTOR-SOURCE" and getattr(getattr(problem, "level", None), "value", "") == "WARNING":
            return "企业参数来源说明未提供；本次仍按已录入的数值计算，建议补充资料以便追溯。"
        if code == "CAR-VAL-HEAT-FACTOR-DEFAULT":
            return "当前无法读取适用的国家因子库热力缺省值，请核对核算期间，或提供有依据的实测因子。"
        if code == "CAR-VAL-STEAM-STATE":
            message = str(getattr(problem,"message",""))
            if "版本" in message or "实现不可用" in message:
                return "自动蒸汽焓计算组件不可用或版本不匹配，请检查软件安装；也可提供有依据的独立已知焓。"
            return self._sanitize_business_message(message)
        fixed_messages = {
            "CAR-VAL-MATERIAL-BASIS-CONVERSION": "请核对物料的计量基准、换算方法和水分。使用已换算的数值时，请确认换算状态。",
            "CAR-VAL-MATERIAL-BASIS-CONSISTENCY": "质量数据和成分含量的数据口径不一致，当前不能直接计算。请统一两项口径并提供换算依据。",
            "CAR-VAL-MATERIAL-COMPONENT-KIND": "固定碳或挥发分字段性质与标准要求不一致，请检查对应字段。",
            "CAR-VAL-BOUNDARY-UNCONFIRMED": "核算边界尚未确认，请确认本次核算边界。",
            "CAR-VAL-OTHER-STANDARD": "本次炭素核算可继续；其他行业活动或运输应按相应标准另行核算，符合条件的外部CO₂可单独补充。",
            "CAR-VAL-STEAM-STATE": "购入热力的蒸汽状态资料不完整，请补充焓值或压力等必要数据。",
            "CAR-VAL-PARAMETER-RESOLVER-MISSING": "暂时无法取得适用的标准参数，请检查参数数据后重试。",
            "GEN-PAR-STANDARD-DEFAULT-MISSING": "当前无法取得适用的标准缺省参数，请检查标准参数目录后重试。",
            "CAR-VAL-PARAMETER-NONNEGATIVE": "含碳量、热值或排放因子不能为负数，请核对录入值和参数来源。",
            "CAR-VAL-PARAMETER-RATIO-RANGE": "比例参数须在0到1之间，请核对录入值。",
            "CAR-VAL-CARBONATE-FACTOR-MISSING": "请选择脱硫剂中的碳酸盐种类，或提供可追溯的排放因子。",
            "CAR-VAL-FACTOR-SOURCE": "参数缺少可核对的来源、版本或条款定位，请补充来源资料。",
            "GEN-VAL-FACTOR-SOURCE": "参数来源资料不完整，请补充来源说明或资料编号。",
            "GEN-VAL-UNIT-INCOMPATIBLE": "录入数值的单位与所需单位不一致，请核对后重试。",
            "CAR-VAL-PERCENT-RANGE": "比例须在0%到100%之间，请核对录入值。",
            "CAR-VAL-FUEL-LHV-NOT-APPLICABLE": "热量路径的活动量已经是热量，不需要低位发热量；请清空低位发热量后重试。",
            "GEN-PAR-NO-APPLICABLE-VALUE": "当前明细没有可用的适用参数，请补充或检查参数资料。",
            "GEN-VAL-REQUIRED-MISSING": "必填信息不完整，请补充后再试。",
        }
        if code in fixed_messages:
            return fixed_messages[code]
        return self._sanitize_business_message(str(getattr(problem, "message", "当前数据需要检查。")))

    def _process_instance_message_prefix(self, problem: object) -> tuple[str, str | None]:
        field_id = str(getattr(problem, "field_id", "") or "")
        code = str(getattr(problem, "code", ""))
        process_labels = {
            "calcination": "煅烧过程",
            "baking": "焙烧/炭化过程",
            "graphitization": "石墨化过程",
            "fume": "烟气焚烧过程",
            "fgd": "脱硫剂组",
        }
        field_aliases = {
            "fume": {"Q": "q", "QVAR": "qvar", "HM": "hm", "FCH": "fch", "FOX": "fox", "T": "duration"},
            "fgd": {"CAL": "cal", "I": "i", "EF1": "ef1", "TR": "tr"},
        }
        for prefix, rows in self._process_rows.items():
            for index, row in enumerate(rows, start=1):
                instance_id = str(row.get("instance_id", ""))
                if not instance_id or instance_id not in field_id:
                    continue
                context = f"{process_labels[prefix]} {index}："
                missing_label = None
                if code == "GEN-VAL-REQUIRED-MISSING":
                    field_name = field_id.rsplit("-", 1)[-1]
                    field_name = field_aliases.get(prefix, {}).get(field_name, field_name.lower())
                    try:
                        missing_label = get_field_spec(f"{prefix}.{field_name}").label
                    except KeyError:
                        if prefix == "fgd":
                            missing_label = "碳酸盐组分"
                return context, missing_label
        return "", None

    def _add_validation_problem(self, problem: object, technical_lines: list[str]) -> None:
        level = str(getattr(getattr(problem, "level", None), "value", "ERROR"))
        code = str(getattr(problem, "code", "未提供代码"))
        raw_message = str(getattr(problem, "message", "当前数据需要检查。"))
        field_id = str(getattr(problem, "field_id", "") or "")
        source_id = self._source_id_for_problem_field(field_id)
        source_label = SOURCE_LABELS.get(source_id or "", "核算信息")
        context, missing_label = self._process_instance_message_prefix(problem)
        target_name = self._validation_target_name(field_id, source_id)
        business_message = self._business_problem_message(problem)
        field_label = missing_label or self._validation_field_label(target_name)
        if field_label:
            business_message = f"{field_label}：{business_message}"
        bucket = "必须修正" if level == "ERROR" else "提醒"
        root = self._validation_root(bucket)
        source_item = self._validation_child(root, source_label, ("source", source_id or "general"))
        source_item.setData(0, Qt.ItemDataRole.UserRole + 1, source_id)
        parent = source_item
        if context:
            context_label = context.rstrip("：")
            parent = self._validation_child(source_item, context_label, ("instance", context_label))
        item = QTreeWidgetItem([business_message])
        item.setData(0, Qt.ItemDataRole.UserRole, target_name)
        item.setData(0, Qt.ItemDataRole.UserRole + 1, source_id)
        item.setToolTip(0, "点击定位到需要处理的输入项。" if target_name else "")
        parent.addChild(item)
        for node in (root, source_item, parent):
            self.validation_list.expandItem(node)
        self._update_validation_root_labels()
        technical_lines.append(f"{level}：{raw_message} [{code}]")

    def _validation_root(self, label: str) -> QTreeWidgetItem:
        for index in range(self.validation_list.topLevelItemCount()):
            item = self.validation_list.topLevelItem(index)
            if item.data(0, Qt.ItemDataRole.UserRole + 2) == label:
                return item
        item = QTreeWidgetItem([label])
        item.setData(0, Qt.ItemDataRole.UserRole + 2, label)
        self.validation_list.addTopLevelItem(item)
        return item

    @staticmethod
    def _validation_child(parent: QTreeWidgetItem, label: str, key: tuple[str, str]) -> QTreeWidgetItem:
        for index in range(parent.childCount()):
            item = parent.child(index)
            if item.data(0, Qt.ItemDataRole.UserRole + 2) == key:
                return item
        item = QTreeWidgetItem([label])
        item.setData(0, Qt.ItemDataRole.UserRole + 2, key)
        parent.addChild(item)
        return item

    @classmethod
    def _tree_leaf_count(cls, item: QTreeWidgetItem) -> int:
        if item.childCount() == 0:
            return 1
        return sum(cls._tree_leaf_count(item.child(index)) for index in range(item.childCount()))

    def _update_validation_root_labels(self) -> None:
        for index in range(self.validation_list.topLevelItemCount()):
            root = self.validation_list.topLevelItem(index)
            root_label = str(root.data(0, Qt.ItemDataRole.UserRole + 2))
            root.setText(0, f"{root_label}（{self._tree_leaf_count(root)}）")

    def _validation_field_label(self, target_name: str | None) -> str | None:
        if not target_name:
            return None
        widget = self.findChild(QWidget, target_name)
        business_label = widget.property("businessFieldLabel") if widget is not None else None
        if isinstance(business_label, str):
            return business_label
        key = widget.property("fieldSpecKey") if widget is not None else None
        if isinstance(key, str):
            try:
                return get_field_spec(key).label
            except KeyError:
                return None
        labels = {
            "fuelcustomname": "具体燃料名称",
            "fuelactivity": "活动量",
            "fuelcarbon": "单位含碳量",
            "fueloxidation": "碳氧化率",
            "fuellhv": "低位发热量",
            "electricityamount": "用电量（MWh）",
        }
        return next((label for marker, label in labels.items() if marker in target_name.lower()), None)

    def _validation_target_name(self, field_id: str, source_id: str | None) -> str | None:
        upper = field_id.upper()
        for row in self._fuel_rows:
            fuel_id = row.internal_id.text().strip()
            if fuel_id and fuel_id in field_id:
                for suffix, widget in (
                    ("ACTIVITY", row.activity), ("LHV", row.lower_heating_value),
                    ("CARBON", row.carbon_direct if row.carbon_basis.currentData() == "DIRECT" else row.carbon), ("FOX", row.oxidation),
                    ("FUEL-NAME", row.custom_name),
                ):
                    if upper.endswith(suffix):
                        return widget.objectName()
        process_aliases = {
            "calcination": {},
            "baking": {},
            "graphitization": {},
            "fume": {"Q": "q", "QVAR": "qvar", "HM": "hm", "FCH": "fch", "FOX": "fox", "T": "duration"},
        }
        for prefix in ("calcination", "baking", "graphitization", "fume"):
            for row in self._process_rows[prefix]:
                instance_id = str(row.get("instance_id", ""))
                if instance_id and instance_id in field_id:
                    materials = row.get("materials", [])
                    if isinstance(materials, list):
                        for material in materials:
                            if not isinstance(material, dict):
                                continue
                            material_id = str(material.get("line_id", ""))
                            if not material_id or material_id not in field_id:
                                continue
                            suffix = field_id.rsplit(material_id, 1)[-1].lower()
                            key = next((name for marker, name in (
                                (".moisture_received_percent", "moisture_received_percent"),
                                (".conversion_method", "conversion_method"),
                                (".mass_basis", "mass_basis"),
                                (".composition_basis", "composition_basis"),
                                (".fixed_carbon", "fixed_carbon"),
                                (".volatile_matter", "volatile_matter"),
                                (".mass", "mass"),
                                (".name", "name"),
                                (".role", "role"),
                            ) if marker in suffix), None)
                            widget = material.get(key) if key else None
                            if isinstance(widget, QWidget):
                                return widget.objectName()
                    if "material-" in field_id:
                        add_button = self.findChild(QWidget, f"add_{prefix}_material_{instance_id}")
                        if add_button is not None:
                            return add_button.objectName()
                    for key, widget in row.get("fields", {}).items():
                        aliases = process_aliases[prefix]
                        if (upper.endswith(str(key).upper()) or any(
                            alias == upper.rsplit("-", 1)[-1] and actual == key
                            for alias, actual in aliases.items()
                        )) and isinstance(widget, QWidget):
                            return widget.objectName()
        for row in self._process_rows["fgd"]:
            instance_id = str(row.get("instance_id", ""))
            if not instance_id or instance_id not in field_id:
                continue
            suffix = field_id.rsplit(f"{instance_id}-", 1)[-1].split("-")
            components = row.get("components", [])
            if suffix and suffix[0].isdigit() and isinstance(components, list):
                component_index = int(suffix[0])
                if component_index < len(components) and isinstance(components[component_index], dict):
                    component = components[component_index]
                    field_name = suffix[-1].lower()
                    selector = component.get("carbonate_type")
                    if field_name == "cal" and not row.get("legacy_component_amounts"):
                        group_amount = row.get("group_amount")
                        if isinstance(group_amount, QWidget):
                            return group_amount.objectName()
                    if field_name == "ef1" and isinstance(selector, QComboBox) and selector.currentData() is None:
                        return selector.objectName()
                    widget = component.get(field_name) if field_name in {"cal", "i", "ef1", "tr"} else None
                    if isinstance(widget, QWidget):
                        return widget.objectName()
                    if isinstance(selector, QWidget):
                        return selector.objectName()
            button = self.findChild(QWidget, f"add_fgd_component_{instance_id}")
            if button is not None:
                return button.objectName()
        for row in self._electricity_rows:
            detail_id = row.detail_id.text().strip()
            if detail_id and detail_id in field_id:
                return row.amount.objectName()
        for row in self._output_electricity_rows:
            line_id = _value(row.get("id")) or str(row.get("default_line_id", ""))
            if line_id and line_id in field_id:
                if _value(row.get("measured")) is not None and not _value(row.get("source")):
                    widget = row.get("source")
                    return widget.objectName() if isinstance(widget, QWidget) else None
                widget = row.get("factor")
                if isinstance(widget, QWidget):
                    return widget.objectName()
                widget = row.get("amount")
                return widget.objectName() if isinstance(widget, QWidget) else None
        for prefix, rows in self._heat_rows.items():
            for row in rows:
                line_id = _value(row.get("id")) or str(row.get("default_line_id", ""))
                if line_id and line_id in field_id:
                    if upper.endswith("EF3"):
                        mode = row.get("factor_mode")
                        try:
                            selected_mode = _enum(mode.currentData(), HeatFactorMode) if isinstance(mode, QComboBox) else None
                        except ValueError:
                            selected_mode = None
                        widget = row.get("measured") if selected_mode is HeatFactorMode.MEASURED else mode
                        if isinstance(widget, QWidget):
                            return widget.objectName()
                    for suffix, key in (("AMOUNT", "amount"), ("HM", "enthalpy"), ("PRESSURE", "pressure"), ("TEMPERATURE", "temperature")):
                        widget = row.get(key)
                        if upper.endswith(suffix) and isinstance(widget, QWidget):
                            return widget.objectName()
                    widget = row.get("amount")
                    return widget.objectName() if isinstance(widget, QWidget) else None
        # Static Domain field IDs resolve to the ordinary field widget through
        # its stable field-spec key, without exposing that key to the user.
        tail = upper.rsplit("-", 1)[-1].lower()
        candidates = tuple(self._fields.items())
        for key, widget in candidates:
            if not isinstance(widget, QWidget):
                continue
            spec_key = widget.property("fieldSpecKey")
            if isinstance(spec_key, str) and spec_key.rsplit(".", 1)[-1].lower() == tail:
                return widget.objectName()
        if source_id and source_id in self._source_cards:
            return self._source_cards[source_id].objectName()
        return None
