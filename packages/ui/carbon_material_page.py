"""G06 Qt page for hand-entered GB/T 32151.34 calculations.

The page keeps calculation rules in the Domain layer while presenting
business-language summaries and optional professional details.
"""

from __future__ import annotations

from packages.ui.dialogs import MessageBox as QMessageBox, InputDialog as QInputDialog

from packages.standards.carbon_material_external_co2 import ExternalCO2Input
from packages.application.reporting.software_supplement import software_supplement_summary

from packages.standards.carbon_material_fume_segments import FumeMonitoringSegment, parse_fume_timestamp
from packages.standards.carbon_material_business_policy import resolve_fgd_field

from packages.standards.carbon_material_business_policy import fuel_source_context
from packages.standards.carbon_material_input_policy import InputOrigin, parameter_source_policy, STEAM_KIND_LABELS, SUPPORTED_STEAM_KINDS, FUEL_QUANTITIES, match_fuel_option

from collections.abc import Callable, Mapping
from datetime import date, datetime, timezone
from dataclasses import fields as dataclass_fields, is_dataclass, replace
from decimal import Decimal, InvalidOperation, localcontext
from enum import Enum
import hashlib
import json
import logging
import re
from weakref import ref
from uuid import uuid4
from shiboken6 import isValid

from PySide6.QtCore import QDate, QEvent, QSignalBlocker, QTimer, Qt, Signal
from PySide6.QtCore import QLocale

_ACCOUNTING_WHEEL_EVENT = QEvent.Type.Wheel
from PySide6.QtGui import QDoubleValidator
from PySide6.QtWidgets import (
    QCheckBox,
    QApplication,
    QAbstractSpinBox,
    QComboBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,

    QTreeWidget,
    QTreeWidgetItem,
    QPushButton,
    QSpinBox,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
    QFrame,
    QScrollArea,
    QDateEdit,
)

