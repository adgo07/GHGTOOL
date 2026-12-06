"""Handle material processes, flue gas and desulfurization controls."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from uuid import uuid4

from PySide6.QtCore import QLocale
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QDoubleValidator
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from packages.core import DomainValidationError
from packages.standards.carbon_material import (
    FumeIncinerationInput,
    MaterialBasis,
    MaterialComponentKind,
)
from packages.standards.carbon_material_business_policy import resolve_fgd_field
from packages.standards.carbon_material_fume_segments import (
    FumeMonitoringSegment,
    parse_fume_timestamp,
)
from packages.standards.carbon_material_input_policy import InputOrigin, parameter_source_policy
from packages.standards.carbon_material_normalization import (
    MaterialDataSource,
    MaterialInputLine,
    MaterialRole,
    normalize_material_inputs,
)
from packages.standards.carbon_material_process_inputs import (
    PROCESS_MATERIAL_ROLES as _PROCESS_MATERIAL_ROLES,
    PROCESS_MATERIAL_DEFAULT_CATEGORY_INDICES as _PROCESS_MATERIAL_DEFAULT_CATEGORY_INDICES,
    PROCESS_MATERIAL_DEFAULT_ROLE as _PROCESS_MATERIAL_DEFAULT_ROLE,
)
from packages.ui.dialogs import MessageBox as QMessageBox

from .business_page_style import BusinessCheckBox
from .carbon_material_form_fields import _PROCESS_DEFAULT_PARAMETERS, _field, _value, _enum
from .compact_choices import SegmentedChoiceControl
from .field_specs import get_field_spec
from .input_fields import labeled_field
from .name_selector import NameSelector, normalized_name, chemical_label
from .repeated_entries import frame_entry
from .responsive_fields import ResponsiveFieldGrid, AdaptiveFieldLayout
from .typed_inputs import NumericLineEdit, create_typed_input


class _AccountingProcessControls:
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
            self._build_fgd_process_row(row, rows, host, host_layout, instance_id, first, component_ids)
        else:
            self._build_non_fgd_fields(row, host, host_layout, prefix, instance_id, fields, first)
            if prefix in _PROCESS_MATERIAL_ROLES:
                self._build_process_material_rows(
                    row, host, host_layout, prefix, instance_id, material_ids, default_material_categories,
                )
            self._build_process_flags(row, host, host_layout, prefix, instance_id, first)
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

    def _build_fgd_process_row(
        self,
        row: dict[str, object],
        rows: list[dict[str, object]],
        host: QWidget,
        host_layout: QVBoxLayout,
        instance_id: str,
        first: bool,
        component_ids: tuple[str, ...] | None,
    ) -> None:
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

    def _build_non_fgd_fields(
        self,
        row: dict[str, object],
        host: QWidget,
        host_layout: QVBoxLayout,
        prefix: str,
        instance_id: str,
        fields: tuple[str, ...],
        first: bool,
    ) -> None:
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

    def _build_process_material_rows(
        self,
        row: dict[str, object],
        host: QWidget,
        host_layout: QVBoxLayout,
        prefix: str,
        instance_id: str,
        material_ids: tuple[str, ...] | None,
        default_material_categories: bool,
    ) -> None:
        material_host = QWidget(host)
        material_layout = QVBoxLayout(material_host)
        material_layout.setContentsMargins(0, 0, 0, 0)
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
            if default_material_categories:
                for category_index in _PROCESS_MATERIAL_DEFAULT_CATEGORY_INDICES[prefix]:
                    _label, role_value = _PROCESS_MATERIAL_ROLES[prefix][category_index]
                    self._add_material_line(
                        row,
                        role_value=role_value,
                        category_index=category_index,
                    )
            elif material_ids is None:
                self._add_material_line(row)

    def _build_process_flags(
        self,
        row: dict[str, object],
        host: QWidget,
        host_layout: QVBoxLayout,
        prefix: str,
        instance_id: str,
        first: bool,
    ) -> None:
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
            advanced_button = QPushButton("防重复计碳检查", host)
            advanced_button.setCheckable(True)
            advanced_button.toggled.connect(advanced_check.setVisible)
            host_layout.addWidget(advanced_button, 0, Qt.AlignmentFlag.AlignLeft)
            host_layout.addWidget(advanced_check, 0, Qt.AlignmentFlag.AlignLeft)
            flags["carbon_output_included_in_input"] = checkbox
            self._wire_dirty_tracking(checkbox)
        elif prefix == "graphitization":
            checkbox = BusinessCheckBox("炉体炭质材料氧化烧损已计入本过程（标准禁止）", host)
            checkbox.setObjectName(f"{prefix}_furnaceLossIncluded" if first else f"{prefix}_{instance_id}_furnaceLossIncluded")
            host_layout.addWidget(checkbox)
            flags["furnace_loss_included"] = checkbox
            self._wire_dirty_tracking(checkbox)
        row["flags"] = flags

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
        self, controls: dict[str, QWidget], key: str, default: MaterialBasis,
    ) -> MaterialBasis:
        return self._material_enum_value(controls[key], MaterialBasis, default)

    def _material_component_value(
        self, controls: dict[str, QWidget], key: str, default: MaterialComponentKind,
    ) -> MaterialComponentKind:
        return self._material_enum_value(controls[key], MaterialComponentKind, default)

    @staticmethod
    def _material_enum_value[T: (MaterialBasis, MaterialComponentKind)](
        control: QWidget, enum_type: type[T], default: T,
    ) -> T:
        value = control.currentData()  # type: ignore[attr-defined]
        try:
            value = _enum(value, enum_type)
        except (TypeError, ValueError):
            return default
        if value is enum_type.UNKNOWN:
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
