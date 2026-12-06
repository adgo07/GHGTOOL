"""Annual enterprise inputs, saved canonical projects and append-only calculation."""
import json
import re
from datetime import date
from uuid import uuid4
from pathlib import Path

from PySide6.QtCore import QPoint, QSignalBlocker, QTimer, Qt, Signal
from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent, QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QMenu, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QStyledItemDelegate,
    QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget)

from packages.application.annual_input_copy import (
    ACTIVITY_ROWS_HINT, ENTERPRISE_NAME_HINT, ROW_DETAILS_HINT, ROW_SOURCE_HINT, SCOPE_CONFIRMATION,
    annual_field_label, factor_column_examples, factor_column_help, gwp_guidance, optional_id,
    ordinary_column_help, table_guidance,
)
from packages.application.enterprise_accounting import COMMON_FIELDS, EnterpriseInput, industry_module
from packages.application.factor_library_context import FactorLibraryContext, qualified_market_purchase_condition
from packages.application.industry_review import formulas_for, numeric_formula_fields
from packages.application.project_workspaces import (
    AccountingUnitType, AccountingUnitWorkspace, ProjectWorkspace,
    ProjectWorkspaceReadOnlyError, ProjectWorkspaceRepositoryError,
)
from packages.application.reporting.industry_display import display_amount
from packages.core.decimal_policy import DecimalPolicyError
from packages.standards.industry_enterprise_inputs import year_number
from packages.standards.industry_enterprise_rows import IndustryEnterprise
from packages.standards.industry_factor_policy import FACTOR_BASIS_HELP, FACTOR_BASIS_SUFFIX
from packages.standards.industry_formula import POLICY
from packages.user_copy import EXPORT_ANNUAL_TEMPLATE, IMPORT_ANNUAL_TEMPLATE, CREATE_RECORD, RECORD_CREATED_EACH_TIME, SAVE_BEFORE_CALC
from .business_page_style import InfoTip, surface
from .export_location import EXPORT_PATH_OCCUPIED_MESSAGE, choose_excel_template_path
from .project_feedback import (
    PROJECT_READ_ERROR, PROJECT_STATUS_ERROR,
    ProjectRecoveryNotice, assert_project_writable, project_association_notice,
    project_recovery_ids, workspace_revision_merged,
)
from .dialogs import InputDialog, MessageBox
from .pages import BasePage
from .view_models import AppRoute


class _ActivityChoiceDelegate(QStyledItemDelegate):
    """Use configured choices or a format example when editing an activity."""

    EXAMPLE_ROLE = int(Qt.ItemDataRole.UserRole) + 1

    def createEditor(self, parent, option, index):
        model = index.model()
        column = index.column()
        orientation = Qt.Orientation.Horizontal
        choices = model.headerData(column, orientation, Qt.ItemDataRole.UserRole)
        if not choices:
            editor = super().createEditor(parent, option, index)
            example = model.headerData(column, orientation, self.EXAMPLE_ROLE)
            if example and isinstance(editor, QLineEdit):
                editor.setAccessibleName(model.headerData(column, orientation))
                editor.setPlaceholderText(example)
            return editor
        editor = QComboBox(parent)
        editor.setAccessibleName(model.headerData(column, orientation))
        editor.addItems(["", *choices])
        return editor

    def setEditorData(self, editor, index):
        if isinstance(editor, QComboBox):
            editor.setCurrentText(index.data(Qt.ItemDataRole.EditRole) or "")
        else:
            super().setEditorData(editor, index)

    def setModelData(self, editor, model, index):
        if isinstance(editor, QComboBox):
            model.setData(index, editor.currentText(), Qt.ItemDataRole.EditRole)
        else:
            super().setModelData(editor, model, index)


class _MultiChoiceMenu(QMenu):
    """Keep a checkable menu open while the user chooses several sources."""

    def mouseReleaseEvent(self,event):
        action=self.actionAt(event.position().toPoint())
        if event.button()==Qt.MouseButton.LeftButton and action and action.isCheckable():
            action.trigger()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self,event):
        action=self.activeAction()
        if event.key()==Qt.Key.Key_Space and action and action.isCheckable():
            action.trigger()
            return
        super().keyPressEvent(event)


