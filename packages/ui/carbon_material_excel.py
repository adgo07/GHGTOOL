"""Windows workbook controls and display text owned by the carbon-material standard."""

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from packages.standards.carbon_material import CarbonReportingData

from .business_page_style import BusinessCheckBox


class CarbonMaterialExcelPresentation:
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
        self.choices = {}
        self.retry_button = None

    def add_controls(self, parent, grid, context_layout, file_layout, *, period, invalidate, context_changed, retry):
        self.period = period
        self.invalidate = invalidate
        self.retry = retry
        self.region = QComboBox(parent)
        self.region.setObjectName("importRegion")
        self.region.addItem("全国（使用全国路径）", None)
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
            self.region.addItem("全国（使用全国路径）", None)
            for region in regions:
                self.region.addItem(region, region)
            self.region.setCurrentIndex(max(0, self.region.findData(selected)))

    def context_values(self):
        return {
            "region": self.region.currentData(),
            "boundary_confirmed": self.boundary.isChecked(),
            "fuel_path_overrides": dict(self.overrides),
            "factor_source_overrides": frozenset(self.factor_source_overrides),
            "reporting_data": CarbonReportingData(
                purchased_green_usage=self.green_usage.text().strip() or None,
                purchased_green_mwh=self.green_mwh.text().strip() or None,
            ),
        }

    def context_key(self):
        return (
            self.region.currentData(),
            self.boundary.isChecked(),
            tuple(sorted((location, path.value) for location, path in self.overrides.items())),
            tuple(sorted(self.factor_source_overrides)),
            self.green_usage.text().strip(),
            self.green_mwh.text().strip(),
        )

    def clear_choices(self, *, reset=False):
        if reset:
            self.overrides.clear()
            self.factor_source_overrides.clear()
        self.choices.clear()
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
                        else "确认按其他来源采用")
                selector.addItem(text, "confirmed_source")
            else:
                for path, display in self.adapter.path_labels.items():
                    selector.addItem(display, path.value)
                selector.setCurrentIndex(max(0, selector.findData(self.overrides.get(error.location))))
            selector.currentIndexChanged.connect(self._choice_changed)
            self.choices[error.location] = selector
            row.addWidget(selector)
            self.override_layout.addWidget(widget)
        self.retry_button = QPushButton("按所选设置重新预览", self.override_panel)
        self.retry_button.setObjectName("retryFuelPathPreviewButton")
        self.retry_button.clicked.connect(self.retry)
        self.override_layout.addWidget(self.retry_button)
        self.override_panel.show()
        self.retry_button.setEnabled(self.choices_ready())

    def _choice_changed(self, *_args):
        self.retry_button.setEnabled(self.choices_ready())
        self.invalidate("填报选项已修改，请重新预览。")

    def choices_ready(self):
        return bool(self.choices) and all(
            combo.currentData() == "confirmed_source" or self.adapter.parse_path(combo.currentData()) is not None
            for combo in self.choices.values()
        )

    def apply_choices(self):
        self.overrides.update({
            location: path
            for location, combo in self.choices.items()
            if (path := self.adapter.parse_path(combo.currentData())) is not None
        })
        self.factor_source_overrides.update(
            location for location, combo in self.choices.items() if combo.currentData() == "confirmed_source"
        )

    @staticmethod
    def saved_context(value):
        power = (*value.electricity_details, *value.exported_electricity)
        regions = tuple(dict.fromkeys(line.region or "未指定地区（沿用保存输入）" for line in power))
        green = value.reporting_data
        return (
            *((f"外购绿电使用情况：{green.purchased_green_usage}",) if green.purchased_green_usage else ()),
            *((f"外购绿电使用量：{green.purchased_green_mwh} MWh",) if green.purchased_green_mwh is not None else ()),
            f"保存的电力地区：{'、'.join(regions) if regions else '未保存电力地区条目'}",
            f"核算边界：{'已确认' if value.boundary_confirmed else '未确认'}（按项目保存值）",
        )
