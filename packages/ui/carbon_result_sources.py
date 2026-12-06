"""Read-only source contributions from the carbon-material calculation result."""
from decimal import Decimal, localcontext

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLabel, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from packages.core.decimal_policy import DecimalPolicy
from .field_specs import SOURCE_LABELS
from .record_presentation import format_amount
from .record_experience import electricity_factor_lines


_EXPORT_SOURCES = {"CAR-SRC-EXPORTED-ELECTRICITY-001", "CAR-SRC-EXPORTED-HEAT-001"}


class CarbonResultSources(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 3, self)
        self.table.setAccessibleName("各排放源对标准核算总量的贡献")
        self.table.setHorizontalHeaderLabels(("排放源", "排放量（tCO₂）", "占总量"))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setAlternatingRowColors(True)
        layout.addWidget(self.table)
        self.bar = QWidget(self)
        self.bar.setFixedHeight(10)
        self.segments = QHBoxLayout(self.bar)
        self.segments.setSpacing(1)
        self.segments.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.bar)
        self.factors = QLabel(self)
        self.factors.setWordWrap(True)
        self.factors.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.factors)
        self.hide()

    def set_record(self, record):
        self.table.setRowCount(0)
        while self.segments.count():
            self.segments.takeAt(0).widget().deleteLater()
        self.hide()
        if record is None:
            return
        result = record.calculation_result
        by_source = {}
        policy = DecimalPolicy()
        with localcontext(policy.context()):
            for line in result.lines:
                source = line.emission_source_id
                # Only leaf sources participate. The combined gas-control line and
                # the direct, indirect and overall totals are already subtotals.
                if source not in SOURCE_LABELS:
                    continue
                amount = line.amount
                if source in _EXPORT_SOURCES:
                    amount = amount.copy_negate() if amount else Decimal(0)
                by_source[source] = by_source.get(source, Decimal(0)) + amount
            composable = bool(result.total_amount > 0 and all(v >= 0 for v in by_source.values()))
            self.bar.setVisible(composable)
            self.table.horizontalHeaderItem(0).setText("排放源（占比图例）" if composable else "排放源")
            colors = ("#146B8C", "#A27525", "#52865F", "#8569A0", "#448D9A",
                      "#AD6857", "#436AA2", "#8B7848", "#7D6183", "#698877")
            for source, amount in by_source.items():
                index = self.table.rowCount()
                self.table.insertRow(index)
                name = SOURCE_LABELS[source]
                if source in _EXPORT_SOURCES:
                    name += "（扣减）"
                share = amount / result.total_amount * 100 if result.total_amount else None
                percent = policy.format_for_display(share, 2) + "%" if share is not None else "—"
                for column, value in enumerate((name, format_amount(amount, ""), percent)):
                    item = QTableWidgetItem(value)
                    if column:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    self.table.setItem(index, column, item)
                if composable and share:
                    color = colors[tuple(SOURCE_LABELS).index(source)]
                    swatch = QPixmap(12, 12)
                    swatch.fill(QColor(color))
                    self.table.item(index, 0).setIcon(QIcon(swatch))
                    section = QFrame(self.bar)
                    section.setStyleSheet(f"background:{color};")
                    section.setToolTip(f"{name}　{percent}")
                    self.segments.addWidget(section, max(1, int(share * 100)))
        self.table.setVisible(bool(by_source))
        self.table.setFixedHeight(self.table.horizontalHeader().sizeHint().height()
                                  + sum(self.table.rowHeight(i) for i in range(self.table.rowCount())) + 4)
        factor_texts = electricity_factor_lines(record)
        self.factors.setText("\n".join(factor_texts))
        self.factors.setVisible(bool(factor_texts))
        self.setVisible(bool(by_source or factor_texts))
