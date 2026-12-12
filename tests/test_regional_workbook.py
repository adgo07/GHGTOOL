import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

from packages.application.industry_workbook import read_industry_workbook, write_industry_template
from packages.standards.industry_formula import Field, Formula
from tests.exb01_fixture_helper import rewrite_worksheet_dimension


class IndustryWorkbookTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "电网.xlsx"
        self.f = Formula("power", "输配电损失", "5.2 测试", (Field("volume", "损失电量", "MWh"), Field("factor", "排放因子", "t/MWh")), "t", lambda x: x["volume"] * x["factor"])
        write_industry_template(self.path,"demo_2015","电网测试",(self.f,))

    def edit(self, callback):
        book = load_workbook(self.path)
        try:
            callback(book)
            book.save(self.path)
        finally:
            book.close()

    def read(self):
        return read_industry_workbook(self.path,"demo_2015",(self.f,))

    def test_sparse_activity_and_styled_tail_preserve_real_row_number(self):
        def fill(book):
            sheet = book.worksheets[0]
            sheet["B1000000"] = 40
            sheet["C1000000"] = 0.25
            sheet["XFD1048576"].number_format = "0.00"
        self.edit(fill)
        from unittest.mock import patch
        from openpyxl.worksheet.worksheet import Worksheet
        with patch.object(Worksheet, "iter_rows", side_effect=AssertionError("禁止展开整张表")):
            row, = self.read()
        self.assertEqual((row.label, row.amount), ("第 1000000 行", Decimal("10")))

    def test_two_independent_rows_and_real_zero(self):
        def fill(book):
            sheet = book.worksheets[0]
            sheet.append(["甲", 40, 0.25])
            sheet.append(["乙", 0, 0.25])
        self.edit(fill)
        result=self.read()
        self.assertEqual([(r.label,r.amount) for r in result],[("甲",Decimal("10")),("乙",Decimal("0"))])

    def test_stale_dimensions_do_not_hide_late_rows_or_unknown_columns(self):
        def fill(book):
            book.worksheets[0].append(["甲", 40, 0.25])
            book.worksheets[0].append(["乙", 20, 0.25])

        self.edit(fill)
        rewrite_worksheet_dimension(self.path, 1, "A1:B5", reverse_row=6)
        self.assertEqual([r.amount for r in self.read()], [Decimal("10"), Decimal("5")])

        rewrite_worksheet_dimension(self.path, 1, "A1:XFD1048576")
        self.assertEqual([r.amount for r in self.read()], [Decimal("10"), Decimal("5")])

        self.edit(lambda book: setattr(book.worksheets[0]["D6"], "value", "未定义"))
        rewrite_worksheet_dimension(self.path, 1, "A1:C6", reverse_row=6)
        with self.assertRaisesRegex(ValueError, "输配电损失.*第 6 行"):
            self.read()

    def test_partial_row_formula_wrong_version_and_edited_unit_rejected(self):
        sheet_name = load_workbook(self.path,read_only=True)
        title = sheet_name.worksheets[0].title
        sheet_name.close()
        for entries,location in ((["甲", 0, None],"C5"),(["乙","=1+2",0.25],"B5")):
            with self.subTest(entries=entries):
                self.edit(lambda b: b.worksheets[0].append(entries))
                with self.assertRaisesRegex(ValueError, location): self.read()
                self.edit(lambda b: b.worksheets[0].delete_rows(5,1))
        with self.assertRaisesRegex(ValueError,"标准|版本"):
            read_industry_workbook(self.path,"other_2024",(self.f,))
        self.edit(lambda b: setattr(b[title]["B4"],"value","损失电量（kWh）"))
        with self.assertRaisesRegex(ValueError,"表头|单位"): self.read()

    def test_date_format_is_rejected_in_numeric_input_cell(self):
        self.edit(lambda book: book.worksheets[0].append(["测试", date(2026, 1, 1), 0.25]))

        with self.assertRaisesRegex(ValueError, "B5.*数值单元格"):
            self.read()
