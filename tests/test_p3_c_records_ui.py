"""P3-C Presentation acceptance: navigation, full list and immutable actions."""
from __future__ import annotations

from dataclasses import asdict, replace
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtGui import QTextDocumentFragment
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTreeWidget,
    QLabel,
    QToolButton,
)

from packages.persistence import RecordRepositoryError, SQLiteRecordRepository
from packages.ui.pages import RecordLibraryPage
from tests.ui_tree_helpers import desktop_standard_context
from scripts.rpt02_acceptance_samples import build_acceptance_case
from tests.test_g07_records import _record


def _business_table(page, table_id: str, *, summary: bool = False) -> QTableWidget:
    pane = page.summary_view if summary else page.input_basis_view
    return next(
        card.table_widget
        for card in pane.report_table_cards
        if card.table_widget.property("reportTableId") == table_id
    )


def _table_text(table: QTableWidget) -> str:
    return "\n".join(
        table.item(row, column).text()
        for row in range(table.rowCount())
        for column in range(table.columnCount())
        if table.item(row, column) is not None
    )


def _business_basis_text(page):
    return "\n".join(label.text() for label in page.input_basis_view.business_basis_labels)


class P3CRecordUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.repo = SQLiteRecordRepository(Path(self.directory.name) / "records.sqlite")
        self.repo.create(_record("p3c.one"))
        self.repo.create(_record("p3c.two", warning=True))
        self.page = RecordLibraryPage(self.repo, **desktop_standard_context())
        self.page.resize(1000, 760)
        self.page.show()
        self.app.processEvents()

    def tearDown(self):
        self.page.close()
        self.page.deleteLater()
        self.app.processEvents()
        self.directory.cleanup()

    def test_paging_keeps_all_matches_searchable_and_opens_record_on_later_page(self):
        self.page.PAGE_SIZE = 1
        self.page.refresh_records(force_reload=True)
        first, second = self.page._all_summaries
        self.assertEqual(self.page.record_list.rowCount(), 1)
        self.assertEqual(self.page._records, (first,))
        self.page.next_page.click()
        self.assertEqual(self.page._records, (second,))
        self.assertFalse(self.page.next_page.isEnabled())
        self.page.previous_page.click()
        self.assertEqual(self.page._records, (first,))
        self.assertTrue(self.page.open_record(second.record_id))
        self.assertEqual(self.page._detail_record_id, second.record_id)
        self.page.back_to_records_button.click()
        self.assertEqual(self.page._records, (second,))
        self.page.search_input.setText(first.record_id)
        self.assertEqual(self.page._records, (first,))
        self.assertTrue(self.page.next_page.isHidden())

    def test_latest_filter_uses_full_history_before_search_status_and_paging(self):
        from datetime import timedelta

        base = _record("result.base")
        for index, (suffix, company, boundary, warning) in enumerate((
            ("old", "样本甲", "全厂", True), ("new", "样本甲", "全厂", False),
            ("unit", "样本甲", "西厂", True), ("other", "样本乙", "全厂", False),
        )):
            record = _record("result." + suffix, warning=warning)
            record = replace(record, created_at=base.created_at + timedelta(hours=index),
                             input_snapshot=replace(record.input_snapshot, enterprise_name=company))
            self.repo.create_with_details(record, reporting_snapshot={"boundary_description": boundary})
        self.page.PAGE_SIZE = 1
        self.page.refresh_records()
        self.page.search_input.setText("样本")
        self.assertEqual(self.page.revision_filter.currentData(), "all")
        self.assertIn("4 条记录 · 2 条含提醒", QTextDocumentFragment.fromHtml(self.page.result_count.text()).toPlainText())
        self.page.revision_filter.setCurrentIndex(self.page.revision_filter.findData("latest"))
        self.assertEqual([row.record_id for row in self.page._filtered_records],
                         ["result.other", "result.unit", "result.new"])
        self.page.next_page.click()
        self.assertIn("2 家企业 · 3 条记录 · 1 条含提醒", QTextDocumentFragment.fromHtml(self.page.result_count.text()).toPlainText())
        self.page.status_filter.setCurrentIndex(self.page.status_filter.findData("COMPLETED_WITH_WARNINGS"))
        self.assertEqual([row.record_id for row in self.page._filtered_records], ["result.unit"])
        self.page.search_input.setText("result.old")
        self.assertEqual(self.page._filtered_records, ())
        self.assertTrue(self.page.open_record("result.old"))
        self.assertEqual(self.page.revision_filter.currentData(), "all")
        self.assertEqual(self.page._detail_record_id, "result.old")

    def test_exact_enterprise_search_can_explicitly_expand_to_same_period_review(self):
        from datetime import date, timedelta
        from packages.core.models import AccountingPeriod, PeriodType

        base = _record("review.search")
        year = base.input_snapshot.period
        month = AccountingPeriod(PeriodType.MONTHLY, date(2025, 1, 1), date(2025, 1, 31))
        company = "华东炭素有限公司"
        for index, (name, period, warning) in enumerate((
            (company, year, False), (company, year, False), ("华南企业", year, False),
            ("华北月报企业", month, False), ("华西待核对企业", year, True),
        )):
            row = _record(f"search.{index}", warning=warning)
            self.repo.create(replace(row, created_at=base.created_at + timedelta(hours=index+1),
                input_snapshot=replace(row.input_snapshot, enterprise_name=name, period=period)))
        self.page.refresh_records()
        for combo, key in ((self.page.year_filter, 2025), (self.page.status_filter, "COMPLETED"),
                           (self.page.revision_filter, "latest")):
            combo.setCurrentIndex(combo.findData(key))
        self.page.standard_filter.setCurrentIndex(1)
        criteria = tuple(combo.currentData() for combo in (
            self.page.year_filter, self.page.status_filter, self.page.standard_filter, self.page.revision_filter))
        self.page.search_input.setText(company)
        self.page.record_list.cellWidget(0, 6).click()
        self.assertIn("当前筛选仅此一家", self.page.review_progress.text())
        self.assertFalse(self.page.next_enterprise.isEnabled())
        self.assertEqual(self.page.back_to_records_button.text(), "返回筛选清单")
        self.page.back_to_records_button.click()
        self.assertEqual(self.page.search_input.text(), company)
        self.assertEqual([r.record_id for r in self.page._filtered_records], ["search.1"])
        self.page.record_list.cellWidget(0, 6).click()
        self.assertTrue(self.page.show_period_enterprises.isVisible())
        self.page.show_period_enterprises.click()
        self.assertIs(self.page.view_stack.currentWidget(), self.page.list_view)
        self.assertEqual(self.page.search_input.text(), "")
        self.assertEqual(criteria, tuple(combo.currentData() for combo in (
            self.page.year_filter, self.page.status_filter, self.page.standard_filter, self.page.revision_filter)))
        self.assertEqual([r.record_id for r in self.page._filtered_records], ["search.2", "search.1"])
        self.assertEqual(self.page._records[self.page.record_list.currentRow()].record_id, "search.1")
        self.page.record_list.cellWidget(self.page.record_list.currentRow(), 6).click()
        self.page.previous_enterprise.click()
        self.assertEqual(self.page._detail_record_id, "search.2")
        self.page.back_to_records_button.click()
        self.page.clear_review_period.click()
        self.assertIn("search.3", [r.record_id for r in self.page._filtered_records])

    def test_preview_scope_and_clickable_warning_count_fit_review_window(self):
        self.page.resize(1360, 850)
        self.page.refresh_records()
        self.app.processEvents()
        button = self.page.summary_preview_button
        scope = self.page.preview_scope_label
        self.assertEqual(button.text(), "预览当前筛选汇总")
        self.assertEqual(button.property("visualRole"), "primary")
        self.assertIn("纳入 1 条同期最新记录 / 共 2 条筛选记录", scope.text())
        self.assertIn("按期间、标准和单位分组", scope.text())
        self.assertTrue(button.parentWidget().rect().contains(button.geometry()))
        self.assertTrue(scope.parentWidget().rect().contains(scope.geometry()))
        self.assertLess(button.geometry().right(), scope.geometry().left())
        self.assertIn('href="warnings"', self.page.result_count.text())
        self.page.result_count.linkActivated.emit("warnings")
        self.assertEqual(self.page.status_filter.currentData(), "COMPLETED_WITH_WARNINGS")
        self.assertIn("取消筛选", self.page.result_count.text())
        self.assertEqual(len(self.page._filtered_records), 1)
        self.page.result_count.linkActivated.emit("warnings")
        self.assertEqual(self.page.status_filter.currentData(), "ALL")
        self.assertEqual(len(self.page._filtered_records), 2)

    def test_summary_preview_preserves_filters_and_groups_frozen_latest_values(self):
        from datetime import timedelta

        fixtures = (
            ("old", "预览甲", "东厂", True, "tCO2"),
            ("new", "预览甲", "东厂", False, "tCO2"),
            ("west", "预览甲", "西厂", True, "tCO2"),
            ("other", "预览乙", "东厂", True, "kgCO2"),
        )
        for index, (suffix, company, boundary, warning, unit) in enumerate(fixtures):
            record = _record("summary." + suffix, warning=warning)
            record = replace(record, created_at=record.created_at + timedelta(hours=index),
                             input_snapshot=replace(record.input_snapshot, enterprise_name=company),
                             calculation_result=replace(record.calculation_result, total_unit=unit))
            self.repo.create_with_details(record, reporting_snapshot={"boundary_description": boundary})
        self.page.PAGE_SIZE = 1
        self.page.refresh_records()
        self.page.search_input.setText("预览")
        self.page.summary_preview_button.click()
        dialog = self.page.findChild(QDialog, "recordSummaryPreview")
        tree = dialog.findChild(QTreeWidget, "recordSummaryTree")
        self.assertEqual(tree.topLevelItemCount(), 2)
        groups = [tree.topLevelItem(i) for i in range(2)]
        children = {group.child(i).data(0, Qt.ItemDataRole.UserRole): group.child(i)
                    for group in groups for i in range(group.childCount())}
        self.assertEqual(set(children), {"summary.new", "summary.west", "summary.other"})
        self.assertEqual(children["summary.west"].text(1), "西厂")
        self.assertEqual(children["summary.new"].parent().text(3), "1 条含提醒")
        self.assertIn("1 家企业 · 2 条记录", children["summary.west"].parent().text(2))
        self.assertTrue(children["summary.other"].parent().isExpanded())
        self.assertEqual(children["summary.other"].toolTip(2), "1.25 kgCO2")
        self.assertTrue(any("仅列当前筛选下已核算企业" in label.text() for label in dialog.findChildren(QLabel)))
        tree.setCurrentItem(children["summary.new"])
        tree.itemActivated.emit(tree.currentItem(), 0)
        self.assertEqual(self.page._detail_record_id, "summary.new")
        self.assertEqual(self.page.search_input.text(), "预览")
        self.assertEqual(self.page.revision_filter.currentData(), "all")
        self.page.back_to_records_button.click()
        self.page.search_input.setText("summary.old")
        self.page.summary_preview_button.click()
        current = next(item for item in self.page.findChildren(QDialog, "recordSummaryPreview") if item.isVisible())
        self.assertEqual(current.findChild(QTreeWidget, "recordSummaryTree").topLevelItemCount(), 0)
        current.reject()

    def test_review_moves_inside_filtered_period_skips_revisions_and_keeps_boundaries(self):
        from datetime import date, timedelta
        from packages.core.models import AccountingPeriod, PeriodType

        base = _record("review.base")
        month = AccountingPeriod(PeriodType.MONTHLY, date(2025, 1, 1), date(2025, 1, 31))
        cases = (
            ("review.1", "核对甲厂", "东厂", base.input_snapshot.period),
            ("review.2", "核对乙厂", "全厂", base.input_snapshot.period),
            ("review.3", "核对甲厂", "西厂", base.input_snapshot.period),
            ("review.4", "核对甲厂", "东厂", base.input_snapshot.period),
            ("review.5", "核对月报", "全厂", month),
        )
        for index, (record_id, company, scope, period) in enumerate(cases):
            record = replace(base, record_id=record_id, created_at=base.created_at + timedelta(hours=index),
                             input_snapshot=replace(base.input_snapshot, enterprise_name=company, period=period))
            self.repo.create_with_details(record, reporting_snapshot={"boundary_description": scope})
        self.page.PAGE_SIZE = 1
        self.page.refresh_records()
        self.page.search_input.setText("核对")
        self.assertTrue(self.page.open_record("review.1"))
        self.assertEqual(self.page.review_progress.text(), "同期核对 1 / 3")
        self.assertFalse(self.page.previous_enterprise.isEnabled())
        self.page.detail_tabs.setCurrentIndex(1)
        self.page.next_enterprise.click()
        self.assertEqual(self.page._detail_record_id, "review.3")
        self.assertIn("西厂", self.page.record_identity.text())
        self.assertEqual(self.page.detail_tabs.currentIndex(), 1)
        self.page.next_enterprise.click()
        self.assertEqual(self.page._detail_record_id, "review.2")
        self.assertFalse(self.page.next_enterprise.isEnabled())
        self.page.previous_enterprise.click()
        self.page.previous_enterprise.click()
        self.assertEqual(self.page._detail_record_id, "review.4")
        self.page.back_to_records_button.click()
        self.assertIs(self.page.view_stack.currentWidget(), self.page.list_view)
        self.assertEqual(self.page.search_input.text(), "核对")
        self.assertEqual(self.page._records[self.page.record_list.currentRow()].record_id, "review.4")

    def test_list_opens_independent_detail_with_two_continuous_tabs(self):
        self.assertIs(self.page.view_stack.currentWidget(), self.page.list_view)
        self.assertEqual(
            [self.page.record_list.horizontalHeaderItem(column).text()
             for column in range(self.page.record_list.columnCount())],
            ["企业 / 项目", "核算期间", "标准", "排放总量", "状态", "日期", "操作"],
        )
        self.page.search_input.setText("p3c.two")
        self.page.record_list.cellWidget(self.page.record_list.currentRow(), 6).click()
        self.assertIs(self.page.view_stack.currentWidget(), self.page.detail_view)
        self.assertEqual([self.page.detail_tabs.tabText(i) for i in range(2)],
                         ["基本信息与结果", "输入数据与计算依据"])
        self.assertEqual(self.page.detail_tabs.count(), 2)
        self.assertEqual(len(self.page.findChildren(QTabWidget)), 1)
        self.assertTrue(self.page.input_basis_view.isReadOnly())
        self.assertIsNone(self.page.findChild(QPushButton, "openRecordAuditButton"))
        self.assertIsNone(self.page.findChild(QDialog, "recordAuditDialog"))
        self.page.back_to_records_button.click()
        self.assertIs(self.page.view_stack.currentWidget(), self.page.list_view)
        self.assertEqual(self.page.search_input.text(), "p3c.two")
        self.assertEqual(self.page.record_list.rowCount(), 1)

    def test_all_126_records_are_accessible_and_keyboard_opens_last(self):
        for index in range(124):
            base = _record(f"p3c.more.{index:03}")
            self.repo.create(replace(base, input_snapshot=replace(
                base.input_snapshot, enterprise_name=f"列表演示企业 {index:03}")))
        self.page.refresh_records()
        self.assertEqual(self.page.record_list.rowCount(), 50)
        self.assertIn("共 126 条", self.page.result_count.text())
        self.page.record_list.setFocus()
        QTest.keyClick(
            self.page.record_list,
            Qt.Key.Key_End,
            Qt.KeyboardModifier.ControlModifier,
        )
        self.assertEqual(self.page.record_list.currentRow(), 25)
        self.assertEqual(self.page._records[-1], self.page._all_summaries[-1])
        selected = self.page._records[-1]
        QTest.keyClick(self.page.record_list, Qt.Key.Key_Return)
        self.assertIs(self.page.view_stack.currentWidget(), self.page.detail_view)
        self.assertEqual(self.page._detail_record_id, selected.record_id)
        self.page.back_to_records_button.click()
        self.page.search_input.setText("p3c.more.123")
        self.assertEqual(self.page.record_list.rowCount(), 1)
        self.page.search_input.clear()
        self.assertEqual(self.page.record_list.rowCount(), 50)

    def test_project_search_deduplicates_labels_and_resets_scope_for_direct_open(self):
        from types import SimpleNamespace
        name = self.repo.get("p3c.one").input_snapshot.enterprise_name
        unit = SimpleNamespace(name=name, record_ids=("p3c.one",))
        self.page.project_service = SimpleNamespace(
            list_all=lambda: (SimpleNamespace(name="年审项目", units=(unit,)),))
        self.page.invalidate_project_associations()
        self.page.search_input.setText("年审项目")
        self.assertEqual([row.record_id for row in self.page._filtered_records], ["p3c.one"])
        self.assertEqual(self.page.record_list.item(0, 0).text(), name + "\n年审项目")
        self.page.year_filter.setCurrentIndex(1)
        self.page.standard_filter.setCurrentIndex(1)
        self.assertEqual([row.record_id for row in self.page._filtered_records], ["p3c.one"])
        self.assertTrue(self.page.open_record("p3c.two"))
        self.assertIsNone(self.page.year_filter.currentData())
        self.assertIsNone(self.page.standard_filter.currentData())

    def test_find_saved_basis(self):
        self.assertTrue(self.page.open_record("p3c.one"))
        self.page.detail_tabs.setCurrentIndex(1)
        pane = self.page.input_basis_view
        label = next(label for label in pane.business_basis_labels if label.text().strip())
        pane.find_field.setText(label.text().splitlines()[0])
        QTest.keyClick(pane.find_field, Qt.Key.Key_Return)
        self.assertIn(" / ", pane.find_status.text())
        pane.find_field.setText("此处没有该业务字段")
        QTest.keyClick(pane.find_field, Qt.Key.Key_Return)
        self.assertEqual(pane.find_status.text(), "未找到")

    def test_display_standard_and_period_search_status_and_empty_results(self):
        first_open_button = self.page.record_list.cellWidget(0, 6)
        self.page.search_input.setText("GB/T 32151.34")
        self.assertEqual(self.page.record_list.rowCount(), 2)

        self.assertIs(self.page.record_list.cellWidget(0, 6), first_open_button)
        self.page.search_input.setText("2025年度")
        self.assertEqual(self.page.record_list.rowCount(), 2)
        self.page.status_filter.setCurrentIndex(2)
        self.assertEqual(self.page.record_list.rowCount(), 1)
        self.page.search_input.setText("不存在的企业")
        self.assertEqual(self.page.record_list.rowCount(), 1)
        self.assertEqual(len(self.page._records), 0)
        self.assertFalse(self.page.export_word_button.isEnabled())
        self.assertFalse(self.page.open_record("missing-record"))
        self.assertIs(self.page.view_stack.currentWidget(), self.page.list_view)

    def test_frozen_basis_is_complete_and_viewing_does_not_write(self):
        record, raw, trace, provenance, reporting, qualification = build_acceptance_case("GUI")
        reporting = dict(reporting)
        reporting["activity_evidence"] = [{
            "source_ids": ["CAR-SRC-FUEL-001"],
            "source_reference": "燃料计量台账-001",
            "monitoring_method": "计量器具",
            "recording_frequency": "连续记录",
            "note": "验收演示证据",
        }]
        self.repo.create_with_details(
            record, raw_input=raw, trace_snapshot=trace, provenance_snapshot=provenance,
            reporting_snapshot=reporting, report_qualification=qualification)
        before = (asdict(self.repo.get(record.record_id)), self.repo.get_raw_input_snapshot(record.record_id),
                  self.repo.get_trace_snapshot(record.record_id), self.repo.get_provenance_snapshot(record.record_id),
                  self.repo.list_audit(record.record_id))
        with patch.object(self.repo, "list_audit", side_effect=AssertionError("No audit-log UI")), patch(
            "packages.standards.carbon_material.CarbonMaterialCalculator.calculate",
            side_effect=AssertionError("No historical recalculation")):
            self.assertTrue(self.page.open_record(record.record_id))
        basis_label = next(label for label in self.page.input_basis_view.business_basis_labels
                           if "悬停本段" in label.text())
        self.assertNotIn("采用值 1", basis_label.text())
        self.assertNotIn("；实例 ", basis_label.text())
        self.assertNotIn("按映射变量代入", basis_label.text())
        self.assertIn("待煅烧原料总量", basis_label.text())
        self.assertIn("烟气焚烧排放小计", basis_label.text())
        for line in basis_label.text().splitlines():
            if "保存的排放结果" in line:
                self.assertNotRegex(line, r"\d+\.\d{13,}")
        self.assertIn(str(trace["formula_steps"][0]["intermediate_result"]), basis_label.toolTip())
        self.assertEqual(basis_label.accessibleDescription(), basis_label.toolTip())
        self.assertEqual(
            {card.table_widget.property("reportTableId") for card in self.page.summary_view.report_table_cards},
            {"basic-info", "b1"},
        )
        detail_ids = {
            card.table_widget.property("reportTableId")
            for card in self.page.input_basis_view.report_table_cards
        }
        self.assertTrue({
            "b2", "b3-1", "b3-2", "b4-1", "b5-1", "b6", "b7", "b8", "b9", "evidence-register",
        }.issubset(detail_ids))
        detail_titles = "\n".join(
            label.text() for label in self.page.input_basis_view.findChildren(type(self.page.detail_heading))
            if label.objectName() == "recordReportSectionTitle"
        )
        detail_titles += "\n" + "\n".join(
            button.text() for button in set(self.page.input_basis_view._section_toggles.values())
        )
        for section in ("B.2", "B.3", "B.4", "B.5", "B.6", "B.7", "B.8", "B.9", "数据来源及支撑信息"):
            self.assertIn(section, detail_titles)
        b2 = _business_table(self.page, "b2")
        self.assertEqual(b2.editTriggers(), QAbstractItemView.EditTrigger.NoEditTriggers)
        pane = self.page.input_basis_view
        b8 = _business_table(self.page, "b8")
        toggle = pane._section_toggles[b8]
        self.assertFalse(toggle.isChecked())
        self.assertTrue(toggle.text().startswith("购入和输出电力"))
        toggle.click()
        self.assertTrue(toggle.isChecked())
        toggle.click()
        # Find an actual frozen value that appears only in this table.
        other_cells = {card.table_widget.item(row, col).text()
                       for card in pane.report_table_cards if card.table_widget is not b8
                       for row in range(card.table_widget.rowCount())
                       for col in range(card.table_widget.columnCount()) if card.table_widget.item(row, col)}
        needle = next(item.text() for item in b8.findItems("", Qt.MatchFlag.MatchContains)
                      if item.text() and all(item.text() not in text for text in other_cells))
        pane.find_field.setText(needle)
        pane._find_next()
        self.assertTrue(toggle.isChecked())
        self.assertEqual(b2.rowSpan(0, 0), 2)
        self.assertEqual(b2.columnSpan(0, 1), 2)
        self.assertNotIn("来源定位：", _table_text(b2))
        evidence = _business_table(self.page, "evidence-register")
        self.assertIn("燃料计量台账-001", _table_text(evidence))
        self.assertIsNone(self.page.input_basis_view.audit_panel)
        self.assertNotIn("审计日志：", _business_basis_text(self.page))
        self.assertNotIn("'formula_steps':", _business_basis_text(self.page))
        self.assertNotIn("instance_id", _business_basis_text(self.page))
        self.assertNotIn("其他信息（gtafc）", _table_text(_business_table(self.page, "b2")))
        first_tab_text = _table_text(_business_table(self.page, "b1", summary=True))
        self.assertIn("7.30", first_tab_text)
        self.assertIn("9.70", first_tab_text)
        self.assertIsNone(self.page.input_basis_view.audit_toggle)
        source_details = "\n".join(
            card.table_widget.item(row, column).toolTip()
            for card in self.page.input_basis_view.report_table_cards
            for row in range(card.table_widget.rowCount())
            for column in range(card.table_widget.columnCount())
            if card.table_widget.item(row, column) is not None
        )
        self.assertIn("来源定位：", source_details)
        self.assertNotIn("SYSTEM_RECOMMENDED", source_details)
        after = (asdict(self.repo.get(record.record_id)), self.repo.get_raw_input_snapshot(record.record_id),
                 self.repo.get_trace_snapshot(record.record_id), self.repo.get_provenance_snapshot(record.record_id),
                 self.repo.list_audit(record.record_id))
        self.assertEqual(before, after)

    def test_corrupt_trace_is_explicit_and_does_not_prevent_saved_inputs(self):
        with patch.object(self.repo, "get_trace_snapshot", side_effect=ValueError("corrupt")):
            self.assertTrue(self.page.open_record("p3c.one"))
        self.assertIn("无法读取该历史信息", _business_basis_text(self.page))
        self.assertIn("G07 测试选择理由", _business_basis_text(self.page))

    def test_ordinary_details_keep_legacy_business_basis_without_audit_entry(self):
        record = self.repo.get("p3c.one")
        before = (asdict(record), self.repo.list_audit(record.record_id),
                  self.repo.get_raw_input_snapshot(record.record_id))
        with patch.object(self.repo, "list_audit", side_effect=AssertionError("No audit details")), patch(
            "packages.standards.carbon_material.CarbonMaterialCalculator.calculate",
            side_effect=AssertionError("No historical recalculation")):
            self.assertTrue(self.page.open_record(record.record_id))
        self.assertIsNone(self.page.findChild(QToolButton, "recordReportAuditToggle"))
        self.assertIsNone(self.page.input_basis_view.audit_panel)
        text = "\n".join(label.text() for label in self.page.input_basis_view.findChildren(QLabel)
                         if label.objectName() == "recordBusinessBasisText")
        for value in ("10 MWh", "0.125", "测试来源第1条", "G07 测试选择理由", "GB/T 32151.34"):
            self.assertIn(value, text)
        for token in ("formula_steps", "instance_id", "CAR-SM01-G07-TEST", "HEAT_CONTENT", "Trace 快照"):
            self.assertNotIn(token, text)
        self.assertEqual(before, (asdict(self.repo.get(record.record_id)),
                         self.repo.list_audit(record.record_id), self.repo.get_raw_input_snapshot(record.record_id)))

    def test_record_without_business_tables_retains_result_input_and_source_basis(self):
        record = self.repo.get("p3c.one")
        before = asdict(record)
        with patch("packages.ui.pages.build_record_report_model", side_effect=ValueError("no table layout")):
            self.assertTrue(self.page.open_record(record.record_id))
        self.assertEqual(self.page.detail_tabs.count(), 2)
        summary = "\n".join(label.text() for label in self.page.summary_view.findChildren(QLabel))
        basis = "\n".join(label.text() for label in self.page.input_basis_view.findChildren(QLabel))
        self.assertIn("1.25", summary)
        self.assertIn("10 MWh", basis)
        self.assertIn("0.125", basis)
        self.assertIn("G07 测试选择理由", basis)
        self.assertIsNone(self.page.findChild(QToolButton, "recordReportAuditToggle"))
        self.assertEqual(asdict(self.repo.get(record.record_id)), before)

    def test_business_source_choices_do_not_rewrite_document_references(self):
        record = _record("p3c.business-source")
        raw = {"fuel_inputs": [{"name": "历史燃料", "fuel_type": "OTHER", "path": "HEAT_CONTENT",
                                "activity": {"value": "0", "unit": "t", "source_type": "METER",
                                             "source_reference": "SOURCE_REPORT_X"}}]}
        self.repo.create_with_details(record, raw_input=raw)
        with patch("packages.ui.pages.build_record_report_model", side_effect=ValueError("legacy without tables")), patch(
            "packages.standards.carbon_material.CarbonMaterialCalculator.calculate",
            side_effect=AssertionError("No historical recalculation")):
            self.assertTrue(self.page.open_record(record.record_id))
        text = _business_basis_text(self.page)
        for value in ("其他燃料", "按低位发热量和单位热值含碳量", "SOURCE_REPORT_X", "0 t"):
            self.assertIn(value, text)
        self.assertNotIn("HEAT_CONTENT", text)
        self.assertEqual(self.repo.get_raw_input_snapshot(record.record_id), raw)

    def test_export_is_bound_to_loaded_detail_and_uses_public_helper(self):
        self.assertTrue(self.page.open_record("p3c.one"))
        other = next(i for i, record in enumerate(self.page._records) if record.record_id == "p3c.two")
        self.page.record_list.setCurrentCell(other, 0)
        with patch("packages.ui.pages.export_saved_record_report") as exporter:
            self.page.export_word_button.click()
        self.assertEqual(exporter.call_args.args[2].record_id, "p3c.one")
        self.page.back_to_records_button.click()
        with patch("packages.ui.pages.export_saved_record_report") as exporter:
            self.page.export_word_button.click()
        exporter.assert_not_called()

    def test_delete_cancel_preserves_record_and_confirm_keeps_audit(self):
        self.page.open_record("p3c.one")
        audit = self.repo.list_audit("p3c.one")
        with patch("packages.ui.pages.QMessageBox.question", return_value=QMessageBox.StandardButton.No) as confirm:
            self.page.delete_button.click()
        self.assertIn("删除后无法在软件中查看该记录，审计信息仍会保留", confirm.call_args.args[2])
        self.assertIsNotNone(self.repo.get("p3c.one"))
        self.assertEqual(self.repo.list_audit("p3c.one"), audit)
        with patch("packages.ui.pages.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            self.page.delete_button.click()
        self.assertIsNone(self.repo.get("p3c.one"))
        self.assertEqual(self.repo.list_audit("p3c.one")[-1].action, "DELETE")
        self.assertIs(self.page.view_stack.currentWidget(), self.page.list_view)

    def test_external_deleted_detail_returns_to_list(self):
        self.page.open_record("p3c.one")
        self.repo.delete("p3c.one", actor="test", reason="external deletion")
        self.page.refresh_records()
        self.assertIs(self.page.view_stack.currentWidget(), self.page.list_view)
        self.assertIsNone(self.page._detail_record_id)

    def test_open_deleted_link_does_not_leave_another_record_visible(self):
        self.assertTrue(self.page.open_record("p3c.one"))
        self.repo.delete("p3c.two", actor="test", reason="external deletion")

        self.assertFalse(self.page.open_record("p3c.two"))
        self.assertIs(self.page.view_stack.currentWidget(), self.page.list_view)
        self.assertIsNone(self.page._detail_record_id)

    def test_delete_write_failure_leaves_record_open_and_reports_failure(self):
        self.assertTrue(self.page.open_record("p3c.one"))
        with (
            patch("packages.ui.pages.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes),
            patch.object(self.repo, "delete", side_effect=RecordRepositoryError("database locked")),
            patch("packages.ui.pages.QMessageBox.warning") as warning,
        ):
            self.page._delete_selected()

        warning.assert_called_once()
        self.assertIs(self.page.view_stack.currentWidget(), self.page.detail_view)
        self.assertEqual(self.page._detail_record_id, "p3c.one")
        self.assertIsNotNone(self.repo.get("p3c.one"))


    def test_actual_power_record_shows_business_names_and_keeps_exact_saved_values(self):
        from packages.application.carbon_accounting import CarbonAccountingUseCase, create_g06_parameter_resolver
        from packages.persistence import SQLiteCatalogRepository, build_catalog_database
        from packages.core.models import ElectricityAcquisitionMode, ElectricityAttribute
        from packages.core.parameter_resolution import ElectricityConsumptionDetail
        from packages.standards.carbon_material import CarbonMaterialCalculator, CarbonMaterialInput
        from tests.carbon_national_fixture import POWER_SCOPES, patch_carbon_factors
        from tests.test_pr46_baseline_integration import PERIOD, NOW, STANDARD_ID
        catalog = SQLiteCatalogRepository(build_catalog_database(output_path=Path(self.directory.name) / "power-catalog.sqlite"))
        calculator = CarbonMaterialCalculator(parameter_resolver=create_g06_parameter_resolver(catalog))
        detail = ElectricityConsumptionDetail(
            "power.business-view", "enterprise.business-view", STANDARD_ID, PERIOD,
            "100.1234567890123456789", "MWh", ElectricityAcquisitionMode.PURCHASED,
            ElectricityAttribute.ORDINARY, selected_factor_id="test.factor.1", factor_selection_reason="显式选择测试全国因子",
        )
        input_value = CarbonMaterialInput("input.business-view", "enterprise.business-view", "保存值业务呈现", PERIOD,
            boundary_confirmed=True, electricity_details=(detail,))
        with patch_carbon_factors(POWER_SCOPES[0]):
            outcome = CarbonAccountingUseCase(calculator, self.repo).calculate(input_value, calculated_at=NOW)
        self.assertTrue(outcome.successful, outcome.problems)
        record_id = outcome.record.record_id
        before = (asdict(self.repo.get(record_id)), self.repo.get_raw_input_snapshot(record_id),
                  self.repo.get_trace_snapshot(record_id), self.repo.list_audit(record_id))
        record_count = len(self.repo.list_all())
        with patch.object(calculator, "calculate", side_effect=AssertionError("No record recalculation")):
            self.assertTrue(self.page.open_record(record_id))
        basis = next(label for label in self.page.input_basis_view.business_basis_labels if "悬停本段" in label.text())
        self.assertIn("购入电量：100.12 MWh", basis.text())
        self.assertIn("电力排放因子", basis.text())
        self.assertNotIn("采用值 1", basis.text())
        self.assertNotIn("100.1234567890123456789", basis.text())
        self.assertIn("100.1234567890123456789", basis.toolTip())
        exact_result = str(before[2]["formula_steps"][0]["intermediate_result"])
        self.assertIn(exact_result, basis.toolTip())
        self.assertEqual((asdict(self.repo.get(record_id)), self.repo.get_raw_input_snapshot(record_id),
                          self.repo.get_trace_snapshot(record_id), self.repo.list_audit(record_id)), before)
        self.assertEqual(len(self.repo.list_all()), record_count)


if __name__ == "__main__":
    unittest.main()
