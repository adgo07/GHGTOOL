"""Independent provincial grid example through Excel, SQLite and frozen Word."""
import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook
from packages.application.enterprise_accounting import COMMON_FIELDS, EnterpriseInput, industry_module
from packages.application.enterprise_workbook import (
    LEGACY_ENTERPRISE_TEMPLATE, read_enterprise_template, write_enterprise_template, template_tables,
)
from packages.application.canonical_input_codec import encode_canonical_input,decode_canonical_input
from packages.application.standard_registry import StandardRuntime
from packages.application.catalog_queries import CatalogQueryService
from packages.application.reporting.service import build_saved_record_report
from packages.persistence import SQLiteRecordRepository
from packages.standards.industry_factor_policy import annual_factor_form

GRID="gbt_32151_2_2015"


class EnterpriseWorkflowTests(unittest.TestCase):
    def test_annual_guide_and_condensed_headings_preserve_older_workbooks(self):
        standard = "gbt_32151_8_2023"
        spec = industry_module(standard).FORM_SPEC
        form = annual_factor_form(standard, spec)

        def original_label(field):
            _, label, unit = field
            return f"{label}（{unit}）" if unit else label

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "年度填报.xlsx"
            write_enterprise_template(path, standard, spec)
            book = load_workbook(path)
            try:
                comments = [(sheet.title, cell.coordinate) for sheet in book
                            for row in sheet.iter_rows() for cell in row if cell.comment]
                self.assertEqual(comments, [("企业信息", "A1")])
                guide = [row[0] for row in book["填写说明"].values]
                self.assertTrue(any("实际值为零时填 0" in line for line in guide))
                self.assertTrue(any("熟料产量" in line and "择一填报" in line for line in guide))
                self.assertFalse(any("己二酸" in line for line in guide))
                book["企业信息"]["B2"] = 2026
                first = next(iter(template_tables(form)))
                heading = [cell.value for cell in book[first[1]][2]]
                self.assertEqual(heading[:2], ["明细编号", "明细名称"])
                self.assertIn("本笔活动凭证", heading)
                book[first[1]]["A3"] = "活动 1"
                book.save(path)
                current = read_enterprise_template(path, standard, spec)

                del book["填写说明"]
                for row, field in enumerate((*COMMON_FIELDS, *form["headers"]), 2):
                    book["企业信息"].cell(row, 1, original_label(field))
                for _, sheet_name, _, fields in template_tables(form):
                    for column, field in enumerate(fields, 1):
                        book[sheet_name].cell(2, column, original_label(field))
                book.save(path)
                self.assertEqual(read_enterprise_template(path, standard, spec), current)
            finally:
                book.close()

    def test_annual_grid_through_workbook_and_sqlite(self):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory)
            path=base/"宁夏电网.xlsx"
            spec=industry_module(GRID).FORM_SPEC
            write_enterprise_template(path,GRID,spec)
            header={"year":2022,"enterprise_name":"合成测试","scope_confirmed":"是","province":"宁夏",
                    "on_grid_mwh":1000,"imports_mwh":120,"exports_mwh":70,"sales_mwh":1010,
                    "electricity_factor_factor_basis":"国家库","factor_region":"西北"}
            expected = Decimal("119.0280")
            book=load_workbook(path)
            for i,(key,_,_) in enumerate((*COMMON_FIELDS,*annual_factor_form(GRID, spec)["headers"]),2):
                if key in header:
                    book["企业信息"].cell(i,2,header[key])
            titles = [title for _, title, _, _ in template_tables(spec)]
            book[titles[0]].append(["设备甲",50,49])
            book[titles[1]].append(["设备乙",100,97])
            book.save(path)
            book.close()
            inputs,tables=read_enterprise_template(path,GRID,spec)
            canonical=EnterpriseInput.make(GRID,"district1",inputs,tables)
            self.assertEqual(decode_canonical_input(encode_canonical_input(canonical)),canonical)
            repo=SQLiteRecordRepository(base/"records.sqlite")
            runtime=StandardRuntime(CatalogQueryService.empty(),record_repository=repo)
            adapter = runtime.excel(GRID)
            self.assertEqual(adapter.import_preview(path, "district1").result.total_amount, expected)
            self.assertFalse(repo.list_all())
            _,formal,preview=runtime.services(GRID)
            self.assertEqual(preview.calculate(canonical).result.total_amount, expected)
            self.assertEqual(len(repo.list_all()),0)
            bad=EnterpriseInput.make(GRID,"district1",{**inputs,"on_grid_mwh":""},tables)
            self.assertTrue(formal.calculate(bad).blocked)
            self.assertEqual(len(repo.list_all()),0)
            first=formal.calculate(canonical)
            second=formal.calculate(canonical)
            self.assertNotEqual(first.record.record_id,second.record.record_id)
            self.assertEqual(len(repo.list_all()),2)
            self.assertEqual(first.record.calculation_result.total_amount, expected)
            reloaded=SQLiteRecordRepository(base/"records.sqlite")
            saved=reloaded.get(first.record.record_id)
            report=build_saved_record_report(reloaded,saved)
            self.assertIn("电网", report.standard_name)
            self.assertIn("119.03", str(report.sections))
            self.assertIn("23900",str(report.sections))
            rate_rows = [
                tuple(cell.value for cell in row.cells)
                for section in report.sections for table in section.tables for row in table.rows
                if table.table_id == "adopted" and "所在区域年平均供电排放因子" in row.cells[1].value
            ]
            self.assertEqual(len(rate_rows), 1)
            self.assertEqual(rate_rows[0][2], "0.5857 tCO₂/MWh")
            self.assertIn("西北／2022 年数据详情", rate_rows[0][3])

    def test_legacy_grid_workbook_opens_and_explains_missing_factor_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "旧版宁夏电网.xlsx"
            spec = industry_module(GRID).FORM_SPEC
            write_enterprise_template(path, GRID, spec)
            header = {
                "year": 2022, "enterprise_name": "旧项目", "scope_confirmed": "是", "province": "宁夏",
                "on_grid_mwh": 1000, "imports_mwh": 120, "exports_mwh": 70, "sales_mwh": 1010,
                "electricity_factor": 0.25,
            }
            with_legacy_fields = (*COMMON_FIELDS, *spec["headers"])
            book = load_workbook(path)
            try:
                info = book["企业信息"]
                info.delete_rows(len(with_legacy_fields) + 2, info.max_row)
                for row, (key, _, _) in enumerate(with_legacy_fields, 2):
                    if key in header:
                        info.cell(row, 2, header[key])
                book["_template"]["A1"] = LEGACY_ENTERPRISE_TEMPLATE
                book.save(path)
            finally:
                book.close()
            repo = SQLiteRecordRepository(Path(directory) / "records.sqlite")
            adapter = StandardRuntime(CatalogQueryService.empty(), record_repository=repo).excel(GRID)
            saved_value = adapter.read_input(path, "legacy-grid").unpack()["header"]["electricity_factor"]
            self.assertEqual(saved_value, "0.25")
            outcome = adapter.import_preview(path, "legacy-grid")
            self.assertTrue(outcome.blocked)
            self.assertIn("所在区域年平均供电排放因子", outcome.problems[0].message)
            self.assertIn("可用格式：国家库", outcome.problems[0].message)
            self.assertFalse(repo.list_all())
