"""Standard-specific subcalculation and input-workbook preview."""
from packages.application.reporting.industry_display import display_amount
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget)

from packages.application.industry_workbook import read_industry_workbook, write_industry_template
from .export_location import EXPORT_PATH_OCCUPIED_MESSAGE, choose_excel_template_path


class IndustryReviewDialog(QDialog):
    def __init__(self, standard, formulas, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"分项试算 · {standard.standard_number}")
        self.resize(720, 600)
        self.standard = standard
        self.formulas = formulas
        self.drafts = {}
        self.fields = {}
        self.selected = None
        root = QVBoxLayout(self)
        self.methods = QComboBox(self)
        self.methods.setAccessibleName("选择核算分项")
        self.methods.addItems([f.title for f in formulas])
        method_form = QFormLayout()
        method_form.addRow("核算分项", self.methods)
        root.addLayout(method_form)
        self.clause = QLabel(self)
        self.clause.setWordWrap(True)
        root.addWidget(self.clause)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        self.scroll = scroll
        root.addWidget(scroll, 1)
        actions = QHBoxLayout()
        self.calculate_button = QPushButton("试算本项",self)
        self.calculate_button.clicked.connect(self.calculate)
        actions.addWidget(self.calculate_button)
        actions.addStretch()
        for label, callback in (("下载分项模板",self.save_template),("预览已填模板",self.import_template)):
            button = QPushButton(label,self)
            button.clicked.connect(callback)
            actions.addWidget(button)
        root.addLayout(actions)
        self.result = QLabel(self)
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        self.result.setWordWrap(True)
        self.result.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        root.addWidget(self.result)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close,self)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.methods.currentIndexChanged.connect(self.show_method)
        self.show_method(0)

    def show_method(self,index):
        if self.selected is not None:
            self.drafts[self.selected.key] = {key:field.text() for key,field in self.fields.items()}
        self.selected = self.formulas[index]
        self.fields = {}
        panel = QWidget()
        form = QFormLayout(panel)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.clause.setText(f"{self.selected.clause}  ·  本项结果单位 {self.selected.unit}")
        for field in self.selected.fields:
            editor = QLineEdit(panel)
            label = f"{field.label}（{field.unit}）"
            editor.setAccessibleName(label)
            editor.setText(self.drafts.get(self.selected.key,{}).get(field.key,""))
            editor.textChanged.connect(self.result.clear)
            self.fields[field.key] = editor
            form.addRow(label,editor)
        self.scroll.setWidget(panel)
        self.result.clear()

    def calculate(self):
        values = {k:e.text() for k,e in self.fields.items()}
        try:
            amount = self.selected.calculate(values)
        except ValueError as exc:
            self.result.setText(str(exc))
            return
        self.result.setText(f"{self.selected.title}　{display_amount(amount)} {self.selected.unit}")
        self.result.setToolTip(str(amount))

    def save_template(self):
        filename = self.standard.standard_number.replace("/", "") + " 分项输入.xlsx"
        selection = choose_excel_template_path(self, "保存输入模板", filename)
        if selection:
            path, overwrite = selection
            try:
                write_industry_template(
                    path, self.standard.standard_id, self.standard.standard_number, self.formulas, overwrite=overwrite
                )
                self.result.setText("已保存分项输入模板。")
            except FileExistsError:
                self.result.setText(f"{EXPORT_PATH_OCCUPIED_MESSAGE}\n{path}")
            except (OSError,ValueError) as exc:
                self.result.setText(str(exc))

    def import_template(self):
        name,_ = QFileDialog.getOpenFileName(self,"预览分项输入","","Excel 工作簿 (*.xlsx)")
        if not name:
            return
        try:
            rows = read_industry_workbook(Path(name),self.standard.standard_id,self.formulas)
        except (OSError,ValueError) as exc:
            self.result.setText(str(exc))
            return
        if not rows:
            self.result.setText("工作簿没有已填明细。")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("分项预览")
        dialog.resize(720,460)
        layout = QVBoxLayout(dialog)
        table = QTableWidget(len(rows),4,dialog)
        table.setAccessibleName("分项试算预览")
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setHorizontalHeaderLabels(("分项","明细","试算值","单位"))
        for n,row in enumerate(rows):
            for col,text in enumerate((row.method,row.label,display_amount(row.amount),row.unit)):
                item=QTableWidgetItem(text)
                if col==2:
                    item.setToolTip(str(row.amount))
                table.setItem(n,col,item)
        table.resizeColumnsToContents()
        layout.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, dialog)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()
