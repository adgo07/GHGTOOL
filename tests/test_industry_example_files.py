from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from packages.application.enterprise_accounting import industry_module
from packages.application.enterprise_workbook import read_enterprise_template
from scripts.build_industry_examples import build_examples


class IndustryExampleFilesTests(unittest.TestCase):
    def test_complete_set_is_published_together_and_preserves_existing_destination(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            destination = root / "示例"
            sentinel = root / "业务数据.txt"
            sentinel.write_text("保留", encoding="utf-8")
            with patch("scripts.build_industry_examples.fill_and_verify", side_effect=ValueError("演练校验失败")):
                with self.assertRaises(ValueError):
                    build_examples(destination)
            self.assertFalse(destination.exists())
            self.assertTrue(build_examples(destination).samefile(destination))
            self.assertEqual(len(list(destination.glob("*.xlsx"))), 51)
            summary = (destination / "示例清单.md").read_text(encoding="utf-8")
            self.assertEqual(summary.count(".xlsx>"), 51)
            self.assertIn("28.64745", summary)
            self.assertIn("待补适用因子 · 企业信息的所在区域年平均供电排放因子", summary)
            grid = "gbt_32151_2_2015"
            header, tables = read_enterprise_template(
                destination / "02 电网企业.xlsx", grid, industry_module(grid).FORM_SPEC,
            )
            self.assertIn("合成演示", header["enterprise_name"])
            self.assertEqual(header["electricity_factor"], "")
            self.assertEqual(header["factor_source"], "")
            self.assertTrue(tables["repairs"])
            with self.assertRaises(FileExistsError):
                build_examples(destination)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "保留")