class EnterpriseAccountingPage(BasePage):
    record_created = Signal(str)
    record_requested = Signal(str)
    factor_library_requested = Signal(object, object)

    def __init__(self,runtime,standard_id,*,standard_version=None,project_service=None,parent=None,route=AppRoute.NEW_ACCOUNTING,presentation=None,**kwargs):
        super().__init__(route,parent)
        self.standard_id=standard_id
        self.standard_version=runtime.registry.require(standard_id, standard_version).version
        self.projects=project_service
        self.revision=None
        self.calculator,self.formal,_=runtime.services(standard_id, self.standard_version)
        module=industry_module(standard_id)
        self.workbook = runtime.excel(standard_id, self.standard_version)
        self.spec = self.workbook.spec
        self.project_id=f"project.{uuid4().hex}"
        self.unit_id=f"unit.{uuid4().hex}"
        self.links=()
        self.saved=None
        self.current_table=None
        self.rows={}
        self.fields={}
        self._field_layouts = {}
        self._project_editors = []
        self._marked_cell = None
        self._feedback_target = None
        self._import_problems = ()
        self._compacts_activity_rows = isinstance(module, IndustryEnterprise)
        formulas = formulas_for(self.standard_id)
        self._numeric_fields = numeric_formula_fields(self.standard_id)
        title = self.spec["title"]
        self.add_header(presentation.display_title(title) if presentation is not None else title)
        self.project_recovery_notice = ProjectRecoveryNotice(self)
        self.project_recovery_notice.record_requested.connect(self.record_requested)
        self.body_layout.addWidget(self.project_recovery_notice)
        basis_help = InfoTip("因子取值依据", FACTOR_BASIS_HELP, self)
        basis_help.setText("因子取值依据")
        basis_help.setFixedWidth(116)
        basis_help.setToolTip("因子取值依据")
        basis_help.setAccessibleDescription("")
        self.header_actions.addWidget(basis_help)
        self.project_factor_library = self._button(self.header_actions,"查看参数与因子",self._open_factor_library)
        self.body_layout.setSpacing(12)
        self._attach_subcalculations(runtime, formulas)
        form=QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        identity_card, identity_layout = surface("企业与核算边界", self)
        self._identity_layout = identity_layout
        identity_layout.addLayout(form)
        self.body_layout.addWidget(identity_card)
        for key,label,unit in (*COMMON_FIELDS,*self.spec["headers"]):
            if key=="scope_confirmed":
                self.confirm=QCheckBox(SCOPE_CONFIRMATION,self)
                self.confirm.toggled.connect(self._clear_result)
                continue
            edit,control,caption=self._header_input(key,label,unit,module)
            edit.setAccessibleName(caption)
            if key.endswith(FACTOR_BASIS_SUFFIX):
                field = (key, label, unit)
                help_text = factor_column_help(self.standard_id, "header", field, self.spec["headers"])
                edit.setPlaceholderText(factor_column_examples(self.standard_id, "header", field, self.spec["headers"])[0])
                edit.setAccessibleDescription(help_text)
                edit.setToolTip(help_text)
            elif key == "enterprise_name":
                edit.setToolTip(ENTERPRISE_NAME_HINT)
            edit.textChanged.connect(self._clear_result)
            self.fields[key]=edit
            self._project_editors.append(control)
            field_label=QLabel(caption,self)
            field_label.setWordWrap(True)
            field_label.setMaximumWidth(225)
            field_label.setBuddy(edit)
            field_container = QWidget(identity_card)
            field_layout = QVBoxLayout(field_container)
            field_layout.setContentsMargins(0, 0, 0, 0)
            field_layout.addWidget(control)
            self._field_layouts[edit] = field_layout
            if key in {"other_activity_note", "other_sector_sources", "has_other_standard_emissions"}:
                other_sector_help = {
                    "other_activity_note": "如有其他行业活动，可在此说明，并按对应标准另行核算。",
                    "other_sector_sources": "选择“有”时，请按相应标准另行核算。本页无法生成完整企业记录。",
                    "has_other_standard_emissions": "选择“是”时，请按相应标准另行核算。本页无法生成完整企业记录。",
                }
                hint = QLabel(other_sector_help[key], field_container)
                hint.setObjectName("secondaryText")
                hint.setWordWrap(True)
                field_layout.addWidget(hint)
            form.addRow(field_label, field_container)
        identity_layout.addWidget(self.confirm)
        self.fields["year"].setPlaceholderText("例如 2025")
        self.fields["year"].setInputMethodHints(Qt.InputMethodHint.ImhDigitsOnly)
        self.fields["year"].editingFinished.connect(self._check_year)
        activity_card, activity_layout = surface("活动数据", self)
        self._activity_layout = activity_layout
        self.body_layout.addWidget(activity_card)
        tools=QHBoxLayout()
        self.selector=QComboBox(self)
        self.selector.setAccessibleName("活动明细")
        self.selector.setMinimumContentsLength(8)
        self.selector.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.selector.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
        for key,(name,_) in self.spec["tables"].items():
            self.selector.addItem(name,key)
        if self.selector.count() > 7:
            self.selector.setEditable(True)
            self.selector.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            self.selector.completer().setFilterMode(Qt.MatchFlag.MatchContains)
            self.selector.lineEdit().setPlaceholderText("输入关键词查找活动")
            self.selector.lineEdit().editingFinished.connect(self._restore_activity_caption)
        table_label = QLabel("活动明细", activity_card)
        table_label.setBuddy(self.selector)
        tools.addWidget(table_label)
        tools.addWidget(self.selector,1)
        activity_layout.addLayout(tools)
        activity_hint = QLabel(ACTIVITY_ROWS_HINT, activity_card)
        activity_hint.setObjectName("secondaryText")
        activity_hint.setWordWrap(True)
        activity_layout.addWidget(activity_hint)
        activity_fields = {field[0] for _, fields in self.spec["tables"].values() for field in fields}
        details = []
        if any(optional_id(field) for _, fields in self.spec["tables"].values() for field in fields):
            details.append(ROW_DETAILS_HINT)
        if "source_note" in activity_fields:
            details.append(ROW_SOURCE_HINT)
        if gwp_hint := gwp_guidance(self.spec):
            details.append(gwp_hint)
        if details:
            details_hint = QLabel("".join(details), activity_card)
            details_hint.setObjectName("secondaryText")
            details_hint.setWordWrap(True)
            activity_layout.addWidget(details_hint)
        self.method_guidance = QLabel(activity_card)
        self.method_guidance.setWordWrap(True)
        self.method_guidance.setObjectName("secondaryText")
        activity_layout.addWidget(self.method_guidance)
        self.table=QTableWidget(self)
        self.table.setAccessibleName("活动明细")
        self.table.setItemDelegate(_ActivityChoiceDelegate(self.table))
        self.table.itemChanged.connect(self._clear_result)
        self.table.itemChanged.connect(self._check_cell)
        self.table.currentCellChanged.connect(
            lambda row, _column, _previous_row, _previous_column: self.row_factor_library.setEnabled(row >= 0)
        )
        self.table.setMinimumHeight(165)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._default_edit_triggers = self.table.editTriggers()
        self.table.setAlternatingRowColors(True)
        activity_layout.addWidget(self.table)
        table_options = QHBoxLayout()
        self.show_identifiers = QCheckBox("显示自定义明细编号", activity_card)
        self.show_identifiers.toggled.connect(self._update_identifier_column)
        table_options.addWidget(self.show_identifiers)
        self.wide_table_hint = QLabel("向右滚动查看其余列", activity_card)
        self.wide_table_hint.setObjectName("secondaryText")
        self.wide_table_hint.hide()
        self.table.horizontalScrollBar().rangeChanged.connect(
            lambda low, high: self.wide_table_hint.setVisible(high > low)
        )
        table_options.addWidget(self.wide_table_hint)
        table_options.addStretch(1)
        activity_layout.addLayout(table_options)
        row_actions = QHBoxLayout()
        self._project_editors.append(self._button(row_actions,"增加一行",self._add))
        self._project_editors.append(self._button(row_actions,"删除选中行",self._remove))
        self.row_factor_library = self._button(row_actions,"查看本行参数",self._open_row_factor_library)
        self.row_factor_library.setEnabled(False)
        row_actions.addStretch(1)
        activity_layout.addLayout(row_actions)
        self.selector.currentIndexChanged.connect(self._switch)

        self._project_editors.append(self.confirm)
        review_card, review_layout = surface("项目与核算结果", self)
        self._review_layout = review_layout
        self.body_layout.addWidget(review_card)
        files=QHBoxLayout()
        self._button(files,"新建项目",self.new_project)
        self._button(files,"打开项目",self.show_project_manager)
        self.save_button = self._button(files,"保存项目",self.save_project)
        self._project_editors.append(self.save_button)
        save_key = QKeySequence(QKeySequence.StandardKey.Save)
        self.save_button.setToolTip(f"保存项目（{save_key.toString(QKeySequence.SequenceFormat.NativeText)}）")
        self._save_shortcut = QShortcut(save_key, self, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._save_shortcut.activated.connect(self.save_button.click)
        review_layout.addLayout(files)
        self._import_group = QWidget(review_card)
        self._import_layout = QVBoxLayout(self._import_group)
        self._import_layout.setContentsMargins(0, 0, 0, 0)
        self._import_actions = QHBoxLayout()
        self._button(self._import_actions,EXPORT_ANNUAL_TEMPLATE,self._template)
        self.import_button = self._button(self._import_actions,IMPORT_ANNUAL_TEMPLATE,self._import)
        self._project_editors.append(self.import_button)
        self._import_layout.addLayout(self._import_actions)
        review_layout.addWidget(self._import_group)
        actions=QHBoxLayout()
        preview_button = self._button(actions,"试算预览",self.preview)
        preview_button.setAccessibleDescription("核对填报数据和年度排放量，试算不生成记录。")
        calculate_button = self._button(actions,CREATE_RECORD,self.calculate)
        calculate_button.setProperty("visualRole", "primary")
        self._project_editors.append(calculate_button)
        self.view_record=self._button(actions,"查看记录",self._view_record)
        self.view_record.hide()
        review_layout.addLayout(actions)
        calculation_hint = f"{SAVE_BEFORE_CALC}{RECORD_CREATED_EACH_TIME}"
        calculate_button.setAccessibleDescription(calculation_hint)
        hint = QLabel(calculation_hint, self)
        hint.setObjectName("secondaryText")
        hint.setWordWrap(True)
        review_layout.addWidget(hint)
        self.feedback=QLabel(self)
        self.feedback.setObjectName("annualFeedback")
        self.feedback.setWordWrap(True)
        self.feedback.hide()
        self.feedback.setTextFormat(Qt.TextFormat.PlainText)
        self.feedback.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.feedback.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        review_layout.addWidget(self.feedback)
        self._import_details_button = QPushButton("查看全部导入问题", self)
        self._import_details_button.clicked.connect(self._show_import_problem_list)
        self._import_details_button.hide()
        self._switch()
        self.initial=self.canonical()

    def _attach_subcalculations(self,runtime,formulas):
        standard=next((row[0] for row in runtime.catalog.search_standards() if row[0].standard_id==self.standard_id),None)
        if standard is None:
            return
        if formulas:
            from .industry_review import IndustryReviewDialog
            def review():
                dialog=IndustryReviewDialog(standard,formulas,self)
                dialog.exec()
                dialog.deleteLater()
            button = self._button(self.header_actions,"分项试算",review)
            button.setToolTip("试算单项活动。年度填报使用年度模板，分项模板用于单项核对。")

    def _header_input(self,key,label,unit,module):
        choices=()
        if unit=="是/否" or "是或否" in label or "是、否" in label:
            choices=("是","否")
        elif "有或无" in label or key=="other_sector_sources":
            choices=("有","无")
        if choices:
            combo=QComboBox(self)
            combo.setEditable(True)
            combo.addItems(("",*choices))
            combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            caption=annual_field_label((key,label,unit)).split("（")[0]
            if "选填" in label:
                caption+="（选填）"
            combo.setAccessibleName(caption)
            return combo.lineEdit(),combo,caption
        edit=QLineEdit(self)
        if key not in ("absent_sources","transport_modes"):
            return edit,edit,annual_field_label((key,label,unit))
        if key=="transport_modes":
            labels=tuple(module.MODE_LABELS.values())
            caption="运输业务"
        else:
            sources=module.sources if hasattr(module,"sources") else module.SOURCE_LABELS
            labels=("无",*sources.values())
            caption="已确认不涉及的排放源"
        control=QWidget(self)
        layout=QHBoxLayout(control)
        layout.setContentsMargins(0,0,0,0)
        layout.addWidget(edit,1)
        button=QToolButton(control)
        button.setText("选择")
        button.setAccessibleName("选择"+caption)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu=_MultiChoiceMenu(button)
        actions={}
        def synchronize():
            selected=set(edit.text().replace("，","、").replace(",","、").split("、"))
            for name,action in actions.items():
                action.setChecked(name in selected)
        def apply(name):
            if name=="无" and actions[name].isChecked():
                edit.setText("无")
                return
            if name!="无" and actions[name].isChecked() and "无" in actions:
                actions["无"].setChecked(False)
            edit.setText("、".join(k for k,a in actions.items() if a.isChecked()))
        for name in labels:
            action=menu.addAction(name)
            action.setCheckable(True)
            action.triggered.connect(lambda checked=False,name=name:apply(name))
            actions[name]=action
        menu.aboutToShow.connect(synchronize)
        edit.textChanged.connect(synchronize)
        button.setMenu(menu)
        layout.addWidget(button)
        edit.setPlaceholderText("可多选，也可用顿号分隔填写")
        edit.setToolTip(label)
        return edit,control,caption

    def _button(self,layout,title,callback):
        button=QPushButton(title,self)
        button.clicked.connect(callback)
        layout.addWidget(button)
        return button

    def _show_feedback(self, text: str, kind: str = "info", *, target=None, reveal=True) -> None:
        self._feedback_target = target
        self._import_details_button.hide()
        if target is self.table or target is self.selector:
            self._activity_layout.insertWidget(self._activity_layout.indexOf(self.table), self.feedback)
        elif target is self.confirm:
            self._identity_layout.insertWidget(self._identity_layout.indexOf(self.confirm), self.feedback)
        elif target in self._field_layouts:
            self._field_layouts[target].addWidget(self.feedback)
        elif target is self.import_button:
            self._import_layout.addWidget(self.feedback)
        else:
            self._review_layout.addWidget(self.feedback)
        self.feedback.setProperty("severity", kind)
        self.feedback.style().unpolish(self.feedback)
        self.feedback.style().polish(self.feedback)
        self.feedback.setText(text)
        self.feedback.show()
        if kind == "error" and QAccessible.isActive():
            QAccessible.updateAccessibility(QAccessibleAnnouncementEvent(self.feedback, text))
        if reveal:
            self._focus_feedback()

    def _focus_feedback(self):
        if self._feedback_target is not None:
            self._feedback_target.setFocus(Qt.FocusReason.OtherFocusReason)
        QTimer.singleShot(0, self, self._reveal_feedback)

    def _reveal_feedback(self):
        if not self.feedback.isVisible():
            return
        if self._feedback_target is self.import_button:
            self._reveal_widgets(self._import_group)
            return
        widgets = (self.feedback, self._feedback_target) if self._feedback_target is not None else (self.feedback,)
        if self._import_details_button.isVisible():
            widgets += (self._import_details_button,)
        self._reveal_widgets(*widgets)

    def _reveal_widgets(self, *widgets):
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is None:
            return
        content = area.widget()
        positions = [(widget.mapTo(content, QPoint()).y(), widget.height()) for widget in widgets]
        top = min(y for y, _height in positions)
        bottom = max(y + height for y, height in positions)
        height = min(bottom - top, max(1, area.viewport().height() - 16))
        area.ensureVisible(0, top + height // 2, 0, height // 2 + 8)

    def _unmark_cell(self):
        if self._marked_cell is not None:
            row, column = self._marked_cell
            item = self.table.item(row, column)
            if item is not None:
                with QSignalBlocker(self.table):
                    item.setData(Qt.ItemDataRole.BackgroundRole, None)
                    item.setToolTip("")
            self._marked_cell = None

    def _mark_cell(self, row, column, message, *, select):
        self._unmark_cell()
        with QSignalBlocker(self.table):
            item = self.table.item(row, column)
            if item is None:
                item = QTableWidgetItem()
                self.table.setItem(row, column, item)
            item.setBackground(QColor("#f9d7d7"))
            item.setToolTip(message)
        self._marked_cell = (row, column)
        if select:
            if self.table.isColumnHidden(column):
                self.show_identifiers.setChecked(True)
            self.table.setCurrentCell(row, column)
            self.table.scrollToItem(item)

    def _check_year(self):
        edit = self.fields["year"]
        entered = edit.text().strip()
        if entered:
            try:
                date(int(entered), 1, 1)
            except ValueError:
                self._show_feedback(f"核算年度“{self._display_invalid_value(entered)}”无效。请填写四位公历年份，例如 2025。", "error",
                                    target=edit, reveal=False)

    @staticmethod
    def _display_invalid_value(value):
        return value if len(value) <= 40 else value[:40] + "…"

    def _check_cell(self, item):
        fields = self.spec["tables"][self.current_table][1]
        key, label, unit = fields[item.column()]
        entered = item.text().strip()
        # Formula metadata identifies numeric cells. Fields with a similar unit
        # or name can still represent a code, method, or narrative.
        if not entered or (key, label, unit) not in self._numeric_fields:
            return
        try:
            POLICY.parse(entered)
        except DecimalPolicyError:
            title = self.spec["tables"][self.current_table][0]
            shown = self._display_invalid_value(entered)
            message = f"{title}第 {item.row() + 1} 行 · {label}：“{shown}”不是有效数值，请填写数值，例如 12.5。"
            self._mark_cell(item.row(), item.column(), message, select=False)
            self._show_feedback(message, "error", target=self.table, reveal=False)

    def _show_calculation_problems(self, messages):
        # Older industry validators identify locations with business captions.
        # Move to a cell only when the reported row and caption are unambiguous.
        self._unmark_cell()
        target = None
        first = messages[0]
        for table_key, (title, fields) in self.spec["tables"].items():
            match = re.match(rf"{re.escape(title)}\s*第\s*(\d+)\s*行(.*)", first)
            if match is None:
                continue
            target = self.selector
            self.selector.setCurrentIndex(self.selector.findData(table_key))
            reported_row, message = match.groups()
            row_indices = list(range(self.table.rowCount()))
            if self._compacts_activity_rows and message.startswith("："):
                row_indices = [index for index, row in enumerate(self.rows.get(table_key, ())) if any(row.values())]
            if 1 <= int(reported_row) <= len(row_indices):
                row = row_indices[int(reported_row) - 1]
                matching_basis = [column for column, (key, label, _) in enumerate(fields)
                                  if key.endswith(FACTOR_BASIS_SUFFIX)
                                  and message.startswith((f"的{label}", f"未填写“{label}”"))]
                matches = matching_basis or [column for column, (_, label, _) in enumerate(fields)
                                             if label.split("（")[0] in message]
                if len(matches) == 1:
                    column = matches[0]
                    label = annual_field_label(fields[column])
                    first = f"{title}第 {row + 1} 行 · {label}\n{message[1:]}" if message.startswith("：") else first
                    if "请填写有效的" in message and (item := self.table.item(row, column)):
                        if entered := item.text().strip():
                            first += f" 当前填写“{self._display_invalid_value(entered)}”，例如可填写 12.5。"
                    self._mark_cell(row, column, first, select=True)
                else:
                    first_column = next(index for index in range(self.table.columnCount())
                                        if not self.table.isColumnHidden(index))
                    self.table.setCurrentCell(row, first_column)
                    self.table.scrollTo(self.table.model().index(row, first_column))
                target = self.table
            break
        else:
            if ("四位" in first and "年" in first) or first.startswith("核算年度"):
                target = self.fields["year"]
            elif not self.confirm.isChecked() and "边界" in first and ("确认" in first or "勾选" in first):
                target = self.confirm
            else:
                basis = [self.fields[key] for key, label, _ in self.spec["headers"]
                         if key.endswith(FACTOR_BASIS_SUFFIX)
                         and (f"的{label}" in first or f"未填写“{label}”" in first)]
                matches = basis or [edit for edit in self.fields.values()
                                    if edit.accessibleName().split("（")[0] in first]
                if len(matches) == 1:
                    target = matches[0]
        self._show_feedback("请核对填报数据\n" + "\n".join((first, *messages[1:])), "error", target=target)

    def _clear_result(self,*args):
        if hasattr(self,"feedback"):
            self._unmark_cell()
            self._feedback_target = None
            self.feedback.clear()
            self.feedback.hide()
            self.view_record.hide()
            self._import_details_button.hide()

    def _factor_library_context(self, *, activity=None, conditions=None, parameter=None):
        try:
            year = year_number(self.fields["year"].text().strip())
        except ValueError:
            year = None
        actual_conditions = {key: self.fields[key].text().strip() for key, _, _ in self.spec["headers"] if key in self.fields}
        actual_conditions.update(conditions or {})
        market_purchase = qualified_market_purchase_condition(
            self.standard_id, self.rows, scope_confirmed=self.confirm.isChecked(),
        )
        if market_purchase:
            actual_conditions["has_market_purchase"] = market_purchase
        return FactorLibraryContext(
            self.standard_id, self.standard_version, year,
            activity=activity,
            conditions={key: value for key, value in actual_conditions.items() if value},
            parameter=parameter,
        )

    def _open_factor_library(self):
        self._capture()
        self.factor_library_requested.emit(self._factor_library_context(), self.project_factor_library)

    def _open_row_factor_library(self):
        row = self.table.currentRow()
        if row < 0:
            return
        self._capture()
        column = self.table.currentColumn()
        fields = self.spec["tables"][self.current_table][1]
        field = fields[column][0] if 0 <= column < len(fields) else ""
        basis_fields = {key for key, _, _ in fields if key.endswith(FACTOR_BASIS_SUFFIX)}
        parameter = field.removesuffix(FACTOR_BASIS_SUFFIX)
        if f"{parameter}{FACTOR_BASIS_SUFFIX}" not in basis_fields:
            parameter = None
        context = self._factor_library_context(
            activity=self.current_table, conditions=self.rows[self.current_table][row],
            parameter=parameter,
        )
        self.factor_library_requested.emit(context, self.table)

    def _restore_activity_caption(self):
        # A search fragment must never become the identity of a different activity.
        self.selector.setEditText(self.selector.itemText(self.selector.currentIndex()))

    def _capture(self):
        if self.current_table is None:
            return
        fields=self.spec["tables"][self.current_table][1]
        self.rows[self.current_table]=[
            {key:(item.text().strip() if (item:=self.table.item(r,c)) else "")
             for c,(key,_,_) in enumerate(fields)}
            for r in range(self.table.rowCount())
        ]

    def _switch(self,*args):
        if self._feedback_target in (self.table, self.selector):
            self._clear_result()
        self._capture()
        self.current_table=self.selector.currentData()
        fields=self.spec["tables"][self.current_table][1]
        guidance = table_guidance(self.standard_id, self.current_table)
        self.method_guidance.setText(guidance)
        self.method_guidance.setVisible(bool(guidance))
        self.table.blockSignals(True)
        try:
            self.table.clearContents()
            for column in range(self.table.columnCount()):
                self.table.showColumn(column)
            self.table.setColumnCount(len(fields))
            self.table.setHorizontalHeaderLabels([annual_field_label(field) for field in fields])
            rows=self.rows.get(self.current_table,[])
            self.table.setRowCount(len(rows))
            for r,row in enumerate(rows):
                for c,(key,_,_) in enumerate(fields):
                    self.table.setItem(r,c,QTableWidgetItem(str(row.get(key,""))))
            self.table.resizeColumnsToContents()
            for c, field in enumerate(fields):
                item=self.table.horizontalHeaderItem(c)
                choices = self.spec.get("field_choices", {}).get(field[0])
                item.setData(Qt.ItemDataRole.UserRole, choices)
                if field[0].endswith(FACTOR_BASIS_SUFFIX):
                    tip = factor_column_help(self.standard_id, self.current_table, field, fields)
                    example = factor_column_examples(self.standard_id, self.current_table, field, fields)[0]
                    item.setData(_ActivityChoiceDelegate.EXAMPLE_ROLE, example)
                else:
                    tip = ordinary_column_help(field)
                    item.setData(_ActivityChoiceDelegate.EXAMPLE_ROLE, None)
                item.setToolTip(tip)
                item.setData(Qt.ItemDataRole.AccessibleDescriptionRole, tip)
                self.table.setColumnWidth(c,min(340,max(100,self.table.columnWidth(c))))
        finally:
            self.table.blockSignals(False)
        self._update_identifier_column()
        self.row_factor_library.setEnabled(self.table.currentRow() >= 0)

    def _update_identifier_column(self, *_args):
        fields = self.spec["tables"][self.current_table][1]
        id_column = next((index for index, field in enumerate(fields) if optional_id(field)), None)
        self.show_identifiers.setVisible(id_column is not None)
        if id_column is not None:
            self.table.setColumnHidden(id_column, not self.show_identifiers.isChecked())

    def _add(self):
        self._clear_result()
        r=self.table.rowCount()
        self.table.insertRow(r)
        column = next(index for index in range(self.table.columnCount()) if not self.table.isColumnHidden(index))
        self.table.setCurrentCell(r,column)
        self.table.edit(self.table.model().index(r,column))

    def _remove(self):
        if self.table.currentRow()>=0:
            self._clear_result()
            self.table.removeRow(self.table.currentRow())

    def canonical(self):
        self._capture()
        header={key:e.text().strip() for key,e in self.fields.items()}
        header["scope_confirmed"]=self.confirm.isChecked()
        # Untouched tables have the same meaning before and after a visit.
        tables={key: self.rows.get(key,[]) for key in self.spec["tables"]}
        return EnterpriseInput.make(self.standard_id,self.unit_id,header,tables)

    def _load(self,value):
        data=value.unpack()
        for key,e in self.fields.items():
            value_text = data["header"].get(key)
            if isinstance(value_text,bool):
                value_text="是" if value_text else "否"
            e.setText("" if value_text is None else str(value_text))
        self.confirm.setChecked(data["header"].get("scope_confirmed") is True)
        self.current_table=None
        self.rows=data["tables"]
        self._switch()
        self._clear_result()

    def _workspace(self,value):
        name=self.fields["enterprise_name"].text().strip() or self.spec["title"]
        unit=AccountingUnitWorkspace(self.unit_id,name,AccountingUnitType.WHOLE_SITE,0,{},
            record_ids=self.links,canonical_input=value)
        return ProjectWorkspace(self.project_id,name,self.unit_id,(unit,), self.standard_id, self.standard_version, self.revision)

    def save_project(self):
        if self.projects is None:
            self._show_feedback("本次会话未配置项目存储。")
            return False
        if not self._can_write_project():
            return False
        self._commit_active_cell()
        value=self.canonical()
        try:
            saved_project = self.projects.save(self._workspace(value))
            self.revision = saved_project.revision
        except ProjectWorkspaceReadOnlyError:
            self._show_project_recovery()
            return False
        except Exception as exc:
            self._show_feedback(f"项目保存失败：{exc}", "error")
            return False
        self.saved=value
        self._show_feedback("项目已保存。")
        return True

    def new_project(self):
        if not self.confirm_project_close():
            return
        self.project_id=f"project.{uuid4().hex}"
        self.unit_id=f"unit.{uuid4().hex}"
        self.links=()
        self.saved=None
        self.revision=None
        self._load(EnterpriseInput.make(self.standard_id,self.unit_id,{},{}))
        self.initial=self.canonical()
        self._show_project_recovery()

    def show_project_manager(self):
        if not self.projects:
            return
        try:
            projects = [
                project for project in self.projects.list_all()
                if project.standard_identity == (self.standard_id, self.standard_version)
            ]
            recovery_ids = project_recovery_ids(self.projects)
        except Exception:
            self._show_feedback(PROJECT_READ_ERROR, "error")
            return
        if not projects:
            self._show_feedback("此行业尚无已保存项目。")
            return
        labels = [
            f"{i}　{project.name}" + ("（待恢复，只读）" if project.project_id in recovery_ids else "")
            for i, project in enumerate(projects, 1)
        ]
        dialog = InputDialog(self)
        dialog.setObjectName("annualOpenProjectDialog")
        dialog.setWindowTitle("打开项目")
        dialog.setLabelText("选择项目，也可输入名称关键词搜索")
        dialog.setOkButtonText("打开项目")
        dialog.setComboBoxItems(labels)
        dialog.setComboBoxEditable(True)
        search = dialog.findChild(QComboBox)
        search.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        search.completer().setFilterMode(Qt.MatchFlag.MatchContains)
        search.completer().setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        search.lineEdit().selectAll()

        def open_selected_project():
            title = search.currentText()
            if title in labels:
                self.open_project(projects[labels.index(title)].project_id)
            else:
                self._show_feedback("请从搜索结果中选择一个已保存的项目。", "warning")

        dialog.accepted.connect(open_selected_project)
        dialog.finished.connect(dialog.deleteLater)
        dialog.open()

    def open_project(self,project_id):
        try:
            project = self.projects.get(project_id) if self.projects else None
        except Exception:
            self._show_feedback(PROJECT_READ_ERROR, "error")
            return
        if project is None:
            self._show_feedback("未找到项目。")
            return
        if project.standard_identity != (self.standard_id, self.standard_version) or len(project.units) != 1:
            self._show_feedback("项目与当前行业或核算边界不匹配。", "error")
            return
        unit=project.units[0]
        value=unit.canonical_input
        if not isinstance(value,EnterpriseInput) or value.standard_id!=self.standard_id:
            self._show_feedback("项目与当前行业不匹配。", "error")
            return
        if self.canonical() != (self.saved or self.initial) and not self.confirm_project_close():
            return
        self.project_id=project.project_id
        self.unit_id=unit.unit_id
        self.links=unit.record_ids
        self.revision=project.revision
        self._load(value)
        self.saved=value
        self._show_project_recovery(project.name)
        self.view_record.setVisible(bool(self.links))
        self._show_feedback("已打开项目。")

    open_project_from_home=open_project

    def _show_project_recovery(self, project_name=None):
        name = project_name or self.fields["enterprise_name"].text().strip() or self.spec["title"]
        read_only = self.project_recovery_notice.refresh(self.projects, self.project_id, name)
        for control in self._project_editors:
            if isinstance(control, QLineEdit):
                control.setReadOnly(read_only)
            else:
                control.setEnabled(not read_only)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers if read_only else self._default_edit_triggers
        )

    def _can_write_project(self):
        try:
            assert_project_writable(self.projects, self.project_id)
        except ProjectWorkspaceReadOnlyError:
            self._show_project_recovery()
            self._show_feedback("项目有待恢复的核算记录关联，仅可查看。")
            return False
        except (ProjectWorkspaceRepositoryError, OSError):
            self._show_feedback(PROJECT_STATUS_ERROR, "error")
            return False
        return True

    def _commit_active_cell(self):
        focus = QApplication.focusWidget()
        if focus is not None and self.table.viewport().isAncestorOf(focus):
            focus.clearFocus()

    def confirm_project_close(self):
        # Closing the window can reach this check before Qt commits the cell.
        self._commit_active_cell()
        if self.canonical()==(self.saved or self.initial):
            return True
        choice=MessageBox.question(self,"保存项目","是否保存本次输入？",
            MessageBox.StandardButton.Save|MessageBox.StandardButton.Discard|MessageBox.StandardButton.Cancel,
            MessageBox.StandardButton.Cancel)
        if choice==MessageBox.StandardButton.Save:
            return self.save_project()
        return choice==MessageBox.StandardButton.Discard

    def preview(self):
        self._run(False)

    def calculate(self):
        self._run(True)

    def _run(self,formal):
        if formal and not self._can_write_project():
            return
        self._commit_active_cell()
        value=self.canonical()
        if formal and self.formal is None:
            self._show_feedback("当前无法生成核算记录。", "error")
            return
        if formal and value != self.saved:
            self._show_feedback(SAVE_BEFORE_CALC, "warning", target=self.save_button)
            return
        try:
            outcome=(self.formal if formal else self.calculator).calculate(value)
        except (ValueError,RuntimeError) as exc:
            self._show_feedback(str(exc), "error")
            return
        if not outcome.successful:
            self._show_calculation_problems([p.message for p in outcome.problems])
            return
        total=display_amount(outcome.result.total_amount)
        text=("年度排放量" if formal else "预览 · 年度排放量")+f"　{total} {outcome.result.total_unit}"
        if outcome.evidence is not None:
            trace = json.loads(outcome.evidence.trace_snapshot_json)
            disclosures = trace.get("separate_information", ())
            if disclosures:
                lines = [
                    f"{row['label']}　{row['value']} {row['unit']}".rstrip()
                    for row in disclosures
                ]
                text += "\n单独报告事项\n" + "\n".join(lines)
        if outcome.problems:
            text+="\n"+"\n".join(p.message for p in outcome.problems)
        if formal:
            rec=outcome.record.record_id
            self.links=(*self.links,rec)
            workspace = self._workspace(value)
            try:
                linked_project = self.projects.save_after_record(workspace, rec)
                if workspace_revision_merged(workspace, linked_project):
                    text += "\n记录已关联。请重新打开项目以继续编辑。"
                else:
                    self.revision = linked_project.revision
            except Exception as exc:
                status, guidance = project_association_notice(exc, editor_can_save=True)
                text += f"\n{status}\n{guidance}"
            self.record_created.emit(rec)
            self.view_record.show()
        self._show_feedback(text, "warning" if outcome.problems else "info")

    def _view_record(self):
        if self.links:
            self.record_requested.emit(self.links[-1])

    def _template(self):
        selection = choose_excel_template_path(self, EXPORT_ANNUAL_TEMPLATE, f"{self.spec['title']}填报模板.xlsx")
        if selection:
            path, overwrite = selection
            try:
                self.workbook.write_template(path, overwrite=overwrite)
                self._show_feedback(f"已{EXPORT_ANNUAL_TEMPLATE}。")
            except FileExistsError:
                self._show_feedback(f"{EXPORT_PATH_OCCUPIED_MESSAGE}\n{path}", "error")
            except (OSError,ValueError) as exc:
                self._show_feedback(str(exc), "error")

    def focus_workbook_import(self):
        if self.import_button.isVisible():
            self.import_button.setFocus(Qt.FocusReason.OtherFocusReason)
            self._reveal_widgets(self.import_button)

    def _import_problem_text(self, problem, *, full_value=False):
        raw = problem.original if full_value else self._display_invalid_value(problem.original)
        separator = "\n" if full_value else " · "
        return (f"{problem.sheet} · 第 {problem.excel_row} 行（{problem.cell}）· {problem.field_label}"
                f"{separator}原值“{raw}”。{problem.message}")

    def _show_import_problem_list(self):
        dialog = QDialog(self)
        dialog.setObjectName("annualImportProblemsDialog")
        dialog.setWindowTitle("工作簿数值格式问题")
        dialog.resize(680, 420)
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit(dialog)
        details.setAccessibleName("按工作表列出的数值格式问题")
        details.setReadOnly(True)
        details.setPlainText("\n\n".join(self._import_problem_text(problem, full_value=True)
                                        for problem in self._import_problems))
        layout.addWidget(details)
        self._button(layout, "关闭", dialog.accept)
        dialog.finished.connect(lambda: self._import_details_button.setFocus(Qt.FocusReason.OtherFocusReason))
        dialog.finished.connect(dialog.deleteLater)
        dialog.open()

    def _show_import_problems(self, problems, *, loaded):
        self._import_problems = problems
        target = self.import_button
        first = problems[0]
        if loaded and first.table_key is None:
            target = self.fields[first.field_key]
        elif loaded:
            self.selector.setCurrentIndex(self.selector.findData(first.table_key))
            fields = self.spec["tables"][first.table_key][1]
            column = next(i for i, field in enumerate(fields) if field[0] == first.field_key)
            self._mark_cell(first.input_row, column, self._import_problem_text(first), select=True)
            target = self.table
        guidance = ("已载入填报页，请修正后试算预览，或修正工作簿后重新导入。" if loaded else
                    "请在工作簿中修正列出的问题，再重新导入。")
        messages = [f"发现 {len(problems)} 处数值格式问题。{guidance}",
                    *(self._import_problem_text(problem) for problem in problems[:3])]
        self._show_feedback("\n".join(messages), "error", target=target, reveal=False)
        if len(problems) > 3 or any(len(problem.original) > 40 for problem in problems):
            if target is self.import_button:
                self._import_actions.addWidget(self._import_details_button)
            else:
                layout = self.feedback.parentWidget().layout()
                layout.insertWidget(layout.indexOf(self.feedback) + 1, self._import_details_button)
            self._import_details_button.show()
        self._focus_feedback()

    def _import(self):
        if not self._can_write_project():
            return
        path,_=QFileDialog.getOpenFileName(self,IMPORT_ANNUAL_TEMPLATE,"","Excel (*.xlsx)")
        if not path:
            return
        try:
            value, problems = self.workbook.read_input_with_diagnostics(Path(path), self.unit_id)
            if value is None:
                self._show_import_problems(problems, loaded=False)
                return
            if self.canonical() != (self.saved or self.initial) and not self.confirm_project_close():
                return
            self._load(value)
            if problems:
                self._show_import_problems(problems, loaded=True)
            else:
                self.preview()
        except (OSError,ValueError) as exc:
            self._show_feedback(str(exc), "error", target=self.import_button)
