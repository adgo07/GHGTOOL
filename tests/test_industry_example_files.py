from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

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
            with self.assertRaises(FileExistsError):
                build_examples(destination)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "保留")
