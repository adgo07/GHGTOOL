"""Independent provincial grid example through Excel, SQLite and frozen Word."""
import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook
from packages.application.enterprise_accounting import EnterpriseInput, industry_module
from packages.application.enterprise_workbook import read_enterprise_template, write_enterprise_template, template_tables
from packages.application.canonical_input_codec import encode_canonical_input,decode_canonical_input
from packages.application.standard_registry import StandardRuntime
from packages.application.catalog_queries import CatalogQueryService
from packages.application.reporting.service import build_saved_record_report
from packages.persistence import SQLiteRecordRepository
from packages.standards.industry_factor_policy import annual_factor_form
from tests.annual_source_fixture import reviewed_test_input, isolated_source_bindings

GRID="gbt_32151_2_2015"


class EnterpriseWorkflowTests(unittest.TestCase):
    def test_annual_grid_through_workbook_and_sqlite(self):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory)
            path=base/"宁夏电网.xlsx"
            spec=industry_module(GRID).FORM_SPEC
            write_enterprise_template(path,GRID,spec)
            header={"year":2025,"enterprise_name":"合成测试","scope_confirmed":"是","province":"宁夏",
                    "on_grid_mwh":1000,"imports_mwh":120,"exports_mwh":70,"sales_mwh":1010,"electricity_factor":0.25}
            sample, bindings = reviewed_test_input(GRID, {"header": header, "tables": {}}, spec)
            self.enterContext(isolated_source_bindings(bindings))
            header = sample["header"]
            book=load_workbook(path)
            from packages.application.enterprise_accounting import COMMON_FIELDS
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
            self.assertEqual(adapter.import_preview(path, "district1").result.total_amount, Decimal("105.6"))
            self.assertFalse(repo.list_all())
            _,formal,preview=runtime.services(GRID)
            self.assertEqual(preview.calculate(canonical).result.total_amount,Decimal("105.6"))
            self.assertEqual(len(repo.list_all()),0)
            bad=EnterpriseInput.make(GRID,"district1",{**inputs,"on_grid_mwh":""},tables)
            self.assertTrue(formal.calculate(bad).blocked)
            self.assertEqual(len(repo.list_all()),0)
            first=formal.calculate(canonical)
            second=formal.calculate(canonical)
            self.assertNotEqual(first.record.record_id,second.record.record_id)
            self.assertEqual(len(repo.list_all()),2)
            self.assertEqual(first.record.calculation_result.total_amount,Decimal("105.6"))
            reloaded=SQLiteRecordRepository(base/"records.sqlite")
            saved=reloaded.get(first.record.record_id)
            report=build_saved_record_report(reloaded,saved)
            self.assertIn("电网", report.standard_name)
            self.assertIn("105.6",str(report.sections))
            self.assertIn("23900",str(report.sections))
