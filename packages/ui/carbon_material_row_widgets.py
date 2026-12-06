"""Row widgets for electricity, heat and enterprise selection."""

from __future__ import annotations

from collections.abc import Callable
from uuid import uuid4

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from packages.core import (
    ElectricityAcquisitionMode,
    ElectricityAttribute,
    ElectricityProofStatus,
    ElectricityProofType,
)
from packages.standards.carbon_material import HeatFactorMode, SteamKind
from packages.standards.carbon_material_input_policy import STEAM_KIND_LABELS, SUPPORTED_STEAM_KINDS

from .business_page_style import InfoTip
from .compact_choices import SegmentedChoiceControl
from .field_specs import get_field_spec
from .input_fields import labeled_field
from .repeated_entries import frame_entry
from .responsive_fields import AdaptiveFieldLayout
from .typed_inputs import create_typed_input


class _ElectricityRow(QWidget):
    def __init__(
        self,
        index: int,
        remove: Callable[[QWidget], None],
        parent: QWidget | None = None,
        *,
        row_key: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.row_key = row_key or uuid4().hex
        self.setObjectName(f"electricityRow{index}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        self.detail_id = create_typed_input(
            self,
            get_field_spec("electricity.detail_id"),
            f"electricityDetailId{index}",
            f"detail-{index}",
        )
        self.detail_id.setText(f"electricity-detail-{index}")
        self.detail_id.hide()
        self.amount = create_typed_input(
            self,
            get_field_spec("electricity.amount"),
            f"electricityAmount{index}",
            "MWh",
        )
        self.acquisition = create_typed_input(
            self,
            get_field_spec("electricity.acquisition"),
            f"electricityAcquisition{index}",
        )
        self.acquisition.addItem("外购", ElectricityAcquisitionMode.PURCHASED)
        self.acquisition.addItem("自发自用", ElectricityAcquisitionMode.SELF_CONSUMED)
        self.attribute = create_typed_input(
            self,
            get_field_spec("electricity.attribute"),
            f"electricityAttribute{index}",
        )
        self.attribute.addItem("常规电力（电网电力）", ElectricityAttribute.ORDINARY)
        self.attribute.addItem("非化石能源电力", ElectricityAttribute.NONFOSSIL)
        self.attribute.addItem("化石能源电力", ElectricityAttribute.FOSSIL)
        self.proof_type = create_typed_input(
            self,
            get_field_spec("electricity.proof_type"),
            f"electricityProofType{index}",
        )
        for value, label in (
            (ElectricityProofType.NONE, "无证明"),
            (ElectricityProofType.CONTRACT_AND_SETTLEMENT, "合同及结算凭证"),
            (ElectricityProofType.GEC, "GEC"),
            (ElectricityProofType.MONTHLY_ORIGINAL_RECORD, "月度原始记录"),
        ):
            self.proof_type.addItem(label, value)
        self.proof_status = create_typed_input(
            self,
            get_field_spec("electricity.proof_status"),
            f"electricityProofStatus{index}",
        )
        self.proof_status.addItem("未提供", ElectricityProofStatus.NOT_PROVIDED)
        self.proof_status.addItem("有效", ElectricityProofStatus.VALID)
        self.proof_status.addItem("无效", ElectricityProofStatus.INVALID)
        remove_button = QPushButton("删除", self)
        remove_button.setObjectName(f"removeElectricityButton{index}")
        remove_button.clicked.connect(lambda: remove(self))
        form.addRow("用电量（MWh）", self.amount)
        form.addRow("取得方式", self.acquisition)
        form.addRow("电力属性", self.attribute)
        form.addRow("证明类型", self.proof_type)
        form.addRow("证明状态", self.proof_status)
        layout.addLayout(form)
        layout.addWidget(remove_button, 0, Qt.AlignmentFlag.AlignRight)

class _UnifiedEnergyRow(QWidget):
    """One visual list row for purchased/exported electricity and heat."""

    ELECTRICITY_KINDS = (("购入", "purchased_electricity"), ("输出", "exported_electricity"))
    HEAT_KINDS = (("购入", "purchased_heat"), ("输出", "exported_heat"))
    GEOGRAPHIC_LEVELS = (("全国", "全国"), ("区域", "区域"), ("省级", "省级"))

    def __init__(self, index: int, family: str, remove: Callable[[QWidget], None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.row_key = uuid4().hex
        self.family = family
        self.kinds = self.HEAT_KINDS if family == "heat" else self.ELECTRICITY_KINDS
        self.setObjectName(f"unifiedEnergyRow{index}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 4, 0, 4)
        outer.setSpacing(8)

        self.kind = QComboBox(self)
        self.kind.setObjectName(f"energyDirection{index}")
        for label, value in self.kinds:
            self.kind.addItem(label, value)
        self.direction_choices = SegmentedChoiceControl(
            self.kind, values={value for _, value in self.kinds}
        )
        self.direction_field = labeled_field("流向", self.direction_choices)
        self.line_id = QLineEdit(f"energy-{self.row_key}", self)
        self.line_id.setObjectName(f"energyLineId{index}")
        self.line_id.hide()
        self.amount = create_typed_input(self, get_field_spec("electricity.amount"), f"energyAmount{index}")
        self.amount.setPlaceholderText("填写电量或热力量")
        amount_title, amount_unit = ("电量", "MWh") if family == "electricity" else ("热力量", "t")
        self.amount_field = labeled_field(amount_title, self.amount, amount_unit)
        self.unit_label = self.amount_field.findChild(QLabel, "fieldUnitHint")
        amount_heading = self.unit_label.parentWidget().layout()
        amount_heading.setStretch(0, 0)
        amount_heading.addStretch(1)
        self.factor_library_button = QPushButton("查看本行参数", self)
        self.factor_library_button.setObjectName(f"energyFactorLibrary{index}")
        self.remove_button = QPushButton("删除", self)
        self.remove_button.setObjectName(f"removeEnergyRow{index}")
        self.remove_button.clicked.connect(lambda _checked=False: remove(self))
        main = QGridLayout()
        main.setContentsMargins(0, 0, 0, 0)
        main.setHorizontalSpacing(12)
        main.addWidget(self.direction_field, 0, 0)
        main.addWidget(self.amount_field, 0, 1)
        main.addWidget(self.factor_library_button, 0, 2, Qt.AlignmentFlag.AlignBottom)
        main.addWidget(self.remove_button, 0, 3, Qt.AlignmentFlag.AlignBottom)
        main.setColumnStretch(0, 2)
        main.setColumnStretch(1, 3)
        outer.addLayout(main)

        self.electricity_details = QWidget(self)
        electricity = AdaptiveFieldLayout(self.electricity_details)
        electricity.setContentsMargins(0, 0, 0, 0)
        electricity.setHorizontalSpacing(10)
        electricity.setVerticalSpacing(8)
        self.attribute = QComboBox(self.electricity_details)
        self.attribute.setObjectName(f"energyElectricityAttribute{index}")
        self.attribute.addItem("电网电力", ElectricityAttribute.ORDINARY)
        self.attribute.addItem("非化石电力", ElectricityAttribute.NONFOSSIL)
        self.attribute.addItem("自发自用", "SELF_CONSUMED_EXCLUDED")
        self.attribute.setItemData(2, "自发自用电力不计入购入/输出核算。", Qt.ItemDataRole.ToolTipRole)
        self.attribute_choices = SegmentedChoiceControl(
            self.attribute,
            values={ElectricityAttribute.ORDINARY, ElectricityAttribute.NONFOSSIL, "SELF_CONSUMED_EXCLUDED"},
        )
        self.attribute_field = labeled_field("电力属性", self.attribute_choices)
        self.legacy_attribute_notice = QLabel("历史电力属性已保留", self.electricity_details)
        self.legacy_attribute_notice.setObjectName(f"energyLegacyElectricityAttribute{index}")
        self.legacy_attribute_notice.hide()
        self.legacy_attribute: ElectricityAttribute | None = None
        self.legacy_acquisition_mode: ElectricityAcquisitionMode | None = None
        self.legacy_proof_type: ElectricityProofType | None = None
        self.legacy_proof_status: ElectricityProofStatus | None = None
        self.legacy_measured_factor = False
        self.attribute_group = QWidget(self.electricity_details)
        attribute_group_layout = QVBoxLayout(self.attribute_group)
        attribute_group_layout.setContentsMargins(0, 0, 0, 0)
        attribute_group_layout.setSpacing(4)
        attribute_group_layout.addWidget(self.attribute_field)
        attribute_group_layout.addWidget(self.legacy_attribute_notice)

        self.geographic_level = QComboBox(self.electricity_details)
        self.geographic_level.setObjectName(f"energyElectricityGeographicLevel{index}")
        for label, value in self.GEOGRAPHIC_LEVELS:
            self.geographic_level.addItem(label, value)
        self.geographic_level_choices = SegmentedChoiceControl(
            self.geographic_level, values={value for _, value in self.GEOGRAPHIC_LEVELS}
        )
        self.geographic_level_field = labeled_field("地区级别", self.geographic_level_choices)
        self.region = QComboBox(self.electricity_details)
        self.region.setObjectName(f"energyElectricityRegion{index}")
        self.region_field = labeled_field("地区", self.region)
        self.factor_mode = QComboBox(self.electricity_details)
        self.factor_mode.setObjectName(f"energyElectricityFactorMode{index}")
        self.factor_mode.addItem("选目录候选", "LIBRARY")
        self.factor_mode.addItem("其他来源", "MANUAL")
        self.factor_mode_choices = SegmentedChoiceControl(self.factor_mode, values={"LIBRARY", "MANUAL"})
        self.factor_mode_field = labeled_field("因子获取方式", self.factor_mode_choices)
        self.factor_selector = QComboBox(self.electricity_details)
        self.factor_selector.setObjectName(f"energyElectricityFactor{index}")
        # The full value and provenance remain in wrapping labels below.
        # Long catalog titles must not set the whole editor's minimum width.
        self.factor_selector.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.factor_selector.setMinimumContentsLength(14)
        self.factor_selector.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.factor_selector_field = labeled_field("排放因子", self.factor_selector)
        self.factor_value = QLabel(self.electricity_details)
        self.factor_value.setWordWrap(True)
        self.factor_value.setTextFormat(Qt.TextFormat.PlainText)
        self.factor_value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        factor_summary = QHBoxLayout()
        factor_summary.addWidget(self.factor_value, 1)
        factor_summary.addWidget(InfoTip("排放因子采用说明",
            "当前所选候选值；正式采用值以成功核算生成的记录为准。", self.factor_selector_field))
        self.factor_selector_field.layout().addLayout(factor_summary)
        self.factor_explanation = QLabel(self.electricity_details)
        self.factor_explanation.setWordWrap(True)
        self.factor_selector_field.layout().addWidget(self.factor_explanation)
        self.region_group = QWidget(self.electricity_details)
        region_layout = QVBoxLayout(self.region_group)
        region_layout.setContentsMargins(0, 0, 0, 0)
        region_layout.setSpacing(6)
        region_layout.addWidget(self.geographic_level_field)
        region_layout.addWidget(self.region_field)
        self.manual_factor = QLineEdit(self.electricity_details)
        self.manual_factor.setObjectName(f"energyElectricityManualFactor{index}")
        self.manual_factor.setPlaceholderText("输入电力排放因子")
        self.manual_factor_field = labeled_field("企业填写因子", self.manual_factor, "tCO₂/MWh")
        self.electricity_source = QLineEdit(self.electricity_details)
        self.electricity_source.setObjectName(f"energyElectricitySource{index}")
        self.electricity_source.setPlaceholderText("填写来源文件或资料编号（可选）")
        self.electricity_source_field = labeled_field("因子来源说明", self.electricity_source)
        electricity.set_cells([self.attribute_group, self.factor_mode_field,
            self.region_group, self.factor_selector_field,
            self.manual_factor_field, self.electricity_source_field])
        outer.addWidget(self.electricity_details)

        self.heat_details = QWidget(self)
        heat = AdaptiveFieldLayout(self.heat_details)
        heat.setContentsMargins(0, 0, 0, 0)
        heat.setHorizontalSpacing(10)
        heat.setVerticalSpacing(8)
        self.heat_boundary = QComboBox(self.heat_details)
        self.heat_boundary.setObjectName(f"energyHeatBoundary{index}")
        self.heat_boundary.addItem("待核实", "UNCONFIRMED")
        self.heat_boundary.addItem("本企业核算边界外", "OUTSIDE_ENTERPRISE")
        self.heat_boundary.addItem("本企业核算边界内", "INSIDE_ENTERPRISE")
        self.heat_boundary_field = labeled_field("热源所在边界", self.heat_boundary)
        self.heat_fuel_accounted = QComboBox(self.heat_details)
        self.heat_fuel_accounted.setObjectName(f"energyHeatFuelAccounted{index}")
        self.heat_fuel_accounted.addItem("待核实", None)
        self.heat_fuel_accounted.addItem("已计入本企业燃料排放", True)
        self.heat_fuel_accounted.addItem("未计入本企业燃料排放", False)
        self.heat_fuel_accounted_field = labeled_field("供热燃料排放", self.heat_fuel_accounted)
        # Owner-approved convenience for a newly created purchased-heat row.
        # Restore applies saved or explicit unknown values afterwards, unchanged.
        if family == "heat":
            self.heat_boundary.setCurrentIndex(self.heat_boundary.findData("OUTSIDE_ENTERPRISE"))
            self.heat_fuel_accounted.setCurrentIndex(self.heat_fuel_accounted.findData(False))
        self.heat_boundary_summary = QLabel(self.heat_details)
        self.heat_boundary_summary.setWordWrap(True)
        self.heat_special_toggle = QPushButton("特殊热源情况", self.heat_details)
        self.heat_special_toggle.setCheckable(True)
        self.heat_boundary_group = QWidget(self.heat_details)
        boundary_layout = QVBoxLayout(self.heat_boundary_group)
        boundary_layout.setContentsMargins(0, 0, 0, 0)
        boundary_layout.addWidget(self.heat_boundary_field)
        boundary_layout.addWidget(self.heat_fuel_accounted_field)
        self.heat_boundary_group._disclosure_button = self.heat_special_toggle
        self._heat_boundary_presentation_signature = None
        self.heat_kind = QComboBox(self.heat_details)
        self.heat_kind.setObjectName(f"energyHeatKind{index}")
        for label, kind in STEAM_KIND_LABELS.items():
            self.heat_kind.addItem(label, SteamKind(kind))
        self.heat_kind.addItem("热水（暂不支持）", "HOT_WATER")
        self.heat_kind.addItem("其他（暂不支持）", "OTHER")
        for disabled_index in range(self.heat_kind.count()):
            value = self.heat_kind.itemData(disabled_index)
            if getattr(value, "value", value) in SUPPORTED_STEAM_KINDS:
                continue
            item = self.heat_kind.model().item(disabled_index)
            if item is not None:
                item.setEnabled(False)
            self.heat_kind.view().setRowHidden(disabled_index, True)
        self.heat_kind_choices = SegmentedChoiceControl(
            self.heat_kind, values={SteamKind.SATURATED, SteamKind.SUPERHEATED}
        )
        self.heat_kind_field = labeled_field("蒸汽状态", self.heat_kind_choices)
        self.pressure = create_typed_input(self.heat_details, get_field_spec("heat_pressure"), f"energyHeatPressure{index}", "绝压 MPa")
        self.pressure_field = labeled_field("蒸汽压力（MPa，绝压）", self.pressure)
        self.temperature = create_typed_input(self.heat_details, get_field_spec("heat_temperature"), f"energyHeatTemperature{index}", "℃（过热蒸汽）")
        self.temperature_field = labeled_field("蒸汽温度", self.temperature, "℃（过热蒸汽）")
        self.enthalpy_mode = QComboBox(self.heat_details)
        self.enthalpy_mode.setObjectName(f"energyHeatEnthalpyMode{index}")
        self.enthalpy_mode.addItem("按蒸汽状态自动获取", "AUTO")
        self.enthalpy_mode.addItem("填写已知焓值", "MANUAL")
        self.enthalpy_mode_choices = SegmentedChoiceControl(self.enthalpy_mode, values={"AUTO", "MANUAL"})
        self.enthalpy_mode.setToolTip("自动获取采用既有 IF97 物性计算；已知焓值沿用独立输入路径。")
        self.enthalpy_mode_field = labeled_field("焓值获取方式", self.enthalpy_mode_choices)
        self.enthalpy = create_typed_input(self.heat_details, get_field_spec("heat_enthalpy"), f"energyHeatEnthalpy{index}", "kJ/kg")
        self.enthalpy_field = labeled_field("已知焓值", self.enthalpy, "kJ/kg")
        self.heat_factor_mode = QComboBox(self.heat_details)
        self.heat_factor_mode.setObjectName(f"energyHeatFactorMode{index}")
        self.heat_factor_mode.addItem("国家因子库缺省值", HeatFactorMode.STANDARD_DEFAULT)
        self.heat_factor_mode.addItem("实测值", HeatFactorMode.MEASURED)
        self.heat_factor_mode_choices = SegmentedChoiceControl(
            self.heat_factor_mode, values={HeatFactorMode.STANDARD_DEFAULT, HeatFactorMode.MEASURED}
        )
        self.heat_factor_mode_field = labeled_field("热力排放因子来源", self.heat_factor_mode_choices)
        self.measured_heat_factor = QLineEdit(self.heat_details)
        self.measured_heat_factor.setObjectName(f"energyHeatMeasuredFactor{index}")
        self.measured_heat_factor.setPlaceholderText("输入实测排放因子")
        self.measured_heat_factor_field = labeled_field("实测热力排放因子", self.measured_heat_factor, "tCO₂/GJ")
        self.heat_source = QLineEdit(self.heat_details)
        self.heat_source.setObjectName(f"energyHeatSource{index}")
        self.heat_source.setPlaceholderText("填写来源文件或资料编号（可选）")
        self.heat_source_field = labeled_field("实测因子来源说明", self.heat_source)
        heat.set_cells([self.heat_boundary_summary, self.heat_special_toggle, self.heat_boundary_group,
            self.heat_kind_field, self.enthalpy_mode_field, self.pressure_field,
            self.temperature_field, self.enthalpy_field, self.heat_factor_mode_field,
            self.measured_heat_factor_field, self.heat_source_field])
        outer.addWidget(self.heat_details)

        self.status = QLabel("参数状态：等待录入", self)
        self.status.setObjectName(f"energyParameterState{index}")
        self.status.setWordWrap(True)
        outer.addWidget(self.status)
        self.region.addItem("全国", None)
        self.electricity_source_field.hide()
        self.manual_factor_field.hide()
        self.temperature_field.hide()
        self.enthalpy_field.hide()
        self.measured_heat_factor_field.hide()
        self.heat_source_field.hide()
        for control in self.findChildren(SegmentedChoiceControl):
            control.set_radio_style()
        self.title_label = QLabel("电力来源" if family == "electricity" else "热力来源", self)
        self.remove_button.setText("删除此来源")
        frame_entry(self, self.title_label, self.remove_button)


class _SearchableEnterpriseCombo(QComboBox):
    """Editable recent-name selector with the legacy line-edit convenience API."""

    def text(self) -> str:
        return self.currentText()

    def setText(self, value: str) -> None:
        self.setEditText(value)

    def clear(self) -> None:
        self.setEditText("")
