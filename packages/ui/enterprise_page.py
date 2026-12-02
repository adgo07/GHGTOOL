"""Annual enterprise inputs, saved canonical projects and append-only calculation."""
import json
from uuid import uuid4
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMenu, QPushButton, QSizePolicy, QStyledItemDelegate, QTableWidget, QTableWidgetItem, QToolButton, QWidget)

from packages.application.enterprise_accounting import COMMON_FIELDS, EnterpriseInput, industry_module
from packages.application.factor_library_context import FactorLibraryContext, qualified_market_purchase_condition
from packages.application.project_workspaces import (
    AccountingUnitType, AccountingUnitWorkspace, ProjectWorkspace,
    ProjectWorkspaceReadOnlyError, ProjectWorkspaceRepositoryError,
)
from packages.application.reporting.industry_display import display_amount
from packages.standards.industry_enterprise_inputs import year_number
from packages.standards.industry_factor_policy import FACTOR_BASIS_HELP, FACTOR_BASIS_SUFFIX
from .business_page_style import InfoTip, surface
from .export_location import EXPORT_PATH_OCCUPIED_MESSAGE, choose_excel_template_path
from .project_feedback import (
    ProjectRecoveryNotice, assert_project_writable, project_association_notice,
    project_recovery_ids, workspace_revision_merged,
)
from .dialogs import InputDialog, MessageBox
from .pages import BasePage
from .view_models import AppRoute


