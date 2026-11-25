"""Annual enterprise inputs, saved canonical projects and append-only calculation."""
from uuid import uuid4
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QWidget)

from packages.application.enterprise_accounting import COMMON_FIELDS, EnterpriseInput, industry_module
from packages.application.enterprise_workbook import read_enterprise_template, write_enterprise_template
from packages.application.project_workspaces import AccountingUnitType, AccountingUnitWorkspace, ProjectWorkspace
from .dialogs import InputDialog, MessageBox
from .pages import BasePage
from .view_models import AppRoute
from .industry_review import display_amount


class EnterpriseAccountingPage(BasePage):
    record_created = Signal(str)
    record_requested = Signal(str)

    def __init__(self,runtime,standard_id,*,project_service=None,parent=None,route=AppRoute.NEW_ACCOUNTING,**kwargs):
        super().__init__(route,parent)
        self.standard_id=standard_id
        self.projects=project_service
        self.calculator,self.formal,_=runtime.services(standard_id)
        self.spec=industry_module(standard_id).FORM_SPEC
        self.project_id=f"project.{uuid4().hex}"
        self.unit_id=f"unit.{uuid4().hex}"
        self.links=()
        self.saved=None
        self.current_table=None
        self.rows={}
        self.fields={}
        self.add_header(self.spec["title"])
        form=QFormLayout()
        self.body_layout.addLayout(form)
        for key,label,unit in (*COMMON_FIELDS,*self.spec["headers"]):
            if key=="scope_confirmed":
                self.confirm=QCheckBox(label,self)
                self.confirm.toggled.connect(self._clear_result)
                continue
            edit=QLineEdit(self)
            edit.setAccessibleName(label)
            edit.textChanged.connect(self._clear_result)
            self.fields[key]=edit
            form.addRow(label+(f"（{unit}）" if unit else ""),edit)
        tools=QHBoxLayout()
        self.selector=QComboBox(self)
        self.selector.setAccessibleName("活动明细类型")
        for key,(name,_) in self.spec["tables"].items():
            self.selector.addItem(name,key)
        tools.addWidget(self.selector,1)
        self._button(tools,"增加一行",self._add)
        self._button(tools,"删除选中行",self._remove)
        self.body_layout.addLayout(tools)
        self.table=QTableWidget(self)
        self.table.setAccessibleName("活动明细")
        self.table.itemChanged.connect(self._clear_result)
        self.table.setMinimumHeight(165)
        self.body_layout.addWidget(self.table)
        self.selector.currentIndexChanged.connect(self._switch)
        self.body_layout.addWidget(self.confirm)
        files=QHBoxLayout()
        self._button(files,"新建项目",self.new_project)
        self._button(files,"打开项目",self.show_project_manager)
        self._button(files,"下载企业模板",self._template)
        self._button(files,"导入企业模板",self._import)
        self._button(files,"保存项目",self.save_project)
        self.body_layout.addLayout(files)
        actions=QHBoxLayout()
        self._button(actions,"预览结果",self.preview)
        self._button(actions,"计算排放量并保存记录",self.calculate)
        self.view_record=self._button(actions,"查看记录",self._view_record)
        self.view_record.hide()
        self.body_layout.addLayout(actions)
        self.feedback=QLabel(self)
        self.feedback.setWordWrap(True)
        self.feedback.setTextFormat(Qt.TextFormat.PlainText)
        self.body_layout.addWidget(self.feedback)
        self._switch()
        self.initial=self.canonical()

    def _button(self,layout,title,callback):
        button=QPushButton(title,self)
        button.clicked.connect(callback)
        layout.addWidget(button)
        return button

    def _clear_result(self,*args):
        if hasattr(self,"feedback"):
            self.feedback.clear()
            self.view_record.hide()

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
        finally:
            self.table.blockSignals(False)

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
        return ProjectWorkspace(self.project_id,name,self.unit_id,(unit,))

    def save_project(self):
        if self.projects is None:
            self.feedback.setText("本次会话未配置项目存储。")
            return False
        value=self.canonical()
        try:
            self.projects.save(self._workspace(value))
        except Exception as exc:
            self.feedback.setText(f"项目保存失败：{exc}")
            return False
        self.saved=value
        self.feedback.setText("项目已保存。")
        return True

    def new_project(self):
        if not self.confirm_project_close():
            return
        self.project_id=f"project.{uuid4().hex}"
        self.unit_id=f"unit.{uuid4().hex}"
        self.links=()
        self.saved=None
        self._load(EnterpriseInput.make(self.standard_id,self.unit_id,{},{}))
        self.initial=self.canonical()

    def show_project_manager(self):
        if not self.projects:
            return
        projects=[p for p in self.projects.list_all() if any(
            isinstance(u.canonical_input,EnterpriseInput) and u.canonical_input.standard_id==self.standard_id for u in p.units)]
        if not projects:
            self.feedback.setText("此行业尚无已保存项目。")
            return
        labels=[f"{i}　{p.name}" for i,p in enumerate(projects,1)]
        title,accepted=InputDialog.getItem(self,"打开项目","已保存的项目",labels,editable=False)
        if accepted:
            self.open_project(projects[labels.index(title)].project_id)

    def open_project(self,project_id):
        project=self.projects.get(project_id) if self.projects else None
        if project is None:
            self.feedback.setText("未找到项目。")
            return
        unit=next(u for u in project.units if u.unit_id==project.active_unit_id)
        value=unit.canonical_input
        if not isinstance(value,EnterpriseInput) or value.standard_id!=self.standard_id:
            self.feedback.setText("项目与当前行业不匹配。")
            return
        if self.canonical() != (self.saved or self.initial) and not self.confirm_project_close():
            return
        self.project_id=project.project_id
        self.unit_id=unit.unit_id
        self.links=unit.record_ids
        self._load(value)
        self.saved=value
        self.feedback.setText("已打开项目。")

    open_project_from_home=open_project

    def confirm_project_close(self):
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
        value=self.canonical()
        if formal and (value!=self.saved or self.formal is None):
            self.feedback.setText("请先保存项目，并确认本机正式记录存储已启用。")
            return
        try:
            outcome=(self.formal if formal else self.calculator).calculate(value)
        except (ValueError,RuntimeError) as exc:
            self.feedback.setText(str(exc))
            return
        if not outcome.successful:
            self.feedback.setText("\n".join(p.message for p in outcome.problems))
            return
        total=display_amount(outcome.result.total_amount)
        text=("年度排放量" if formal else "预览 · 年度排放量")+f"　{total} {outcome.result.total_unit}"
        if outcome.problems:
            text+="\n"+"\n".join(p.message for p in outcome.problems)
        if formal:
            rec=outcome.record.record_id
            self.links=(*self.links,rec)
            try:
                self.projects.save_after_record(self._workspace(value),rec)
            except Exception as exc:
                text+=f"\n正式记录已保存，项目关联待恢复：{exc}"
            self.record_created.emit(rec)
            self.view_record.show()
        self.feedback.setText(text)

    def _view_record(self):
        if self.links:
            self.record_requested.emit(self.links[-1])

    def _template(self):
        path,_=QFileDialog.getSaveFileName(self,"保存企业输入模板",self.spec["title"]+"年度输入.xlsx","Excel (*.xlsx)")
        if path:
            try:
                write_enterprise_template(Path(path),self.standard_id,self.spec)
                self.feedback.setText("企业输入模板已保存。")
            except (OSError,ValueError) as exc:
                self.feedback.setText(str(exc))

    def _import(self):
        path,_=QFileDialog.getOpenFileName(self,"导入企业输入模板","","Excel (*.xlsx)")
        if not path:
            return
        try:
            header,tables=read_enterprise_template(Path(path),self.standard_id,self.spec)
            if self.canonical() != (self.saved or self.initial) and not self.confirm_project_close():
                return
            self._load(EnterpriseInput.make(self.standard_id,self.unit_id,header,tables))
            self.preview()
        except (OSError,ValueError) as exc:
            self.feedback.setText(str(exc))
