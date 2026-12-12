"""Annual industry templates preserve raw precision, edition and declared fields."""
import io
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from openpyxl import load_workbook

from packages.application.enterprise_accounting import EnterpriseCalculator, EnterpriseInput, industry_module
from packages.application.enterprise_workbook import read_enterprise_template, template_tables, write_enterprise_template
from tests.exb01_fixture_helper import rewrite_worksheet_dimension
from tests.annual_source_fixture import reviewed_test_input, isolated_source_bindings

GRID = "gbt_32151_2_2015"


class EnterpriseInputBoundaries(unittest.TestCase):
    def test_wrong_year_preserves_original_and_reports_location(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "模板.xlsx"
            spec = industry_module(GRID).FORM_SPEC
            write_enterprise_template(path, GRID, spec)
            book = load_workbook(path)
            self.addCleanup(book.close)
            info = book["企业信息"]
            self.assertIn("资料尚未收齐", info["A4"].comment.text)
            self.assertTrue(any("B4" in rule for rule in info.data_validations.dataValidation))
            for value in ("25", "99999999999999999999", "2_025"):
                info["B2"] = value
                book.save(path)
                problems = []
                header, _ = read_enterprise_template(path, GRID, spec, numeric_problems=problems)
                self.assertEqual(header["year"], value)
                self.assertEqual([(p.cell, p.original) for p in problems], [("B2", value)])
            book.worksheets[1].title = "误改表名"
            book.save(path)
            with self.assertRaisesRegex(ValueError, "缺少工作表.*多出工作表.*误改表名"):
                read_enterprise_template(path, GRID, spec)

    def test_stale_dimensions_cannot_hide_undeclared_data_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "模板.xlsx"
            spec = industry_module(GRID).FORM_SPEC
            write_enterprise_template(path, GRID, spec)
            _, title, _, _ = next(template_tables(spec))
            book = load_workbook(path)
            try:
                book[title].append(["设备甲", 50, 49, "无对应表头"])
                book.save(path)
            finally:
                book.close()
            rewrite_worksheet_dimension(path, 2, "A1:A2", reverse_row=3)
            with self.assertRaisesRegex(ValueError, "第 3 行含未知数据列"):
                read_enterprise_template(path, GRID, spec)

    def test_native_excel_numeric_lexeme_survives_form_input(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "模板.xlsx"
            spec = industry_module(GRID).FORM_SPEC
            write_enterprise_template(path, GRID, spec)
            book = load_workbook(path)
            sheet = book["企业信息"]
            for row in sheet.iter_rows():
                if "年平均供电排放因子" in str(row[0].value):
                    sheet.cell(row[0].row, 2, 123456789)
                    break
            book.save(path)
            book.close()
            precision_example = b"0.12345678901234567890123456789"
            raw = io.BytesIO(path.read_bytes())
            with ZipFile(raw) as original, ZipFile(path, "w") as updated:
                for member in original.infolist():
                    data = original.read(member)
                    if member.filename == "xl/worksheets/sheet1.xml":
                        self.assertIn(b"<v>123456789</v>", data)
                        data = data.replace(b"<v>123456789</v>", b"<v>" + precision_example + b"</v>")
                    updated.writestr(member, data)
            header, _ = read_enterprise_template(path, GRID, spec)
            self.assertEqual(header["electricity_factor"], precision_example.decode("ascii"))
            with self.assertRaisesRegex(ValueError, "版本"):
                read_enterprise_template(path, "gbt_32151_1_2015", spec)

    def test_undeclared_input_cannot_silently_disappear(self):
        for header, tables in (({"other_activity": 10}, {}), ({}, {"unknown": []}),
                               ({}, {"repairs": "10"}), ({}, {"repairs": [{"unknown": 1}]})):
            with self.subTest(header=header, tables=tables):
                value = EnterpriseInput.make(GRID, "annual", header, tables)
                outcome = EnterpriseCalculator(GRID).calculate(value)
                self.assertTrue(outcome.blocked)
                self.assertIsNone(outcome.record)
                from packages.application.canonical_input_codec import encode_canonical_input, decode_canonical_input
                with self.assertRaises(ValueError):
                    decode_canonical_input(encode_canonical_input(value))

    def test_period_warning_preserves_exact_total_and_common_standard_is_companion(self):
        from packages.application.standard_registry import default_standard_registry
        path = Path(__file__).resolve().parents[1] / "conformance/regional/energy_enterprise_forms.json"
        case, bindings = reviewed_test_input(
            GRID, json.loads(path.read_text(encoding="utf-8"))[GRID], industry_module(GRID).FORM_SPEC,
        )
        header = {**case["header"], "year": "2025"}
        value = EnterpriseInput.make(GRID, "annual", header, case["tables"])
        with isolated_source_bindings(bindings):
            current = EnterpriseCalculator(GRID, date(2025, 1, 1)).calculate(value)
            transition = EnterpriseCalculator(GRID, date(2025, 7, 1)).calculate(value)
        self.assertEqual(current.result.total_amount, Decimal("105.6"))
        self.assertEqual(current.result.total_amount, transition.result.total_amount)
        self.assertNotIn("IND-STANDARD-PERIOD", {p.code for p in current.problems})
        self.assertIn("IND-STANDARD-PERIOD", {p.code for p in transition.problems})
        self.assertFalse(default_standard_registry().supports("gbt_32150_2025", "2025"))
