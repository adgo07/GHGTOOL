"""Show the national factor evidence saved with a calculation record."""

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QLabel, QPushButton, QScrollArea, QToolButton, QVBoxLayout, QWidget

from packages.core.models import ParameterSnapshot


def show_record_national_references(parent: QWidget, snapshots: tuple[ParameterSnapshot, ...]) -> None:
    adopted = tuple(snapshot for snapshot in snapshots if snapshot.national_factor is not None)
    if not adopted:
        return
    dialog = QDialog(parent)
    dialog.setWindowTitle("国家库采用依据")
    dialog.resize(720, 570)
    layout = QVBoxLayout(dialog)
    choice = QComboBox(dialog)
    choice.setAccessibleName("记录中的因子")
    layout.addWidget(choice)
    scroll = QScrollArea(dialog)
    scroll.setWidgetResizable(True)
    host = QWidget(scroll)
    details = QFormLayout(host)
    details.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    scroll.setWidget(host)
    layout.addWidget(scroll, 1)
    close = QPushButton("关闭", dialog)
    close.clicked.connect(dialog.accept)
    layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
    for index, snapshot in enumerate(adopted, 1):
        choice.addItem(f"{index}. {snapshot.value_used} {snapshot.unit_used}")
    choice.setVisible(len(adopted) > 1)

    def show_revision(index: int) -> None:
        if index < 0:
            return
        while details.rowCount():
            details.removeRow(0)
        snapshot = adopted[index]
        evidence = snapshot.national_factor
        rows = (
            ("采用值", f"{snapshot.value_used} {snapshot.unit_used}"),
            ("采用说明", snapshot.selection_reason),
            ("来源原值", f"{evidence.original_value} {evidence.original_unit}"),
            ("来源资料版本", snapshot.source_version),
            ("因子年份", str(snapshot.factor_year) if snapshot.factor_year else None),
            ("因子发布日期", evidence.published_at.isoformat() if evidence.published_at else None),
            ("原文定位", snapshot.source_location),
        )
        advanced_rows = (
            ("条目编号及修订", f"{evidence.verification_id} · 第 {evidence.entry_revision} 版"),
            ("绑定编号及修订", f"{evidence.binding_id} · 第 {evidence.binding_revision} 版"),
            ("国家库资产版本", evidence.asset_version),
            ("国家库资产 SHA-256", evidence.asset_sha256),
        )
        def add_rows(form, entries):
            for caption, value in entries:
                label = QLabel(value or "当时未记录", host)
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                label.setWordWrap(True)
                form.addRow(caption, label)

        add_rows(details, rows)
        advanced = QWidget(host)
        advanced_form = QFormLayout(advanced)
        add_rows(advanced_form, advanced_rows)
        advanced.hide()
        toggle = QToolButton(host)
        toggle.setText("高级信息（供审计）")
        toggle.setCheckable(True)
        toggle.toggled.connect(advanced.setVisible)
        details.addRow(toggle)
        details.addRow(advanced)
        url = QUrl(evidence.source_url)
        if url.isValid() and url.scheme() in {"https", "http"} and url.host():
            official = QPushButton("打开记录中的官方来源页面", host)
            official.clicked.connect(lambda _checked=False: QDesktopServices.openUrl(url))
            details.addRow(official)

    choice.currentIndexChanged.connect(show_revision)
    show_revision(choice.currentIndex())
    dialog.exec()
    dialog.deleteLater()
