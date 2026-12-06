"""Show the national factor evidence saved with a calculation record."""

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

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
        details.addRow(QLabel("核算时采用的冻结依据", host))
        rows = (
            ("采用值", f"{snapshot.value_used} {snapshot.unit_used}"),
            ("采用说明", snapshot.selection_reason),
            ("来源原值", f"{evidence.original_value} {evidence.original_unit}"),
            ("来源版本", snapshot.source_version),
            ("因子年份", str(snapshot.factor_year) if snapshot.factor_year else None),
            ("因子发布日期", evidence.published_at.isoformat() if evidence.published_at else None),
            ("原文定位", snapshot.source_location),
            ("条目编号及修订", f"{evidence.verification_id} · 第 {evidence.entry_revision} 版"),
            ("绑定编号及修订", f"{evidence.binding_id} · 第 {evidence.binding_revision} 版"),
            ("国家库资产版本", evidence.asset_version),
            ("国家库资产 SHA-256", evidence.asset_sha256),
        )
        for caption, value in rows:
            label = QLabel(value or "当时未记录", host)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setWordWrap(True)
            details.addRow(caption, label)
        url = QUrl(evidence.source_url)
        if url.isValid() and url.scheme() in {"https", "http"} and url.host():
            official = QPushButton("打开记录中的官方来源页面", host)
            official.clicked.connect(lambda _checked=False: QDesktopServices.openUrl(url))
            details.addRow(official)

    choice.currentIndexChanged.connect(show_revision)
    show_revision(choice.currentIndex())
    dialog.exec()
    dialog.deleteLater()

def show_notice_parameter_basis(parent: QWidget, entries) -> None:
    """Show exactly the immutable parameter entries associated with this notice."""
    from packages.application.reporting.carbon_material_model import parameter_name, saved_parameter_value

    dialog = QDialog(parent)
    dialog.setWindowTitle("本条提醒的参数依据")
    dialog.setObjectName("recordNoticeEvidenceDialog")
    dialog.resize(620, 370)
    layout = QVBoxLayout(dialog)
    if len(entries) > 1:
        warning = QLabel("本条提醒关联以下多个条目。记录未指明其中哪一条触发提醒。", dialog)
        warning.setWordWrap(True)
        layout.addWidget(warning)
    scroll = QScrollArea(dialog)
    scroll.setWidgetResizable(True)
    host = QWidget(scroll)
    details = QFormLayout(host)
    details.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    for position, item in entries:
        name = parameter_name(item.detail_id, item.parameter_id)
        details.addRow(QLabel(f"参数依据第 {position} 项　{name}", host))
        source = item.source_location or (item.national_factor.source_url if item.national_factor else None)
        for label, value in (("采用值", saved_parameter_value(item)), ("记录出处", source),
                             ("来源版本", item.source_version), ("因子年度", item.factor_year),
                             ("采用说明", item.selection_reason)):
            field = QLabel(str(value) if value is not None and value != "" else "该记录未保存", host)
            field.setTextFormat(Qt.TextFormat.PlainText)
            field.setWordWrap(True)
            field.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard)
            details.addRow(label, field)
    scroll.setWidget(host)
    layout.addWidget(scroll)
    close = QPushButton("关闭", dialog)
    close.clicked.connect(dialog.accept)
    layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
    dialog.exec()
    dialog.deleteLater()