class _ActivityChoiceDelegate(QStyledItemDelegate):
    """Use the form's choices when editing a categorical activity column."""

    def createEditor(self, parent, option, index):
        choices = index.model().headerData(index.column(), Qt.Orientation.Horizontal, Qt.ItemDataRole.UserRole)
        if not choices:
            return super().createEditor(parent, option, index)
        editor = QComboBox(parent)
        editor.setAccessibleName(index.model().headerData(index.column(), Qt.Orientation.Horizontal))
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
        self._project_editors = []
        title = self.spec["title"]
        self.add_header(presentation.display_title(title) if presentation is not None else title)
        self.project_recovery_notice = ProjectRecoveryNotice(self)
        self.project_recovery_notice.record_requested.connect(self.record_requested)
        self.body_layout.addWidget(self.project_recovery_notice)
        self.header_actions.addWidget(InfoTip("因子取值依据填写示例", FACTOR_BASIS_HELP, self))
        self.project_factor_library = self._button(self.header_actions,"查看参数与因子",self._open_factor_library)
        self.body_layout.setSpacing(12)
        self._attach_subcalculations(runtime)
        form=QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        identity_card, identity_layout = surface("企业与核算边界", self)
        identity_layout.addLayout(form)
        self.body_layout.addWidget(identity_card)
        for key,label,unit in (*COMMON_FIELDS,*self.spec["headers"]):
            if key=="scope_confirmed":
                self.confirm=QCheckBox("已核对年度边界和全部活动",self)
                self.confirm.setToolTip(label)
                self.confirm.setAccessibleDescription(label)
                self.confirm.toggled.connect(self._clear_result)
                continue
            edit,control,caption=self._header_input(key,label,unit,module)
            edit.setAccessibleName(caption)
            if key.endswith(FACTOR_BASIS_SUFFIX):
                edit.setPlaceholderText("填写来源及可核对的依据")
                edit.setAccessibleDescription(FACTOR_BASIS_HELP)
            edit.textChanged.connect(self._clear_result)
            self.fields[key]=edit
            self._project_editors.append(control)
            field_label=QLabel(caption,self)
            field_label.setWordWrap(True)
            field_label.setMaximumWidth(225)
            field_label.setBuddy(edit)
            form.addRow(field_label,control)
        identity_layout.addWidget(self.confirm)
        activity_card, activity_layout = surface("活动数据", self)
        self.body_layout.addWidget(activity_card)
        tools=QHBoxLayout()
        self.selector=QComboBox(self)
        self.selector.setAccessibleName("活动明细类型")
        self.selector.setMinimumContentsLength(8)
        self.selector.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.selector.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
        for key,(name,_) in self.spec["tables"].items():
            self.selector.addItem(name,key)
            self.selector.setItemData(self.selector.count()-1,name,Qt.ItemDataRole.ToolTipRole)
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
        self.factor_guidance = QLabel("本表的因子须填写取值依据。选用国家库时请核对适用对象、期间和地域。", self)
        self.factor_guidance.setWordWrap(True)
        self.factor_guidance.setObjectName("factorSourceHint")
        activity_layout.addWidget(self.factor_guidance)
        self.table=QTableWidget(self)
        self.table.setAccessibleName("活动明细")
        if self.spec.get("field_choices"):
            self.table.setItemDelegate(_ActivityChoiceDelegate(self.table))
        self.table.itemChanged.connect(self._clear_result)
        self.table.currentCellChanged.connect(
            lambda row, _column, _previous_row, _previous_column: self.row_factor_library.setEnabled(row >= 0)
        )
        self.table.setMinimumHeight(165)
        self._default_edit_triggers = self.table.editTriggers()
        self.table.setAlternatingRowColors(True)
        activity_layout.addWidget(self.table)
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
        self.body_layout.addWidget(review_card)
        files=QHBoxLayout()
        self._button(files,"新建项目",self.new_project)
        self._button(files,"打开项目",self.show_project_manager)
        self._project_editors.append(self._button(files,"保存项目",self.save_project))
        review_layout.addLayout(files)
        imports=QHBoxLayout()
        self._button(imports,"下载输入模板",self._template)
        self._project_editors.append(self._button(imports,"导入已填模板",self._import))
        review_layout.addLayout(imports)
        actions=QHBoxLayout()
        self._button(actions,"预览结果",self.preview)
        calculate_button = self._button(actions,"计算并保存记录",self.calculate)
        calculate_button.setProperty("visualRole", "primary")
        self._project_editors.append(calculate_button)
        self.view_record=self._button(actions,"查看记录",self._view_record)
        self.view_record.hide()
        review_layout.addLayout(actions)
        calculation_hint = "保存项目后，每次计算成功都会新增一条不可编辑的记录。"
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
        review_layout.addWidget(self.feedback)
        self._switch()
        self.initial=self.canonical()

    def _attach_subcalculations(self,runtime):
        from packages.application.industry_review import formulas_for
        standard=next((row[0] for row in runtime.catalog.search_standards() if row[0].standard_id==self.standard_id),None)
        if standard is None:
            return
        formulas=formulas_for(self.standard_id)
        if formulas:
            from .industry_review import IndustryReviewDialog
            def review():
                dialog=IndustryReviewDialog(standard,formulas,self)
                dialog.exec()
                dialog.deleteLater()
            self._button(self.header_actions,"分项试算",review)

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
            caption=label.split("（")[0] if "（" in label else label
            if "选填" in label:
                caption+="（选填）"
            combo.setAccessibleName(caption)
            return combo.lineEdit(),combo,caption
        edit=QLineEdit(self)
        if key not in ("absent_sources","transport_modes"):
            return edit,edit,label+(f"（{unit}）" if unit else "")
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

    def _show_feedback(self, text: str, kind: str = "info") -> None:
        self.feedback.setProperty("severity", kind)
        self.feedback.style().unpolish(self.feedback)
        self.feedback.style().polish(self.feedback)
        self.feedback.setText(text)
        self.feedback.show()

    def _clear_result(self,*args):
        if hasattr(self,"feedback"):
            self.feedback.clear()
            self.feedback.hide()
            self.view_record.hide()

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
        self._capture()
        self.current_table=self.selector.currentData()
        fields=self.spec["tables"][self.current_table][1]
        self.factor_guidance.setVisible(any(key.endswith(FACTOR_BASIS_SUFFIX) for key, _, _ in fields))
        self.selector.setToolTip(self.selector.currentText())
        self.table.blockSignals(True)
        try:
            self.table.clearContents()
            self.table.setColumnCount(len(fields))
            self.table.setHorizontalHeaderLabels([label+(f"（{unit}）" if unit else "") for _,label,unit in fields])
            rows=self.rows.get(self.current_table,[])
            self.table.setRowCount(len(rows))
            for r,row in enumerate(rows):
                for c,(key,_,_) in enumerate(fields):
                    self.table.setItem(r,c,QTableWidgetItem(str(row.get(key,""))))
            self.table.resizeColumnsToContents()
            for c in range(len(fields)):
                item=self.table.horizontalHeaderItem(c)
                choices = self.spec.get("field_choices", {}).get(fields[c][0])
                item.setData(Qt.ItemDataRole.UserRole, choices)
                item.setToolTip(FACTOR_BASIS_HELP if fields[c][0].endswith(FACTOR_BASIS_SUFFIX) else item.text())
                self.table.setColumnWidth(c,min(340,max(100,self.table.columnWidth(c))))
        finally:
            self.table.blockSignals(False)
        self.row_factor_library.setEnabled(self.table.currentRow() >= 0)

    def _add(self):
        r=self.table.rowCount()
        self.table.insertRow(r)
        self.table.setCurrentCell(r,0)
        self.table.edit(self.table.model().index(r,0))
        self._clear_result()

    def _remove(self):
        if self.table.currentRow()>=0:
            self.table.removeRow(self.table.currentRow())
            self._clear_result()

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
            self._show_feedback("无法读取已保存项目。请检查本地项目数据后重试。", "error")
            return
        if not projects:
            self._show_feedback("此行业尚无已保存项目。")
            return
        labels = [
            f"{i}　{project.name}" + ("（待恢复，只读）" if project.project_id in recovery_ids else "")
            for i, project in enumerate(projects, 1)
        ]
        title,accepted=InputDialog.getItem(self,"打开项目","已保存的项目",labels,editable=False)
        if accepted:
            self.open_project(projects[labels.index(title)].project_id)

    def open_project(self,project_id):
        try:
            project = self.projects.get(project_id) if self.projects else None
        except Exception:
            self._show_feedback("无法读取所选项目。请检查本地项目数据后重试。", "error")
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
            self._show_feedback("无法检查项目是否可写。请检查本地项目数据后重试。", "error")
            return False
        return True

    def confirm_project_close(self):
        focus = QApplication.focusWidget()
        if focus is not None and self.table.viewport().isAncestorOf(focus):
            # Closing the window can reach this check before Qt commits the cell.
            focus.clearFocus()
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
        value=self.canonical()
        if formal and self.formal is None:
            self._show_feedback("当前无法保存核算记录。", "error")
            return
        if formal and value != self.saved:
            self._show_feedback("请先保存项目。", "warning")
            return
        try:
            outcome=(self.formal if formal else self.calculator).calculate(value)
        except (ValueError,RuntimeError) as exc:
            self._show_feedback(str(exc), "error")
            return
        if not outcome.successful:
            self._show_feedback("请核对填报数据\n" + "\n".join(p.message for p in outcome.problems), "error")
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
        selection = choose_excel_template_path(self, "保存企业输入模板", f"{self.spec['title']}年度输入.xlsx")
        if selection:
            path, overwrite = selection
            try:
                self.workbook.write_template(path, overwrite=overwrite)
                self._show_feedback("企业输入模板已保存。")
            except FileExistsError:
                self._show_feedback(f"{EXPORT_PATH_OCCUPIED_MESSAGE}\n{path}", "error")
            except (OSError,ValueError) as exc:
                self._show_feedback(str(exc), "error")

    def _import(self):
        if not self._can_write_project():
            return
        path,_=QFileDialog.getOpenFileName(self,"导入企业输入模板","","Excel (*.xlsx)")
        if not path:
            return
        try:
            value = self.workbook.read_input(Path(path), self.unit_id)
            if self.canonical() != (self.saved or self.initial) and not self.confirm_project_close():
                return
            self._load(value)
            self.preview()
        except (OSError,ValueError) as exc:
            self._show_feedback(str(exc), "error")