from packages.application.carbon_accounting import (
    CarbonAccountingUseCase,
    CarbonAccountingPreviewUseCase,
    resolve_formal_record_repository,
    RecordPersistenceError,
    create_g06_parameter_resolver,
)
from packages.application.source_display import format_source_reference, electricity_factor_short_labels
from packages.application.catalog_queries import CatalogQueryService
from packages.application.factor_library_context import FactorLibraryContext
from packages.application.enterprise_history import list_enterprise_name_candidates
from packages.application.uat03_parameter_queries import UAT03ParameterQueries
from packages.application.project_workspaces import (
    AccountingUnitType,
    AccountingUnitWorkspace,
    ProjectRecordAssociationError,
    InputDraft,
    ProjectWorkspaceConflictError,
    ProjectWorkspaceReadOnlyError,
    ProjectWorkspaceDataError,
    ProjectWorkspaceRepositoryError,
    ProjectWorkspace,
    ProjectWorkspaceService,
)
from packages.core import (
    DomainValidationError,
    ElectricityAcquisitionMode,
    ElectricityAttribute,
    ElectricityConsumptionDetail,
    ElectricityProofStatus,
    ElectricityProofType,
    ParameterType,
    PeriodType,
)
from packages.standards.carbon_material import (
    PURCHASED_GREEN_REPORT_FIELDS,
    STANDARD_ID,
    STANDARD_VERSION,
    BakingInput,
    CalcinationInput,
    CarbonMaterialCalculator,
    CarbonMaterialInput,
    CarbonateComponent,
    ActivityDataEvidence,
    CarbonReportingData,
    EmissionSourceState,
    EmissionSourceStatus,
    FGDInput,
    FuelInput,
    FuelPath,
    FuelType,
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
from packages.standards.carbon_material_normalization import (
    MaterialDataSource,
    MaterialInputLine,
    MaterialRole,
    normalize_material_inputs,
)
from packages.core.decimal_policy import DecimalPolicy
from packages.core.models import AccountingPeriod, RecordStatus, ValueType
from packages.standards.carbon_material_national_defaults import PROCESS_DEFAULTS, national_binding_for
from packages.core.parameter_resolution import (
    NATIONAL_ELECTRICITY_PARAMETER_ID,
    REGIONAL_ELECTRICITY_PARAMETER_ID,
    PROVINCIAL_ELECTRICITY_PARAMETER_ID,
    ParameterResolutionContext,
    UserProvidedParameterValue,
)
from packages.core.repositories import RecordRepository

from .pages import BasePage, _card
from .carbon_result_sources import CarbonResultSources
from .record_experience import factor_display
from .carbon_material_fuel import _FuelRow
from .carbon_material_legacy_state import legacy_fuel_type,legacy_fuel_path,legacy_carbon_basis
from packages.standards.carbon_material_process_inputs import PROCESS_MATERIAL_ROLES as _PROCESS_MATERIAL_ROLES, PROCESS_MATERIAL_DEFAULT_CATEGORY_INDICES as _PROCESS_MATERIAL_DEFAULT_CATEGORY_INDICES, PROCESS_MATERIAL_DEFAULT_ROLE as _PROCESS_MATERIAL_DEFAULT_ROLE
from .report_export import export_saved_record_report
from .project_feedback import (
    ProjectRecoveryNotice, assert_project_writable, project_association_notice,
    project_recovery_ids, workspace_revision_merged,
)
from .field_specs import SOURCE_LABELS, get_field_spec, ui_to_domain_value
from .source_cards import SourceCard, SourceCardPresentationState, SourceHeaderSwitch
from .compact_choices import SegmentedChoiceControl
from .source_directory import SourceDirectory
from .repeated_entries import frame_entry, repeat_entry_stylesheet
from .business_page_style import BusinessCheckBox, InfoTip
from .accounting_controls import AccountingSpinBox
from .name_selector import NameSelector, normalized_name, chemical_label
from .input_fields import labeled_field
from .responsive_fields import ResponsiveFieldGrid, AdaptiveFieldLayout
from .typed_inputs import NumericLineEdit, create_typed_input
from .view_models import AppRoute
from .design_tokens import BORDER, PRIMARY_BRAND, SECONDARY_TEXT, SURFACE_MUTED, accounting_sample_stylesheet


_LOGGER = logging.getLogger(__name__)


_PROCESS_DEFAULT_PARAMETERS = {
    "calcination": ("CAR-PAR-K1", "第5.2.2条"),
    "baking": ("CAR-PAR-K2", "第5.2.3条"),
    "graphitization": ("CAR-PAR-K3", "第5.2.4条"),
}
_REPORT_SOURCE_OPTIONS = (
    ("燃料", "CAR-SRC-FUEL-001"),
    ("煅烧", "CAR-SRC-CALCINATION-001"),
    ("焙烧/炭化", "CAR-SRC-BAKING-001"),
    ("石墨化", "CAR-SRC-GRAPHITIZATION-001"),
    ("烟气焚烧", "CAR-SRC-FUME-INCINERATION-001"),
    ("烟气脱硫", "CAR-SRC-FGD-001"),
    ("购入电力", "CAR-SRC-PURCHASED-ELECTRICITY-001"),
    ("输出电力", "CAR-SRC-EXPORTED-ELECTRICITY-001"),
    ("购入热力", "CAR-SRC-PURCHASED-HEAT-001"),
    ("输出热力", "CAR-SRC-EXPORTED-HEAT-001"),
)
_FUEL_C1_ACTIVITY_PATH = {
    FuelType.NATURAL_GAS: FuelPath.VOLUME,
    FuelType.BLAST_FURNACE_GAS: FuelPath.VOLUME,
    FuelType.CONVERTER_GAS: FuelPath.VOLUME,
    FuelType.COKE_OVEN_GAS: FuelPath.VOLUME,
    FuelType.OTHER_GAS: FuelPath.VOLUME,
    FuelType.REFINERY_DRY_GAS: FuelPath.MASS,
}
_C2_CARBONATES = (
    ("CaCO₃", "car-par-c2-caco3"),
    ("MgCO₃", "car-par-c2-mgco3"),
    ("Na₂CO₃", "car-par-c2-na2co3"),
    ("NaHCO₃", "car-par-c2-nahco3"),
    ("FeCO₃", "car-par-c2-feco3"),
    ("MnCO₃", "car-par-c2-mnco3"),
    ("BaCO₃", "car-par-c2-baco3"),
    ("Li₂CO₃", "car-par-c2-li2co3"),
    ("K₂CO₃", "car-par-c2-k2co3"),
    ("SrCO₃", "car-par-c2-srco3"),
    ("CaMg(CO₃)₂", "car-par-c2-camgco3-2"),
)
_INTERNAL_TOKEN_RE = re.compile(r"\b(?:CAR|GEN)-[A-Z0-9-]+\b")
_INTERNAL_VARIABLE_RE = re.compile(r"\b(?:k[123]|resolver|candidate)\b", re.IGNORECASE)

def _field(parent: QWidget, object_name: str, placeholder: str = "") -> QLineEdit:
    edit = QLineEdit(parent)
    edit.setObjectName(object_name)
    edit.setPlaceholderText(placeholder)
    return edit


def _value(edit: QLineEdit) -> str | None:
    text = edit.text().strip()
    return text or None


def _ui_value(internal_key: str, edit: QLineEdit) -> str | None:
    return ui_to_domain_value(get_field_spec(internal_key), _value(edit))


def _enum(value: object, enum_type):
    if isinstance(value, enum_type):
        return value
    if isinstance(value, str):
        return enum_type(value)
    raise ValueError(f"unexpected enum value: {value!r}")



def _parameter_source_kind(value_type: ValueType) -> ParameterSourceKind:
    return {
        ValueType.STANDARD_SPECIFIED: ParameterSourceKind.STANDARD_SPECIFIED,
        ValueType.STANDARD_DEFAULT: ParameterSourceKind.STANDARD_DEFAULT,
        ValueType.GOVERNMENT_PUBLISHED: ParameterSourceKind.OFFICIAL_PUBLISHED,
        ValueType.MEASURED: ParameterSourceKind.MEASURED,
        ValueType.DERIVED: ParameterSourceKind.CALCULATED,
        # ParameterSourceKind deliberately has no SYSTEM_CONSTANT member;
        # catalog system constants are surfaced as a project-specified source
        # while retaining the original ValueType in the selector metadata.
        ValueType.SYSTEM_CONSTANT: ParameterSourceKind.PROJECT_SPECIFIED,
    }.get(value_type, ParameterSourceKind.PROJECT_SPECIFIED)


def _domain_unit(unit: str) -> str:
    """Translate display-safe Unicode subscripts to the Domain unit spelling."""

    return unit.replace("₂", "2").replace("³", "3").replace("⁴", "4")


def _display_unit(unit: str) -> str:
    """Return the business-facing spelling of a calculation unit."""

    return unit.replace("tCO2", "tCO₂")


def _display_amount(value: Decimal, unit: str) -> str:
    """Format a Domain amount for ordinary UI display without mutating it."""

    amount = Decimal(str(value))
    if amount.is_zero():
        amount = amount.copy_abs()
    return f"{_display_compact_decimal(amount)} {_display_unit(unit)}"


def _display_compact_decimal(value: Decimal) -> str:
    """Format only the UI copy, without reducing the authoritative Decimal."""

    amount = Decimal(str(value))
    if amount.is_zero():
        return "0.00"
    places = max(2, -amount.adjusted() + 2)
    policy = DecimalPolicy()
    if places > 12:
        with localcontext(policy.context()):
            return f"{amount:.3E}"
    rounded = policy.round_for_display(amount, places)
    if rounded.is_zero():
        with localcontext(policy.context()):
            return f"{amount:.3E}"
    return f"{rounded:,.2f}" if places == 2 else format(rounded, "f").rstrip("0").rstrip(".")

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

    def build(self, enterprise_id: str, period: AccountingPeriod) -> ElectricityConsumptionDetail | None:
        amount = _value(self.amount)
        return ElectricityConsumptionDetail(
            detail_id=self.detail_id.text().strip(),
            enterprise_id=enterprise_id,
            standard_id=STANDARD_ID,
            accounting_period=period,
            electricity_amount=amount,
            electricity_unit="MWh",
            acquisition_mode=_enum(self.acquisition.currentData(), ElectricityAcquisitionMode),
            attribute=_enum(self.attribute.currentData(), ElectricityAttribute),
            proof_type=_enum(self.proof_type.currentData(), ElectricityProofType),
            proof_status=_enum(self.proof_status.currentData(), ElectricityProofStatus),
        )



class _MissingPurchaseRegion(DomainValidationError):
    def __init__(self, widget):
        super().__init__("请选择购电地区，可选择宁夏、全国平均或其他适用地区。")
        self.widget = widget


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
        amount_title, amount_unit = ("电量", "MWh") if family == "electricity" else ("蒸汽质量", "t")
        self.amount.setAccessibleName(f"{amount_title}（{amount_unit}）")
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
        self.geographic_level.setCurrentIndex(-1)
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
        self.region_shortcuts = QWidget(self.region_group)
        shortcuts = QHBoxLayout(self.region_shortcuts)
        shortcuts.setContentsMargins(0, 0, 0, 0)
        self.ningxia_region = QPushButton("宁夏", self.region_shortcuts)
        self.national_region = QPushButton("全国平均", self.region_shortcuts)
        self.national_region.setObjectName(f"energyNationalPurchaseRegion{index}")
        for button in (self.ningxia_region, self.national_region):
            shortcuts.addWidget(button)
        shortcuts.addStretch()
        region_layout.addWidget(self.region_shortcuts)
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


class CarbonMaterialAccountingPage(BasePage):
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
        resolver = getattr(getattr(calculation_use_case, "calculator", None) or calculator, "parameter_resolver", None)
        if resolver is None and calculator is None and calculation_use_case is None:
            try:
                resolver = create_g06_parameter_resolver(self.catalog_service.repository)
            except (AttributeError, KeyError, TypeError, ValueError):
                resolver = None
        self._parameter_resolver = resolver
        try:
            self._uat03_parameter_queries = UAT03ParameterQueries(self.catalog_service, resolver) if resolver is not None else None
        except (AttributeError, KeyError, TypeError, ValueError):
            _LOGGER.warning("UAT03 catalog parameter choices are unavailable", exc_info=True)
            self._uat03_parameter_queries = None
        standard_implementation_date = self.catalog_service.standard_implementation_date(standard_id)
        use_case_calculator = getattr(calculation_use_case, "calculator", None)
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
            ("heat", "购入/输出热力", ("CAR-SRC-PURCHASED-HEAT-001", "CAR-SRC-EXPORTED-HEAT-001")),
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

    def set_standard_id(self, standard_id: str) -> None:
        self.standard_id = standard_id
        self.standard_id_label.setText("GB/T 32151.34—2024《温室气体排放核算与报告要求 第34部分：炭素材料生产企业》")
        if hasattr(self, "heat_factor_selector"):
            self._refresh_heat_factor_details()

    def _build_page(self) -> None:
        self.body_layout.setSpacing(16)
        self.add_header("新建核算")
        self.workflow_progress = QLabel(self)
        self.workflow_progress.setObjectName("accountingWorkflowProgress")
        self.workflow_progress.setAccessibleName("核算步骤")
        self.workflow_progress.setWordWrap(True)
        self.body_layout.addWidget(self.workflow_progress)
        self.project_factor_library = QPushButton("查看参数与因子", self)
        self.project_factor_library.setObjectName("projectFactorLibrary")
        self.header_actions.addWidget(self.project_factor_library)
        self.project_factor_library.clicked.connect(
            lambda: self._open_factor_library(self.project_factor_library)
        )
        self.check_input_button = QPushButton("检查输入", self)
        self.check_input_button.setObjectName("checkAccountingInputButton")
        self.check_input_button.setToolTip("检查当前输入并显示问题。")
        self.check_input_button.clicked.connect(lambda: self._run_calculation(preview=True))
        self.header_actions.addWidget(self.check_input_button)
        self.project_recovery_notice = ProjectRecoveryNotice(self)
        self.project_recovery_notice.record_requested.connect(self.record_requested)
        self.body_layout.addWidget(self.project_recovery_notice)
        self.start_project_button = QPushButton("新建项目", self)
        self.start_project_button.clicked.connect(self._start_project_from_read_only)
        self.body_layout.addWidget(self.start_project_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.start_project_button.hide()

        identity, identity_layout = _card("核算信息与边界", self)
        identity.setProperty("layoutSample", True)
        form = QFormLayout()
        form.setHorizontalSpacing(20)
        form.setVerticalSpacing(10)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.standard_id_label = QLabel("GB/T 32151.34—2024《温室气体排放核算与报告要求 第34部分：炭素材料生产企业》", identity)
        self.standard_id_label.setObjectName("accountingStandardId")
        self.standard_id_label.setWordWrap(True)
        form.addRow("核算标准", self.standard_id_label)
        self.enterprise_name = _SearchableEnterpriseCombo(identity)
        self.enterprise_name.setObjectName("enterpriseNameInput")
        self.enterprise_name.setAccessibleName("企业名称（选填）")
        self.enterprise_name.setProperty("fieldSpecKey", "enterprise_name")
        self.enterprise_name.setEditable(True)
        self.enterprise_name.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.enterprise_name.lineEdit().setPlaceholderText("输入企业名称，可从最近使用记录中选择")
        self.enterprise_name.setMaxVisibleItems(12)
        self.enterprise_name.lineEdit().setMaxLength(160)
        self._refresh_enterprise_candidates()
        form.addRow("企业名称（选填）", self.enterprise_name)
        self.period_type = create_typed_input(identity, get_field_spec("period_type"), "accountingPeriodType")
        self.period_type.setAccessibleName("核算周期")
        self.period_type.addItem("全年", PeriodType.ANNUAL)
        for month in range(1, 13):
            self.period_type.addItem(f"{month}月", (PeriodType.MONTHLY, month))
        self.period_type.addItem("自定义", PeriodType.CUSTOM)
        self.period_type.currentIndexChanged.connect(self._on_period_choice_changed)
        period_row = QWidget(identity)
        period_layout = QHBoxLayout(period_row)
        period_layout.setContentsMargins(0, 0, 0, 0)
        period_layout.setSpacing(10)
        self.period_year = AccountingSpinBox(period_row)
        self.period_year.setObjectName("accountingPeriodYear")
        self.period_year.setAccessibleName("核算年份")
        self.period_year.setProperty("fieldSpecKey", "period_year")
        self.period_year.setRange(2000, 2100)
        self.period_year.setValue(2025)
        self.period_year.valueChanged.connect(lambda _value: self._refresh_heat_factor_details())
        self.period_year.valueChanged.connect(lambda _value: self._refresh_fuel_defaults())
        self.period_year.valueChanged.connect(lambda _value: self._refresh_energy_parameters())
        self.period_month = AccountingSpinBox(period_row)
        self.period_month.setObjectName("accountingPeriodMonth")
        self.period_month.setProperty("fieldSpecKey", "period_month")
        self.period_month.setRange(1, 12)
        self.period_month.setValue(1)
        self.period_month.hide()
        self.period_month.valueChanged.connect(self._sync_period_choice_from_month)
        self.period_year.setPrefix("年份 ")
        self.period_year.setMaximumWidth(180)
        self.period_type.setMinimumWidth(140)
        self.period_type.setMaximumWidth(220)
        period_layout.addWidget(self.period_year)
        period_layout.addWidget(self.period_type)
        period_layout.addStretch(1)
        form.addRow("核算周期", period_row)
        self.custom_period_row = QWidget(identity)
        custom_layout = QHBoxLayout(self.custom_period_row)
        custom_layout.setContentsMargins(0, 0, 0, 0)
        self.period_start = QDateEdit(self.custom_period_row)
        self.period_start.setObjectName("accountingPeriodStart")
        self.period_start.setAccessibleName("开始日期")
        self.period_start.setCalendarPopup(True)
        self.period_start.setDisplayFormat("yyyy-MM-dd")
        self.period_start.setDate(QDate(2025, 1, 1))
        start_label = QLabel("开始日期", self.custom_period_row)
        start_label.setBuddy(self.period_start)
        custom_layout.addWidget(start_label)
        custom_layout.addWidget(self.period_start)
        self.period_end = QDateEdit(self.custom_period_row)
        self.period_end.setObjectName("accountingPeriodEnd")
        self.period_end.setAccessibleName("结束日期")
        self.period_end.setCalendarPopup(True)
        self.period_end.setDisplayFormat("yyyy-MM-dd")
        self.period_end.setDate(QDate(2025, 12, 31))
        end_label = QLabel("结束日期", self.custom_period_row)
        end_label.setBuddy(self.period_end)
        custom_layout.addWidget(end_label)
        custom_layout.addWidget(self.period_end)
        self.custom_period_hint = QLabel("自定义日期仅用于内部周期核算。", self.custom_period_row)
        self.custom_period_hint.setWordWrap(True)
        custom_layout.addWidget(self.custom_period_hint, 1)
        self.custom_period_row.setVisible(False)
        self.period_start.dateChanged.connect(lambda _value: self._refresh_heat_factor_details())
        self.period_end.dateChanged.connect(lambda _value: self._refresh_heat_factor_details())
        self.period_start.dateChanged.connect(lambda _value: self._refresh_fuel_defaults())
        self.period_end.dateChanged.connect(lambda _value: self._refresh_fuel_defaults())
        self.period_start.dateChanged.connect(lambda _value: self._refresh_energy_parameters())
        self.period_end.dateChanged.connect(lambda _value: self._refresh_energy_parameters())
        form.addRow("自定义周期", self.custom_period_row)
        self.custom_period_label = form.labelForField(self.custom_period_row)
        if self.custom_period_label is not None:
            self.custom_period_label.setObjectName("customPeriodLabel")
            self.custom_period_label.hide()
        identity_layout.addLayout(form)

        # Keep the boundary facts in the Domain input and saved workspace,
        # while applying the safe product default without a redundant box.
        self.boundary_confirmed = create_typed_input(
            identity,
            get_field_spec("boundary_confirmed"),
            "boundaryConfirmedCheckBox",
            checkbox_type=BusinessCheckBox,
        )
        self.boundary_confirmed.setChecked(True)
        self.boundary_confirmed.hide()
        self.other_activity_present = create_typed_input(
            identity,
            get_field_spec("other_activity_present"),
            "otherIndustryActivityCheckBox",
            checkbox_type=BusinessCheckBox,
        )
        self.other_activity_present.hide()
        self.transport_present = create_typed_input(
            identity,
            get_field_spec("transport_present"),
            "upstreamDownstreamTransportCheckBox",
            checkbox_type=BusinessCheckBox,
        )
        self.transport_present.hide()
        self.scope_exclusion_notice = QWidget(identity)
        scope_layout = QHBoxLayout(self.scope_exclusion_notice)
        scope_layout.setContentsMargins(0, 0, 0, 0)
        self.scope_exclusion_label = QLabel(
            "其他行业或运输声明仅作提醒，不阻断炭素核算，也不自动产生外部排放量；范围外运输不能混入补充。",
            self.scope_exclusion_notice,
        )
        self.scope_exclusion_label.setWordWrap(True)
        scope_layout.addWidget(self.scope_exclusion_label, 1)
        self.scope_exclusion_acknowledge = QPushButton("查看范围说明", self.scope_exclusion_notice)
        self.scope_exclusion_acknowledge.setObjectName("confirmExcludedActivitiesButton")
        self.scope_exclusion_acknowledge.clicked.connect(self._acknowledge_out_of_scope_activities)
        self.scope_exclusion_acknowledge.hide()
        self.scope_exclusion_notice.setVisible(False)
        identity_layout.addWidget(self.scope_exclusion_notice)

        self.report_data_toggle = BusinessCheckBox("补充报告信息与数据来源（选填）", identity)
        self.report_data_toggle.setObjectName("reportDataDetailsToggle")
        identity_layout.addWidget(self.report_data_toggle)
        self.report_data_details = QWidget(identity)
        self.report_data_details.setObjectName("reportDataDetails")
        report_layout = QVBoxLayout(self.report_data_details)
        report_layout.setContentsMargins(0, 0, 0, 0)
        report_layout.setSpacing(12)
        self.report_section_titles = {}
        def report_heading(text, key):
            heading = QLabel(text, self.report_data_details)
            heading.setObjectName("reportSection_" + key)
            heading.setProperty("reportSectionHeading", True)
            self.report_section_titles[key] = heading
            return heading
        report_form = QFormLayout()
        report_form.setVerticalSpacing(8)
        self.reporting_fields: dict[str, QLineEdit] = {}
        for key, label in (
            ("organization_nature", "单位性质"),
            ("industry", "所属行业"),
            ("social_credit_code", "统一社会信用代码"),
            ("legal_representative", "法定代表人"),
            ("preparer_name", "填报负责人"),
            ("preparer_contact", "负责人联系方式"),
            ("boundary_description", "核算边界说明"),
            ("products_and_process", "主要产品/工艺流程"),
            ("emission_source_identification", "排放源识别说明"),
            ("other_report_information", "其他报告说明"),
            ("purchased_green_usage", "外购绿电使用情况"),
            ("purchased_green_mwh", "已确认外购绿电使用量（MWh）"),
        ):
            edit = QLineEdit(self.report_data_details)
            edit.setObjectName(f"report_{key}")
            if key == "purchased_green_mwh":
                edit.setPlaceholderText("已确认的本期用量，可留空或填 0")
            elif key == "purchased_green_usage":
                edit.setPlaceholderText("可留空，或填写本期使用情况及来源说明")
            else:
                edit.setPlaceholderText("可留空；作为本次输入和新记录的报告资料快照")
            self.reporting_fields[key] = edit
            report_form.addRow(label, edit)
        report_layout.addWidget(report_heading("报告资料与主体说明", "report"))
        report_layout.addLayout(report_form)

        self.activity_evidence_fields: dict[str, QLineEdit] = {}
        activity_form = QFormLayout()
        activity_form.setVerticalSpacing(8)
        for key, label in (
            ("applies_to", "适用范围说明"), ("source_reference", "来源/凭证定位"),
            ("monitoring_location", "监测地点"), ("monitoring_method", "获取/监测方法"),
            ("instrument", "仪器/计量设备"), ("accuracy", "设备精度"),
            ("recording_frequency", "记录频次"), ("acquisition_time", "数据取得时间"),
            ("note", "补充说明"),
        ):
            edit = QLineEdit(self.report_data_details)
            edit.setObjectName(f"activity_evidence_{key}")
            edit.setPlaceholderText("可选")
            self.activity_evidence_fields[key] = edit
            activity_form.addRow(label, edit)
        report_layout.addWidget(report_heading("活动数据证据", "activity"))
        report_layout.addLayout(activity_form)
        activity_scope_grid = QGridLayout()
        self.activity_evidence_sources: dict[str, QCheckBox] = {}
        for index, (label, source_id) in enumerate(_REPORT_SOURCE_OPTIONS):
            check = BusinessCheckBox(label, self.report_data_details)
            check.setObjectName(f"activityEvidenceSource{index}")
            self.activity_evidence_sources[source_id] = check
            activity_scope_grid.addWidget(check, index // 5, index % 5)
        report_layout.addWidget(QLabel("证据适用的排放源", self.report_data_details))
        report_layout.addLayout(activity_scope_grid)

        self.factor_evidence_fields: dict[str, QLineEdit] = {}
        factor_form = QFormLayout()
        factor_form.setVerticalSpacing(8)
        for key, label in (
            ("applies_to", "适用范围说明"), ("source_reference", "来源/检测报告定位"),
            ("sampling_method", "取样方法"), ("sampling_frequency", "取样频次"),
            ("testing_method", "检测方法"), ("testing_frequency", "检测频次"),
            ("referenced_standard", "依据标准"), ("reason", "采用理由/说明"),
        ):
            edit = QLineEdit(self.report_data_details)
            edit.setObjectName(f"factor_evidence_{key}")
            edit.setPlaceholderText("可选；标准缺省值无需重复填写")
            self.factor_evidence_fields[key] = edit
            factor_form.addRow(label, edit)
        report_layout.addWidget(report_heading("实测因子证据", "factor"))
        report_layout.addLayout(factor_form)
        factor_scope_grid = QGridLayout()
        self.factor_evidence_sources: dict[str, QCheckBox] = {}
        for index, (label, source_id) in enumerate(_REPORT_SOURCE_OPTIONS):
            check = BusinessCheckBox(label, self.report_data_details)
            check.setObjectName(f"factorEvidenceSource{index}")
            self.factor_evidence_sources[source_id] = check
            factor_scope_grid.addWidget(check, index // 5, index % 5)
        report_layout.addWidget(QLabel("实测因子证据适用的排放源", self.report_data_details))
        report_layout.addLayout(factor_scope_grid)
        self.report_data_details.setVisible(False)
        self.report_data_toggle.toggled.connect(self.report_data_details.setVisible)
        identity_layout.addWidget(self.report_data_details)
        self.body_layout.addWidget(identity)

        self._build_project_unit_controls()

        source_activity, source_activity_layout = _card("排放源与活动数据", self)
        source_activity.setProperty("dfActivityRegion", True)
        source_activity_layout.setSpacing(12)
        self._build_source_cards(source_activity_layout)
        self.body_layout.addWidget(source_activity)

        external_card, external_layout = _card('外部CO₂软件补充（非标准排放源）', self)
        self._external_state_recorded = True
        self._external_known_facts = {}
        self.external_included = BusinessCheckBox('纳入补充（声明同边界、同期且原结果未计入）', external_card)
        self.external_included.setObjectName('externalIncluded')
        external_layout.addWidget(self.external_included)
        external_details = QWidget(external_card)
        external_form = QFormLayout(external_details)
        external_form.setContentsMargins(0, 0, 0, 0)
        external_toggle = QPushButton("填写／查看外部补充明细", external_card)
        external_toggle.setCheckable(True)
        external_details._disclosure_button = external_toggle
        external_toggle.toggled.connect(external_details.setVisible)
        external_toggle.setStyleSheet("QPushButton {border:2px solid transparent;background:transparent;color:#116FAE;text-align:left;padding:0px 0;} QPushButton:hover {background:#E6F4FB;} QPushButton:focus {border:2px solid #197CC2;}")
        external_layout.addWidget(external_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        external_details.hide()
        self.external_amount = QLineEdit(external_card)
        self.external_amount.setObjectName('externalAmount')
        self.external_amount.setPlaceholderText('空白表示待补；0表示已核算的真实0')
        self.external_label = QLineEdit(external_card)
        self.external_label.setObjectName('externalLabel')
        external_form.addRow('外部已核算CO₂（tCO₂）', self.external_amount)
        external_form.addRow('短名称（可选）', self.external_label)
        external_layout.addWidget(external_details)
        self.external_state_hint = QLabel('未纳入；草稿保留但不参加合计。外部计算真实性由企业确认。', external_card)
        self.external_state_hint.setWordWrap(True)
        external_layout.addWidget(self.external_state_hint)
        self.other_activity_present.setText('另有其他行业活动（仅作声明）')
        self.transport_present.setText('另有运输活动（按适用标准另算）')
        external_layout.addWidget(self.other_activity_present)
        external_layout.addWidget(self.transport_present)
        self.other_activity_present.show()
        self.transport_present.show()
        self.external_included.toggled.connect(self._on_external_include_changed)
        self.external_amount.textChanged.connect(self._on_external_draft_changed)
        self.external_label.textChanged.connect(self._on_external_draft_changed)
        self._refresh_external_controls()
        self.body_layout.addWidget(external_card)
        self._project_input_sections = (
            identity, *self._source_cards.values(), *self._unified_energy_cards.values(), external_card,
        )

        result_card, result_layout = _card("核算结果", self)
        self.result_card = result_card
        self.result_total = QLabel("未计算", result_card)
        self.result_total.setObjectName("calculationTotal")
        self.result_total.setWordWrap(True)
        result_layout.addWidget(self.result_total)
        self.result_status = QLabel("状态：尚未计算", result_card)
        self.result_status.setObjectName("calculationStatus")
        result_layout.addWidget(self.result_status)
        self.report_qualification_status = QLabel("年度报告资格：尚未计算", result_card)
        self.report_qualification_status.setObjectName("reportQualificationStatus")
        result_layout.addWidget(self.report_qualification_status)
        self.report_changes_status = QLabel("", result_card)
        self.report_changes_status.setObjectName("reportChangesStatus")
        result_layout.addWidget(self.report_changes_status)
        self.result_breakdown = QLabel("", result_card)
        self.result_breakdown.setObjectName("calculationBreakdown")
        self.result_breakdown.setWordWrap(True)
        result_layout.addWidget(self.result_breakdown)
        self.result_sources = CarbonResultSources(result_card)
        result_layout.addWidget(self.result_sources)
        self.result_comparison = QLabel(result_card)
        self.result_comparison.setTextFormat(Qt.TextFormat.PlainText)
        self.result_comparison.setWordWrap(True)
        self.result_comparison.hide()
        result_layout.addWidget(self.result_comparison)
        self.external_result_summary = QLabel('', result_card)
        self.external_result_summary.setObjectName('externalSupplementResult')
        self.external_result_summary.setWordWrap(True)
        self.external_result_summary.hide()
        result_layout.addWidget(self.external_result_summary)
        self.result_line_details = QLabel("", result_card)
        self.result_line_details.setObjectName("calculationLineDetails")
        self.result_line_details.setWordWrap(True)
        self.result_line_details.setVisible(False)
        result_layout.addWidget(self.result_line_details)
        result_actions = QHBoxLayout()
        self.view_breakdown_button = QPushButton("查看分项结果", result_card)
        self.view_breakdown_button.setObjectName("viewBreakdownButton")
        self.view_breakdown_button.clicked.connect(self._toggle_result_line_details)
        self.view_record_button = QPushButton("查看正式核算记录", result_card)
        self.view_record_button.setObjectName("viewAccountingRecordButton")
        self.view_record_button.setEnabled(False)
        self.view_record_button.clicked.connect(self._open_latest_record)
        result_actions.addWidget(self.view_breakdown_button)
        result_actions.addWidget(self.view_record_button)
        self.export_report_button = QPushButton("导出核算报告（Word）", result_card)
        self.export_report_button.setObjectName("exportAccountingReportButton")
        self.export_report_button.setEnabled(False)
        self.export_report_button.clicked.connect(self._export_latest_record_report)
        result_actions.addWidget(self.export_report_button)
        result_actions.addStretch(1)
        result_layout.addLayout(result_actions)
        result_card.setVisible(False)
        self.body_layout.addWidget(result_card)

        quality_card, quality_layout = _card("问题汇总", self)
        self.quality_card = quality_card
        self.validation_list = QTreeWidget(quality_card)
        self.validation_list.setObjectName("calculationValidationList")
        self.validation_list.setHeaderHidden(True)
        self.validation_list.setRootIsDecorated(True)
        self.validation_list.setUniformRowHeights(False)
        self.validation_list.itemClicked.connect(self._focus_validation_item)
        quality_layout.addWidget(self.validation_list)
        quality_card.setVisible(False)
        self.body_layout.addWidget(quality_card)

        status_bar = QFrame(self)
        status_bar.setObjectName("calculationStatusBar")
        status_layout = QGridLayout(status_bar)
        status_layout.setContentsMargins(16, 10, 16, 10)
        status_layout.setHorizontalSpacing(16)
        status_layout.setVerticalSpacing(4)
        status_layout.setColumnStretch(3, 1)
        self.confirmed_source_count = QLabel("已确认排放源：0", status_bar)
        self.confirmed_source_count.setObjectName("confirmedSourceCount")
        self.error_count = QPushButton("错误：待检查", status_bar)
        self.error_count.setObjectName("calculationErrorCount")
        self.reminder_count = QPushButton("提醒：待检查", status_bar)
        self.reminder_count.setObjectName("calculationReminderCount")
        for button in (self.error_count, self.reminder_count):
            button.clicked.connect(lambda: self._scroll_to_widget(self.quality_card))
        self.calculation_status_hint = QLabel("计算通过后自动新增正式记录。", status_bar)
        self.calculation_status_hint.setObjectName("calculationStatusHint")
        self.calculation_status_hint.setWordWrap(True)
        status_layout.addWidget(self.confirmed_source_count, 0, 0)
        status_layout.addWidget(self.error_count, 0, 1)
        status_layout.addWidget(self.reminder_count, 0, 2)
        status_layout.addWidget(self.calculation_status_hint, 1, 0, 1, 4)

        self.calculate_button = QPushButton("计算并生成正式记录", self)
        self.calculate_button.setObjectName("calculateAccountingButton")
        self.calculate_button.setProperty("primary", True)
        self.calculate_button.setToolTip("每次通过校验都会新增一条只读核算记录。")
        self.calculate_button.setAccessibleDescription(self.calculate_button.toolTip())
        self.calculate_button.clicked.connect(self._run_calculation)
        status_layout.addWidget(self.calculate_button, 0, 4, 2, 1)
        self.body_layout.addWidget(status_bar)
        # One unit-level region, outside the source stack. Keep existing widgets
        # and signal connections; moving them does not mutate calculation state.
        shared = QWidget(self)
        shared.setObjectName("accountingSharedResults")
        shared_layout = QVBoxLayout(shared)
        shared_layout.setContentsMargins(188, 0, 0, 0)
        for widget in (quality_card, result_card, self.parameter_summary, status_bar):
            self.body_layout.removeWidget(widget)
            shared_layout.addWidget(widget)
        self.body_layout.removeWidget(external_card)
        self.source_directory.add_supplement("external", "外部CO₂软件补充", external_card)
        self.body_layout.addWidget(shared)
        self.source_directory.results_requested.connect(lambda: self._scroll_to_widget(shared))
        back = QPushButton("返回排放源目录 ↑", shared)
        back.clicked.connect(lambda: self._scroll_to_widget(self.source_directory))
        shared_layout.addWidget(back, 0, Qt.AlignmentFlag.AlignLeft)
        self.body_layout.addStretch(1)
        self._apply_accounting_style()
        self._refresh_source_cards()

    def _apply_accounting_style(self) -> None:
        """Page-local visuals; exclude optional report fields and export controls."""
        self.setStyleSheet(f"""
            QLabel[reportSectionHeading="true"] {{
                font-size: 15px; font-weight: 600; color: {PRIMARY_BRAND};
                padding: 10px 0 6px 0; border-bottom: 1px solid {BORDER}; background: transparent;
            }}
            QFrame[dfActivityRegion="true"] QLabel,
            QFrame[dfActivityRegion="true"] QRadioButton,
            QFrame[dfActivityRegion="true"] QCheckBox {{ font-size: 14px; }}
            QFrame[dfActivityRegion="true"] QPushButton[sourceState] {{
                min-height: 62px; padding: 10px 12px;
                border: 1px solid #DBE8F0; border-radius: 10px;
                background: #FFFFFF; color: #697E91; text-align: left;
                font-size: 13px; font-weight: 650;
            }}
            QFrame[dfActivityRegion="true"] QPushButton[sourceState="已启用"],
            QFrame[dfActivityRegion="true"] QPushButton[sourceState="部分启用"] {{
                border-color: #9DCCE8; background: #ECF7FF; color: #155C88;
            }}
            QFrame[dfActivityRegion="true"] QPushButton[sourceState="已启用"] {{
                border-color: {PRIMARY_BRAND}; background: #E6F4FB;
                color: #075985; font-weight: 600;
            }}
            QFrame[dfActivityRegion="true"] QPushButton[sourceState="部分启用"] {{
                border-color: #B54708; background: #FFFAEB; color: #92400E;
            }}
            QFrame#unifiedElectricityCard, QFrame#unifiedHeatCard {{
                border: 1px solid {BORDER}; border-radius: 8px; background: {SURFACE_MUTED};
            }}
            QFrame#accountingSourceTitleBar {{
                background: #E6F4FB; color: #075985; border-radius: 7px;
                padding: 0;
            }}
            QLabel#accountingSourceTitle,
            QLabel#unifiedElectricityTitle, QLabel#unifiedHeatTitle {{
                background: #E6F4FB; border-radius: 7px;
                padding: 8px 14px;
                font-size: 16px; font-weight: 700; color: #075985;
            }}
            QLabel#unifiedEnergyHelp, QLabel#parameterSnapshotSummary {{
                color: {SECONDARY_TEXT}; font-size: 13px;
            }}
            QLabel#calculationTotal {{ font-size: 24px; font-weight: 600; color: {PRIMARY_BRAND}; }}
            QLabel#calculationBreakdown {{ font-size: 14px; }}
        """ + accounting_sample_stylesheet() + repeat_entry_stylesheet())

    def _build_project_unit_controls(self) -> None:
        toggle = QPushButton("展开项目与核算单元", self)
        toggle.setObjectName("projectUnitControlsToggle")
        toggle.setCheckable(True)
        toggle.setAccessibleName("项目与核算单元")
        toggle.setMinimumWidth(188)
        toggle_layout = QHBoxLayout(toggle)
        toggle_layout.setContentsMargins(12, 0, 12, 0)
        toggle_layout.addStretch(1)
        indicator = QLabel("＋", toggle)
        indicator.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        toggle_layout.addWidget(indicator)
        toggle.toggled.connect(lambda expanded: indicator.setText("−" if expanded else "＋"))
        card, layout = _card("项目与核算单元", self)
        card.setObjectName("projectUnitControlsCard")
        card.setProperty("layoutSample", True)
        card.setVisible(False)
        toggle.toggled.connect(card.setVisible)
        toggle.toggled.connect(
            lambda expanded: toggle.setText("收起项目与核算单元" if expanded else "展开项目与核算单元")
        )
        self.project_unit_toggle = toggle
        self.project_unit_card = card
        self.body_layout.addWidget(toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self.body_layout.addWidget(card)
        project_row = QHBoxLayout()
        self.project_name = QLineEdit(self._workspace.name, card)
        self.project_name.setObjectName("accountingProjectName")
        self.project_name.setAccessibleName("项目名称")
        name_label = QLabel("项目名称", card)
        name_label.setBuddy(self.project_name)
        project_row.addWidget(name_label)
        project_row.addWidget(self.project_name, 1)
        self.save_project_button = QPushButton("保存项目", card)
        self.save_project_button.setObjectName("saveAccountingProjectButton")
        self.save_project_button.clicked.connect(self._save_project)
        project_row.addWidget(self.save_project_button)
        overview = QWidget(self)
        overview.setObjectName("accountingProjectOverview")
        overview_layout = QVBoxLayout(overview)
        overview_layout.setContentsMargins(0, 0, 0, 0)
        overview_layout.addLayout(project_row)
        self.body_layout.insertWidget(self.body_layout.indexOf(toggle), overview)
        project_row = QHBoxLayout()
        self.saved_projects = QComboBox(card)
        self.saved_projects.setObjectName("savedAccountingProjects")
        self.saved_projects.setAccessibleName("已保存项目")
        self._recovery_project_ids = set()
        saved_label = QLabel("已保存项目", card)
        saved_label.setBuddy(self.saved_projects)
        project_row.addWidget(saved_label)
        project_row.addWidget(self.saved_projects, 1)
        self.open_project_button = QPushButton("打开项目", card)
        self.open_project_button.setObjectName("openAccountingProjectButton")
        self.open_project_button.clicked.connect(self._open_selected_project)
        project_row.addWidget(self.open_project_button)
        self.delete_project_button = QPushButton("删除项目", card)
        self.delete_project_button.setObjectName("deleteAccountingProjectButton")
        self.delete_project_button.clicked.connect(self._delete_selected_project)
        self.saved_projects.currentIndexChanged.connect(self._update_delete_project_button)
        project_row.addWidget(self.delete_project_button)
        layout.addLayout(project_row)

        unit_row = QHBoxLayout()
        self.unit_selector = QComboBox(card)
        self.unit_selector.setObjectName("accountingUnitSelector")
        self.unit_selector.setAccessibleName("当前核算单元")
        self.unit_selector.currentIndexChanged.connect(self._switch_unit)
        active_row = QHBoxLayout()
        unit_label = QLabel("当前核算单元", overview)
        unit_label.setBuddy(self.unit_selector)
        active_row.addWidget(unit_label)
        active_row.addWidget(self.unit_selector, 1)
        overview_layout.addLayout(active_row)
        self.add_unit_button = QPushButton("添加核算单元", card)
        self.add_unit_button.setObjectName("addAccountingUnitButton")
        self.add_unit_button.clicked.connect(self._add_accounting_unit)
        unit_row.addWidget(self.add_unit_button)
        self.rename_unit_button = QPushButton("重命名单元", card)
        self.rename_unit_button.setObjectName("renameAccountingUnitButton")
        self.rename_unit_button.clicked.connect(self._rename_accounting_unit)
        unit_row.addWidget(self.rename_unit_button)
        self.delete_unit_button = QPushButton("删除单元", card)
        self.delete_unit_button.setObjectName("deleteAccountingUnitButton")
        self.delete_unit_button.clicked.connect(self._delete_accounting_unit)
        unit_row.addWidget(self.delete_unit_button)
        layout.addLayout(unit_row)
        self.manage_process_button = QPushButton("管理多过程实例", card)
        self.manage_process_button.setObjectName("manageProcessInstancesButton")
        self.manage_process_button.setCheckable(True)
        self.manage_process_button.toggled.connect(
            lambda visible: [button.setVisible(visible) for button in self._advanced_process_buttons]
        )
        layout.addWidget(self.manage_process_button)
        self.unit_result_summary = QLabel("当前核算单元尚无成功计算结果。", card)
        self.unit_result_summary.setObjectName("accountingUnitResultSummary")
        self.unit_result_summary.setWordWrap(True)
        overview_layout.addWidget(self.unit_result_summary)
        self.project_save_status = QLabel("项目尚未保存。", card)
        self.project_save_status.setObjectName("accountingProjectSaveStatus")
        self.project_save_status.setWordWrap(True)
        overview_layout.addWidget(self.project_save_status)
        self._refresh_unit_selector()
        self._refresh_saved_projects()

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
            self.check_input_button, self.add_unit_button, self.rename_unit_button,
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
            if geographic_index >= 0 or geographic_level is None:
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
            return [CarbonMaterialAccountingPage._draft_choice(item) for item in data]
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
        legacy_steam_state = not isinstance(state.get("steam_input_version"), int) or state.get("steam_input_version", 0) < 2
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
        self.result_sources.set_record(self._latest_record)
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
            origin = target.mapTo(area.widget(), target.rect().topLeft())
            area.verticalScrollBar().setValue(origin.y() - area.viewport().height() // 3)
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

    def _clear_validation_highlight(self) -> None:
        previous = getattr(self, "_validation_highlight", None)
        if previous is not None and isValid(previous[0]):
            previous[0].setStyleSheet(previous[1])
        self._validation_highlight = None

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
            self._clear_validation_highlight()
            self._validation_highlight = (widget, widget.styleSheet())
            widget.setStyleSheet(widget.styleSheet() + "\n" + f'*[objectName="{widget.objectName()}"] {{ border: 2px solid #a64a16; }}')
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

    def _external_input(self):
        if not self._external_state_recorded:
            return None
        return ExternalCO2Input(self.external_included.isChecked(), self.external_amount.text(),
            self.external_label.text() or None, **self._external_known_facts)

    def _set_external_result(self, record_id):
        getter = getattr(self.record_repository, 'get_trace_snapshot', None)
        trace = getter(record_id) if record_id and callable(getter) else None
        text = software_supplement_summary(trace)
        comparison = trace.get("same_period_comparison") if isinstance(trace, dict) else None
        details = []
        if isinstance(comparison, dict):
            details.append(comparison.get("summary", ""))
            details.extend(comparison.get("factor_changes", ()))
        self.result_comparison.setText("\n".join(filter(None, details)))
        self.result_comparison.setVisible(bool(self.result_comparison.text()))
        self.external_result_summary.setText(text)
        self.external_result_summary.setVisible(bool(text))

    def _build_source_cards(self, parent_layout: QVBoxLayout) -> None:
        source_definitions = (
            ("CAR-SRC-FUEL-001", lambda layout: self._build_fuel_section(layout)),
            (
                "CAR-SRC-CALCINATION-001",
                lambda layout: self._build_process_section(
                    layout,
                    "煅烧（P01）",
                    "calcination",
                    ("gc", "wfc", "cc", "ucc", "du", "wfc_c", "wvar", "wvar_c"),
                ),
            ),
            (
                "CAR-SRC-BAKING-001",
                lambda layout: self._build_process_section(
                    layout,
                    "焙烧/炭化（P02）",
                    "baking",
                    ("bpm", "bpmfc", "bg", "bgfc", "bwt", "bp", "bpfc", "bpmvar", "bgvar"),
                ),
            ),
            (
                "CAR-SRC-GRAPHITIZATION-001",
                lambda layout: self._build_process_section(
                    layout,
                    "石墨化（P03）",
                    "graphitization",
                    ("gpm", "gpmfc", "gta", "gtafc", "gwt", "gp", "gpfc", "gpmvar"),
                ),
            ),
            (
                "CAR-SRC-FUME-INCINERATION-001",
                lambda layout: self._build_process_section(
                    layout,
                    "烟气焚烧治理（P04A）",
                    "fume",
                    ("q", "qvar", "hm", "fch", "fox", "duration"),
                ),
            ),
            (
                "CAR-SRC-FGD-001",
                lambda layout: self._build_process_section(
                    layout,
                    "脱硫剂种类/配方（P04B）",
                    "fgd",
                    ("cal", "i", "ef1", "tr"),
                ),
            ),
            ("CAR-SRC-PURCHASED-ELECTRICITY-001", lambda layout: self._build_electricity_section(layout)),
            ("CAR-SRC-PURCHASED-HEAT-001", lambda layout: self._build_heat_section(layout)),
            ("CAR-SRC-EXPORTED-ELECTRICITY-001", lambda layout: self._build_output_electricity_section(layout)),
            ("CAR-SRC-EXPORTED-HEAT-001", lambda layout: self._build_output_heat_section(layout)),
        )
        for source_id, builder in source_definitions:
            card = SourceCard(source_id, SOURCE_LABELS[source_id], parent_layout.parentWidget())
            source_spec = get_field_spec(f"source_status.{source_id}")
            combo = create_typed_input(card, source_spec, f"sourceStatus_{source_id}")
            combo.addItem("未启用", EmissionSourceStatus.NOT_INVOLVED)
            combo.addItem("已启用", EmissionSourceStatus.INVOLVED)
            combo.addItem("待确认", EmissionSourceStatus.UNCONFIRMED)
            self._source_statuses[source_id] = combo
            self._source_cards[source_id] = card
            card.set_status_widget(
                combo,
                not_involved_value=EmissionSourceStatus.NOT_INVOLVED,
                involved_value=EmissionSourceStatus.INVOLVED,
            )
            title_bar = QFrame(card.body)
            title_bar.setObjectName("accountingSourceTitleBar")
            title_layout = QHBoxLayout(title_bar)
            title_layout.setContentsMargins(14, 8, 14, 8)
            title = QLabel(SOURCE_LABELS[source_id], title_bar)
            title.setObjectName("accountingSourceTitle")
            title_layout.addWidget(title, 1)
            group_id = next(group_id for group_id, _label, ids in self._source_toggle_groups if source_id in ids)
            header_switch = SourceHeaderSwitch(SOURCE_LABELS[source_id], title_bar)
            header_switch.clicked.connect(lambda _checked=False, _group=group_id: self._toggle_source_group(_group))
            self._source_header_buttons.setdefault(group_id, []).append(header_switch)
            title_layout.addWidget(header_switch)
            card.body_layout.addWidget(title_bar)
            builder(card.body_layout)
            combo.currentIndexChanged.connect(self._mark_input_dirty)
            card.status_changed.connect(lambda _status, _source_id=source_id: self._refresh_source_cards())
            header = card.findChild(QWidget, f"sourceCardHeader_{source_id}")
            if header is not None:
                header.hide()
            card.summary_label.hide()
            card.check_result_label.hide()
            parent_layout.addWidget(card)

        self._build_unified_energy_section(parent_layout)
        entries = tuple(
            (key, title, self._unified_energy_cards[key] if key in self._unified_energy_cards
             else self._source_cards[source_ids[0]])
            for key, title, source_ids in self._source_toggle_groups
        )
        insertion = parent_layout.indexOf(entries[0][2])
        for _key, _title, card in entries:
            parent_layout.removeWidget(card)
        self.source_directory = SourceDirectory(entries, self)
        self.source_directory.activated.connect(self._activate_source_group)
        self.source_directory.enable_requested.connect(self._toggle_source_group)
        parent_layout.insertWidget(insertion, self.source_directory)
        self.source_directory_toggle = QPushButton("收起排放源录入", self)
        self.source_directory_toggle.setCheckable(True)
        self.source_directory_toggle.setChecked(True)
        self.source_directory_toggle.toggled.connect(self.source_directory.setVisible)
        self.source_directory_toggle.toggled.connect(
            lambda expanded: self.source_directory_toggle.setText("收起排放源录入" if expanded else "展开排放源录入")
        )
        self.source_directory._disclosure_button = self.source_directory_toggle
        parent_layout.insertWidget(insertion, self.source_directory_toggle, 0, Qt.AlignmentFlag.AlignLeft)

        parameter_summary = QWidget(self)
        parameter_summary_layout = QVBoxLayout(parameter_summary)
        parameter_summary_layout.setContentsMargins(0, 8, 0, 0)
        parameter_summary_title = QLabel("本次计算参数状态（只读）", parameter_summary)
        parameter_summary_title.setObjectName("parameterSummaryTitle")
        parameter_summary_layout.addWidget(parameter_summary_title)
        self.parameter_snapshot_summary = QLabel("尚未计算，暂无参数快照。", parameter_summary)
        self.parameter_snapshot_summary.setObjectName("parameterSnapshotSummary")
        self.parameter_snapshot_summary.setWordWrap(True)
        parameter_summary_layout.addWidget(self.parameter_snapshot_summary)
        self.parameter_summary = parameter_summary

        self._refresh_source_cards()

    def _build_unified_energy_section(self, parent_layout: QVBoxLayout) -> None:
        group_labels = {
            group_id: label for group_id, label, _source_ids in self._source_toggle_groups
        }
        for family, hint, add_label in (
            ("electricity", "停用后保留输入，不计入核算。", "新增电力来源"),
            ("heat", "停用后保留输入，不计入核算。", "新增热力来源"),
        ):
            title = group_labels[family]
            card = QFrame(parent_layout.parentWidget())
            card.setObjectName("unifiedElectricityCard" if family == "electricity" else "unifiedHeatCard")
            card.setProperty("energyFamily", family)
            card.setProperty("layoutSample", True)
            card.setFrameShape(QFrame.Shape.StyledPanel)
            layout = QVBoxLayout(card)
            title_bar = QFrame(card)
            title_bar.setObjectName("accountingSourceTitleBar")
            title_layout = QHBoxLayout(title_bar)
            title_layout.setContentsMargins(14, 8, 14, 8)
            heading = QLabel(title, title_bar)
            heading.setObjectName("unifiedElectricityTitle" if family == "electricity" else "unifiedHeatTitle")
            heading.setWordWrap(True)
            heading.setProperty("accountingSourceTitle", True)
            title_layout.addWidget(heading, 1)
            header_switch = SourceHeaderSwitch(title, title_bar)
            header_switch.clicked.connect(lambda _checked=False, _group=family: self._toggle_source_group(_group))
            self._source_header_buttons.setdefault(family, []).append(header_switch)
            title_layout.addWidget(header_switch)
            layout.addWidget(title_bar)
            help_text = QLabel(hint, card)
            help_text.setObjectName("unifiedEnergyHelp")
            help_text.setWordWrap(True)
            layout.addWidget(help_text)
            host = QWidget(card)
            rows_layout = QVBoxLayout(host)
            rows_layout.setContentsMargins(0, 0, 0, 0)
            rows_layout.setSpacing(2)
            layout.addWidget(host)
            add_row = QPushButton(add_label, card)
            add_row.setObjectName("addUnifiedElectricityRow" if family == "electricity" else "addUnifiedHeatRow")
            add_row.clicked.connect(lambda _checked=False, _family=family: self._add_and_reveal_entry(self._add_unified_energy_row,
                kind="purchased_electricity" if _family == "electricity" else "purchased_heat"
            ))
            layout.addWidget(add_row, 0, Qt.AlignmentFlag.AlignLeft)
            parent_layout.addWidget(card)
            self._unified_energy_cards[family] = card
            self._unified_energy_rows_layouts[family] = rows_layout
            self._add_unified_energy_row(
                kind="purchased_electricity" if family == "electricity" else "purchased_heat"
            )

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
        if kind == "exported_electricity":
            row.geographic_level.setCurrentIndex(row.geographic_level.findData("全国"))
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
        row.ningxia_region.clicked.connect(lambda: self._choose_power_geography(row, "省级", "宁夏", "表3"))
        row.national_region.clicked.connect(lambda: self._choose_power_geography(row, "全国", None, "表1"))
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
                edit.textChanged.connect(lambda _text, _row=row: self._refresh_unified_energy_row_preview(_row))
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

    def _choose_power_geography(self, row, level, region, table):
        row.geographic_level.setCurrentIndex(row.geographic_level.findData(level))
        row.region.setCurrentIndex(row.region.findData(region))
        index = next((i for i in range(row.factor_selector.count())
                      if getattr(row.factor_selector.itemData(i), "table_number", None) == table
                      and getattr(row.factor_selector.itemData(i), "selectable", False)), 0)
        row.factor_selector.setCurrentIndex(index)

    def _energy_geographic_level_for_state(self, saved: Mapping[str, object]) -> str | None:
        stored_level = saved.get("geographic_level")
        if stored_level in {"全国", "区域", "省级"}:
            return str(stored_level)
        region = saved.get("region")
        if (not region and not saved.get("selected_factor_id") and not saved.get("factor_id")
                and saved.get("kind", "purchased_electricity") == "purchased_electricity"):
            return None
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
        level = row.geographic_level.currentData()
        try:
            period = self._period()
            queries = self._uat03_parameter_queries
            direction = "exported" if row.kind.currentData() == "exported_electricity" else "purchased"
            regions_by_level = queries.electricity_regions_by_level(period, direction=direction) if queries is not None else {}
        except (AttributeError, DomainValidationError, TypeError, ValueError):
            regions_by_level = {}
        choices = tuple(regions_by_level.get(level, ())) if level != "全国" else ()

        row.ningxia_region.setEnabled("宁夏" in regions_by_level.get("省级", ()))
        row.national_region.setEnabled("全国" in regions_by_level.get("全国", ()))
        blocker = QSignalBlocker(combo)
        combo.clear()
        if not level:
            combo.addItem("请选择购电地区", None)
        elif level == "全国":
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
        level = row.geographic_level.currentData()
        region = None if level == "全国" else row.region.currentData()
        try:
            period = self._period()
            queries = self._uat03_parameter_queries
            direction = "exported" if row.kind.currentData() == "exported_electricity" else "purchased"
            options = queries.electricity_catalog_options(level, region, period, direction=direction) if queries is not None and level else ()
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
            level = saved.get("geographic_level", "全国" if current == "exported_electricity" else None)
            row.geographic_level.setCurrentIndex(row.geographic_level.findData(level) if level else -1)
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
        row.amount.setPlaceholderText("填写电量" if is_electricity else "填写蒸汽质量")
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
        row.region_shortcuts.setVisible(kind == "purchased_electricity" and not manual)
        row.geographic_level_field.setVisible(needs_region and not manual)
        row.region_field.setVisible(needs_region and not manual)
        row.region_group.setVisible(needs_region and not manual)
        row.attribute_group.setVisible(show_attribute or (electricity and not output and (row.legacy_attribute is not None or row.legacy_acquisition_mode is not None)))
        show_factor_controls = needs_region
        row.factor_mode_field.setVisible(show_factor_controls)
        row.factor_selector_field.setVisible(show_factor_controls and not manual)
        chosen = row.factor_selector.currentData()
        factor = getattr(chosen, "factor", None)
        region_label = row.region.currentData() or row.geographic_level.currentData()
        row.factor_value.setText(
            f"当前因子：{region_label}　{factor_display(factor.value)} {_display_unit(factor.unit)}"
            if factor is not None else "尚未选择适用因子"
        )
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
        elif electricity and needs_region and manual:
            row.status.setText("请按本行的实际来源填写电力因子。")
        elif electricity and needs_region:
            level = row.geographic_level.currentData()
            region = row.region.currentData()
            if not level:
                row.status.setText("请选择购电地区。可选择宁夏、全国平均或其他适用地区。")
            elif level and level != "全国" and region is None:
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
                status += f" 国家因子库：{factor_display(factor.value)} {_display_unit(factor.unit)}。"
        row.status.setText(status)

    def _energy_source_is_enabled(self, source_id: str) -> bool:
        return source_id in self._source_statuses and _enum(
            self._source_statuses[source_id].currentData(), EmissionSourceStatus
        ) is EmissionSourceStatus.INVOLVED

    def _energy_electricity_parameter_unit(
        self, region: str | None, geographic_level: str | None = None
    ) -> tuple[str, str]:
        level = geographic_level or ("省级" if region else "全国")
        parameter_id = {
            "全国": NATIONAL_ELECTRICITY_PARAMETER_ID,
            "区域": REGIONAL_ELECTRICITY_PARAMETER_ID,
            "省级": PROVINCIAL_ELECTRICITY_PARAMETER_ID,
        }.get(level, NATIONAL_ELECTRICITY_PARAMETER_ID if region is None else PROVINCIAL_ELECTRICITY_PARAMETER_ID)
        for parameter in self.catalog_service.repository.list_parameters():
            if parameter.parameter_id == parameter_id:
                return parameter_id, str(getattr(parameter, "canonical_unit", getattr(parameter, "default_unit", "tCO2/MWh")))
        return parameter_id, "tCO2/MWh"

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

    def _source_progress_ids(self, group_id, source_ids):
        enabled = tuple(key for key in source_ids if self._source_is_enabled(key))
        if group_id not in {"electricity", "heat"}:
            return enabled
        # The switch enables both flows, even when the company only buys energy.
        # Only directions actually present in the editor are steps to fill.
        directions = {row.kind.currentData() for row in self._energy_family_rows.get(group_id, ())}
        return tuple(key for key in enabled
                     if ("exported_" if "-EXPORTED-" in key else "purchased_") + group_id in directions)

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
                detail = ""
                if self._known_source_errors.intersection(source_ids):
                    detail = "有错误"
                elif enabled_count:
                    relevant = self._source_progress_ids(group_id, source_ids)
                    filled = sum(self._source_cards[key].presentation_state is SourceCardPresentationState.COMPLETED
                                 for key in relevant)
                    detail = f"已填写 {filled}/{len(relevant)}" if relevant else "待录入"
                self.source_directory.set_state(group_id, state, detail)
            for header_switch in self._source_header_buttons.get(group_id, ()):
                header_switch.set_source_state(state)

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
        if row._legacy_custom_identity:
            return None
        text = row._committed_name
        if not text:
            return None
        return match_fuel_option(row._fuel_options, text)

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
            field_id, resolver=getattr(self.calculator, "parameter_resolver", None),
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
        parameter_id = parameter_id.lower()
        resolver = getattr(self.calculator, "parameter_resolver", None)
        if resolver is None:
            return None
        try:
            context = self._heat_resolution_context(energy_direction=energy_direction)
            if parameter_id in PROCESS_DEFAULTS:
                context = ParameterResolutionContext(
                    parameter_id=parameter_id, standard_id=STANDARD_ID, accounting_period=self._period(),
                    subject_id=PROCESS_DEFAULTS[parameter_id][1], parameter_type=ParameterType.PROCESS_DEFAULT_PARAMETER,
                )
            resolution = resolver.resolve(context)
        except (AttributeError, TypeError, ValueError, DomainValidationError):
            return None
        return resolution.recommended.factor if national_binding_for(resolver, resolution) is not None else None

    @staticmethod
    def _parameter_value_from_factor(factor: object, reason: str) -> ParameterValue:
        return ParameterValue(
            factor.parameter_id,
            factor.value,
            factor.unit,
            _parameter_source_kind(factor.value_type),
            factor.source_id,
            getattr(factor, "version", str(factor.factor_year)),
            factor.source_location,
            reason,
            factor.factor_id,
            factor.factor_year,
        )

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

    def _build_process_section(self, parent_layout: QVBoxLayout, title: str, prefix: str, fields: tuple[str, ...]) -> None:
        self._process_sections[prefix] = (title, fields)
        host = QWidget(self)
        host.setObjectName(f"{prefix}_instances")
        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(0, 0, 0, 0)
        self._process_rows_layout[prefix] = host_layout
        parent_layout.addWidget(host)
        buttons = QHBoxLayout()
        add_button = QPushButton("新增脱硫批次" if prefix == "fgd" else "新增烟气监测段" if prefix == "fume" else f"新增{title.split('（')[0]}", host)
        add_button.setObjectName(f"add_{prefix}_instance")
        add_button.clicked.connect(
            lambda _checked=False, _prefix=prefix: self._add_and_reveal_entry(self._add_process_row,
                _prefix, default_material_categories=True
            )
        )
        add_button.setVisible(True)  # Existing process creation belongs to its source list.
        buttons.addWidget(add_button)
        buttons.addStretch(1)
        parent_layout.addLayout(buttons)
        self._add_process_row(prefix, default_material_categories=True)

    def _build_business_field(self, parent: QWidget, prefix: str, field: str, instance_id: str, *, first: bool) -> QWidget:
        spec = get_field_spec(f"{prefix}.{field}")
        name = f"{prefix}_{field}" if first else f"{prefix}_{instance_id}_{field}"
        widget = create_typed_input(parent, spec, name)
        self._wire_dirty_tracking(widget)
        return widget

    def _add_process_row(
        self,
        prefix: str,
        *,
        instance_id: str | None = None,
        component_ids: tuple[str, ...] | None = None,
        material_ids: tuple[str, ...] | None = None,
        instance_name: str | None = None,
        default_material_categories: bool = True,
    ) -> dict[str, object]:
        if prefix not in self._process_rows_layout:
            return {}
        rows = self._process_rows[prefix]
        if instance_id is None:
            serial = self._process_row_serials[prefix]
            existing_ids = {str(row.get("instance_id", "")) for row in rows}
            while True:
                serial += 1
                instance_id = f"{prefix}-{serial}"
                if instance_id not in existing_ids:
                    break
            self._process_row_serials[prefix] = serial
        else:
            restored_serial = instance_id.rsplit("-", 1)
            if len(restored_serial) == 2 and restored_serial[0] == prefix and restored_serial[1].isdigit():
                self._process_row_serials[prefix] = max(self._process_row_serials[prefix], int(restored_serial[1]))
        first = not rows
        fields = self._process_sections[prefix][1]
        # Build off-tree, then attach the completed row once below. Otherwise
        # every nested field inherits and reparses the page stylesheet twice
        # while it is wrapped into its final disclosure layout.
        host = QWidget()
        host.setObjectName(f"{prefix}Instance{instance_id}")
        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(0, 8, 0, 8)
        title, _ = self._process_sections[prefix]
        display_title = "烟气监测段" if prefix == "fume" else title.split("（")[0]
        toolbar = QHBoxLayout()
        title_label = QLabel(f"{display_title} {len(rows) + 1}", host)
        toolbar.addWidget(title_label)
        toolbar.addStretch(1)
        factor_library = QPushButton("查看本行参数", host)
        factor_library.setObjectName(f"{prefix}FactorLibrary")
        toolbar.addWidget(factor_library)
        remove_button = QPushButton("删除本条", host)
        remove_button.setObjectName(f"remove_{prefix}_{instance_id}")
        remove_button.clicked.connect(lambda _checked=False, _prefix=prefix, _id=instance_id: self._remove_process_row(_prefix, _id))
        toolbar.addWidget(remove_button)
        host_layout.addLayout(toolbar)
        row: dict[str, object] = {
            "prefix": prefix,
            "instance_id": instance_id,
            "widget": host,
            "title": title_label,
            "display_title": display_title,
            "remove_button": remove_button,
            "fields": {},
            "components": [],
            "materials": [],
        }
        factor_library.clicked.connect(lambda: self._open_process_factor_library(factor_library, prefix, row))
        if prefix in _PROCESS_MATERIAL_ROLES:
            process_name = QLineEdit(instance_name or f"{display_title}{len(rows)+1}",host)
            process_name.setObjectName(f"{prefix}_{instance_id}_businessName")
            process_name.setPlaceholderText("工序名称")
            process_name.setAccessibleName("工序名称")
            process_name.setMaxLength(120)
            self._wire_dirty_tracking(process_name)
            toolbar.insertWidget(1,process_name,1)
            row["instance_name"] = process_name
        if prefix == "fgd":
            row.update({"facility_id": instance_id, "batch_id": uuid4().hex, "execution_version": "FGD_V2"})
            group_fields = QWidget(host)
            group_layout = QVBoxLayout(group_fields)
            group_layout.setContentsMargins(0, 0, 0, 0)
            name_row = QWidget(group_fields)
            name_layout = QHBoxLayout(name_row)
            name_layout.setContentsMargins(0, 0, 0, 0)
            name_layout.addWidget(QLabel("脱硫剂 / 批次名称", name_row))
            reagent_name = QLineEdit(name_row)
            reagent_name.setObjectName("fgdReagentNameInput" if first else f"fgd_{instance_id}_reagentName")
            reagent_name.setProperty("fieldSpecKey", "fgd.reagent_name")
            reagent_name.setPlaceholderText("填写本批次实际脱硫剂名称")
            reagent_name.setMaxLength(120)
            name_layout.addWidget(reagent_name, 1)
            self._wire_dirty_tracking(reagent_name)

            facility_selector = QComboBox(group_fields)
            facility_selector.setObjectName(f"fgd_{instance_id}_facility")
            seen_facilities = set()
            for index, existing in enumerate((*rows, row), 1):
                identifier = existing.get("facility_id")
                if identifier and identifier not in seen_facilities:
                    facility_selector.addItem(f"脱硫设施 {index}", identifier)
                    seen_facilities.add(identifier)
            facility_selector.setCurrentIndex(facility_selector.findData(row["facility_id"]))
            facility_selector.currentIndexChanged.connect(lambda _index, _row=row, _combo=facility_selector: _row.update(facility_id=_combo.currentData(), facility_name=_combo.currentText() or None) if not self._restoring_workspace else None)
            row["facility_selector"] = facility_selector
            self._wire_dirty_tracking(facility_selector)

            upgrade_button = QPushButton("确认采用脱硫批次输入", group_fields)
            upgrade_button.setObjectName(f"fgd_{instance_id}_upgrade")
            upgrade_button.clicked.connect(self._upgrade_fgd_rules)
            upgrade_button.hide()
            row["upgrade_button"] = upgrade_button
            group_layout.addWidget(upgrade_button)
            group_amount_row = QWidget(group_fields)
            amount_layout = QVBoxLayout(group_amount_row)
            amount_layout.setContentsMargins(0, 0, 0, 0)
            amount_layout.addWidget(QLabel("本批整剂净耗量（t）", group_amount_row))
            group_amount = create_typed_input(
                group_amount_row, get_field_spec("fgd.cal"),
                "fgdGroupAmountInput" if first else f"fgd_{instance_id}_groupAmount",
            )
            amount_layout.addWidget(group_amount, 1)
            self._wire_dirty_tracking(group_amount)
            # Retain legacy row containers for visibility and restore callers.
            name_row.hide()
            facility_fields = QWidget(group_fields)
            facility_grid = AdaptiveFieldLayout(facility_fields)
            facility_grid.set_cells([labeled_field("所属脱硫设施", facility_selector),
                labeled_field("脱硫剂 / 批次名称", reagent_name), group_amount_row])
            group_layout.addWidget(facility_fields)
            legacy_amount_notice = QLabel(
                "旧项目各碳酸盐组分保存了不同用量，已按原值保留；确认统一用量后可填写上方组用量。",
                group_fields,
            )
            legacy_amount_notice.setWordWrap(True)
            legacy_amount_notice.hide()
            group_layout.addWidget(legacy_amount_notice)
            host_layout.addWidget(group_fields)
            row["reagent_name"] = reagent_name
            row["group_amount"] = group_amount
            row["group_amount_row"] = group_amount_row
            row["legacy_amount_notice"] = legacy_amount_notice
            row["legacy_component_amounts"] = False
            group_amount.textChanged.connect(lambda _text, _row=row: self._on_fgd_group_amount_changed(_row))
            component_host = QWidget(host)
            component_layout = QVBoxLayout(component_host)
            component_layout.setContentsMargins(0, 0, 0, 0)
            host_layout.addWidget(component_host)
            row["component_host"] = component_host
            row["component_layout"] = component_layout
            add_component = QPushButton("为此脱硫剂添加组分", host)
            add_component.setObjectName(f"add_fgd_component_{instance_id}")
            add_component.clicked.connect(lambda _checked=False, _row=row: self._add_and_reveal_entry(self._add_fgd_component, _row))
            host_layout.addWidget(add_component, 0, Qt.AlignmentFlag.AlignLeft)
            for component_id in component_ids or ():
                self._add_fgd_component(row, component_id=component_id)
            if component_ids is None:
                self._add_fgd_component(row)
        else:
            field_groups = {
                "calcination": (("投入数据", ("gc", "wfc", "wvar")), ("产出数据", ("cc", "ucc", "du", "wfc_c", "wvar_c"))),
                "baking": (("投入数据", ("bpm", "bpmfc", "bg", "bgfc", "bpmvar", "bgvar")), ("产出数据", ("bwt", "bp", "bpfc"))),
                "graphitization": (("投入数据", ("gpm", "gpmfc", "gta", "gtafc", "gpmvar")), ("产出数据", ("gwt", "gp", "gpfc"))),
            }.get(prefix, (("活动数据", fields),))
            widgets: dict[str, QWidget] = {}
            if prefix == "fume":
                responsive_fields = ResponsiveFieldGrid(host)
                responsive_fields.setObjectName(f"{prefix}_{instance_id}_responsiveFields")
                for field in fields:
                    spec = get_field_spec(f"{prefix}.{field}")
                    edit = self._build_business_field(responsive_fields, prefix, field, instance_id, first=first)
                    widgets[field] = edit
                    if field != "duration":
                        responsive_fields.add_field(spec.label, edit)
                row["responsive_fields"] = responsive_fields
                row["duration_editor"] = widgets.get("duration")
                self._build_fume_segment_controls(row, host_layout, host)
                host_layout.addWidget(QLabel("本监测段参数", host))
                host_layout.addWidget(responsive_fields)
                host_layout.addWidget(row["coverage_note"])
            else:
                for group_name, group_fields in field_groups:
                    group = QWidget(host)
                    group_layout = QVBoxLayout(group)
                    group_layout.setContentsMargins(0, 0, 0, 0)
                    group_layout.addWidget(QLabel(group_name, group))
                    form_row = QWidget(group)
                    form = QFormLayout(form_row)
                    for field in group_fields:
                        spec = get_field_spec(f"{prefix}.{field}")
                        edit = self._build_business_field(form_row, prefix, field, instance_id, first=first)
                        widgets[field] = edit
                        form.addRow(spec.label, edit)
                    group_layout.addWidget(form_row)
                    host_layout.addWidget(group)
                    if prefix in _PROCESS_MATERIAL_ROLES:
                        # Kept hidden under their historical object names so old
                        # Workspace form_state_json values remain readable.
                        group.hide()
                        row.setdefault("legacy_field_groups", []).append(group)
            row["fields"] = widgets
            if prefix in _PROCESS_DEFAULT_PARAMETERS:
                controls_key = f"{prefix}@{instance_id}"
                self._build_material_controls(host_layout, prefix, instance_id=instance_id, controls_key=controls_key, first=first)
                row["controls_key"] = controls_key
            if prefix in _PROCESS_MATERIAL_ROLES:
                material_host = QWidget(host)
                material_layout = QVBoxLayout(material_host)
                material_layout.setContentsMargins(0, 0, 0, 0)
                material_header = QHBoxLayout()
                for label, stretch in (
                    ("物料类别", 2), ("物料名称", 2), ("数量（t）", 1),
                    ("固定碳含量（%）", 1), ("挥发分（%）", 1), ("", 0),
                ):
                    caption = QLabel(label, material_host)
                    caption.setWordWrap(True)
                    caption.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                    material_header.addWidget(caption, stretch if stretch else 0)
                while material_header.count():
                    material_header.takeAt(0).widget().deleteLater()
                material_rows_host = QWidget(material_host)
                material_rows_layout = QVBoxLayout(material_rows_host)
                material_rows_layout.setContentsMargins(0, 0, 0, 0)
                material_layout.addWidget(material_rows_host)
                summary = QLabel("软件汇总值：等待录入物料。", material_host)
                summary.setObjectName(f"{prefix}_{instance_id}_materialSummary")
                summary.setWordWrap(True)
                material_layout.addWidget(summary)
                add_material = QPushButton("为此工序添加物料", material_host)
                add_material.setObjectName(f"add_{prefix}_material_{instance_id}")
                add_material.clicked.connect(lambda _checked=False, _row=row: self._add_and_reveal_entry(self._add_material_line, _row))
                material_layout.addWidget(add_material, 0, Qt.AlignmentFlag.AlignLeft)
                host_layout.addWidget(material_host)
                row["materials_host"] = material_host
                row["materials_layout"] = material_rows_layout
                row["material_summary"] = summary
                for material_id in material_ids or ():
                    self._add_material_line(row, line_id=material_id)
                if not row["materials"]:
                    if default_material_categories and prefix in _PROCESS_MATERIAL_ROLES:
                        for category_index in _PROCESS_MATERIAL_DEFAULT_CATEGORY_INDICES[prefix]:
                            _label, role_value = _PROCESS_MATERIAL_ROLES[prefix][category_index]
                            self._add_material_line(
                                row,
                                role_value=role_value,
                                category_index=category_index,
                            )
                    elif material_ids is None:
                        self._add_material_line(row)
            flags: dict[str, QCheckBox] = {}
            if prefix in {"calcination", "baking"}:
                checkbox = BusinessCheckBox("高级检查：产品中的碳已在本过程重复计入", host)
                checkbox.setObjectName(f"{prefix}_carbonOutputIncludedInInput" if first else f"{prefix}_{instance_id}_carbonOutputIncludedInInput")
                advanced_check = QWidget(host)
                advanced_layout = QVBoxLayout(advanced_check)
                advanced_layout.setContentsMargins(0, 0, 0, 0)
                explanation = QLabel("防重复计碳：同一份产品碳不能在不同过程重复扣减。仅发现重复计入时才勾选；勾选后会阻断计算。", advanced_check)
                explanation.setWordWrap(True)
                advanced_layout.addWidget(explanation)
                advanced_layout.addWidget(checkbox)
                advanced_check.hide()
                advanced_button = QPushButton("检查产品碳是否重复计入", host)
                advanced_button.setCheckable(True)
                advanced_button.toggled.connect(advanced_check.setVisible)
                host_layout.addWidget(advanced_button, 0, Qt.AlignmentFlag.AlignLeft)
                host_layout.addWidget(advanced_check, 0, Qt.AlignmentFlag.AlignLeft)
                row["repeat_carbon_check"] = advanced_button
                advanced_check._disclosure_button = advanced_button
                flags["carbon_output_included_in_input"] = checkbox
                self._wire_dirty_tracking(checkbox)
            elif prefix == "graphitization":
                notice = QLabel("石墨化核算应剔除炉体炭质材料的氧化烧损。", host)
                notice.setWordWrap(True)
                host_layout.addWidget(notice)
                check = QPushButton("检查炉体氧化烧损", host)
                check.setCheckable(True)
                host_layout.addWidget(check, 0, Qt.AlignmentFlag.AlignLeft)
                checkbox = BusinessCheckBox("当前填报量含炉体氧化烧损，需修正后再计算", host)
                checkbox.setVisible(False)
                check.toggled.connect(checkbox.setVisible)
                checkbox.toggled.connect(lambda enabled: check.setChecked(True) if enabled else None)
                checkbox.setObjectName(f"{prefix}_furnaceLossIncluded" if first else f"{prefix}_{instance_id}_furnaceLossIncluded")
                host_layout.addWidget(checkbox)
                flags["furnace_loss_included"] = checkbox
                self._wire_dirty_tracking(checkbox)
            row["flags"] = flags
        if prefix in _PROCESS_MATERIAL_ROLES:
            legacy_editor = QWidget(host)
            legacy_layout = QVBoxLayout(legacy_editor)
            legacy_layout.setContentsMargins(0, 4, 0, 4)
            for group in row.get("legacy_field_groups", ()):
                host_layout.removeWidget(group)
                legacy_layout.addWidget(group)
                group.show()
            legacy_toggle = QPushButton("旧项目汇总值：查看／修改", host)
            legacy_toggle.setCheckable(True)
            legacy_editor._disclosure_button = legacy_toggle
            legacy_toggle.toggled.connect(legacy_editor.setVisible)
            legacy_toggle.setToolTip("保留旧汇总字段及原值；不生成物料或改写采用规则。")
            host_layout.addWidget(legacy_toggle, 0, Qt.AlignmentFlag.AlignLeft)
            host_layout.addWidget(legacy_editor)
            legacy_editor.hide()
            legacy_toggle.hide()
            row["legacy_editor"], row["legacy_toggle"] = legacy_editor, legacy_toggle
            row["legacy_values_seen"] = False
        remove_button.setText("删除此监测段" if prefix == "fume" else "删除此脱硫剂" if prefix == "fgd" else "删除此工序")
        frame_entry(host, title_label, remove_button, toolbar=toolbar)
        self._process_rows_layout[prefix].addWidget(host)
        rows.append(row)
        if prefix == "fume":
            self._rebuild_fume_choices()
        if prefix == "fgd":
            self._rebuild_fgd_facility_choices()
        remove_button.setVisible(len(rows) > 1)
        self._bind_process_aliases(prefix)
        self._refresh_repeat_delete_controls()
        self._refresh_source_cards()
        return row

    def _open_process_factor_library(self, focus: QWidget, prefix: str, row: dict[str, object]) -> None:
        conditions = {}
        if prefix in _PROCESS_MATERIAL_ROLES:
            materials = row["materials"]
            bases = {item["composition_basis"].currentData() for item in materials if item["mass"].text().strip()}
            if len(bases) == 1:
                conditions["composition_basis"] = next(iter(bases))
        elif prefix == "fume":
            for key in ("segment_start", "segment_end"):
                editor = row.get(key)
                if isinstance(editor, QLineEdit) and editor.isVisible():
                    conditions[key] = editor.text().strip()
        elif prefix == "fgd":
            components = [component for component in row["components"] if self._fgd_component_active(component)]
            if len(components) == 1:
                component = components[0]
                selector = component["carbonate_type"]
                conditions["carbonate_type"] = selector.property("confirmedName")
        self._open_factor_library(focus, activity=prefix, conditions=conditions)

    def _add_material_line(
        self,
        process_row: dict[str, object],
        *,
        line_id: str | None = None,
        role_value: MaterialRole | None = None,
        category_index: int | None = None,
    ) -> dict[str, object]:
        prefix = str(process_row.get("prefix", ""))
        if not prefix:
            return {}
        material_rows = process_row.get("materials")
        layout = process_row.get("materials_layout")
        parent = process_row.get("materials_host")
        if not isinstance(material_rows, list) or not isinstance(layout, QVBoxLayout) or not isinstance(parent, QWidget):
            return {}
        control_scope = f"{prefix}_{process_row['instance_id']}"
        used_ids = {str(item.get("line_id", "")) for item in material_rows if isinstance(item, dict)}
        line_id = line_id or uuid4().hex
        while line_id in used_ids:
            line_id = uuid4().hex

        container = QWidget(parent)
        container.setObjectName(f"{control_scope}_material_{line_id}")
        outer_layout = QVBoxLayout(container)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        main_row = QWidget(container)
        outer_layout.addWidget(main_row)
        row_layout = AdaptiveFieldLayout(main_row)
        row_layout.setContentsMargins(0, 2, 0, 2)
        row_layout.setSpacing(6)
        role = QComboBox(container)
        role.setObjectName(f"{control_scope}_materialRole_{line_id}")
        for label, value in _PROCESS_MATERIAL_ROLES[prefix]:
            role.addItem(label, value)
        default_role = role_value or _PROCESS_MATERIAL_DEFAULT_ROLE[prefix]
        if category_index is not None and 0 <= category_index < role.count():
            role.setCurrentIndex(category_index)
        else:
            role.setCurrentIndex(max(0, role.findData(default_role)))
        name = QLineEdit(container)
        name.setObjectName(f"{control_scope}_materialName_{line_id}")
        name.setPlaceholderText("如：煅烧石油焦")
        mass = QLineEdit(container)
        mass.setObjectName(f"{control_scope}_materialMass_{line_id}")
        mass.setPlaceholderText("数量")
        carbon = QLineEdit(container)
        carbon.setObjectName(f"{control_scope}_materialFixedCarbon_{line_id}")
        carbon.setPlaceholderText("固定碳")
        carbon_source = QComboBox(container)
        carbon_source.setObjectName(f"{control_scope}_materialFixedCarbonSource_{line_id}")
        self._populate_material_source_combo(carbon_source, "material.fixed_carbon")
        volatile = QLineEdit(container)
        volatile.setObjectName(f"{control_scope}_materialVolatile_{line_id}")
        volatile.setPlaceholderText("挥发分")
        volatile_source = QComboBox(container)
        volatile_source.setObjectName(f"{control_scope}_materialVolatileSource_{line_id}")
        self._populate_material_source_combo(volatile_source, "material.volatile_matter")
        for widget, label in (
            (role, "物料类别"), (name, "物料名称"), (mass, "物料数量（t）"),
            (carbon, "固定碳含量（%）"), (carbon_source, "固定碳数据来源"),
            (volatile, "挥发分（%）"), (volatile_source, "挥发分数据来源"),
        ):
            widget.setProperty("businessFieldLabel", label)
        remove = QPushButton("删除", container)
        remove.setObjectName(f"remove_{control_scope}_material_{line_id}")
        remove.clicked.connect(lambda _checked=False, _row=process_row, _id=line_id: self._remove_material_line(_row, _id))
        composition_controls = []
        for edit, source, field_id in ((carbon, carbon_source, "material.fixed_carbon"), (volatile, volatile_source, "material.volatile_matter")):
            cell = QWidget(container)
            cell_layout = QVBoxLayout(cell)
            cell_layout.setContentsMargins(0, 0, 0, 0)
            cell_layout.setSpacing(3)
            cell_layout.addWidget(edit)
            choices = SegmentedChoiceControl(source, parent=cell, values=tuple(source.itemData(i) for i in range(source.count())))
            choices.set_radio_style()
            cell_layout.addWidget(choices)
            composition_controls.append(cell)
        fields = (role, name, mass, composition_controls[0], composition_controls[1])
        titles = ("物料类别", "物料名称", "数量（t）", "固定碳含量（%）", "挥发分（%）")
        row_layout.set_cells([labeled_field(title, widget) for title, widget in zip(titles, fields)])
        actions = QHBoxLayout()
        material_caption = QLabel(f"物料 {len(material_rows) + 1}", container)
        actions.addWidget(material_caption)
        actions.addStretch(1)
        actions.addWidget(remove)
        outer_layout.insertLayout(0, actions)
        remove.setMaximumHeight(32)
        for widget in (*fields, remove):
            self._wire_dirty_tracking(widget)
        container.setStyleSheet("QWidget#" + container.objectName() + " {border-bottom:1px solid #DCE8F1;}")
        outer_layout.setContentsMargins(0, 8, 0, 12)
        self._wire_dirty_tracking(carbon_source)
        self._wire_dirty_tracking(volatile_source)
        for widget in (name, mass, carbon, volatile):
            widget.textChanged.connect(lambda *_args, _row=process_row: self._refresh_material_summary(_row))
        for widget in (role, carbon_source, volatile_source):
            widget.currentIndexChanged.connect(lambda *_args, _row=process_row: self._refresh_material_summary(_row))
        for source, edit in ((carbon_source, carbon), (volatile_source, volatile)):
            source.currentIndexChanged.connect(
                lambda _index, _source=source, _edit=edit: self._on_material_source_confirmed(_source, _edit)
            )
        conversion = QWidget(container)
        conversion.setObjectName(f"{control_scope}_materialConversion_{line_id}")
        conversion_form = AdaptiveFieldLayout(conversion, maximum_columns=2)
        conversion_form.setContentsMargins(0, 4, 0, 4)
        mass_basis = QComboBox(conversion)
        composition_basis = QComboBox(conversion)
        method = QComboBox(conversion)
        moisture = QLineEdit(conversion)
        for key, combo in (("MassBasis", mass_basis), ("CompositionBasis", composition_basis)):
            combo.setObjectName(f"{control_scope}_material{key}_{line_id}")
            combo.addItem("收到基", "RECEIVED")
            combo.addItem("干基", "DRY")
        method.setObjectName(f"{control_scope}_materialMethod_{line_id}")
        method.addItem("请选择换算方法", None)
        method.addItem("按收到基水分归一", "DRY_TO_RECEIVED_MOISTURE")
        moisture.setObjectName(f"{control_scope}_materialMoisture_{line_id}")
        moisture.setPlaceholderText("实际收到基水分，不自动填值")
        conversion_form.set_cells([labeled_field(label, control) for label, control in
            (("质量基准", mass_basis), ("含量基准", composition_basis),
             ("收到基水分（%）", moisture), ("换算方法", method))])
        conversion_button = QPushButton("数据基准与换算 +", container)
        conversion_button.setStyleSheet("QPushButton {border:2px solid transparent;background:transparent;color:#116FAE;text-align:left;padding:0px 0;} QPushButton:hover {background:#E6F4FB;} QPushButton:focus {border:2px solid #197CC2;}")
        conversion_button.setToolTip("展开数据基准与换算 +；仅查看不改变输入。")
        conversion_button.setCheckable(True)
        conversion._disclosure_button = conversion_button
        conversion_button.toggled.connect(conversion.setVisible)
        conversion_button.toggled.connect(lambda expanded: conversion_button.setText("数据基准与换算 −" if expanded else "数据基准与换算 +"))
        outer_layout.addWidget(conversion_button, 0, Qt.AlignmentFlag.AlignLeft)
        upgrade_button = QPushButton("采用当前材料规则", container)
        upgrade_button.setObjectName(f"{control_scope}_materialUpgrade_{line_id}")
        upgrade_button.clicked.connect(self._upgrade_material_rules)
        upgrade_button.setVisible(getattr(self, "_material_execution_version", "MATERIAL_V2") != "MATERIAL_V2")
        outer_layout.addWidget(upgrade_button)
        outer_layout.addWidget(conversion)
        conversion.hide()
        for control in (mass_basis, composition_basis, method, moisture):
            self._wire_dirty_tracking(control)
            signal = control.textChanged if isinstance(control, QLineEdit) else control.currentIndexChanged
            signal.connect(lambda *_args, _row=process_row: self._refresh_material_summary(_row))
        for source in (carbon_source, volatile_source):
            source.currentIndexChanged.connect(lambda *_args, _c=conversion, _a=carbon_source, _b=volatile_source:
                _c.setVisible(_a.currentData() == MaterialDataSource.CHEMICAL_CALCULATION or
                              _b.currentData() == MaterialDataSource.CHEMICAL_CALCULATION))
        for source, edit in ((carbon_source, carbon), (volatile_source, volatile)):
            source.setProperty("materialPreviousSource", getattr(source.currentData(), "value", source.currentData()))
            source.setProperty("materialDrafts", {})
        material = {
            "line_id": line_id,
            "title": material_caption,
            "mass_basis": mass_basis, "composition_basis": composition_basis,
            "moisture_received_percent": moisture, "conversion_method": method,
            "widget": container,
            "remove_button": remove,
            "role": role,
            "name": name,
            "mass": mass,
            "fixed_carbon": carbon,
            "fixed_carbon_source": carbon_source,
            "volatile_matter": volatile,
            "volatile_matter_source": volatile_source,
        }
        remove.setText("删除此物料")
        frame_entry(container, material_caption, remove, toolbar=actions, inner=True)
        layout.addWidget(container)
        material_rows.append(material)
        remove.setVisible(True)
        for edit in (mass, carbon, volatile):
            edit.setValidator(QDoubleValidator(-1.0e15, 1.0e15, 12, edit))
            validator = edit.validator()
            if isinstance(validator, QDoubleValidator):
                validator.setLocale(QLocale.c())
        self._refresh_material_summary(process_row)
        self._refresh_source_cards()
        return material

    def _upgrade_material_rules(self) -> None:
        if getattr(self, "_material_execution_version", "MATERIAL_V2") == "MATERIAL_V2":
            return
        answer = QMessageBox.question(self, "确认材料输入升级",
            "将启用煅烧各输出角色分别计碳及明确的收到基换算。原字段、单位、来源和物料身份保留；不会补默认值。"
            "尚未试算，不能据此确定排放差异。确认后原输入副本随项目保存，取消不改输入，也不生成记录。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        original = self._capture_form_state()
        original.pop("material_upgrade_original_state", None)
        self._material_upgrade_original_state = original
        self._material_execution_version = "MATERIAL_V2"
        for button in self.findChildren(QPushButton):
            if "_materialUpgrade_" in button.objectName():
                button.hide()
        self._mark_input_dirty()

    def _on_material_source_confirmed(self, source: QComboBox, edit: QLineEdit) -> None:
        current = getattr(source.currentData(), "value", source.currentData())
        previous = source.property("materialPreviousSource")
        if not self._restoring_workspace:
            drafts = dict(source.property("materialDrafts") or {})
            if previous is not None:
                drafts[previous] = edit.text()
            blocker = QSignalBlocker(edit)
            edit.setText(str(drafts.get(current, "")))
            del blocker
            source.setProperty("materialDrafts", drafts)
        source.setProperty("materialPreviousSource", current)

    @staticmethod
    def _populate_material_source_combo(combo: QComboBox, field_id: str) -> None:
        policy = parameter_source_policy(field_id, origin=InputOrigin.CUSTOM)
        if "MEASURED" in policy.allowed_sources:
            combo.addItem("实测值", MaterialDataSource.MEASURED)
        if "CALCULATED" in policy.allowed_sources:
            combo.addItem("计算值", MaterialDataSource.CHEMICAL_CALCULATION)
        combo.setCurrentIndex(0)

    def _remove_material_line(self, process_row: dict[str, object], line_id: str) -> None:
        materials = process_row.get("materials")
        if not isinstance(materials, list) or not materials:
            return
        for material in tuple(materials):
            if not isinstance(material, dict) or material.get("line_id") != line_id:
                continue
            widget = material.get("widget")
            if isinstance(widget, QWidget):
                widget.setParent(None)
                widget.deleteLater()
            materials.remove(material)
        for material in materials:
            button = material.get("remove_button") if isinstance(material, dict) else None
            if isinstance(button, QWidget):
                button.setVisible(True)
        self._refresh_material_summary(process_row)
        self._refresh_source_cards()

    def _material_inputs(self, process_row: dict[str, object]) -> tuple[MaterialInputLine, ...]:
        result: list[MaterialInputLine] = []
        material_rows = process_row.get("materials", [])
        if not isinstance(material_rows, list):
            return ()
        for row in material_rows:
            if not isinstance(row, dict):
                continue
            role = row.get("role")
            fixed_source = row.get("fixed_carbon_source")
            volatile_source = row.get("volatile_matter_source")
            if not isinstance(role, QComboBox) or not isinstance(fixed_source, QComboBox) or not isinstance(volatile_source, QComboBox):
                continue
            name = _value(row.get("name"))
            mass = _value(row.get("mass"))
            fixed_carbon = _value(row.get("fixed_carbon"))
            volatile_matter = _value(row.get("volatile_matter"))
            if not any((name, mass, fixed_carbon, volatile_matter)):
                continue
            result.append(MaterialInputLine(
                line_id=str(row.get("line_id", "")),
                role=_enum(role.currentData(), MaterialRole),
                name=name or "",
                mass_t=mass,
                fixed_carbon_percent=fixed_carbon,
                fixed_carbon_source=_enum(fixed_source.currentData(), MaterialDataSource),
                volatile_matter_percent=volatile_matter,
                volatile_matter_source=_enum(volatile_source.currentData(), MaterialDataSource),
                mass_basis=row["mass_basis"].currentData(),
                composition_basis=row["composition_basis"].currentData(),
                moisture_received_percent=_value(row["moisture_received_percent"]),
                conversion_method=row["conversion_method"].currentData(),
            ))
        return tuple(result)

    def _refresh_material_summary(self, process_row: dict[str, object]) -> None:
        summary = process_row.get("material_summary")
        if not isinstance(summary, QLabel):
            return
        prefix = str(process_row.get("prefix", ""))
        if not prefix:
            return
        materials = self._material_inputs(process_row)
        active = tuple(
            line for line in materials
            if any(value is not None and str(value).strip() for value in (
                line.name, line.mass_t, line.fixed_carbon_percent, line.volatile_matter_percent,
            ))
        )
        if not active:
            row_fields = process_row.get("fields", {})
            legacy = []
            if isinstance(row_fields, dict):
                for key, widget in row_fields.items():
                    if isinstance(widget, QLineEdit) and widget.text().strip():
                        try:
                            label = get_field_spec(f"{prefix}.{key}").label
                        except KeyError:
                            label = str(key)
                        legacy.append(f"{label}：{widget.text().strip()}")
            if legacy:
                summary.setText("旧项目汇总值（继续使用）：" + "；".join(legacy) + "。新增物料明细后将按明细自动汇总。")
            else:
                summary.setText("软件汇总值：等待录入物料。")
            return
        normalized = normalize_material_inputs(prefix, active, policy=self.calculator.policy)
        if normalized.problems:
            summary.setText("软件汇总值：请补齐或修正物料数量和成分数值。")
            return
        values = dict(normalized.values)
        policy = self.calculator.policy
        format_value = lambda value: self.calculator.policy.format_for_display(value, 2)
        if prefix == "calcination":
            text = (
                f"原料 {format_value(values['gc'])} t · 固定碳 {format_value(policy.multiply(values['wfc'], Decimal('100')))}% · 挥发分 {format_value(policy.multiply(values['wvar'], Decimal('100')))}%；"
                f"输出固定碳：煅后料 {format_value(values['output_carbon_cc'])} tC、欠烧料 {format_value(values['output_carbon_ucc'])} tC、粉尘 {format_value(values['output_carbon_du'])} tC"
            )
        elif prefix == "baking":
            text = (
                f"填充料 {format_value(values['bpm'])} t（固定碳 {format_value(policy.multiply(values['bpmfc'], Decimal('100')))}%、挥发分 {format_value(policy.multiply(values['bpmvar'], Decimal('100')))}%）；"
                f"待焙烧/炭化品 {format_value(values['bg'])} t（固定碳 {format_value(policy.multiply(values['bgfc'], Decimal('100')))}%、挥发分 {format_value(policy.multiply(values['bgvar'], Decimal('100')))}%）；"
                f"产品 {format_value(values['bp'])} t（固定碳 {format_value(policy.multiply(values['bpfc'], Decimal('100')))}%）；"
                f"粉尘/副产品碳 {format_value(values['bwt'])} tC"
            )
        else:
            text = (
                f"保温/电阻料 {format_value(values['gpm'])} t（固定碳 {format_value(policy.multiply(values['gpmfc'], Decimal('100')))}%、挥发分 {format_value(policy.multiply(values['gpmvar'], Decimal('100')))}%）；"
                f"待石墨化品 {format_value(values['gta'])} t（固定碳 {format_value(policy.multiply(values['gtafc'], Decimal('100')))}%）；"
                f"产品 {format_value(values['gp'])} t（固定碳 {format_value(policy.multiply(values['gpfc'], Decimal('100')))}%）；"
                f"粉尘/副产品碳 {format_value(values['gwt'])} tC"
            )
        summary.setText("物料汇总（仅供查看）：\n" + text.replace("；", "\n"))

    def _carbonate_options(self) -> tuple[object, ...]:
        queries = self._uat03_parameter_queries
        if queries is None:
            return ()
        try:
            return tuple(queries.carbonate_options(self._period()))
        except (AttributeError, DomainValidationError, KeyError, TypeError, ValueError):
            return ()

    def _carbonate_option_for_text(self, text: str):
        wanted = normalized_name(text)
        if not wanted:
            return None
        matches = []
        for option in self._carbonate_options():
            names = (str(getattr(option, "label", "")), *(getattr(option, "aliases", ()) or ()))
            if any(normalized_name(str(name)) == wanted for name in names):
                matches.append(option)
        return matches[0] if len(matches) == 1 else None

    def _populate_carbonate_selector(self, selector: NameSelector, *, text: str | None = None) -> None:
        previous = selector.currentText() if text is None else text
        legacy_custom = selector.property("legacyCustomIdentity") is True
        confirmed = selector.property("confirmedName")
        unconfirmed_draft = (
            isinstance(confirmed, str)
            and previous != "未选择碳酸盐种类"
            and normalized_name(previous) != normalized_name(confirmed)
        )
        blocker = QSignalBlocker(selector)
        self._mark_search_combo_input(selector)
        selector.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        selector.clear()
        selector.addItem("未选择碳酸盐种类", None)
        search_names = []
        for option in self._carbonate_options():
            canonical = str(option.label).strip()
            if not canonical:
                continue
            aliases = tuple(str(alias).strip() for alias in (getattr(option, "aliases", ()) or ()) if str(alias).strip())
            search_names.append((canonical, aliases))
            selector.addItem(chemical_label(canonical), option)
        selector.set_search_names(search_names)
        selector.setCurrentIndex(0)
        matched = None if legacy_custom or unconfirmed_draft else self._carbonate_option_for_text(previous)
        if matched is not None:
            index = next(
                (i for i in range(1, selector.count())
                 if getattr(selector.itemData(i), "subject_id", None) == matched.subject_id),
                -1,
            )
            if index >= 0:
                selector.setCurrentIndex(index)
                selector.restore_confirmation(chemical_label(str(matched.label)))
        elif previous and previous != "未选择碳酸盐种类":
            selector.setEditText(previous)
        selector.setPlaceholderText("搜索或输入碳酸盐名称/化学式")
        selector.lineEdit().setMaxLength(120)
        del blocker

    def _fgd_component_option(self, component: dict[str, object]):
        if component.get("legacy_custom_identity"):
            return None
        name = str(component.get("confirmed_name", ""))
        return self._carbonate_option_for_text(name)

    def _build_fume_segment_controls(self, row, layout, host):
        row["segment_id"] = uuid4().hex
        row["business_touched"] = False
        controls = QWidget(host)
        form = AdaptiveFieldLayout(controls, maximum_columns=2)
        segment_cells = []
        row["segment_controls"] = controls
        for key, label in (("source", "排放源实例"), ("boundary", "计量边界")):
            combo = QComboBox(controls)
            combo.setEditable(True)
            combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            combo.setObjectName(f"fume_{row['instance_id']}_{key}")
            combo.addItem(f"{label} {len(self._process_rows['fume'])+1}", uuid4().hex)
            combo.currentIndexChanged.connect(self._mark_input_dirty)
            combo.editTextChanged.connect(self._mark_input_dirty)
            combo.currentIndexChanged.connect(lambda _index, _row=row: _row.update(business_touched=True))
            combo.editTextChanged.connect(lambda _text, _row=row: _row.update(business_touched=True))
            combo.editTextChanged.connect(lambda text, _row=row, _key=key: self._sync_fume_identity_name(_row,_key,text))
            row[key+"_selector"] = combo
            segment_cells.append(labeled_field(label+"（同一实例请选择已有项）", combo))
        for key, label in (("segment_start", "监测开始"), ("segment_end", "监测结束（不含终点）")):
            edit = QLineEdit(controls)
            edit.setObjectName(f"fume_{row['instance_id']}_{key}")
            edit.setPlaceholderText("2026-01-01 08:00（整小时）")
            edit.setAccessibleName(label)
            self._wire_dirty_tracking(edit)
            row[key] = edit
            segment_cells.append(labeled_field(label, edit))
        unit = QComboBox(controls)
        unit.setObjectName(f"fume_{row['instance_id']}_durationUnit")
        unit.addItem("天", "d")
        unit.addItem("小时（推荐）", "h")
        unit.currentIndexChanged.connect(self._mark_input_dirty)
        row["duration_unit"] = unit
        duration = row.get("duration_editor")
        form.set_cells(segment_cells)
        note = QLabel("每条为一个监测段；真实起止须为整小时，分钟和秒为0，不自动截断。时长优先用小时填写，与区间一致；天值按小时转天规范化校验。报告期独立，有缺口只计算已覆盖部分。", controls)
        note.setWordWrap(True)
        layout.addWidget(controls)
        # The original editor is shared by V1 and V2. Only segment metadata and
        # its unit selector disappear for legacy input; never hide the V1 value.
        duration_host = QWidget(host)
        duration_form = AdaptiveFieldLayout(duration_host, maximum_columns=2)
        duration_field = labeled_field("本监测段时长", duration)
        row["duration_label"] = duration_field.findChild(QLabel)
        row["duration_unit_field"] = labeled_field("监测段时长单位", unit)
        duration_form.set_cells([duration_field, row["duration_unit_field"]])
        layout.addWidget(duration_host)
        row["coverage_note"] = note
        button = QPushButton("确认采用监测分段输入", host)
        button.setObjectName(f"fume_{row['instance_id']}_upgrade")
        button.clicked.connect(self._upgrade_fume_rules)
        button.setVisible(getattr(self, "_fume_execution_version", "FUME_V2") != "FUME_V2")
        row["upgrade_button"] = button
        layout.addWidget(button)
        legacy_notice = QLabel("旧烟气输入的时长按天保留，未保存监测区间，不能证明完整覆盖；确认升级后自行补齐真实区间。",host)
        legacy_notice.setWordWrap(True)
        legacy_notice.setVisible(getattr(self,"_fume_execution_version","FUME_V2") != "FUME_V2")
        row["legacy_notice"] = legacy_notice
        layout.addWidget(legacy_notice)
        self._refresh_fume_row_mode(row)
        # New row is not yet in _process_rows. Collect earlier choices explicitly.
        for key in ("source", "boundary"):
            combo = row[key+"_selector"]
            for other in self._process_rows.get("fume", ()):
                previous = other[key+"_selector"]
                if combo.findData(previous.currentData()) < 0:
                    combo.addItem(previous.currentText(), previous.currentData())

    def _refresh_fume_row_mode(self, row):
        legacy = getattr(self, "_fume_execution_version", "FUME_V2") != "FUME_V2"
        row["segment_controls"].setVisible(not legacy)
        row["duration_unit_field"].setVisible(not legacy)
        row["upgrade_button"].setVisible(legacy)
        row["legacy_notice"].setVisible(legacy)
        row["coverage_note"].setVisible(not legacy)
        caption = "时长（天）" if legacy else "本监测段时长"
        row["duration_label"].setText(caption)
        row["duration_editor"].setAccessibleName(caption)

    def _sync_fume_identity_name(self, row, key, text):
        owner = row.get(key+"_selector")
        identity = owner.currentData() if isinstance(owner,QComboBox) else None
        if not identity:
            return
        for other in self._process_rows.get("fume", ()):
            combo = other.get(key+"_selector")
            if not isinstance(combo,QComboBox):
                continue
            index = combo.findData(identity)
            if index < 0:
                continue
            cursor = combo.lineEdit().cursorPosition() if combo is owner and combo.lineEdit() else None
            with QSignalBlocker(combo):
                combo.setItemText(index,text)
                if combo.currentData() == identity:
                    combo.setEditText(text)
                if cursor is not None:
                    combo.lineEdit().setCursorPosition(cursor)

    def _rebuild_fume_choices(self):
        for key in ("source", "boundary"):
            rows = self._process_rows.get("fume", ())
            names = {row[key+"_selector"].currentData(): row[key+"_selector"].currentText() for row in rows}
            for row in rows:
                combo = row[key+"_selector"]
                identity, name = combo.currentData(), combo.currentText()
                with QSignalBlocker(combo):
                    combo.clear()
                    for value, label in names.items():
                        combo.addItem(label, value)
                    combo.setCurrentIndex(combo.findData(identity))
                    combo.setEditText(name)

    def _upgrade_fume_rules(self):
        answer = QMessageBox.question(self, "确认烟气输入升级",
            "将保留原项目输入副本并采用监测分段。请自行填写真实起止区间、源实例和计量边界；不会把报告期补作监测证据，不改历史记录。取消保持原输入。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        original = self._capture_form_state()
        original.pop("fume_upgrade_original_state", None)
        self._fume_upgrade_original_state = original
        self._fume_execution_version = "FUME_V2"
        for row in self._process_rows.get("fume", ()):
            self._refresh_fume_row_mode(row)
        self._mark_input_dirty()

    def _fume_segment_inputs(self):
        result = []
        for row in self._process_rows.get("fume", ()):
            # Preserve every business row; no filtering of invalid second segments.
            if not row.get("business_touched") and not any(edit.text().strip() for edit in row["fields"].values()) and not row["segment_start"].text().strip() and not row["segment_end"].text().strip():
                continue
            try:
                start = parse_fume_timestamp(row["segment_start"].text())
                end = parse_fume_timestamp(row["segment_end"].text())
            except DomainValidationError:
                raise
            except ValueError as exc:
                raise DomainValidationError("请填写本监测段真实开始和结束时间（年-月-日 时:00，整小时），不能使用报告期代填。") from exc
            source = row["source_selector"].currentData()
            boundary = row["boundary_selector"].currentData()
            if not source or not boundary or not row["source_selector"].currentText().strip() or not row["boundary_selector"].currentText().strip():
                raise DomainValidationError("请选择本监测段的真实排放源实例和计量边界。")
            measurement = self._process("fume", FumeIncinerationInput, row)
            duration = measurement.duration
            if duration is not None:
                duration = replace(duration, unit=row["duration_unit"].currentData())
            result.append(FumeMonitoringSegment(source,boundary,row["segment_id"],start,end,
                replace(measurement, instance_id=source,duration=duration, source_name=row["source_selector"].currentText(), boundary_name=row["boundary_selector"].currentText())))
        return tuple(result)

    def _upgrade_fgd_rules(self):
        answer = QMessageBox.question(self, "确认脱硫输入升级",
            "将明确设施、批次与组分身份，按本批整剂净耗量核算。原输入副本保留，不补缺省值、不改历史记录。"
            "旧组分用量不一致时，请先确认本批净耗量。取消保持原输入。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        if any(unit.get("legacy_component_amounts") for unit in self._process_rows.get("fgd", ())):
            QMessageBox.information(self, "请先确认用量", "旧组分用量不一致，请先核实并填写本批整剂净耗量。")
            return
        original = self._capture_form_state()
        original.pop("fgd_upgrade_original_state", None)
        self._fgd_upgrade_original_state = original
        for unit in self._process_rows.get("fgd", ()):
            if unit.get("execution_version") != "FGD_V2":
                unit.update(facility_id=uuid4().hex, batch_id=uuid4().hex, execution_version="FGD_V2")
                selector = unit["facility_selector"]
                selector.addItem(f"脱硫设施 {len(self._process_rows.get('fgd', ()))+1}", unit["facility_id"])
                selector.setCurrentIndex(selector.count()-1)
                unit["facility_name"] = selector.currentText() or None
                unit["upgrade_button"].hide()
        self._rebuild_fgd_facility_choices()
        self._mark_input_dirty()

    @staticmethod
    def _fgd_component_active(component):
        if component.get("business_touched"):
            return True
        name = component.get("carbonate_type")
        if isinstance(name, NameSelector) and name.currentText().strip() not in {"", "未选择碳酸盐种类"}:
            return True
        for field in ("i", "ef1", "tr", "cal", "factor_source_reference"):
            if field == "cal" and not component.get("unit", {}).get("legacy_component_amounts"):
                continue
            edit = component.get(field)
            mode = component.get(f"{field}_source")
            if isinstance(edit, QLineEdit) and edit.text().strip() and (
                field in {"cal", "factor_source_reference"} or not isinstance(mode, QComboBox) or mode.currentData() != "STANDARD_DEFAULT"
            ):
                return True
        return False

    def _fgd_resolution(self, component, field):
        unit = component.get("unit", {})
        count = sum(self._fgd_component_active(item) for item in unit.get("components", ()))
        option = self._fgd_component_option(component)
        return resolve_fgd_field(
            {"i": "fgd.ratio", "tr": "fgd.conversion", "ef1": "fgd.factor"}[field],
            resolver=self._parameter_resolver, origin=InputOrigin.CATALOG if option else InputOrigin.CUSTOM,
            carbonate_type=option.label if option else component.get("confirmed_name"),
            accounting_period=self._period(), component_count=max(1, count),
        )

    def _fgd_source_policy(self, component: dict[str, object], field: str):
        result = self._fgd_resolution(component, field)
        mode = component.get(f"{field}_source")
        return parameter_source_policy(
            {"i": "fgd.ratio", "tr": "fgd.conversion", "ef1": "fgd.factor"}[field],
            origin=InputOrigin.CATALOG if self._fgd_component_option(component) else InputOrigin.CUSTOM,
            resolved_context=result.context,
            business_source=mode.currentData() if isinstance(mode, QComboBox) else None,
        )

    def _refresh_fgd_batch(self, unit):
        if self._restoring_workspace or unit.get("refreshing"):
            return
        unit["refreshing"] = True
        try:
            for component in unit.get("components", ()):
                mode = component.get("i_source")
                if isinstance(mode, QComboBox) and mode.currentData() == "STANDARD_DEFAULT" and not self._fgd_ratio_default_allowed(component):
                    component.setdefault("source_drafts", {}).setdefault("i", {})["STANDARD_DEFAULT"] = component["i"].text()
                    blocker = QSignalBlocker(mode)
                    mode.setCurrentIndex(-1)
                    del blocker
                    component["i_source_mode"] = None
                    blocker = QSignalBlocker(component["i"])
                    component["i"].clear()
                    del blocker
                for field in ("i", "tr"):
                    self._refresh_fgd_ratio_control(component, field)
        finally:
            unit["refreshing"] = False

    def _fgd_ratio_default_allowed(self, component: dict[str, object], field: str = "i") -> bool:
        return "STANDARD_DEFAULT" in self._fgd_source_policy(component, field).allowed_sources

    def _set_fgd_ratio_default(self, component: dict[str, object], field: str) -> None:
        result = self._fgd_resolution(component, field)
        factor = result.factor
        default_text = format(self.calculator.policy.multiply(factor.value, 100), "f") if factor is not None else ""
        if "." in default_text:
            default_text = default_text.rstrip("0").rstrip(".")
        mode_combo = component.get(f"{field}_source")
        edit = component.get(field)
        if factor is None or not isinstance(mode_combo, QComboBox) or not isinstance(edit, QLineEdit):
            return
        blocker = QSignalBlocker(mode_combo)
        mode_combo.setCurrentIndex(mode_combo.findData("STANDARD_DEFAULT"))
        del blocker
        blocker = QSignalBlocker(edit)
        edit.setText(default_text)
        del blocker
        component[f"{field}_source_mode"] = "STANDARD_DEFAULT"
        edit.setReadOnly(True)

    def _refresh_fgd_factor_reference(self, component: dict[str, object]) -> None:
        reference = component.get("factor_source_reference")
        if not isinstance(reference, QWidget):
            return
        modes = [component.get("factor_mode")]
        modes.extend(component.get(f"{field}_source_mode") for field in ("i", "tr"))
        reference.setVisible(any(mode in {"CALC", "CALCULATED", "MEASURED", "USER_DEFINED"} for mode in modes))

    def _on_fgd_group_amount_changed(self, unit: dict[str, object]) -> None:
        if self._restoring_workspace:
            return
        self._set_fgd_legacy_amounts(unit, False)

    @staticmethod
    def _set_fgd_legacy_amounts(unit: dict[str, object], enabled: bool) -> None:
        unit["legacy_component_amounts"] = enabled
        amount_row = unit.get("group_amount_row")
        notice = unit.get("legacy_amount_notice")
        group_amount = unit.get("group_amount")
        if isinstance(amount_row, QWidget):
            amount_row.setVisible(True)
        if isinstance(notice, QWidget):
            notice.setVisible(enabled)
        for component in unit.get("components", []):
            if isinstance(component, dict):
                amount_row = component.get("legacy_amount_row")
                if isinstance(amount_row, QWidget):
                    amount_row.setVisible(enabled)
        if isinstance(group_amount, QWidget):
            group_amount.setEnabled(True)

    def _refresh_fgd_ratio_control(self, component: dict[str, object], field: str) -> None:
        edit = component.get(field)
        mode_combo = component.get(f"{field}_source")
        if not isinstance(edit, QLineEdit) or not isinstance(mode_combo, QComboBox):
            return
        mode = mode_combo.currentData()
        policy = self._fgd_source_policy(component, field)
        self._apply_source_policy(mode_combo, component["_widget"], policy)
        edit.setReadOnly(mode == "STANDARD_DEFAULT" or mode is not None and mode not in policy.allowed_sources)
        component[f"{field}_source_mode"] = mode

    def _on_fgd_ratio_mode_changed(self, component: dict[str, object], field: str) -> None:
        combo, edit = component[f"{field}_source"], component[field]
        mode = combo.currentData()
        if not self._restoring_workspace:
            component["business_touched"] = True
            previous = component.get(f"{field}_source_mode")
            drafts = component.setdefault("source_drafts", {}).setdefault(field, {})
            if previous is not None:
                drafts[previous] = edit.text()
            if mode == "STANDARD_DEFAULT" and self._fgd_ratio_default_allowed(component, field):
                self._set_fgd_ratio_default(component, field)
            elif previous != mode:
                blocker = QSignalBlocker(edit)
                edit.setText(str(drafts.get(mode, "")))
                del blocker
        component[f"{field}_source_mode"] = mode
        self._refresh_fgd_ratio_control(component, field)
        self._refresh_fgd_factor_reference(component)
        self._refresh_fgd_batch(component["unit"])

    def _on_fgd_carbonate_text_changed(self, component: dict[str, object], confirmed_name: str | None = None) -> None:
        if self._restoring_workspace:
            return
        selector = component.get("carbonate_type")
        factor_edit = component.get("ef1")
        factor_source = component.get("ef1_source")
        if not isinstance(selector, NameSelector) or not isinstance(factor_edit, QLineEdit) or not isinstance(factor_source, QComboBox):
            return
        entered = str(confirmed_name if confirmed_name is not None else selector.currentText()).strip()
        if entered == "未选择碳酸盐种类":
            entered = ""
        option = self._carbonate_option_for_text(entered) if entered else None
        if entered and normalized_name(entered) == normalized_name(str(component.get("confirmed_name", ""))):
            self._refresh_fgd_batch(component["unit"])
            return
        previous_name = str(component.get("confirmed_name", ""))
        identity_drafts = component.setdefault("identity_drafts", {})
        if previous_name:
            identity_drafts[previous_name] = {"drafts": component.get("source_drafts", {}),
                "values": {field: component[field].text() for field in ("i", "tr", "ef1")},
                "modes": {field: component[f"{field}_source"].currentData() for field in ("i", "tr", "ef1")}}
        component["source_drafts"] = {}
        component["confirmed_name"] = str(option.label) if option is not None else entered
        component["legacy_custom_identity"] = False
        selector.setProperty("legacyCustomIdentity", False)
        selector.setProperty("confirmedName", component["confirmed_name"])
        if option is not None:
            index = next(
                (i for i in range(1, selector.count())
                 if getattr(selector.itemData(i), "subject_id", None) == option.subject_id),
                -1,
            )
            if index >= 0:
                blocker = QSignalBlocker(selector)
                selector.setCurrentIndex(index)
                del blocker
            selector.restore_confirmation(chemical_label(str(option.label)))
            component["input_origin"] = InputOrigin.CATALOG
            blocker = QSignalBlocker(factor_source)
            factor_source.setCurrentIndex(factor_source.findData("STANDARD_DEFAULT"))
            del blocker
            blocker = QSignalBlocker(factor_edit)
            resolved_factor = self._fgd_resolution(component, "ef1").factor
            factor_edit.setText(str(resolved_factor.value) if resolved_factor is not None else "")
            del blocker
            component["factor_mode"] = "STANDARD_DEFAULT"
            component["catalog_factor_id"] = resolved_factor.factor_id if resolved_factor is not None else None
            factor_edit.setReadOnly(True)
            for field in ("i", "tr"):
                if self._fgd_ratio_default_allowed(component, field):
                    self._set_fgd_ratio_default(component, field)
                    self._refresh_fgd_ratio_control(component, field)
                else:
                    mode_combo = component.get(f"{field}_source")
                    edit = component.get(field)
                    if isinstance(mode_combo, QComboBox):
                        blocker = QSignalBlocker(mode_combo)
                        mode_combo.setCurrentIndex(mode_combo.findData("MEASURED"))
                        del blocker
                    if isinstance(edit, QLineEdit):
                        blocker = QSignalBlocker(edit)
                        edit.clear()
                        del blocker
                    component[f"{field}_source_mode"] = "MEASURED"
                    self._refresh_fgd_ratio_control(component, field)
        else:
            component["input_origin"] = InputOrigin.CUSTOM if entered else None
            selector.restore_confirmation(entered or "未选择碳酸盐种类")
            blocker = QSignalBlocker(factor_source)
            factor_source.setCurrentIndex(factor_source.findData("MEASURED"))
            del blocker
            blocker = QSignalBlocker(factor_edit)
            factor_edit.clear()
            del blocker
            component["factor_mode"] = "MEASURED"
            component["catalog_factor_id"] = None
            factor_edit.setReadOnly(False)
            for field in ("i", "tr"):
                mode_combo = component.get(f"{field}_source")
                edit = component.get(field)
                if self._fgd_ratio_default_allowed(component, field):
                    self._set_fgd_ratio_default(component, field)
                elif isinstance(mode_combo, QComboBox) and isinstance(edit, QLineEdit):
                    blocker = QSignalBlocker(mode_combo)
                    mode_combo.setCurrentIndex(mode_combo.findData("MEASURED"))
                    del blocker
                    edit.clear()
                    component[f"{field}_source_mode"] = "MEASURED"
                self._refresh_fgd_ratio_control(component, field)
        restored = identity_drafts.get(str(component.get("confirmed_name", "")))
        if restored:
            component["source_drafts"] = restored["drafts"]
            for field in ("i", "tr", "ef1"):
                combo, edit = component[f"{field}_source"], component[field]
                blocker = QSignalBlocker(combo)
                combo.setCurrentIndex(combo.findData(restored["modes"][field]))
                del blocker
                blocker = QSignalBlocker(edit)
                edit.setText(restored["values"][field])
                del blocker
                component["factor_mode" if field == "ef1" else f"{field}_source_mode"] = combo.currentData()
        self._apply_source_policy(factor_source, component["_widget"], self._fgd_source_policy(component, "ef1"))
        self._refresh_fgd_factor_reference(component)
        self._refresh_fgd_batch(component["unit"])

    def _on_fgd_factor_mode_changed(self, component: dict[str, object]) -> None:
        mode_combo = component.get("ef1_source")
        factor_edit = component.get("ef1")
        if not isinstance(mode_combo, QComboBox) or not isinstance(factor_edit, QLineEdit):
            return
        mode = mode_combo.currentData()
        if self._restoring_workspace:
            component["factor_mode"] = mode
            factor_edit.setReadOnly(mode == "STANDARD_DEFAULT")
            self._refresh_fgd_factor_reference(component)
            return
        previous = component.get("factor_mode")
        option = self._fgd_component_option(component)
        if mode == "STANDARD_DEFAULT":
            if option is None:
                blocker = QSignalBlocker(mode_combo)
                mode_combo.setCurrentIndex(-1)
                del blocker
                mode = None
            else:
                blocker = QSignalBlocker(factor_edit)
                resolved_factor = self._fgd_resolution(component, "ef1").factor
                factor_edit.setText(str(resolved_factor.value) if resolved_factor is not None else "")
                del blocker
                component["catalog_factor_id"] = resolved_factor.factor_id if resolved_factor is not None else None
                factor_edit.setReadOnly(True)
        else:
            if previous != mode and previous is not None:
                blocker = QSignalBlocker(factor_edit)
                factor_edit.clear()
                del blocker
            component["catalog_factor_id"] = None
            factor_edit.setReadOnly(False)
        component["factor_mode"] = mode
        self._refresh_fgd_factor_reference(component)

    def _on_fgd_factor_value_changed(self, component: dict[str, object]) -> None:
        if component.get("factor_mode") == "STANDARD_DEFAULT":
            return
        self._refresh_fgd_factor_reference(component)

    def _refresh_carbonate_options(self) -> None:
        for unit in self._process_rows.get("fgd", ()):
            for component in unit.get("components", ()):
                selector = component.get("carbonate_type") if isinstance(component, dict) else None
                if isinstance(selector, NameSelector):
                    self._populate_carbonate_selector(selector)

    def _add_fgd_component(self, unit: dict[str, object], *, component_id: str | None = None) -> dict[str, object]:
        component_id = component_id or uuid4().hex
        components = unit["components"]
        assert isinstance(components, list)
        first = not components and len(self._process_rows["fgd"]) == 0
        component_host = unit["component_host"]
        component_layout = unit["component_layout"]
        assert isinstance(component_host, QWidget) and isinstance(component_layout, QVBoxLayout)
        container = QWidget(component_host)
        container.setObjectName(f"fgdComponent{component_id}")
        outer = QVBoxLayout(container)
        outer.setContentsMargins(0, 4, 0, 4)
        outer.setSpacing(3)
        fields_host = QWidget(container)
        grid = AdaptiveFieldLayout(fields_host)
        component_cells = []
        widgets: dict[str, object] = {}
        field_labels = {
            "carbonate_type": "碳酸盐组分",
            "i": "碳酸盐含量（%）",
            "ef1": "排放因子（tCO₂/t）",
            "tr": "转化率（%）",
        }
        for column, field in enumerate(("carbonate_type", "i", "ef1", "tr")):
            label = QLabel(field_labels[field], container)
            label.setWordWrap(True)
            label.deleteLater()
            if field == "carbonate_type":
                selector = NameSelector(container)
                selector.setObjectName("fgdCarbonateTypeSelector" if first else f"fgd_{unit['instance_id']}_{component_id}_carbonateTypeSelector")
                selector.setProperty("fieldSpecKey", "fgd.ef1")
                selector.setProperty("legacyCustomIdentity", False)
                selector.setProperty("confirmedName", "")
                self._populate_carbonate_selector(selector, text="未选择碳酸盐种类")
                widgets[field] = selector
                self._wire_dirty_tracking(selector)
                component_cells.append(labeled_field(field_labels[field], selector))
            elif field in {"i", "tr"}:
                spec = get_field_spec(f"fgd.{field}")
                name = f"fgd_{field}" if first else f"fgd_{unit['instance_id']}_{component_id}_{field}"
                edit = create_typed_input(container, spec, name)
                edit.setPlaceholderText("含量" if field == "i" else "转化率")
                mode = QComboBox(container)
                mode.setObjectName(f"fgd_{unit['instance_id']}_{component_id}_{field}SourceMode")
                mode.addItem("缺省值", "STANDARD_DEFAULT")
                mode.addItem("计算值", "CALCULATED")
                mode.addItem("实测值", "MEASURED")
                legacy_index = mode.count()
                mode.addItem("历史填写来源（需确认）", "USER_DEFINED")
                mode.view().setRowHidden(legacy_index, True)
                for old_code in ("STD", "CALC", "CATALOG"):
                    mode.addItem(f"历史来源 {old_code}（需确认）", old_code)
                    mode.view().setRowHidden(mode.count() - 1, True)
                mode.setCurrentIndex(-1)
                cell = QWidget(container)
                cell_layout = QVBoxLayout(cell)
                cell_layout.setContentsMargins(0, 0, 0, 0)
                cell_layout.setSpacing(2)
                cell_layout.addWidget(edit)
                cell_layout.addWidget(SegmentedChoiceControl(
                    mode,
                    parent=cell,
                    values={"STANDARD_DEFAULT", "CALCULATED", "MEASURED"},
                ))
                widgets[field] = edit
                widgets[f"{field}_source"] = mode
                widgets[f"{field}_legacy_index"] = legacy_index
                self._wire_dirty_tracking(edit)
                self._wire_dirty_tracking(mode)
                component_cells.append(labeled_field(field_labels[field], cell))
            else:
                spec = get_field_spec(f"fgd.{field}")
                name = f"fgd_{field}" if first else f"fgd_{unit['instance_id']}_{component_id}_{field}"
                edit = create_typed_input(container, spec, name)
                if field == "ef1":
                    edit.setPlaceholderText("填写排放因子")
                    edit.setToolTip("匹配 C.2 时采用目录因子；未登记组分由使用者填写实测因子。")
                widgets[field] = edit
                self._wire_dirty_tracking(edit)
                cell = QWidget(container)
                cell_layout = QVBoxLayout(cell)
                cell_layout.setContentsMargins(0, 0, 0, 0)
                cell_layout.setSpacing(2)
                cell_layout.addWidget(edit)
                mode = QComboBox(cell)
                mode.setObjectName(f"fgd_{unit['instance_id']}_{component_id}_ef1SourceMode")
                mode.addItem("缺省值", "STANDARD_DEFAULT")
                mode.addItem("计算值", "CALCULATED")
                mode.addItem("实测值", "MEASURED")
                legacy_index = mode.count()
                mode.addItem("历史填写来源（需确认）", "USER_DEFINED")
                mode.view().setRowHidden(legacy_index, True)
                for old_code in ("STD", "CALC", "CATALOG"):
                    mode.addItem(f"历史来源 {old_code}（需确认）", old_code)
                    mode.view().setRowHidden(mode.count() - 1, True)
                mode.setCurrentIndex(-1)
                cell_layout.addWidget(SegmentedChoiceControl(
                    mode,
                    parent=cell,
                    values={"STANDARD_DEFAULT", "CALCULATED", "MEASURED"},
                ))
                widgets["ef1_source"] = mode
                widgets["ef1_legacy_index"] = legacy_index
                self._wire_dirty_tracking(mode)
                component_cells.append(labeled_field(field_labels[field], cell))
        grid.set_cells(component_cells)
        for control in fields_host.findChildren(SegmentedChoiceControl):
            control.set_radio_style()
        # Keep the old per-component amount controls for project compatibility.
        amount_spec = get_field_spec("fgd.cal")
        amount_name = f"fgd_cal" if first else f"fgd_{unit['instance_id']}_{component_id}_cal"
        old_amount = create_typed_input(container, amount_spec, amount_name)
        legacy_amount_row = QWidget(container)
        legacy_amount_layout = QHBoxLayout(legacy_amount_row)
        legacy_amount_layout.setContentsMargins(0, 0, 0, 0)
        legacy_amount_layout.addWidget(QLabel("旧项目组分用量（t）", legacy_amount_row))
        legacy_amount_layout.addWidget(old_amount, 1)
        legacy_amount_row.hide()
        self._wire_dirty_tracking(old_amount)
        widgets["cal"] = old_amount
        widgets["legacy_amount_row"] = legacy_amount_row
        outer.addWidget(fields_host)
        container.setStyleSheet("QWidget#" + container.objectName() + " {border-bottom:1px solid #DCE8F1;}")
        outer.addWidget(legacy_amount_row)
        footer = QHBoxLayout()
        source_ref = create_typed_input(container, get_field_spec("fgd.factor_source_reference"), "fgdFactorSourceReferenceInput" if first else f"fgd_{unit['instance_id']}_{component_id}_factorSourceReference")
        source_ref.setPlaceholderText("参数来源说明（选填）")
        widgets["factor_source_reference"] = source_ref
        self._wire_dirty_tracking(source_ref)
        source_ref.hide()
        footer.addWidget(source_ref, 1)
        remove = QPushButton("删除组分", container)
        remove.setObjectName(f"remove_fgd_component_{unit['instance_id']}_{component_id}")
        remove.clicked.connect(lambda _checked=False, _unit=unit, _id=component_id: self._remove_fgd_component(_unit, _id))
        footer.addWidget(remove, 0, Qt.AlignmentFlag.AlignRight)
        outer.addLayout(footer)
        component_title = QLabel(f"碳酸盐组分 {len(components) + 1}", container)
        remove.setText("删除此组分")
        frame_entry(container, component_title, remove, inner=True)
        widgets["title"] = component_title
        component_layout.addWidget(container)
        widgets["_widget"] = container
        widgets["remove_button"] = remove
        component_id_widget = QLineEdit(component_id, container)
        component_id_widget.hide()
        widgets["_component_id"] = component_id_widget
        widgets["component_id"] = component_id
        widgets["unit"] = unit
        widgets["factor_mode"] = None
        widgets["catalog_factor_id"] = None
        widgets["confirmed_name"] = ""
        widgets["legacy_custom_identity"] = False
        for field in ("i", "tr"):
            mode = widgets[f"{field}_source"]
            assert isinstance(mode, QComboBox)
            initial_mode = mode.currentData()
            widgets[f"{field}_source_mode"] = initial_mode
            mode.currentIndexChanged.connect(
                lambda _index, _component=widgets, _field=field: self._on_fgd_ratio_mode_changed(_component, _field)
            )
        selector = widgets["carbonate_type"]
        factor_edit = widgets["ef1"]
        factor_mode = widgets["ef1_source"]
        assert isinstance(selector, NameSelector) and isinstance(factor_edit, QLineEdit) and isinstance(factor_mode, QComboBox)
        selector.name_confirmed.connect(lambda text, _component=widgets: self._on_fgd_carbonate_text_changed(_component, text))
        factor_mode.currentIndexChanged.connect(lambda _index, _component=widgets: self._on_fgd_factor_mode_changed(_component))
        factor_edit.textChanged.connect(lambda _text, _component=widgets: self._on_fgd_factor_value_changed(_component))
        components.append(widgets)
        for field in ("i", "ef1", "tr"):
            widgets[field].textChanged.connect(lambda _text, _unit=unit: self._refresh_fgd_batch(_unit))
        if not self._restoring_workspace:
            for field in ("i", "tr"):
                if self._fgd_ratio_default_allowed(widgets, field):
                    self._set_fgd_ratio_default(widgets, field)
                else:
                    mode = widgets[f"{field}_source"]
                    blocker = QSignalBlocker(mode)
                    mode.setCurrentIndex(mode.findData("MEASURED"))
                    del blocker
            for sibling in components:
                for field in ("i", "tr"):
                    self._refresh_fgd_ratio_control(sibling, field)
        self._apply_source_policy(factor_mode, container, self._fgd_source_policy(widgets, "ef1"))
        self._refresh_fgd_factor_reference(widgets)
        self._set_fgd_legacy_amounts(unit, bool(unit.get("legacy_component_amounts")))
        for component_index, component in enumerate(components):
            remove_button = component.get("remove_button")
            if isinstance(remove_button, QWidget):
                remove_button.setVisible(component_index > 0)
        self._bind_process_aliases("fgd")
        return widgets

    def _remove_fgd_component(self, unit: dict[str, object], component_id: str) -> None:
        components = unit["components"]
        assert isinstance(components, list)
        if not components or components[0].get("component_id") == component_id:
            return
        for component in tuple(components):
            if component.get("component_id") == component_id:
                widget = component.get("_widget")
                if isinstance(widget, QWidget):
                    widget.setParent(None)
                    widget.deleteLater()
                components.remove(component)
        for component in components:
            for field in ("i", "tr"):
                self._refresh_fgd_ratio_control(component, field)
        self._refresh_fgd_batch(unit)
        self._refresh_repeat_delete_controls()
        self._refresh_source_cards()

    def _remove_process_row(self, prefix: str, instance_id: str) -> None:
        rows = self._process_rows[prefix]
        if not rows or str(rows[0].get("instance_id")) == instance_id:
            return
        for row in tuple(rows):
            if row.get("instance_id") == instance_id:
                widget = row.get("widget")
                if isinstance(widget, QWidget):
                    widget.setParent(None)
                    widget.deleteLater()
                rows.remove(row)
        if prefix == "fume":
            self._rebuild_fume_choices()
        if prefix == "fgd":
            self._rebuild_fgd_facility_choices()
        for index, row in enumerate(rows, start=1):
            title = row.get("title")
            display_title = row.get("display_title")
            if isinstance(title, QLabel) and isinstance(display_title, str):
                title.setText(f"{display_title} {index}")
        self._refresh_repeat_delete_controls()
        self._bind_process_aliases(prefix)
        self._refresh_source_cards()

    def _refresh_legacy_material_presentation(self, row) -> None:
        toggle, editor = row.get("legacy_toggle"), row.get("legacy_editor")
        if not isinstance(toggle, QPushButton) or not isinstance(editor, QWidget):
            return
        signature = tuple((key, field.text()) for key, field in row.get("fields", {}).items() if isinstance(field, QLineEdit))
        present = any(value.strip() for key, value in signature)
        if row.get("legacy_summary_signature") != signature:
            row["legacy_summary_signature"] = signature
            self._refresh_material_summary(row)
        toggle.setVisible(present)
        if present and not row.get("legacy_values_seen"):
            row["legacy_values_seen"] = True
            toggle.setChecked(True)
        elif not present:
            row["legacy_values_seen"] = False
            toggle.setChecked(False)

    def _refresh_entry_titles(self) -> None:
        def caption(label, text):
            if label.text() != text:
                label.setText(text)
            parent = label.parentWidget()
            host = parent.parentWidget() if parent is not None else None
            toggle = getattr(host, "_entry_toggle", None)
            if isinstance(toggle, QPushButton):
                toggle.setAccessibleName(text + "：展开或收起")
        for index, row in enumerate(self._fuel_rows, 1):
            caption(row.title_label, f"燃料 {index} · {row.fuel_type.currentText() or '待填写'}")
        for family, rows in self._energy_family_rows.items():
            for index, row in enumerate(rows, 1):
                label = "电力来源" if family == "electricity" else "热力来源"
                detail = row.attribute.currentText() if family == "electricity" and row.kind.currentData() == "purchased_electricity" else ""
                caption(row.title_label, f"{label} {index} · {row.kind.currentText()}" + (f" · {detail}" if detail else ""))
        for prefix, rows in self._process_rows.items():
            for index, row in enumerate(rows, 1):
                self._refresh_legacy_material_presentation(row)
                name = row.get("instance_name") or row.get("reagent_name")
                detail = name.text() if isinstance(name, QLineEdit) else ""
                if prefix == "fgd":
                    facility = row.get("facility_selector")
                    amount = row.get("group_amount")
                    facts = [detail, facility.currentText() if isinstance(facility, QComboBox) else "",
                             amount.text() + " t" if isinstance(amount, QLineEdit) and amount.text() else "",
                             str(len(row.get("components", ()))) + " 种组分"]
                    detail = " · ".join(value for value in facts if value)
                elif prefix == "fume":
                    facts = [row[key].currentText() for key in ("source_selector", "boundary_selector") if key in row]
                    facts += [row[key].text() for key in ("segment_start", "segment_end") if key in row and row[key].text()]
                    detail = " · ".join(facts)
                display_name = {"calcination": "煅烧工序", "baking": "焙烧工序", "graphitization": "石墨化工序", "fgd": "脱硫剂条目", "fume": "烟气监测段"}[prefix]
                # Process names already have their editable field in this header.
                if prefix in _PROCESS_MATERIAL_ROLES:
                    detail = ""
                caption(row["title"], f"{display_name} {index}" + (f" · {detail}" if detail else ""))
                for number, material in enumerate(row.get("materials", ()), 1):
                    title = material.get("title")
                    if isinstance(title, QLabel):
                        caption(title, f"{name.text() if isinstance(name, QLineEdit) and name.text() else row['display_title']} · 物料 {number} · {material['role'].currentText()} · {material['name'].text() or '待命名'}")
                for number, component in enumerate(row.get("components", ()), 1):
                    title = component.get("title")
                    if isinstance(title, QLabel):
                        caption(title, f"{name.text() if isinstance(name, QLineEdit) and name.text() else '脱硫剂条目 ' + str(index)} · 组分 {number} · {component['carbonate_type'].currentText()}")

    def _add_and_reveal_entry(self, create, *args, **kwargs):
        entry = create(*args, **kwargs)
        self._refresh_entry_titles()
        if entry is None and getattr(create, '__name__', '') == '_add_fuel_row':
            entry = self._fuel_rows[-1]
        widget = entry.get('widget') or entry.get('_widget') if isinstance(entry, dict) else entry
        if isinstance(widget, QWidget):
            self._scroll_to_widget(getattr(widget, '_entry_header', widget))
        return entry

    def _refresh_repeat_delete_controls(self) -> None:
        for index, row in enumerate(getattr(self, "_fuel_rows", ())):
            row.remove_button.setVisible(index > 0)
        for rows in getattr(self, "_energy_family_rows", {}).values():
            for index, row in enumerate(rows):
                row.remove_button.setVisible(index > 0)
        for rows in self._process_rows.values():
            for index, row in enumerate(rows):
                button = row.get("remove_button")
                if isinstance(button, QWidget):
                    button.setVisible(index > 0)
                materials = row.get("materials", [])
                components = row.get("components", [])
                if isinstance(components, list):
                    for component_index, component in enumerate(components):
                        remove = component.get("remove_button") if isinstance(component, dict) else None
                        if isinstance(remove, QWidget):
                            remove.setVisible(component_index > 0)

    def _bind_process_aliases(self, prefix: str) -> None:
        rows = self._process_rows[prefix]
        if not rows:
            return
        if prefix == "fgd":
            group_amount = rows[0].get("group_amount")
            components = rows[0].get("components", [])
            if isinstance(group_amount, QWidget):
                self._fields["fgd.cal"] = group_amount
            if components:
                for key in ("i", "ef1", "tr", "factor_source_reference"):
                    self._fields[f"fgd.{key}"] = components[0][key]  # type: ignore[index]
                self._carbonate_type_selector = components[0]["carbonate_type"]  # type: ignore[assignment,index]
            reagent_name = rows[0].get("reagent_name")
            if isinstance(reagent_name, QWidget):
                self._fields["fgd.reagent_name"] = reagent_name
            return
        fields = rows[0].get("fields", {})
        for key, widget in fields.items():  # type: ignore[union-attr]
            self._fields[f"{prefix}.{key}"] = widget

    def _wire_dirty_tracking(self, widget: QWidget) -> None:
        if widget.property("dirtyTracked"):
            return
        widget.setProperty("dirtyTracked", True)
        if isinstance(widget, NumericLineEdit):
            widget.defer_range_validation_to_domain()
        if isinstance(widget, QLineEdit):
            widget.textChanged.connect(self._mark_input_dirty)
            widget.textChanged.connect(lambda *_args: self._refresh_source_cards())
        elif isinstance(widget, QComboBox):
            widget.currentIndexChanged.connect(self._mark_input_dirty)
            widget.currentIndexChanged.connect(lambda *_args: self._refresh_source_cards())
            if widget.isEditable():
                widget.editTextChanged.connect(self._mark_input_dirty)
                widget.editTextChanged.connect(lambda *_args: self._refresh_source_cards())
        elif isinstance(widget, QSpinBox):
            widget.valueChanged.connect(self._mark_input_dirty)
            widget.valueChanged.connect(lambda *_args: self._refresh_source_cards())
        elif isinstance(widget, QCheckBox):
            widget.toggled.connect(self._mark_input_dirty)
            widget.toggled.connect(lambda *_args: self._refresh_source_cards())

    def _build_material_controls(self, parent_layout: QVBoxLayout, prefix: str, *, instance_id: str, controls_key: str, first: bool) -> None:
        """Build business-language basis controls with conditional expansion.

        The hidden widgets keep the existing Domain input contract and object
        names for compatibility.  Users see the standard received-basis
        summary by default; only a non-standard or inconsistent basis expands
        the conversion section.
        """

        suffix = "" if first else f"_{instance_id}"
        metadata = QWidget(self)
        metadata.setObjectName(f"{prefix}{suffix}_otherNecessaryData")
        metadata_layout = QVBoxLayout(metadata)
        metadata_layout.setContentsMargins(0, 8, 0, 0)
        summary_row = QHBoxLayout()
        basis_summary = QLabel("数据口径：收到基", metadata)
        basis_summary.setObjectName(f"{prefix}{suffix}_basisSummary")
        basis_summary.setWordWrap(True)
        summary_row.addWidget(basis_summary, 1)
        edit_button = QPushButton("修改", metadata)
        edit_button.setObjectName(f"{prefix}{suffix}_basisEditButton")
        edit_button.clicked.connect(lambda _checked=False, _key=controls_key: self._toggle_basis_editor(_key))
        summary_row.addWidget(edit_button)
        metadata_layout.addLayout(summary_row)

        default_parameter_id, _default_clause = _PROCESS_DEFAULT_PARAMETERS[prefix]
        default_factor = self._canonical_default_factor(default_parameter_id)
        default_summary = (
            f"挥发分折算系数：{default_factor.value}（国家因子库；按{_default_clause}用于本过程物料计算）"
            if default_factor is not None
            else "本期没有适用的已核验国家因子库挥发分折算系数。"
        )
        parameter_summary = QLabel(default_summary, metadata)
        parameter_summary.setObjectName(f"{prefix}{suffix}_parameterSummary")
        parameter_summary.setWordWrap(True)
        metadata_layout.addWidget(parameter_summary)

        basis_editor = QWidget(metadata)
        basis_editor.setObjectName(f"{prefix}{suffix}_basisAndConversionEditor")
        basis_editor_layout = QFormLayout(basis_editor)
        basis_editor_layout.setContentsMargins(0, 8, 0, 0)
        basis_editor_title = QLabel("数据口径与换算", basis_editor)
        basis_editor_title.setObjectName(f"{prefix}{suffix}_basisAndConversionTitle")
        basis_editor_title.setWordWrap(True)
        basis_editor_layout.addRow(basis_editor_title)

        basis_options = (
            (MaterialBasis.UNKNOWN, "未确认"),
            (MaterialBasis.RECEIVED, "收到基"),
            (MaterialBasis.DRY, "干燥基"),
            (MaterialBasis.OTHER_DOCUMENTED, "其他有证基准"),
        )
        mass_basis = create_typed_input(basis_editor, get_field_spec(f"{prefix}.mass_basis"), f"{prefix}{suffix}_massBasisSelector")
        composition_basis = create_typed_input(basis_editor, get_field_spec(f"{prefix}.composition_basis"), f"{prefix}{suffix}_compositionBasisSelector")
        normalized_basis = create_typed_input(basis_editor, get_field_spec(f"{prefix}.normalized_basis"), f"{prefix}{suffix}_normalizedBasisSelector")
        for combo in (mass_basis, composition_basis, normalized_basis):
            for value, label_text in basis_options:
                combo.addItem(label_text, value)
        basis_editor_layout.addRow("质量数据基准", mass_basis)
        basis_editor_layout.addRow("成分含量基准", composition_basis)

        component_options = (
            (MaterialComponentKind.UNKNOWN, "未确认"),
            (MaterialComponentKind.FIXED_CARBON, "固定碳"),
            (MaterialComponentKind.VOLATILE_MATTER, "挥发分"),
            (MaterialComponentKind.TOTAL_CARBON, "总碳（本字段不可直接采用）"),
        )
        fixed_carbon_component_kind = create_typed_input(
            basis_editor,
            get_field_spec(f"{prefix}.fixed_carbon_component_kind"),
            f"{prefix}{suffix}_fixedCarbonComponentKindSelector",
        )
        volatile_matter_component_kind = create_typed_input(
            basis_editor,
            get_field_spec(f"{prefix}.volatile_matter_component_kind"),
            f"{prefix}{suffix}_volatileMatterComponentKindSelector",
        )
        for combo in (fixed_carbon_component_kind, volatile_matter_component_kind):
            for value, label_text in component_options:
                combo.addItem(label_text, value)
        normalized_basis.setVisible(False)
        fixed_carbon_component_kind.setVisible(False)
        volatile_matter_component_kind.setVisible(False)

        automatic_component_summary = QLabel(
            "固定碳字段和挥发分字段由字段定义自动识别，不需要用户选择字段性质。",
            basis_editor,
        )
        automatic_component_summary.setObjectName(f"{prefix}{suffix}_automaticComponentSummary")
        automatic_component_summary.setWordWrap(True)
        basis_editor_layout.addRow("字段性质", automatic_component_summary)

        moisture_evidence = create_typed_input(
            basis_editor,
            get_field_spec(f"{prefix}.moisture_evidence"),
            f"{prefix}{suffix}_moistureEvidenceCheckBox",
        )
        moisture_evidence.setText("数据来源已记录")
        moisture_evidence.setObjectName(f"{prefix}{suffix}_moistureEvidenceCheckBox")
        conversion_evidence = create_typed_input(
            basis_editor,
            get_field_spec(f"{prefix}.conversion_evidence"),
            f"{prefix}{suffix}_conversionEvidenceCheckBox",
        )
        conversion_evidence.setText("录入数值已换算为收到基")
        conversion_evidence.setObjectName(f"{prefix}{suffix}_conversionEvidenceCheckBox")
        evidence_reference = create_typed_input(
            basis_editor,
            get_field_spec(f"{prefix}.evidence_reference"),
            f"{prefix}{suffix}_basisEvidenceReferenceInput",
            "报告/台账编号或来源说明（选填）",
        )
        basis_editor.setVisible(False)
        basis_warning = QLabel("", basis_editor)
        basis_warning.setObjectName(f"{prefix}{suffix}_basisWarning")
        basis_warning.setWordWrap(True)
        basis_editor_layout.addRow("提示", basis_warning)
        basis_editor_layout.addRow("数据来源", moisture_evidence)
        basis_editor_layout.addRow("换算状态", conversion_evidence)
        basis_editor_layout.addRow("报告/台账编号或来源说明", evidence_reference)

        professional_details = QLabel("", metadata)
        professional_details.setObjectName(f"{prefix}{suffix}_professionalDetails")
        professional_details.setWordWrap(True)
        metadata_layout.addWidget(basis_editor)
        metadata_layout.addWidget(professional_details)

        controls = {
            "mass_basis": mass_basis,
            "composition_basis": composition_basis,
            "normalized_basis": normalized_basis,
            "fixed_carbon_component_kind": fixed_carbon_component_kind,
            "volatile_matter_component_kind": volatile_matter_component_kind,
            "moisture_evidence": moisture_evidence,
            "conversion_evidence": conversion_evidence,
            "evidence_reference": evidence_reference,
            "basis_editor": basis_editor,
            "basis_summary": basis_summary,
            "basis_warning": basis_warning,
            "basis_edit_button": edit_button,
            "parameter_summary": parameter_summary,
            "professional_details": professional_details,
        }
        self._material_controls[controls_key] = controls
        if first:
            self._material_controls[prefix] = controls
        for widget in (mass_basis, composition_basis, moisture_evidence, conversion_evidence, evidence_reference):
            if isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(lambda _index, _key=controls_key: self._refresh_material_basis_display(_key))
            elif isinstance(widget, QCheckBox):
                widget.toggled.connect(lambda _checked, _key=controls_key: self._refresh_material_basis_display(_key))
            elif isinstance(widget, QLineEdit):
                widget.textChanged.connect(lambda _text, _key=controls_key: self._refresh_material_basis_display(_key))
            self._wire_dirty_tracking(widget)
        professional_details.hide()
        parent_layout.addWidget(metadata)
        metadata.hide()
        self._refresh_material_basis_display(controls_key)

    @staticmethod
    def _basis_label(value: MaterialBasis) -> str:
        return {
            MaterialBasis.UNKNOWN: "未确认",
            MaterialBasis.RECEIVED: "收到基",
            MaterialBasis.DRY: "干燥基",
            MaterialBasis.OTHER_DOCUMENTED: "其他有证基准",
        }[value]

    def _material_basis_value(
        self,
        controls: dict[str, QWidget],
        key: str,
        default: MaterialBasis,
    ) -> MaterialBasis:
        value = controls[key].currentData()  # type: ignore[union-attr]
        try:
            value = _enum(value, MaterialBasis)
        except (TypeError, ValueError):
            return default
        if value is MaterialBasis.UNKNOWN:
            return default
        return value

    def _material_component_value(
        self,
        controls: dict[str, QWidget],
        key: str,
        default: MaterialComponentKind,
    ) -> MaterialComponentKind:
        value = controls[key].currentData()  # type: ignore[union-attr]
        try:
            value = _enum(value, MaterialComponentKind)
        except (TypeError, ValueError):
            return default
        if value is MaterialComponentKind.UNKNOWN:
            return default
        return value

    def _toggle_basis_editor(self, controls_key: str) -> None:
        controls = self._material_controls[controls_key]
        editor = controls["basis_editor"]
        requires_expansion = self._basis_requires_expansion(controls_key)
        visible = not editor.isVisible() or requires_expansion
        if visible or not requires_expansion:
            editor.setVisible(visible)
        self._refresh_material_basis_display(controls_key)

    def _basis_requires_expansion(self, controls_key: str) -> bool:
        controls = self._material_controls[controls_key]
        mass = self._material_basis_value(controls, "mass_basis", MaterialBasis.RECEIVED)
        composition = self._material_basis_value(controls, "composition_basis", MaterialBasis.RECEIVED)
        return mass is not MaterialBasis.RECEIVED or composition is not MaterialBasis.RECEIVED or mass is not composition

    def _refresh_material_basis_display(self, controls_key: str) -> None:
        prefix = controls_key.split("@", 1)[0]
        controls = self._material_controls.get(controls_key)
        if controls is None:
            return
        mass = self._material_basis_value(controls, "mass_basis", MaterialBasis.RECEIVED)
        composition = self._material_basis_value(controls, "composition_basis", MaterialBasis.RECEIVED)
        mass_label = self._basis_label(mass)
        composition_label = self._basis_label(composition)
        if mass is MaterialBasis.RECEIVED and composition is MaterialBasis.RECEIVED:
            summary = "数据口径：收到基"
        elif mass is composition:
            summary = f"数据口径：{mass_label}（需要换算为收到基）"
        else:
            summary = f"数据口径：不一致（质量数据：{mass_label}；成分含量：{composition_label}）"
        controls["basis_summary"].setText(summary)  # type: ignore[union-attr]

        requires_expansion = self._basis_requires_expansion(controls_key)
        editor = controls["basis_editor"]
        if requires_expansion:
            editor.setVisible(True)
        controls["basis_edit_button"].setText("收起" if editor.isVisible() and not requires_expansion else "修改")  # type: ignore[union-attr]

        warning = ""
        if mass is not composition:
            warning = (
                f"数据基准不一致：质量数据使用“{mass_label}”，成分含量使用“{composition_label}”。"
                "请统一两者的计量基准，或在物料明细中填写换算所需的水分。"
            )
        elif mass is not MaterialBasis.RECEIVED:
            if not controls["conversion_evidence"].isChecked():  # type: ignore[union-attr]
                warning = "请核对录入值已换算为收到基，再确认换算状态。"
        elif editor.isVisible():
            warning = "默认按收到基计算。"
        controls["basis_warning"].setText(warning)  # type: ignore[union-attr]

        field_names = {
            "calcination": ("gc", "wfc", "cc", "ucc", "du", "wfc_c", "wvar", "wvar_c"),
            "baking": ("bpm", "bpmfc", "bg", "bgfc", "bwt", "bp", "bpfc", "bpmvar", "bgvar"),
            "graphitization": ("gpm", "gpmfc", "gta", "gtafc", "gwt", "gp", "gpfc", "gpmvar"),
        }[prefix]
        parameter_id, default_clause = _PROCESS_DEFAULT_PARAMETERS[prefix]
        default_factor = self._canonical_default_factor(parameter_id)
        detail_lines = [
            "专业详情（只读）",
            f"数据基准转换：质量数据 {mass_label}；成分含量 {composition_label}；内部归一目标：收到基。",
            "固定碳字段性质：固定碳（由字段定义自动确定）。",
            "挥发分字段性质：挥发分（由字段定义自动确定）。",
            (
                f"国家因子库采用值：{default_factor.value}（比例）；参数 ID：{parameter_id}；"
                f"标准条款：{default_clause}；参数来源：{default_factor.source_id}；"
                f"版本：{default_factor.factor_year}；定位：{default_factor.source_location}。"
                if default_factor is not None
                else f"本期缺少适用的国家因子库挥发分折算系数；标准条款：{default_clause}。"
            ),
        ]
        for field in field_names:
            spec = get_field_spec(f"{prefix}.{field}")
            symbol = spec.standard_symbol or "未单列符号"
            detail_lines.append(
                f"{spec.display_name}（{symbol}）：标准条款 {spec.standard_clause}；来源定位：{spec.source_location}。"
            )
        controls["professional_details"].setText("\n".join(detail_lines))  # type: ignore[union-attr]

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
        parent_layout.addWidget(QLabel("购入热力", self))
        self.heat_rows_host = QWidget(self)
        self.heat_rows_layout = QVBoxLayout(self.heat_rows_host)
        self.heat_rows_layout.setContentsMargins(0, 0, 0, 0)
        row = self._create_heat_row("heat", first=True, line_id="heat-1")
        self.heat_rows_layout.addWidget(row["widget"])
        parent_layout.addWidget(self.heat_rows_host)
        self._heat_rows["heat"].append(row)
        self._bind_heat_aliases("heat")
        self.heat_measured_factor = row["measured"]
        self.heat_factor_source_reference = row["source"]
        add_button = QPushButton("新增购入热力来源", self)
        add_button.setObjectName("addPurchasedHeatButton")
        add_button.clicked.connect(lambda: self._add_heat_row("heat"))
        parent_layout.addWidget(add_button)
        self._build_legacy_heat_parameter_controls("heat", row["widget"])
        row["factor"] = self.heat_factor_selector
        row["reason"] = self.heat_factor_selection_reason
        self._populate_heat_factor_selector()

    def _build_output_heat_section(self, parent_layout: QVBoxLayout) -> None:
        parent_layout.addWidget(QLabel("输出热力（从间接排放中抵扣）", self))
        self.exported_heat_rows_host = QWidget(self)
        self.exported_heat_rows_layout = QVBoxLayout(self.exported_heat_rows_host)
        self.exported_heat_rows_layout.setContentsMargins(0, 0, 0, 0)
        row = self._create_heat_row("exported_heat", first=True, line_id="exported-heat-1")
        self.exported_heat_rows_layout.addWidget(row["widget"])
        parent_layout.addWidget(self.exported_heat_rows_host)
        self._heat_rows["exported_heat"].append(row)
        self._bind_heat_aliases("exported_heat")
        self.exported_heat_measured_factor = row["measured"]
        self.exported_heat_factor_source_reference = row["source"]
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
        default_factor = self._canonical_default_factor(
            "heat_emission_factor_default", energy_direction="exported_heat" if prefix == "exported_heat" else "purchased_heat",
        )
        factor_value = getattr(default_factor, "value", None)
        displayed_factor = factor_display(factor_value) if factor_value is not None else "暂无"
        factor_mode.addItem(f"国家因子库缺省值（{displayed_factor} tCO₂/GJ）", HeatFactorMode.STANDARD_DEFAULT)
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
        self._refresh_heat_factor_default_labels()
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

    def _refresh_heat_factor_default_labels(self) -> None:
        for prefix, rows in self._heat_rows.items():
            factor = self._canonical_default_factor(
                "heat_emission_factor_default", energy_direction="exported_heat" if prefix == "exported_heat" else "purchased_heat",
            )
            value = getattr(factor, "value", None)
            display = f"{factor_display(value)} tCO₂/GJ" if value is not None else "暂无适用值"
            label = f"国家因子库缺省值（{display}）"
            for row in rows:
                selector = row.get("factor_mode")
                if not isinstance(selector, QComboBox):
                    continue
                index = selector.findData(HeatFactorMode.STANDARD_DEFAULT)
                if index >= 0:
                    selector.setItemText(index, label)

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
                if instance_id and re.search(rf"(?<![a-zA-Z0-9]){re.escape(instance_id)}(?![a-zA-Z0-9])", field_id):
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
            active_rows = [
                row for row in self._energy_family_rows.get("heat", ())
                if row.kind.currentData() == "purchased_heat"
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
            active_rows = [
                row for row in self._energy_family_rows.get("heat", ())
                if row.kind.currentData() == "exported_heat"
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
        process_sources = (
            ("calcination", "CAR-SRC-CALCINATION-001"), ("baking", "CAR-SRC-BAKING-001"),
            ("graphitization", "CAR-SRC-GRAPHITIZATION-001"),
        )
        process_count = sum(len(self._process_rows.get(prefix, ())) for prefix, source in process_sources
                            if self._source_is_enabled(source))
        for prefix in ("calcination", "baking"):
            for row in self._process_rows.get(prefix, ()):
                toggle = row.get("repeat_carbon_check")
                if toggle is None:
                    continue
                flagged = row["flags"]["carbon_output_included_in_input"].isChecked()
                if flagged:
                    toggle.setChecked(True)
                elif process_count < 2:
                    toggle.setChecked(False)
                toggle.setVisible(process_count >= 2 or flagged)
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
        errors, reminders = self._validation_count_override or (0, 0)
        relevant = [key for group, _label, sources in self._source_toggle_groups
                    for key in self._source_progress_ids(group, sources)]
        completed = sum(self._source_cards[key].presentation_state is SourceCardPresentationState.COMPLETED
                        for key in relevant)
        self.workflow_progress.setText("　 · 　".join((
            "基本信息：" + ("边界已确认" if self.boundary_confirmed.isChecked() else "待核对边界"),
            f"排放源：已填写 {completed}/{len(relevant)}" if relevant else "排放源：尚未启用",
            "参数确认：" + ("已采用" if self._calculation_has_result else "待核对"),
            "计算核对：" + (f"{errors} 项错误" if errors else "已生成记录" if self._calculation_has_result else "待计算"),
            "报告：" + ("可导出" if self.export_report_button.isEnabled() else "待生成"),
        )))
        self.confirmed_source_count.setText(f"已确认排放源：{confirmed}")
        checked = self._validation_count_override is not None
        self.error_count.setText(f"错误：{errors}" if checked else "错误：待检查")
        self.reminder_count.setText(f"提醒：{reminders}" if checked else "提醒：待检查")
        self.error_count.setEnabled(bool(errors))
        self.reminder_count.setEnabled(bool(reminders))
        if errors:
            self.calculation_status_hint.setText(f"未完成：请修正{errors}项问题。点击问题可定位到输入项。")
        elif reminders:
            self.calculation_status_hint.setText(
                f"已生成核算记录，含{reminders}项非致命提醒。"
                if self._calculation_has_result else "仍有待确认或未完成的排放源；可继续填写后计算。"
            )
        elif checked and not self._calculation_has_result:
            self.calculation_status_hint.setText("输入检查已完成，可生成正式记录。")
        elif self._stale_result_notice:
            self.calculation_status_hint.setText("输入已修改，原核算结果已过期；请重新计算，新记录不会覆盖旧记录。")
        elif self._calculation_has_result:
            self.calculation_status_hint.setText("结果已生成；如修改输入，请重新计算以形成新的记录。")
        else:
            self.calculation_status_hint.setText("计算通过后自动新增正式记录。")

    @staticmethod
    def _fuel_parameter(
        *, row: _FuelRow, source: QComboBox, edit: QLineEdit, suffix: str,
        unit: str, factor: object | None, value: str | Decimal | None,
        source_kind: str | None = None,
    ) -> ParameterValue | None:
        source_kind = source_kind if source_kind is not None else source.currentData()
        if source_kind == "STANDARD_DEFAULT":
            if factor is not None:
                try:
                    consistent = value is not None and Decimal(str(value)) == Decimal(str(factor.value))
                except (InvalidOperation, TypeError, ValueError):
                    consistent = False
                if not consistent:
                    name = {"lhv": "低位发热量", "carbon": "单位热值含碳量", "oxidation": "碳氧化率"}.get(suffix, suffix)
                    raise DomainValidationError(
                        f"燃料“{row._committed_name}”保存的{name}与当前缺省值不一致；"
                        "请重新确认燃料以采用当前缺省值，或选择真实的计算值/实测值来源。原保存值仍保留。"
                    )
            reason = row._default_selection_reasons.get(suffix) or (
                "采用当前核算期适用的低位发热量。" if suffix == "lhv"
                else "采用当前核算期适用的国家因子库燃料参数。"
            )
            return CarbonMaterialAccountingPage._parameter_value_from_factor(factor, reason) if factor is not None else None
        if source_kind not in {"CALCULATED", "MEASURED", "USER_DEFINED"} or value is None:
            return None
        reference = row.source_reference.text().strip()
        kind = {
            "CALCULATED": ParameterSourceKind.CALCULATED,
            "MEASURED": ParameterSourceKind.MEASURED,
            "USER_DEFINED": ParameterSourceKind.USER_DEFINED,
        }[str(source_kind)]
        source_name = {
            ParameterSourceKind.CALCULATED: "计算依据",
            ParameterSourceKind.MEASURED: "实测/检测资料",
            ParameterSourceKind.USER_DEFINED: "用户指定来源",
        }[kind]
        evidence_ref_ids = (
            (f"evidence.factor.{row.internal_id.text().strip()}.oxidation",)
            if suffix == "oxidation" and kind is ParameterSourceKind.MEASURED and reference
            else ()
        )
        return ParameterValue(
            parameter_id=f"enterprise_fuel_{row.row_key}_{suffix}",
            value=value,
            unit=unit,
            source_kind=kind,
            source_id=None,
            source_version=None,
            source_location=f"{source_name}：{reference}" if reference else None,
            selection_reason=f"用户选择{source_name}参数；来源编号：{reference or '未提供'}。",
            evidence_ref_ids=evidence_ref_ids,
        )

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
            carbon_source = row.direct_carbon_source if direct else row.carbon_source
            carbon_value_num = carbon_edit.text().strip() or None
            oxidation_value_num = _ui_value("fuel_oxidation", row.oxidation)
            carbon_unit = FUEL_QUANTITIES[path.value].direct_carbon_unit if direct else "tC/GJ"
            lhv_value = self._fuel_parameter(
                row=row, source=row.lhv_source, edit=row.lower_heating_value,
                suffix="lhv", unit=lhv_unit, factor=lhv_factor, value=lhv_value_num,
                source_kind=self._fuel_source_mode(row, "lhv"),
            ) if not direct and path is not FuelPath.HEAT else None
            carbon_value = self._fuel_parameter(
                row=row, source=carbon_source, edit=carbon_edit,
                suffix="direct_carbon" if direct else "carbon",
                unit=carbon_unit,
                factor=None if direct else carbon_factor,
                value=carbon_value_num,
                source_kind=self._fuel_source_mode(row, "direct_carbon" if direct else "carbon"),
            )
            oxidation_value = self._fuel_parameter(
                row=row, source=row.oxidation_source, edit=row.oxidation,
                suffix="oxidation", unit="ratio", factor=oxidation_factor,
                value=Decimal(str(oxidation_value_num)) if oxidation_value_num is not None else None,
                source_kind=self._fuel_source_mode(row, "oxidation"),
            )
            selected_option = self._fuel_option_for_row(row)
            visible_name = row.fuel_type.currentText().strip()
            legacy_name = row.custom_name.text().strip()
            if selected_option is None:
                fuel_type = FuelType.OTHER if visible_name or legacy_name else None
                fuel_label = visible_name or legacy_name or None
            else:
                fuel_type = selected_option.fuel_type
                fuel_label = selected_option.label if fuel_type is None else None
            fuels.append(FuelInput(
                fuel_id=row.internal_id.text().strip() or f"fuel-{row.row_key}",
                path=path,
                activity=activity or None,
                carbon_content=carbon_value,
                oxidation_rate=oxidation_value,
                lower_heating_value=lhv_value,
                fuel_type=fuel_type,
                fuel_label=fuel_label,
                origin=InputOrigin.CATALOG if selected_option else InputOrigin.CUSTOM,
                catalog_subject_id=selected_option.subject_id if selected_option else None,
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
                if factor_mode == "STANDARD_DEFAULT":
                    actual_factor = self._fgd_resolution(component, "ef1").factor
                    if option is None or actual_factor is None:
                        raise DomainValidationError(
                            "已保存的脱硫剂标准排放因子无法匹配当前目录项；请重新选择碳酸盐目录项，"
                            "或确认适用的实测来源并填写。"
                        )
                    if component.get("catalog_factor_id") != actual_factor.factor_id:
                        raise DomainValidationError(
                            "已保存的脱硫剂标准排放因子目录身份与当前目录项不一致；请重新选择碳酸盐目录项，"
                            "或确认适用的实测来源并填写。"
                        )
                    current_factor_value = Decimal(str(actual_factor.value))
                    if ef_text is not None and Decimal(str(ef_text)) != current_factor_value:
                        raise DomainValidationError(
                            f"脱硫剂碳酸盐标准排放因子保存值 {ef_text} tCO₂/t 与当前目录值 "
                            f"{current_factor_value} tCO₂/t 不一致；请重新选择碳酸盐目录项确认，"
                            "或确认适用的实测来源并填写。"
                        )
                    factor_value = self._parameter_value_from_factor(actual_factor, "按同次Resolver核验的精确C.2来源采用。")
                elif factor_mode in {"CALCULATED", "MEASURED", "USER_DEFINED"} and ef_text is not None:
                    source_kind = {
                        "MEASURED": ParameterSourceKind.MEASURED,
                        "USER_DEFINED": ParameterSourceKind.USER_DEFINED,
                        "CALCULATED": ParameterSourceKind.CALCULATED,
                    }.get(str(factor_mode), ParameterSourceKind.USER_DEFINED)
                    factor_value = ParameterValue(
                        parameter_id="fgd_carbonate_emission_factor_user",
                        value=ef_text,
                        unit="tCO2/t",
                        source_kind=source_kind,
                        source_id=None,
                        source_version=None,
                        source_location=f"参数来源：{source_ref}" if source_ref else None,
                        selection_reason=(
                            "采用用户按化学组成计算的碳酸盐排放因子。"
                            if source_kind is ParameterSourceKind.CALCULATED
                            else "采用企业实测碳酸盐排放因子并保留真实来源类型。"
                        ),
                    )
                else:
                    if ef_text is not None and factor_mode is None:
                        raise DomainValidationError("请确认碳酸盐名称：目录项使用标准因子，未登记组分填写实测因子。")
                    factor_value = None

                def fgd_ratio(field: str, parameter_id: str) -> ParameterValue | None:
                    raw = values[field]
                    mode_widget = component.get(f"{field}_source")
                    mode = mode_widget.currentData() if isinstance(mode_widget, QComboBox) else component.get(f"{field}_source_mode")
                    if mode == "STANDARD_DEFAULT" and self._fgd_ratio_default_allowed(component, field):
                        factor = self._fgd_resolution(component, field).factor
                        if factor is not None and raw is not None:
                            current_default = Decimal(str(factor.value))
                            if Decimal(str(raw)) != current_default:
                                shown_value = self.calculator.policy.multiply(Decimal(str(raw)), 100)
                                current_shown_value = self.calculator.policy.multiply(current_default, 100)
                                label = "碳酸盐含量" if field == "i" else "转化率"
                                raise DomainValidationError(
                                    f"脱硫剂{label}标准缺省保存值 {shown_value}% 与当前目录值 "
                                    f"{current_shown_value}% 不一致；请重新选择碳酸盐目录项确认，"
                                    "或确认适用的实测来源并填写。"
                                )
                        if raw is None:
                            return None
                        return self._parameter_value_from_factor(
                            factor, "采用当前核算期间 Resolver 核验的标准缺省参数。"
                        ) if factor is not None else None
                    if mode == "STANDARD_DEFAULT":
                        raise DomainValidationError("多组分碳酸盐含量不能沿用单组分缺省值，请确认实测来源并填写。")
                    if raw is None:
                        return None
                    source_kind = {
                        "CALCULATED": ParameterSourceKind.CALCULATED,
                        "MEASURED": ParameterSourceKind.MEASURED,
                        "USER_DEFINED": ParameterSourceKind.USER_DEFINED,
                    }.get(str(mode))
                    if source_kind is None:
                        raise DomainValidationError(f"请为碳酸盐{('含量' if field == 'i' else '转化率')}选择适用的标准缺省或实测值来源。")
                    return ParameterValue(
                        parameter_id=parameter_id,
                        value=Decimal(str(raw)),
                        unit="ratio",
                        source_kind=source_kind,
                        source_id=None,
                        source_version=None,
                        source_location=f"参数来源说明：{source_ref}" if source_ref else None,
                        selection_reason=(
                            "采用企业实测比例参数。" if source_kind is ParameterSourceKind.MEASURED
                            else "采用按资料计算的比例参数。" if source_kind is ParameterSourceKind.CALCULATED
                            else "保留旧项目中已保存的用户填写比例来源。"
                        ),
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
                self._parameter_value_from_factor(factor, "采用当前期间及工序适用的国家因子库挥发分折算系数。")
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
            region = row.region.currentData() if acquisition is ElectricityAcquisitionMode.PURCHASED and attribute is ElectricityAttribute.ORDINARY else None
            geographic_level = str(row.geographic_level.currentData() or "全国")
            uses_catalog = (acquisition is ElectricityAcquisitionMode.PURCHASED
                            and attribute is ElectricityAttribute.ORDINARY and row.factor_mode.currentData() != "MANUAL")
            if uses_catalog and row.geographic_level.currentData() is None:
                raise _MissingPurchaseRegion(row.national_region)
            if uses_catalog and geographic_level != "全国" and region is None:
                raise DomainValidationError("请选择具体区域或省级地区，再填写该地区的购电输入。")
            selected_factor_id = None
            selection_reason = None
            factor_override = None
            if acquisition is ElectricityAcquisitionMode.PURCHASED and attribute is ElectricityAttribute.ORDINARY:
                if row.factor_mode.currentData() == "MANUAL":
                    value = row.manual_factor.text().strip()
                    if not value:
                        raise DomainValidationError("请填写本条普通购入电力的手动排放因子，或切换为参数库候选。")
                    parameter_id, unit = self._energy_electricity_parameter_unit(region, geographic_level)
                    factor_override = UserProvidedParameterValue(
                        value=value,
                        unit=unit,
                        source_reference=row.electricity_source.text().strip() or None,
                        selection_reason="在统一本次购电明细中手动填写并采用电力因子。",
                    )
                else:
                    option = row.factor_selector.currentData()
                    factor = getattr(option, "factor", None)
                    if factor is None:
                        raise DomainValidationError("请明确选择当前期间与地区适用的电力因子口径；原选因子不会自动替换。")
                    selected_factor_id = factor.factor_id
                    selection_reason = option.selection_reason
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
                    display_value = factor_display(snapshot.value_used)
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
                        f"电力因子：已确定 {display_value} {_display_unit(factor.unit)} · {category} · {clause_summary}"
                    )
                continue
            self._electricity_resolution_states[detail_id] = "BLOCKED"
            if row is not None:
                problem = resolution.problems[0] if resolution.problems else None
                message = getattr(problem, "message", "当前明细未形成可用参数快照")
                row.status.setText(f"电力因子：需要处理 · {message}")

    def _heat(self, prefix: str) -> tuple[HeatInput, ...]:
        expected_kind = "purchased_heat" if prefix == "heat" else "exported_heat"
        direction = expected_kind
        result: list[HeatInput] = []
        for row in self._energy_family_rows.get("heat", ()):
            if row.kind.currentData() != expected_kind:
                continue
            amount = _value(row.amount)
            internal_accounted = (expected_kind == "purchased_heat" and row.heat_boundary.currentData() == "INSIDE_ENTERPRISE"
                                  and row.heat_fuel_accounted.currentData() is True)
            if internal_accounted:
                result.append(HeatInput(line_id=row.line_id.text().strip(), amount=amount, unit="t",
                    source_boundary="INSIDE_ENTERPRISE", fuel_emissions_accounted=True))
                continue
            if amount is None:
                boundary = (row.heat_boundary.currentData(), row.heat_fuel_accounted.currentData())
                # Both the legacy blank row and the new common default are placeholders.
                touched = (any(edit.text().strip() for edit in (row.enthalpy, row.pressure, row.temperature,
                           row.measured_heat_factor, row.heat_source))
                           or boundary not in (("UNCONFIRMED", None), ("OUTSIDE_ENTERPRISE", False))
                           or row.enthalpy_mode.currentData() == "MANUAL"
                           or _enum(row.heat_factor_mode.currentData(), HeatFactorMode) is HeatFactorMode.MEASURED)
                if touched:
                    raise DomainValidationError("热力明细尚未填写蒸汽量，请补全该条输入后再核算。")
                continue
            factor_mode = _enum(row.heat_factor_mode.currentData(), HeatFactorMode)
            source_note = row.heat_source.text().strip() or None
            factor: ParameterValue | None = None
            if factor_mode is HeatFactorMode.MEASURED:
                measured = row.measured_heat_factor.text().strip()
                if not measured:
                    raise DomainValidationError("请填写本条热力来源的实测排放因子，或选择适用的国家因子库缺省值。")
                factor = ParameterValue(
                    "heat_emission_factor_measured",
                    measured,
                    "tCO2/GJ",
                    ParameterSourceKind.MEASURED,
                    source_id=None,
                    source_version=None,
                    source_location=f"实测来源说明：{source_note}" if source_note else None,
                    selection_reason="用户为本条热力来源填写实测排放因子。",
                )
            manual_enthalpy = row.enthalpy_mode.currentData() == "MANUAL"
            steam_kind = _enum(row.heat_kind.currentData(), SteamKind)
            result.append(HeatInput(
                line_id=row.line_id.text().strip(),
                amount=amount,
                enthalpy=_value(row.enthalpy) if manual_enthalpy else None,
                factor=factor,
                unit="t",
                steam_kind=steam_kind,
                pressure_mpa=_value(row.pressure) if not manual_enthalpy else None,
                temperature_c=_value(row.temperature) if steam_kind is SteamKind.SUPERHEATED and not manual_enthalpy else None,
                manual_enthalpy=manual_enthalpy,
                factor_mode=factor_mode,
                factor_source_note=source_note,
                steam_amount_t=InputValue(amount, "t"),
                source_boundary=str(row.heat_boundary.currentData()),
                fuel_emissions_accounted=row.heat_fuel_accounted.currentData(),
            ))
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
            geographic_level = str(row.geographic_level.currentData() or "全国")
            if geographic_level != "全国" and region is None:
                raise DomainValidationError("请选择具体区域或省级地区，再填写该地区的输出电力输入。")
            factor_value: ParameterValue | None = None
            if row.factor_mode.currentData() == "MANUAL":
                raw = row.manual_factor.text().strip()
                if not raw:
                    raise DomainValidationError("请填写本条输出电力的手动排放因子，或切换为参数库候选。")
                source_reference = row.electricity_source.text().strip()
                if row.legacy_measured_factor:
                    factor_value = ParameterValue(
                        parameter_id="electricity_emission_factor_measured",
                        value=raw,
                        unit="tCO2/MWh",
                        source_kind=ParameterSourceKind.MEASURED,
                        source_id="USER-EXPORTED-ELECTRICITY-SOURCE" if source_reference else None,
                        source_version="user-input" if source_reference else None,
                        source_location=f"企业实测/检测资料编号：{source_reference}" if source_reference else None,
                        selection_reason=f"逐来源实测排放因子；来源编号：{source_reference or '未提供'}。",
                    )
                else:
                    parameter_id, unit = self._energy_electricity_parameter_unit(region, geographic_level)
                    factor_value = ParameterValue(
                        parameter_id=parameter_id,
                        value=raw,
                        unit=_domain_unit(unit),
                        source_kind=ParameterSourceKind.USER_DEFINED,
                        source_id=None,
                        source_version=None,
                        source_location=source_reference or None,
                        selection_reason="用户手动填写并采用本条输出电力因子。",
                    )
            else:
                option = row.factor_selector.currentData()
                factor = getattr(option, "factor", None)
                if factor is None:
                    raise DomainValidationError("请明确选择当前期间与地区适用的输出电力因子口径；原选因子不会自动替换。")
                factor_value = self._parameter_value_from_factor(factor, option.selection_reason)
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
        self._clear_validation_highlight()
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

    def confirm_discard_if_needed(self) -> bool:
        """Compatibility hook; navigation and close retain in-memory input without prompting."""

        return True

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
        if code == "CAR-VAL-MATERIAL-BALANCE-NEGATIVE":
            details = dict(getattr(problem, "details", ()))
            keys = ("fixed_input_tC", "fixed_output_tC", "fixed_difference_tC", "emission_tCO2")
            if all(key in details for key in keys):
                amounts = [_display_compact_decimal(Decimal(details[key])) for key in keys]
                return (f"物料平衡结果为负。固定碳投入 {amounts[0]} tC，输出 {amounts[1]} tC，"
                        f"差额 {amounts[2]} tC。计入挥发分后的工序排放量为 {amounts[3]} tCO₂。"
                        "请核对本工序各投入、产出物料。")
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
                if not instance_id or not re.search(rf"(?<![a-zA-Z0-9]){re.escape(instance_id)}(?![a-zA-Z0-9])", field_id):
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
        activity_row = dict(getattr(problem, "details", ())).get("activity_row")
        target_name = self._validation_target_name(activity_row or field_id, source_id)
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
        for prefix in ("calcination", "baking", "graphitization"):
            for row in self._process_rows[prefix]:
                if field_id == f"{source_id}.{row['instance_id']}":
                    summary = row.get("material_summary")
                    if isinstance(summary, QWidget):
                        return summary.objectName()
                    return row["widget"].objectName()
        for row in self._energy_rows:
            if field_id == row.line_id.text().strip():
                return row.amount.objectName()
        for row in self._fuel_rows:
            fuel_id = row.internal_id.text().strip()
            if fuel_id == field_id:
                return row.activity.objectName()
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
                if instance_id and re.search(rf"(?<![a-zA-Z0-9]){re.escape(instance_id)}(?![a-zA-Z0-9])", field_id):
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
            if not instance_id or not re.search(rf"(?<![a-zA-Z0-9]){re.escape(instance_id)}(?![a-zA-Z0-9])", field_id):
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

    def _matching_record_time(self, input_value: CarbonMaterialInput) -> datetime | None:
        repository = self.record_repository
        read_snapshot = getattr(repository, "get_raw_input_snapshot", None)
        if not callable(read_snapshot):
            return None
        fingerprint = self._fingerprint_business_input(input_value)
        summaries = getattr(repository, "list_summaries", None)
        if callable(summaries):
            candidates = (
                (row.record_id, row.created_at) for row in summaries()
                if row.standard_id == self.standard_id and row.standard_version == self.standard_version
                and row.enterprise_name == input_value.enterprise_name
                and row.period_start == input_value.period.start and row.period_end == input_value.period.end
            )
        else:
            candidates = (
                (row.record_id, row.created_at) for row in repository.list_all()
                if row.standard_id == self.standard_id and row.standard_version == self.standard_version
                and row.input_snapshot.enterprise_name == input_value.enterprise_name
                and row.input_snapshot.period == input_value.period
            )
        for record_id, created_at in sorted(candidates, key=lambda pair: pair[1], reverse=True):
            raw = read_snapshot(record_id)
            if isinstance(raw, Mapping):
                business_input = dict(raw)
                business_input.pop("ingress_provenance", None)
                if self._fingerprint_business_input(business_input) == fingerprint:
                    return created_at
        return None

    def _run_calculation(self, *, preview: bool = False) -> None:
        if not self._can_write_project("计算排放量"):
            return
        if not preview:
            try:
                current_input = self._input(increment=False, render_electricity=False)
            except (DomainValidationError, InvalidOperation, ValueError):
                current_input = None
            if current_input is not None:
                try:
                    previous = self._matching_record_time(current_input)
                except Exception:
                    _LOGGER.warning("Unable to compare earlier carbon records", exc_info=True)
                    previous = None
                if previous is not None and QMessageBox.question(
                    self, "再次生成相同记录？",
                    f"{previous.astimezone():%Y-%m-%d %H:%M} 已生成相同输入的正式记录。是否再生成一条？",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
                ) != QMessageBox.StandardButton.Yes:
                    return
        self._stale_result_notice = False
        self.validation_list.clear()
        self._known_source_errors.clear()
        self._validation_count_override = None
        if not preview:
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
        if self.calculation_use_case is None and not preview:
            self._show_formal_calculation_error(
                "正式核算服务尚未配置，无法计算并保存核算记录。"
            )
            return
        try:
            service = CarbonAccountingPreviewUseCase(self.calculator) if preview else self.calculation_use_case
            outcome = service.calculate(self._input(increment=not preview))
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
            missing_region = isinstance(exc, _MissingPurchaseRegion)
            source_id = SOURCE_PURCHASED_ELECTRICITY if missing_region else "general"
            source = self._validation_child(root, "购入电力" if missing_region else "核算信息", ("source", source_id))
            issue = QTreeWidgetItem([message])
            if missing_region:
                issue.setData(0, Qt.ItemDataRole.UserRole, exc.widget.objectName())
                issue.setData(0, Qt.ItemDataRole.UserRole + 1, source_id)
            source.addChild(issue)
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
        if preview:
            self._refresh_live_feedback()
            self.calculation_status_hint.setText(f"输入检查已完成，提醒 {reminder_count} 项。")
            self._schedule_layout_refresh()
            self._scroll_to_widget(self.quality_card if reminder_count else self.calculate_button)
            return
        if outcome.record is None:
            self._show_formal_calculation_error(
                "未能保存核算记录：当前正式核算服务未返回已保存的核算记录。"
            )
            return
        self._calculation_has_result = True
        self.result_card.setVisible(True)
        self._set_external_result(outcome.record.record_id)
        self.result_sources.set_record(outcome.record)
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
        anomalies = sum(problem.code.startswith("CAR-REVIEW-") for problem in outcome.problems)
        if anomalies:
            status_label += f" · {anomalies} 项异常待核对"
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
            f"直接排放量：{_display_amount(by_id['CAR-FLD-DIRECT-RESULT'], outcome.result.total_unit)}\n"
            f"购入/输出能源对应的净间接排放量：{_display_amount(by_id['CAR-FLD-INDIRECT-RESULT'], outcome.result.total_unit)}"
        )
        line_details = []
        for line in outcome.result.lines:
            if line.line_id in {
                "CAR-FLD-DIRECT-RESULT",
                "CAR-FLD-INDIRECT-RESULT",
                "CAR-FLD-TOTAL-RESULT",
            }:
                continue
            source_label = SOURCE_LABELS.get(line.emission_source_id)
            if source_label is None:
                continue
            deduction = line.emission_source_id in {"CAR-SRC-EXPORTED-ELECTRICITY-001", "CAR-SRC-EXPORTED-HEAT-001"}
            if deduction:
                source_label += "（扣减）"
            amount = line.amount.copy_negate() if deduction else line.amount
            line_details.append(f"{source_label}：{_display_amount(amount, line.unit)}")
        for trace in outcome.traces:
            if trace.formula_id not in {"CAR-FML-PURCHASED-HEAT-001", "CAR-FML-EXPORTED-HEAT-001"}:
                continue
            provenance = dict(trace.provenance)
            used = provenance.get("enthalpy_used_kj_per_kg")
            if used is None:
                continue
            source_label = "购入热力" if trace.formula_id == "CAR-FML-PURCHASED-HEAT-001" else "输出热力"
            used_display = self.calculator.policy.format_for_display(used, 1)
            source = provenance.get("enthalpy_source")
            if source == "用户手动填写":
                description = f"来源：用户手动填写；本次按您填写的 {used_display} kJ/kg 计算。"
                reference = provenance.get("automatic_reference_enthalpy_kj_per_kg")
                if reference is not None:
                    description += f"按当前蒸汽状态计算的参考值为 {self.calculator.policy.format_for_display(reference, 1)} kJ/kg。"
            else:
                description = f"来源：{source or '历史记录未注明'}。"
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

    def _adopt_project_link_revision(self, persisted: ProjectWorkspace) -> bool:
        """Keep local edits and accept the new revision only when no merge was needed."""
        if workspace_revision_merged(self._workspace, persisted):
            return True
        self._project_dirty = persisted != self._workspace
        self._workspace = replace(self._workspace, revision=persisted.revision)
        return False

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
