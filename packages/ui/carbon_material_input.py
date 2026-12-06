"""Adapt form values to canonical carbon accounting input."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit, QWidget

from packages.application.carbon_material_energy_inputs import (
    build_heat_input, exported_electricity_factor, purchased_electricity_source,
)
from packages.application.carbon_material_fgd_inputs import resolve_fgd_emission_factor, resolve_fgd_ratio_parameter
from packages.application.carbon_material_input_sources import (
    build_fuel_input,
    parameter_value_from_factor,
    resolve_fuel_parameter,
)
from packages.core import (
    DomainValidationError,
    ElectricityAcquisitionMode,
    ElectricityAttribute,
    ElectricityConsumptionDetail,
    ElectricityProofStatus,
    ElectricityProofType,
    PeriodType,
)
from packages.core.models import AccountingPeriod
from packages.standards.carbon_material import (
    STANDARD_ID,
    BakingInput,
    CalcinationInput,
    CarbonMaterialInput,
    CarbonateComponent,
    ActivityDataEvidence,
    CarbonReportingData,
    EmissionSourceState,
    EmissionSourceStatus,
    FGDInput,
    FuelInput,
    FuelPath,
    FumeIncinerationInput,
    GraphitizationInput,
    HeatFactorMode,
    HeatInput,
    InputValue,
    ElectricityOutputLine,
    MaterialBasis,
    MaterialComponentKind,
    MeasuredFactorEvidence,
    ParameterSourceKind,
    ParameterValue,
    SteamKind,
)
from packages.standards.carbon_material_external_co2 import ExternalCO2Input
from packages.standards.carbon_material_input_policy import InputOrigin, FUEL_QUANTITIES
from packages.standards.carbon_material_normalization import normalize_material_inputs
from packages.standards.carbon_material_process_inputs import (
    PROCESS_MATERIAL_ROLES as _PROCESS_MATERIAL_ROLES,
)

from .carbon_material_form_fields import (
    _PROCESS_DEFAULT_PARAMETERS,
    _value,
    _ui_value,
    _enum,
)
from .carbon_material_fuel import _FuelRow
from .field_specs import get_field_spec
from .name_selector import NameSelector, normalized_name


class _AccountingInput:
    def _external_input(self):
        if not self._external_state_recorded:
            return None
        return ExternalCO2Input(self.external_included.isChecked(), self.external_amount.text(),
            self.external_label.text() or None, **self._external_known_facts)

    def _period(self) -> AccountingPeriod:
        year = self.period_year.value()
        index = self.period_type.currentIndex()
        if index == 0:
            return AccountingPeriod(PeriodType.ANNUAL, date(year, 1, 1), date(year, 12, 31))
        if 1 <= index <= 12:
            month = index
            import calendar
            return AccountingPeriod(PeriodType.MONTHLY, date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1]))
        return AccountingPeriod(
            PeriodType.CUSTOM,
            self.period_start.date().toPython(),
            self.period_end.date().toPython(),
        )

    def _source_states(self) -> tuple[EmissionSourceState, ...]:
        statuses = {
            source_id: _enum(combo.currentData(), EmissionSourceStatus)
            for source_id, combo in self._source_statuses.items()
        }
        direction_sources = {
            ("electricity", "purchased_electricity"): "CAR-SRC-PURCHASED-ELECTRICITY-001",
            ("electricity", "exported_electricity"): "CAR-SRC-EXPORTED-ELECTRICITY-001",
            ("heat", "purchased_heat"): "CAR-SRC-PURCHASED-HEAT-001",
            ("heat", "exported_heat"): "CAR-SRC-EXPORTED-HEAT-001",
        }
        active_directions: set[tuple[str, str]] = set()
        for family, rows in self._energy_family_rows.items():
            for row in rows:
                if family == "electricity":
                    kind = str(row.kind.currentData())
                    attribute = row.attribute.currentData()
                    if kind == "purchased_electricity" and attribute == "SELF_CONSUMED_EXCLUDED":
                        continue
                    has_partial_input = (
                        bool(row.amount.text().strip())
                        or kind == "exported_electricity"
                        or attribute != ElectricityAttribute.ORDINARY
                        or row.factor_mode.currentData() == "MANUAL"
                        or bool(row.manual_factor.text().strip())
                        or bool(row.electricity_source.text().strip())
                    )
                else:
                    kind = str(row.kind.currentData())
                    try:
                        steam_kind = _enum(row.heat_kind.currentData(), SteamKind)
                    except (TypeError, ValueError):
                        steam_kind = SteamKind.SATURATED
                    try:
                        factor_mode = _enum(row.heat_factor_mode.currentData(), HeatFactorMode)
                    except (TypeError, ValueError):
                        factor_mode = HeatFactorMode.STANDARD_DEFAULT
                    has_partial_input = (
                        bool(row.amount.text().strip())
                        or kind == "exported_heat"
                        or bool(row.pressure.text().strip())
                        or bool(row.temperature.text().strip())
                        or bool(row.enthalpy.text().strip())
                        or row.enthalpy_mode.currentData() == "MANUAL"
                        or steam_kind is SteamKind.SUPERHEATED
                        or factor_mode is HeatFactorMode.MEASURED
                        or bool(row.measured_heat_factor.text().strip())
                        or bool(row.heat_source.text().strip())
                        or row.heat_boundary.currentData() != "UNCONFIRMED"
                        or row.heat_fuel_accounted.currentData() is not None
                    )
                if has_partial_input:
                    active_directions.add((family, kind))
        for direction, source_id in direction_sources.items():
            if statuses.get(source_id) is EmissionSourceStatus.INVOLVED and direction not in active_directions:
                statuses[source_id] = EmissionSourceStatus.NOT_INVOLVED
        return tuple(EmissionSourceState(source_id, status) for source_id, status in statuses.items())

    def _source_is_enabled(self, source_id: str) -> bool:
        combo = self._source_statuses[source_id]
        return _enum(combo.currentData(), EmissionSourceStatus) is EmissionSourceStatus.INVOLVED

    def _fuel(self) -> tuple[FuelInput, ...]:
        fuels: list[FuelInput] = []
        for row in self._fuel_rows:
            activity = row.activity.text().strip()
            if activity and normalized_name(row.fuel_type.currentText()) != normalized_name(row._committed_name):
                raise DomainValidationError("请按Enter或选择候选，确认燃料名称后再计算。")
            path = _enum(row.path.currentData(), FuelPath)
            direct = row.carbon_basis.currentData() == "DIRECT"
            defaults = self._fuel_default_factors(row)
            lhv_factor, carbon_factor, oxidation_factor = defaults if defaults is not None else (None, None, None)
            lhv_unit = FUEL_QUANTITIES[path.value].lhv_unit
            lhv_value_num = row.lower_heating_value.text().strip() or None
            carbon_edit = row.carbon_direct if direct else row.carbon
            carbon_value_num = carbon_edit.text().strip() or None
            oxidation_value_num = _ui_value("fuel_oxidation", row.oxidation)
            carbon_unit = FUEL_QUANTITIES[path.value].direct_carbon_unit if direct else "tC/GJ"
            fuel_id = row.internal_id.text().strip()
            reference = row.source_reference.text().strip()

            def fuel_parameter(suffix, unit, factor, value):
                return resolve_fuel_parameter(
                    fuel_id=fuel_id,
                    fuel_name=row._committed_name,
                    row_key=row.row_key,
                    reference=reference,
                    suffix=suffix,
                    unit=unit,
                    factor=factor,
                    value=value,
                    source_kind=self._fuel_source_mode(row, suffix),
                    default_reason=row._default_selection_reasons.get(suffix),
                )

            lhv_value = (
                fuel_parameter("lhv", lhv_unit, lhv_factor, lhv_value_num)
                if not direct and path is not FuelPath.HEAT else None
            )
            carbon_value = fuel_parameter(
                "direct_carbon" if direct else "carbon",
                carbon_unit,
                None if direct else carbon_factor,
                carbon_value_num,
            )
            oxidation_value = fuel_parameter(
                "oxidation",
                "ratio",
                oxidation_factor,
                Decimal(str(oxidation_value_num)) if oxidation_value_num is not None else None,
            )
            fuels.append(build_fuel_input(
                row_key=row.row_key,
                fuel_id=fuel_id,
                visible_name=row.fuel_type.currentText().strip(),
                legacy_name=row.custom_name.text().strip(),
                selected_option=self._fuel_option_for_row(row),
                path=path,
                activity=activity,
                carbon_content=carbon_value,
                oxidation_rate=oxidation_value,
                lower_heating_value=lhv_value,
            ))
        return tuple(fuels)

    def _process(self, prefix: str, kind, row: dict[str, object] | None = None):
        row = row or (self._process_rows[prefix][0] if self._process_rows[prefix] else None)
        if row is None:
            return None
        instance_id = str(row["instance_id"])
        if prefix == "fgd":
            reagent_name_widget = row.get("reagent_name")
            reagent_name = reagent_name_widget.text().strip() if isinstance(reagent_name_widget, QLineEdit) else ""
            group_amount_widget = row.get("group_amount")
            has_batch_input = bool(reagent_name or (isinstance(group_amount_widget, QLineEdit) and group_amount_widget.text())
                                   or any(self._fgd_component_active(component) for component in row.get("components", ())))
            if not has_batch_input:
                return None
            if not reagent_name and not row.get("legacy_missing_reagent_name"):
                raise DomainValidationError("请填写本组实际使用的脱硫剂名称。")
            group_amount = _ui_value("fgd.cal", group_amount_widget) if isinstance(group_amount_widget, QWidget) else None
            legacy_amounts = bool(row.get("legacy_component_amounts"))
            components: list[CarbonateComponent] = []
            for component in row.get("components", []):
                assert isinstance(component, dict)
                if not self._fgd_component_active(component):
                    continue
                amount = (
                    _ui_value("fgd.cal", component["cal"])
                    if legacy_amounts else group_amount
                )
                selector = component.get("carbonate_type")
                carbonate_text = selector.currentText().strip() if isinstance(selector, NameSelector) else ""
                if carbonate_text == "未选择碳酸盐种类":
                    carbonate_text = ""
                confirmed_name = str(component.get("confirmed_name", ""))
                if carbonate_text and normalized_name(carbonate_text) != normalized_name(confirmed_name):
                    raise DomainValidationError("请按Enter或选择候选，确认碳酸盐名称后再计算。")
                option = self._fgd_component_option(component)
                carbonate_type = option.label if option is not None else confirmed_name or None
                values = {
                    field: _ui_value(f"fgd.{field}", component[field])
                    for field in ("i", "ef1", "tr")
                }
                source_ref = _value(component["factor_source_reference"])
                ef_text = values["ef1"]
                factor_combo = component.get("ef1_source")
                factor_mode = factor_combo.currentData() if isinstance(factor_combo, QComboBox) else component.get("factor_mode")
                factor_value = resolve_fgd_emission_factor(
                    factor_mode=factor_mode,
                    ef_text=ef_text,
                    source_ref=source_ref,
                    catalog_carbonate=option is not None,
                    actual_factor=(
                        self._fgd_resolution(component, "ef1").factor
                        if factor_mode == "STANDARD_DEFAULT" else None
                    ),
                    saved_factor_id=component.get("catalog_factor_id"),
                )

                def fgd_ratio(field: str, parameter_id: str) -> ParameterValue | None:
                    mode_widget = component.get(f"{field}_source")
                    mode = mode_widget.currentData() if isinstance(mode_widget, QComboBox) else component.get(f"{field}_source_mode")
                    default_allowed = mode == "STANDARD_DEFAULT" and self._fgd_ratio_default_allowed(component, field)
                    return resolve_fgd_ratio_parameter(
                        field=field,
                        parameter_id=parameter_id,
                        raw=values[field],
                        mode=mode,
                        source_ref=source_ref,
                        default_allowed=default_allowed,
                        factor=self._fgd_resolution(component, field).factor if default_allowed else None,
                        policy=self.calculator.policy,
                    )

                components.append(CarbonateComponent(
                    amount,
                    fgd_ratio("i", "CAR-PAR-P04B-I"),
                    factor_value,
                    fgd_ratio("tr", "CAR-PAR-P04B-TR"),
                    carbonate_type,
                    origin=InputOrigin.CATALOG if option else InputOrigin.CUSTOM,
                    component_id=str(component["component_id"]),
                ))
            return kind(
                components=tuple(components),
                instance_id=instance_id,
                reagent_name=reagent_name or None,
                facility_id=row.get("facility_id"), facility_name=row["facility_selector"].currentText() or None, batch_id=row.get("batch_id"),
                execution_version=row.get("execution_version", "FGD_V1"),
            )

        field_names = {
            "calcination": ("gc", "wfc", "cc", "ucc", "du", "wfc_c", "wvar", "wvar_c"),
            "baking": ("bpm", "bpmfc", "bg", "bgfc", "bwt", "bp", "bpfc", "bpmvar", "bgvar"),
            "graphitization": ("gpm", "gpmfc", "gta", "gtafc", "gwt", "gp", "gpfc", "gpmvar"),
            "fume": ("q", "qvar", "hm", "fch", "fox", "duration"),
            "fgd": ("cal", "i", "ef1", "tr"),
        }[prefix]
        widgets = row.get("fields", {})
        assert isinstance(widgets, dict)
        values = {field: _ui_value(f"{prefix}.{field}", widgets[field]) for field in field_names}

        if prefix == "fume" and values["fch"] is not None:
            # P04A has no adopted default binding or source selector. A number
            # entered here is not evidence of a C.1 fuel reference identity.
            values["fch"] = ParameterValue(
                parameter_id="CAR-PAR-P04A-FCH", value=values["fch"], unit="tC/GJ",
                source_kind=ParameterSourceKind.USER_DEFINED,
                source_id=None, source_version=None,
                source_location="烟气监测段单位热值含碳量填写值。",
                selection_reason="采用用户填写的烟气参数；未核验来源，不标为标准缺省或实测。",
            )

        if prefix in _PROCESS_DEFAULT_PARAMETERS:
            default_parameter_id = _PROCESS_DEFAULT_PARAMETERS[prefix][0]
            factor = self._canonical_default_factor(default_parameter_id)
            parameter_name = {"calcination": "k1", "baking": "k2", "graphitization": "k3"}[prefix]
            values[parameter_name] = (
                parameter_value_from_factor(factor, "采用当前期间及工序适用的国家因子库挥发分折算系数。")
                if factor is not None else None
            )
        controls_key = row.get("controls_key", prefix)
        controls = self._material_controls.get(str(controls_key))
        material_lines = self._material_inputs(row) if prefix in _PROCESS_MATERIAL_ROLES else ()
        has_material_input = any(
            any(value is not None and str(value).strip() for value in (
                line.name, line.mass_t, line.fixed_carbon_percent, line.volatile_matter_percent,
            ))
            for line in material_lines
        )
        if has_material_input:
            normalized = normalize_material_inputs(prefix, material_lines, policy=self.calculator.policy)
            for name, value in normalized.values:
                if name not in values:
                    continue
                unit = get_field_spec(f"{prefix}.{name}").domain_unit
                if unit:
                    values[name] = InputValue(value, unit)
        if controls is None:
            return kind(
                **values,
                instance_id=instance_id,
                **({"instance_name":row["instance_name"].text().strip() or None} if isinstance(row.get("instance_name"),QLineEdit) else {}),
                **({"material_rows": material_lines} if has_material_input else {}),
            )
        mass_basis = self._material_basis_value(controls, "mass_basis", MaterialBasis.RECEIVED)
        composition_basis = self._material_basis_value(controls, "composition_basis", MaterialBasis.RECEIVED)
        normalized_basis = self._material_basis_value(controls, "normalized_basis", MaterialBasis.RECEIVED)
        fixed_kind = self._material_component_value(
            controls,
            "fixed_carbon_component_kind",
            MaterialComponentKind.FIXED_CARBON,
        )
        volatile_kind = self._material_component_value(
            controls,
            "volatile_matter_component_kind",
            MaterialComponentKind.VOLATILE_MATTER,
        )
        flags = row.get("flags", {})
        assert isinstance(flags, dict)
        optional_flags: dict[str, bool] = {}
        if prefix in {"calcination", "baking"}:
            flag = flags.get("carbon_output_included_in_input")
            optional_flags["carbon_output_included_in_input"] = flag.isChecked() if isinstance(flag, QCheckBox) else False
        elif prefix == "graphitization":
            flag = flags.get("furnace_loss_included")
            optional_flags["furnace_loss_included"] = flag.isChecked() if isinstance(flag, QCheckBox) else False
        return kind(
            **values,
            instance_id=instance_id,
            instance_name=row["instance_name"].text().strip() or None,
            material_rows=material_lines if has_material_input else None,
            mass_basis=_enum(mass_basis, MaterialBasis),
            composition_basis=_enum(composition_basis, MaterialBasis),
            normalized_basis=_enum(normalized_basis, MaterialBasis),
            fixed_carbon_component_kind=_enum(fixed_kind, MaterialComponentKind),
            volatile_matter_component_kind=_enum(volatile_kind, MaterialComponentKind),
            moisture_evidence=controls["moisture_evidence"].isChecked(),
            conversion_evidence=controls["conversion_evidence"].isChecked(),
            **optional_flags,
        )

    def _process_instances(self, prefix: str, kind) -> tuple[object, ...]:
        return tuple(
            item
            for row in self._process_rows[prefix]
            if (item := self._process(prefix, kind, row)) is not None
        )

    def _electricity(self, enterprise_id: str, period: AccountingPeriod, *, render: bool = True) -> tuple[ElectricityConsumptionDetail, ...]:
        details: list[ElectricityConsumptionDetail] = []
        for row in self._energy_family_rows.get("electricity", ()):
            kind = row.kind.currentData()
            if kind != "purchased_electricity":
                continue
            if row.legacy_acquisition_mode is None and row.attribute.currentData() == "SELF_CONSUMED_EXCLUDED":
                continue
            amount = _value(row.amount)
            if amount is None:
                continue
            acquisition = row.legacy_acquisition_mode or ElectricityAcquisitionMode.PURCHASED
            attribute = row.legacy_attribute or _enum(row.attribute.currentData(), ElectricityAttribute)
            region, selected_factor_id, selection_reason, factor_override = purchased_electricity_source(
                self.catalog_service.repository,
                acquisition=acquisition,
                attribute=attribute,
                region=row.region.currentData(),
                geographic_level=str(row.geographic_level.currentData() or "全国"),
                manual=row.factor_mode.currentData() == "MANUAL",
                manual_factor=row.manual_factor.text().strip(),
                reference=_value(row.electricity_source),
                option=row.factor_selector.currentData(),
            )
            details.append(ElectricityConsumptionDetail(
                detail_id=row.line_id.text().strip(),
                enterprise_id=enterprise_id,
                standard_id=STANDARD_ID,
                accounting_period=period,
                electricity_amount=amount,
                electricity_unit="MWh",
                acquisition_mode=acquisition,
                attribute=attribute,
                proof_type=row.legacy_proof_type or ElectricityProofType.NONE,
                proof_status=row.legacy_proof_status or ElectricityProofStatus.NOT_PROVIDED,
                region=region,
                selected_factor_id=selected_factor_id,
                factor_selection_reason=selection_reason,
                factor_override=factor_override,
            ))
        result = tuple(details)
        if render:
            self._render_electricity_parameter_states(result)
        return result

    def _heat(self, prefix: str) -> tuple[HeatInput, ...]:
        expected_kind = "purchased_heat" if prefix == "heat" else "exported_heat"
        result: list[HeatInput] = []
        for row in self._energy_family_rows.get("heat", ()):
            if row.kind.currentData() != expected_kind:
                continue
            heat_input = build_heat_input(
                line_id=row.line_id.text().strip(),
                purchased=prefix == "heat",
                amount=_value(row.amount),
                enthalpy=_value(row.enthalpy),
                pressure=_value(row.pressure),
                temperature=_value(row.temperature),
                measured_factor=_value(row.measured_heat_factor),
                factor_mode=row.heat_factor_mode.currentData(),
                source_note=_value(row.heat_source),
                steam_kind=row.heat_kind.currentData(),
                manual_enthalpy=row.enthalpy_mode.currentData() == "MANUAL",
                source_boundary=str(row.heat_boundary.currentData()),
                fuel_emissions_accounted=row.heat_fuel_accounted.currentData(),
            )
            if heat_input is not None:
                result.append(heat_input)
        return tuple(result)

    def _exported_electricity(self) -> tuple[ElectricityOutputLine, ...]:
        result: list[ElectricityOutputLine] = []
        for row in self._energy_family_rows.get("electricity", ()):
            if row.kind.currentData() != "exported_electricity":
                continue
            amount = _value(row.amount)
            if amount is None:
                continue
            region = row.region.currentData()
            factor_value = exported_electricity_factor(
                self.catalog_service.repository,
                region=region,
                geographic_level=str(row.geographic_level.currentData() or "全国"),
                manual=row.factor_mode.currentData() == "MANUAL",
                manual_factor=row.manual_factor.text().strip(),
                source_reference=row.electricity_source.text().strip(),
                option=row.factor_selector.currentData(),
                legacy_measured_factor=row.legacy_measured_factor,
            )
            result.append(ElectricityOutputLine(
                line_id=row.line_id.text().strip(), amount=amount, factor=factor_value,
                region=region,
            ))
        return tuple(result)

    def _input(self, *, increment: bool = True, render_electricity: bool = True) -> CarbonMaterialInput:
        if increment:
            self._calculation_index += 1
        period = self._period()
        enterprise_name = self.enterprise_name.currentText().strip()
        enterprise_id = "enterprise.current"
        return CarbonMaterialInput(
            input_id=f"input.{self._calculation_index}" if increment else "fingerprint",
            enterprise_id=enterprise_id,
            enterprise_name=enterprise_name or None,
            period=period,
            boundary_confirmed=self.boundary_confirmed.isChecked(),
            boundary_component_ids=("main-production-system",),
            other_activity_present=self.other_activity_present.isChecked(),
            transport_present=self.transport_present.isChecked(),
            external_co2=self._external_input(),
            source_states=self._source_states(),
            fuel_inputs=self._fuel() if self._source_is_enabled("CAR-SRC-FUEL-001") else (),
            calcinations=self._process_instances("calcination", CalcinationInput) if self._source_is_enabled("CAR-SRC-CALCINATION-001") else (),
            bakings=self._process_instances("baking", BakingInput) if self._source_is_enabled("CAR-SRC-BAKING-001") else (),
            graphitizations=self._process_instances("graphitization", GraphitizationInput) if self._source_is_enabled("CAR-SRC-GRAPHITIZATION-001") else (),
            fume_incinerations=self._process_instances("fume", FumeIncinerationInput) if self._source_is_enabled("CAR-SRC-FUME-INCINERATION-001") and getattr(self, "_fume_execution_version", "FUME_V2") == "FUME_V1" else (),
            fume_segments=self._fume_segment_inputs() if self._source_is_enabled("CAR-SRC-FUME-INCINERATION-001") and getattr(self, "_fume_execution_version", "FUME_V2") == "FUME_V2" else (),
            fume_execution_version=getattr(self, "_fume_execution_version", "FUME_V2"),
            fgd_units=self._process_instances("fgd", FGDInput) if self._source_is_enabled("CAR-SRC-FGD-001") else (),
            electricity_details=self._electricity(enterprise_id, period, render=render_electricity) if self._source_is_enabled("CAR-SRC-PURCHASED-ELECTRICITY-001") else (),
            exported_electricity=self._exported_electricity() if self._source_is_enabled("CAR-SRC-EXPORTED-ELECTRICITY-001") else (),
            purchased_heat=self._heat("heat") if self._source_is_enabled("CAR-SRC-PURCHASED-HEAT-001") else (),
            exported_heat=self._heat("exported_heat") if self._source_is_enabled("CAR-SRC-EXPORTED-HEAT-001") else (),
            reporting_data=self._reporting_data(),
            material_execution_version=getattr(self, "_material_execution_version", "MATERIAL_V2"),
        )

    def _reporting_data(self) -> CarbonReportingData:
        report_values = {
            key: _value(edit)
            for key, edit in self.reporting_fields.items()
        }
        activity_values = {key: _value(edit) for key, edit in self.activity_evidence_fields.items()}
        factor_values = {key: _value(edit) for key, edit in self.factor_evidence_fields.items()}
        activity_has_evidence = any(value for key, value in activity_values.items() if key != "applies_to")
        factor_has_evidence = any(value for key, value in factor_values.items() if key != "applies_to")
        activity: tuple[ActivityDataEvidence, ...] = ()
        if activity_has_evidence:
            activity = (ActivityDataEvidence(
                evidence_id="evidence.activity.shared",
                applies_to=activity_values.get("applies_to") or "本记录所选排放源活动数据",
                source_ids=tuple(source_id for source_id, check in self.activity_evidence_sources.items() if check.isChecked()),
                source_reference=activity_values.get("source_reference"),
                monitoring_location=activity_values.get("monitoring_location"),
                monitoring_method=activity_values.get("monitoring_method"),
                instrument=activity_values.get("instrument"),
                accuracy=activity_values.get("accuracy"),
                recording_frequency=activity_values.get("recording_frequency"),
                acquisition_time=activity_values.get("acquisition_time"),
                note=activity_values.get("note"),
            ),)
        measured_items: list[MeasuredFactorEvidence] = []
        for row in self._fuel_rows:
            reference = row.source_reference.text().strip()
            if self._fuel_source_mode(row, "oxidation") != "MEASURED" or not reference:
                continue
            fuel_name = row.fuel_type.currentText().strip() or row.internal_id.text().strip()
            evidence_id = f"evidence.factor.{row.internal_id.text().strip()}.oxidation"
            measured_items.append(MeasuredFactorEvidence(
                evidence_id=evidence_id,
                applies_to=f"燃料“{fuel_name}”的碳氧化率",
                source_reference=reference,
                reason="该燃料碳氧化率的企业检测依据。",
            ))
        if factor_has_evidence:
            measured_items.append(MeasuredFactorEvidence(
                evidence_id="evidence.factor.shared",
                applies_to=factor_values.get("applies_to") or "本记录所选排放源的实测/用户指定因子",
                source_ids=tuple(source_id for source_id, check in self.factor_evidence_sources.items() if check.isChecked()),
                source_reference=factor_values.get("source_reference"),
                sampling_method=factor_values.get("sampling_method"),
                sampling_frequency=factor_values.get("sampling_frequency"),
                testing_method=factor_values.get("testing_method"),
                testing_frequency=factor_values.get("testing_frequency"),
                referenced_standard=factor_values.get("referenced_standard"),
                reason=factor_values.get("reason"),
            ))
        measured = tuple(measured_items)
        return CarbonReportingData(
            **report_values,
            activity_evidence=activity,
            measured_factor_evidence=measured,
        )
