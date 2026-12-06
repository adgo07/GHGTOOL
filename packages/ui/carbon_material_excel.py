"""Windows workbook controls and display text owned by the carbon-material standard."""

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from packages.core.models import ElectricityAttribute
from packages.core.parameter_resolution import NATIONAL_ELECTRICITY_PARAMETER_ID
from packages.standards.carbon_material import CarbonReportingData

from .business_page_style import BusinessCheckBox
from .record_experience import electricity_factor_lines


class CarbonMaterialExcelPresentation:
    @staticmethod
    def preview_factor_lines(outcome, *, saved=False):
        lines = electricity_factor_lines(outcome)
        if lines and not saved:
            return (*lines, "如需切换电力地区，请在上方修改“电力地区”并重新预览。")
        return lines

    ingress_source = "EXCEL_APPENDIX_B"
    template_kind = "附录B输入模板"
    preview_prompt = "选择工作簿、补充核算信息并确认边界后，点击“检查并预览”。"
    upgrade_confirmation = (
        "将保留原项目并另存输入规则升级副本：材料按角色计碳及显式换算，脱硫明确设施、批次与组分身份；"
        "字段、单位及来源保留，不补默认。烟气旧输入保留但不补造区间：需在当前模板填写真实监测段，"
        "再预览并另存项目，未补齐不能正式核算。尚未试算，不声明数值差异。升级不产生核算记录；取消不写回。"
    )
    upgrade_completed = (
        "已保存输入规则升级副本；必要数据仍需校验。旧烟气需用当前模板补齐真实监测区间再预览另存，"
        "尚未生成核算记录。"
    )

    def __init__(self, adapter):
        self.adapter = adapter
        self.overrides = {}
        self.factor_source_overrides = set()
        self.factor_library_confirmations = {}
        self.factor_source_references = {}
        self.choices = {}
        self.factor_evidence_inputs = {}
        self.retry_button = None

    def add_controls(self, parent, grid, context_layout, file_layout, *, period, invalidate, context_changed, retry):
        self.period = period
        self.invalidate = invalidate
        self.retry = retry
        self.region = QComboBox(parent)
        self.region.setObjectName("importRegion")
        self.region.addItem("请选择普通购电地区", None)
        label = QLabel("电力地区", parent)
        label.setObjectName("detailFieldLabel")
        label.setBuddy(self.region)
        self.region.setAccessibleName(label.text())
        grid.addWidget(label, 2, 2)
        grid.addWidget(self.region, 3, 2)
        self.green_usage = QLineEdit(parent)
        self.green_usage.setObjectName("importPurchasedGreenUsage")
        self.green_usage.setPlaceholderText("使用情况及来源说明")
        self.green_mwh = QLineEdit(parent)
        self.green_mwh.setObjectName("importPurchasedGreenMwh")
        self.green_mwh.setPlaceholderText("已确认的本期用量")
        for widget, caption, column, span in (
            (self.green_usage, "外购绿电使用情况（可选）", 0, 2),
            (self.green_mwh, "已确认外购绿电使用量（MWh，可选）", 2, 1),
        ):
            label = QLabel(caption, parent)
            label.setObjectName("detailFieldLabel")
            label.setBuddy(widget)
            widget.setAccessibleName(caption)
            grid.addWidget(label, 4, column, 1, span)
            grid.addWidget(widget, 5, column, 1, span)
            widget.textChanged.connect(context_changed)
        self.boundary = BusinessCheckBox("我已确认本次核算边界", parent)
        self.boundary.setObjectName("importBoundaryConfirmed")
        context_layout.addWidget(self.boundary)
        self.region.currentIndexChanged.connect(context_changed)
        self.boundary.stateChanged.connect(context_changed)
        self.override_panel = QFrame(parent)
        self.override_panel.setObjectName("fuelPathOverridePanel")
        self.override_layout = QVBoxLayout(self.override_panel)
        self.override_layout.setContentsMargins(0, 0, 0, 0)
        self.override_panel.hide()
        file_layout.addWidget(self.override_panel)
        return self.region, self.green_usage, self.green_mwh, self.boundary

    def refresh_choices(self, *_args):
        selected = self.region.currentData()
        try:
            regions = self.adapter.regions(self.period())
        except (TypeError, ValueError):
            regions = ()
        with QSignalBlocker(self.region):
            self.region.clear()
            self.region.addItem("请选择普通购电地区", None)
            if "宁夏" in regions:
                self.region.addItem("宁夏", "宁夏")
            self.region.addItem("全国平均", "全国")
            for region in (item for item in regions if item != "宁夏"):
                self.region.addItem(region, region)
            self.region.setCurrentIndex(max(0, self.region.findData(selected)))

    def context_values(self):
        return {
            "region": self.region.currentData(),
            "boundary_confirmed": self.boundary.isChecked(),
            "fuel_path_overrides": dict(self.overrides),
            "factor_source_overrides": frozenset(self.factor_source_overrides),
            "factor_library_confirmations": dict(self.factor_library_confirmations),
            "factor_source_references": dict(self.factor_source_references),
            "reporting_data": CarbonReportingData(
                purchased_green_usage=self.green_usage.text().strip() or None,
                purchased_green_mwh=self.green_mwh.text().strip() or None,
            ),
        }

    def factor_conditions(self):
        region = self.region.currentData()
        return {"region": region} if region else {}

    @staticmethod
    def _saved_power_regions(value):
        regions = []
        for detail in value.electricity_details:
            if detail.attribute is not ElectricityAttribute.ORDINARY or detail.factor_override is not None:
                continue
            region = detail.region
            if not region and detail.selected_factor_id and detail.parameter_id == NATIONAL_ELECTRICITY_PARAMETER_ID:
                region = "全国"
            regions.append(region)
        for line in value.exported_electricity:
            region = line.region
            if (not region and line.factor is not None and line.factor.factor_id
                    and line.factor.parameter_id.startswith("electricity_emission_factor_national")):
                region = "全国"
            regions.append(region)
        return tuple(dict.fromkeys(regions))

    @classmethod
    def saved_factor_conditions(cls, value):
        regions = cls._saved_power_regions(value)
        if len(regions) == 1 and (region := regions[0]):
            return {"region": region}
        return {}

    def context_key(self):
        return (
            self.region.currentData(),
            self.boundary.isChecked(),
            tuple(sorted((location, path.value) for location, path in self.overrides.items())),
            tuple(sorted(self.factor_source_overrides)),
            tuple(sorted(self.factor_library_confirmations.items())),
            tuple(sorted(self.factor_source_references.items())),
            self.green_usage.text().strip(),
            self.green_mwh.text().strip(),
        )

    def clear_choices(self, *, reset=False):
        if reset:
            self.overrides.clear()
            self.factor_source_overrides.clear()
            self.factor_library_confirmations.clear()
            self.factor_source_references.clear()
        self.choices.clear()
        self.factor_evidence_inputs.clear()
        self.retry_button = None
        while self.override_layout.count():
            item = self.override_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.override_panel.hide()

    def show_choices(self, preview):
        self.clear_choices()
        if not preview.units:
            return
        factor_source_codes = {"EXB01_ELECTRICITY_SOURCE_RECONFIRM", "EXB01_HEAT_SOURCE_RECONFIRM"}
        errors = [
            item for item in preview.units[0].errors
            if item.code == self.adapter.path_error_code or item.code in factor_source_codes
        ]
        if not errors:
            return
        heading = QLabel(
            "请确认下列填报项的计量方式或因子来源，再重新预览。", self.override_panel,
        )
        heading.setWordWrap(True)
        self.override_layout.addWidget(heading)
        for error in errors:
            widget = QFrame(self.override_panel)
            row = QHBoxLayout(widget)
            row.setContentsMargins(0, 0, 0, 0)
            label = QLabel(f"{error.location} · {error.field_label or '燃料计量路径'}", widget)
            label.setWordWrap(True)
            row.addWidget(label, 1)
            selector = QComboBox(widget)
            selector.setObjectName(f"fuelPathOverride_{error.location.replace('!', '_').replace('.', '_')}")
            label.setBuddy(selector)
            selector.setAccessibleName(label.text())
            selector.addItem("请选择", None)
            if error.code in factor_source_codes:
                label.setToolTip(error.message)
                text = ("确认采用供热单位实测值" if error.code == "EXB01_HEAT_SOURCE_RECONFIRM"
                        else "使用有据的其他合法来源")
                if error.suggested_factor_id is not None:
                    selector.addItem("采用本次国家库候选", f"library:{error.suggested_factor_id}")
                selector.addItem(text, "confirmed_source")
                if error.code == "EXB01_ELECTRICITY_SOURCE_RECONFIRM":
                    evidence = QLineEdit(widget)
                    evidence.setPlaceholderText("填写因子出处及适用依据")
                    evidence.setAccessibleName(f"{error.location} 其他因子来源依据")
                    evidence.hide()
                    evidence.textChanged.connect(self._choice_changed)
                    self.factor_evidence_inputs[error.location] = evidence
            else:
                for path, display in self.adapter.path_labels.items():
                    selector.addItem(display, path.value)
                selector.setCurrentIndex(max(0, selector.findData(self.overrides.get(error.location))))
            selector.currentIndexChanged.connect(self._choice_changed)
            self.choices[error.location] = selector
            row.addWidget(selector)
            if error.location in self.factor_evidence_inputs:
                row.addWidget(self.factor_evidence_inputs[error.location])
            self.override_layout.addWidget(widget)
        self.retry_button = QPushButton("按所选设置重新预览", self.override_panel)
        self.retry_button.setObjectName("retryFuelPathPreviewButton")
        self.retry_button.clicked.connect(self.retry)
        self.override_layout.addWidget(self.retry_button)
        self.override_panel.show()
        self.retry_button.setEnabled(self.choices_ready())

    def _choice_changed(self, *_args):
        for location, entry in self.factor_evidence_inputs.items():
            entry.setVisible(self.choices[location].currentData() == "confirmed_source")
        self.retry_button.setEnabled(self.choices_ready())
        self.invalidate("填报选项已修改，请重新预览。")

    def choices_ready(self):
        if not self.choices:
            return False
        for location, combo in self.choices.items():
            choice = combo.currentData()
            if choice == "confirmed_source":
                entry = self.factor_evidence_inputs.get(location)
                if entry is not None and not entry.text().strip():
                    return False
            elif not (isinstance(choice, str) and choice.startswith("library:")) and self.adapter.parse_path(choice) is None:
                return False
        return True

    def apply_choices(self):
        self.overrides.update({
            location: path
            for location, combo in self.choices.items()
            if (path := self.adapter.parse_path(combo.currentData())) is not None
        })
        self.factor_source_overrides.update(
            location for location, combo in self.choices.items() if combo.currentData() == "confirmed_source"
        )
        for location, entry in self.factor_evidence_inputs.items():
            choice = self.choices[location].currentData()
            if choice == "confirmed_source":
                self.factor_library_confirmations.pop(location, None)
                self.factor_source_references[location] = entry.text().strip()
            elif isinstance(choice, str) and choice.startswith("library:"):
                self.factor_source_overrides.discard(location)
                self.factor_source_references.pop(location, None)
                self.factor_library_confirmations[location] = choice.removeprefix("library:")

    @classmethod
    def saved_context(cls, value):
        regions = [region or "未记录（沿用保存输入）" for region in cls._saved_power_regions(value)]
        green = value.reporting_data
        return (
            *((f"外购绿电使用情况：{green.purchased_green_usage}",) if green.purchased_green_usage else ()),
            *((f"外购绿电使用量：{green.purchased_green_mwh} MWh",) if green.purchased_green_mwh is not None else ()),
            f"保存的电力地区：{'、'.join(regions) if regions else '未保存电力地区条目'}",
            f"核算边界：{'已确认' if value.boundary_confirmed else '未确认'}（按项目保存值）",
        )
