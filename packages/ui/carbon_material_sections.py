"""Construct the carbon accounting page and its sections."""

from __future__ import annotations

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QTreeWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
    QFrame,
    QDateEdit,
)

from packages.core import PeriodType
from packages.standards.carbon_material import EmissionSourceStatus

from .accounting_controls import AccountingSpinBox
from .business_page_style import BusinessCheckBox
from .carbon_material_form_fields import _REPORT_SOURCE_OPTIONS
from .carbon_material_row_widgets import _SearchableEnterpriseCombo
from .design_tokens import (
    BORDER,
    PRIMARY_BRAND,
    SECONDARY_TEXT,
    SURFACE_MUTED,
    accounting_sample_stylesheet,
)
from .field_specs import SOURCE_LABELS, get_field_spec
from .page_base import _card
from .project_feedback import ProjectRecoveryNotice
from .repeated_entries import repeat_entry_stylesheet
from .source_cards import SourceCard, SourceHeaderSwitch
from .source_directory import SourceDirectory
from .typed_inputs import create_typed_input


class _AccountingSections:
    def _build_page(self) -> None:
        self._build_accounting_header()
        identity = self._build_accounting_identity()
        self._build_project_unit_controls()
        self._build_activity_card()
        external_card = self._build_external_card()
        self._project_input_sections = (
            identity, *self._source_cards.values(), *self._unified_energy_cards.values(), external_card,
        )
        self._build_result_card()
        self._build_problem_card()
        status_bar = self._build_calculation_status()
        self._build_shared_results(external_card, status_bar)
        self.body_layout.addStretch(1)
        self._apply_accounting_style()
        self._refresh_source_cards()

    def _build_accounting_header(self) -> None:
        self.body_layout.setSpacing(16)
        self.add_header("新建核算")
        self.project_factor_library = QPushButton("查看参数与因子", self)
        self.project_factor_library.setObjectName("projectFactorLibrary")
        self.header_actions.addWidget(self.project_factor_library)
        self.project_factor_library.clicked.connect(
            lambda: self._open_factor_library(self.project_factor_library)
        )
        self.quick_calculate_button = QPushButton("计算并生成正式记录", self)
        self.quick_calculate_button.setObjectName("quickCalculateAccountingButton")
        self.quick_calculate_button.setProperty("visualRole", "primary")
        self.quick_calculate_button.clicked.connect(self._run_calculation)
        self.header_actions.addWidget(self.quick_calculate_button)
        self.project_recovery_notice = ProjectRecoveryNotice(self)
        self.project_recovery_notice.record_requested.connect(self.record_requested)
        self.body_layout.addWidget(self.project_recovery_notice)
        self.start_project_button = QPushButton("新建项目", self)
        self.start_project_button.clicked.connect(self._start_project_from_read_only)
        self.body_layout.addWidget(self.start_project_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.start_project_button.hide()

    def _build_accounting_identity(self) -> QFrame:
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
        self.enterprise_name.setPlaceholderText("输入或选择企业名称")
        self.enterprise_name.setMaxVisibleItems(12)
        self.enterprise_name.lineEdit().setMaxLength(160)
        self._refresh_enterprise_candidates()
        form.addRow("企业名称（选填）", self.enterprise_name)
        self._build_period_fields(identity, form)
        identity_layout.addLayout(form)
        self._build_boundary_fields(identity, identity_layout)
        self._build_report_fields(identity, identity_layout)
        self.body_layout.addWidget(identity)
        return identity

    def _build_period_fields(self, identity: QFrame, form: QFormLayout) -> None:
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

    def _build_boundary_fields(self, identity: QFrame, identity_layout: QVBoxLayout) -> None:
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

    def _build_report_fields(self, identity: QFrame, identity_layout: QVBoxLayout) -> None:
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

        report_layout.addWidget(report_heading("活动数据证据", "activity"))
        self.activity_evidence_fields, self.activity_evidence_sources = self._build_evidence_fields(
            report_layout, "activity", (
                ("applies_to", "适用范围说明"), ("source_reference", "来源/凭证定位"),
                ("monitoring_location", "监测地点"), ("monitoring_method", "获取/监测方法"),
                ("instrument", "仪器/计量设备"), ("accuracy", "设备精度"),
                ("recording_frequency", "记录频次"), ("acquisition_time", "数据取得时间"),
                ("note", "补充说明"),
            ), placeholder="可选", source_label="证据适用的排放源",
        )
        report_layout.addWidget(report_heading("实测因子证据", "factor"))
        self.factor_evidence_fields, self.factor_evidence_sources = self._build_evidence_fields(
            report_layout, "factor", (
                ("applies_to", "适用范围说明"), ("source_reference", "来源/检测报告定位"),
                ("sampling_method", "取样方法"), ("sampling_frequency", "取样频次"),
                ("testing_method", "检测方法"), ("testing_frequency", "检测频次"),
                ("referenced_standard", "依据标准"), ("reason", "采用理由/说明"),
            ), placeholder="可选；标准缺省值无需重复填写", source_label="实测因子证据适用的排放源",
        )
        self.report_data_details.setVisible(False)
        self.report_data_toggle.toggled.connect(self.report_data_details.setVisible)
        identity_layout.addWidget(self.report_data_details)

    def _build_evidence_fields(
        self,
        report_layout: QVBoxLayout,
        prefix: str,
        rows: tuple[tuple[str, str], ...],
        *,
        placeholder: str,
        source_label: str,
    ) -> tuple[dict[str, QLineEdit], dict[str, QCheckBox]]:
        form = QFormLayout()
        form.setVerticalSpacing(8)
        fields = {}
        for key, label in rows:
            edit = QLineEdit(self.report_data_details)
            edit.setObjectName(f"{prefix}_evidence_{key}")
            edit.setPlaceholderText(placeholder)
            fields[key] = edit
            form.addRow(label, edit)
        report_layout.addLayout(form)

        scope_grid = QGridLayout()
        sources = {}
        for index, (label, source_id) in enumerate(_REPORT_SOURCE_OPTIONS):
            check = BusinessCheckBox(label, self.report_data_details)
            check.setObjectName(f"{prefix}EvidenceSource{index}")
            sources[source_id] = check
            scope_grid.addWidget(check, index // 5, index % 5)
        report_layout.addWidget(QLabel(source_label, self.report_data_details))
        report_layout.addLayout(scope_grid)
        return fields, sources

    def _build_activity_card(self) -> None:
        source_activity, source_activity_layout = _card("排放源与活动数据", self)
        source_activity.setProperty("dfActivityRegion", True)
        source_activity_layout.setSpacing(12)
        self._build_source_cards(source_activity_layout)
        self.body_layout.addWidget(source_activity)

    def _build_external_card(self) -> QFrame:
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
        return external_card

    def _build_result_card(self) -> None:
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

    def _build_problem_card(self) -> None:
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

    def _build_calculation_status(self) -> QFrame:
        status_bar = QFrame(self)
        status_bar.setObjectName("calculationStatusBar")
        status_layout = QGridLayout(status_bar)
        status_layout.setContentsMargins(16, 10, 16, 10)
        status_layout.setHorizontalSpacing(16)
        status_layout.setVerticalSpacing(4)
        status_layout.setColumnStretch(3, 1)
        self.confirmed_source_count = QLabel("已确认排放源：0", status_bar)
        self.confirmed_source_count.setObjectName("confirmedSourceCount")
        self.error_count = QLabel("错误：0", status_bar)
        self.error_count.setObjectName("calculationErrorCount")
        self.reminder_count = QLabel("提醒：0", status_bar)
        self.reminder_count.setObjectName("calculationReminderCount")
        self.calculation_status_hint = QLabel("计算通过后自动新增正式记录。", status_bar)
        self.calculation_status_hint.setObjectName("calculationStatusHint")
        self.calculation_status_hint.setWordWrap(True)
        status_layout.addWidget(self.confirmed_source_count, 0, 0)
        status_layout.addWidget(self.error_count, 0, 1)
        status_layout.addWidget(self.reminder_count, 0, 2)
        status_layout.addWidget(self.calculation_status_hint, 1, 0, 1, 4)

        self.calculate_button = QPushButton(self.quick_calculate_button.text(), self)
        self.calculate_button.setObjectName("calculateAccountingButton")
        self.calculate_button.setProperty("primary", True)
        self.calculate_button.setToolTip("每次通过校验都会新增一条只读核算记录。")
        self.calculate_button.setAccessibleDescription(self.calculate_button.toolTip())
        self.quick_calculate_button.setToolTip(self.calculate_button.toolTip())
        self.quick_calculate_button.setAccessibleDescription(self.calculate_button.toolTip())
        self.calculate_button.clicked.connect(self._run_calculation)
        status_layout.addWidget(self.calculate_button, 0, 4, 2, 1)
        self.body_layout.addWidget(status_bar)
        return status_bar

    def _build_shared_results(self, external_card: QFrame, status_bar: QFrame) -> None:
        # One unit-level region, outside the source stack. Keep existing widgets
        # and signal connections; moving them does not mutate calculation state.
        shared = QWidget(self)
        shared.setObjectName("accountingSharedResults")
        shared_layout = QVBoxLayout(shared)
        shared_layout.setContentsMargins(188, 0, 0, 0)
        for widget in (self.quality_card, self.result_card, self.parameter_summary, status_bar):
            self.body_layout.removeWidget(widget)
            shared_layout.addWidget(widget)
        self.body_layout.removeWidget(external_card)
        self.source_directory.add_supplement("external", "外部CO₂软件补充", external_card)
        self.body_layout.addWidget(shared)
        self.source_directory.results_requested.connect(lambda: self._scroll_to_widget(shared))
        back = QPushButton("返回排放源目录 ↑", shared)
        back.clicked.connect(lambda: self._scroll_to_widget(self.source_directory))
        shared_layout.addWidget(back, 0, Qt.AlignmentFlag.AlignLeft)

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
        self.body_layout.addWidget(toggle)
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
